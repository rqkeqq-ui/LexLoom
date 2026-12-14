"""One desktop-only SteamCMD session. The form never receives console transcripts."""
from __future__ import annotations

from pathlib import Path
from queue import Full

from PySide6.QtCore import QObject, Property, QThreadPool, QTimer, QUrl, Signal, Slot, Qt

from ck3loc.app.steam_session import Session
from ck3loc.core.i18n import tr
from ck3loc.core import settings
from ck3loc.infra import steam_setup
from ck3loc.infra.steam_terminal import Terminal


class SteamAccount(QObject):
    changed = Signal()
    updated = Signal(int, str, str)

    def __init__(self, parent):
        super().__init__(parent)
        self.exe = steam_setup.directory()/'steamcmd.exe'
        self.session = None
        cfg = settings.load()
        saved = cfg.get('steam_user','') if cfg.get('steam_remember') is True else ''
        self.serial = 0
        self._data = dict(state='ready' if self.exe.is_file() else 'missing', notice='',
                          savedUser=saved,remember=bool(cfg.get('steam_remember')),
                          reconnect=cfg.get('steam_reconnect') is True,account='', connected=False, path=str(self.exe), installed=self.exe.is_file())
        self.updated.connect(self._receive, Qt.QueuedConnection)
        self.check = QTimer(self,interval=3000)
        self.check.timeout.connect(self._check)
        if saved and self._data['installed'] and self._data['reconnect']:
            QTimer.singleShot(0,self,self._restore)

    def _restore(self):
        if self.serial==0 and self._data['savedUser'] and self._data['reconnect']:
            self.login(self._data['savedUser'])

    @Slot(bool,bool)
    def preferences(self, remember, reconnect):
        user = self._data['savedUser'] if remember else ''
        if remember and self.session and self.session.authenticated:
            user = self.session.account
        settings.save(dict(steam_user=user,steam_remember=remember,steam_reconnect=remember and reconnect))
        self._data.update(savedUser=user,remember=remember,reconnect=remember and reconnect)
        self.changed.emit()

    @Property('QVariantMap', notify=changed)
    def data(self):
        return self._data

    def _set(self, state: str, notice: str = '') -> None:
        self._data.update(state=state, notice=tr(notice) if notice else '', path=str(self.exe),
                          account=self.session.account if self.session else '',
                          installed=self.exe.is_file(), connected=state=='connected')
        self.changed.emit()

    @Slot()
    def _check(self):
        if self.session and self.session.terminal and not self.session.terminal.alive():
            self.cancel()
            self._set('error','Сеанс Steam завершён. Войдите снова.')

    @Slot(int, str, str)
    def _receive(self, serial, state, message):
        if self.serial!=serial:
            return
        if state=='error':
            self.session = None
        if state=='connected':
            if self._data['remember'] and self.session:
                self._data['savedUser'] = self.session.account
                settings.set_value('steam_user',self.session.account)
            self.check.start()
        self._set(state,message)

    def _work(self, initial, work):
        self.serial += 1
        serial = self.serial
        self._set(initial)
        def run():
            def emit(state, message=''):
                if serial==self.serial:
                    self.updated.emit(serial,state,message)
            try:
                work(emit)
            except ValueError as exc:
                emit('error', str(exc))
            except Exception:
                emit('error','Не удалось запустить SteamCMD. Проверьте сеть, доступ к папке и повторите попытку.')
        QThreadPool.globalInstance().start(run)

    @Slot()
    def install(self):
        if self.session or self.data['state']=='installing':
            return
        self.exe = steam_setup.directory()/'steamcmd.exe'
        def prepare(emit):
            path = steam_setup.install(steam_setup.directory())
            steam_setup.initialize(path)
            emit('ready')
        self._work('installing',prepare)

    @Slot(QUrl)
    def selectFile(self, url):
        if not url.isLocalFile() or self.session or self.data['state']=='installing':
            return
        self.exe = Path(url.toLocalFile())
        self._set('ready' if self.exe.is_file() else 'missing')

    @Slot(str)
    def login(self, account):
        if self.session or self.data['state']=='installing':
            return
        try:
            session = Session(self.exe,account.strip())
        except ValueError as exc:
            self._set('error',str(exc))
            return
        self.session = session
        def connect(emit):
            steam_setup.verify(session.exe)
            if session.stop.is_set():
                return
            term = Terminal(session.exe,['+login',session.account])
            keep = False
            try:
                keep = session.authenticate(term, emit)
                if keep and not session.stop.is_set():
                    emit('connected')
            finally:
                if not keep or session.stop.is_set():
                    session.close()
        self._work('connecting',connect)

    @Slot(str)
    def submit(self, value):
        state = self.data['state']
        if self.session and state in ('password','guard'):
            self._set('connecting')
            try:
                self.session.answers.put_nowait((state,value))
            except Full:
                self.cancel()

    @Slot()
    def cancel(self):
        if self.data['state']=='installing':
            return
        self.serial += 1
        self.check.stop()
        session, self.session = self.session, None
        if session:
            session.stop.set()
            if session.authenticated:
                session.close()
        self._set('ready' if self.exe.is_file() else 'missing')

    def shutdown(self):
        if self.data['state']=='installing':
            self.serial += 1
        else:
            self.cancel()
