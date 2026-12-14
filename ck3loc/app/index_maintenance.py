"""Refresh file projections without migrating projects or changing selections."""
from __future__ import annotations

from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from ck3loc.infra.file_index import FileIndex, index_lease, index_schema
from .library import Library


def _validate_path(library: Library) -> Path:
    path = library.index_path
    expected = library.cache.resolve() / 'index' / library.profile.id / path.name
    if path.resolve() != expected or path.is_symlink():
        raise ValueError('Unsafe file index')
    for candidate in (path, *_sidecars(path)):
        if candidate.is_symlink() or (candidate.exists() and
                                     (not candidate.is_file() or candidate.stat().st_nlink != 1)):
            raise ValueError('Unsafe file index')
    return path


def _sidecars(path: Path) -> tuple[Path, ...]:
    return tuple(path.with_name(path.name + suffix) for suffix in ('-wal', '-shm', '-journal'))


def _inspect(path: Path) -> dict:
    result = dict(state='missing', version=1, files=0, size=0)
    if not path.exists():
        return result
    result.update(size=path.stat().st_size, state='corrupt')
    # Avoid creating WAL sidecars when inspecting a closed database.
    uri = path.absolute().as_uri() + '?mode=ro'
    if not any(item.exists() for item in _sidecars(path)):
        uri += '&immutable=1'
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=0)) as con:
            con.execute('PRAGMA trusted_schema=OFF')
            if not index_schema(con):
                return dict(result, state='foreign')
            if con.execute('PRAGMA quick_check(1)').fetchone() != ('ok',):
                return result
            for data, checksum in con.execute('SELECT data,checksum FROM files'):
                if not isinstance(data, bytes) or hashlib.sha256(data).digest() != checksum:
                    return result
                result['files'] += 1
            return dict(result, state='ready')
    except sqlite3.Error as exc:
        if getattr(exc, 'sqlite_errorcode', 0) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return dict(result, state='busy')
        return result


def _scan(library: Library, path: Path, mid: str | None, *, vanilla: bool = False) -> dict:
    warnings = []
    mods = [mod for mod in library.iter_mods(warnings.append) if mid is None or mid == mod.mod_id]
    if mid is not None and not mods:
        raise ValueError('Unknown mod')
    rows = []
    index = FileIndex(path, fresh=True)
    complete = not warnings or mid is not None
    game_files = 0
    with library.batch(index=index) as reader:
        for mod in mods:
            try:
                snapshot = reader.read(mod.path)
            except (OSError, ValueError):
                rows.append(dict(id=mod.mod_id, complete=False, files=0, reason='unavailable'))
                complete = False
                continue
            rows.append(dict(id=mod.mod_id, complete=snapshot.complete, files=snapshot.files,
                             keys=len(snapshot.rows), issues=len(snapshot.issues), revision=snapshot.revision))
            complete = complete and snapshot.complete
        if vanilla:
            for root in library.vanilla:
                snapshot = reader._scan(root, None)
                game_files += snapshot.files
                complete = complete and snapshot.complete
    complete = complete and not index.warning
    return dict(game=library.profile.id, state='completed' if complete else 'partial', mods=rows,
                files=sum(row['files'] for row in rows) + game_files, game_files=game_files,
                parsed=index.parsed, warnings=len(warnings), cache_updated=not index.warning)


def read(library: Library, name: str, args: dict) -> dict:
    path = _validate_path(library)
    if name == 'library_refresh':
        return _scan(library, path, args.get('id'))
    if not path.exists():
        return dict(_inspect(path), game=library.profile.id)
    try:
        with index_lease(path):
            return dict(_inspect(path), game=library.profile.id)
    except BlockingIOError:
        return dict(state='busy', game=library.profile.id, version=1)


def _plan(library: Library, path: Path) -> dict:
    from .chat_changes import OperationConflict

    if any(item.exists() for item in _sidecars(path)):
        raise OperationConflict('File index has active SQLite sidecars')
    status = _inspect(path)
    if status['state'] in ('foreign', 'busy'):
        raise OperationConflict('Cannot replace this database')
    revision = None
    if path.exists():
        with path.open('rb') as stream:
            revision = hashlib.file_digest(stream, 'sha256').hexdigest()
    return dict(action='index_rebuild', game=library.profile.id, index=str(path), before=status,
                revision=revision, scope='installed mods and vanilla file projections only',
                roots=[str(root) for root, _ in library.roots], vanilla=list(map(str, library.vanilla)))


def change(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import OperationConflict, _check

    if args != {'action': 'index_rebuild'}:
        raise ValueError('Invalid index rebuild arguments')
    path = _validate_path(library)
    if not expected:
        return _plan(library, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with index_lease(path, exclusive=True):
            _check(_plan(library, path), expected)
            with TemporaryDirectory(dir=path.parent, prefix='reindex-') as tmp:
                staged = Path(tmp) / path.name
                report = _scan(library, staged, None, vanilla=True)
                checked = _inspect(staged)
                if (report['state'] != 'completed' or checked['state'] != 'ready'
                        or any(item.exists() for item in _sidecars(staged))):
                    raise OperationConflict('Rebuild incomplete, original index preserved')
                _check(_plan(library, _validate_path(library)), expected)
                staged.replace(path)
                return dict(report, index=checked)
    except (OSError, sqlite3.Error) as exc:
        raise OperationConflict('Cannot replace the file index') from exc
