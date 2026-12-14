"""One in-memory Community account. Keep SteamCMD publication login separate."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from queue import SimpleQueue
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QObject, Property, Qt, Signal, Slot
from PySide6.QtGui import QImage

from ck3loc.app import chat_changes, publication
from ck3loc.app.library import Library
from ck3loc.app.operations import _digest
from ck3loc.app.workshop_direct import change, queue
from ck3loc.core import settings
from ck3loc.core.i18n import tr
from ck3loc.core.workshop_api import workshop_page_url
from ck3loc.infra import steam_community, workshop_delete


@dataclass(frozen=True)
class _Target:
    library: Library
    generation: int
    account: steam_community.Community
    owner: str
    item: str
    original: str
    system: str
    require_original: bool
    versions: tuple[str, ...]


def _owner_request(target: _Target, args: dict, expected: str) -> dict:
    from ck3loc.app import chat_metadata, chat_workshop_delete

    client, library = target.account, target.library
    if not client.owner or client.owner != target.owner:
        raise PermissionError
    if not args:
        return chat_metadata.inspect(library, target.item, client=client)
    service = chat_workshop_delete if args['action'] == 'workshop_delete' else chat_metadata
    return service.change(library, args, expected, client=client)


def qr_image(url: str) -> QImage:
    import qrcode
    qr = qrcode.QRCode(border=4)
    qr.add_data(url)
    modules = qr.get_matrix()
    image = QImage(len(modules), len(modules), QImage.Format_RGB32)
    image.fill(Qt.white)
    for y, row in enumerate(modules):
        for x, black in enumerate(row):
            if black:
                image.setPixel(x, y, 0xff000000)
    return image


class DirectWorkshop(QObject):
    changed = Signal()
    dialog = Signal()
    result = Signal(int, str, object)
    publicationResult = Signal(int, object)
    publicationUpdated = Signal(str, str)

    def __init__(self, bridge, parent):
        super().__init__(parent)
        self.bridge = bridge
        self.client = None
        self.serial = 0
        self.stop = Event()
        self.codes = None
        self.result.connect(self.receive, Qt.QueuedConnection)
        self.publicationResult.connect(self._owner_result, Qt.QueuedConnection)
        self.target: _Target | None = None
        self.owner_serial = 0
        self.review = None
        cfg = settings.load()
        self.info = dict(saveLogin=cfg.get('workshop_remember', True),
                         autoLogin=cfg.get('workshop_reconnect', True),
                         reconnect=cfg.get('workshop_reconnect') is True, busy=False, connected=False, remembered=False, qr='', notice='', states={},
                         pending=[], mode='', ownerMode='', details={}, ownerAction='',
                         credentials=False, guardMethods=[], owner='')

    @Property('QVariantMap', notify=changed)
    def data(self):
        return self.info

    def send(self, **fields):
        self.info.update(fields)
        self.changed.emit()

    def clear_qr(self):
        self.bridge.covers.images.pop('steam-qr', None)

    @Slot()
    def disconnect_session(self):
        self._forget_target()
        self.serial += 1
        self.stop.set()
        self.codes = None
        self.clear_qr()
        if self.client:
            self.client.close()
            self.client = None
        self.send(busy=False, connected=False, remembered=False, qr='', notice='', states={},
                  pending=[], mode='', ownerMode='', details={}, ownerAction='',
                  credentials=False, guardMethods=[], owner='')

    def _forget_target(self) -> None:
        self.owner_serial += 1
        self.target = self.review = None

    @Slot()
    def dismissPublication(self) -> None:
        if self.info['ownerMode'] and self.info['ownerMode'] != 'sending':
            self._forget_target()
            self.send(ownerMode='', details={}, ownerAction='', notice='', busy=False)

    def _current(self) -> bool:
        target, b = self.target, self.bridge
        s = b.state
        if (not target or target.account is not self.client or self.client.owner != target.owner
                or target.library is not b.library or target.generation != b.generation
                or s['game'] != 'ck3' or s['system'] != target.system or s['busy']
                or s['uploading'] or (s['publication'].get('request')
                and s['publication'].get('sentItem') != target.item)):
            return False
        if target.system == 'publication':
            return s['active'] == target.original and s['publication'].get('id') == target.item
        return any(r['id'] == target.original and r['item'] == target.item for r in s['myPublications'])

    @Slot(str, bool, 'QVariantList')
    def managePublication(self, item: str, original: bool, versions: list[str]) -> None:
        self._open_owner(item, self.bridge._publication_key(), original, versions)

    def _open_owner(self, item: str, mid: str, original: bool, versions: list[str]) -> None:
        b = self.bridge
        if (self.info['busy'] or self.info['pending'] or self.info['ownerMode']
                or mid not in b.mods or item == mid or b.state['game'] != 'ck3'):
            return
        try:
            queue([item])
            versions = publication.version_tags([], [], versions)
        except ValueError as exc:
            b.note(exc)
            return
        if not self.client:
            self.request([], 'login')
            return
        self.target = _Target(b.library, b.generation, self.client, self.client.owner, item, mid,
                              b.state['system'], original, tuple(versions))
        if not self._current():
            self._forget_target()
            return
        self._load_owner({})
        self.dialog.emit()

    @Slot(str, str)
    def previewPublication(self, action: str, visibility: str) -> None:
        if self.info['ownerMode'] != 'manage' or self.info['busy']:
            return
        if not self._current():
            self._owner_report(tr('Конфликт'))
            return
        target = self.target
        args = dict(action=action, item=target.item)
        if action == 'workshop_visibility' and visibility in ('private','friends','public','unlisted'):
            args.update(visibility=visibility)
        elif action == 'workshop_gallery':
            args.update(id=target.original)
        elif action == 'workshop_metadata':
            args.update(id=target.original, require_original=target.require_original, versions=list(target.versions))
        elif action != 'workshop_delete':
            return
        self._load_owner(args)

    @Slot()
    def confirmPublication(self) -> None:
        if self.info['ownerMode'] != 'review' or not self.review:
            return
        args, digest, deadline = self.review
        self.review = None
        if monotonic() >= deadline or not self._current():
            self._owner_report(tr('Конфликт'))
            return
        self._load_owner(args, digest)

    def _load_owner(self, args: dict, expected: str = '') -> None:
        self.owner_serial += 1
        serial, target = self.owner_serial, self.target
        self.send(busy=True, ownerMode='sending' if expected else 'loading', details={},
                  ownerAction=args.get('action',''), notice=tr('Отправка в Steam…' if expected else 'Проверка…'))

        def work():
            try:
                value = _owner_request(target, args, expected)
            except Exception as exc:
                value = exc
            if self.owner_serial == serial:
                self.publicationResult.emit(serial, (args, expected, value))
        Thread(target=work, daemon=True).start()

    def _owner_report(self, notice: str) -> None:
        self._forget_target()
        self.send(ownerMode='report', busy=False, notice=notice, details={})

    @Slot(int, object)
    def _owner_result(self, serial: int, response: tuple) -> None:
        if self.owner_serial != serial or not self.target:
            return
        args, expected, value = response
        target = self.target
        unknown = tr('Steam не подтвердил результат. Проверить без повторной отправки.')
        if not self._current() or isinstance(value, Exception):
            conflict = isinstance(value, (chat_changes.StalePlan, chat_changes.OperationConflict))
            self._owner_report(tr('Конфликт') if conflict else unknown if expected else tr('Не удалось проверить доступ'))
            return
        if expected:
            state = value.get('state')
            notice = {'confirmed': tr('Подтверждено'), 'deleted': tr('Удалено'),
                      'partial': tr('Частично')}.get(state, unknown)
            if args.get('action') == 'workshop_gallery':
                notice = tr('Галерея обновлена' if state == 'confirmed' else 'Проверьте галерею перед повторной отправкой')
            if value.get('missing'):
                labels = dict(tags=tr('Метки Workshop'), visibility=tr('Видимость'),
                              database='Community Database', original=tr('Оригинал'))
                notice += ' · ' + ', '.join(labels.get(k, k) for k in value['missing'])
            if value.get('local_sync_required'):
                notice += ' · ' + tr('Обновить список')
            self._owner_report(notice + ' · ' + target.item)
            if state == 'deleted':
                self.publicationUpdated.emit(target.item, 'deleted')
                self.bridge.myPatches(False)
            elif state == 'confirmed' and 'visibility' in args:
                self.publicationUpdated.emit(target.item, args['visibility'])
            return
        if (str(value.get('item')) != target.item or value.get('owner_ref') != _digest(target.owner)[:16]
                or str(value.get('app', target.library.profile.app_id)) != str(target.library.profile.app_id)
                or not value.get('title')):
            self._owner_report(tr('Не удалось проверить доступ'))
            return
        details = {k: value[k] for k in ('title','app','item','owner_ref','visibility','children','tags',
                   'statistics','before','versions','id','require_original','database','add','remove',
                   'gallery','replace_preview','sha256','size','pending','existing') if k in value}
        details.update(url=workshop_page_url(target.item), app=str(target.library.profile.app_id))
        if args.get('action') == 'workshop_gallery':
            import hashlib
            from ck3loc.app.chat_gallery import _image
            try:
                raw, _, _ = _image(target.library, args)
                if hashlib.sha256(raw).hexdigest() != value['sha256']:
                    raise ValueError()
                self.bridge.covers.images['owner-gallery'] = QImage.fromData(raw, 'JPEG')
                details['preview'] = 'image://covers/owner-gallery?' + value['sha256']
            except (OSError,ValueError):
                self._owner_report(tr('Конфликт'))
                return
        if not args:
            draft = self.bridge.state['publication']
            details['canUpload'] = bool(draft.get('package') and draft.get('includeCover')
                                        and draft.get('id') == target.item)
        if args:
            self.review = args, _digest(value), monotonic() + 900
        self.send(ownerMode='review' if args else 'manage', details=details, notice='', busy=False)

    def _vault_action(self, save: bool) -> None:
        if self.info['busy'] or (save and not self.client):
            return
        serial, client = self.serial, self.client
        self.send(busy=True)

        def work():
            try:
                if save:
                    steam_community.remember(client)
                else:
                    steam_community.forget()
                self.result.emit(serial, 'remembered' if save else 'forgotten', None)
            except (PermissionError, ValueError):
                self.result.emit(serial, 'vault_failed', None)

        Thread(target=work, daemon=True).start()

    @Slot(bool, bool)
    def loginOptions(self, remember: bool, reconnect: bool) -> None:
        if self.client:
            return
        try:
            settings.save(dict(workshop_remember=remember, workshop_reconnect=remember and reconnect))
        except OSError:
            self.send(notice=tr('Не удалось изменить сеанс в защищённом хранилище ОС'))
            return
        self.send(saveLogin=remember, autoLogin=remember and reconnect, reconnect=remember and reconnect)

    @Slot()
    def remember(self):
        self._vault_action(True)

    @Slot()
    def logout(self):
        self._vault_action(False)

    @Slot(bool)
    def reconnectOnStartup(self, enabled: bool) -> None:
        if enabled and not self.info['remembered']:
            return
        try:
            settings.set_value('workshop_reconnect', enabled)
        except OSError:
            self.send(notice=tr('Не удалось изменить сеанс в защищённом хранилище ОС'))
            return
        self.send(reconnect=enabled, autoLogin=enabled)

    @Slot()
    def login(self):
        self._connect(fresh=True)
        self.dialog.emit()

    @Slot()
    def choosePassword(self) -> None:
        if self.client:
            return
        self.disconnect_session()
        self.send(credentials=True)
        self.dialog.emit()

    @Slot(str, str)
    def submitPassword(self, account: str, password: str) -> None:
        if self.info['credentials'] and account.strip() and password:
            self._connect(fresh=True, account=account.strip(), password=password)

    @Slot(str, str)
    def submitGuard(self, kind: str, code: str) -> None:
        if self.codes is not None and kind in self.info['guardMethods'] and code.strip():
            self.codes.put((kind, code.strip().upper()))
            self.send(guardMethods=[], notice=tr('Проверка…'))

    def restore_on_start(self) -> None:
        if self.info['reconnect']:
            self._connect(background=True)

    def _connect(self, *, background=False, fresh=False, account='', password=''):
        if self.client or self.info['busy']:
            return
        self.disconnect_session()
        self.stop = stop = Event()
        serial = self.serial
        self.codes = codes = SimpleQueue() if account else None
        self.send(busy=True, credentials=bool(account),
                  notice=tr('Запрос QR-кода…' if fresh and not account else 'Проверка…'))

        def work():
            def emit(kind, value):
                if not stop.is_set():
                    self.result.emit(serial, kind, value)
            if not fresh:
                candidate = steam_community.restore()
                if candidate is not None:
                    try:
                        if not stop.is_set() and workshop_delete.verify_login(candidate):
                            if not stop.is_set():
                                self.result.emit(serial, 'restored', candidate)
                                candidate = None
                            return
                    except Exception:
                        # An unverified response never authorizes a session.
                        pass
                    finally:
                        if candidate is not None:
                            candidate.close()
                if background:
                    emit('restore_failed', candidate is not None)
                    return
            if stop.is_set():
                return
            try:
                options = {}
                if account:
                    options = dict(account=account, password=password, codes=codes,
                                   challenge=lambda *data: emit('guard', data))
                client = asyncio.run(steam_community.login(
                    lambda url: emit('qr', qr_image(url)), stop, **options))
                try:
                    if stop.is_set() or not workshop_delete.verify_login(client) or stop.is_set():
                        raise PermissionError
                    try:
                        saved_owner, _ = steam_community.saved_identity()
                    except PermissionError:
                        # A missing secure keyring must not disable in-memory sessions.
                        saved_owner = ''
                    if saved_owner and saved_owner != client.owner:
                        emit('other_owner', None)
                        return
                    self.result.emit(serial, 'authenticated', client)
                    client = None
                finally:
                    if client is not None:
                        client.close()
            except Exception:
                emit('failed', None)
        Thread(target=work, daemon=True).start()

    @Slot(int, str, object)
    def receive(self, serial, kind, value):
        if self.serial != serial:
            if kind in ('connected', 'restored', 'authenticated'):
                value.close()
            return
        self.clear_qr()
        if kind == 'qr':
            self.bridge.covers.images['steam-qr'] = value
            self.send(qr=f'image://covers/steam-qr?{serial}', notice=tr('Сканируйте код в Steam Guard и подтвердите вход в LexLoom.'))
        elif kind == 'guard':
            methods, approval, retry = value
            if retry:
                notice = tr('Код не принят. Введите новый код Steam Guard.')
            elif approval == 'device':
                notice = tr('Подтвердите вход в приложении Steam или введите код Steam Guard.'
                            if methods else 'Подтвердите вход в приложении Steam')
            elif approval == 'email':
                notice = tr('Подтвердите вход по ссылке из письма Steam.')
            else:
                notice = tr('Код из письма Steam' if methods == ('email',) else 'Код Steam Guard')
            self.send(guardMethods=list(methods), notice=notice)
        elif kind in ('connected', 'restored', 'authenticated'):
            self.codes = None
            self.client = value
            self.send(qr='', credentials=False, guardMethods=[], owner=value.owner, connected=True,
                      remembered=kind == 'restored', busy=False, notice=tr('Вход в Workshop выполнен'))
            if kind == 'authenticated' and self.info['saveLogin']:
                self.remember()
        elif kind == 'remembered':
            self.send(busy=False, remembered=True, notice=tr('Вход в Workshop выполнен'))
            self.reconnectOnStartup(self.info['autoLogin'])
        elif kind == 'forgotten':
            self.disconnect_session()
            self.reconnectOnStartup(False)
            self.send(notice=tr('Сохранённый сеанс удалён'))
        elif kind == 'vault_failed':
            self.send(busy=False, notice=tr('Не удалось изменить сеанс в защищённом хранилище ОС'))
        elif kind == 'other_owner':
            self.codes = None
            self.send(qr='', busy=False, guardMethods=[],
                      notice=tr('Для MCP сохранён другой аккаунт Steam. Удалите сохранённый сеанс перед сменой аккаунта.'))
        elif kind == 'restore_failed':
            self.send(busy=False, notice=tr('Steam не подтвердил сохранённый вход. Войдите снова.') if value else '')
        elif kind == 'failed':
            self.codes = None
            self.send(qr='', busy=False, guardMethods=[],
                      notice=tr('Не удалось войти в Steam Community. Проверьте данные и повторите вход.'
                                if self.info['credentials'] else 'Не удалось войти. Обновите QR-код.'))
        elif kind == 'item':
            key,state = value
            self.send(states={**self.info['states'], key:state})
        elif kind == 'finished':
            self.send(busy=False, notice=value, pending=[], mode='')

    @Slot(list, str)
    def request(self, items, mode):
        if self.info['busy'] or self.info['ownerMode']:
            return
        if mode == 'requirements' and len(items) == 1:
            matches = [r for r in self.bridge.state['myPublications'] if r['item'] == items[0]]
            if len(matches) == 1 and self.bridge.state['system'] == 'patchHub':
                mid = matches[0]['id']
                try:
                    draft = publication.load(self.bridge.library, self.bridge.mods[mid])
                    if draft['id'] == items[0]:
                        self._open_owner(items[0], mid, draft.get('requireOriginal', True), draft.get('versions', []))
                        return
                except (KeyError, ValueError, OSError):
                    pass
            self.bridge.note(tr('Проверьте ID Workshop'))
            return
        if not self.client:
            self.dialog.emit()
            self._connect()
            return
        if mode == 'login':
            self.dialog.emit()
            return
        if mode not in ('subscribe','unsubscribe','check'):
            return
        if mode == 'unsubscribe':
            self.send(pending=items, mode=mode)
            self.dialog.emit()
        else:
            self.run(items,mode)

    @Slot(bool)
    def decide(self, approved):
        ids, mode = self.info['pending'],self.info['mode']
        self.send(pending=[],mode='')
        if approved and ids and self.client and not self.info['busy']:
            self.run(ids, mode)

    def run(self, items, mode):
        account = self.client
        owner = account.owner
        app = str(self.bridge.state['appId'])
        serial = self.serial
        stop = self.stop
        keys = [app+'/'+i for i in items]
        states = {**self.info['states'], **dict.fromkeys(keys,'working')}
        self.send(busy=True, states=states, notice=tr('Проверка…'))
        def work():
            good = 0
            for key, item in zip(keys,items):
                if stop.is_set():
                    return
                try:
                    if mode == 'check':
                        value = {True:'already',False:'absent',None:'unknown'}[account.status(app,item)]
                    else:
                        value = change(account, owner, app, item, mode=='subscribe')
                except Exception:
                    value = 'unknown'
                if stop.is_set():
                    return
                self.result.emit(serial,'item',(key,value))
                good += value != 'unknown'
            self.result.emit(serial,'finished',tr('Подтверждено')+f'  {good} / {len(items)}')
        Thread(target=work, daemon=True).start()
