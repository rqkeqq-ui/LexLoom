"""Owner-scoped Workshop reads and mutations. Keep authentication out of reports."""
from __future__ import annotations

from http.client import HTTPSConnection, HTTPException
import json
import re
from urllib.parse import unquote, urlencode

import httpx

from ck3loc.core.workshop_api import workshop_page_url
from . import steam_ugc, workshop_delete, workshop_gallery
from .steam_community import Community, HOST


def request(method: str, token: str, params: dict) -> dict:
    """Steam unified messages. No redirects, retries, or URL logging."""
    if method not in ('GetDetails', 'Update', 'AddChild', 'RemoveChild') or not token:
        raise ValueError('Invalid Workshop method')
    route = f'/IPublishedFileService/{method}/v1/'
    form = urlencode(dict(access_token=token, input_json=json.dumps(params)))
    connection = HTTPSConnection('api.steampowered.com', timeout=15)
    try:
        if method == 'GetDetails':
            connection.request('GET', route + '?' + form, headers={'Cache-Control': 'no-cache'})
        else:
            connection.request('POST', route, body=form,
                               headers={'Content-Type': 'application/x-www-form-urlencoded'})
        response = connection.getresponse()
        if response.status != 200 or response.getheader('x-eresult', '1') != '1':
            raise OSError('Workshop service did not confirm the request')
        body = response.read(4_000_001)
        if len(body) > 4_000_000:
            raise ValueError()
        result = json.loads(body)['response']
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (HTTPException, OSError, ValueError, TypeError, KeyError):
        raise OSError('Steam Web API unavailable') from None
    finally:
        connection.close()


def _token(client: Community, owner: str) -> str:
    cookie = client.http.cookies.get('steamLoginSecure', domain='steamcommunity.com', path='/')
    account, sep, token = unquote(cookie or '').partition('||')
    if not sep or not token or account != owner or client.owner != owner:
        raise PermissionError('Steam Community session changed')
    return token


def _previews(rows: list) -> dict:
    gallery, names = [], {}
    for entry in rows:
        pid = str(entry['previewid'])
        if not re.fullmatch('[1-9][0-9]{0,19}', pid) or pid in gallery:
            raise ValueError('Invalid Workshop preview ID')
        gallery.append(pid)
        # Expose only LexLoom's content identifiers, never user paths or CDN URLs.
        match = re.search(r'(?:^|_)lexloom-([0-9a-f]{64})\.jpg$', entry.get('filename') or '')
        if match:
            names[pid] = match[1]
    return dict(gallery=gallery, gallery_hashes=names)


def native_session(owner: str) -> bool:
    """Only use a local SDK for the matching, active Steam account."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam\ActiveProcess') as key:
            user = winreg.QueryValueEx(key, 'ActiveUser')[0]
        return bool(user and str(76561197960265728 + user) == owner and steam_ugc.available())
    except (ImportError, OSError, TypeError):
        return False


class NativeOwner:
    """Verified SteamCMD account. Never fall back to an unauthenticated web request."""
    def __init__(self, owner: str):
        self.owner = owner


def inspect(client: Community | NativeOwner, app: str, item: str) -> dict:
    if app == '1158310' and native_session(client.owner):
        owner = client.owner
        native = steam_ugc.inspect(owner, app, item)
        if (native.get('owner'), native.get('app'), native.get('item')) != (owner, app, item) or client.owner != owner:
            raise PermissionError('Steamworks item mismatch')
        names = native['gallery_names']
        return dict(native, transport='steamworks', gallery_hashes={
            pid: name[8:-4] for pid, name in names.items()
            if pid in native['gallery'] and re.fullmatch(r'lexloom-[0-9a-f]{64}\.jpg',name)})
    if isinstance(client, NativeOwner):
        raise PermissionError('Active Steam account unavailable')
    proof, text = workshop_delete.owner_page(client, app, item)
    if 'visibilityselect_option_' in text and app == '1158310':
        from . import workshop_owner_page
        fields = workshop_owner_page.parse(text, proof)
        form = workshop_gallery.prepare(client, proof)
        if form.previews is None or client.owner != proof['owner']:
            raise PermissionError('Missing Workshop previews')
        return dict(proof, **fields, **_previews(form.previews), transport='community')
    owner = proof['owner']
    payload = request('GetDetails', _token(client, owner), dict(
        publishedfileids=[item], includechildren=True, includetags=True, includevotes=True,
        includeadditionalpreviews=True))
    try:
        row, = payload['publishedfiledetails']
        if (row['result'] != 1 or str(row['publishedfileid']) != item or row['file_type'] != 0
                or str(row['consumer_appid']) != app or str(row['creator']) != owner
                or row['title'] != proof['title'] or client.owner != owner):
            raise PermissionError('Steam item mismatch')
        # Empty repeated protobuf fields can be omitted from Steam's JSON.
        tags = [t['tag'] for t in row.get('tags', [])]
        children = [str(c['publishedfileid']) for c in row.get('children', [])]
        if (len(children) != row['num_children'] or not all(c.isascii() and c.isdigit() for c in children)
                or not all(isinstance(t, str) and t and t.isprintable() for t in tags)
                or type(row['visibility']) is not int or row['visibility'] not in range(4)):
            raise ValueError()
        stats = {k: row.get(k) for k in ('subscriptions', 'views', 'favorited', 'lifetime_subscriptions')}
        if not all(v is None or (type(v) is int and v >= 0) for v in stats.values()):
            raise ValueError()
        created = row.get('time_created')
        if created is not None and (type(created) is not int or created < 0):
            raise ValueError()
        return dict(proof, visibility=row['visibility'], updated=int(row['time_updated']), created=created,
                    children=children, tags=tags, statistics=stats,
                    **_previews(row.get('previews', [])))
    except (KeyError, TypeError, ValueError):
        raise PermissionError('Incomplete Steam item information') from None


def mutate(client: Community, proof: dict, operation: str, value) -> None:
    owner, item = proof['owner'], proof['item']
    if not client.owner or client.owner != owner:
        raise PermissionError('Steam session changed')
    if proof.get('transport') == 'steamworks':
        if operation == 'tags':
            return steam_ugc.set_tags(proof, value)
        if operation in ('add', 'remove'):
            return steam_ugc.dependency(proof, value, operation == 'add')
        if operation == 'visibility':
            return steam_ugc.set_visibility(proof, value)
        raise ValueError('Unknown Workshop action')
    token = _token(client, owner)
    if operation == 'visibility':
        try:
            response = client.http.post(HOST + '/sharedfiles/itemsetvisibility',
                                        data=dict(sessionid=client._csrf, id=item, visibility=value),
                                        headers={'Referer': workshop_page_url(item)}, follow_redirects=False)
            response.raise_for_status()
        except httpx.HTTPError:
            raise OSError('Check visibility in Steam') from None
    elif operation in ('add', 'remove') and proof.get('transport') == 'community':
        if not re.fullmatch('[1-9][0-9]{0,19}', value) or value == item:
            raise ValueError('Invalid Workshop dependency')
        try:
            response = client.http.post(HOST + '/sharedfiles/' + operation + 'child',
                                        data=dict(sessionid=client._csrf, id=item, childid=value, ajax='true'),
                                        headers={'Referer': HOST + '/workshop/managerequireditems/?id=' + item},
                                        follow_redirects=False)
            response.raise_for_status()
        except httpx.HTTPError:
            raise OSError('Check required items in Steam') from None
    elif operation == 'tags':
        request('Update', token, dict(appid=int(proof['app']), publishedfileid=item,
                                      tags=value, update_tags=True))
    elif operation in ('add', 'remove'):
        request('AddChild' if operation == 'add' else 'RemoveChild', token,
                dict(publishedfileid=item, child_publishedfileid=value))
    else:
        raise ValueError('Unknown Workshop action')
