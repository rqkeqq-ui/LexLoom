"""SteamCMD sign-in protocol. Never forward the terminal transcript to the UI."""
from __future__ import annotations

import re
from pathlib import Path
from queue import Empty, Queue
from threading import Event
from time import monotonic

_ESCAPE = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)')


def stage(output: str) -> str:
    text = _ESCAPE.sub('', output).casefold().rstrip()
    if any(error in text for error in ('failed (','invalid password','check your password',
                                        'login failure','login failed','fatal error','invalid login auth code')):
        return 'error'
    if re.search(r'waiting for user info[. \r\n]*ok\b',text):
        return 'error' if 'connecting anonymously' in text else 'connected'
    if text.endswith('steam>'):
        return 'prompt'
    if re.search(r'(?:steam guard|authenticator|authentication|two.factor|email)[^\n:]{0,80}(?:code|token)(?:\s*\([^)]*\))?\s*:$',text):
        return 'guard'
    if text.endswith('password:'):
        return 'password'
    if ('confirm' in text or 'approve' in text) and ('mobile app' in text or 'steam mobile' in text):
        return 'mobile'
    return ''


class Login:
    def __init__(self, terminal):
        self.terminal = terminal
        self.pending = ''
        self.tail = ''
        self.connected = False
        self.cancelled = False

    def receive(self, data: str) -> str:
        if self.cancelled:
            return ''
        self.tail = (self.tail+data)[-2048:]
        state = stage(self.tail)
        if state:
            self.tail = ''
            self.pending = state
            self.connected = state=='connected'
        return state

    def answer(self, expected: str, secret: str) -> None:
        if (self.cancelled or expected not in ('password','guard') or expected!=self.pending
                or not secret or len(secret)>256 or any(ord(ch)<32 or ord(ch)==127 for ch in secret)
                or (expected=='guard' and not re.fullmatch('[a-zA-Z0-9]{4,10}',secret))):
            raise ValueError('Проверьте поле входа и повторите попытку')
        self.pending = ''
        self.terminal.write(secret+'\r')

    def cancel(self) -> None:
        self.cancelled = True
        self.connected = False
        self.tail = self.pending = ''


class AssignedItem(ValueError):
    """Steam assigned a new ID, but the terminal did not report completion."""
    def __init__(self, item: str, owner: str):
        super().__init__(f'Steam выделил ID {item}. Проверьте публикацию в Workshop.')
        self.item = item
        self.owner = owner


def _assigned_id(vdf: Path) -> str:
    try:
        text = vdf.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError):
        return ''
    match = re.search(r'(?im)^\s*"publishedfileid"\s+"(0|[1-9][0-9]{0,19})"\s*$', text)
    return match[1] if match and int(match[1]) < 2**64 else ''


def owner_details(owner: str, item: str, public):
    """Use public evidence first. A private CK3 work needs an authenticated SDK read."""
    from ck3loc.core.workshop_api import WorkshopDetails
    from ck3loc.infra import steam_ugc, workshop_metadata

    if public and public.result_ok:
        return public
    if not owner or not workshop_metadata.native_session(owner):
        return None
    try:
        row = steam_ugc.inspect(owner, '1158310', item)
    except (ValueError, OSError):
        return None
    if (row.get('owner'), row.get('item'), row.get('app')) != (owner, item, '1158310'):
        return None
    return WorkshopDetails(item_id=item, result_ok=True, creator=owner, app_id='1158310',
                           title=row['title'], visibility=row['visibility'], time_updated=row['updated'],
                           time_created=row['created'])


class LostUpdateReceipt(ValueError):
    """An existing item was submitted, but the terminal did not return a receipt."""


class Session:
    """Keep the same authenticated process for publishing. No password on argv."""
    def __init__(self, exe: Path, account: str):
        if not re.fullmatch('[a-zA-Z0-9_]{2,64}',account) or account.lower()=='anonymous':
            raise ValueError('Укажите логин Steam, а не адрес почты или имя профиля')
        self.exe = exe
        self.account = account
        self.stop = Event()
        self.answers = Queue(maxsize=1)
        self.terminal = None
        self.authenticated = False
        self.steam_id = ''

    def owned_status(self, ids: list[str], *, details=None) -> dict:
        """Missing public data cannot prove deletion."""
        from ck3loc.core.workshop_api import fetch_details
        if not self.authenticated or not self.steam_id:
            return {}
        account = self.steam_id
        if details is None:
            details = {}
            keys = list(dict.fromkeys(k for k in ids if k.isascii() and k.isdecimal()))
            for i in range(0, len(keys), 80):
                details.update(fetch_details(keys[i:i + 80]))
        return {key: dict(id=key, owner=row.creator, app=row.app_id, status='published',
                          updated=row.time_updated)
                for key in ids if (row := owner_details(account, key, details.get(key))) and row.result_ok
                and row.item_id == key and row.creator == self.steam_id == account and self.authenticated}

    def authenticate(self, terminal, notify) -> bool:
        self.terminal = terminal
        login = Login(terminal)
        self.steam_id = ''
        self.authenticated = False
        identity = re.compile(r"Logging in user '" + re.escape(self.account) +
                              r"'\s+\[U:1:([1-9]\d{0,9})\] to Steam Public", re.I)
        candidate = ''
        until = monotonic()+240
        while not self.stop.is_set() and monotonic()<until and terminal.alive():
            chunk = terminal.read(.08)
            if chunk:
                marker = identity.search(_ESCAPE.sub('', login.tail + chunk))
                if marker and int(marker[1]) < 2**32:
                    candidate = str(76561197960265728 + int(marker[1]))
                state = login.receive(chunk)
                if state=='connected':
                    self.steam_id = candidate
                    self.authenticated = True
                    return not self.stop.is_set()
                if state in ('error','prompt'):
                    raise ValueError('Steam отклонил вход. Проверьте учётную запись и Steam Guard.')
                if state in ('password','guard','mobile'):
                    notify(state)
            if self.stop.is_set():
                break
            try:
                answer = self.answers.get_nowait()
            except Empty:
                continue
            try:
                login.answer(*answer)
            finally:
                del answer
        if self.stop.is_set():
            return False
        raise ValueError('Время ожидания истекло или SteamCMD завершил работу. Повторите вход.')

    def publish(self, exe: Path, account: str, vdf: Path) -> str:
        terminal = self.terminal
        if (self.stop.is_set() or not self.authenticated or not terminal or not terminal.alive()
                or exe!=self.exe or account!=self.account or any(c in str(vdf) for c in '"\r\n;')):
            raise ValueError('Проверьте сеанс Steam и путь к пакету')
        requested = _assigned_id(vdf)
        creating = requested == '0'
        assigned = ''
        terminal.write(f'workshop_build_item "{vdf.as_posix()}"\r')
        from .steam_receipts import receipts
        until = monotonic()+300
        next_check = 0
        text = ''
        while not self.stop.is_set() and (now:=monotonic())<until and terminal.alive():
            try:
                text = (text+terminal.read(.2))[-4096:]
            except (OSError, EOFError):
                # SteamCMD can update the VDF before its console disconnects.
                break
            clean = _ESCAPE.sub('',text)
            match = re.search(r"""(?i)success\.\s+(?:published|updated)\s+file(?:\s+['"][^\r\n]*['"]\s+with)?(?:\s+ID)?\s*[:=]?\s*([1-9]\d{0,19})(?=\D)""",clean)
            if match:
                return match[1]
            # Some SteamCMD builds print only "Success." after the commit phase.
            # A bare prompt, the input ID or a success from a different command
            # is not evidence that this update was accepted.
            if (requested and not creating and
                    re.search(r'Committing update\.\.\.\s*Success\.\s*Steam>\s*$', clean)
                    and not re.search(r'(?i)\b(?:failed|error)\b', clean)
                    and _assigned_id(vdf) == requested):
                return requested
            if now>=next_check or clean.strip().endswith('Steam>'):
                evidence = receipts(exe.parent).get(vdf.parent)
                if evidence:
                    return evidence[0]
                if creating:
                    item = _assigned_id(vdf)
                    if item and item != '0':
                        if not assigned:
                            assigned = item
                            until = min(until, now + 15)
                        elif assigned != item:
                            raise ValueError('Изменился ID публикации')
                next_check = now+1
            if re.search(r'(?i)\b(?:failed|error)\b',clean):
                break
        if creating:
            item = _assigned_id(vdf)
            if item and item != '0' and (not assigned or item == assigned):
                raise AssignedItem(item, self.steam_id if self.authenticated and not self.stop.is_set() else '')
        if (requested and not creating and not self.stop.is_set()
                and not re.search(r'(?i)\b(?:failed|error)\b', text)):
            raise LostUpdateReceipt('Steam не подтвердил обновление файлов. Проверьте Workshop перед повтором.')
        raise ValueError('Steam не подтвердил отправку. Проверьте Workshop перед повтором.')

    def close(self) -> None:
        self.stop.set()
        self.steam_id = ''
        self.authenticated = False
        try:
            self.answers.get_nowait()
        except Empty:
            pass
        terminal, self.terminal = self.terminal, None
        if terminal:
            terminal.close()
