"""Read the public Steam Community catalogue. No login, cookies or subscription actions."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from html.parser import HTMLParser
import json
import re
from time import monotonic

import httpx

from ck3loc.app.matching import language_hint, related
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


def _retry_delay(value: str) -> float:
    try:
        return max(1,int(value))
    except (ValueError,TypeError):
        try:
            return max(1,(parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds())
        except (ValueError,TypeError,OverflowError):
            return 60


def fetch(url: str, params: dict) -> str:
    global _retry_at
    if monotonic() < _retry_at:
        raise OSError('Steam rate limit')
    with httpx.stream('GET',url,params=dict(params,l='english'),timeout=httpx.Timeout(5,connect=3),
                      follow_redirects=False) as response:
        if response.status_code==429:
            delay = _retry_delay(response.headers.get('Retry-After',''))
            with _rate_lock:
                _retry_at = max(_retry_at,monotonic()+delay)
            raise OSError('Steam rate limit')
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


def search(app_id: str, original: str, title: str, target: str, check: bool) -> dict:
    app_id = str(app_id)
    title = ' '.join(title.split())[:120]
    if not title or not re.fullmatch('[1-9][0-9]{0,9}',app_id):
        raise ValueError('Нет названия или идентификатора игры')
    base = re.split(r'\s+(?:fix and addon|compatibility patch|addon|fork)\b',title,flags=re.I)[0]
    suffixes = {'russian':['RU','рус','русификатор'],'french':['FR','French'],
                'german':['DE','German'],'spanish':['ES','Spanish'],'simp_chinese':['ZH','Chinese']}
    queries = [base+' '+s for s in suffixes.get(target,[target])]+[base]
    rows = {}
    warnings = []
    deadline = monotonic()+24
    errors = (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError)
    def request(params):
        if monotonic()>deadline or monotonic()<_retry_at:
            return None
        try:
            base_url = ('https://steamcommunity.com/workshop/browse/' if 'searchtext' in params
                        else 'https://steamcommunity.com/sharedfiles/filedetails/')
            return fetch(base_url,params)
        except errors:
            return None

    def pages(params):
        # Keep reduction deterministic and deduplicate item IDs before reading dependencies.
        with ThreadPoolExecutor(max_workers=_WIDTH,thread_name_prefix='Workshop') as pool:
            yield from pool.map(request,params)

    queries = [dict(appid=app_id,searchtext=q) for q in dict.fromkeys(queries)]
    for html in pages(queries):
        if monotonic()>deadline:
            warnings.append('Истекло время поиска')
            break
        try:
            items = _items(html or '')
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
                updated = data.get('time_updated')
                date = datetime.fromtimestamp(updated,timezone.utc).date().isoformat() if updated else ''
                rows[mid] = dict(mod_id=mid,mod_name=name,known=False,linked=False,source='workshop',
                    covered=None,additional=None,total=None,patch=None,installed=False,exact=exact,
                    suggested=True,compatibility='unknown',modified=date,supported='',dependency=False,
                    conflict=False,reason='Совпадение названия',url=workshop_page_url(mid))
        except errors:
            warnings.append('Не удалось прочитать результаты Steam')
    ranked = sorted(rows.values(),key=lambda r:(not r['exact'],not related(title,r['mod_name'],target)[1]))
    if check:
        checks = [dict(id=row['mod_id']) for row in ranked[:6]]
        for row,html in zip(ranked,pages(checks)):
            if monotonic()>deadline:
                warnings.append('Проверена только часть зависимостей')
                break
            try:
                page = _Page()
                if not html:
                    raise ValueError('No dependency page')
                page.feed(html)
                row['dependency'] = original in page.dependencies
                row['conflict'] = bool(page.dependencies and not row['dependency'])
                row['reason'] = ('Зависимость Steam подтверждена' if row['dependency'] else
                                 'Зависимость от другого мода' if row['conflict'] else
                                 'Совпадение названия · зависимость не найдена')
            except errors:
                warnings.append('Не все зависимости доступны')
    if monotonic()<_retry_at:
        warnings = ['Steam ограничил частоту запросов']
    ranked = [r for r in ranked if r['dependency'] or related(title,r['mod_name'],target)[1]]
    ranked.sort(key=lambda r:(not r['dependency'],r['conflict'],not r['exact']))
    return dict(rows=ranked,warnings=list(dict.fromkeys(warnings)))
