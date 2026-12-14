"""Disposable file projections. No connection to the translation database."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import errno
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Iterator

from ck3loc.core.locparser import LocFile


def index_schema(con: sqlite3.Connection) -> bool:
    """A misplaced project or selection database must not receive cache writes."""
    objects = con.execute("SELECT type,name FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'").fetchall()
    if not objects:
        return True
    columns = [row[1] for row in con.execute("PRAGMA table_info(files)")]
    return objects == [('table', 'files')] and columns == ['path', 'digest', 'data', 'checksum']


@contextmanager
def index_lease(path: Path, *, exclusive: bool = False) -> Iterator[None]:
    """Keep the live cache in place while any worker is connected.

    The guard is independent of SQLite so it also works for a damaged database.
    Closing the handle releases the OS lock, including on process termination.
    """
    guard = path.with_suffix('.guard')
    if guard.is_symlink() or path.is_symlink() or (path.exists() and path.stat().st_nlink != 1):
        raise ValueError('Unsafe cache path')
    with guard.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt

            # Each worker holds one byte. Replacing the file needs every byte.
            slots = 128
            for slot in range(1 if exclusive else slots):
                handle.seek(slot)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, slots if exclusive else 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EDEADLK):
                        raise
            else:
                raise BlockingIOError('File index in use')
        else:
            import fcntl

            mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(handle, mode | fcntl.LOCK_NB)
        yield


def stable_bytes(path: Path) -> bytes:
    def identity(stat: os.stat_result) -> tuple[int, ...]:
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    for _ in range(2):
        with path.open("rb") as stream:
            before = identity(os.fstat(stream.fileno()))
            data = stream.read()
            after = identity(os.fstat(stream.fileno()))
        if before == after == identity(path.stat()) and len(data) == before[2]:
            return data
    raise OSError(f"File changed during read: {path.name}")


class FileIndex:
    def __init__(self, path: Path, *, fresh: bool = False):
        self.path = path
        self.fresh = fresh
        self.parsed = 0
        self._stack = ExitStack()
        self.db: sqlite3.Connection | None = None
        self.pending = []
        self.warning = ""

    def __enter__(self) -> FileIndex:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._stack.enter_context(index_lease(self.path))
            self.db = sqlite3.connect(self.path, timeout=1)
            self._stack.callback(self.db.close)
            self.db.execute('PRAGMA trusted_schema=OFF')
            if not index_schema(self.db):
                raise ValueError('Foreign database at file index location')
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.execute("CREATE TABLE IF NOT EXISTS files("
                            "path TEXT PRIMARY KEY, digest TEXT, data BLOB, checksum BLOB)")
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.warning = str(exc)
        return self

    @staticmethod
    def read(path: Path) -> tuple[bytes, str]:
        data = stable_bytes(path)
        return data, hashlib.sha256(data).hexdigest()

    def project(self, path: Path, data: bytes, digest: str) -> tuple[str | None, list, list]:
        if self.db and not self.warning and not self.fresh:
            try:
                hit = self.db.execute("SELECT data,checksum FROM files WHERE path=? AND digest=?",
                                      (str(path), digest)).fetchone()
                if hit and hashlib.sha256(hit[0]).digest() == hit[1]:
                    header, entries, issues = json.loads(hit[0])
                    return header, entries, issues
            except (sqlite3.Error, ValueError, TypeError) as exc:
                self.warning = str(exc)
        loc = LocFile.parse_bytes(data, path=path)
        self.parsed += 1
        entries = [(e.key, e.value, e.lineno) for e in loc.entries()]
        issues = [(d.code, d.lineno) for d in loc.diagnostics()]
        if self.db and not self.warning:
            payload = json.dumps((loc.header_lang, entries, issues), ensure_ascii=False).encode()
            self.pending.append((str(path), digest, payload, hashlib.sha256(payload).digest()))
        return loc.header_lang, entries, issues

    def flush(self) -> None:
        if not self.db or not self.pending:
            return
        try:
            with self.db:
                self.db.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", self.pending)
        except sqlite3.Error as exc:
            self.warning = str(exc)
        finally:
            self.pending.clear()

    def __exit__(self, exc_type, exc_value, tb) -> None:
        self._stack.close()
