"""Qt file selection and background execution for glossary CSV exchange."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import os
from pathlib import Path
import tempfile

from PySide6.QtCore import QObject, Property, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from ck3loc.app import term_exchange
from ck3loc.app.chat_changes import StalePlan
from ck3loc.app.operations import _digest
from ck3loc.core.i18n import tr
from .first_run import CK3_LANG_TITLES


def _read(path: Path) -> str:
    with path.open('rb') as stream:
        raw = stream.read(term_exchange.MAX_FILE_BYTES + 1)
    if len(raw) > term_exchange.MAX_FILE_BYTES:
        raise ValueError('CSV too large')
    return raw.decode('utf-8-sig')


def _stamp(path: Path):
    if path.is_symlink() or path.suffix.casefold() != '.csv':
        raise ValueError('Invalid CSV path')
    if not path.exists():
        return None
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').digest()


def _save(path: Path, text: str, original: bytes | None) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
    try:
        tmp.write_bytes(text.encode('utf-8-sig'))
        if _stamp(path) != original:
            raise StalePlan('File changed')
        if original is None:
            os.link(tmp, path)
        else:
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class TermTransfer(QObject):
    changed = Signal()
    completed = Signal()
    finished = Signal(object)

    def __init__(self, bridge, parent):
        super().__init__(parent)
        self.bridge = bridge
        self.finished.connect(self._receive, Qt.QueuedConnection)
        self.running = False
        self.clear()

    @Property('QVariantMap', notify=changed)
    def data(self):
        return self._data

    @Slot()
    def clear(self):
        if not self.running:
            self.path = self.plan = self.library = None
            self._data = {}
            self.changed.emit()

    @Slot(int, result='QVariantMap')
    def row(self, index):
        rows = (self.plan or {}).get('rows', [])
        return rows[index] if 0 <= index < len(rows) else {}

    def _submit(self, work):
        self.running = True
        self.bridge._emit(busy=True)

        def run():
            try:
                result = work()
            except Exception as exc:
                result = exc
            self.finished.emit(result)

        QThreadPool.globalInstance().start(run)

    @Slot(bool, str, str)
    def choose(self, exporting, source, target):
        b = self.bridge
        if (b.state['busy'] or not b.library or source == target
                or source not in CK3_LANG_TITLES or target not in CK3_LANG_TITLES):
            return
        picker = QFileDialog.getSaveFileName if exporting else QFileDialog.getOpenFileName
        name, _ = picker(self.parent(), tr('Обмен терминами'), 'terms.csv', 'CSV (*.csv)')
        if not name:
            return
        self.clear()
        path = self.path = Path(name)
        library = self.library = replace(b.library, source=source, target=target)
        self.original = b.library
        self.exporting = exporting
        self.saving = False

        def preview():
            if exporting:
                return _stamp(path), term_exchange.export_document(library)
            text = _read(path)
            return _digest(text), term_exchange.preview_document(library, text, 'skip')

        self._submit(preview)

    @Slot(bool)
    def submit(self, abort):
        if self.bridge.state['busy'] or not self.plan:
            return
        if self.original is not self.bridge.library:
            self.clear()
            return
        exporting, plan, stamp, path, library = self.exporting, self.plan, self.stamp, self.path, self.library
        policy = 'abort' if abort else 'skip'
        if not exporting:
            plan = dict(plan, conflicts=policy)
            if not term_exchange.can_import(plan):
                return
        self.saving = True

        def save():
            if exporting:
                _save(path, plan['csv_text'], stamp)
            else:
                text = _read(path)
                if _digest(text) != stamp:
                    raise StalePlan('File changed')
                term_exchange.import_document(library, dict(csv_text=text, conflicts=policy), _digest(plan))

        self._submit(save)

    @Slot(object)
    def _receive(self, result):
        self.running = False
        b = self.bridge
        b._emit(busy=False)
        if self.original is not b.library:
            self.clear()
            return
        if isinstance(result, Exception):
            self.plan = None
            message = ('Файл изменился. Выберите его снова.' if isinstance(result, StalePlan)
                       else 'Не удалось сохранить CSV' if self.saving or self.exporting
                       else 'Не удалось прочитать CSV')
            self._data = dict(error=tr(message))
            self.changed.emit()
        elif not self.saving:
            self.stamp, self.plan = result
            self._data = dict(file=self.path.name, path=str(self.path),
                              total=self.plan.get('total', len(self.plan.get('rows', []))),
                              counts=self.plan.get('counts', {}))
            self.changed.emit()
        else:
            if not self.exporting:
                b.match_dirty = True
                b._publish()
                if b.state['section'] == 'glossary':
                    b.listRecords('glossary', b.state['recordQuery'], 0)
            b.note(tr('Глоссарий экспортирован' if self.exporting else 'Глоссарий обновлён'), 'glossary')
            self.completed.emit()
