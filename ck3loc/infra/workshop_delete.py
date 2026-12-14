"""Ownership proof and a single authenticated Workshop deletion with readback."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re

import httpx

from ck3loc.core.workshop_api import workshop_page_url
from .steam_community import Community, HOST


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.scripts = []
        self.titles = []
        self.files = []
        self.counts = []
        self.script = False
        self.title = False
        self.paging = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        classes = (values.get('class') or '').split()
        if tag == 'script':
            self.script = True
        if tag == 'div' and 'workshopItemTitle' in classes:
            self.title = True
            self.titles.append('')
        if tag == 'div' and 'workshopBrowsePagingInfo' in classes:
            self.paging = True
        if tag == 'a' and 'ugc' in classes:
            self.files.append((values.get('data-appid'), values.get('data-publishedfileid')))

    def handle_endtag(self, tag):
        if tag == 'script':
            self.script = False
        if tag == 'div':
            self.title = False
            self.paging = False

    def handle_data(self, data):
        if self.script:
            self.scripts.append(data)
        elif self.title:
            self.titles[-1] += data
        elif self.paging:
            self.counts.append(data.strip())


_THREAD = re.compile(r'''InitializeCommentThread\(\s*["']PublishedFile_Public["']\s*,\s*
                         ["']PublishedFile_Public_(\d+)_(\d+)["']\s*,\s*''', re.X)


def _owner_page(client: Community, owner: str, **params) -> httpx.Response:
    """Follow only Steam's numeric-to-vanity profile redirect, at most once."""
    def fetch(path: str) -> httpx.Response:
        return client.http.get(HOST + path, params=params, headers={'Cache-Control': 'no-cache'},
                               follow_redirects=False)

    response = fetch(f'/profiles/{owner}/myworkshopfiles/')
    if response.status_code != 302 or client.owner != owner:
        return response
    locations = response.headers.get_list('location')
    if len(locations) != 1:
        return response
    target = re.fullmatch(re.escape(HOST) + r'(/id/[A-Za-z0-9_-]+/myworkshopfiles/?)\?([^#\s]+)',
                          locations[0])
    # Compare every original pair, including multiplicity. Rebuild the GET from
    # our host and parameters instead of using the Location as a destination.
    if target and sorted(target[2].split('&')) == sorted(str(httpx.QueryParams(params)).split('&')):
        return fetch(target[1])
    return response


def verify_login(client: Community) -> bool:
    """Check the account in Steam's response without fetching individual publications."""
    owner = client.owner
    if not re.fullmatch('[1-9][0-9]{0,19}', owner):
        return False
    response = _owner_page(client, owner, browsefilter='myfiles', l='english', numperpage=1)
    if response.status_code != 200 or client.owner != owner:
        return False
    page = _Page()
    page.feed(response.text)
    users = re.findall(r"""\bg_steamID\s*=\s*["']?(\d+)["']?\s*;""", '\n'.join(page.scripts))
    return users == [owner]


def parse_page(text: str, owner: str, app: str, item: str) -> dict:
    """Reject missing, ambiguous or contradictory account, game and item evidence."""
    page = _Page()
    page.feed(text)
    script = '\n'.join(page.scripts)
    users = re.findall(r'''\bg_steamID\s*=\s*["']?(\d+)["']?\s*;''', script)
    items = re.findall(r'''\bvar\s+publishedfileid\s*=\s*["'](\d+)["']\s*;''', script)
    threads = list(_THREAD.finditer(script))
    if (not owner or users != [owner] or items != [item] or len(page.titles) != 1
            or not page.titles[0].strip() or len(threads) != 1 or threads[0].groups() != (owner, item)):
        raise PermissionError('Steam Workshop owner or item not verified')
    try:
        details, _ = json.JSONDecoder().raw_decode(script, threads[0].end())
        extra = json.loads(details['extended_data'])
        if (str(details['owner']) == owner and str(details['feature']) == item
                and str(extra['appid']) == app):
            return dict(owner=owner, app=app, item=item, title=page.titles[0].strip())
    except (ValueError, KeyError, TypeError):
        pass
    raise PermissionError('Steam Workshop ownership and game not verified')


def _read(client: Community, item: str) -> httpx.Response:
    return client.http.get(workshop_page_url(item) + '&l=english', headers={'Cache-Control': 'no-cache'},
                           follow_redirects=False)


def inspect(client: Community, app: str, item: str) -> dict:
    return owner_page(client, app, item)[0]


def owner_page(client: Community, app: str, item: str) -> tuple[dict, str]:
    if not all(re.fullmatch('[1-9][0-9]{0,19}', key) and int(key) < 2**64
               for key in (client.owner, app, item)):
        raise ValueError('Invalid Workshop identifiers')
    try:
        response = _read(client, item)
    except httpx.HTTPError:
        raise OSError('Workshop unavailable') from None
    if response.status_code in (408, 429, 502, 503, 504):
        raise OSError('Workshop temporarily unavailable')
    if response.status_code != 200:
        raise PermissionError('Steam Workshop item unavailable')
    return parse_page(response.text, client.owner, app, item), response.text


def _owner_error(response: httpx.Response, owner: str) -> bool:
    # A generic 404, a private item, or a redirect to login cannot establish absence.
    if response.status_code not in (404, 410, 500):
        return False
    page = _Page()
    page.feed(response.text)
    if page.titles:
        return False
    for script in page.scripts:
        try:
            state = json.loads(script)
        except ValueError:
            continue
        if isinstance(state, dict) and state.get('route') == '/sharedfiles/filedetails/':
            user = state.get('UserConfig')
            return (isinstance(user, dict) and user.get('logged_in') is True
                    and user.get('steamid') == owner)
    return False


def _inventory_page(text: str, owner: str, app: str):
    page = _Page()
    page.feed(text)
    script = '\n'.join(page.scripts)
    if (re.findall(r'''\bg_steamID\s*=\s*["']?(\d+)["']?\s*;''', script) != [owner]
            or not re.search(r'''\bbrowsefilter\s*:\s*["']myfiles["']''', script)):
        raise PermissionError('Could not verify Workshop account')
    if len(set(page.counts)) != 1:
        return None
    count = re.fullmatch(r'Showing (\d+)-(\d+) of (\d+) entr(?:y|ies)', page.counts[0].replace(',', ''))
    if not count:
        return None
    start, end, total = map(int, count.groups())
    ids = []
    for game, item in page.files:
        if (game != app or not re.fullmatch('[1-9][0-9]{0,19}', item or '')
                or int(item) >= 2**64):
            raise PermissionError('Unexpected Workshop item')
        ids.append(item)
    return start, end, total, ids


def inventory(client: Community, app: str, *, max_pages: int = 100) -> dict:
    """Keep verified pages on transport failure. A partial response never proves absence."""
    owner = client.owner
    if not all(re.fullmatch('[1-9][0-9]{0,19}', key) for key in (owner, app)):
        raise ValueError('Invalid Workshop account or game')
    seen = set()
    result = dict(items=[], total=None, complete=False)
    for number in range(1, max_pages + 1):
        try:
            response = _owner_page(client, owner, appid=app, browsefilter='myfiles',
                                   l='english', numperpage=100, p=number)
        except (httpx.HTTPError, OSError):
            break
        if client.owner != owner or response.status_code in (401, 403):
            raise PermissionError('Workshop sign-in required')
        if response.status_code != 200:
            break
        page = _inventory_page(response.text, owner, app)
        if page is None:
            break
        start, end, total, ids = page
        if number == 1:
            result['total'] = total
        if (total != result['total'] or start != (len(seen) + 1 if total else 0)
                or len(seen) + len(ids) != end or end > total
                or len(set(ids)) != len(ids) or seen.intersection(ids) or (total and not ids)):
            break
        result['items'].extend(ids)
        seen.update(ids)
        if len(seen) == total:
            result['complete'] = True
            break
    return result


def _absent_from_inventory(client: Community, proof: dict) -> bool:
    if client.owner != proof['owner']:
        return False
    data = inventory(client, proof['app'], max_pages=1)
    return data['complete'] and proof['item'] not in data['items']


def delete(client: Community, proof: dict) -> bool:
    """Only a successful receipt AND owner-scoped disappearance constitute success."""
    owner, item = proof['owner'], proof['item']
    if not owner or client.owner != owner or not client._csrf:
        raise PermissionError('Steam Workshop account changed')
    acknowledged = False
    try:
        response = client.http.post(
            HOST + '/sharedfiles/delete',
            data=dict(id=item, appid=proof['app'], sessionid=client._csrf, file_type='0'),
            headers={'Referer': workshop_page_url(item)}, follow_redirects=False)
        if response.status_code == 200:
            result = response.json()
            acknowledged = (isinstance(result, dict) and result.get('success') == 1
                            and str(result.get('publishedfileid', item)) == item)
    except (httpx.HTTPError, OSError, ValueError, RuntimeError):
        pass
    try:
        after = _read(client, item)
        if not acknowledged or client.owner != owner or not _owner_error(after, owner):
            return False
        return after.status_code in (404, 410) or _absent_from_inventory(client, proof)
    except (httpx.HTTPError, OSError, ValueError, RuntimeError):
        return False
