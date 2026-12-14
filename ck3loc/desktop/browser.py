"""Progressive read-only profile browser."""
from __future__ import annotations

from pathlib import Path
from threading import Event

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QPlainTextEdit, QPushButton, QSplitter, QStackedWidget, QTableView,
    QTabWidget, QVBoxLayout, QWidget,
)

from ck3loc.app.library import Library, Mod, ScanQueue, Selection, Snapshot
from ck3loc.core import settings
from ck3loc.core.i18n import tr, tr_format
from ck3loc.core.profiles import PROFILES
from ck3loc.desktop.browser_assets import thumbnail
from ck3loc.desktop.browser_theme import browser_style


class Grid(QAbstractTableModel):
    def __init__(self, headers):
        super().__init__()
        self.headers = headers
        self.rows = []
        self.icons = {}
        self.hints = {}

    def reset(self, rows=()):
        self.beginResetModel()
        self.rows = rows
        self.icons.clear()
        self.hints.clear()
        self.endResetModel()

    def append(self, item):
        row = len(self.rows)
        self.beginInsertRows(QModelIndex(), row, row)
        self.rows.append(item)
        self.endInsertRows()

    def changed(self, row):
        self.dataChanged.emit(self.index(row, 0), self.index(row, self.columnCount() - 1))

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return tr(self.headers[section])

    def data(self, index, role):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        if role == Qt.DecorationRole and col == 0:
            return self.icons.get(row)
        if role == Qt.ToolTipRole and col == 0 and self.hints.get(row):
            return self.hints[row]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            item = self.rows[row]
            if isinstance(item, list):
                return item[col]
            return (item.key, item.text, item.target or "—", item.file, item.line)[col]


def _table(model, height):
    view = QTableView()
    view.setModel(model)
    view.setSelectionBehavior(QAbstractItemView.SelectRows)
    view.setEditTriggers(QAbstractItemView.NoEditTriggers)
    view.setShowGrid(False)
    view.setWordWrap(False)
    view.setIconSize(QSize(64, 40))
    view.verticalHeader().hide()
    view.verticalHeader().setDefaultSectionSize(height)
    view.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    return view


def _label(text="", role=""):
    widget = QLabel(tr(text))
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(role)
    return widget


class Browser(QMainWindow):
    delivered = Signal(object, str, object, object)

    def __init__(self):
        super().__init__()
        self.cfg = settings.load(default_covers=True)
        self.setWindowTitle("LexLoom — Paradox Localization Manager")
        self.setWindowIcon(QIcon(str(Path(__file__).with_name("rqke-weave.svg"))))
        self.resize(1320, 810)
        self.dark = self.cfg["theme"] == "dark"
        self.setStyleSheet(browser_style(self.dark))
        self.session = Selection()
        self.stop = Event()
        self.folders = {}
        self.delivered.connect(self._receive, Qt.QueuedConnection)
        self._layout()

    def _layout(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame(objectName="top")
        header.setFixedHeight(94)
        top = QHBoxLayout(header)
        top.setContentsMargins(16, 12, 20, 12)
        top.setSpacing(10)
        mark = _label()
        mark.setFixedSize(38, 38)
        mark.setStyleSheet("background:#3769b9; border-radius:10px;")
        mark.setPixmap(self.windowIcon().pixmap(34, 34))
        mark.setAlignment(Qt.AlignCenter)
        mark.setAccessibleName("LexLoom")
        top.addWidget(mark)
        brand = _label("LexLoom", "brand")
        brand.setFixedWidth(90)
        top.addWidget(brand)
        self.counters = []
        for label in ("Всего модов", "Проверено", "С замечаниями"):
            tile = QFrame(objectName="panel")
            box = QVBoxLayout(tile)
            box.setContentsMargins(14, 4, 14, 4)
            box.setSpacing(0)
            number = _label("—", "number")
            self.counters.append(number)
            box.addWidget(number)
            box.addWidget(_label(label, "muted"))
            top.addWidget(tile)
        top.addStretch()
        self.games = QComboBox()
        self.games.setAccessibleName(tr("Выберите игру"))
        self.games.addItem(tr("Выберите игру"), "")
        for game in PROFILES.values():
            self.games.addItem(game.name, game.id)
        self.games.activated.connect(lambda: self.choose(self.games.currentData()))
        top.addWidget(self.games)
        self.scan = QPushButton(tr("Обновить"))
        self.scan.clicked.connect(self.refresh)
        self.scan.setEnabled(False)
        top.addWidget(self.scan)
        root.addWidget(header)
        middle = QHBoxLayout()
        middle.setSpacing(0)
        root.addLayout(middle, 1)
        side = QFrame(objectName="side")
        side.setFixedWidth(154)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(10, 20, 10, 16)
        nav.setSpacing(10)
        back = QPushButton(tr("Библиотека"), objectName="selected")
        back.clicked.connect(self.show_library)
        nav.addWidget(back)
        self.folder = QPushButton(tr("Папка модов"))
        self.folder.clicked.connect(self._folder)
        self.folder.setEnabled(False)
        nav.addWidget(self.folder)
        nav.addStretch()
        nav.addWidget(_label("Только чтение", "muted"))
        theme = QPushButton(tr("Сменить тему"))
        theme.clicked.connect(self._theme)
        nav.addWidget(theme)
        middle.addWidget(side)
        self.pages = QStackedWidget()
        middle.addWidget(self.pages, 1)
        intro = QWidget()
        intro_layout = QVBoxLayout(intro)
        intro_layout.addStretch()
        for text, role in [(self.windowTitle(), "title"), ("Выберите игру на верхней панели", ""),
                           ("Предварительный просмотр локализации. Версии игр не проверены.", "muted")]:
            intro_layout.addWidget(_label(text, role), alignment=Qt.AlignCenter)
        intro_layout.addStretch()
        self.pages.addWidget(intro)
        library = QWidget()
        layout = QVBoxLayout(library)
        layout.setContentsMargins(18, 18, 18, 0)
        layout.setSpacing(14)
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Поиск по названию или ID"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        toolbar.addWidget(self.search, 1)
        self.open = QPushButton(tr("Открыть мод"))
        self.open.clicked.connect(lambda: self.open_row(self.table.currentIndex().row()))
        toolbar.addWidget(self.open)
        layout.addLayout(toolbar)
        self.mods_grid = Grid(("Мод", "Источник", "Всего строк", "Файлы", "Состояние"))
        self.table = _table(self.mods_grid, 54)
        self.table.doubleClicked.connect(lambda index: self.open_row(index.row()))
        self.table.activated.connect(lambda index: self.open_row(index.row()))
        layout.addWidget(self.table)
        self.pages.addWidget(library)
        card = QWidget()
        body = QVBoxLayout(card)
        body.setContentsMargins(18, 18, 18, 0)
        self.title = _label("", "title")
        body.addWidget(self.title)
        self.tabs = QTabWidget()
        self.overview = _label()
        self.overview.setAlignment(Qt.AlignTop)
        self.overview.setWordWrap(True)
        self.overview.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.tabs.addTab(self.overview, tr("Обзор"))
        self.row_grid = Grid(("Ключ", "Оригинал", "Перевод в моде", "Файл", "Строка"))
        self.lines = _table(self.row_grid, 38)
        split = QSplitter(Qt.Vertical)
        split.addWidget(self.lines)
        comparison = QWidget()
        fields = QHBoxLayout(comparison)
        fields.setContentsMargins(0, 10, 0, 0)
        self.details = []
        for label in ("Оригинал", "Перевод в моде"):
            group = QVBoxLayout()
            group.addWidget(_label(label, "muted"))
            field = QPlainTextEdit(readOnly=True)
            field.setAccessibleName(tr(label))
            self.details.append(field)
            group.addWidget(field)
            fields.addLayout(group)
        split.addWidget(comparison)
        split.setSizes([570, 160])
        self.lines.selectionModel().currentChanged.connect(self._selection)
        self.tabs.addTab(split, tr("Строки"))
        body.addWidget(self.tabs)
        self.pages.addWidget(card)
        self.status = _label("Выберите игру", "muted")
        self.status.setFixedHeight(32)
        self.status.setIndent(16)
        root.addWidget(self.status)
        QShortcut("Esc", self, activated=self.show_library)
        QShortcut("F5", self, activated=self.refresh)
        QShortcut("Ctrl+F", library, activated=self.search.setFocus)

    def _theme(self):
        self.dark = not self.dark
        self.setStyleSheet(browser_style(self.dark))

    def _selection(self, index):
        if index.isValid():
            row = self.row_grid.rows[index.row()]
            self.details[0].setPlainText(row.text)
            self.details[1].setPlainText(row.target or "")

    def _folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Папка модов"))
        if folder:
            self.folders[self.session.current.game] = Path(folder)
            self.refresh()

    def choose(self, game: str) -> None:
        if not game:
            self.games.setCurrentIndex(self.games.findData(self.session.current.game))
            return
        self.games.setCurrentIndex(self.games.findData(game))
        self.scan.setEnabled(True)
        self.folder.setEnabled(True)
        self.search.clear()
        self._start(game, "")

    def refresh(self) -> None:
        request = self.session.current
        if request.game:
            self._start(request.game, self.active, restore=True)

    def _start(self, game, active, *, restore=False):
        selected = self.table.selectionModel().selectedRows() if restore else ()
        self.restore_mods = {self.mods[index.row()].mod_id for index in selected}
        self.restore_card = None
        if active:
            current = self.lines.currentIndex()
            key = self.row_grid.rows[current.row()].key if current.isValid() else None
            self.restore_card = (active, key, self.tabs.currentIndex())
        self.stop.set()
        self.stop = Event()
        self.session.begin(PROFILES[game])
        self.mods = []
        self.snapshots = {}
        self.failed = set()
        self.errors = []
        self.done = False
        self.game_status = tr("Чтение игры…")
        self.mods_grid.reset([])
        self.row_grid.reset()
        self.show_library()
        self._status()
        self.active = active
        folder = self.folders.get(game)
        self._submit("ready", None, lambda: Library.installed(game, folder))

    def _submit(self, kind, key, work, priority=0):
        request = self.session.current
        stop = self.stop
        send = self.delivered.emit

        def run():
            if stop.is_set():
                return
            try:
                result = work()
            except Exception as exc:
                result = exc
            if not stop.is_set():
                send(request, kind, key, result)

        QThreadPool.globalInstance().start(run, priority)

    def _receive(self, request, kind, key, result):
        if not self.session.accepts(request):
            return
        if isinstance(result, Exception):
            self.errors.append(str(result))
            if kind == "read":
                self.failed.add(key)
                self.mods_grid.rows[key][4] = tr("Ошибка чтения")
                self.mods_grid.changed(key)
            elif kind == "game":
                self.game_status = tr("Игра недоступна")
            else:
                self.done = True
        elif kind == "ready":
            self.service = result
            stop = self.stop
            send = self.delivered.emit
            queue = self.queue = ScanQueue(result, stop)

            def discover():
                warnings = []
                for item in queue.discover(warnings.append):
                    if stop.is_set():
                        break
                    send(request, "mod", None, item)
                return warnings

            self._submit("found", None, discover, 3)
            self._submit("game", None, lambda: result.index_game(stop.is_set))
        elif kind == "mod":
            self._add(result)
        elif kind == "found":
            self.done = True
            self.errors.extend(result)
            if self.active and not any(m.mod_id == self.active for m in self.mods):
                self.show_library()
        elif kind == "game":
            self.game_status = (tr("Игра не найдена") if result is None else
                                tr_format("Файлов игры проверено {n}", n=result))
        elif kind == "read":
            self.snapshots[key] = result
            count = len(result.rows) if result.complete else "—"
            self.mods_grid.rows[key][2:] = [count, result.files,
                                             tr("Есть замечания" if result.issues else "Готово")]
            self.mods_grid.changed(key)
            if self.mods[key].mod_id == self.active:
                self._display(key, result)
        elif kind == "cover":
            image, reason = result
            if image is not None:
                self.mods_grid.icons[key] = QIcon(QPixmap.fromImage(image))
            self.mods_grid.hints[key] = tr(reason)
            self.mods_grid.changed(key)
            return
        self._status()

    def _add(self, mod: Mod):
        i = len(self.mods)
        self.mods.append(mod)
        source = f"Steam  {mod.mod_id}" if mod.source == "workshop" else tr("Локальный")
        self.mods_grid.append([mod.name, source, "—", "—", tr("Считаем…")])
        self._filter_row(i)
        if mod.mod_id in self.restore_mods and not self.table.isRowHidden(i):
            selection = self.table.selectionModel()
            flags = selection.SelectionFlag
            selection.setCurrentIndex(self.mods_grid.index(i, 0), flags.Select | flags.Rows)
            self.restore_mods.remove(mod.mod_id)
        if self.cfg["show_covers_in_list"]:
            cache, ratio = self.service.cache, self.devicePixelRatioF()
            self._submit("cover", i, lambda: thumbnail(mod, cache, ratio), 1 if i < 20 else -1)
        if i < self.queue.workers:
            self._start_reader()
        if self.active == mod.mod_id:
            self.open_row(i)

    def _start_reader(self):
        queue = self.queue
        send, request = self.delivered.emit, self.session.current

        def consume():
            for i, snapshot in queue.consume():
                send(request, "read", i, snapshot)

        self._submit("worker", None, consume, 2)

    def _status(self):
        counts = len(self.mods), len(self.snapshots), sum(bool(s.issues) for s in self.snapshots.values())
        for label, count in zip(self.counters, counts):
            label.setText(str(count) if self.done or count else "—")
        if not self.done:
            stage = tr("Поиск модов…")
        elif not self.mods:
            stage = tr("Моды не найдены. Проверьте папку модов.")
        elif len(self.snapshots) + len(self.failed) < len(self.mods):
            stage = tr("Чтение модов…")
        else:
            stage = tr("Чтение модов завершено")
        self.status.setText("    |    ".join([stage, self.game_status] + self.errors[:1]))
        self.status.setToolTip("\n".join(self.errors))

    def _filter_row(self, i):
        query = self.search.text().casefold().strip()
        mod = self.mods[i]
        self.table.setRowHidden(i, query not in mod.name.casefold() and query not in mod.mod_id)

    def _filter(self):
        for i in range(len(getattr(self, "mods", ()))):
            self._filter_row(i)

    def has_cover(self, row: int) -> bool:
        return row in self.mods_grid.icons

    def show_library(self) -> None:
        if self.session.current.game:
            self.active = ""
            self.pages.setCurrentIndex(1)
            self.table.setFocus()

    def open_row(self, row: int) -> None:
        if row < 0 or row >= len(self.mods) or self.table.isRowHidden(row):
            return
        mod = self.mods[row]
        if self.active != mod.mod_id:
            self.restore_card = None
        self.active = mod.mod_id
        self.pages.setCurrentIndex(2)
        self.title.setText(f"{mod.name}   /   {self.service.profile.name}")
        self.tabs.setCurrentIndex(1)
        self.tabs.setTabText(1, tr("Строки"))
        for field in self.details:
            field.clear()
        self.row_grid.reset()
        self.overview.setText(tr("Чтение модов…"))
        if row in self.snapshots:
            self._display(row, self.snapshots[row])
        elif row in self.failed:
            self.overview.setText(tr("Ошибка чтения"))
            self.tabs.setCurrentIndex(0)
        else:
            self.queue.promote(row, mod.path)

    def _display(self, row: int, snapshot: Snapshot):
        self.row_grid.reset(snapshot.rows)
        self.tabs.setTabText(1, tr_format("Строки ({n})", n=len(snapshot.rows)))
        mod = self.mods[row]
        if self.restore_card and self.restore_card[0] == mod.mod_id:
            _, key, tab = self.restore_card
            self.restore_card = None
            self.tabs.setCurrentIndex(tab)
            if key is not None:
                for i, line in enumerate(snapshot.rows):
                    if line.key == key:
                        self.lines.setCurrentIndex(self.row_grid.index(i, 0))
                        break
        self.overview.setText("\n\n".join([
            mod.name, str(mod.path), mod.mod_id, f"{snapshot.source} → {snapshot.target}",
            tr_format("Файлов {n}", n=snapshot.files), *snapshot.issues[:12]]))

    def closeEvent(self, event):
        self.stop.set()
        self.session.begin(PROFILES[self.session.current.game or "ck3"])
        super().closeEvent(event)
