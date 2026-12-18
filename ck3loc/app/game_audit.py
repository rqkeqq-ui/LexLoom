"""Read the last CK3 launch, not merely the set of downloaded mods."""
from __future__ import annotations

import json
from pathlib import Path
import re

from ck3loc.core.game_coverage import engine_conflicts, missing_keys, scan_files
from ck3loc.core.mod_library import local_mods_dir, path_key
from ck3loc.core.vanilla import find_ck3_game_dir


def launch_mods(library) -> tuple[Path, list, int]:
    if library.profile.id != 'ck3':
        raise ValueError('This check is specific to CK3')
    folder = local_mods_dir()
    launch = folder.parent / 'dlc_load.json'
    load = json.loads(launch.read_text(encoding='utf-8-sig'))['enabled_mods']
    mods = {path_key(m.path): m for m in library.iter_mods()}
    enabled = []
    unavailable = 0
    for item in load:
        descriptor = (folder.parent / item).resolve()
        if (descriptor.parent != folder.resolve() or descriptor.suffix != '.mod'
                or not descriptor.is_file()):
            unavailable += 1
            continue
        match = re.search(r'(?m)^\s*path\s*=\s*"([^"]+)"',
                          descriptor.read_text(encoding='utf-8-sig', errors='replace'))
        mod = mods.get(path_key(folder.parent / match[1])) if match else None
        if mod:
            enabled.append(mod)
        else:
            unavailable += 1
    return launch, enabled, unavailable


def last_launch(library, *, details=None, cancelled=None) -> dict:
    launch, enabled, unavailable = launch_mods(library)
    game = find_ck3_game_dir()
    if not game:
        raise ValueError('CK3 game folder unavailable')
    roots = [game, *(mod.path for mod in enabled)]
    mods = {path_key(mod.path): mod for mod in enabled}
    log = launch.parent / 'logs/error.log'
    logged = missing_keys(log) if log.is_file() else set()
    conflicts = engine_conflicts(log) if log.is_file() else []
    coverage = scan_files(roots, library.target, track=logged, source=library.source, cancelled=cancelled)
    report = coverage.report(logged)
    unresolved = {key for pair in conflicts for key in pair if key in logged}
    absent = logged - coverage.available - unresolved
    empty = absent & coverage.empty_sources
    report.update(absent_count=len(absent), empty_source_count=len(empty),
                  empty_source_examples=sorted(empty)[:20])
    if details is not None:
        peers = {k: other for a,b in conflicts for k,other in ((a,b),(b,a))}
        refs = {k: path for path, keys in coverage.references.items()
                for k in keys - coverage.available}
        for key in sorted(logged | refs.keys(), key=lambda k: (k not in unresolved, k in coverage.available, k)):
            if key in unresolved:
                kind, note = 'collision', peers[key]
            elif key in coverage.available:
                kind, note = 'found', ''
            elif key in empty:
                kind, note = 'emptySource', ''
            else:
                kind, note = ('blank' if key in coverage.blank else 'missing'), ''
            sources = coverage.locations.get(key, [])
            if key in empty:
                sources = sources + coverage.source_locations[key]
            if key in refs and not sources:
                path = refs[key]
                sources = [(root, path) for root in roots if path.is_relative_to(root)]
            files = []
            for root, path in sources:
                mod = mods.get(path_key(root))
                files.append((mod.name if mod else 'CK3') + ' / ' + path.relative_to(root).as_posix())
            details.append((kind, key, '  ·  '.join(filter(None, [note, *files])), ''))
        report['attention'] = len(set(refs) | (logged - coverage.available) | unresolved)
    report.update(engine_collisions=len(conflicts), logged_collisions=len(unresolved),
                  collision_examples=sorted(unresolved)[:20],
                  unresolved=len((logged - coverage.available) | unresolved))
    return dict(report, target=library.target, enabled=len(enabled)+unavailable, unavailable=unavailable,
                log_present=log.is_file(), last_launch=launch.stat().st_mtime)


def launch_signature() -> tuple:
    """Only stat files on a timer. The worker reads a changed journal."""
    folder = local_mods_dir().parent
    def stamp(path):
        try:
            st = path.stat()
            return st.st_mtime_ns, st.st_size
        except FileNotFoundError:
            return 0, 0
    return folder, stamp(folder/'logs/error.log'), stamp(folder/'dlc_load.json')


def journal(signature: tuple) -> tuple[dict, list]:
    from datetime import datetime
    folder, (stamp, _), (launch, _) = signature
    log = folder/'logs/error.log'
    logged = missing_keys(log) if stamp else set()
    pairs = engine_conflicts(log) if stamp else []
    peers = {k: other for a, b in pairs for k, other in ((a,b),(b,a))}
    rows = [('collision' if k in peers else 'log', k, peers.get(k, ''), '')
            for k in sorted(logged, key=lambda k: (k not in peers, k))]
    return dict(logged=len(rows), stale=bool(stamp and stamp < launch),
                date=datetime.fromtimestamp(stamp/1e9).strftime('%d.%m.%Y %H:%M') if stamp else ''), rows


def suspect_lines(mods, views) -> list:
    """High precision hints only. Never invalidate a name or approved translation."""
    from ck3loc.core.status import english_prose, prose
    rows = []
    for mid, view in views.items():
        if view.snapshot.patch:
            continue
        for line in view.lines:
            if (line.category not in ('translated','placeholder')
                    or getattr(line, 'origin', '') == 'manual' or line.review in ('manual','reviewed','approved')
                    or not english_prose(line.target, line.key, getattr(line, 'file', ''))):
                continue
            text = prose(line.target)
            rows.append(('english', line.key, mods[mid].name+'  ·  '+text[:220], mid))
    return rows
