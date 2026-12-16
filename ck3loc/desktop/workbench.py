"""LexLoom desktop shell and QML workspace."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, QTimer, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox

from ck3loc.core import db, settings
from ck3loc.core.i18n import tr
from .quick_model import Workspace
from .preferences import Preferences
from .steam_account import SteamAccount
from .theme import stylesheet
from .window_style import application_icon, system_frame

HERE = Path(__file__).parent
TITLE = "LexLoom"


class Workbench(QMainWindow):
    def __init__(self):
        super().__init__()
        cfg = settings.load()
        game = cfg.get('game','ck3')
        if db.database_path(game).exists():
            db.connect(game=game).close()
        self.setWindowTitle(TITLE)
        self.setWindowIcon(application_icon())
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.sync_frame)
        self.setMinimumSize(980,640)
        screen = self.screen().availableGeometry()
        self.resize(min(screen.width()-32,1600),min(screen.height()-60,1200))
        self.bridge = Workspace(self)
        self.steam = SteamAccount(self)
        self.bridge.steam = self.steam
        self.steam.changed.connect(self.bridge.steamChanged)
        self.preferences = Preferences(self.bridge,self)
        self.bridge.requested.connect(self.command)
        from .direct_workshop import DirectWorkshop
        self.community = DirectWorkshop(self.bridge, self)
        self.bridge.workshopRequested.connect(self.community.request)
        if not QQuickStyle.name() == 'Basic':
            QQuickStyle.setStyle('Basic')
        self.quick = QQuickWidget(self)
        self.quick.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self.quick.engine().addImageProvider('covers',self.bridge.covers)
        context = self.quick.rootContext()
        context.setContextProperty('bridge',self.bridge)
        from .term_transfer import TermTransfer
        self.term_transfer = TermTransfer(self.bridge, self)
        context.setContextProperty('termTransfer',self.term_transfer)
        context.setContextProperty('workshopAccount',self.community)
        context.setContextProperty('preferences',self.preferences)
        context.setContextProperty('steamAccount',self.steam)
        from .project_tasks import TaskController
        self.tasks = TaskController(self.bridge, self)
        context.setContextProperty('tasks',self.tasks)
        context.setContextProperty('modList',self.bridge.mods_model)
        context.setContextProperty('lineList',self.bridge.line_model)
        self.quick.setSource(QUrl.fromLocalFile(str(HERE/'qml/Main.qml')))
        if not self.quick.rootObject():
            raise RuntimeError('\n'.join(e.toString() for e in self.quick.errors()))
        self.setCentralWidget(self.quick)
        self.quick.setFocus()
        self.bridge.choose(game)
        self.community.restore_on_start()
        QGuiApplication.instance().applicationStateChanged.connect(self._steam_focus)

    def _steam_focus(self, state):
        from PySide6.QtCore import Qt
        if state == Qt.ApplicationActive:
            self.bridge.check_subscriptions()

    @Slot()
    def sync_frame(self):
        system_frame(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.sync_frame()

    @Slot(str)
    def command(self, name):
        try:
            self._command(name)
        except Exception as exc:
            self.bridge.note(exc)

    def _command(self, name):
        b = self.bridge
        state = b.state
        game, key = state['game'], state['active']
        theme = 'dark' if state['dark'] else 'light'
        if name == 'theme':
            self.setStyleSheet(stylesheet(theme))
            self.preferences.sync()
        elif name == 'compact':
            self.preferences.sync()
        elif name == 'wizard' and not state['busy']:
            from .welcome import Welcome
            before = settings.load()
            wizard = Welcome()
            if wizard.exec():
                after = settings.load()
                changes = {k:v for k,v in after.items() if before.get(k)!=v}
                self.preferences.sync()
                if after.get('game')!=game:
                    b._data.update(source=after['source_lang'],target=after['target_lang'])
                    b.choose(after['game'])
                    for field in ('source_lang','target_lang','steam_path','folders','local_mods_path','extra_mod_folders'):
                        changes.pop(field,None)
                b.preferencesChanged(changes)
                b.command('home')
            wizard.deleteLater()
        elif name == 'folder':
            if state['busy']:
                b.note(tr('Дождитесь сохранения'))
                return
            path = QFileDialog.getExistingDirectory(self,tr('Папка модов'))
            if path:
                folders = settings.get('folders') or {}
                old = settings.get('local_mods_path') if game=='ck3' else folders.get(game)
                if old and Path(old).expanduser().resolve()==Path(path).resolve():
                    return
                folders[game] = path
                change = dict(folders=folders)
                if game == 'ck3':
                    change['local_mods_path'] = path
                settings.save(change)
                self.preferences.sync()
                b.preferencesChanged(change)
        elif name == 'openFolder':
            QDesktopServices.openUrl(QUrl.fromLocalFile(state['path']))
        elif name == 'workshop':
            if key.isdecimal() and b.mods[key].source == 'workshop':
                QDesktopServices.openUrl(QUrl('https://steamcommunity.com/sharedfiles/filedetails/?id='+key))
        elif name == 'updates':
            self.updates.check(manual=True)
        elif key and name in ('write', 'verify'):
            self._project(name, key, theme)
        elif game != 'ck3':
            b.note(tr('Для этой игры доступны библиотека и ручные правки.'))
        elif name == 'communityPage':
            from ck3loc.core.community_db import workshop_page_url
            QDesktopServices.openUrl(QUrl(workshop_page_url()))
        elif name == 'reviewSaved' and state['section']=='drafts' and b.record_parent:
            self.tasks.open(name, '')
        elif name in ('reviewBulk','importMany','reviewAgent'):
            self.tasks.open(name, '')
        elif key and name in ('reviewQuick','export','import','remove'):
            self._project(name,key,theme)

    def _project(self,name,key,theme):
        self.tasks.open(name,key)

    def closeEvent(self,event):
        if self.preferences.login_token:
            self.preferences.login_token.cancel()
        if self.tasks.task:
            if not self.tasks.task.token.cancelled:
                self.tasks.task.closing = True
            self.tasks.task.token.cancel()
        if self.tasks.shutdown() or self.bridge.state['busy'] or self.bridge.state['uploading']:
            QTimer.singleShot(200,self.close)
            event.ignore()
            return
        self.community.disconnect_session()
        self.steam.shutdown()
        self.bridge.save_patch_queue()
        self.bridge.cancel_patch_requests()
        self.bridge.stop.set()
        self.bridge.timer.stop()
        # Release the scene on the GUI thread while its context objects still exist.
        self.quick.setSource(QUrl())
        self.quick.deleteLater()
        super().closeEvent(event)
