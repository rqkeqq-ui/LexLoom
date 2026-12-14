"""Sparse, paged list for QML reports. Only loaded rows can be acted on."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt


CONTINUOUS = ('glossary','derived','candidates','memory','actions','jobs','events')


class RecordList(QAbstractListModel):
    size = 50

    def __init__(self, parent):
        super().__init__(parent)
        self.pages = OrderedDict()
        self.pending = set()
        self.count = 0
        self.reader = None

    def roleNames(self):
        return {Qt.UserRole:b'modelData'}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else self.count

    def row(self, index):
        if not 0 <= index < self.count:
            return {}
        offset = index // self.size * self.size
        rows = self.pages.get(offset)
        if rows is None:
            if offset not in self.pending:
                self.pending.add(offset)
                self.reader(offset)
            return {}
        self.pages.move_to_end(offset)
        return rows[index-offset] if index-offset<len(rows) else {}

    def data(self, index, role):
        if role == Qt.UserRole:
            return self.row(index.row())

    def reset(self, count=0, rows=None, reader=None):
        # Refresh a stable view in place so Qt keeps the selected delegate and scroll offset.
        same_size = count>0 and count==self.count
        if not same_size:
            self.beginResetModel()
        self.count = count
        self.reader = reader
        self.pages.clear()
        self.pending.clear()
        if rows:
            self.pages[0] = rows
        if same_size:
            self.dataChanged.emit(self.index(0),self.index(count-1),[Qt.UserRole])
        else:
            self.endResetModel()

    def supply(self, offset, rows):
        self.pending.discard(offset)
        self.pages[offset] = rows
        while len(self.pages)>12:
            self.pages.popitem(last=False)
        end = min(offset+self.size,self.count)-1
        if end>=offset:
            self.dataChanged.emit(self.index(offset),self.index(end),[Qt.UserRole])
