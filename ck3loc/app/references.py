"""Physical definitions and literal uses in the active game's installed sources."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from ck3loc.core import db, writer
from ck3loc.core.scanner import DEFAULT_LANGUAGES, detect_lang_from_name, detect_langs_from_path
from ck3loc.infra.file_index import FileIndex
from .library import Library, Mod, _localization_files, _profile_directory, inside
from .projects import ProjectView, installed_view
from .queries import installed_patch_summary


def _localizations(library: Library, root: Path, warnings: list[str]):
    for folder in library.profile.roots:
        try:
            base = _profile_directory(root, folder)
        except FileNotFoundError:
            continue
        except OSError:
            warnings.append(f'{folder}: unavailable')
            continue
        for path in _localization_files(base, warnings, None):
            yield base, path


def project_info(library: Library, mod: Mod, view: ProjectView, details: dict) -> dict:
    from .publication import owned

    snapshot = view.snapshot
    fields = {k: details[k] for k in ('author', 'version', 'description', 'supported', 'dependencies',
                                     'write_mode', 'build_mode', 'history', 'jobs')}
    meta = mod.path / library.profile.metadata
    if meta.suffix == '.json' and inside(meta, mod.path) and meta.is_file():
        data = json.loads(meta.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('Invalid metadata')
        for key in ('version', 'description', 'author'):
            if isinstance(data.get(key), str):
                fields[key] = data[key]
        if isinstance(data.get('game_version'), str):
            fields['supported'] = data['game_version']
        if isinstance(data.get('dependencies'), list):
            fields['dependencies'] = [d for d in data['dependencies'] if isinstance(d, str)]
    warnings = []
    generated = library._generated_paths()
    files = [p.relative_to(mod.path).as_posix() for _, p in _localizations(library, mod.path, warnings)
             if generated is not None and p not in generated]
    summary = installed_patch_summary(library, mod, snapshot) if snapshot.patch else view.summary
    return dict(game=mod.game, id=mod.mod_id, source=library.source, target=library.target,
                name=mod.name, path=str(mod.path), installation=mod.source, modified=mod.modified,
                role='patch' if snapshot.patch else 'mod', summary=summary,
                revision=snapshot.revision, issues=len(snapshot.issues),
                files=snapshot.files, localization_files=files, generated_files=details['files'],
                files_complete=not warnings and snapshot.complete and len(files) == snapshot.files,
                linked=view.linked, inferred_link=view.inferred, owned=len(owned(view)), **fields)


_SCRIPT_DIRS = ('common', 'events', 'decisions', 'missions', 'history', 'gui', 'interface',
                'on_actions', 'scripted_effects', 'scripted_triggers')
_SCRIPT_SUFFIXES = {'.txt', '.gui', '.gfx', '.asset'}
_QUOTED_OR_COMMENT = re.compile(r'"(?:[^"\\]|\\.)*"|#')


def _scripts(library: Library, root: Path, warnings: list[str]):
    # EU5 has several namespaces containing their own events and common folders.
    parents = {Path(folder).parent for folder in library.profile.roots} | {Path('.')}
    for parent in sorted(parents):
        for directory in _SCRIPT_DIRS:
            rel = (parent / directory).as_posix()
            try:
                base = _profile_directory(root, rel)
            except FileNotFoundError:
                continue
            except OSError:
                warnings.append(f'{rel}: unavailable')
                continue
            for folder, dirs, names in os.walk(base, onerror=lambda e: warnings.append(f'{rel}: unreadable')):
                current = Path(folder)
                allowed = []
                for name in sorted(dirs):
                    try:
                        _profile_directory(current, name)
                        allowed.append(name)
                    except OSError:
                        warnings.append(f'{rel}: linked or unreadable directory')
                dirs[:] = allowed
                for name in sorted(names):
                    path = current / name
                    if path.suffix.casefold() in _SCRIPT_SUFFIXES:
                        yield path


def _uses(raw: bytes, pattern: re.Pattern):
    for number, line in enumerate(raw.decode('utf-8-sig').splitlines(), 1):
        if '#' in line:
            for marker in _QUOTED_OR_COMMENT.finditer(line):
                if marker[0] == '#':
                    line = line[:marker.start()]
                    break
        for match in pattern.finditer(line):
            yield number, match.start() + 1, line[max(0, match.start()-120):match.end()+120]


def _outputs(library: Library) -> dict[Path, str | None]:
    """Keep foreign outputs in the exclusion set without exposing their contents."""
    path = db.database_path(library.profile.id)
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        return {Path(file): mid for file, mid in con.execute("""
            SELECT o.abs_path, CASE WHEN p.source_lang=? AND p.target_lang=? THEN p.mod_id END
            FROM generated_outputs o LEFT JOIN translation_projects p ON p.id=o.project_id
            ORDER BY o.id
        """, (library.source, library.target))}


def _locations(library, args, warnings, outputs):
    mods = {m.mod_id: m for m in library.iter_mods(lambda _: warnings.append('Incomplete library'))}
    mid = args['id']
    if mid not in mods:
        raise ValueError('Unknown mod')
    mod = mods[mid]
    view = installed_view(library, mod, library.read(mod.path), mods)
    ids = list(mods) if args.get('scope') == 'library' else [mid]
    if view.linked and view.linked not in ids:
        if view.linked in mods:
            ids.append(view.linked)
        else:
            warnings.append('Linked translation unavailable')
    has_outputs = set(outputs.values())
    for item in ids:
        origin = 'author' if item == mid else 'external_mod' if item == view.linked else 'other_mod'
        yield item, mods[item].path, origin
        if library.profile.id == 'ck3' and item in has_outputs:
            folder = writer.pdx_mod_dir().resolve()
            patch = folder / f'ck3loc_{item}_{library.target}'
            if patch.parent == folder and patch.is_dir() and patch.resolve() == patch:
                yield item, patch, 'generated'
    if args.get('include_vanilla'):
        if not library.vanilla:
            warnings.append('Vanilla unavailable')
        for root in library.vanilla:
            yield 'vanilla', root, 'vanilla'


def _read_file(root, path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_size > 32 * 1024 * 1024
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not inside(path, root)):
        raise OSError('Unsupported file')
    return FileIndex.read(path)


def references(library: Library, args: dict) -> dict:
    """Scan on demand. A physical match does not imply runtime load priority."""
    key = args['key']
    raw_key = key.encode()
    pattern = re.compile(r'(?<![\w.\-])' + re.escape(key) + r'(?![\w.\-])')
    definitions = args.get('kind') != 'scripts'
    scripts = args.get('kind') != 'definitions'
    offset, limit = args.get('offset', 0), args.get('limit', 100)
    rows = []
    errors, script_errors, loc_errors = [], [], []
    counts = Counter()
    languages = Counter()
    known = [*DEFAULT_LANGUAGES, library.source, library.target]
    outputs = _outputs(library)
    total = 0

    def add(kind, **row):
        nonlocal total
        if offset <= total < offset + limit:
            rows.append(dict(kind=kind, id=mid, file=relative, root=str(root), revision=digest,
                             origin=origin, **row))
        total += 1
        counts[kind] += 1

    with FileIndex(library.cache / 'index' / library.profile.id / 'files-v1.sqlite3') as index:
        for mid, root, owner in _locations(library, args, errors, outputs):
            if definitions:
                for base, path in _localizations(library, root, loc_errors):
                    if (owner == 'generated' or path in outputs) and outputs.get(path) != mid:
                        continue
                    origin = 'generated' if outputs.get(path) == mid else owner
                    relative = path.relative_to(root).as_posix()
                    try:
                        raw, digest = _read_file(root, path)
                        if raw_key not in raw:
                            continue
                        header, entries, issues = index.project(path, raw, digest)
                    except (OSError, ValueError):
                        loc_errors.append(relative)
                        continue
                    folder, override = detect_langs_from_path(path.relative_to(base).parts[:-1], known)
                    lang = header or detect_lang_from_name(path.name, known) or folder
                    if not lang or any(code not in ('duplicate_key', 'missing_bom') for code, _ in issues):
                        loc_errors.append(f'{relative}: incomplete localization')
                    if lang not in (library.source, library.target):
                        continue
                    for name, value, number in entries:
                        if name == key:
                            languages[lang] += 1
                            add('definition', language=lang, line=number, text=value, replace=override)
                    if len(index.pending) >= 16:
                        index.flush()
                index.flush()
            if scripts and owner != 'generated':
                origin = owner
                for path in _scripts(library, root, script_errors):
                    relative = path.relative_to(root).as_posix()
                    try:
                        raw, digest = _read_file(root, path)
                        for line, column, text in _uses(raw, pattern):
                            add('script', line=line, column=column, text=text)
                    except (OSError, ValueError):
                        script_errors.append(relative)
    for row in rows:
        if row['kind'] == 'definition':
            conflict = languages[row['language']] > 1
            row.update(conflict=conflict, priority='unknown' if conflict or errors or loc_errors else 'unique')
    return dict(game=library.profile.id, id=args['id'], key=key, source=library.source, target=library.target,
                offset=offset, total=total, more=offset + len(rows) < total, rows=rows,
                definitions=counts['definition'], references=counts['script'],
                definitions_complete=not (loc_errors or errors) if definitions else None,
                scripts_complete=not (script_errors or errors) if scripts else None,
                warnings=(errors + loc_errors + script_errors)[:50])
