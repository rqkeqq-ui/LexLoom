"""Reversible removal of one local installation. Never copy, merge or delete trees."""
from __future__ import annotations

from contextlib import closing, ExitStack
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

from ck3loc.core import settings
from ck3loc.core.descriptor import Descriptor
from .library import Library


def _identity(info: os.stat_result) -> str:
    if not info.st_ino:
        raise ValueError('File identity unavailable')
    return f'{info.st_dev}:{info.st_ino}'


def _directory(path: Path) -> str:
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or path.resolve(strict=True) != path
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('Expected an unlinked directory')
    return _identity(info)


def _local_id(path: Path) -> str:
    return 'local_' + hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()


def _validate_root(library: Library, root: Path) -> None:
    if ((root, 'local') not in library.roots or root.parent == root
            or 'steamapps' in {p.casefold() for p in root.parts}):
        raise ValueError('Select an isolated local mods folder')
    _directory(root)
    if sum(p == root for p, _ in library.roots) != 1:
        raise ValueError('Ambiguous root')
    other = [p for p, _ in library.roots if p != root]
    other.extend((*library.vanilla, library.cache.resolve()))
    cfg = settings.load()
    for game, extra in (cfg.get('extra_mod_folders') or {}).items():
        for value in extra:
            path = Path(value).expanduser().resolve()
            if game != library.profile.id or path != root:
                other.append(path)
    for game, value in (cfg.get('folders') or {}).items():
        if value and game != library.profile.id:
            other.append(Path(value).expanduser().resolve())
    if any(p.is_relative_to(root) or root.is_relative_to(p) for p in other):
        raise ValueError('Overlapping roots')


def _inventory(path: Path, metadata: str) -> dict:
    """Hash all regular files, including non-localization assets and scripts."""
    root_id = _directory(path)
    device = path.lstat().st_dev
    dirs, files = [], []
    pending = [path]
    while pending:
        folder = pending.pop()
        for item in sorted(folder.iterdir()):
            info = item.lstat()
            relative = item.relative_to(path).as_posix()
            if (info.st_dev != device or item.is_symlink() or item.is_junction()
                    or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    or item.name.casefold() in ('.git', '.ck3loc-data', 'ck3loc-database.json')
                    or item.name.startswith('.lexloom-recovery-')
                    or (item.name == 'descriptor.mod' and item.parent != path)
                    or (relative.endswith('/.metadata/metadata.json'))):
                raise ValueError('Linked, nested or unmanaged content')
            if stat.S_ISDIR(info.st_mode):
                if item.is_mount():
                    raise ValueError('Nested mount')
                dirs.append(dict(path=relative, identity=_directory(item)))
                pending.append(item)
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('Linked or special file')
            with item.open('rb') as stream:
                if not os.path.samestat(info, os.fstat(stream.fileno())):
                    raise ValueError('File replaced')
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            latest = item.lstat()
            if (not os.path.samestat(info, latest) or info.st_size != latest.st_size
                    or info.st_mtime_ns != latest.st_mtime_ns or latest.st_nlink != 1):
                raise ValueError('File changed')
            files.append(dict(path=relative, size=info.st_size, sha256=digest, identity=_identity(info)))
    if _directory(path) != root_id or not any(f['path'] == metadata for f in files):
        raise ValueError('Missing local metadata or installation changed')
    result = dict(identity=root_id, directories=dirs, files=files)
    result['revision'] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def _name(path: Path, metadata: str) -> str:
    if metadata.endswith('.json'):
        info = json.loads((path / metadata).read_text(encoding='utf-8-sig'))
        if not isinstance(info, dict):
            raise ValueError('Invalid mod metadata')
        name = info.get('name')
    else:
        descriptor = Descriptor.load(path)
        name = descriptor.name
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Expected a named local mod')
    return name


def _journal(library: Library) -> Path:
    return library.cache / 'local-installations.sqlite3'


def _records(library: Library) -> dict[str, dict]:
    path = _journal(library)
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        return {mid: json.loads(data) for mid, data in con.execute(
            'SELECT id, data FROM installations WHERE game=?', (library.profile.id,))}


def _container(library: Library, root: Path, mid: str) -> Path:
    return root / f'.lexloom-recovery-{library.profile.id}-{mid[6:30]}'


def _plan(library: Library, args: dict) -> dict:
    if (set(args) != {'action', 'id'} or args['action'] not in ('local_remove', 'local_restore')
            or not re.fullmatch('local_[0-9a-f]{64}', args['id'])):
        raise ValueError('Select one local installation')
    mid = args['id']
    record = _records(library).get(mid)
    restoring = args['action'] == 'local_restore'
    if restoring:
        if not record:
            raise ValueError('Unknown recovery record')
        original = Path(record['original'])
    else:
        mod = next((m for m in library.iter_mods() if m.mod_id == mid and m.source == 'local'), None)
        if not mod:
            raise ValueError('Unknown local installation')
        original = mod.path
    root = original.parent
    _validate_root(library, root)
    if (_local_id(original) != mid or original.name.startswith(('.', 'ck3loc_', 'lexloom_'))
            or original.name in ('', '..') or not original.is_absolute()):
        raise ValueError('Invalid local identity')
    box = _container(library, root, mid)
    parked = box / 'payload'
    source, destination = (parked, original) if restoring else (original, parked)
    if record:
        if (_directory(box) != record['box'] or record['root'] != _directory(root)
                or set(box.iterdir()) != ({parked} if restoring else set())):
            raise ValueError('Recovery location changed')
    elif os.path.lexists(box):
        raise ValueError('Unowned recovery directory')
    if os.path.lexists(destination):
        raise ValueError('Destination occupied')
    data = _inventory(source, library.profile.metadata)
    if restoring and data['revision'] != record['revision']:
        raise ValueError('Stored installation changed')
    return dict(args, game=library.profile.id, name=_name(source, library.profile.metadata),
                source=str(source), destination=str(destination), root=_directory(root),
                box=record['box'] if record else '', project_preserved=True,
                changes_subscription=False, **data)


def _move_windows(source: Path, dest: Path, plan: dict) -> None:
    """Hold directory handles without delete sharing. Rename the opened source itself."""
    from ctypes import wintypes as w

    class RenameInfo(ctypes.Structure):
        _fields_ = [('flags', w.DWORD), ('root', w.HANDLE), ('length', w.DWORD), ('name', w.WCHAR * 1)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [w.HANDLE]
    rename = kernel.SetFileInformationByHandle
    rename.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    rename.restype = w.BOOL
    with ExitStack() as stack:
        for path, want in _anchors(source, dest, plan):
            # FILE_READ_ATTRIBUTES, plus DELETE on the source, OPEN_EXISTING,
            # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT.
            access = 0x80 | (0x10000 if path == source else 0)
            handle = create(str(path), access, 3, None, 3, 0x02200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            stack.callback(close, handle)
            if _directory(path) != want:
                raise ValueError('Installation identity changed')
        encoded = str(dest).encode('utf-16-le')
        buffer = ctypes.create_string_buffer(ctypes.sizeof(RenameInfo) + len(encoded))
        info = RenameInfo.from_buffer(buffer)
        info.length = len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + RenameInfo.name.offset, encoded, len(encoded))
        # FileRenameInfo with ReplaceIfExists=FALSE. No fallback to overwrite or copy.
        if not rename(handle, 3, buffer, len(buffer)):
            raise ctypes.WinError(ctypes.get_last_error())


def _anchors(source: Path, dest: Path, plan: dict):
    root, box = sorted((source.parent, dest.parent), key=lambda p: len(p.parts))
    return ((root, plan['root']), (box, plan['box']), (source, plan['identity']))


def _move(source: Path, destination: Path, plan: dict) -> None:
    if os.name == 'nt':
        return _move_windows(source, destination, plan)
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == 'darwin' and hasattr(libc, 'renameatx_np'):
        rename, flags = libc.renameatx_np, 4  # RENAME_EXCL
    elif sys.platform == 'linux' and hasattr(libc, 'renameat2'):
        rename, flags = libc.renameat2, 1  # RENAME_NOREPLACE
    else:
        raise OSError('Atomic non-replacing rename unavailable')
    with ExitStack() as stack:
        fds = {}
        for path, want in _anchors(source, destination, plan):
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stack.callback(os.close, fd)
            if _identity(os.fstat(fd)) != want:
                raise ValueError('Installation identity changed')
            fds[path] = fd
        if rename(fds[source.parent], os.fsencode(source.name),
                  fds[destination.parent], os.fsencode(destination.name), flags):
            raise OSError(ctypes.get_errno(), 'Cannot move local installation')


def change(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import StalePlan, _check

    if not expected:
        return _plan(library, args)
    try:
        plan = _plan(library, args)
        _check(plan, expected)
        src, dst = Path(plan['source']), Path(plan['destination'])
        if args['action'] == 'local_remove':
            library.cache.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(_journal(library))) as con, con:
                con.execute('CREATE TABLE IF NOT EXISTS installations('
                            'game TEXT,id TEXT,data TEXT,PRIMARY KEY(game,id))')
                con.execute('BEGIN IMMEDIATE')
                if not plan['box']:
                    dst.parent.mkdir(mode=0o700)
                    plan['box'] = _directory(dst.parent)
                record = dict(original=str(src), name=plan['name'], root=plan['root'],
                              box=plan['box'], revision=plan['revision'])
                con.execute('INSERT OR REPLACE INTO installations VALUES(?,?,?)',
                            (library.profile.id, args['id'], json.dumps(record)))
        # Persist recovery metadata before the atomic move, including on client disconnect.
        if _inventory(src, library.profile.metadata)['revision'] != plan['revision']:
            raise ValueError('Installation changed')
        _move(src, dst, plan)
    except (ValueError, FileExistsError, FileNotFoundError) as exc:
        raise StalePlan('Refresh the local installation plan') from exc
    try:
        if os.path.lexists(src) or _inventory(dst, library.profile.metadata)['revision'] != plan['revision']:
            raise ValueError('Installation changed during move')
    except (ValueError, OSError) as exc:
        # A writer may have changed a file after our last read. Return the same
        # directory, preserving those new bytes. Never merge with a new occupant.
        try:
            if os.path.lexists(src) or _directory(dst) != plan['identity']:
                raise OSError('Unexpected directory state')
            _move(dst, src, plan)
            if _directory(src) != plan['identity']:
                raise OSError('Could not verify rollback')
        except (ValueError, OSError) as rollback:
            raise OSError('Check local recovery before taking further action') from rollback
        raise StalePlan('Installation changed and was returned') from exc
    return dict(id=args['id'], installed=args['action'] == 'local_restore',
                path=str(dst), revision=plan['revision'], count=len(plan['files']))


def recovery(library: Library, offset: int = 0, limit: int = 100) -> dict:
    rows = []
    for mid, record in sorted(_records(library).items()):
        original = Path(record['original'])
        if (original.parent, 'local') not in library.roots or _local_id(original) != mid:
            continue
        box = _container(library, original.parent, mid)
        try:
            if _directory(box) != record['box']:
                raise ValueError('Unknown recovery directory')
            if not os.path.lexists(box / 'payload') and original.is_dir():
                continue
            _plan(library, dict(action='local_restore', id=mid))
            state = 'stored'
        except (OSError, ValueError):
            state = 'conflict'
        rows.append(dict(id=mid, name=record['name'], state=state, original=str(original),
                         revision=record['revision']))
    return dict(game=library.profile.id, offset=offset, total=len(rows), rows=rows[offset:offset+limit])
