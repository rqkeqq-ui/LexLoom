"""Steam Community session. Only an explicit opt-in may store access in an OS vault."""
from __future__ import annotations

import asyncio
import hashlib
from html.parser import HTMLParser
import json
from queue import Empty
import re
from urllib.parse import unquote, urlparse

import httpx
from filelock import FileLock

from ck3loc.core import net
from ck3loc.core.workshop_api import workshop_page_url


HOST = 'https://steamcommunity.com'
_SERVICE = 'LexLoom.SteamCommunity'


class _Subscription(HTMLParser):
    def __init__(self):
        super().__init__()
        self.button = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get('id') == 'SubscribeItemBtn':
            self.button = values


def subscribed(text: str, owner: str, app: str, item: str) -> bool | None:
    account = re.search(r"""\bg_steamID\s*=\s*['"]?(\d+)['"]?\s*;""", text)
    if not account or account[1] != owner:
        return None
    page = _Subscription()
    page.feed(text)
    button = page.button or {}
    target = re.search(r"""SubscribeItem\(\s*['"]?(\d+)['"]?\s*,\s*['"]?(\d+)""",
                       button.get('onclick') or '')
    if not target or target.groups() != (item, app) or not button.get('class'):
        return None
    return 'toggled' in button['class'].split()


class Community:
    def __init__(self, owner: str, csrf: str, http: httpx.Client):
        self.owner = owner
        self._csrf = csrf
        self.http = http

    def close(self) -> None:
        self.owner = self._csrf = ''
        self.http.close()

    def status(self, app: str, item: str) -> bool | None:
        response = self.http.get(workshop_page_url(item), headers={'Cache-Control': 'no-cache'})
        response.raise_for_status()
        return subscribed(response.text, self.owner, app, item)

    def update(self, app: str, item: str, subscribe: bool) -> None:
        params = dict(id=item, appid=app, sessionid=self._csrf)
        if subscribe:
            params['include_dependencies'] = 'false'
        action = 'subscribe' if subscribe else 'unsubscribe'
        try:
            response = self.http.post(f'{HOST}/sharedfiles/{action}', data=params,
                                      headers={'Referer': workshop_page_url(item)})
            response.raise_for_status()
            if response.json().get('success') != 1:
                raise ValueError('Steam отклонил запрос')
        except httpx.TransportError:
            raise OSError('Нет ответа Steam') from None


def _client() -> httpx.Client:
    return net.client(HOST, timeout=14, follow_redirects=False, headers={
        'Origin': HOST, 'X-Requested-With': 'XMLHttpRequest', 'Accept-Language': 'english'})


def _vault():
    from ck3loc.core.db import data_dir
    from ck3loc.providers.chatgpt import protected_keyring
    identity = str(data_dir().resolve()).encode('utf-8')
    return protected_keyring(), hashlib.sha256(identity).hexdigest()


def _valid(owner: str, csrf: str, secure: str) -> bool:
    return bool(all(isinstance(value, str) and re.fullmatch(r'[^\x00-\x20;\x7f]+', value)
                    for value in (owner, csrf, secure))
                and re.fullmatch('[1-9][0-9]{0,19}', owner)
                and unquote(secure).startswith(owner + '||'))


def _vault_lock() -> FileLock:
    from ck3loc.core.db import data_dir
    return FileLock(data_dir() / 'workshop-vault.lock', timeout=3)


def _identity(data: str | None) -> tuple[str, str]:
    if not data:
        return '', ''
    fields = json.loads(data)
    if not isinstance(fields, list) or len(fields) != 3 or not _valid(*fields):
        raise ValueError('Invalid Steam Community session')
    return fields[0], hashlib.sha256(data.encode('utf8')).hexdigest()


def saved_identity() -> tuple[str, str]:
    """Opaque generation changes on a fresh login, even for the same owner."""
    try:
        vault, key = _vault()
        return _identity(vault.get_password(_SERVICE, key))
    except Exception:
        raise PermissionError('Steam Community vault unavailable') from None


def remember(client: Community) -> None:
    """Keep only the Community login and CSRF pair, never the QR or refresh token."""
    secure = client.http.cookies.get('steamLoginSecure', domain='steamcommunity.com', path='/')
    if not _valid(client.owner, client._csrf, secure):
        raise ValueError('Invalid Steam Community session')
    payload = json.dumps([client.owner, client._csrf, secure], separators=(',', ':'))
    try:
        vault, key = _vault()
        with _vault_lock():
            vault.set_password(_SERVICE, key, payload)
            if vault.get_password(_SERVICE, key) != payload:
                raise PermissionError
    except Exception:
        raise PermissionError('Steam Community vault unavailable') from None


def restore() -> Community | None:
    """A local candidate only. Always verify ownership with status before mutation."""
    try:
        vault, key = _vault()
        data = json.loads(vault.get_password(_SERVICE, key) or 'null')
        if not isinstance(data, list) or len(data) != 3 or not _valid(*data):
            return None
        owner, csrf, secure = data
        http = _client()
        for name, value in (('steamLoginSecure', secure), ('sessionid', csrf)):
            http.cookies.set(name, value, domain='steamcommunity.com', path='/')
        for cookie in http.cookies.jar:
            cookie.secure = True
        return Community(owner, csrf, http)
    except Exception:
        return None


def forget(expected: str | None = None) -> None:
    try:
        vault, key = _vault()
        with _vault_lock():
            raw = vault.get_password(_SERVICE, key)
            if expected is not None and _identity(raw)[1] != expected:
                raise PermissionError
            if raw is not None:
                vault.delete_password(_SERVICE, key)
                if vault.get_password(_SERVICE, key) is not None:
                    raise PermissionError
    except Exception:
        raise PermissionError('Steam Community vault unavailable') from None


async def _guard(session, required, challenge, codes) -> None:
    from aiosteampy.session import BadCredentials

    kinds = tuple(k for k in ('device', 'email') if getattr(required, k + '_code'))
    approval = 'device' if required.device_conf else 'email' if required.email_conf else ''
    if not kinds and not approval:
        raise PermissionError('Unsupported Steam Guard challenge')
    challenge(kinds, approval, False)
    # A phone approval and a typed code can both be offered for the same attempt.
    poll = asyncio.create_task(session.finalize(timeout=120)) if approval else None
    try:
        while kinds and (not poll or not poll.done()):
            try:
                kind, code = codes.get_nowait()
            except Empty:
                await asyncio.sleep(.15)
                continue
            if kind not in kinds:
                raise ValueError('Unexpected Steam Guard method')
            try:
                await asyncio.wait_for(session.submit_auth_code(code, code_type=kind), 18)
            except BadCredentials:
                challenge(kinds, approval, True)
            else:
                break
            finally:
                code = ''
        if poll:
            await poll
        else:
            await session.finalize(timeout=20)
    finally:
        if poll and not poll.done():
            poll.cancel()
            await asyncio.gather(poll, return_exceptions=True)


async def _authenticate(session, display, account, password, challenge, codes):
    from aiosteampy.session import GuardConfirmationRequired

    if account:
        try:
            await asyncio.wait_for(session.with_credentials(
                account, password, device_friendly_name='LexLoom', persistence=False), 18)
        except GuardConfirmationRequired as required:
            await asyncio.wait_for(_guard(session, required, challenge, codes), 140)
        else:
            await session.finalize(timeout=20)
    else:
        *_, url = await asyncio.wait_for(session.with_qr('LexLoom'), 18)
        if urlparse(url).hostname != 's.team' or not url.startswith('https://s.team/q/'):
            raise ValueError('Неизвестный адрес QR')
        display(url)
        await session.finalize(timeout=120)
    return await asyncio.wait_for(session.obtain_cookies(), 30)


async def login(display, stop, *, account='', password='', challenge=None, codes=None) -> Community:
    from aiosteampy.session import SteamSession

    if bool(account) != bool(password) or (account and (challenge is None or codes is None)):
        raise ValueError('Incomplete Steam login')
    session = SteamSession(proxy=net.proxy_for('https://api.steampowered.com'))
    task = asyncio.create_task(_authenticate(session, display, account, password, challenge, codes))
    try:
        while not task.done():
            if stop.is_set():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                raise InterruptedError()
            await asyncio.wait({task}, timeout=.15)
        cookies = await task
        owner, csrf = str(session.steam_id), session.session_id
        values = {cookie.name:cookie.value for cookie in cookies
                  if cookie.domain.lstrip('.') == 'steamcommunity.com'
                  and cookie.name in ('steamLoginSecure', 'sessionid')}
        if (stop.is_set() or values.get('sessionid') != csrf
                or not _valid(owner, csrf, values.get('steamLoginSecure'))):
            raise PermissionError('Unverified Steam Community session')
    finally:
        await session.transport.close()
    http = _client()
    try:
        for name, value in values.items():
            http.cookies.set(name, value, domain='steamcommunity.com', path='/')
        for cookie in http.cookies.jar:
            cookie.secure = True
        return Community(owner, csrf, http)
    except Exception:
        http.close()
        raise
