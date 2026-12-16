"""Public Workshop search via the local Steam client or anonymous Community pages."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Event, Lock
from html.parser import HTMLParser
import json
import re
from time import monotonic, time

import httpx

from ck3loc.app.matching import language_hint, related, tokens
from ck3loc.core.workshop_api import workshop_page_url


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.data = ''
        self.capture = False
        self.depth = 0
        self.dependencies = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag=='script':
            self.capture = values.get('id')=='valve-ssr-data'
        if tag=='div' and (self.depth or values.get('id')=='RequiredItems'):
            self.depth += 1
        if tag=='a' and self.depth:
            match = re.fullmatch(r'https://steamcommunity\.com/(?:workshop|sharedfiles)/filedetails/\?id=([0-9]+)',
                                 values.get('href') or '')
            if match:
                self.dependencies.add(match[1])

    def handle_data(self, data):
        if self.capture:
            self.data += data

    def handle_endtag(self, tag):
        if tag=='script':
            self.capture = False
        if tag=='div' and self.depth:
            self.depth -= 1


_WIDTH = 2
_retry_at = 0.0
_rate_lock = Lock()


def retry_seconds() -> int:
    from math import ceil
    return max(0, ceil(_retry_at - monotonic()))


class RateLimited(OSError):
    def __init__(self, retry_after: float | None) -> None:
        super().__init__('Steam rate limit')
        self.retry_after = retry_after


def _retry_delay(value: str, server_date: str = '') -> float | None:
    try:
        return max(1,int(value))
    except (ValueError,TypeError):
        try:
            retry = parsedate_to_datetime(value)
            try:
                now = parsedate_to_datetime(server_date)
            except (ValueError,TypeError,OverflowError):
                now = datetime.now(timezone.utc)
            return max(1,(retry-now).total_seconds())
        except (ValueError,TypeError,OverflowError):
            return None


def fetch(url: str, params: dict, *, client: httpx.Client | None = None) -> str:
    global _retry_at
    if monotonic() < _retry_at:
        raise OSError('Steam rate limit')
    if client is not None:
        client.cookies.clear()
    stream = client.stream if client is not None else httpx.stream
    with stream('GET',url,params=dict(params,l='english'),timeout=httpx.Timeout(5,connect=3),
                follow_redirects=False) as response:
        if response.status_code==429:
            delay = _retry_delay(response.headers.get('Retry-After',''), response.headers.get('Date',''))
            with _rate_lock:
                _retry_at = max(_retry_at,monotonic()+(delay or 60))
            raise RateLimited(delay)
        if response.status_code!=200:
            raise OSError('Steam unavailable')
        data = bytearray()
        for block in response.iter_bytes(65536):
            data.extend(block)
            if len(data)>4_000_000:
                raise ValueError('Oversized Workshop response')
        return data.decode('utf-8')


def gallery_image(item: str) -> str:
    """Take a full-size gallery asset, never a resized thumbnail in page markup."""
    if not re.fullmatch('[1-9][0-9]{0,19}',item):
        return ''
    html = fetch('https://steamcommunity.com/sharedfiles/filedetails/',{'id':item})
    match = re.search(r"""['"]previewid['"]\s*:\s*['"]\d+['"]\s*,\s*['"]url['"]\s*:\s*['"]"""
                      r"""(https://(?:images\.steamusercontent\.com|steamuserimages-a\.akamaihd\.net)/ugc/\d+/[\da-fA-F]+/)[?'"]""",
                      html)
    return match[1] if match else ''


def _queries(html: str):
    page = _Page()
    page.feed(html)
    data = json.loads(page.data)['renderContext']['queryData']
    queries = json.loads(data) if isinstance(data,str) else data
    return queries['queries']


def versions(app_id: int) -> list[str]:
    """Workshop tag names are distinct from supported_version and Steam beta branches."""
    try:
        html = fetch('https://steamcommunity.com/workshop/browse/', {'appid': str(app_id)})
        return _version_tags(html, app_id)
    except (httpx.HTTPError, KeyError, TypeError, AttributeError, IndexError, RecursionError,
            json.JSONDecodeError, UnicodeError):
        raise OSError('Steam version catalog unavailable') from None


def _version_tags(html: str, app_id: int) -> list[str]:
    for query in _queries(html):
        key = query.get('queryKey') or []
        if len(key)<2 or not str(key[0]).startswith('declared_tags_') or str(key[1])!=str(app_id):
            continue
        data = query.get('state',{}).get('data') or {}
        for group in data.get('readytouse_tags',[]):
            if group.get('name')=='Compatible Version':
                values = [tag['name'] for tag in group['tags'] if not tag.get('admin_only')]
                if values and all(isinstance(s,str) and 0<len(s)<100 for s in values):
                    return list(dict.fromkeys(values))
    raise ValueError('Фильтр версий для выбранной игры недоступен')


def _items(html: str) -> list:
    for query in _queries(html):
        result = query.get('state',{}).get('data')
        if isinstance(result,dict) and isinstance(result.get('results'),list):
            return result['results']
    raise ValueError('Missing Workshop results')


class SearchBatch:
    """One desktop queue. Only its current worker accesses the page caches."""

    def __init__(self, *, bulk: bool) -> None:
        self.bulk = bulk
        self.native = None
        self.native_queries = 0
        self.cancelled = Event()
        self.pages: dict[tuple[str, str], list] = {}
        self.dependencies: dict[str, set[str]] = {}
        self.interval = 2.5 if bulk else 1.25
        self.next_at = 0.0
        self.limits = 0
        self.retry_after: float | None = None
        self.endpoint = ''
        self.first_success = 0.0
        self.successes = 0
        self.stable_after = 0

    def enable_native(self) -> None:
        import sys
        if sys.platform == 'win32' and sys.maxsize > 2**32:
            from .steam_catalog_client import Catalog
            self.native = Catalog()

    def release_native(self) -> None:
        if self.native:
            self.native.close(permanent=False)

    def close(self) -> None:
        self.cancelled.set()
        if self.native:
            self.native.close()

    def checkpoint(self) -> dict:
        """Only keep the fields used for matching, never raw Steam HTML or cookies."""
        fields = ('publishedfileid','title','consumer_appid','file_type','banned',
                  'short_description','num_children','time_updated')
        pages = [[app,query,[{k:r[k] for k in fields if k in r} for r in items if isinstance(r,dict)]]
                 for (app,query),items in self.pages.copy().items()]
        return dict(pages=pages, dependencies={k:list(v) for k,v in self.dependencies.copy().items()},
                    interval=self.interval, limits=self.limits, endpoint=self.endpoint,
                    retry_after=self.retry_after, until=time()+max(0,_retry_at-monotonic()))

    def restore(self, progress: dict) -> None:
        global _retry_at
        if not progress:
            return
        try:
            pages = {(app,query):items for app,query,items in progress['pages']
                     if isinstance(items,list) and all(isinstance(r,dict) for r in items)}
            deps = {k:set(v) for k,v in progress['dependencies'].items() if isinstance(v,list)}
            interval = float(progress['interval'])
            remaining = float(progress['until'])-time()
            limits = int(progress['limits'])
            after = progress['retry_after']
            if not (1 <= interval <= 30 and limits >= 0 and
                    progress['endpoint'] in ('','browse','filedetails','steamworks') and
                    (after is None or isinstance(after,(int,float)))):
                return
        except (TypeError,KeyError,ValueError,AttributeError,OverflowError):
            return
        self.pages, self.dependencies = pages, deps
        self.interval, self.limits = interval, limits
        self.endpoint, self.retry_after = progress['endpoint'], after
        if remaining > 0:
            with _rate_lock:
                _retry_at = max(_retry_at,monotonic()+remaining)

    def wait_for_slot(self) -> bool:
        if self.cancelled.is_set() or retry_seconds():
            return False
        delay = self.next_at - monotonic()
        if delay > 0 and self.cancelled.wait(delay):
            return False
        self.next_at = monotonic() + self.interval
        return not retry_seconds()

    def limited(self, retry_after: float | None = None, endpoint: str = '') -> None:
        global _retry_at
        self.limits += 1
        self.endpoint = endpoint
        self.retry_after = retry_after
        # A valid Retry-After already set the shared deadline in fetch().
        # Back off locally only when Steam did not supply a usable deadline.
        if retry_after is None:
            backoff = min(300, 60 * self.limits)
            with _rate_lock:
                _retry_at = max(_retry_at, monotonic() + backoff)

    def accepted(self) -> None:
        """Learn from actual HTTP responses, independent of how many pages a mod needs."""
        now = monotonic()
        if self.limits:
            # One recovery is one sample, even after several rejected retries.
            # Bound the effect of long manual pauses and unrelated traffic.
            period = (now - self.first_success) / self.successes if self.successes else 0
            self.interval = min(30.0, self.interval * 2, max(self.interval * 1.25, period))
            self.stable_after = max(20, self.successes * 2)
            self.successes = 0
            self.limits = 0
            self.retry_after = None
            self.endpoint = ''
            self.next_at = now + self.interval
        if not self.successes:
            self.first_success = now
        self.successes += 1
        if self.stable_after and self.successes >= self.stable_after:
            self.interval = max(2.5 if self.bulk else 1.25, self.interval * 0.95)
            self.stable_after += 20

    def completed(self) -> None:
        self.pages.clear()


def search(app_id: str, original: str, title: str, target: str, check: bool,
           batch: SearchBatch | None = None) -> dict:
    if batch is None:
        return _search(app_id, original, title, target, check, None, None)
    if batch.native and str(app_id) == '1158310':
        # The worker returns dependencies with each page. Avoid opening a web
        # connection unless a native query really needs the fallback.
        return _search(app_id, original, title, target, check, batch, None)
    with httpx.Client() as client:
        return _search(app_id, original, title, target, check, batch, client)


def _search(app_id: str, original: str, title: str, target: str, check: bool,
            batch: SearchBatch | None, client: httpx.Client | None, *, by_id: bool = False) -> dict:
    app_id = str(app_id)
    title = ' '.join(title.split())[:120]
    if not title or not re.fullmatch('[1-9][0-9]{0,9}',app_id):
        raise ValueError('Нет названия или идентификатора игры')
    base = re.split(r'\s+(?:fix and addon|compatibility patch|addon|fork)\b',title,flags=re.I)[0]
    suffixes = {'russian':['RU','рус','русификатор'],'french':['FR','French'],
                'german':['DE','German'],'spanish':['ES','Spanish'],'simp_chinese':['ZH','Chinese']}
    queries = [base+' '+s for s in suffixes.get(target,[target])]+[base]
    if batch and batch.bulk and target == 'russian':
        queries = [base+' RU', base]
    if by_id:
        queries = [original]
    rows = {}
    relevant = set()
    words = set(tokens(title))
    no_dependencies = set()
    warnings = []
    deadline = monotonic()+24
    limited = False
    errors = (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError)
    def request(params):
        nonlocal deadline, limited
        base_url = ('https://steamcommunity.com/workshop/browse/' if 'searchtext' in params
                    else 'https://steamcommunity.com/sharedfiles/filedetails/')
        for attempt in range(2):
            if monotonic()>deadline or monotonic()<_retry_at or limited:
                return None
            if batch:
                started = monotonic()
                if not batch.wait_for_slot():
                    return None
                deadline += monotonic() - started
            try:
                if batch:
                    html = fetch(base_url,params,client=client)
                    batch.accepted()
                    return html
                return fetch(base_url,params)
            except RateLimited as exc:
                limited = True
                if batch:
                    batch.limited(exc.retry_after, 'browse' if 'searchtext' in params else 'filedetails')
                return None
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                if attempt or deadline-monotonic()<5:
                    return None
            except errors:
                return None

    def pages(params):
        if batch:
            for param in params:
                if limited or batch.cancelled.is_set() or retry_seconds():
                    return
                if 'searchtext' in param:
                    cached = (app_id, param['searchtext']) in batch.pages
                else:
                    cached = param['id'] in batch.dependencies
                yield None if cached else request(param)
            return
        # Keep reduction deterministic and deduplicate item IDs before reading dependencies.
        with ThreadPoolExecutor(max_workers=_WIDTH,thread_name_prefix='Workshop') as pool:
            yield from pool.map(request,params)

    queries = [dict(appid=app_id,searchtext=q) for q in dict.fromkeys(queries)]
    if batch and batch.native and app_id == '1158310':
        from .steam_ugc_native import SearchLimited
        for param in queries:
            key = app_id, param['searchtext']
            if batch.cancelled.is_set() or retry_seconds():
                break
            if key in batch.pages:
                continue
            try:
                items = batch.native(param['searchtext'])
                batch.native_queries += 1
                for item in items:
                    if language_hint(item['title'], target):
                        batch.dependencies[item['publishedfileid']] = set(item['children'])
                batch.pages[key] = items
                if batch.endpoint == 'steamworks':
                    batch.limits, batch.endpoint = 0, ''
            except SearchLimited:
                batch.limited(endpoint='steamworks')
                batch.release_native()
                limited = True
                break
            except OSError:
                # Keep any successful page. Retry only missing pages via Community.
                batch.native.close()
                batch.native = None
                break
        deadline = monotonic()+24
    for query, html in zip(queries, pages(queries)):
        if monotonic()>deadline:
            warnings.append('Истекло время поиска')
            break
        try:
            key = app_id, query['searchtext']
            if batch and key in batch.pages:
                items = batch.pages[key]
            else:
                if not html:
                    raise ValueError('No search page')
                items = _items(html)
                if batch:
                    batch.pages[key] = items
            for data in items:
                mid = str(data.get('publishedfileid',''))
                name = str(data.get('title',''))[:260]
                if (not re.fullmatch('[1-9][0-9]{0,19}',mid) or int(mid)>=2**64 or mid==original
                        or str(data.get('consumer_appid'))!=app_id or data.get('file_type')!=0
                        or data.get('banned') or mid in rows):
                    continue
                exact,family = related(title,name,target)
                if not language_hint(name,target) or (not family and not check):
                    continue
                # Bulk searches can return unrelated popular translations. A title
                # fragment or a reference warrants a lookup, never automatic linking.
                if batch and batch.bulk:
                    description = str(data.get('short_description', ''))
                    if (by_id or family or words.intersection(tokens(name)) or original in description
                            or base.casefold() in description.casefold()):
                        relevant.add(mid)
                # Child IDs may be omitted even when the count is positive.
                if data.get('num_children') == 0:
                    no_dependencies.add(mid)
                updated = data.get('time_updated')
                date = datetime.fromtimestamp(updated,timezone.utc).date().isoformat() if updated else ''
                rows[mid] = dict(mod_id=mid,mod_name=name,known=False,linked=False,source='workshop',
                    covered=None,additional=None,total=None,patch=None,installed=False,exact=exact,
                    suggested=True,compatibility='unknown',modified=date,supported='',dependency=False,
                    conflict=False,reason='Совпадение названия',url=workshop_page_url(mid))
        except errors:
            warnings.append('Не удалось прочитать результаты Steam')
    # Steam often returns unrelated translations ahead of a matching subtitle.
    # Prioritize the limited dependency lookups without trusting partial titles.
    def priority(row):
        name = row['mod_name']
        overlap = words.intersection(tokens(name))
        return not row['exact'], not related(title,name,target)[1], -len(overlap)

    ranked = sorted(rows.values(),key=priority)
    if check:
        known = [row for row in ranked if batch and row['mod_id'] in batch.dependencies]
        candidates = known + [row for row in ranked if row['mod_id'] not in no_dependencies
                      and (not batch or row['mod_id'] not in batch.dependencies)
                      and (not batch or not batch.bulk or row['mod_id'] in relevant)][:6]
        checks = [dict(id=row['mod_id']) for row in candidates]
        for row,html in zip(candidates,pages(checks)):
            if monotonic()>deadline:
                warnings.append('Проверена только часть зависимостей')
                break
            try:
                mid = row['mod_id']
                if batch and mid in batch.dependencies:
                    dependencies = batch.dependencies[mid]
                else:
                    if not html:
                        raise ValueError('No dependency page')
                    page = _Page()
                    page.feed(html)
                    dependencies = page.dependencies
                    if batch:
                        batch.dependencies[mid] = dependencies
                row['dependency'] = original in dependencies
                row['conflict'] = bool(dependencies and not row['dependency'])
                row['reason'] = ('Зависимость Steam подтверждена' if row['dependency'] else
                                 'Зависимость от другого мода' if row['conflict'] else
                                 'Совпадение названия · зависимость не найдена')
            except errors:
                warnings.append('Не все зависимости доступны')
    # A fork can keep the old translation name. Steam also indexes links in
    # descriptions. A numeric hit is only a lead, never proof of a dependency.
    ranked = [r for r in ranked if r['dependency'] or (not by_id and related(title,r['mod_name'],target)[1])]
    if limited or monotonic()<_retry_at:
        warnings = ['Steam ограничил частоту запросов']
    elif (not by_id and check and not warnings and not ranked
          and re.fullmatch('[1-9][0-9]{0,19}',original) and original not in {q['searchtext'] for q in queries}
          and not (batch and batch.cancelled.is_set())):
        return _search(app_id, original, title, target, check, batch, client, by_id=True)
    elif batch:
        batch.completed()
        if batch.cancelled.is_set():
            warnings = ['Поиск остановлен']
    ranked.sort(key=lambda r:(not r['dependency'],r['conflict'],not r['exact']))
    return dict(rows=ranked,warnings=list(dict.fromkeys(warnings)))
