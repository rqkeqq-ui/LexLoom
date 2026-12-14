"""First-run wizard. Only the last explicit action commits the settings."""
from __future__ import annotations

from pathlib import Path
from concurrent.futures import Future

from PySide6.QtCore import Slot, QUrl, QThreadPool, Signal, QTimer
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWidgets import QDialog, QFileDialog, QVBoxLayout

from ck3loc.core import i18n, settings, steam
from ck3loc.core.installations import find_installations
from ck3loc.core.profiles import PROFILES
from .first_run import CK3_LANG_TITLES
from .shell_status import uses_dark
from .window_style import application_icon, system_frame


_EXAMPLE = {
    'english': 'Kingdom', 'french': 'Royaume', 'german': 'Königreich',
    'spanish': 'Reino', 'russian': 'Королевство', 'simp_chinese': '王国',
    'korean': '왕국', 'polish': 'Królestwo', 'japanese': '王国',
}


class Welcome(QDialog):
    results = Signal('QVariantMap')

    def __init__(self):
        super().__init__()
        self.setWindowTitle("LexLoom")
        self.setWindowIcon(application_icon())
        self.resize(864,513)
        self.setMinimumSize(710,490)
        if QQuickStyle.name() != "Basic":
            QQuickStyle.setStyle("Basic")
        self.quick = QQuickWidget(self)
        self.quick.setResizeMode(QQuickWidget.SizeRootObjectToView)
        self.initial_language = i18n.current_language()
        languages = list(i18n.UI_LANGUAGES)
        selected = i18n.system_language()
        cfg = settings.load()
        self.cfg = cfg
        self.extra = {key:list(paths) for key,paths in (cfg.get('extra_mod_folders') or {}).items()}
        self.poll = QTimer(self,interval=60)
        self.poll.timeout.connect(self._checked)
        selected = cfg.get('ui_lang') or selected
        from ck3loc.core.community_db import workshop_page_url
        data = dict(first=not cfg.get('ui_lang'), game=cfg.get('game','ck3'),
                    source=cfg['source_lang'],target=cfg['target_lang'],provider=cfg['provider'],
                    folders=dict(cfg.get('folders') or {},ck3=cfg.get('local_mods_path','')),
                    extra=self.extra, databaseUrl=workshop_page_url(),community=cfg['community_db_enabled'],
                    write=cfg['write_mode'],dark=uses_dark(cfg['theme']),games=list(PROFILES),names=[p.name for p in PROFILES.values()],
                    languages=languages,titles=[i18n.UI_LANGUAGES[code][0] for code in languages],
                    targets=[i18n.ck3_language_for(code) for code in languages],
                    selected=languages.index(selected) if selected in languages else 0,codes=list(CK3_LANG_TITLES),
                    labels=list(CK3_LANG_TITLES.values()), examples=[_EXAMPLE[k] for k in CK3_LANG_TITLES],
                    savedSteam=cfg.get("steam_path") or "", steam=cfg.get('steam_path') or str(steam.find_steam_root() or ''),
                    gamesPath=cfg['games_path'])
        ctx = self.quick.rootContext()
        ctx.setContextProperty('wizard',self)
        ctx.setContextProperty('config',data)
        self.quick.setSource(QUrl.fromLocalFile(str(Path(__file__).parent/'qml/Welcome.qml')))
        if not self.quick.rootObject():
            raise RuntimeError('\n'.join(e.toString() for e in self.quick.errors()))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(self.quick)

    def showEvent(self, event):
        super().showEvent(event)
        system_frame(self)

    @Slot(str,str,result=str)
    def label(self, locale, text):
        if locale != i18n.current_language():
            i18n.set_language(locale)
        return i18n.tr(text)

    def reject(self):
        i18n.set_language(self.initial_language)
        super().reject()

    @Slot(str,result=str)
    def folder(self, current):
        return QFileDialog.getExistingDirectory(self,self.windowTitle(),current) or current

    @Slot(str,str,result=bool)
    def addRoot(self, game: str, folder: str) -> bool:
        if game not in PROFILES or not folder or not Path(folder).is_dir():
            return False
        path = str(Path(folder).resolve())
        roots = self.extra.setdefault(game,[])
        if path in roots:
            return False
        roots.append(path)
        return True

    @Slot(str,int)
    def removeRoot(self, game: str, index: int) -> None:
        roots = self.extra.get(game,[])
        if 0<=index<len(roots):
            roots.pop(index)

    @Slot(str,result='QVariantList')
    def resetFolders(self, game: str) -> list:
        saved = self.cfg.get('extra_mod_folders') or {}
        if game in saved:
            self.extra[game] = list(saved[game])
        else:
            self.extra.pop(game,None)
        return self.paths(game)

    @Slot(str,result='QVariantList')
    def paths(self, game: str) -> list:
        return list(self.extra.get(game,[]))

    @Slot()
    def _checked(self):
        if self.future.done():
            self.poll.stop()
            self.results.emit(self.future.result())

    @Slot(str,str,str,str,str)
    @Slot(str,str,str,str,str,str)
    def probe(self, game, root, local, source, target, games_path=None):
        from ck3loc.core.community_db import discover_community_database
        from .shell_status import community_summary
        if game not in PROFILES:
            return
        # Workers never retain the dialog or emit a signal on a destroyed QML context.
        self.future = future = Future()
        self.poll.start()
        if games_path is None:
            games_path = self.cfg['games_path']
        game_paths = self.cfg['game_install_paths']
        def read():
            try:
                steam_root = steam.find_steam_root(Path(root) if root else None)
                found = find_installations(steam_root, games_path, game_paths)
                installs = {key: str(install.roots[0]) for key, install in found.items() if install.roots}
                archives = {key: str(install.archive) for key, install in found.items() if install.archive}
                dirs = steam.workshop_content_dirs(Path(root),PROFILES[game].app_id) if root else []
                summary = dict(state='unsupported',terms=0)
                if game=='ck3':
                    result = discover_community_database(content_dirs=dirs)
                    summary = community_summary(result,source,target)
                    if not root or not Path(root).is_dir():
                        summary.update(state='offline')
                data = dict(installs=installs, archives=archives, workshop=[str(p) for p in dirs], **summary,
                            unavailable=any(path and not Path(path).expanduser().is_dir() for path in (local, games_path)))
            except (OSError,ValueError):
                data = dict(state='invalid',terms=0,installs={},archives={},workshop=[])
            future.set_result(data)
        QThreadPool.globalInstance().start(read)

    @Slot(str,str,str,result=str)
    def check(self, game, root, local):
        if game not in PROFILES:
            return ''
        folders = steam.workshop_content_dirs(Path(root),PROFILES[game].app_id) if root else []
        count = sum(1 for path in folders for child in path.iterdir() if child.is_dir())
        mods = Path(local) if local else None
        found = sum(1 for child in mods.iterdir() if child.is_dir()) if mods and mods.is_dir() else 0
        return f'Steam Workshop     {count}           {i18n.tr("Локальные моды")}     {found}'

    @Slot(str,str,str,str,str,str,str,bool,str,int)
    @Slot(str,str,str,str,str,str,str,bool,str,int,str)
    def finish(self, game: str, ui: str, source: str, target: str, root: str,
               local: str, write: str, community: bool, provider: str = '',
               completed: int = 5, games_path: str | None = None) -> None:
        if game not in PROFILES or ui not in i18n.UI_LANGUAGES or (completed >= 3 and source == target):
            return
        values = dict(game=game, ui_lang=ui)
        if not self.cfg['ui_lang']:
            values.update(community_db_prompt_enabled=False, community_db_enabled=False)
        if completed >= 2:
            folders = settings.get('folders') or {}
            folders[game] = local
            values.update(steam_path=root, folders=folders, extra_mod_folders=self.extra)
            if games_path is not None:
                values['games_path'] = games_path.strip()
            if game == 'ck3':
                values['local_mods_path'] = local
        if completed >= 3:
            values.update(source_lang=source, target_lang=target, write_mode=write)
        if completed >= 4 and game == 'ck3':
            values.update(community_db_enabled=community, community_db_prompt_enabled=False)
        if completed >= 5:
            if provider in ('google_free','bing_free','yandex_free','chatgpt','openai','external_llm'):
                values['provider'] = provider
            if not self.cfg['ui_lang']:
                values['show_covers_in_list'] = True
        settings.save(values)
        i18n.set_language(ui)
        self.accept()
