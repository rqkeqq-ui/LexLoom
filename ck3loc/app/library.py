"""Read-only library. No provider, active project, launcher mutation or writer."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass, replace
import hashlib
import json
import os
import sqlite3
import stat
from pathlib import Path
from queue import Empty, PriorityQueue
from threading import Event, Lock
from typing import Callable, Iterator

from ck3loc.core.descriptor import Descriptor
from ck3loc.core.installations import Installation, find_installations
from ck3loc.core.profiles import GameProfile, profile
from ck3loc.core.scanner import DEFAULT_LANGUAGES, detect_lang_from_name, detect_langs_from_path
from ck3loc.infra.file_index import FileIndex
from ck3loc.infra.playsets import launcher_mods


@dataclass(frozen=True, slots=True)
class Mod:
    game: str
    mod_id: str
    path: Path
    name: str
    source: str
    picture: str = ""
    launcher_picture: Path | None = None
    preview_url: str = ""
    dependencies: tuple[str,...] = ()
    modified: str = ""
    workshop_date: str = ""


@dataclass(frozen=True, slots=True)
class Row:
    key: str
    text: str
    target: str | None
    file: str
    line: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    game: str
    source: str
    target: str
    revision: str
    rows: tuple[Row, ...]
    files: int
    issues: tuple[str, ...]
    complete: bool
    target_keys: frozenset[str] = frozenset()
    translations: tuple[Row,...] = ()
    duplicates: tuple[Row,...] = ()

    @property
    def patch(self) -> bool:
        # A multilingual language picker is not a source localization for this mod.
        return bool(self.complete and self.translations and
                    all(r.file.rsplit('/',1)[-1].lower()=='languages.yml' for r in self.rows))


# Keep only verified projections of small mods. Never cache project data or failures.
_hot: OrderedDict[tuple, Snapshot] = OrderedDict()
_hot_lock = Lock()


def _remember(scope: tuple, snapshot: Snapshot) -> None:
    if len(snapshot.rows)+len(snapshot.issues) > 512:
        return
    with _hot_lock:
        _hot[scope] = snapshot
        _hot.move_to_end(scope)
        if len(_hot) > 256:
            _hot.popitem(last=False)


@dataclass(frozen=True)
class Request:
    game: str
    mod_id: str
    generation: int


class Selection:
    def __init__(self):
        self.current = Request("", "", 0)

    def begin(self, game: GameProfile, mod_id: str = "") -> Request:
        self.current = Request(game.id, mod_id, self.current.generation + 1)
        return self.current

    def accepts(self, request: Request) -> bool:
        return request == self.current


def inside(path: Path, root: Path) -> bool:
    return path.resolve().is_relative_to(root.resolve())


def _profile_directory(mod: Path, relative: str) -> Path:
    """Inspect every fixed component below the already canonical mod directory."""
    path = mod
    for name in relative.split('/'):
        if not name or name in ('.','..') or Path(name).name != name:
            raise ValueError('Invalid profile directory')
        path = path / name
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or
                getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise OSError('Expected a local directory without links')
    return path


def _localization_files(base: Path, errors: list[str], cancelled) -> list[Path]:
    """Scan once per directory. Never follow links, including NTFS junctions."""
    pending = [base]
    paths = []
    while pending:
        if cancelled and cancelled():
            raise InterruptedError()
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if entry.is_symlink() or entry.is_junction():
                        errors.append(f"{entry.name}: linked entry")
                    elif entry.is_dir(follow_symlinks=False):
                        pending.append(directory / entry.name)
                    elif entry.name.lower().endswith(".yml") and entry.is_file(follow_symlinks=False):
                        paths.append(directory / entry.name)
        except OSError as exc:
            errors.append(f"{directory.name}: {exc}")
    return sorted(paths)


def _metadata(game: GameProfile, path: Path) -> tuple[str, str]:
    """Read metadata under an already canonical mod directory."""
    meta = path / game.metadata
    if not meta.resolve().is_relative_to(path):
        raise ValueError("metadata outside mod")
    if meta.suffix == ".json" and meta.is_file():
        value = json.loads(meta.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict):
            raise ValueError("invalid metadata")
        return str(value.get("name") or path.name), ""
    if meta.suffix == ".mod":
        descriptor = Descriptor.load(path)
        return descriptor.name or path.name, descriptor.raw_fields.get("picture", "")
    return path.name, ""


def _excluded(path: Path, *, workshop: bool = False) -> bool:
    if (path / "ck3loc-database.json").is_file():
        return True
    # A published translation can contain its author's build manifest.
    # Only a local output owned by this installation is a generated patch.
    if workshop:
        return False
    manifest = path / ".ck3loc/manifest.json"
    if not manifest.resolve().is_relative_to(path):
        return True
    if not manifest.is_file():
        if path.name.startswith(('lexloom_hoi4_', 'lexloom_stellaris_', 'lexloom_vic3_', 'lexloom_imperator_',
                                 'lexloom_eu4_', 'lexloom_eu5_')):
            from .clausewitz_output import available
            return available(path, set())
        return False
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    return isinstance(data, dict) and {"mod_id", "source_lang", "target_lang", "keys"} <= data.keys()


@dataclass(frozen=True)
class Library:
    profile: GameProfile
    roots: tuple[tuple[Path, str], ...]
    cache: Path
    source: str = "english"
    target: str = "russian"
    vanilla: tuple[Path, ...] = ()
    _index: FileIndex | None = None
    _outputs: frozenset[Path] | None = frozenset()

    def _generated_paths(self) -> frozenset[Path] | None:
        """Match project_context by ownership, never by a filename prefix."""
        from ck3loc.core import db

        database = db.database_path(self.profile.id)
        if not database.is_relative_to(self.cache) or not database.is_file():
            return frozenset()
        try:
            with closing(sqlite3.connect(database.absolute().as_uri() + '?mode=ro', uri=True)) as con:
                return frozenset(Path(row[0]) for row in con.execute(
                    'SELECT DISTINCT abs_path FROM generated_outputs'))
        except (sqlite3.Error, TypeError):
            return None

    @property
    def index_path(self) -> Path:
        return self.cache / "index" / self.profile.id / "files-v1.sqlite3"

    @contextmanager
    def batch(self, *, index: FileIndex | None = None) -> Iterator[Library]:
        """One connection per worker. Commit projections at mod boundaries."""
        with index or FileIndex(self.index_path) as index:
            yield replace(self, _index=index, _outputs=self._generated_paths())

    @classmethod
    def for_folder(cls, game: str, root: Path, cache: Path) -> Library:
        return cls(profile(game), ((root.resolve(), "local"),), cache)

    @classmethod
    def installed(cls, game: str, folder: Path | None = None,
                  *, steam_path: Path | None = None) -> Library:
        from ck3loc.core import db, settings, steam
        from ck3loc.core.mod_library import extra_mod_roots, local_mods_dir

        selected = profile(game)
        cfg = settings.load()
        explicit = folder is not None
        configured = steam_path or cfg.get("steam_path")
        base = steam.find_steam_root(Path(configured) if configured else None)
        roots = []
        installation = find_installations(base, cfg.get('games_path', ''),
                                          cfg.get('game_install_paths')).get(game, Installation())
        if base:
            roots.extend((p.resolve(), "workshop") for p in steam.workshop_content_dirs(base, selected.app_id))
        if folder is None:
            custom = (cfg.get("folders") or {}).get(selected.id)
            if selected.id == "ck3":
                folder = local_mods_dir()
            elif custom:
                folder = Path(custom).expanduser()
            else:
                from ck3loc.core.mod_library import documents_dir
                import sys

                home = Path.home() / ".local/share" if sys.platform == "linux" else documents_dir()
                folder = home / "Paradox Interactive" / selected.documents / "mod"
        if folder.is_dir():
            roots.append((folder.resolve(), "local"))
        if not explicit:
            for path in extra_mod_roots(cfg.get("extra_mod_folders"), selected.id):
                if path.is_dir() and all(path.resolve()!=p for p,_ in roots):
                    roots.append((path.resolve(),'local'))
        return cls(selected, tuple(roots), db.data_dir(), cfg["source_lang"],
                   cfg["target_lang"], installation.roots)

    def index_game(self, cancelled: Callable[[], bool]) -> int | None:
        if not self.vanilla:
            return None
        return sum(self._scan(path, cancelled).files for path in self.vanilla)

    def discover(self, warning: Callable[[str], None] | None = None) -> tuple[Mod, ...]:
        return tuple(self.iter_mods(warning))

    def iter_mods(self, warning: Callable[[str], None] | None = None) -> Iterator[Mod]:
        seen = set()
        ids = set()
        fallback = launcher_mods(self.profile.id) if any(s=='workshop' for _,s in self.roots) else {}
        for root, source in self.roots:
            try:
                root = root.resolve(strict=True)
                children = sorted(root.iterdir())
            except (OSError, RuntimeError) as exc:
                if warning:
                    warning(str(exc))
                continue
            entries = {}
            if source == "workshop" and root.parent.name.lower() == "content":
                from ck3loc.core.steam import read_installed_items
                entries = read_installed_items(root.parent.parent / f"appworkshop_{self.profile.app_id}.acf")
            for path in children:
                try:
                    if not path.is_dir():
                        continue
                    canonical = path.resolve(strict=True)
                    if not canonical.is_relative_to(root):
                        continue
                    key = os.path.normcase(str(canonical))
                    if source == "workshop":
                        if not path.name.isdecimal():
                            continue
                        mod_id = path.name
                    else:
                        if not (path / self.profile.metadata).is_file() and not any(
                            (path / part).is_dir() for part in self.profile.roots
                        ):
                            continue
                        mod_id = "local_" + hashlib.sha256(key.encode()).hexdigest()
                    if key in seen or mod_id in ids or _excluded(canonical, workshop=source == 'workshop'):
                        continue
                    seen.add(key)
                    ids.add(mod_id)
                    name, picture = _metadata(self.profile, canonical)
                    mod = Mod(self.profile.id, mod_id, canonical, name, source, picture)
                    mod = self._with_launcher(mod,fallback)
                    if mod_id in entries:
                        from datetime import datetime, timezone
                        try:
                            stamp = int(entries[mod_id].time_updated)
                            if stamp > 0:
                                updated = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
                                mod = replace(mod, modified=updated, workshop_date=updated)
                        except (OSError, ValueError, OverflowError):
                            pass
                    yield mod
                except (OSError, ValueError, RuntimeError) as exc:
                    if warning:
                        warning(f"{path.name}: {exc}")

    @staticmethod
    def _with_launcher(mod: Mod, fallback: dict) -> Mod:
        from datetime import date
        from ck3loc.core.external_translations import read_dependencies
        try:
            mod = replace(mod, modified=date.fromtimestamp(mod.path.stat().st_mtime).isoformat())
        except (OSError, ValueError, OverflowError):
            pass
        if (mod.path/'descriptor.mod').resolve().is_relative_to(mod.path):
            mod = replace(mod,dependencies=tuple(read_dependencies(mod.path)))
        if mod.source=='workshop' and mod.mod_id in fallback:
            folder,name,image,url = fallback[mod.mod_id]
            if Path(folder)==mod.path:
                return replace(mod,name=name if name and mod.name==mod.mod_id else mod.name,
                               launcher_picture=image,preview_url=url)
        return mod

    def refresh_metadata(self, mod: Mod) -> Mod:
        mod = replace(mod, path=mod.path.resolve())
        if mod.game != self.profile.id or not mod.path.is_dir() or not any(
                mod.path.is_relative_to(root.resolve()) and mod.source == kind for root, kind in self.roots):
            raise ValueError("Каталог мода недоступен")
        name, picture = _metadata(self.profile, mod.path)
        return self._with_launcher(replace(mod,name=name,picture=picture,launcher_picture=None,preview_url=''),
                                   launcher_mods(mod.game) if mod.source=='workshop' else {})

    def read(self, mod: Path, *, cancelled: Callable[[], bool] | None = None) -> Snapshot:
        mod = mod.resolve(strict=True)
        if not any(mod.parent == root for root, _ in self.roots):
            raise ValueError("mod outside library")
        return self._scan(mod, cancelled)

    def _scan(self, mod: Path, cancelled: Callable[[], bool] | None) -> Snapshot:
        revision = hashlib.sha256()
        issues = []
        files = 0
        languages = {}
        duplicates = []
        known = [*DEFAULT_LANGUAGES, self.source, self.target]
        complete = True
        game_files = mod in self.vanilla
        with (nullcontext(self) if self._index else self.batch()) as reader:
            index = reader._index
            assert index is not None
            if not game_files and reader._outputs is None:
                return Snapshot(self.profile.id, self.source, self.target, '', (), 0,
                                ('index: generated output registry unavailable',), False)
            scope = (self.cache, self.profile, mod, self.source, self.target)
            buffer = []
            remaining = 0 if game_files else 64 * 1024

            def project(path, base, rel, raw, digest):
                header, entries, warnings = index.project(path, raw, digest)
                issues.extend(f"{rel}:{line}: {code}" for code, line in warnings)
                if game_files:
                    if files % 32 == 0:
                        index.flush()
                    return
                folder, override = detect_langs_from_path(path.relative_to(base).parts[:-1], known)
                suffix = detect_lang_from_name(path.name, known)
                lang = header or suffix or folder
                if not lang:
                    issues.append(f"{rel}: unknown language")
                    return
                if any(s and s != lang for s in (folder, suffix)):
                    issues.append(f"{rel}: lang_mismatch")
                values = languages.setdefault(lang, {})
                reported = {line for code,line in warnings if code=='duplicate_key'}
                for key, text, line in entries:
                    if (lang in (self.source, self.target)
                            and (line in reported or (key in values and not override))):
                        duplicates.append(Row(key,text,None,rel,line))
                    if key in values and not override:
                        if line not in reported:
                            issues.append(f"{rel}:{line}: duplicate")
                        continue
                    values[key] = (text, rel, line)

            def drain():
                for item in buffer:
                    project(*item)
                buffer.clear()

            for part in self.profile.roots:
                try:
                    base = _profile_directory(mod, part)
                except FileNotFoundError:
                    continue
                except (OSError, RuntimeError) as exc:
                    issues.append(f"{part}: {exc}")
                    complete = False
                    continue
                failures = []
                paths = _localization_files(base, failures, cancelled)
                if failures:
                    complete = False
                    issues.extend(failures)
                for path in paths:
                    if cancelled and cancelled():
                        raise InterruptedError()
                    # The game still sees a previous Write after project Undo. That
                    # output must not become an author translation on the next scan.
                    if not game_files and reader._outputs and path in reader._outputs:
                        continue
                    rel = path.relative_to(mod).as_posix()
                    try:
                        data, digest = index.read(path)
                    except (OSError, RuntimeError) as exc:
                        complete = False
                        issues.append(f"{rel}: {exc}")
                        continue
                    files += 1
                    revision.update(rel.encode() + b"\0" + digest.encode())
                    remaining -= len(data) + 256
                    buffer.append((path,base,rel,data,digest))
                    if remaining < 0:
                        drain()
            cacheable = complete and remaining >= 0 and not game_files and not index.warning
            if cacheable and not index.fresh:
                with _hot_lock:
                    hit = _hot.get(scope)
                    if hit and hit.revision == revision.hexdigest():
                        _hot.move_to_end(scope)
                        return hit
            drain()
            index.flush()
        if index.warning:
            issues.append("index: " + index.warning)
        target = languages.get(self.target, {})
        rows = tuple(Row(key, value, target[key][0] if key in target else None, rel, line)
                     for key, (value, rel, line) in languages.get(self.source, {}).items())
        translated = tuple(Row(key,text,None,path,line) for key,(text,path,line) in target.items())
        snapshot = Snapshot(self.profile.id, self.source, self.target, revision.hexdigest(),
                            rows, files, tuple(issues), complete, frozenset(target),translated,tuple(duplicates))
        if cacheable and not index.warning:
            _remember(scope, snapshot)
        return snapshot


class ScanQueue:
    """The producer owns completion. Neither reader has to wait for the UI."""
    workers = 2

    def __init__(self, library: Library, stop: Event | None = None):
        self.library = library
        self.stop = stop or Event()
        self._queue = PriorityQueue()
        self._waiting = set()
        self._lock = Lock()

    def discover(self, warning: Callable[[str], None]) -> Iterator[Mod]:
        try:
            for i, mod in enumerate(self.library.iter_mods(warning)):
                if self.stop.is_set():
                    break
                with self._lock:
                    self._waiting.add(i)
                yield mod
                self._queue.put((0, i, mod.path))
        finally:
            for _ in range(self.workers):
                self._queue.put((1, -1, None))

    def promote(self, i: int, path: Path) -> None:
        with self._lock:
            if i in self._waiting:
                self._queue.put((-1, i, path))

    def consume(self) -> Iterator[tuple[int, Snapshot | Exception]]:
        with self.library.batch() as reader:
            while not self.stop.is_set():
                try:
                    _, i, path = self._queue.get(timeout=0.1)
                except Empty:
                    continue
                if path is None:
                    return
                with self._lock:
                    if i not in self._waiting:
                        continue
                    self._waiting.remove(i)
                try:
                    result = reader.read(path, cancelled=self.stop.is_set)
                except Exception as exc:
                    result = exc
                if not self.stop.is_set():
                    yield i, result
