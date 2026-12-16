"""Public read operations, with no arbitrary path arguments."""
from __future__ import annotations

from contextlib import closing
from dataclasses import asdict
import json
import sqlite3

from ck3loc.core import db, settings
from ck3loc.core.atomicio import write_atomic

from .chat_editor import revision
from .library import Library, Mod, Snapshot
from .projects import installed_view


TILES = ('all', 'none', 'partial', 'full', 'external', 'errors')


def _candidate(original: Mod, patch: Mod, target: str) -> bool:
    from .matching import dependency, related
    return (dependency(original, patch.dependencies) if patch.dependencies else
            related(original.name, patch.name, target)[0])


def patch_summary(mod: Mod, snapshot: Snapshot, mods: dict, views: dict, cache: dict | None = None) -> dict:
    """Keep distinct denominators. A name match alone never establishes a link."""
    from .details import patch_count
    originals = []
    for mid, view in views.items():
        src = view.snapshot
        if (mid==mod.mod_id or not src.complete or src.patch or not src.rows or
                (src.game,src.source,src.target)!=(snapshot.game,snapshot.source,snapshot.target)):
            continue
        linked = view.linked==mod.mod_id
        if not linked:
            if not _candidate(mods[mid], mod, snapshot.target):
                continue
            if not mod.dependencies:
                common = sum(row.key in snapshot.target_keys for row in src.rows)
                if common*2 < min(len(src.rows),len(snapshot.target_keys)):
                    continue
        originals.append(dict(id=mid, name=mods[mid].name, linked=linked,
                              eligible=view.summary['eligible'], usable=patch_count(view, snapshot, cache)))
    originals.sort(key=lambda o:o['id'])
    single = originals[0] if len(originals)==1 else {}
    usable = single.get('usable')
    return dict(all=len(snapshot.translations), translated=usable, remaining=None, external=usable,
                usable=usable, eligible=single.get('eligible'), originals=originals)


def installed_patch_summary(library: Library, mod: Mod, snapshot: Snapshot, mods=None) -> dict:
    """Open only possible sources of this patch, including manually linked projects."""
    installed = {m.mod_id:m for m in (mods if mods is not None else library.iter_mods())}
    path = db.database_path(mod.game)
    linked = set()
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
            linked = {row[0] for row in con.execute(
                'SELECT mod_id FROM translation_providers WHERE provider_mod_id=? AND target_lang=?',
                (mod.mod_id,snapshot.target))}
    from .matching import automatic
    from .collection import cached
    from .projects import project_view
    evidence = cached(library,installed)
    cfg = settings.load()
    views = {}
    snapshots = {mod.mod_id:snapshot}
    with library.batch() as reader:
        def resolve(mid):
            if mid in installed and mid not in snapshots:
                snapshots[mid] = reader.read(installed[mid].path)
            return snapshots.get(mid)

        for mid, original in installed.items():
            remote = evidence.get(mid,())
            confirmed = any(r['mod_id']==mod.mod_id and r['dependency'] and not r['conflict'] for r in remote)
            if mid!=mod.mod_id and (mid in linked or confirmed or _candidate(original,mod,snapshot.target)):
                source = resolve(mid)
                suggestion = automatic(original,source,installed.values(),resolve,cfg,workshop=remote)
                views[mid] = project_view(mid,source,resolve,suggestion=suggestion)
    return patch_summary(mod, snapshot, installed, views)


def coverage_group(stats: dict | None, patch: bool) -> int:
    if not stats:
        return -1
    if patch:
        return 4
    if not stats['eligible']:
        return 0
    if not stats['translated']:
        return 1
    return 2 if stats['remaining'] else 3


def sort_value(item: dict, order: str):
    value = item[order]
    if order == 'id':
        return (0, int(value)) if value.isdecimal() else (1, value.casefold())
    return value.casefold() if isinstance(value, str) else value


def _hidden(game: str) -> set[str]:
    return set((settings.get('hidden_mods') or {}).get(game, []))


def set_hidden(game: str, mid: str, hidden: bool, *, previous: bool) -> set[str]:
    from .chat_changes import StalePlan

    with closing(sqlite3.connect(db.data_dir() / 'settings-lock.sqlite3', timeout=1)) as lock:
        lock.execute('BEGIN IMMEDIATE')
        path = settings._path()
        raw = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        values = raw.setdefault('hidden_mods', {})
        current = set(values.get(game, []))
        if (mid in current) != previous:
            raise StalePlan('Library visibility changed')
        if hidden:
            current.add(mid)
        else:
            current.discard(mid)
        values[game] = sorted(current)
        write_atomic(path, json.dumps(raw, ensure_ascii=False, indent=1).encode('utf-8'))
        return current


def change_visibility(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import _check
    if set(args) != {'action','id'}:
        raise ValueError('Select one mod')
    game, mid = library.profile.id, args['id']
    mod = next((m for m in library.iter_mods() if m.mod_id == mid), None)
    if not mod:
        raise ValueError('Unknown mod')
    before = mid in _hidden(game)
    hidden = args['action'] == 'library_hide'
    plan = dict(args, game=game, name=mod.name, source=mod.source, path=str(mod.path),
                before=before, hidden=hidden, changes_files=False)
    if not expected:
        return plan
    _check(plan, expected)
    set_hidden(game, mid, hidden, previous=before)
    return dict(id=mid, game=game, hidden=hidden)


def _listing(library, result, offset, limit, filters):
    visibility = filters.get('visibility', 'shown')
    order = filters.get('sort')
    from .collection import scoped_views
    scope = scoped_views(library, filters)
    details = scope is not None or filters.get('details') or 'category' in filters or order in ('total','done','left','updated')
    if details:
        from .term_index import installed_views
        mods, views = scope[1:] if scope else installed_views(library)
        if scope:
            result['playset'] = scope[0]
        result['tiles'] = dict.fromkeys(TILES, 0)
        found = mods.values()
    else:
        warnings = []
        found = library.discover(warnings.append)
        result['incomplete'] = bool(warnings)
    hidden = _hidden(library.profile.id)
    query = filters.get('query','').strip().casefold()
    category = filters.get('category','all')
    rows = []
    for mod in found:
        mid = mod.mod_id
        if visibility != 'all' and (mid in hidden) != (visibility == 'hidden'):
            continue
        entry = dict(id=mid, name=mod.name, source=mod.source)
        if scope:
            entry['position'] = scope[0]['positions'][mid]
        if visibility != 'shown':
            entry['hidden'] = mid in hidden
        if details:
            view = views[mid]
            stats = view.summary if view.snapshot.complete else None
            patch = view.snapshot.patch
            group = coverage_group(stats, patch)
            problem = not stats or bool(view.snapshot.issues or stats['errors'])
            if not stats:
                result['incomplete'] = True
            groups = {'all'}
            if group > 0:
                groups.add(TILES[group])
            if stats and stats['external']:
                groups.add('external')
            if problem:
                groups.add('errors')
            for name in groups:
                result['tiles'][name] += 1
            if category not in groups:
                continue
            if patch:
                stats = patch_summary(mod, view.snapshot, mods, views)
            entry.update(role='patch' if patch else 'mod', linked=view.linked, updated=view.updated,
                         summary=stats, total=stats['all'] if stats else -1,
                         done=stats['translated'] if stats and stats['translated'] is not None else -1,
                         left=stats['remaining'] if stats and not patch else -1, problem=problem)
        if query and query not in (mod.name + ' ' + mid).casefold():
            continue
        if details or order == 'changed':
            entry['changed'] = mod.modified
        rows.append(entry)
    if order or filters.get('descending'):
        rows.sort(key=lambda r: sort_value(r, order or 'name'), reverse=filters.get('descending',False))
    return dict(result, total=len(rows), mods=rows[offset:offset+limit])


def page(library: Library, mod_id: str | None = None, offset: int = 0, limit: int = 100,
         *, filters: dict | None = None) -> dict:
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 500:
        raise ValueError("Invalid page")
    filters = filters or {}
    result = dict(game=library.profile.id, source=library.source, target=library.target,
                  offset=offset, incomplete=False)
    if mod_id is None:
        return _listing(library, result, offset, limit, filters)
    warnings = []
    mods = library.discover(warnings.append)
    result['incomplete'] = bool(warnings)
    mod = next((m for m in mods if m.mod_id == mod_id), None)
    if not mod:
        raise ValueError("Unknown mod")
    snapshot = library.read(mod.path)
    group = filters.get('group','all')
    query = filters.get('query','').strip().casefold()
    fields = {k:filters[k] for k in ('file','origin','provider','review') if k in filters}
    if snapshot.patch:
        matches = [r for r in snapshot.translations if group in ('all','translated','external')
                   and (not query or query in (r.key+' '+r.text).casefold())
                   and fields.items() <= dict(file=r.file, origin='external_mod', provider=mod.mod_id, review='').items()]
        return dict(result,id=mod.mod_id,role='patch',total=len(matches),revision=snapshot.revision,
                    issues=len(snapshot.issues),files=snapshot.files,
                    summary=installed_patch_summary(library,mod,snapshot,mods),
                    rows=[dict(asdict(r),active=r.text,category='translated',origin='external_mod',
                               provider=mod.mod_id,review='') for r in matches[offset:offset+limit]])
    view = installed_view(library,mod,snapshot,{m.mod_id:m for m in mods})
    result["incomplete"] |= not snapshot.complete
    if group == 'all' and not fields and not query:
        indices = range(len(view.lines))
    else:
        indices = [i for i,line in enumerate(view.lines) if line.matches(group)
                   and all(getattr(line,k) == v for k,v in fields.items())
                   and (not query or query in (line.key+' '+line.text+' '+line.target).casefold())]
    return dict(result, id=mod.mod_id, total=len(indices), revision=snapshot.revision,
                issues=len(snapshot.issues), files=snapshot.files,
                summary=view.summary if snapshot.complete else None,
                rows=[dict(asdict(snapshot.rows[i]), active=line.target, category=line.category,
                           origin=line.origin, provider=line.provider, review=line.review,
                           row_revision=revision(line))
                      for i in indices[offset:offset+limit] for line in (view.lines[i],)])
