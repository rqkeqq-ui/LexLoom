"""Qt adapter for the library and editor. Workers send immutable snapshot results."""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import replace
from itertools import islice
from pathlib import Path
import sqlite3
import time
from threading import Event

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, Property, Qt,
                            QThreadPool, QTimer, Signal, Slot)
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQuick import QQuickImageProvider

from ck3loc import __version__
from ck3loc.app import patch_resume, publication, workshop_requests
from ck3loc.app.details import choose_link, compare_patch, configure, describe, translation_links
from ck3loc.app.operations import (SelectionChanged, check_connection, connection, execute,
                                   matches_text, save_selection)
from ck3loc.app.records import change_term, records, refresh_community, review_action, saved_job, SECTIONS
from ck3loc.app.library import Library, ScanQueue
from ck3loc.app.projects import Line, ProjectView, edit, project_view
from ck3loc.app.queries import coverage_group, patch_summary, set_hidden, sort_value
from ck3loc.core import i18n, settings
from ck3loc.core.i18n import tr
from ck3loc.core.profiles import PROFILES
from ck3loc.core.tokens import tokenize, validate_translation
from ck3loc.infra.playsets import read_playsets
from .browser_assets import decode_cover, fetch_thumbnail, png_bytes, publication_cover, thumbnail, workshop_artwork
from .record_list import CONTINUOUS, RecordList
from .shell_status import cache_banner, community_summary, game_tiles, uses_dark


def _bundle_message(receipt: str, bundle: dict) -> str:
    labels = dict(database='Community Database', original=tr('Оригинал'), tags=tr('Метки Workshop'),
                  gallery=tr('Галерея'), visibility=tr('Видимость'), owner=tr('Аккаунт Steam'))
    missing = [labels[key] for key in bundle['missing'] if key in labels]
    if bundle['state']=='confirmed' and not bundle['missing']:
        return tr('Готово. Steam подтвердил настройки публикации.')+' ID '+receipt
    status = tr('Частично') if bundle['state']=='partial' else tr('Нет подтверждения')
    return ('ID '+receipt+'    '+status+('    '+', '.join(missing) if missing else '')+'\n'
            +tr('Проверьте настройки в управлении Workshop. Не отправляйте пакет повторно.'))


class Covers(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQuickImageProvider.Image)
        self.images = {}

    def requestImage(self, id, size, requestedSize):
        image = self.images.get(id.partition('?')[0], QImage())
        size.setWidth(image.width())
        size.setHeight(image.height())
        return image


class ModList(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.items = []
        self.positions = {}

    def roleNames(self):
        return {Qt.UserRole: b'modInfo'}

    @Slot(str, result=int)
    def rowForId(self, key: str) -> int:
        return self.positions.get(key, -1)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role):
        if role == Qt.UserRole and 0 <= index.row() < len(self.items):
            return self.items[index.row()]

    def cover(self, key, url):
        i = self.positions.get(key)
        if i is not None and self.items[i]['cover'] != url:
            self.items[i] = dict(self.items[i],cover=url)
            self.dataChanged.emit(self.index(i),self.index(i),[Qt.UserRole])

    def update(self, items):
        positions = {item['id']:i for i,item in enumerate(items)}
        if list(self.positions) != list(positions):
            # Progressive discovery is an ordered merge. Keep existing delegates alive.
            if [key for key in positions if key in self.positions] != list(self.positions):
                self.beginResetModel()
                self.items = items
                self.positions = positions
                self.endResetModel()
                return
            i = 0
            while i < len(items):
                if items[i]['id'] in self.positions:
                    i += 1
                    continue
                start = i
                while i < len(items) and items[i]['id'] not in self.positions:
                    i += 1
                self.beginInsertRows(QModelIndex(),start,i-1)
                self.items[start:start] = items[start:i]
                self.endInsertRows()
            self.positions = positions
        previous, self.items = self.items, items
        start = None
        for i, item in enumerate(items):
            if item != previous[i]:
                if start is None:
                    start = i
            elif start is not None:
                self.dataChanged.emit(self.index(start),self.index(i-1),[Qt.UserRole])
                start = None
        if start is not None:
            self.dataChanged.emit(self.index(start),self.index(len(items)-1),[Qt.UserRole])


LABELS = {'technical':'Не требует перевода', 'missing':'Нет перевода', 'placeholder':'Заглушка',
          'invalid':'Ошибка', 'translated':'Переведено', 'stale':'Устарело'}
ORIGINS = {'native':'Авторский','manual':'Ручной','external_mod':'Сторонний',
           'vanilla':'Ваниль','unknown':'Неизвестно','llm':'LLM','service':'Сервис'}
REVIEWS = {'approved':'Утверждено','reviewed':'Проверено','machine':'Не проверено'}
GROUPS = ('all','translated','remaining','missing','stale','external','errors','placeholder','technical')
REPORTS = (*SECTIONS,'sources','events','search','playsets','links','derived','inbox')
FILTERS = {
    'type': ['mod','patch'], 'source': ['steam','local'],
    'status': ['none','partial','full','technical','unknown'],
    'issue': ['clean','placeholder','stale','errors'],
    'visibility': ['shown','hidden'],
    'remaining': ['left','complete','empty','some','onlyPlaceholder','hasStale','skipEmpty','skipDone'],
}


def displayed_origin(line) -> str:
    return '' if line.category in ('technical','placeholder') else line.origin


def source_titles(view: ProjectView) -> str:
    return ', '.join(sorted({name or tr(ORIGINS.get(origin,origin)) for name,origin in view.sources}))


def displayed_review(line) -> str:
    if not line.target:
        return ''
    return line.review if line.review in REVIEWS else 'machine'


def line_data(line):
    origin = displayed_origin(line)
    return dict(key=line.key, text=line.text, target=line.target, file=line.file, line=line.line,
                previous=line.previous, category=line.category,
                status=tr('Совпадает с оригиналом' if line.matches('unchanged') else LABELS[line.category]),
                origin=tr(ORIGINS.get(origin,origin)) if origin else '—',
                provider=line.provider if origin else '', method=line.method, model=line.model,
                review=tr(REVIEWS.get(displayed_review(line),'—')),
                errors=', '.join(line.errors))


class LineList(QAbstractListModel):
    """Keep immutable domain rows. Only the viewport requests display dictionaries."""
    items = ()

    def __init__(self, parent):
        super().__init__(parent)
        self.marks: dict[str, Line] = {}

    def roleNames(self):
        return {Qt.UserRole: b'lineInfo'}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def data(self, index, role):
        if role == Qt.UserRole and 0 <= index.row() < len(self.items):
            line = self.items[index.row()]
            return dict(line_data(line), marked=line.key in self.marks)

    def update(self, items):
        if items is not self.items:
            self.beginResetModel()
            self.items = items
            self.endResetModel()


class Workspace(QObject):
    changed = Signal()
    progressChanged = Signal()
    received = Signal(int, str, str, object)
    requested = Signal(str)
    workshopRequested = Signal(list, str)
    backgroundRequested = Signal()

    @Slot(str)
    def openWorkshopItem(self, item_id: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from ck3loc.app.workshop_direct import queue
        from ck3loc.core.workshop_api import workshop_page_url

        try:
            queue([item_id])
        except ValueError as exc:
            self.note(exc)
            return
        if not QDesktopServices.openUrl(QUrl(workshop_page_url(item_id))):
            self.note(tr('Не удалось открыть страницу Workshop'))

    @Slot('QVariantList', str)
    def workshopAction(self, items, mode):
        from ck3loc.app.workshop_direct import queue
        try:
            self.workshopRequested.emit(queue(items), mode)
        except ValueError as exc:
            self.note(exc)

    def __init__(self, parent):
        super().__init__(parent)
        cfg = settings.load(default_covers=True)
        self.mods_model = ModList(self)
        self.line_model = LineList(self)
        self.record_model = RecordList(self)
        self.hub_retry = QTimer(self,interval=1000,singleShot=True)
        self.hub_retry.timeout.connect(self._resume_patch)
        self.workshop_timer = QTimer(self, interval=2500)
        self.workshop_timer.timeout.connect(self._check_downloads)
        self.applied_cursor = 0
        self.applied_since = time.time()
        self.checking_applied = False
        self.workshop_timer.timeout.connect(self._check_applied)
        self.audit_rows = []
        self.audit_english = []
        self.suspect_counts = Counter()
        self.audit_signature = None
        self.audit_busy = False
        self.journal_timer = QTimer(self, interval=30000)
        self.journal_timer.timeout.connect(self._check_journal)
        self.journal_timer.start()
        self.workshop_timer.start()
        self.item_retry = QTimer(self,interval=1000,singleShot=True)
        self.item_retry.timeout.connect(self._search_item)
        self.offers = deque()
        self.community_serial = 0
        if QGuiApplication.instance():
            QGuiApplication.styleHints().colorSchemeChanged.connect(self._system_theme)
        self.covers = Covers()
        self.fetching_games = set()
        self.fetch_covers = cfg.get('fetch_covers',True)
        self.art_serial = 0
        self.art_key = ''
        self.publication_art = ''
        self.publication_files = None
        self.workshop_serial = 0
        self.mine_serial = 0
        self.search_owned = set()
        self.workshop_plan = None
        self.generation = 0
        self.stop = Event()
        self.mods = {}
        self.views: dict[str, ProjectView] = {}
        self.refreshing = set()
        self.details_serial = 0
        self.report_serial = 0
        self.record_parent = ''
        self.undo_rows = []
        self.undo_keys = set()
        self.plan_serial = 0
        self.plan_ids = []
        self.plan_selection = None
        self.line_marks: dict[tuple, dict[str, Line]] = {}
        self.previous = None
        self.errors = {}
        self.notes = []
        self.notifications = {k:v for k,v in cfg.items() if k.startswith('notify_')}
        self.selected = set()
        self.drafts = {}
        self.current = None
        self.query = ''
        self.key_mode = False
        self.install = ''
        self.filters = {}
        self.playsets = {}
        self.playset = ''
        self.category = 0
        self.order = 'name'
        self.reverse = False
        self.anchor = ''
        self.finished = False
        self.queue = None
        self._order_cache = None
        self.repair_plan = None
        self._data = dict(repair={}, repairBusy=False, repairMessage='', audit={}, auditRunning=False, auditError='', suspectCount=0, auditRevision=0, game='',gameName='',repository=publication.REPOSITORY,databaseUrl=publication.DATABASE,
                          games=game_tiles(cfg.get('steam_path',''), config=cfg),
                          dark=uses_dark(cfg['theme']),compact=cfg.get('compact',False),version=__version__,
                          uiLang=i18n.current_language(),theme=cfg['theme'],updateReminder={},
                          community=dict(state='unchecked'),recordTotal=0,recordMatched=0,continuous=False,
                          collapsed=cfg.get('collapsed',False),showCovers=cfg.get('show_covers_in_list',True),
                          splitPatches=cfg.get('split_patches',True),dateFormat=cfg.get('date_format','dmy'),
                          coverageFormat=cfg.get('coverage_format','numbers'),
                          filters={},filterChoices=FILTERS,libraryPlan=False,
                          hubRows=[],hubLoading=False,hubSearching=False,hubPaused=False,hubNotice='',
                          hubCurrent='',hubDone=0,hubTotal=0,
                          records=[],section='',loadingRecords=False,recordQuery='',recordPage=0,moreRecords=False,
                          steamSearching=False,steamStatus='',workshopRequests=[],workshopLoading=False,
                          uploading=False,backgroundItem='',authorKey='',authorTab='',authorPage={},myPublications=[],mineLoading=False,
                          termEditing=False,historyMod='',advanced=False,undoSelected=0,publication={},patch={},offer={},
                          hubReturn=False,patchReturn=False,lookupFromHub=False,searchReturn=False,
                          plan={},planning=False,planError='',quickFailure='',planRows=[],planPage=0,planScope='',providers=[],
                          playsets=[],playset='',setName='',connection={},system='',agentSessions=[],sessionLoading=False,mcpReady=False,mcpChecking=False,
                          lookupId='',lookupName='',active='',name='',path='',totals=['—']*6,stats={},segments={},current=None,
                          selected=0,visible=0,lines=[],group='all',ready=0,found=0,complete=False,issues=[],message='',
                          provider=cfg['provider'],notes=0,category=0,tab=0,files=[],origins=[],
                          source=cfg['source_lang'],target=cfg['target_lang'],busy=False,outputPath='',
                          page=0,offset=0,count=0,pages=0,edited=False,order='name',reverse=False)
        self._reset_lines()
        self.received.connect(self._receive, Qt.QueuedConnection)
        self.timer = QTimer(self,interval=40,singleShot=True)
        self.timer.timeout.connect(self._publish)

    @Property('QVariantMap', notify=changed)
    def state(self):
        return self._data

    @Property(QObject, constant=True)
    def reportList(self):
        return self.record_model

    @Slot("Qt::ColorScheme")
    def _system_theme(self, scheme):
        if self.state['theme']=='system':
            self._emit(dark=scheme==Qt.ColorScheme.Dark)
            self.requested.emit('theme')

    def enqueue_offer(self, offer: dict) -> None:
        if offer['kind']=='community' and self.state['game']!='ck3':
            return
        if self.state['offer']:
            if self.state['offer']!=offer and offer not in self.offers:
                self.offers.append(offer)
        else:
            self._emit(offer=offer)

    @Slot()
    def checkCommunity(self):
        from .community_prompt import database_status
        self.community_serial += 1
        if self.state['game']!='ck3':
            self._emit(community=dict(state='unsupported'))
            return
        self._emit(community=dict(state='checking'))
        self._submit('communityStatus',str(self.community_serial),database_status)

    @Property('QVariantMap', notify=changed)
    def presentation(self) -> dict:
        # QML copies every nested list on notification. Keep complete plans in Python.
        data = self._data.copy()
        data.pop('lines', None)
        if data['system']!='patchHub' and not data['hubReturn']:
            data['hubRows'] = []
        if data['system']=='patchHub' or data['hubReturn']:
            members = self.playsets.get(self.playset,{}).get('entries')
            data['installedPatches'] = [
                dict(id=mid,name=self.mods[mid].name,steam=self.mods[mid].source=='workshop',**stats)
                for mid,stats in self.patch_stats.items()
                if mid in self.mods and mid not in self.hidden_mods and (members is None or mid in members)]
        if data['system']=='patchHub' or data['section']=='links':
            from ck3loc.app.collection import merge_candidates, rank_candidates
            owned = self.search_owned | {r['item'] for r in data['myPublications'] if r.get('ownerConfirmed')}
            if data['system']=='patchHub':
                entries = self.playsets.get(self.playset,{}).get('entries',{})
                groups = []
                for row in data['hubRows']:
                    local = [dict(p,active=entries.get(p['mod_id'],{}).get('enabled'))
                             for p in row.get('localPatches',[])]
                    matches = merge_candidates(row,local,row['matches'],owned, self.mods)
                    groups.append(dict(row,matches=matches,own=any(p['own'] for p in matches)))
                data['hubRows'] = sorted(groups,key=lambda g:not g['own'])
                data['hubExtras'] = self._hub_extras({r['id'] for r in groups},entries)
            elif data['system']=='records':
                mod = self.mods.get(data['lookupId'] or data['active'])
                ranked = rank_candidates(dict(modified=getattr(mod,'modified','')),data['records'],owned)
                # The details controller uses the original row index for linking.
                indices = {r['mod_id']:i for i,r in enumerate(data['records'])}
                data['records'] = [dict(r,row=indices[r['mod_id']]) for r in ranked]
        view = self.views.get(data['active'])
        linked = view.linked if view else ''
        data['linkedTitle'] = self.mods[linked].name if linked in self.mods else linked
        data.pop('issues')
        data['issueCount'] = view.diagnostic_count if view else None
        if data['plan']:
            projects = []
            for item in data['plan']['projects']:
                project = item.copy()
                project['outboundCount'] = len(project.pop('keys'))
                project['reuseCount'] = len(project.pop('reused'))
                projects.append(project)
            data['plan'] = dict(data['plan'],projects=projects)
        return data

    @Property('QVariantMap', notify=progressChanged)
    def progress(self):
        return {key:self._data[key] for key in (
            'ready','found','visible','complete','totals','category','selected','order','reverse')}

    @Slot(str,result=str)
    def translate(self, text):
        return tr(text)

    def _emit(self, **fields):
        self._data.update(fields)
        self.changed.emit()

    def note(self, message, category=''):
        self.notes.append(str(message))
        if category and not self.notifications.get('notify_'+category,True):
            self.changed.emit()
            return
        self._emit(message=str(message),notes=self.state['notes']+1)

    def _submit(self, kind, key, work, priority=0):
        epoch, stop, send = self.generation, self.stop, self.received.emit
        # A confirmed Workshop submission owns its captured profile and session.
        independent = kind == 'steamUpload'

        def run():
            if not independent and stop.is_set():
                return
            try:
                result = work()
            except Exception as exc:
                result = exc
            if independent or not stop.is_set():
                send(epoch,kind,key,result)

        QThreadPool.globalInstance().start(run,priority)

    @Slot()
    def loadGameImages(self):
        cfg = settings.load()
        tiles = game_tiles(cfg['steam_path'], config=cfg)
        if tiles != self.state['games']:
            self._emit(games=tiles)
        if not self.fetch_covers:
            return
        for row in self.state['games']:
            key = row['id']
            if not row['cover'] and (self.generation,key) not in self.fetching_games:
                self.fetching_games.add((self.generation,key))
                self._submit('gameImage',key,lambda k=key:cache_banner(k),-1)

    @Slot(str)
    def choose(self, game):
        if game not in PROFILES or self.state['repairBusy'] or self.state['busy'] or game == self.state['game']:
            return
        if game != self.state['game']:
            if game != 'ck3':
                self.offers = deque(offer for offer in self.offers if offer['kind'] != 'community')
                if self.state['offer'].get('kind') == 'community':
                    self._data['offer'] = self.offers.popleft() if self.offers else {}
            settings.set_value('game',game)
            self.hidden_mods = set((settings.get('hidden_mods') or {}).get(game,[]))
            self.query = ''
            self.selected.clear()
            self.playsets.clear()
            self.playset = self.install = ''
            self.filters = {}
            self._data.update(filters={},libraryPlan=False)
            self.order, self.reverse = 'name', False
            self._data.update(playsets=[],playset='',setName='',connection=connection(game),mcpReady=False)
            self.category = 0
            self._data.update(active='',game=game,gameName=PROFILES[game].name,appId=PROFILES[game].app_id,tab=0,category=0)
            self._reset_lines()
        self._start_scan()

    @Slot()
    def refresh(self):
        if self.state['system']=='patch':
            if not self.state['loadingRecords'] and self.state['patch'].get('id'):
                self.refreshMod(self.patch_key)
            return
        if self.state['system'] in ('publication','task'):
            return
        if self.state['active']:
            self.refreshMod(self.state['active'])
            return
        if self.state['busy'] or not self.state['complete']:
            return
        self._start_scan()

    @Slot(str)
    def refreshMod(self, key: str) -> None:
        self.reconcile({key}, disk=True)

    def reconcile(self, keys, *, disk=False):
        if self.state['busy']:
            return
        self.refreshing = self.views.keys() & keys
        if not self.refreshing:
            return
        library = self.library
        self._emit(busy=True)
        self._publish()
        snapshots = {mid:view.snapshot for mid,view in self.views.items()}
        for key in self.refreshing:
            path = self.mods[key].path
            snapshot = self.views[key].snapshot
            if key == self.state['active'] and disk:
                self.previous = snapshot
            def read(mid=key, folder=path, old=snapshot, mod=self.mods[key]):
                current = library.refresh_metadata(mod) if disk else mod
                return current, project_view(mid, library.read(folder) if disk else old,snapshots.get), disk
            self._submit('reconcile', key, read, 3)

    def check_subscriptions(self):
        if (self.state['system'] != 'patchHub' or self.state['hubSearching']
                or not self.library or self.library.profile.id != 'ck3' or not self.library.vanilla
                or self.checking_subscriptions or self.stop.is_set()):
            return
        from ck3loc.infra.steam_catalog_client import subscriptions
        self.checking_subscriptions = True
        self._submit('subscriptions','',subscriptions)

    def _check_applied(self):
        if (self.checking_applied or not self.library or self.stop.is_set()
                or not self.state['complete'] or self.state['busy']):
            return
        from ck3loc.app.session_apply import applied_changes
        library, cursor, since = self.library, self.applied_cursor, self.applied_since
        self.checking_applied = True
        self._submit('appliedChanges','',lambda: applied_changes(library,cursor,since))

    def _check_downloads(self):
        if (not self.library or not self.state['complete'] or self.state['busy']
                or self.state['active'] or self.state['system'] not in ('', 'patchHub')
                or self.state['hubLoading'] or self.polling_downloads or self.stop.is_set()):
            return
        from ck3loc.app.workshop_changes import changes
        self.polling_downloads = True
        library, known, previous = self.library, self.mods.copy(), self.workshop_stamps
        stop = self.stop
        self._submit('downloads', '', lambda: changes(library, known, previous, stop.is_set))

    def _start_scan(self):
        self.polling_downloads = False
        self.checking_subscriptions = False
        self._data['clientSubscriptions'] = []
        self.workshop_stamps = None
        self._data.update(hubReturn=False,patchReturn=False,lookupFromHub=False,searchReturn=False)
        self.return_patch = None
        self.search_owned.clear()
        self._data.update(myPublications=[],mineLoading=False,authorKey='',authorTab='',authorPage={},lookupId='',lookupName='')
        self._data.update(workshopRequests=[],workshopLoading=False)
        self.hub_serial = getattr(self,'hub_serial',0)+1
        self.hub_pending = deque()
        self.cancel_patch_requests()
        self.hub_restore_checked = False
        self.hub_rematch = False
        self.item_retry.stop()
        self._data.update(hubRows=[],hubLoading=False,hubSearching=False,hubPaused=False,hubNotice='',
                          hubCurrent='',hubDone=0,hubTotal=0)
        if self.state['system']=='patchHub':
            self._data['system'] = ''
        self.match_pending = False
        self.match_dirty = True
        self.term_counts = {}
        self.patch_stats = {}
        self.patch_counts = {}
        self.term_index = None
        self.pair_base = None
        self.timer.stop()
        self._order_cache = None
        self._row_cache = {}
        self._row_context = None
        self._data['historyMod'] = ''
        self.undo_rows = []
        self.undo_keys.clear()
        self.stop.set()
        self._data['mcpChecking'] = False
        self.stop = Event()
        self.generation += 1
        self.audit_rows = []
        self.audit_english = []
        self.suspect_counts = Counter()
        self.audit_signature = None
        self.audit_busy = False
        self.repair_plan = None
        self._data.update(repair={}, repairBusy=False, repairMessage='', audit={}, auditRunning=False, auditError='', suspectCount=0,
                          auditRevision=self._data['auditRevision'] + 1)
        self.applied_cursor = 0
        self.applied_since = time.time()
        self.checking_applied = False
        if self.state['system'] in ('quick','bulk'):
            self._data.update(system='',plan={},planning=False,planRows=[],planError='')
        if self.state['system'] in ('records','patch','publication','task'):
            self._data.update(system='',records=[],loadingRecords=False,section='',recordQuery='')
        self.library = None
        key = self.state['active']
        self.previous = self.views[key].snapshot if key in self.views else None
        self.queue = None
        self.finished = False
        self.mods.clear()
        self.views.clear()
        self.linked_mods = set()
        self.providers = {}
        self.dates = {}
        self.errors.clear()
        self.covers.images.clear()
        self.cover_queue = deque()
        self.cover_versions = {}
        self.cover_attempts = set()
        self.download_queue = deque()
        self.download_workers = 0
        self.cover_workers = 0
        self.mods_model.update([])
        self.restore = self.current.key if self.current else ''
        self.current = None
        self._emit(current=None,lines=[],stats={},segments={},issues=[],files=[],origins=[],info={},
                   ready=0,found=0,visible=0,complete=False,count=0,totals=['—']*6,message='')
        self.progressChanged.emit()
        game = self.state['game']
        self._submit('library','',lambda: Library.installed(game))
        self._submit('playsets','',lambda: read_playsets(game))
        self.checkCommunity()

    def _discover(self, library):
        epoch, stop, send = self.generation, self.stop, self.received.emit
        self.library = library
        self.queue = queue = ScanQueue(library,stop)
        self._check_journal()
        self.discovered = ids = []

        def discover():
            warnings = []
            for mod in queue.discover(warnings.append):
                if stop.is_set():
                    break
                ids.append(mod.mod_id)
                send(epoch,'mod',mod.mod_id,mod)
            return warnings

        self._submit('found','',discover,4)
        self._submit('game','',lambda: library.index_game(stop.is_set),-2)

    def _reader(self):
        queue, epoch, send = self.queue, self.generation, self.received.emit
        ids = self.discovered

        def consume():
            for i, snapshot in queue.consume():
                if queue.stop.is_set():
                    return
                mod_id = ids[i]
                try:
                    view = snapshot if isinstance(snapshot,Exception) else project_view(mod_id,snapshot)
                except Exception as exc:
                    view = exc
                send(epoch,'view',mod_id,view)
        self._submit('worker','',consume,2)

    def _thumbnail_url(self, key):
        image = f'{self.generation}/{key}'
        version = self.cover_versions.get(key,0)
        if image not in self.covers.images:
            return ''
        return 'image://covers/'+image+(f'?v={version}' if version else '')

    def _next_download(self):
        if self.download_workers < 2 and self.download_queue:
            key,mod = self.download_queue.popleft()
            cache = self.library.cache
            self.download_workers += 1
            self._submit('download',key,lambda: fetch_thumbnail(mod,cache,enabled=True),-1)

    def _next_cover(self):
        if self.cover_workers < 2 and self.cover_queue:
            key, mod, version = self.cover_queue.popleft()
            self.cover_workers += 1
            cache = self.library.cache
            self._submit('cover',key,lambda: (*thumbnail(mod,cache,1.5),version),1)

    def _load_art(self, key):
        self.art_serial += 1
        serial, mod, cache = self.art_serial, self.mods[key], self.library.cache
        self._submit('art',key,lambda: (serial,decode_cover(mod,cache)[0]),4)

    @Slot(int,str,str,object)
    def _receive(self, epoch, kind, key, result):
        if epoch != self.generation or self.stop.is_set():
            if kind == 'steamUpload':
                self._emit(uploading=False)
            return
        if kind == 'repairProgress':
            self._data['pollingRepair'] = False
            if (self.repair_plan and not isinstance(result, Exception)
                    and self.repair_plan['session_id'] == result['session_id']):
                self._data['repairProgress'] = f"{result['done']} / {result['outbound']}"
            return
        if kind == 'repairCancel':
            return
        if kind in ('repairPreview', 'repairApply'):
            if kind == 'repairPreview' and not isinstance(result, Exception):
                self.repair_plan = result
                info = {k:result[k] for k in ('session_id','total','outbound','local','model','initial_batches')}
                info['outputs'] = [p['name']+' • '+tr('В мод' if result['destinations'][p['id']]=='in_mod' else 'Патч')
                                   for p in result['projects'] if p['id'] in result['destinations']]
                self._emit(repairBusy=False, repair=info)
                return
            plan, self.repair_plan = self.repair_plan, None
            if isinstance(result, Exception):
                message = (tr('Нет строк для перевода') if str(result)=='No translation needed'
                           else tr('Ошибка')+' • '+str(result))
            else:
                message = (tr('Применено')+' '+str(result['applied'])+' • '+tr('Файлы')
                           +' '+str(result['files']))
            self._emit(repairBusy=False, repair={}, repairMessage=message)
            if plan:
                self.reconcile(set(plan['destinations']), disk=True)
                self._check_journal(force=True)
            return
        if kind == 'gameAudit':
            self.audit_busy = False
            if isinstance(result, Exception):
                self._emit(auditRunning=False, auditError=str(result))
            else:
                summary, self.audit_rows = result
                self._emit(auditRunning=False, auditError='', audit=summary,
                           auditRevision=self._data['auditRevision'] + 1)
            return
        if kind == 'appliedChanges':
            self.checking_applied = False
            if not isinstance(result,Exception) and not self.state['busy']:
                self.applied_cursor, changed = result
                if changed:
                    self.reconcile(changed)
            return
        if kind == 'subscriptions':
            self.checking_subscriptions = False
            self._emit(clientSubscriptions=result if isinstance(result,list) else [])
            return
        if kind == 'downloads':
            self.polling_downloads = False
            if (isinstance(result, Exception) or self.state['busy'] or self.state['active']
                    or self.state['system'] not in ('', 'patchHub') or self.state['hubLoading']):
                return
            self.workshop_stamps, added, removed = result
            if not added and not removed:
                return
            if self.state['hubSearching']:
                # Keep the active queue and its current request intact.
                removed.difference_update(self.hub_pending)
                removed.discard(self.state['hubCurrent'])
            for mid in removed:
                self.selected.discard(mid)
                self.linked_mods.discard(mid)
                for table in (self.mods,self.views,self.errors,self._row_cache,self.dates,self.providers):
                    table.pop(mid,None)
            for mod, view in added:
                mid = mod.mod_id
                self.mods[mid] = mod
                self.errors.pop(mid,None)
                self._receive(epoch,'view',mid,view)
                version = self.cover_versions.get(mid,0)+1
                self.cover_versions[mid] = version
                self.cover_queue.append((mid,mod,version))
            self._next_cover()
            self.match_dirty = True
            self._publish()
            self.changed.emit()
            return
        if kind == 'translationFolder':
            if key in self.mods and not isinstance(result, Exception):
                self._open_library_folder(Path(self._output_path(result, key)), translation=True)
            else:
                self.note(tr('Папка перевода не найдена'))
            return
        if kind=='gameImage':
            self.fetching_games.discard((epoch,key))
            if isinstance(result,str) and result:
                self._emit(games=[dict(row,cover=result) if row['id']==key else row
                                  for row in self.state['games']])
            return
        if kind=='repair':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
                return
            self.note(tr('Исправления сохранены в проекте'),'translation')
            kind = 'view'
        if kind=='author':
            if (self.state['system']=='patchHub' and key==str(self.report_serial)):
                self._emit(authorPage=dict(error=str(result)) if isinstance(result,Exception) else result)
            return
        if kind in ('mineReview','mineCommit'):
            if self.state['system']=='patchHub' and key==str(self.mine_serial):
                if isinstance(result,Exception):
                    self._emit(mineLoading=False,authorReview={},hubNotice=tr('Не удалось проверить связь. Повторите синхронизацию Steam.'))
                elif kind=='mineReview':
                    self._mine_review = result
                    self._emit(mineLoading=False,authorReview={k:result.get(k,'') for k in ('id','item','title','name')})
                else:
                    if result['state']=='detached':
                        self._mine_inventory['cards'][result['item']]['missingOriginal'] = ''
                    self.myPatches(False)
            return
        if kind in ('mine','mineLocal'):
            if self.state['system']=='patchHub' and key==str(self.mine_serial):
                self._mine_pending = False
                if isinstance(result,Exception):
                    self._emit(mineLoading=False,hubNotice=tr('Не удалось проверить доступ'))
                else:
                    rows,art,inventory = result
                    self._mine_inventory = inventory
                    self._mine_library = self.library
                    for row in rows:
                        mid = row['id']
                        if mid in art:
                            image_id = f'mine/{epoch}/{mid}'
                            self.covers.images[image_id] = art[mid]
                            row['cover'] = f'image://covers/{image_id}?v={key}'
                        else:
                            row['cover'] = self._thumbnail_url(mid)
                        view = self.views.get(mid)
                        if view and view.snapshot.complete:
                            row.update(eligible=view.summary['eligible'],translated=view.summary['translated'])
                    sync = (kind=='mineLocal' and inventory is None and bool(rows) and self._mine_auto
                            and settings.load().get('check_workshop_on_open',True))
                    notice = tr('Steam вернул неполный список публикаций.') if inventory and inventory['partial'] else ''
                    self._emit(mineLoading=sync,myPublications=rows,hubNotice=notice)
                    if sync:
                        self.myPatches(True)
            return
        if kind=='hubDates':
            if self.state['system']!='patchHub' or key!=str(self.hub_serial):
                return
            if isinstance(result,Exception):
                self._emit(hubLoading=False,hubNotice=str(result))
                return
            dates, count, ids = result
            rows = [dict(r,matches=[dict(m,modified=dates.get(m['mod_id'],m['modified']))
                                    for m in r['matches']]) if r['id'] in ids else r
                    for r in self.state['hubRows']]
            self._emit(hubLoading=False,hubRows=rows,
                       hubNotice=tr('Обновлено дат')+f'  {len(dates)} / {count}')
            return
        if kind in ('hub','hubSearch'):
            if key!=str(self.hub_serial) or (kind=='hub' and self.state['system']!='patchHub'):
                return
            if kind=='hub':
                if isinstance(result,Exception):
                    self._emit(hubLoading=False,hubNotice=str(result))
                else:
                    old = {r['id']:r for r in self.state['hubRows']}
                    for row in result:
                        row['cover'] = self._thumbnail_url(row['id'])
                        if row.get('warning'):
                            row['warning'] = tr(row['warning'])
                        previous = old.get(row['id'])
                        if previous and (previous['checked'] or previous.get('warning')):
                            row.update(matches=previous['matches'],checked=previous['checked'],
                                       warning=previous.get('warning',''))
                    self._emit(hubLoading=False,hubRows=result)
                    if self.state['complete'] and not self.hub_restore_checked:
                        self.hub_restore_checked = True
                        saved = patch_resume.load(self.library,self.playset,self.mods,result)
                        if saved:
                            self._begin_patch_search(**saved)
                return
            if isinstance(result,Exception):
                result = self.hub_current, [], [tr('Steam недоступен')]
            if isinstance(result,dict):
                result = self._accept_search(result)
            mid,matches,warnings = result
            if mid != self.hub_current:
                return
            from datetime import date
            if not warnings and (any(m['mod_id'] in self.mods for m in matches)
                                 or getattr(self.views.get(mid),'inferred',False)):
                self.hub_rematch = True
            warning = ' '.join(warnings)
            if warning:
                self.hub_failed += 1
            self._data['hubRows'] = [
                dict(r, matches=matches or (r['matches'] if warning else []),
                     searchedOn=r.get('searchedOn','') if warning else date.today().isoformat(),
                     checked=not warning, warning=warning)
                if r['id']==mid else r for r in self._data['hubRows']]
            if 'Steam ограничил частоту запросов' in warnings:
                self.hub_pending.appendleft(mid)
                self.hub_failed -= 1
            self._data['hubCurrent'] = ''
            self.save_patch_queue()
            self._next_patch()
            return
        if kind=='matched':
            self.match_pending = False
            if isinstance(result,Exception):
                self.note(result)
            elif not self.match_dirty and not self.state['busy']:
                result, self.term_index, counts, patches, self.patch_counts, self.audit_english = result
                counts_by_mod = Counter(mid for _, _, _, mid in self.audit_english)
                for mid in self.suspect_counts.keys() | counts_by_mod.keys():
                    if self.suspect_counts[mid] != counts_by_mod[mid]:
                        self._row_cache.pop(mid, None)
                self.suspect_counts = counts_by_mod
                self._emit(suspectCount=len(self.audit_english),
                           auditRevision=self._data['auditRevision'] + 1)
                for mid in self.patch_stats.keys() | patches.keys():
                    if self.patch_stats.get(mid)!=patches.get(mid):
                        self._row_cache.pop(mid,None)
                self.patch_stats = patches
                for mid in self.term_counts.keys() | counts.keys():
                    if self.term_counts.get(mid,0)!=counts.get(mid,0):
                        self._row_cache.pop(mid,None)
                self.term_counts = counts
                for mid,(old,view) in result.items():
                    if self.views.get(mid) is old:
                        self._receive(epoch,'matchedView',mid,view)
            else:
                self.match_dirty = True
            self._publish()
            return
        if kind=='link':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
                return
            result, self._data['info'] = result
            kind = 'view'
            self.changed.emit()
        if kind=='coverage':
            if isinstance(result,Exception):
                self.note(result)
                return
            previous, refreshed = result
            if self.views.get(key) is not previous:
                return
            kind, result = 'view', refreshed
        if kind=='communityStatus':
            if key==str(self.community_serial):
                self._emit(community=community_summary(result,self.state['source'],self.state['target']))
            return
        if kind=='communityOffer':
            if not isinstance(result,Exception) and result.state not in ('ready','disabled'):
                self.enqueue_offer(dict(kind='community',notes=tr('Не включайте базу в playset — она нужна только приложению.')))
            return
        if kind=='patch':
            if self.state['system']!='patch' or key!=str(self.report_serial):
                return
            if isinstance(result,Exception):
                self.command('home')
                self.note(result)
                return
            data, art = result
            if art is not None:
                self.covers.images['patch'] = art
                data['cover'] = f'image://covers/patch?{key}'
            self._emit(patch={**self.state['patch'],**data},loadingRecords=False)
            return
        if kind=='workshopQueue':
            if key==str(self.workshop_serial):
                if isinstance(result,Exception):
                    self._emit(workshopLoading=False,message=str(result))
                else:
                    self._emit(workshopRequests=result,workshopLoading=False)
            return
        if kind=='versions':
            if self._publication_key()==key:
                form = self.state['publication']
                if isinstance(result,Exception):
                    self._emit(publication=dict(form,fetchingTags=False),message=tr('Не удалось получить фильтр Steam'))
                else:
                    self._emit(publication=dict(form,versionOptions=result,fetchingTags=False),message='')
            return
        if kind=='steamUpload':
            self._data['uploading'] = False
            draft,message = result if not isinstance(result,Exception) else ({},str(result))
            if self._publication_key()==key:
                self._emit(busy=False,publication={**self.state['publication'],**draft},message=message)
            else:
                self._data['backgroundItem'] = draft.get('sentItem', '')
                self.note(message)
            return
        if kind=='inlinePublication':
            if (self.state['system']!='patchHub' or self.state['authorTab']!='publication'
                    or key!=str(self.report_serial) or not self.state['authorKey']):
                return
            if isinstance(result,Exception):
                self._emit(authorPage=dict(error=str(result)))
                return
            key = self.state['authorKey']
        if kind in ('publication','inlinePublication','package'):
            if kind!='inlinePublication':
                self._data['busy'] = False
            if isinstance(result,Exception):
                if kind=='publication' and self.state['system']=='publication':
                    self._data['system'] = ''
                self.note(result)
            elif kind in ('publication','inlinePublication'):
                form, image, art, self.workshop_plan = result
                self.publication_files = art.files if art else None
                self.covers.images.pop(self.publication_art+'/gallery',None)
                self.covers.images.pop(self.publication_art,None)
                self.publication_art = ''
                if image is not None:
                    self.publication_art = f'publish/{epoch}/{key}/{self.art_serial}'
                    self.covers.images[self.publication_art] = image
                if art:
                    self.covers.images[self.publication_art+'/gallery'] = art.wide
                    form['gallery'] = 'image://covers/'+self.publication_art+'/gallery'
                form['cover'] = 'image://covers/'+self.publication_art if self.publication_art else ''
                self._emit(publication=form)
            else:
                self._data['publication'].update(result)
                self.note(tr('Пакет подготовлен') if result.get('prepared') else tr('Черновик сохранён'))
            return
        if kind == 'art':
            if isinstance(result,Exception) or self.state['active']!=key or result[0]!=self.art_serial:
                return
            serial, image = result
            self.covers.images.pop(self.art_key,None)
            self.art_key = ''
            if image is not None:
                self.art_key = f'card/{epoch}/{key}/{serial}'
                self.covers.images[self.art_key] = image
            self._emit(cover='image://covers/'+self.art_key if self.art_key else '')
            return
        if kind=='download':
            self.download_workers = max(0,self.download_workers-1)
            self._next_download()
            if result is True and key in self.mods:
                self.cover_queue.appendleft((key,self.mods[key],self.cover_versions.get(key,0)))
                self._next_cover()
                if key==self.state['active']:
                    self._load_art(key)
            return
        if kind == 'cover':
            self.cover_workers = max(0,self.cover_workers-1)
            self._next_cover()
        if kind == 'discard':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
            else:
                self.note(tr('Неприменённые черновики удалены'))
                if key == str(self.report_serial) and self.state['section']=='drafts':
                    self.listRecords('jobs','',0)
            return
        if kind == 'term':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
            else:
                self.note(result or tr('Глоссарий обновлён'),'glossary')
                self.match_dirty = True
                self._publish()
                if key == str(self.report_serial) and self.state['section']=='glossary':
                    self.listRecords('glossary',self.state['recordQuery'],0)
            return
        if kind == 'pair':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
                self.changed.emit()
                return
            library, result = result
            if self.pair_base is None:
                self.pair_base = self.library,key,self.views[key]
            if library == self.pair_base[0]:
                self.pair_base = None
            self.library = library
            self.previous = None
            self._reset_lines()
            self._data.update(source=library.source,target=library.target)
            kind = 'view'
        refresh_patch = False
        if kind == 'reconcile':
            if key not in self.refreshing:
                return
            self.refreshing.remove(key)
            if not self.refreshing:
                self._emit(busy=False)
            if isinstance(result, Exception):
                self.note(result)
                self._publish()
                return
            mod,result,disk = result
            self.mods[key] = mod
            refresh_patch = disk and self.state['system']=='patch' and self.state['patch'].get('id')==key
            if disk:
                if self.state['active']==key:
                    self._data['name'] = mod.name
                    self._load_art(key)
                version = self.cover_versions.get(key,0)+1
                self.cover_versions[key] = version
                self.cover_queue.appendleft((key,mod,version))
                self._next_cover()
            kind = 'view'
        if kind=='agentSessions':
            self._emit(sessionLoading=False,agentSessions=[] if isinstance(result,Exception) else result['sessions'])
            if isinstance(result,Exception):
                self.note(result)
            elif key=='review' and self.state['system']=='mcp':
                self.command('inbox')
            return
        if kind in ('plan','planRows','continuePlan'):
            if key!=str(self.plan_serial) or self.state['system'] not in ('quick','bulk'):
                return
            if isinstance(result,Exception):
                message = str(result)
                if isinstance(result, SelectionChanged):
                    message = ' · '.join(map(tr, ('Конфликт', 'Обновить список', 'Снять выделение')))
                self._emit(planning=False,planError=message,plan={},planRows=[])
            elif kind=='plan':
                self._emit(planning=False,plan=result)
            elif kind=='planRows':
                self._emit(planning=False,planRows=result['rows'])
            else:
                self._emit(planning=False)
                self.requested.emit('reviewBulk' if self.state['system']=='bulk' else 'reviewQuick')
            return
        if kind=='undoApplied':
            self._data['busy'] = False
            if isinstance(result,Exception):
                self.note(result)
                return
            mid, outcome = result
            if key == str(self.report_serial) and self.state['section']=='undo':
                self.command('home')
            self.reconcile({mid})
            self.note(f"{tr('Возвращено строк')} {len(outcome.changed)}    {tr('Конфликты')} {len(outcome.conflicts)}")
            return
        if kind=='steamSearch':
            if (key!=str(self.report_serial) or self.state['system']!='records'
                    or self.state['section']!='links'):
                return
            if isinstance(result,Exception):
                self._emit(steamSearching=False,steamStatus=tr('Steam недоступен. Остались локальные результаты.'))
                return
            if 'payload' in result:
                result = self._accept_search(result)
            from ck3loc.app.collection import combine
            rows = combine(self.local_matches, result['rows'], self.mods)
            if result.get('refreshEvidence'):
                self.match_dirty = True
                self._publish()
            message = '    '.join(tr(w) for w in result['warnings']) or tr('Найдено в Steam')+'    '+str(len(result['rows']))
            if 'Steam ограничил частоту запросов' in result['warnings']:
                if not self.item_retried:
                    self.item_retried = True
                    self._emit(records=rows)
                    self._search_item()
                    return
                message = tr('Лимит Steam. Повторите поиск позже.')
            self._emit(records=rows,steamSearching=False,steamStatus=message)
            return
        if kind=='recordSlice':
            serial,offset = key.split(':')
            if serial==str(self.report_serial) and self.state['system']=='records':
                if isinstance(result,Exception):
                    self.record_model.pending.discard(int(offset))
                    self.note(result)
                else:
                    self.record_model.supply(int(offset),result['rows'])
            return
        if kind in ('records','undoPreview'):
            if key!=str(self.report_serial) or self.state['system']!='records':
                return
            if isinstance(result,Exception):
                self.record_model.reset()
                self._data['loadingRecords'] = False
                self.note(result)
            elif kind=='undoPreview':
                self.undo_rows = result
                self.undo_keys = {r.key for r in result if r.change=='restore'}
                self._undo_page('',0)
            else:
                if self.state['section']=='links':
                    self.local_matches = result['rows']
                if self.state['continuous']:
                    self.record_model.reset(result['matched'],result['rows'],self.read_slice)
                self._emit(records=result['rows'],moreRecords=result['more'],loadingRecords=False,
                           recordTotal=result.get('total',0),recordMatched=result.get('matched',0))
            return
        if isinstance(result,Exception):
            if kind in ('library','found'):
                self.finished = True
                if self.state['system']=='patchHub':
                    self._data.update(hubLoading=False,hubNotice=str(result))
            if kind=='mcp':
                self._data.update(mcpChecking=False,mcpReady=False)
            if kind in ('save','view','configure'):
                self._data['busy'] = False if kind != 'view' else self.state['busy']
                if kind == 'view':
                    self.errors[key] = str(result)
                    self._row_cache.pop(key,None)
            if kind == 'playsets':
                self.note(tr("Плейсеты недоступны. Проверьте базу лаунчера."))
            else:
                self.note(result)
        elif kind == 'mcp':
            self._data.update(mcpChecking=False,mcpReady=True)
            self.note(tr("Проверка MCP завершена"),'mcp')
            return
        elif kind == 'library':
            self._discover(result)
            return
        elif kind == 'playsets':
            self._row_cache.clear()
            if self.playset:
                self.match_dirty = True
            self.playsets = {p['id']:p for p in result}
            self._data['playsets'] = [dict(id=p['id'],name=p['name'],active=p['active']) for p in result]
            if self.playset and self.playset not in self.playsets:
                self.selectPlayset('')
            self.changed.emit()
        elif kind == 'found':
            self.finished = True
            for warning in result:
                self.note(warning)
            if self.state['active'] and self.state['active'] not in self.mods:
                self.back()
        elif kind == 'mod':
            self.mods[key] = result
            if len(self.mods) <= self.queue.workers:
                self._reader()
            self.cover_queue.append((key,result,0))
            self._next_cover()
        elif kind == 'cover':
            version = result[2] if len(result)>2 else 0
            if version != self.cover_versions.get(key,0):
                return
            mod = self.mods.get(key)
            if result[0] is None and mod and mod.source=='workshop' and self.fetch_covers and (key,version) not in self.cover_attempts:
                self.cover_attempts.add((key,version))
                self.download_queue.append((key,mod))
                self._next_download()
            if result[0] is None and f'{epoch}/{key}' not in self.covers.images:
                return
            self._row_cache.pop(key,None)
            if result[0] is not None:
                self.covers.images[f'{epoch}/{key}'] = result[0]
            else:
                self.covers.images.pop(f'{epoch}/{key}',None)
            self.mods_model.cover(key,self._thumbnail_url(key))
            if self.state['hubRows']:
                self._emit(hubRows=[dict(r,cover=self._thumbnail_url(key)) if r['id']==key else r
                                    for r in self.state['hubRows']])
            return
        elif kind in ('view','save','matchedView'):
            if kind!='matchedView':
                self.match_dirty = True
            if kind == 'save':
                self.drafts.pop(self._draft_key(),None)
                self._data['busy'] = False
                self.note(tr('Перевод сохранён'),'translation')
            self.views[key] = result
            if result.linked and not result.inferred:
                self.linked_mods.add(key)
            else:
                self.linked_mods.discard(key)
            for mid in self.linked_mods:
                source = self.views[mid]
                peer = self.views.get(source.linked)
                if (peer and key in (mid,source.linked) and source.linked_revision != peer.snapshot.revision):
                    def cover(project=mid, original=source, patch=peer.snapshot):
                        def resolve(pid):
                            return patch if pid == original.linked else None
                        return original, project_view(project,original.snapshot,resolve)
                    self._submit('coverage',mid,cover,2)
            self._row_cache.pop(key,None)
            self.providers[key] = source_titles(result)
            self.dates[key] = result.updated
            if self.state['active'] == key:
                self._card()
            if refresh_patch:
                current = self.state['patch']
                self._refresh_patch(current['group'],current['query'],current['page'],reload=True)
            if kind == 'save' or refresh_patch:
                self._publish()
                return
        elif kind == 'details':
            serial, info = result
            if serial == self.details_serial and key == self.state['active']:
                self._emit(info=info,outputPath=self._output_path(info))
            return
        elif kind == 'configure':
            self._emit(busy=False,info=result,outputPath=self._output_path(result))
            if self.state['system']=='quick':
                self.replan(self.state['planScope'],self.state['planProvider'],self.state['planBatch'])
            self.note(tr('Настройки сохранены'),'settings')
            return
        elif kind == 'game':
            self._data['gameFiles'] = result
            return
        elif kind == 'worker':
            return
        if not self.timer.isActive():
            self.timer.start()

    def _entry(self, mod, totals):
        key = mod.mod_id
        hidden = key in self.hidden_mods
        if ('hidden' if hidden else 'shown') not in self.filters.get('visibility', ['hidden' if self.install=='hidden' else 'shown']):
            return
        member = self.playsets.get(self.playset,{}).get('entries',{}).get(key)
        if self.playset and not member:
            return
        totals[0] += 1
        view = self.views.get(key)
        stats = view.summary if view and view.snapshot.complete else None
        patch = bool(view and view.snapshot.patch)
        pending = bool(self._coverage_pending and stats and not patch
                       and (stats['remaining'] or stats['external']))
        if pending:
            stats = None
        coverage = self.patch_stats.get(key,{}) if patch else {}
        usable,eligible = coverage.get('usable'),coverage.get('eligible')
        role = tr('Русификатор' if self.library.target=='russian' else 'Перевод') if patch else ''
        group = -1
        problem = key in self.errors or bool(view and (view.snapshot.issues or view.summary['errors']))
        if stats:
            group = coverage_group(stats, patch)
            if group:
                totals[group] += 1
            if stats['external'] and not patch:
                totals[4] += 1
        totals[5] += int(problem)
        if self.filters:
            kind = 'patch' if patch else 'mod'
            source = 'steam' if mod.source=='workshop' else 'local'
            status = ('technical','none','partial','full','full','unknown')[group]
            if patch:
                status = ('unknown' if eligible is None else 'technical' if not eligible else
                          'none' if not usable else 'full' if usable==eligible else 'partial')
            selected = set(self.filters.get('remaining',[]))
            if selected:
                if patch or not stats or not stats['eligible']:
                    return
                left, done = stats['remaining'], stats['translated']
                if ('skipEmpty' in selected and not done) or ('skipDone' in selected and not left):
                    return
                modes = selected - {'skipEmpty','skipDone'}
                if modes and not (('left' in modes and left) or ('complete' in modes and not left)
                                  or ('empty' in modes and not done) or ('some' in modes and done and left)
                                  or ('onlyPlaceholder' in modes and left and left==stats['placeholder'])
                                  or ('hasStale' in modes and stats['stale'])):
                    return
            flags = {k for k in ('stale','placeholder') if stats and stats[k]}
            if problem:
                flags.add('errors')
            if (kind not in self.filters.get('type', FILTERS['type'])
                    or source not in self.filters.get('source', FILTERS['source'])
                    or status not in self.filters.get('status', FILTERS['status'])
                    or not (flags or {'clean'}).intersection(self.filters.get('issue', FILTERS['issue']))):
                return
        if self.install == 'placeholder' and not (stats and stats['placeholder']):
            return
        if self.install in ('steam','local') and (mod.source=='workshop') != (self.install=='steam'):
            return
        if self.category and not (self.category==group or self.category==5 and problem
                                  or self.category==4 and stats and stats['external']):
            return
        if self.query:
            if self.key_mode:
                if not view or not any(self.query in r.key.casefold() for r in (
                        view.snapshot.translations if patch else view.lines)):
                    return
            elif self.query not in (mod.name+' '+key).casefold():
                return
        status = ('Не требует перевода','Без перевода','Неполный','Полный',role)[group] if stats else (
            'Ошибка чтения' if problem else 'Проверка…' if pending else 'Считаем…')
        if patch:
            count = len(view.snapshot.translations)
            stats = dict(all=count,translated=usable if usable is not None else -1,remaining=-1)
        return dict(id=key,name=mod.name,steam=mod.source=='workshop',group=group,problem=problem,hidden=hidden,
                    patch=patch,linked=bool(view and view.linked in self.views),role=role,glossary=self.term_counts.get(key,0),
                    position=member['position'] if member else 0,enabled=member['enabled'] if member else True,
                    status=tr(status),suspects=self.suspect_counts[key] if stats else 0,selected=key in self.selected,
                    segments=view.segments if stats and not patch else {},
                    llmDrafts=view.llm_drafts if view else 0, mcpDrafts=view.mcp_drafts if view else 0,
                    mcpActive=view.mcp_active if view else 0,
                    originals=coverage.get('originals',[]),patchEligible=eligible,patchUsable=usable,
                    cover=self._thumbnail_url(key),
                    total=view.summary['all'] if pending else stats['all'] if stats else -1,left=stats['remaining'] if stats else -1,
                    done=stats['translated'] if stats else -1,changed=mod.modified,updated=self.dates.get(key,'') if view else '',
                    sources=tr('Сторонний перевод') if patch else self.providers.get(key,'') if view and not pending else '')

    def _check_journal(self, force=False):
        if not self.library or self.library.profile.id != 'ck3' or self.stop.is_set():
            return
        from ck3loc.app.game_audit import journal, launch_signature
        if self.audit_busy:
            return
        try:
            sig = launch_signature()
        except OSError as exc:
            self._emit(auditError=str(exc))
            return
        if not force and sig == self.audit_signature:
            return
        self.audit_signature = sig
        self.audit_busy = True
        self._emit(auditRunning=True, auditError='')
        library = self.library
        stop = self.stop

        def check():
            summary, rows = journal(sig)
            if force:
                from ck3loc.app.game_audit import last_launch
                rows = []
                summary.update(last_launch(library, details=rows, cancelled=stop.is_set))
            return summary, rows

        self._submit('gameAudit', '', check, -1)

    @Slot(str, str, int, result='QVariantMap')
    def auditPage(self, group, query, page):
        from itertools import chain
        term = query.strip().casefold()
        start = max(page, 0) * 80
        result = []
        total = 0
        for kind, key, note, mid in chain(self.audit_rows, self.audit_english):
            if group and group != kind:
                continue
            if term and term not in key.casefold() and term not in note.casefold():
                continue
            if start <= total < start + 80:
                result.append(dict(kind=kind, key=key, note=note, mid=mid))
            total += 1
        return dict(total=total, rows=result)

    def _resolve_matches(self) -> None:
        if not self.match_dirty or self.match_pending or self.state['busy']:
            return
        self.match_dirty = False
        views = self.views.copy()
        mods = self.mods.copy()
        patches = [mods[mid] for mid,v in views.items() if v.snapshot.patch]
        cache = self.patch_counts.copy()
        library = self.library
        self.match_pending = True
        positions = ({mid:r['position'] for mid,r in self.playsets[self.playset]['entries'].items()
                      if r['enabled']} if self.playset else None)
        stop = self.stop
        def find():
            from ck3loc.app.matching import automatic
            from ck3loc.app.collection import cached
            evidence = cached(library,mods) if patches else {}
            cfg = settings.load()
            result = {}
            snapshots = {mid:view.snapshot for mid,view in views.items()}
            for mid,v in views.items():
                if stop.is_set():
                    break
                def resolve(peer, original=mid):
                    if positions is not None and (original not in positions
                                                  or positions.get(peer,0)<=positions[original]):
                        return None
                    return snapshots.get(peer)
                if v.linked and not v.inferred:
                    patch = resolve(v.linked)
                    if (patch.revision if patch else '') != (v.linked_revision or ''):
                        result[mid] = v,project_view(mid,v.snapshot,resolve)
                    continue
                choice = automatic(mods[mid],v.snapshot,patches,resolve,cfg,workshop=evidence.get(mid,()))
                if choice!=v.linked or (choice and snapshots[choice].revision!=v.linked_revision):
                    result[mid] = v,project_view(mid,v.snapshot,resolve,suggestion=choice)
            from ck3loc.app.term_index import TermIndex
            views.update({mid:v for mid,(_,v) in result.items()})
            active = views if positions is None else {k:v for k,v in views.items() if k in positions}
            terms = TermIndex(library,active)
            summaries = {m.mod_id:patch_summary(m,snapshots[m.mod_id],mods,views,cache)
                         for m in patches if not stop.is_set()}
            from ck3loc.app.game_audit import suspect_lines
            english = (suspect_lines(mods, active) if library.profile.id=='ck3' and
                       library.target=='russian' and not stop.is_set() else [])
            return result,terms,terms.counts(active),summaries,cache,english
        self._submit('matched','',find,2)

    @Slot()
    def _publish(self):
        ready = len(self.views)
        complete = self.finished and ready+len(self.errors) == len(self.mods)
        counts_ready = complete and not self.refreshing
        if counts_ready:
            self._resolve_matches()
            complete = not (self.match_pending or self.match_dirty)
            counts_ready = complete or not any(v.snapshot.patch or v.inferred for v in self.views.values())
        # Native counts alone cannot tell whether an installed patch fills the gaps.
        self._coverage_pending = not counts_ready and (not self.finished or self.match_dirty or self.match_pending)
        context = (self.playset,self.category,self.install,self.query,self.key_mode,self.filters,
                   self._coverage_pending)
        if self._row_context != context:
            self._row_cache.clear()
            self._row_context = context
        entries = []
        totals = [0]*6
        for key,mod in self.mods.items():
            if key not in self._row_cache:
                counts = [0]*6
                self._row_cache[key] = (self._entry(mod,counts),counts)
            item,counts = self._row_cache[key]
            for i,n in enumerate(counts):
                totals[i] += n
            if item is not None:
                if item['selected'] != (key in self.selected):
                    item = dict(item,selected=key in self.selected)
                    self._row_cache[key] = (item,counts)
                entries.append(item)
        stable = self.order in ('name','id','position')
        # A late count must not shuffle the table beneath the pointer.
        order = self.order if stable or complete else 'name'
        split = self.state['splitPatches']
        signature = (order,self.reverse,split,tuple((r['id'],r[order],split and r['patch']) for r in entries))
        if signature != self._order_cache:
            entries.sort(key=lambda item:sort_value(item,order),reverse=self.reverse)
            if split:
                entries.sort(key=lambda r:r['patch'])
            self._order_cache = signature
        else:
            by_id = {r['id']:r for r in entries}
            entries = [by_id[key] for key in self.mods_model.positions]
        if split:
            entries = [dict(r,sectionStart=tr('Русификаторы' if self.library.target=='russian' else 'Переводы')
                            if r['patch'] else tr('Моды')) if not i or entries[i-1]['patch']!=r['patch'] else r
                       for i,r in enumerate(entries)]
        self.mods_model.update(entries)
        if not counts_ready or self.errors or any(not v.snapshot.complete for v in self.views.values()):
            totals[1:] = ['—']*5
        if not self.finished and not self.mods:
            totals[0] = '—'
        previous = self.progress
        self._data.update(totals=totals,ready=ready-len(self.refreshing),found=len(self.mods),complete=complete,
                          selected=sum(m['selected'] for m in entries),visible=len(entries),
                          category=self.category,order=self.order,reverse=self.reverse)
        if previous != self.progress:
            self.progressChanged.emit()
        if complete and not previous['complete'] and self.library and not self.state['system'] and not (
                self.state['active'] or self.state['busy'] or self.hub_restore_checked):
            if patch_resume.queue_path(self.library,self.playset).is_file():
                self._open_hub()
                return
        if complete and not previous['complete'] and self.library and self.state['system']=='patchHub':
            self.hub_refresh = True
            if not self.state['hubSearching']:
                self._open_hub(refresh=True)

    @Slot(str,bool)
    def search(self, text, key_mode):
        self.query = text.casefold().strip()
        self.key_mode = key_mode
        self._publish()

    @Slot(str)
    def selectPlayset(self, key):
        if key == self.playset or (key and key not in self.playsets):
            return
        self.playset = key
        self.match_dirty = True
        self._row_cache.clear()
        self.hub_restore_checked = False
        self._data.update(playset=key,setName=self.playsets.get(key,{}).get('name',''))
        self.changed.emit()
        self.selected.clear()
        self.order, self.reverse = ('position' if key else 'name'), False
        self._publish()

    @Slot(str)
    def installation(self, source):
        self.filters = {}
        self._emit(filters={})
        self.install = source
        self.category = 0
        self._publish()

    @Slot(str, 'QVariantList')
    def filterGroup(self, group, choices):
        if group not in FILTERS or any(k not in FILTERS[group] for k in choices):
            return
        self.filters = dict(self.filters)
        default = {'visibility':['shown'],'remaining':[]}.get(group,FILTERS[group])
        if set(choices) == set(default):
            self.filters.pop(group,None)
        else:
            self.filters[group] = list(choices)
        self.install = ''
        self.category = 0
        self._emit(filters=self.filters)
        self._publish()

    @Slot(int)
    def categoryFilter(self, category):
        self.category = 0 if self.category == category else category
        self._publish()

    @Slot(str)
    def sort(self, key):
        if key=='position':
            self._emit(splitPatches=False)
            self.reverse = False
            self.order = key
            self._publish()
            return
        self.reverse = self.order == key and not self.reverse
        self.order = key
        self._publish()

    @Slot(str,int)
    def selectMod(self, key, modifiers):
        before = self.selected.copy()
        ids = [row['id'] for row in self.mods_model.items]
        if key == '*':
            self.selected = set() if set(ids) <= self.selected else set(ids)
        elif key in ids:
            if modifiers & Qt.ShiftModifier.value and self.anchor in ids:
                lo,hi = sorted([ids.index(key),ids.index(self.anchor)])
                self.selected = set(ids[lo:hi+1])
            else:
                self.anchor = key
                if modifiers & (Qt.ControlModifier.value | Qt.MetaModifier.value):
                    self.selected.symmetric_difference_update({key})
                else:
                    self.selected = {key}
        else:
            self.selected.clear()
        if not self.selected:
            self.anchor = ''
        changed = before ^ self.selected
        if len(changed)>6:
            self._publish()
            return
        model = self.mods_model
        for mid in changed:
            index = model.positions.get(mid)
            if index is not None:
                model.items[index] = dict(model.items[index],selected=mid in self.selected)
                model.dataChanged.emit(model.index(index),model.index(index),[Qt.UserRole])
        count = len(self.selected.intersection(model.positions))
        if self._data['selected']!=count:
            self._data['selected'] = count
            self.progressChanged.emit()

    @Slot(str)
    def openMod(self, key):
        if key not in self.mods or self.state['busy']:
            return
        self._restore_pair()
        self._reset_lines()
        self.previous = None
        self.restore = ''
        self._data.update(active=key,name=self.mods[key].name,path=str(self.mods[key].path),tab=0,
                          cover='')
        self._load_art(key)
        if self.key_mode and self.query:
            self._data['tab'] = 1
            self.line_search = self.query
        if key in self.views:
            self._card()
        else:
            self.queue.promote(list(self.mods).index(key),self.mods[key].path)
            self.changed.emit()

    def _card(self):
        key = self.state['active']
        view = self.views[key]
        if view.snapshot.patch and not self.pair_base:
            self.patch_key = key
            self._reset_lines()
            self._emit(active='',system='patch',patch=dict(direct=True,tab=0,rows=[],orders=[],cover='',
                                                           hidden=key in self.hidden_mods))
            self.patchRows('all','',0)
            return
        old = self.current.key if self.current else self.restore
        scope = (self.mods[key].path, view.snapshot.game, key, view.snapshot.source, view.snapshot.target)
        self.line_model.marks = self.line_marks.setdefault(scope, {})
        self._data['markedCount'] = len(self.line_model.marks)
        self.restore = ''
        self.current = next((r for r in view.lines if r.key == old),None)
        self._data.update(stats=view.summary if view.snapshot.complete else {},segments=view.segments,
                          issues=list(view.snapshot.issues),fileCount=view.snapshot.files,
                          files=sorted({r.file for r in view.lines}),
                          origins=sorted({origin for r in view.lines if (origin := displayed_origin(r))}))
        self._data['originLabels'] = [tr(ORIGINS.get(k,k)) for k in self._data['origins']]
        if self._data['tab']==3:
            self.diagnose(self.state['diagnosticGroup'],0)
        self._filter()
        self.details_serial += 1
        serial, mod, old = self.details_serial, self.mods[key], self.previous
        self._submit('details',key,lambda: (serial, describe(mod,view.snapshot,old)),3)

    def _output_path(self, info: dict, key: str = '') -> str:
        from ck3loc.core.writer import pdx_mod_dir
        key, target = key or self.state['active'], self.library.target
        if info.get('write_mode') == 'patch_mod':
            return str(pdx_mod_dir() / f'ck3loc_{key}_{target}' / 'localization' / 'replace' / target)
        return str(self.mods[key].path / 'localization' / target)

    def _restore_pair(self) -> None:
        if self.pair_base is None:
            return
        library, key, view = self.pair_base
        self.pair_base = None
        self.library = library
        self._data.update(source=library.source,target=library.target)
        self.views[key] = view
        self._row_cache.pop(key,None)
        self.providers[key] = source_titles(view)
        self.dates[key] = view.updated
        self._publish()

    @Slot(str,str)
    def changePair(self, source: str, target: str) -> None:
        from .first_run import CK3_LANG_TITLES
        key = self.state['active']
        if (self.state['busy'] or self.state['system'] or key not in self.views or source==target
                or source not in CK3_LANG_TITLES or target not in CK3_LANG_TITLES):
            return
        library = replace(self.library,source=source,target=target)
        if library == self.library:
            return
        path = self.mods[key].path
        self.details_serial += 1
        self._emit(busy=True)
        snapshots = {mid:view.snapshot for mid,view in self.views.items()
                     if (view.snapshot.source,view.snapshot.target)==(source,target)}
        self._submit('pair',key,lambda: (library,project_view(key,library.read(path),snapshots.get)),4)

    @Slot(str,str,str,str)
    def saveOptions(self, write_mode, build_mode, mode, text):
        key = self.state['active']
        if self.state['busy'] or key not in self.views:
            return
        mod, snapshot, previous = self.mods[key], self.views[key].snapshot, self.previous
        self._emit(busy=True)
        self.details_serial += 1
        def save():
            configure(mod,snapshot,write_mode,build_mode,mode,text)
            return describe(mod,snapshot,previous)
        self._submit('configure',key,save,5)

    def _reset_lines(self):
        self.current = None
        self.line_model.marks = {}
        self._data['markedCount'] = 0
        self.line_search = self.file = self.origin = self.review = ''
        self.matches = []
        self.line_model.update(self.matches)
        self._data['lineIndex'] = -1
        self._data.update(lines=[],current=None,stats={},segments={},group='all',page=0,info={},outputPath='',
                          count=0,pages=0,files=[],origins=[],originLabels=[],issues=[],edited=False,
                          diagnosticRows=[],diagnosticPage=0,diagnosticGroup='all',diagnosticTotal=0,diagnosticCounts={})
        self.diagnostic_view = None
        self.diagnostics = {}
        self.duplicate_rows = {}

    @Slot()
    def back(self):
        if self.state['busy']:
            return
        self._restore_pair()
        self._reset_lines()
        if self.state['patchReturn']:
            entry, self.return_patch = self.return_patch, None
            self._data.update(patchReturn=False,searchReturn=False)
            if entry['id'] in self.views and entry['originalId'] in self.views:
                self.patch_key = entry['id']
                search = entry.pop('search', None)
                if search:
                    self._data.update(search)
                self._emit(active='',tab=0,system='patch',patch=dict(
                    direct=True,tab=entry['tab'],rows=[],orders=[],cover='',entry=entry,
                    hidden=self.patch_key in self.hidden_mods,originalId=entry['originalId'],
                    fromHub=entry['fromHub'],fromSearch=bool(search)))
                self.patchRows(entry['group'],entry['query'],entry['page'])
                return
        self._emit(active='',tab=0)

    @Slot(int)
    def tab(self, index):
        self._emit(tab=index)
        if index==3:
            self.diagnose('all',0)

    @Slot(str,int)
    def diagnose(self, group, page):
        view = self.views.get(self.state['active'])
        if not view or group not in ('all','error','warning','info') or self.state['tab']!=3:
            return
        if view is not self.diagnostic_view:
            from ck3loc.app.diagnostics import report
            self.diagnostic_view = view
            self.repair_plan = report(view)
            self._data.update(repairCount=self.repair_plan['fixable'],
                              repairRows=[dict(key=r['key'],before=r['before'],after=r['after'])
                                          for r in self.repair_plan['rows'] if r['after']])
            groups = dict(error=[],warning=[],info=[])
            self.duplicate_rows = {(row.file,str(row.line)):row for row in view.snapshot.duplicates}
            for line in view.lines:
                if line.errors:
                    groups['error'].append(line)
                elif line.category=='stale':
                    groups['warning'].append(line)
            for issue in view.snapshot.issues:
                severity = 'warning' if 'duplicate' in issue or 'multiple_headers' in issue else 'error'
                groups[severity].append(issue)
            groups['all'] = groups['error']+groups['warning']+groups['info']
            self.diagnostics = groups
        items = self.diagnostics[group]
        page = min(max(0,page),max(0,(len(items)-1)//50))
        rows = []
        for item in items[page*50:page*50+50]:
            if isinstance(item,str):
                import re
                match = re.fullmatch(r'(.+):(\d+): (.+)',item)
                file,num,code = match.groups() if match else ('','',item)
                reason = dict(duplicate='Дубликат ключа',duplicate_key='Дубликат ключа',
                              multiple_headers='Несколько языковых заголовков',lang_mismatch='Несовпадение языка',
                              missing_bom='Отсутствует BOM').get(code,code)
                duplicate = self.duplicate_rows.get((file,num))
                rows.append(dict(file=file,line=num,key=duplicate.key if duplicate else '',
                                 target='',text=duplicate.text if duplicate else '',reason=tr(reason),
                                 duplicate=bool(duplicate)))
            else:
                rows.append(dict(file=item.file,line=item.line,key=item.key,target=item.target,text=item.text,
                                 reason=', '.join(item.errors) or tr('Исходник изменился')))
        self._emit(diagnosticGroup=group,diagnosticPage=page,diagnosticRows=rows,diagnosticTotal=len(items),
                   diagnosticCounts={k:len(v) for k,v in self.diagnostics.items()})

    @Slot()
    def repairDiagnostics(self) -> None:
        from ck3loc.app import diagnostics
        key = self.state['active']
        if (self.state['busy'] or self.state['system'] or self.state['tab']!=3
                or key not in self.views or self.views[key] is not self.diagnostic_view
                or not self.repair_plan['fixable']):
            return
        plan,library,mods = self.repair_plan,self.library,self.mods.copy()
        def repair():
            diagnostics.apply(library,key,plan)
            return diagnostics.installed_view(library,mods[key],library.read(mods[key].path),mods)
        self._emit(busy=True)
        self._submit('repair',key,repair,5)

    @Slot(int)
    def openDiagnostic(self, index):
        rows = self.state['diagnosticRows']
        if self.state['tab']==3 and 0<=index<len(rows) and rows[index]['key']:
            self.filterLines('all')
            self.jump(rows[index]['key'])

    @Slot(str)
    def filterLines(self, group):
        self.line_search = self.file = self.origin = self.review = ''
        self.current = None
        self._data.update(group=group,tab=1,page=0)
        self._filter()

    @Slot(str,str,str,str)
    def refine(self, text, file, origin, review):
        self.line_search,self.file,self.origin,self.review = text.casefold().strip(),file,origin,review
        self._data.update(page=0)
        self._filter()

    def _filter(self):
        view = self.views.get(self.state['active'])
        group = self.state['group']
        self.matches = view.lines if view else ()
        if group!='all' or self.file or self.origin or self.review or self.line_search:
            self.matches = [r for r in self.matches if r.matches(group)
                            and (not self.file or r.file == self.file)
                            and (not self.origin or displayed_origin(r) == self.origin)
                            and (not self.review or displayed_review(r) == self.review
                                 or self.review=='unchanged' and r.matches('unchanged'))
                            and (not self.line_search or self.line_search in (r.key+' '+r.text+' '+r.target).casefold())]
        self.line_model.update(self.matches)
        if self.current:
            try:
                pos = self.matches.index(self.current)
            except ValueError:
                self.current = None
            else:
                self.page(pos//7)
                return
        self.page(0)

    @Slot(int)
    def page(self, index):
        pages = (len(self.matches)+6)//7
        index = max(0,min(index,pages-1))
        lines = self.matches[index*7:index*7+7]
        if self.current and self.current not in lines:
            self.current = None
        pos = index*7 + lines.index(self.current) if self.current else -1
        self._emit(lines=[line_data(r) for r in lines],page=index,pages=pages,lineIndex=pos,
                   count=len(self.matches),offset=index*7,**self._details())

    @Slot(str)
    def jump(self, key):
        for i, line in enumerate(self.matches):
            if line.key == key:
                self.current = line
                self.page(i//7)
                return

    @Slot(str)
    def selectLine(self, key):
        self.selectLineAt(next((i for i,r in enumerate(self.matches) if r.key == key), -1))

    @Slot(int)
    def toggleLine(self, index: int) -> None:
        if self.state['busy'] or not 0 <= index < len(self.matches):
            return
        line = self.matches[index]
        marks = self.line_model.marks
        if line.key in marks:
            del marks[line.key]
        elif line.category != 'technical':
            marks[line.key] = line
        pos = self.line_model.index(index)
        self.line_model.dataChanged.emit(pos, pos, [Qt.UserRole])
        self._emit(markedCount=len(marks))

    @Slot()
    def clearMarked(self) -> None:
        self.line_model.marks.clear()
        if self.matches:
            self.line_model.dataChanged.emit(self.line_model.index(0),
                                             self.line_model.index(len(self.matches)-1), [Qt.UserRole])
        self._emit(markedCount=0)

    @Slot(int)
    def selectLineAt(self, index):
        if self.state['busy']:
            return
        self.current = self.matches[index] if 0 <= index < len(self.matches) else None
        self._emit(lineIndex=index if self.current else -1, **self._details())

    @Slot(str, str, result=bool)
    def codesMatch(self, previous, text):
        def codes(value):
            return [(t.kind, t.text) for t in tokenize(value) if t.kind != 'text']
        return codes(previous) == codes(text)

    def _draft_key(self):
        return (self.current.scope,self.current.key,self.current.revision,self.current.baseline) if self.current else None

    def _details(self):
        if not self.current:
            return dict(current=None,edited=False)
        draft = self.drafts.get(self._draft_key(),self.current.target)
        return dict(current=dict(line_data(self.current),draft=draft),edited=draft!=self.current.target)

    @Slot(str,result=str)
    def draft(self, text):
        if not self.current:
            return ''
        if text == self.current.target:
            self.drafts.pop(self._draft_key(),None)
        else:
            self.drafts[self._draft_key()] = text
        if self._data.get('current'):
            self._data['current']['draft'] = text
        return ', '.join(validate_translation(self.current.text,text))

    @Slot(str,str)
    def saveLine(self, text, review):
        if not self.current or self.state['busy']:
            return
        library, key, line = self.library,self.state['active'],self.current
        path = self.mods[key].path
        snapshots = {mid:v.snapshot for mid,v in self.views.items()}
        self._emit(busy=True)

        def save():
            edit(library,key,line,text,review)
            return project_view(key,library.read(path),snapshots.get)
        self._submit('save',key,save,5)

    @Slot(str)
    def showLinked(self, key: str) -> None:
        if self.state['busy'] or self.state['system'] or self.state['active'] not in ('',key):
            return
        view = self.views.get(key)
        if not view or view.linked not in self.views or key==view.linked:
            return
        self.patch_key = view.linked
        self._emit(system='patch',patch=dict(direct=not self.state['active'],originalId=key,
                   tab=0,rows=[],orders=[],cover='',hidden=view.linked in self.hidden_mods))
        self.patchRows('all','',0)

    @Slot(str,int)
    def comparePatch(self, mid, tab):
        source = self.state['lookupId'] or self.state['active']
        if source not in self.views or mid not in self.views or mid==source or self.state['busy']:
            return
        if self.state['section']!='links' and (self.state['system'] or self.views[source].linked!=mid):
            return
        self.patch_key = mid
        self._emit(system='patch',patch=dict(originalId=source,direct=not self.state['active'] or self.state['lookupFromHub'],
                   fromSearch=self.state['section']=='links',tab=tab,rows=[],orders=[],cover='',
                   hidden=mid in self.hidden_mods))
        self.patchRows('all','',0)

    @Slot(str,str)
    def hubPatch(self, source: str, mid: str) -> None:
        if (self.state['system']!='patchHub' or self.state['busy'] or self.state['hubSearching']
                or mid not in self.views or source==mid
                or (source not in self.views if source else not self.views[mid].snapshot.patch)):
            return
        self.patch_key = mid
        self._emit(system='patch',hubReturn=True,patch=dict(originalId=source,direct=True,
                   fromHub=True,tab=0,rows=[],orders=[],cover='',hidden=mid in self.hidden_mods))
        self.patchRows('all','',0)

    @Slot()
    def togglePatchVisibility(self):
        state = self.state
        if state['system']!='patch' or state['busy'] or not state['patch'].get('id'):
            return
        mid = state['patch']['id']
        if mid!=self.patch_key or mid==state['active']:
            return
        self.setModHidden(mid, mid not in self.hidden_mods)
        self._emit(patch=dict(state['patch'],hidden=mid in self.hidden_mods))

    @Slot(str, bool)
    def setModHidden(self, mid, hidden):
        if self.state['busy'] or mid not in self.mods:
            return
        try:
            updated = set_hidden(self.state['game'], mid, hidden, previous=mid in self.hidden_mods)
        except (OSError, sqlite3.Error, ValueError) as exc:
            self.note(exc)
            return
        self.hidden_mods = updated
        self.selected.discard(mid)
        self._row_cache.clear()
        self._publish()

    @Slot(str,str,int)
    def patchRows(self, group, query, page):
        self._refresh_patch(group,query,page,reload=False)

    def _refresh_patch(self, group: str, query: str, page: int, *, reload: bool) -> None:
        if self.state['system']!='patch' or page<0 or group not in ('all','extra','missing','common'):
            return
        self.report_serial += 1
        mid = self.patch_key
        key = self.state['patch'].get('originalId',self.state['active'])
        patch = self.views[mid].snapshot
        mod,cache = self.mods[mid],self.library.cache
        initial = reload or not self.state['patch'].get('id')
        views,mods,sets = self.views.copy(),self.mods.copy(),list(self.playsets.values())
        coverage = self.patch_stats.get(mid)
        patch_counts = self.patch_counts.copy()
        self._emit(loadingRecords=True)
        def compare():
            oid = key
            originals = (coverage if coverage and not reload else
                         patch_summary(mod,patch,mods,views,patch_counts))['originals']
            if initial and not oid and len(originals)==1:
                oid = originals[0]['id']
            original = views[oid].snapshot if oid else None
            orders = [dict(name=p['name'],original=p['entries'].get(oid,{}),patch=p['entries'].get(mid,{}))
                      for p in sets]
            data = compare_patch(original,patch,group,query,page)
            data.update(originalId=oid,originalName=mods[oid].name if oid else '',originals=originals)
            data.update(id=mid,name=mod.name,orders=orders,issues=list(patch.issues),files=patch.files)
            if initial:
                info = describe(mod,patch)
                data.update(author=info['author'],version=info['version'],description=info['description'],cover='')
            return data,decode_cover(mod,cache)[0] if initial else None
        self._submit('patch',str(self.report_serial),compare,4)

    @Slot()
    @Slot(int,int,float,str,str)
    def openOriginal(self, tab=None, index=0, scroll=0., query=None, group=None):
        data = self.state['patch']
        mid = data.get('originalId')
        if (self.state['system']!='patch' or self.state['busy'] or mid not in self.mods
                or not data.get('id') or not data.get('direct')):
            return
        self.return_patch = dict(id=data['id'],originalId=mid,tab=data['tab'] if tab is None else tab,
                                 index=index,scroll=scroll,query=data['query'] if query is None else query,
                                 group=group or data['group'],page=data['page'],fromHub=data.get('fromHub',False))
        if data.get('fromSearch'):
            self.return_patch['search'] = {k:self.state[k] for k in (
                'lookupId','lookupName','lookupFromHub','section','records','steamStatus')}
        self.report_serial += 1
        self._data.update(system='',section='',patch={},patchReturn=True,loadingRecords=False,
                          searchReturn=bool(data.get('fromSearch')),lookupFromHub=False,
                          lookupId='',lookupName='',records=[],steamSearching=False,steamStatus='')
        self.openMod(mid)

    @Slot(int)
    def linkProvider(self, index):
        key = self.state['lookupId'] or self.state['active']
        rows = self.state['records']
        if (self.state['section']!='links' or key not in self.views or self.state['busy']
                or self.state['loadingRecords'] or not -2<=index<len(rows)):
            return
        candidate = rows[index] if index>=0 else {} if index==-1 else None
        if candidate and (not candidate.get('installed') or not candidate.get('covered')):
            return
        mod, snapshot, previous = self.mods[key], self.views[key].snapshot, self.previous
        peers = tuple(self.mods.values())
        self.details_serial += 1
        self.command('home')
        self._emit(busy=True)
        def link():
            from ck3loc.app.matching import automatic
            suggestion = automatic(mod,snapshot,peers,snapshots.get,settings.load()) if candidate is None else ''
            choose_link(mod,snapshot,candidate)
            return project_view(key,snapshot,snapshots.get,suggestion=suggestion), describe(mod,snapshot,previous)
        snapshots = {mid:v.snapshot for mid,v in self.views.items()}
        self._submit('link',key,link,5)

    @Slot(str,'QVariantMap',str,str,str)
    def termAction(self, action, previous, source, target, mode):
        library = self.library
        if not library or self.state['section']!='glossary' or self.state['busy']:
            return
        self._emit(busy=True)
        def execute_term():
            if action=='community':
                return refresh_community(library)
            return change_term(library,action,previous,source,target,mode)
        self._submit('term',str(self.report_serial),execute_term,5)

    def _undo_page(self, query, index):
        needle = query.casefold()
        matches = (row for row in self.undo_rows if not needle or
                   needle in ' '.join((row.key,row.source,row.before,row.after)).casefold())
        rows = [dict(key=r.key,source_text=r.source,previous=r.before,replacement=r.after,
                     selected=r.key in self.undo_keys,blocked=r.change!='restore')
                for r in islice(matches,index*50,index*50+51)]
        self._emit(recordQuery=query,recordPage=index,records=rows[:50],moreRecords=len(rows)>50,
                   loadingRecords=False,undoSelected=len(self.undo_keys))

    @Slot(str,int)
    def undoSet(self, action, index):
        s = self.state
        if s['section']!='undo' or s['busy'] or s['loadingRecords']:
            return
        if action=='all':
            self.undo_keys = {r.key for r in self.undo_rows if r.change=='restore'}
        elif action=='none':
            self.undo_keys.clear()
        elif action=='toggle' and 0<=index<len(s['records']):
            row = s['records'][index]
            if not row['blocked']:
                self.undo_keys.symmetric_difference_update({row['key']})
        self._undo_page(s['recordQuery'],s['recordPage'])

    @Slot(str,bool)
    def searchWorkshop(self, query: str, dependencies: bool) -> None:
        s = self.state
        if (s['system']!='records' or s['section']!='links' or s['loadingRecords'] or s['busy']
                or s['steamSearching'] or not s['appId'] or (s['lookupId'] or s['active']) not in self.mods):
            return
        mod = self.mods[s['lookupId'] or s['active']]
        query = query.strip()
        if '://' in query or query.isdecimal() or '?id=' in query.lower():
            query = ''
        title = query or mod.name
        if not query and mod.source!='workshop':
            self._emit(steamStatus=tr('Введите публичное название для отправки в Steam.'))
            return
        app_id,target = s['appId'],s['target']
        self.report_serial += 1
        self.item_retried = False
        self.item_query = self.report_serial, (app_id,mod.mod_id,title,target,dependencies)
        self._search_item()

    def _search_item(self) -> None:
        from ck3loc.infra import steam_catalog
        serial, args = self.item_query
        self.item_retry.stop()
        if serial != self.report_serial or self.state['system'] != 'records' or self.state['section'] != 'links':
            return
        delay = steam_catalog.retry_seconds()
        if delay:
            self._emit(steamSearching=True,steamStatus=tr('Лимит Steam. Повтор через {seconds} с').format(seconds=delay))
            self.item_retry.start()
            return
        self._emit(steamSearching=True,steamStatus=tr('Поиск в Steam Workshop…'))
        library, mod = self.library, self.mods[args[1]]
        def search():
            if args[4] and args[2] == mod.name and mod.source == 'workshop':
                from ck3loc.app.collection import search_one
                _, rows, warnings = search_one(library,mod)
                return dict(rows=rows,warnings=warnings,refreshEvidence=not warnings)
            return steam_catalog.search(*args)
        self._submit('steamSearch',str(serial),self._authenticated_search(search),1)

    def _authenticated_search(self, search):
        session = getattr(self,'mine_session',None)
        owner = getattr(session,'ugc',None) or session
        app = self.state['appId']
        if not owner:
            return search

        def run():
            payload = search()
            rows = payload['rows'] if isinstance(payload,dict) else payload[1]
            ids = [r['mod_id'] for r in rows]
            proofs = publication._owner_proofs(owner,ids,app) if ids else {}
            return dict(session=session,payload=payload,ids=ids,
                        verified={k for k,v in proofs.items() if v['status']=='published'})
        return run

    def _accept_search(self, envelope):
        if getattr(self,'mine_session',None) is envelope['session']:
            self.search_owned.difference_update(envelope['ids'])
            self.search_owned.update(envelope['verified'])
        return envelope['payload']

    @Slot(str,str,int)
    def listRecords(self, section, query, index):
        if section=='undo' and self.state['section']=='undo' and not self.state['loadingRecords'] and index>=0:
            self._undo_page(query,index)
            return
        if section not in REPORTS or index<0 or self.state['busy']:
            return
        key = self.state['active']
        if section=='links':
            key = self.state['lookupId'] or key
        if section=='links' and key not in self.views:
            self.note(tr('Дождитесь загрузки строк'))
            return
        self.report_serial += 1
        self.undo_rows = []
        self.undo_keys.clear()
        token = str(self.report_serial)
        limit = max(50,len(self.mods)+1000) if section=='links' else 50
        offset = index*limit
        query = query.strip()
        if section not in ('drafts','changes'):
            self.record_parent = ''
        parent = self.record_parent
        if section not in ('jobs','actions','drafts','changes'):
            self._data['historyMod'] = ''
        mod_id = self.state['historyMod']
        self.local_matches = []
        if (section!='glossary' or self.state['section']!=section
                or self.state['recordQuery']!=query or self.state['recordPage']!=index):
            self.record_model.reset()
        self._emit(system='records',section=section,recordQuery=query,recordPage=index,steamSearching=False,steamStatus='',
                   loadingRecords=True,records=[],moreRecords=False,termEditing=False,continuous=section in CONTINUOUS,
                   recordTotal=0,recordMatched=0)
        game, library = self.state['game'], self.library
        notes, playsets = list(self.notes), list(self.playsets.values())
        term_index = self.term_index
        members = self.playsets.get(self.playset,{}).get('entries')
        views = [(mid,self.mods[mid].name,view) for mid,view in sorted(self.views.items())
                 if members is None or mid in members] if section=='search' else []
        if section=='links':
            mod, snapshot = self.mods[key],self.views[key].snapshot
            candidates = [(self.mods[mid],v.snapshot) for mid,v in self.views.items()]

        def read(offset=offset, counts=True):
            active = library or Library.installed(game)
            if section=='inbox':
                from ck3loc.app.inbox import pending
                return pending(active,offset,limit)
            if section in SECTIONS:
                return records(active,section,query,offset,limit,parent,mod_id=mod_id,counts=counts)
            if section=='search':
                rows = (dict(line_data(line),mod_id=mid,mod_name=name)
                        for mid,name,view in views for line in view.lines
                        if query and matches_text(line,query.casefold()))
            else:
                if section=='derived':
                    rows = term_index.candidates() if term_index else ()
                elif section=='links':
                    from ck3loc.app.collection import cached
                    evidence = cached(active,{mod.mod_id:mod})
                    rows = translation_links(mod,snapshot,candidates,workshop=evidence.get(mod.mod_id,()))
                elif section=='sources':
                    rows = [dict(kind='Steam Workshop' if kind=='workshop' else tr('Локальные моды'),
                                 path=str(path),game=game) for path,kind in active.roots]
                    rows += [dict(kind=tr('Игра'),path=str(p),game=game) for p in active.vanilla]
                elif section=='events':
                    rows = [dict(number=i+1,message=note) for i,note in reversed(list(enumerate(notes)))]
                else:
                    rows = [dict(id=p['id'],name=p['name'],active=int(p['active']),
                                 total=len(p['entries']),enabled=sum(m['enabled'] for m in p['entries'].values()))
                            for p in playsets]
                if section in ('derived','events'):
                    total = matched = 0
                    batch = []
                    needle = query.casefold()
                    for row in rows:
                        total += 1
                        if needle and needle not in ' '.join(map(str,row.values())).casefold():
                            continue
                        if offset<=matched<offset+limit:
                            batch.append(row)
                        matched += 1
                        if not counts and matched>offset+limit:
                            break
                    return dict(rows=batch,total=total,matched=matched,more=matched>offset+limit)
                rows = (r for r in rows if query.casefold() in ' '.join(map(str,r.values())).casefold())
            batch = list(islice(rows,offset,offset+limit+1))
            return dict(rows=batch[:limit],more=len(batch)>limit)
        self.read_slice = lambda start:self._submit('recordSlice',f'{token}:{start}',lambda:read(start,False),3)
        self._submit('records',token,read,3)

    def _record(self, index):
        if self.state['continuous']:
            return self.record_model.row(index)
        rows = self.state['records']
        return rows[index] if 0<=index<len(rows) else {}

    @Slot(int)
    def recordDetails(self, index):
        section = {'jobs':'drafts','actions':'changes'}.get(self.state['section'])
        if section and (row:=self._record(index)):
            self.record_parent = row['id']
            self.listRecords(section,'',0)

    @Slot(int)
    def openRecord(self, index):
        if self.state['busy'] or not (record:=self._record(index)):
            return
        if self.state['section']=='inbox':
            self.record_parent = record['id']
            self.requested.emit('reviewAgent')
            return
        if self.state['section']=='playsets':
            self.command('home')
            self.back()
            self.selectPlayset(record['id'])
            return
        mid = record.get('mod_id')
        if mid not in self.views:
            self.note(tr('Мод недоступен в текущей библиотеке'))
            return
        self.command('home')
        self.openMod(mid)
        if record.get('key'):
            self.filterLines('all')
            self.jump(record['key'])

    def _open_library_folder(self, folder: Path, *, translation: bool = False) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if translation and not folder.is_dir():
            self.note(tr('Папка перевода не найдена'))
        elif not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.note(tr('Не удалось открыть папку'))

    @Slot(str)
    def openModFolder(self, key: str) -> None:
        if key in self.mods:
            self._open_library_folder(self.mods[key].path)

    @Slot(str, int)
    def openPatchTab(self, key: str, tab: int) -> None:
        if (key not in self.views or not self.views[key].snapshot.patch or tab not in (1, 2)
                or self.state['busy'] or self.state['system']):
            return
        self.openMod(key)
        if self.state['system'] == 'patch':
            self._emit(patch=dict(self.state['patch'], tab=tab))

    @Slot(str, str)
    def libraryAction(self, key, name):
        if key not in self.views or self.state['busy'] or self.views[key].snapshot.patch:
            return
        if name == 'translationFolder' and self.library.profile.id == 'ck3':
            mod, snapshot = self.mods[key], self.views[key].snapshot
            self._submit(name, key, lambda: describe(mod, snapshot), 3)
            return
        if name=='lookup':
            if self.state['system']=='patchHub':
                if self.state['hubSearching']:
                    return
                self._data.update(hubReturn=True,lookupFromHub=True)
            self._data.update(lookupId=key,lookupName=self.mods[key].name)
            self.listRecords('links','',0)
            return
        self.openMod(key)
        if name in ('translate','advanced'):
            self._data['libraryPlan'] = True
        self.command(name)

    def _begin_plan(self, name):
        from ck3loc.providers.registry import PROVIDERS
        if self.state['busy'] or not self.library:
            return
        bulk = name in ('batch','glossaryBatch')
        if not bulk and self.state['active'] not in self.views:
            self.note(tr('Дождитесь загрузки строк'))
            return
        self.plan_selection = None
        if name == 'selected':
            marked = self.line_model.marks
            if not marked and (not self.current or self.current.category == 'technical'):
                self.note(tr('Выберите строку'))
                return
            rows = marked or {self.current.key: self.current}
            self.plan_selection = self.views[self.state['active']], rows.copy()
        self.plan_ids = ([m['id'] for m in self.mods_model.items
                          if not m['patch'] and m['enabled'] and (m['selected'] or not self.state['selected'])] if bulk else [self.state['active']])
        self._data.update(planOptions={},gameAvailable=bool(self.library.vanilla),fromQuick=False)
        self._data.update(system='bulk' if bulk else 'quick',advanced=name=='advanced',plan={},
                          providers=[*PROVIDERS,'external_llm']+(['glossary'] if bulk else []))
        provider = 'glossary' if name=='glossaryBatch' else self.state['provider']
        self.replan('selected' if self.plan_selection else 'remaining',provider,40)

    @Slot()
    def toggleGlossary(self):
        s = self.state
        options = s['planOptions']
        self._data['planOptions'] = dict(options,use_glossary=not options.get('use_glossary',True))
        self.replan(s['planScope'],s['planProvider'],s['planBatch'])

    @Slot()
    def planSettings(self) -> None:
        if self.state['system']=='quick':
            self._emit(advanced=True,fromQuick=True)

    @Slot()
    def planBack(self) -> None:
        if self.state['system']=='quick' and self.state.get('fromQuick'):
            self._emit(advanced=False,fromQuick=False)
        else:
            self.command('home')

    @Slot(str,int,int,bool,bool,bool)
    def planOptions(self, model: str, workers: int, tokens: int, memory: bool, vanilla: bool, linked: bool) -> None:
        s = self.state
        if s['system']!='quick' or not s['advanced']:
            return
        options = dict(workers=workers,response_tokens=tokens,use_memory=memory,
                       use_vanilla=vanilla,use_external=linked)
        for field in ('adaptive','context_window','reserve_percent'):
            if field in s['planOptions']:
                options[field] = s['planOptions'][field]
        if 'use_glossary' in s['planOptions']:
            options['use_glossary'] = s['planOptions']['use_glossary']
        if s['planOptions'].get('replace_service'):
            options['replace_service'] = True
        if 'web_pack' in s['planOptions']:
            options['web_pack'] = s['planOptions']['web_pack']
        if s['planOptions'].get('include_placeholders') is False:
            options['include_placeholders'] = False
        if model.strip():
            options['model'] = model.strip()
        if s['planOptions']!=options:
            self._data['planOptions'] = options
            self.replan(s['planScope'],s['planProvider'],s['planBatch'])

    @Slot()
    def toggleReplaceService(self) -> None:
        s = self.state
        opts = s['planOptions']
        self._data['planOptions'] = dict(opts, replace_service=not opts.get('replace_service'))
        self.replan(s['planScope'],s['planProvider'],s['planBatch'])

    @Slot()
    def togglePlaceholders(self):
        s = self.state
        opts = s['planOptions']
        self._data['planOptions'] = dict(opts,include_placeholders=not opts.get('include_placeholders',True))
        self.replan(s['planScope'],s['planProvider'],s['planBatch'])

    @Slot(result='QVariantList')
    def agentPresets(self) -> list:
        from ck3loc.app.translation_sessions import PRESETS
        return [dict(mode=name,rows=rows,workers=workers) for name,(rows,workers) in PRESETS.items()]

    @Slot(result='QVariantMap')
    def agentPreferences(self) -> dict:
        from ck3loc.app.translation_sessions import preferences
        return preferences(self.library)

    @Slot('QVariantMap')
    def saveAgentPreferences(self, values: dict) -> None:
        from ck3loc.app.translation_sessions import save_preferences
        save_preferences(self.library,values)

    @Slot(str,str)
    def agentSessions(self, sid: str, action: str) -> None:
        if self.state.get('sessionLoading') or self.state['system']!='mcp':
            return
        library = self.library
        def fetch():
            if action in ('review','apply'):
                execute(library,'translation_session_review',dict(session_id=sid))
            elif action in ('pause','resume'):
                execute(library,'translation_session_control',dict(session_id=sid,action=action))
            return execute(library,'translation_session_status',{})
        self._emit(sessionLoading=True)
        self._submit('agentSessions',action,fetch)

    def _batch_identity(self) -> str:
        from ck3loc.app.operations import _digest
        from ck3loc.core import settings
        s = self.state
        provider = s['planProvider']
        model = s['planOptions'].get('model') or (s.get('plan') or {}).get('model','')
        return _digest([self.library.profile.id, provider, model,
                        settings.get('openai_base_url') if provider=='openai' else ''])

    @Slot(result='QVariantMap')
    def batchProfile(self) -> dict:
        from ck3loc.core import settings
        return (settings.get('batch_profiles') or {}).get(self._batch_identity(),{})

    @Slot(bool,int,int,int,int,int)
    def adaptivePlan(self, enabled, context, output, reserve, batch, workers):
        from ck3loc.core import adaptive, settings
        s = self.state
        if s['system'] not in ('quick','bulk') or s['planProvider'] not in adaptive.MODELS:
            return
        opts = s['planOptions'].copy()
        if enabled:
            profile = dict(context_window=context,response_tokens=output,reserve_percent=reserve,workers=workers)
            profiles = settings.get('batch_profiles') or {}
            profiles[self._batch_identity()] = dict(profile,batch=batch)
            settings.set_value('batch_profiles',profiles)
            opts.update(profile,adaptive=True)
        else:
            for field in ('adaptive','context_window','reserve_percent','response_tokens','workers'):
                opts.pop(field,None)
        self._data['planOptions'] = opts
        self.replan(s['planScope'],s['planProvider'],batch)

    @Slot()
    def toggleWebPack(self) -> None:
        from ck3loc.providers.web_pack import AUTO_ROWS
        s = self.state
        if s['system'] not in ('quick','bulk') or not s['planProvider'].endswith('_free'):
            return
        enabled = not s['planOptions'].get('web_pack')
        self._data['planOptions'] = dict(s['planOptions'],web_pack=enabled,workers=1)
        self.replan(s['planScope'],s['planProvider'],AUTO_ROWS if enabled else 40)

    @Slot(str,str,int)
    def replan(self, scope, provider, batch):
        from ck3loc.providers.registry import PROVIDERS
        from ck3loc.providers.web_pack import MAX_ROWS, AUTO_ROWS
        if self.state['system'] not in ('quick','bulk'):
            return
        self.plan_serial += 1
        library, ids, chosen = self.library,self.plan_ids[:],self.plan_selection
        options = self.state.get('planOptions',{}).copy()
        playset = self.playsets.get(self.playset)
        if provider!=self.state.get('planProvider'):
            for field in ('model','response_tokens','workers','web_pack','adaptive','context_window','reserve_percent'):
                options.pop(field,None)
        from ck3loc.core.provenance import LLM_PROVIDERS
        from ck3loc.providers.web_pack import MAX_BYTES, char_limit
        if provider not in LLM_PROVIDERS or scope != 'remaining':
            options.pop('replace_service', None)
        self._data.update(packChars=char_limit(provider),packBytes=MAX_BYTES)
        if provider.endswith('_free'):
            options.setdefault('web_pack',True)
            if options['web_pack'] and batch > MAX_ROWS:
                batch = AUTO_ROWS
        self._data['planOptions'] = options
        service = PROVIDERS.get(provider)
        worker_limit = getattr(service,'max_workers',8) or 8
        if options.get('web_pack'):
            worker_limit = getattr(service,'packed_workers',worker_limit)
        self._emit(planning=True,planRows=[],planPage=0,planError='',quickFailure='',planScope=scope,
                   workerLimit=1 if provider=='external_llm' else worker_limit,
                   planProvider=provider,planBatch=batch,
                   batchLimit=10000 if options.get('adaptive') or provider=='external_llm' else MAX_ROWS if options.get('web_pack') else getattr(PROVIDERS.get(provider),'batch_size',1000))
        def build():
            if not ids:
                raise ValueError(tr('Нет модов в выборке'))
            selection = dict(ids=ids,group=scope)
            if scope=='selected':
                if not chosen:
                    raise ValueError(tr('Выберите строку'))
                view, marked = chosen
                selection = dict(selection_id=save_selection(library, ids[0], view, marked))
            if playset:
                selection.update(playset_id=playset['id'],playset_revision=playset['revision'])
            if provider=='external_llm':
                selection['part_size'] = batch
            return execute(library,'translation_preview',dict(selection,provider=provider,batch=batch,**options))
        self._submit('plan',str(self.plan_serial),build,4)

    @Slot(int)
    def inspectPlan(self, index):
        plan = self.state['plan']
        if self.state['planning'] or not plan or self.state['system'] not in ('quick','bulk'):
            return
        library = self.library
        self.plan_serial += 1
        self._emit(planning=True,planPage=max(index,0),planRows=[])
        args = dict(plan_id=plan['plan_id'],offset=max(index,0)*50,limit=50,include_reused=True)
        self._submit('continuePlan' if index<0 else 'planRows',str(self.plan_serial),
                     lambda: execute(library,'plan_rows',args),4)

    def preferencesChanged(self, values: dict) -> None:
        if 'ui_lang' in values:
            i18n.set_language(values['ui_lang'])
            self._data['uiLang'] = i18n.current_language()
            if self._data.get('game'):
                self._data['connection'] = connection(self._data['game'])
            self._data['originLabels'] = [tr(ORIGINS.get(k,k)) for k in self._data['origins']]
            if self.library:
                self.providers = {mid:source_titles(view) for mid,view in self.views.items()}
                self._row_cache.clear()
                self._publish()
            if self.current:
                self._data.update(self._details())
            if self.line_model.rowCount():
                start = self._data['offset']
                self._data['lines'] = [line_data(row) for row in self.matches[start:start+7]]
                self.line_model.dataChanged.emit(self.line_model.index(0),
                    self.line_model.index(self.line_model.rowCount()-1),[Qt.UserRole])
        if values.keys() & {'steam_path','games_path','game_install_paths'}:
            cfg = settings.load()
            self._data['games'] = game_tiles(cfg['steam_path'], config=cfg)
        if 'community_db_enabled' in values:
            self.checkCommunity()
            if self.library:
                self.match_dirty = True
                self._publish()
            if self.state['section']=='glossary' and not self.state['termEditing']:
                self.listRecords('glossary',self.state['recordQuery'],0)
        self.notifications.update({k:v for k,v in values.items() if k.startswith('notify_')})
        for field,key in [('source','source_lang'),('target','target_lang'),('compact','compact'),
                          ('showCovers','show_covers_in_list'),('collapsed','collapsed'),('dateFormat','date_format'),
                          ('coverageFormat','coverage_format')]:
            if key in values:
                self._data[field] = values[key]
        if 'theme' in values:
            self._data.update(theme=values['theme'],dark=uses_dark(values['theme']))
            self.requested.emit('theme')
        if values.keys() & {'source_lang','target_lang','steam_path','games_path','game_install_paths',
                            'local_mods_path','folders','extra_mod_folders'}:
            self._reset_lines()
            self._data.update(active='',tab=0)
            self.selected.clear()
            self._start_scan()
        elif values.keys() & {'provider_detect','provider_min_ratio','provider_min_keys'}:
            self.match_dirty = True
            self._publish()
        else:
            self.changed.emit()

    @Slot(str)
    def workshopQueue(self, cancel):
        library = self.library
        if not library or library.profile.id!='ck3' or self.state['system']!='mcp':
            return
        self.workshop_serial += 1
        self._emit(workshopLoading=True,message='')
        def load():
            if cancel:
                workshop_requests.status(library,cancel,cancel=True)
            return workshop_requests.pending(library)
        self._submit('workshopQueue',str(self.workshop_serial),load,3)

    @Slot(str)
    def reviewWorkshop(self, token):
        if self.state['busy'] or self.state['system']!='mcp':
            return
        key = next((r['id'] for r in self.state['workshopRequests'] if r['request_id']==token),None)
        if key not in self.views or key not in self.mods or self.views[key].snapshot.patch:
            self.note(tr('Мод не найден или ещё не проиндексирован'))
            return
        self.openMod(key)
        self._publication(token)

    @Slot()
    def steamChanged(self):
        session = self.steam.session if self.steam.data['connected'] else None
        if session is getattr(self,'mine_session',None):
            return
        previous = getattr(self,'mine_session',None)
        self.mine_session = session
        self.search_owned.clear()
        self.changed.emit()
        if not previous:
            return
        self.mine_serial += 1
        if self.state['myPublications'] or self.state['mineLoading']:
            self._emit(myPublications=[],mineLoading=False,authorKey='',authorTab='overview',authorPage={})
            if self.state['system']=='patchHub':
                self.myPatches(False)

    @Slot()
    def _mine_account_changed(self):
        community = self.parent().community
        identity = (community.serial, community.client)
        if identity == self._mine_identity:
            return
        self._mine_identity = identity
        if not (getattr(self,'_mine_inventory',None) or self._mine_pending):
            return
        self._mine_inventory = self._mine_review = None
        self.mine_serial += 1
        self._emit(mineLoading=False,myPublications=[],authorReview={})
        if self.state['system']=='patchHub':
            self.myPatches(False,auto=False)

    @Slot(str,str)
    def _mine_item_updated(self, item: str, change: str) -> None:
        inventory = getattr(self,'_mine_inventory',None)
        if not inventory or self._mine_library is not self.library or item not in inventory['cards']:
            return
        rows = self.state['myPublications']
        if change=='deleted':
            inventory['cards'].pop(item)
            rows = [r for r in rows if r['item']!=item]
        elif change in workshop_requests.VISIBILITY:
            visibility = workshop_requests.VISIBILITY[change]
            inventory['cards'][item]['visibility'] = visibility
            rows = [dict(r,visibility=visibility) if r['item']==item else r for r in rows]
        else:
            return
        self.mine_serial += 1
        self._mine_review = None
        self._mine_pending = False
        self._emit(myPublications=rows,mineLoading=False,authorReview={})

    @Slot()
    def syncMyPatches(self) -> None:
        self.myPatches(True, sync=True)

    @Slot(bool)
    def myPatches(self, online=False, *, sync=False, auto=True):
        if self.state['system']!='patchHub' or not self.library:
            return
        self.mine_serial += 1
        library,mods = self.library,self.mods.copy()
        self._mine_review = None
        self._mine_pending = sync
        self._mine_auto = auto
        self._emit(mineLoading=True,hubNotice='',authorReview={})
        community = getattr(self.parent(),'community',None)
        if community and not hasattr(self,'_mine_identity'):
            community.changed.connect(self._mine_account_changed)
            community.publicationUpdated.connect(self._mine_item_updated)
            self._mine_identity = (community.serial, community.client)
        client = community.client if community else None
        cached = self._mine_inventory if getattr(self,'_mine_library',None) is library else None
        session = getattr(self,'mine_session',None)
        owner = getattr(session,'ugc',None) or session
        def read_owned():
            inventory = None if online else cached
            if sync:
                from ck3loc.infra import steam_community
                account = client or steam_community.restore()
                if account:
                    try:
                        if account is not client and session and account.owner!=getattr(session,'steam_id',''):
                            raise PermissionError
                        inventory = publication.owner_cards(library,account)
                    finally:
                        if account is not client:
                            account.close()
            rows = publication.mine(library,mods,online=online,owner=owner,inventory=inventory)
            art = {}
            for row in rows:
                mid = row['id']
                if mid not in mods:
                    continue
                image = decode_cover(mods[mid],library.cache)[0]
                pair = workshop_artwork(image,library.target)
                if pair:
                    art[mid] = pair.square.scaledToWidth(512,Qt.SmoothTransformation)
            return rows,art,inventory
        self._submit('mine' if online else 'mineLocal',str(self.mine_serial),read_owned,2)

    @Slot(str,result='QVariantList')
    def authorOriginals(self, item: str) -> list:
        taken = {r['id'] for r in self.state['myPublications']}
        return sorted([dict(id=mid,name=f'{self.mods[mid].name}    {mid}')
                       for mid,view in self.views.items() if mid in self.mods and mid not in taken
                       and mid!=item and view.snapshot.complete and not view.snapshot.patch],
                      key=lambda m:m['name'].casefold())

    @Slot(str,str)
    def reviewAuthorLink(self, mid: str, item: str):
        self._author_link(mid,item)

    @Slot(str,str,bool)
    def decideAuthorLink(self, mid: str, item: str, accepted: bool):
        plan = getattr(self,'_mine_review',None)
        if not plan or (mid,item)!=(plan['id'],plan['item']):
            return
        self._mine_review = None
        self._emit(authorReview={})
        if accepted:
            self._author_link(mid,item,plan)

    def _author_link(self, mid: str, item: str, plan=None):
        from ck3loc.app import chat_workshop_owned
        from ck3loc.app.operations import _digest
        if (self.state['system']!='patchHub' or self.state['mineLoading'] or self.state['busy']
                or getattr(self,'_mine_library',None) is not self.library or not self._mine_inventory):
            return
        row = next((r for r in self.state['myPublications'] if r['item']==item),None)
        if not row or row['id'] or not row['ownerConfirmed'] or row['ambiguous']:
            return
        detach = bool(row['missingOriginal'])
        if (detach and mid!=row['missingOriginal']
                or not detach and not any(m['id']==mid for m in self.authorOriginals(item))):
            return
        args = dict(action='workshop_detach' if detach else 'workshop_attach',id=mid,item=item)
        library,client = self.library,self.parent().community.client
        owner_ref = self._mine_inventory['owner']
        self.mine_serial += 1
        self._emit(mineLoading=True,authorReview={},hubNotice='')
        def link():
            result = chat_workshop_owned.change(library,args,_digest(plan) if plan else '',client=client)
            if not plan and not detach and result['owner_ref']!=owner_ref:
                raise PermissionError
            return result
        self._submit('mineCommit' if plan else 'mineReview',str(self.mine_serial),link,2)

    @Slot(str,str)
    def forgetPublication(self, key: str, item: str) -> None:
        if (self.state['system']!='patchHub' or key not in self.mods or self.state['busy']
                or self.state['mineLoading'] or not item):
            return
        try:
            publication.detach(self.library,self.mods[key],item)
        except (OSError,ValueError) as exc:
            self.note(exc)
            return
        self.authorSection('','overview',0)
        self.myPatches(False)

    @Slot(str)
    def editPublication(self, key):
        if (self.state['system']=='patchHub' and not self.state['busy'] and key in self.views
                and any(row['id']==key for row in self.state['myPublications'])):
            self._publication(inline=key)

    @Slot(str,str,int)
    def authorSection(self, key: str, section: str, page: int = 0) -> None:
        if self.state['system']!='patchHub' or self.state['busy'] or page<0:
            return
        if section=='publication':
            self.editPublication(key)
            return
        self.report_serial += 1
        self._emit(authorKey='',authorTab=section,authorPage={})
        if section not in ('lines','changes','history') or key not in self.views:
            return
        view,mod = self.views[key],self.mods[key]
        start = page*50
        def read():
            if section=='lines':
                values = view.lines
                rows = [dict(key=r.key,before=r.text,after=r.target) for r in values[start:start+50]]
            else:
                values = describe(mod,view.snapshot)[section]
                rows = values[start:start+50]
            return dict(rows=rows,page=page,total=len(values),more=start+50<len(values))
        self._submit('author',str(self.report_serial),read,3)

    def _publication(self, token='', *, inline=''):
        key = inline or self.state['active']
        if self.state['uploading']:
            self.note(tr('Дождитесь завершения SteamCMD'))
            return
        if key not in self.views or self.state['busy']:
            return
        library, mod, view = self.library,self.mods[key],self.views[key]
        self.workshop_plan = None
        if inline:
            self.report_serial += 1
        self._emit(system='patchHub' if inline else 'publication',authorKey=inline,
                   authorTab='publication' if inline else '',busy=not inline,authorPage={},publication={},message='')
        def load():
            plan = workshop_requests.review(library,token,mod,view) if token else None
            draft = (dict(pages=plan['pages'],language=plan['language'],id=plan['item'],
                          includeCover=plan['includeCover'],requireOriginal=plan.get('requireOriginal',True),
                          versions=list(plan.get('versions', [])),
                          request=token,client=plan['client'],
                          access=workshop_requests.VISIBILITY[plan['visibility']]) if plan
                     else publication.load(library,mod))
            from ck3loc.app.workshop import metadata_plan
            metadata = metadata_plan(key,draft.get('requireOriginal',True),draft.get('versions',[]))
            if mod.game != 'ck3':
                metadata.pop('database', None)
            draft.update(metadata=metadata,
                         credit=publication.CREDIT,repository=publication.REPOSITORY,
                         versionOptions=publication.VERSION_OPTIONS.get(str(library.profile.app_id),[]),
                         signatures={key: list(publication.signature(key)) for key in publication.SIGNATURES},
                         database=publication.DATABASE if mod.game=='ck3' else '',
                         languages=publication.LANGUAGES,owned=len(publication.owned(view)),
                         total=view.summary['eligible'])
            image = decode_cover(mod,library.cache)[0]
            art = workshop_artwork(image,library.target)
            square = art.square if art else publication_cover(None,library.target,mod.name)
            return draft, square, art, plan
        if inline:
            self._submit('inlinePublication',str(self.report_serial),load,4)
        else:
            self._submit('publication',key,load,4)

    @Slot(str,str,result=str)
    def credited(self, text, language='ru'):
        return publication.credited(text,language or 'ru',include_database=self.state['game']=='ck3')

    def _publication_key(self) -> str:
        if self.state['system']=='patchHub':
            return self.state['authorKey']
        return self.state['active'] if self.state['system']=='publication' else ''

    @Slot()
    def refreshWorkshopVersions(self):
        from ck3loc.infra import steam_catalog
        s = self.state
        if not self._publication_key() or not s['publication'] or s['publication'].get('fetchingTags'):
            return
        app_id = int(self.library.profile.app_id)
        self._emit(publication=dict(s['publication'],fetchingTags=True))
        self._submit('versions',self._publication_key(),lambda:steam_catalog.versions(app_id))

    @Slot('QVariantMap',str,str,bool,str,str,int,bool,bool,'QVariantList')
    def sendWorkshop(self, pages, language, item, use_art, executable, account, visibility, confirmed, require_original=True,versions=None):
        from ck3loc.app.workshop import upload, verify_owner
        s = self.state
        key = self._publication_key()
        session = self.steam.session
        if not session or not self.steam.data['connected'] or session.account!=account or str(session.exe)!=executable:
            self.note(tr('Войдите в Steam перед отправкой'))
            return
        if (not confirmed or s['publication'].get('sentItem') or s['uploading']
                or (s['authorKey'] and item!=s['publication'].get('id')) or s['busy'] or key not in self.views
                or not s['publication'] or not s['publication'].get('owned')):
            return
        library, mod, view = self.library,self.mods[key],self.views[key]
        files = self.publication_files
        if use_art and not files:
            self.note(tr('Нет исходной иллюстрации. Добавьте обложку мода перед отправкой.'))
            return
        plan = self.workshop_plan
        if plan:
            if (plan['id']!=key or plan['item']!=item or plan['language']!=language or
                    plan.get('requireOriginal',True)!=require_original or
                    plan.get('versions', []) != (versions or []) or
                    plan['includeCover']!=use_art or workshop_requests.VISIBILITY[plan['visibility']]!=visibility):
                self.note(tr('Изменились параметры публикации'))
                return
            pages = plan['pages']
            versions = list(plan.get('versions', []))
        owner = getattr(session, 'steam_id', '')
        database = s['publication'].get('metadata',{}).get('database','')
        self._emit(busy=True,uploading=True,backgroundItem='',message=tr('Дождитесь завершения SteamCMD'))
        def send():
            claimed = False
            receipt = ''
            try:
                verify_owner(session, account, owner, str(library.profile.app_id), item.strip())
                cover = files if use_art else None
                if plan:
                    workshop_requests.claim(library,plan,mod,view)
                    claimed = True
                data = upload(library,mod,view,pages,language,item.strip(),cover,executable=executable,
                              account=account,visibility=visibility,confirmed=confirmed,transport=session.publish,ugc=getattr(session,'ugc',None),
                              require_original=require_original,versions=versions,
                              request_id=plan['request_id'] if plan else '', submit_owner=owner)
                candidate = data.get('id')
                if (not isinstance(candidate,str) or not candidate.isascii() or not candidate.isdecimal()
                        or candidate.startswith('0') or len(candidate)>20 or int(candidate)>=2**64
                        or candidate==mod.mod_id or item.strip() and candidate!=item.strip()):
                    raise ValueError(tr('Проверьте ID Workshop'))
                receipt = candidate
                data = dict(data, sentItem=receipt)
                if data.get('saveFailed'):
                    return data,tr('Опубликовано в Steam. Восстановите локальную связь. ID ')+receipt
                try:
                    from ck3loc.app.workshop_bundle import complete
                    data['bundle'] = complete(library,mod.mod_id,receipt,owner=owner,
                                              title=pages[language]['title'],versions=versions or [],
                                              require_original=require_original,cover=cover,visibility=visibility,
                                              database=database)
                    return data,_bundle_message(receipt,data['bundle'])
                except Exception:
                    # The files were accepted. Preserve that receipt even on a lost metadata reply.
                    data['bundle'] = dict(state='unconfirmed',missing=[])
                    return data,_bundle_message(receipt,data['bundle'])
            except (ValueError,OSError) as exc:
                return {} if plan else publication.load(library,mod),str(exc)
            finally:
                if claimed:
                    workshop_requests.finish(library,plan,receipt)
        self._submit('steamUpload',key,send,5)

    @Slot('QVariantMap',str,str,bool,bool,bool,'QVariantList')
    def savePublication(self,pages,language,item,use_art,prepare,require_original=True,versions=None):
        s = self.state
        key = self._publication_key()
        if (s['authorKey'] and item!=s['publication'].get('id')) or s['busy'] or key not in self.views or not s['publication']:
            return
        library, mod, view = self.library,self.mods[key],self.views[key]
        image = self.covers.images.get(self.publication_art)
        files = self.publication_files
        self._emit(busy=True,message='')
        def save():
            args = library,mod,pages,language,item.strip()
            if prepare:
                data = (files or png_bytes(image)) if image is not None and use_art else None
                publication.prepare(library,mod,view,pages,language,item.strip(),data,include_cover=use_art,require_original=require_original,versions=versions)
            else:
                publication.save(*args,include_cover=use_art,require_original=require_original,versions=versions)
            return dict(publication.load(library,mod),prepared=prepare)
        self._submit('package',key,save,5)

    def _hub_extras(self, originals: set[str], entries: dict) -> list[dict]:
        """Show non-searchable library entries only in the desktop's All mods filter."""
        extras = []
        for mid, mod in self.mods.items():
            if mid in originals or mid in self.hidden_mods or (self.playset and mid not in entries):
                continue
            view = self.views.get(mid)
            if not view:
                reason = 'Ошибка чтения' if self.finished else 'Индексация'
            elif not view.snapshot.complete:
                reason = 'Ошибка чтения'
            elif view.snapshot.patch:
                reason = 'Русификатор'
            elif view.summary['eligible']:
                continue  # Still loading the overview.
            else:
                reason = 'Технические' if view.snapshot.rows else 'Без локализации'
            extras.append(dict(id=mid,name=mod.name,modified=mod.modified,cover=self._thumbnail_url(mid),
                               excluded=tr(reason),matches=[],search_url='',eligible=0,translated=0,
                               remaining=0,placeholder=0,stale=0,missing=0))
        return extras

    @Slot('QVariantList')
    def refreshPatchDates(self, ids):
        from ck3loc.app.collection import refresh_dates
        if self.state['system']!='patchHub' or self.state['hubLoading'] or self.state['hubSearching']:
            return
        allowed = {r['id'] for r in self.state['hubRows'] if r['search_url'] and r['matches']}
        mods = {k:self.mods[k] for k in ids if k in allowed and k in self.mods}
        if not mods:
            return
        library = self.library
        self.hub_serial += 1
        self._emit(hubLoading=True,hubNotice=tr('Обновить даты'))
        self._submit('hubDates',str(self.hub_serial),lambda:(*refresh_dates(library,mods),set(mods)),1)

    def save_patch_queue(self, *, discard=False) -> None:
        if not getattr(self,'hub_batch',None) or not self.library:
            return
        pending = list(self.hub_pending)
        if self.state.get('hubCurrent'):
            pending.insert(0,self.hub_current)
        try:
            patch_resume.save(self.library,self.hub_scope[0],self.mods,[] if discard else pending,
                              total=self.hub_total,failed=self.hub_failed,paused=self.state['hubPaused'],
                              progress=self.hub_batch.checkpoint() if pending and not discard else {})
        except OSError:
            self.note(tr('Кэш поиска недоступен'))

    def _apply_search_evidence(self):
        if self.hub_rematch:
            self.hub_rematch = False
            self.match_dirty = True
            self._publish()

    def cancel_patch_requests(self) -> None:
        self.hub_retry.stop()
        self.hub_pending.clear()
        if getattr(self,'hub_batch',None):
            self.hub_batch.close()
        self.hub_batch = None

    def _open_hub(self, refresh=False):
        from ck3loc.app.collection import overview
        if self.state['hubSearching']:
            if self.hub_scope == (self.playset, frozenset(self.hidden_mods)):
                self._emit(system='patchHub')
                return
            self.cancel_patch_requests()
        self.hub_refresh = False
        self.hub_serial += 1
        library,mods,views = self.library,self.mods.copy(),self.views.copy()
        counts = self.term_counts
        members = self.playsets.get(self.playset,{}).get('entries')
        ids = [k for k in mods if k not in self.hidden_mods and (members is None or k in members)]
        keep = refresh or self.state['system']=='patchHub'
        self._emit(system='patchHub',hubLoading=True,hubRows=self.state['hubRows'] if keep else [],
                   hubNotice=self.state['hubNotice'] if refresh else '',hubSearching=False,hubPaused=False,hubCurrent='')
        cache = self.patch_counts.copy()
        self._submit('hub',str(self.hub_serial),lambda:overview(library,mods,views,counts,ids,cache),2)
        if not refresh:
            self.check_subscriptions()

    @Slot()
    def pausePatchSearch(self):
        if self.state['system'] != 'patchHub' or not self.state['hubSearching']:
            return
        self._emit(hubPaused=not self.state['hubPaused'])
        self.save_patch_queue()
        if not self.state['hubPaused'] and not self.state.get('hubCurrent'):
            self._next_patch()

    @Slot('QVariantList')
    def findPatches(self, ids):
        if self.state['system']!='patchHub' or self.state['hubLoading']:
            return
        if self.state['hubSearching']:
            self.save_patch_queue(discard=True)
            self.cancel_patch_requests()
            self.hub_serial += 1
            self._emit(hubSearching=False,hubPaused=False,hubCurrent='',hubNotice=tr('Поиск остановлен'))
            self._apply_search_evidence()
            return
        eligible = {r['id'] for r in self.state['hubRows'] if r['search_url']}
        selected = [k for k in dict.fromkeys(ids) if k in eligible]
        if selected:
            self._begin_patch_search(selected,total=len(selected),bulk=len(selected)>1)

    def _begin_patch_search(self, ids, *, total, bulk, failed=0, paused=False, progress=None):
        from ck3loc.infra.steam_catalog import SearchBatch
        self.hub_pending = deque(ids)
        self.hub_failed = failed
        self.hub_batch = SearchBatch(bulk=bulk)
        if self.library.profile.id == 'ck3' and self.library.vanilla:
            self.hub_batch.enable_native()
        self.hub_batch.restore(progress or {})
        self.hub_scope = self.playset, frozenset(self.hidden_mods)
        self.hub_total = total
        self.hub_restore_checked = True
        self._data.update(hubTotal=total,hubDone=total-len(ids),hubPaused=paused,hubSearching=True,hubCurrent='')
        self.hub_serial += 1
        self.save_patch_queue()
        self._next_patch()

    @Slot(str,str,int,result=bool)
    def patchDateFits(self, original: str, patch: str, months: int) -> bool:
        from ck3loc.app.collection import patch_date_fits
        return patch_date_fits(original,patch,months)

    def _resume_patch(self) -> None:
        if self.hub_retry_serial == self.hub_serial and self.state['hubSearching']:
            self._next_patch()

    def _next_patch(self):
        from ck3loc.infra.steam_catalog import retry_seconds
        self.hub_retry.stop()
        from ck3loc.app.collection import search_one
        self._data['hubDone'] = self.hub_total-len(self.hub_pending)
        if not self.hub_pending:
            self.hub_batch.close()
            self.hub_batch = None
            self._emit(hubSearching=False,hubPaused=False,hubCurrent='',hubNotice=(
                tr('Проверено модов')+f'  {self.hub_total-self.hub_failed} / {self.hub_total}    '+
                tr('Ошибки')+f'  {self.hub_failed}'))
            self._apply_search_evidence()
            if self.hub_refresh and self.state['system']=='patchHub':
                self._open_hub(refresh=True)
            return
        if self.state['hubPaused']:
            self.hub_batch.release_native()
            self._emit(hubCurrent='',hubNotice=tr('На паузе'))
            return
        delay = retry_seconds()
        if delay:
            name = self.mods[self.hub_pending[0]].name
            notice = tr('Лимит Steam. Повтор через {seconds} с').format(seconds=delay)
            batch = self.hub_batch
            if batch.endpoint:
                source = f'Steam (Retry-After {batch.retry_after:g}s)' if batch.retry_after else 'LexLoom'
                stage = tr('Зависимости' if batch.endpoint == 'filedetails' else 'Поиск в Steam')
                code = 'Steamworks 84' if batch.endpoint == 'steamworks' else 'HTTP 429'
                notice += f"    {tr('Пауза')} — {source}    {stage}    {code} ×{batch.limits}"
            self._emit(hubSearching=True,hubCurrent='',hubNotice=f'{notice}    {name}')
            self.hub_retry_serial = self.hub_serial
            self.hub_retry.start()
            return
        self.hub_current = self.hub_pending.popleft()
        library,mod,batch = self.library,self.mods[self.hub_current],self.hub_batch
        transport = 'Steamworks' if batch.native else 'Steam Community'
        self._emit(hubSearching=True,hubCurrent=self.hub_current,
                   hubNotice=tr('Идёт поиск…')+f'    {transport}    {mod.name}')
        self._submit('hubSearch',str(self.hub_serial),self._authenticated_search(
            lambda:search_one(library,mod,batch)),1)

    @Slot(str)
    def copyConnection(self, field: str) -> None:
        from PySide6.QtGui import QGuiApplication
        if field in ('prompt', 'english', 'json'):
            QGuiApplication.clipboard().setText(self.state['connection'][field])

    @Slot(result=str)
    def repairProgress(self):
        if not self.repair_plan:
            return ''
        if not self._data.get('pollingRepair'):
            library, sid = self.library, self.repair_plan['session_id']
            self._data['pollingRepair'] = True
            self._submit('repairProgress', sid, lambda: execute(
                library, 'translation_session_status', dict(session_id=sid)))
        return self._data.get('repairProgress', '')

    @Slot(int, result='QVariantList')
    def repairPage(self, offset):
        from .game_repair import page
        plan = self.repair_plan
        if not plan or not 0 <= offset < plan['total']:
            return []
        names = {p['id']: p['name'] for p in plan['projects']}
        rows = page(self.library, plan, offset)
        return [dict(name=names.get(r['project'], r['project']), key=r['key'],
                     route=r.get('method', 'Codex'), text=r.get('text') or r.get('target', ''))
                for r in rows]

    def _repair(self, action):
        from . import game_repair
        library, plan = self.library, self.repair_plan
        if (not library or library.profile.id != 'ck3' or self.state['repairBusy']
                or self.state['busy']):
            return
        if action == 'repairPreview' and not plan:
            self._emit(repairBusy=True, repairMessage='', repairProgress='', pollingRepair=False)
            self._submit(action, '', lambda: game_repair.preview(library))
        elif action == 'repairApply' and plan:
            self._emit(repairBusy=True)
            self._submit(action, '', lambda: game_repair.apply(library, plan))
        elif action == 'repairCancel' and plan:
            self.repair_plan = None
            self._emit(repair={})
            self._submit(action, '', lambda: game_repair.discard_preview(library, plan['session_id']))

    @Slot(str)
    def command(self, name):
        if name in ('repairPreview', 'repairApply', 'repairCancel'):
            self._repair(name)
            return
        if name == 'gameAudit':
            self._check_journal(force=True)
            return
        if (name=='home' and self.state['system']=='records' and self.state['section']=='links'
                and self.state['lookupFromHub']):
            self.report_serial += 1
            self._emit(system='patchHub',section='',patch={},lookupId='',lookupName='',records=[],
                       loadingRecords=False,hubReturn=False,lookupFromHub=False,
                       steamSearching=False,steamStatus='')
            return
        if name=='home' and self.state['system']=='patch':
            page = self.state['patch']
            if page.get('fromSearch'):
                self.report_serial += 1
                self._emit(system='records',patch={},loadingRecords=False,steamSearching=False)
                return
            if page.get('fromHub'):
                self.report_serial += 1
                self._emit(system='patchHub',patch={},loadingRecords=False,hubReturn=False)
                return
        if self.state['system']=='patchHub' and self.state['authorKey'] and self.state['busy']:
            return
        if self.state['system']=='patchHub' and name!='patchHub':
            self._data.update(authorKey='',authorTab='',authorPage={})
            self.report_serial += 1
            if self.state['hubSearching']:
                # Finish the in-flight request, but send no more titles until explicit resume.
                self.hub_retry.stop()
                self._data.update(hubPaused=True)
                self.save_patch_queue()
                if not self.state['hubCurrent']:
                    self._next_patch()
            else:
                self.hub_serial += 1
                self._data.update(hubLoading=False,hubRows=[])
        if name=='patchHub' and not self.state['busy']:
            if self.library:
                self._open_hub()
            else:
                self._emit(system='patchHub',hubLoading=not self.finished,hubNotice=self.state['message'])
            return
        if self.state['system']=='publication' and self.state['busy']:
            if name=='home' and self.state['uploading']:
                self._emit(system='',busy=False,message=tr('Отправка в Steam продолжается…'))
            return
        if name=='splitPatches':
            settings.set_value('split_patches',not self.state['splitPatches'])
            self._emit(splitPatches=not self.state['splitPatches'])
            self._publish()
            return
        if self.state['system']=='patch' and name in (
                'translate','selected','advanced','write','verify','import','export','remove',
                'publication','workshop','openFolder','reviewQuick','reviewBulk'):
            return
        if self.state['system']=='task' and self.state['busy']:
            if name == 'home':
                self.backgroundRequested.emit()
                if not self.state['busy']:
                    self.back()
            return
        if name=='showUpdate' and self.state['updateReminder']:
            self.enqueue_offer(self.state['updateReminder'])
            return
        if name in ('dismissOffer','skipOffer','openOffer') and self.state['offer']:
            offer = self.state['offer']
            if name=='skipOffer':
                if offer['kind']=='community':
                    settings.set_value('community_db_prompt_enabled',False)
                else:
                    settings.set_value('skipped_update_version',offer['version'])
            if name=='openOffer':
                if offer['kind']=='community':
                    self.requested.emit('communityPage')
                else:
                    from PySide6.QtCore import QUrl
                    from PySide6.QtGui import QDesktopServices
                    QDesktopServices.openUrl(QUrl(offer['url']))
            if offer['kind']=='update':
                self._data['updateReminder'] = {} if name=='skipOffer' else offer
            self._emit(offer=self.offers.popleft() if self.offers else {})
            return
        if name=='publication':
            self._publication()
            return
        if name=='openPackage':
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            path = self.state['publication'].get('package')
            if path and self.state['system']=='publication':
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
            return
        if name in ('undoRecord','applyUndo'):
            s = self.state
            if s['busy'] or s['loadingRecords'] or not self.record_parent or s['system']!='records':
                return
            library, action = self.library,self.record_parent
            if name=='undoRecord' and s['section']=='changes' and s['records']:
                view = self.views.get(s['records'][0]['mod_id'])
                snapshot = view.snapshot if view else None
                self.report_serial += 1
                self._emit(section='undo',records=[],loadingRecords=True,undoSelected=0,recordQuery='',
                           recordPage=0,moreRecords=False)
                self._submit('undoPreview',str(self.report_serial),
                             lambda: review_action(library,action,snapshot=snapshot),5)
            elif name=='applyUndo' and s['section']=='undo' and self.undo_keys:
                keys = self.undo_keys.copy()
                self._emit(busy=True)
                self._submit('undoApplied',str(self.report_serial),lambda: review_action(library,action,keys),5)
            return
        if name == 'database':
            name = 'storage'
        if name == 'lookup':
            self.listRecords('links','',0)
            return
        if name == 'history':
            self._data['historyMod'] = self.state['active']
            self.listRecords('actions','',0)
            return
        if name == 'discardDrafts':
            if self.state['section']=='drafts' and self.record_parent and not self.state['busy']:
                library, job = self.library,self.record_parent
                self._emit(busy=True)
                self._submit('discard',str(self.report_serial),
                             lambda: saved_job(library,job,discard=True),5)
            return
        if name == 'editGlossary':
            if self.state['section'] != 'glossary':
                self.listRecords('glossary','',0)
            self._emit(termEditing=True)
            return
        if name in ('batch','translate','selected','advanced','glossaryBatch'):
            self._begin_plan(name)
            return
        if name in REPORTS:
            self.listRecords(name,self.query if name=='search' else '',0)
            return
        if name in ('mcp','home','api','settings','about'):
            if self.state.get('libraryPlan'):
                self._reset_lines()
                self._data.update(active='',tab=0,libraryPlan=False)
            self.undo_rows = []
            self.undo_keys.clear()
            self.report_serial += 1
            self.plan_serial += 1
            self._emit(system='' if name=='home' else name,lookupId='',lookupName='',section='',records=[],loadingRecords=False,historyMod='',patch={},
                       steamSearching=False,steamStatus='',
                       plan={},planRows=[],planning=False)
            return
        if name == 'checkMcp':
            game = self.state['game']
            self._emit(mcpChecking=True)
            self._submit('mcp','',lambda: check_connection(game))
            return
        if name == 'compact':
            settings.set_value('compact',not self.state['compact'])
            self._emit(compact=not self.state['compact'])
        elif name == 'theme':
            theme = 'light' if self.state['dark'] else 'dark'
            settings.set_value('theme',theme)
            self._emit(theme=theme,dark=theme=='dark')
        self.requested.emit(name)
