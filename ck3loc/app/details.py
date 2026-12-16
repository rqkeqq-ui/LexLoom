"""Mod metadata and project history, queried only on card open."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from ck3loc.core import db, instructions, settings, store
from ck3loc.core.descriptor import Descriptor
from ck3loc.core.external_translations import read_dependencies
from .library import Mod, Snapshot, inside


def changes(old: dict, snapshot: Snapshot) -> list[dict]:
    current = {r.key: (r.text,r.file) for r in snapshot.rows}
    result = []
    for key in sorted(old.keys() | current.keys()):
        before, path = old.get(key, ('',''))
        after, new_path = current.get(key, ('',''))
        if key not in old:
            kind = 'added'
        elif key not in current:
            kind = 'removed'
        elif before != after:
            kind = 'changed'
        elif path != new_path:
            kind = 'moved'
        else:
            continue
        result.append(dict(key=key,kind=kind,before=before,after=after,file=new_path or path))
    return result


def describe(mod: Mod, snapshot: Snapshot, previous: Snapshot | None = None) -> dict:
    desc = Descriptor()
    deps = []
    if inside(mod.path/'descriptor.mod',mod.path):
        desc = Descriptor.load(mod.path)
        deps = read_dependencies(mod.path)
    result = dict(revision=snapshot.revision, type='Steam' if mod.source=='workshop' else 'Local',
                  version=desc.version,supported=desc.supported_version,dependencies=deps,
                  description=desc.raw_fields.get('description',''),author=desc.raw_fields.get('author',''),
                  write_mode=settings.get('write_mode'),build_mode=settings.get('build_mode'),
                  mode='inherit',guidance=instructions_default(),history=[],exports=[],
                  changes=[],linked='',files=0,jobs=[])
    if previous and previous.complete and snapshot.complete:
        result['changes'] = changes({r.key:(r.text,r.file) for r in previous.rows},snapshot)
    path = db.database_path(mod.game)
    if not path.is_file():
        return result
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory = sqlite3.Row
        project = con.execute("""SELECT * FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?""",
            (mod.mod_id,snapshot.source,snapshot.target)).fetchone()
        link = con.execute("""SELECT provider_mod_id FROM translation_providers
                            WHERE mod_id=? AND target_lang=?""",(mod.mod_id,snapshot.target)).fetchone()
        if link:
            result['linked'] = link[0]
        if not previous and snapshot.complete:
            latest = store.latest_snapshot(con,mod.mod_id)
            if latest:
                old = store.snapshot_language(con,latest['id'],snapshot.source)
                if old:
                    result['changes'] = changes({k:(r['value'],r['rel_path']) for k,r in old.items()},snapshot)
        if not project:
            return result
        pid = project['id']
        custom = instructions.override(con,pid)
        result.update(write_mode=project['write_mode'],build_mode=project['build_mode'],
                      mode='inherit' if custom is None else 'custom' if custom else 'off',
                      guidance=instructions.read(con,pid))
        result['files'] = con.execute('SELECT count(*) FROM generated_outputs WHERE project_id=?',(pid,)).fetchone()[0]
        result['history'] = [dict(r) for r in con.execute("""SELECT id,kind,created_at,undone
            FROM translation_actions WHERE project_id=? ORDER BY rowid DESC""",(pid,))]
        result['jobs'] = [dict(r) for r in con.execute("""SELECT id,state,provider,model,created_at
            FROM translation_jobs WHERE project_id=? ORDER BY rowid DESC""",(pid,))]
        for export in con.execute('SELECT * FROM exports WHERE project_id=? ORDER BY rowid DESC',(pid,)):
            eid = export['export_id']
            received = {r[0] for r in con.execute('SELECT key FROM export_returns WHERE export_id=?',(eid,))}
            parts = []
            for part in con.execute('SELECT * FROM export_parts WHERE export_id=? ORDER BY part',(eid,)):
                keys = set(json.loads(part['keys_json']))
                parts.append(dict(path=part['path'],total=len(keys),received=len(keys & received)))
            result['exports'].append(dict(export,received=len(received),parts=parts))
    return result


def _compatibility(left: str, right: str) -> str:
    if not left or not right:
        return 'unknown'
    if not all(re.fullmatch(r'[0-9]+(?:\.[0-9]+)*(?:\.\*)?', text) for text in (left,right)):
        return 'unknown'
    for a,b in zip(left.split('.'),right.split('.')):
        if '*' in (a,b):
            return 'same'
        if not (a.isdecimal() and b.isdecimal()):
            return 'unknown'
        if a!=b:
            return 'different'
    return 'same' if left==right else 'unknown'


def translation_links(mod: Mod, snapshot: Snapshot, candidates: list[tuple[Mod,Snapshot]], *, workshop=()) -> list[dict]:
    """Test actual indexed key overlap without opening or creating any projects."""
    from ck3loc.core.community_db import discover_community_database
    from ck3loc.core.external_translations import ProviderCandidate, looks_like_translation_name

    cfg = settings.load()
    if not snapshot.complete:
        return []
    from .projects import project_view, usable_external
    from datetime import date
    view = project_view(mod.mod_id,snapshot)
    lines = {r.key:r for r in view.lines}
    sources = set(lines)
    original = Descriptor.load(mod.path) if inside(mod.path/'descriptor.mod',mod.path) else Descriptor()
    registered = set()
    if mod.game == 'ck3' and cfg.get('community_db_enabled',True):
        steam = cfg.get('steam_path')
        database = discover_community_database(Path(steam) if steam else None).database
        if database:
            for pair in database.translations:
                data = pair if isinstance(pair,dict) else vars(pair)
                if (data['source_mod_id'],data['source_lang'],data['target_lang']) == (
                        mod.mod_id,snapshot.source,snapshot.target):
                    registered.add(data['provider_mod_id'])
    from ck3loc.core.workshop_api import workshop_page_url
    result = []
    path = db.database_path(mod.game)
    from .matching import automatic, dependency, related
    snapshots = {peer.mod_id:loc for peer,loc in candidates}
    chosen = None
    manual_choice = False
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
            row = con.execute("""SELECT provider_mod_id,chosen_manually FROM translation_providers WHERE
                mod_id=? AND target_lang=?""",(mod.mod_id,snapshot.target)).fetchone()
            chosen = row[0] if row else None
            manual_choice = bool(row and row[1])
    if chosen is None:
        chosen = automatic(mod,snapshot,(peer for peer,_ in candidates),snapshots.get,cfg,workshop=workshop) or None
    for other, loc in candidates:
        if (other.mod_id == mod.mod_id or not loc.complete or not loc.target_keys
                or (loc.game,loc.source,loc.target)!=(mod.game,snapshot.source,snapshot.target)):
            continue
        covered = len(sources & loc.target_keys)
        known = other.mod_id in registered
        matching = [r for r in loc.translations if r.key in lines]
        additional = sum(usable_external(lines[r.key],r.text) for r in matching)
        usable = sum(_quality(snapshot, lines[r.key], r)=='usable' for r in matching)
        desc = Descriptor.load(other.path) if inside(other.path/'descriptor.mod',other.path) else Descriptor()
        compatibility = _compatibility(original.supported_version,desc.supported_version)
        try:
            modified = date.fromtimestamp(other.path.stat().st_mtime).isoformat()
        except OSError:
            modified = ''
        deps = other.dependencies
        exact,family = related(mod.name,other.name,snapshot.target)
        candidate = ProviderCandidate(other.mod_id,other.name,covered,len(sources),
            by_dependency=dependency(mod,deps),
            by_name=looks_like_translation_name(other.name),by_registry=known)
        strong = (covered>=cfg['provider_min_keys'] and candidate.ratio>=cfg['provider_min_ratio'])
        manual = chosen==other.mod_id and manual_choice
        reason = ('Ручная связь' if manual else 'Автоматически' if chosen==other.mod_id else 'Community Database' if known else
                  'Зависимость' if candidate.by_dependency else 'Общие ключи' if strong else 'Слабое совпадение')
        conflicts = bool(deps and not candidate.by_dependency)
        if family and not covered:
            reason = 'Похожее название    нет общих ключей'
        elif family and not candidate.by_dependency and chosen!=other.mod_id:
            reason = 'Похожее название    '+reason
        if conflicts:
            reason += '    указана другая зависимость'
        if not known and not manual:
            reason += f"    порог {cfg['provider_min_keys']} / {cfg['provider_min_ratio']:.0%}"
        if loc.rows and not loc.patch:
            reason += '    есть оригинал'
        if chosen=='':
            reason += '    учёт отключён'
        url = workshop_page_url(other.mod_id) if other.source=='workshop' and other.mod_id.isdecimal() else ''
        result.append(dict(mod_id=other.mod_id,mod_name=other.name,covered=covered,
                           usable=usable,additional=additional,effective=additional,eligible=view.summary['eligible'],
                           translation_only=loc.patch,game_match=True,language_match=True,
                           dependencies=list(deps),confidence=candidate.confidence,
                           modified=modified,compatibility=compatibility,supported=desc.supported_version,
                           total=len(sources),patch=len(loc.target_keys),installed=True,url=url,
                           reason=reason,source=other.source,known=known,linked=chosen==other.mod_id,
                           dependency=candidate.by_dependency,conflict=conflicts,exact=exact,
                           suggested=bool(chosen==other.mod_id or known or family or candidate.by_dependency or
                                          (cfg['provider_detect'] and strong and loc.patch and not conflicts)),
                           score=(100*(chosen==other.mod_id)+50*known+25*candidate.by_dependency-20*conflicts+15*family
                                  +candidate.ratio+covered/len(loc.target_keys))))
    result.sort(key=lambda r:(-r['score'],-r['covered'],r['mod_id']))
    installed = {m.mod_id for m,_ in candidates}
    for mid in sorted((registered | {chosen or ''})-installed-{mod.mod_id}):
        if mid.isascii() and mid.isdecimal():
            result.append(dict(mod_id=mid,mod_name='Workshop '+mid,covered=None,additional=None,
                total=len(sources),installed=False,url=workshop_page_url(mid),known=mid in registered,
                modified='',compatibility='unknown',supported='',
                reason='Community Database' if mid in registered else 'Ручная связь',
                source='workshop',suggested=True,linked=chosen==mid))
    return result


def _quality(source: Snapshot, original, translation) -> str:
    from ck3loc.core.status import placeholder, technical
    from ck3loc.core.tokens import validate_translation

    if technical(original.text):
        return 'technical'
    if not translation.text.strip():
        return 'empty'
    if validate_translation(original.text, translation.text):
        return 'invalid'
    if placeholder(original.text, translation.text, key=original.key, file=original.file,
                   game=source.game, english_to_russian=(source.source, source.target)==('english','russian')):
        return 'placeholder'
    return 'usable'


def usable_patch_keys(view, patch: Snapshot) -> int:
    """Include good translations even if the original already has a higher-priority value."""
    shared = {line.key:line for line in view.lines if line.key in patch.target_keys}
    return sum((line.category=='translated' and line.origin=='external_mod' and line.target==row.text) or
               _quality(view.snapshot, line, row)=='usable'
               for row in patch.translations if (line := shared.get(row.key)))


def patch_count(view, patch: Snapshot, cache: dict | None = None) -> int:
    """Cache only counts, scoped to one library and the exact two file revisions."""
    key = (patch.game,patch.source,patch.target,view.snapshot.revision,patch.revision)
    if cache is not None and key in cache:
        return cache[key]
    count = usable_patch_keys(view,patch)
    if cache is not None:
        if len(cache)>=4096:
            cache.pop(next(iter(cache)))
        cache[key] = count
    return count


def compare_patch(source: Snapshot | None, patch: Snapshot, group: str, query: str, page: int) -> dict:
    from ck3loc.core.status import technical
    if source and (source.game,source.source,source.target)!=(patch.game,patch.source,patch.target):
        raise ValueError('Изменилась языковая пара')
    originals = {r.key:r for r in source.rows} if source else {}
    translated = {r.key:r for r in patch.translations}
    common = len(originals.keys() & translated.keys())
    query = query.strip().casefold()
    rows = []
    count = usable = 0
    for key in sorted(originals.keys() | translated.keys()):
        src,dst = originals.get(key),translated.get(key)
        kind = 'common' if src and dst else 'extra' if dst else 'missing'
        quality = _quality(source, src, dst) if src and dst else kind
        usable += quality == 'usable'
        if group not in ('all',kind):
            continue
        if query and query not in ' '.join((key,src.text if src else '',dst.text if dst else '')).casefold():
            continue
        if page*50 <= count < (page+1)*50:
            rows.append(dict(key=key,original=src.text if src else '',translation=dst.text if dst else '',
                             kind=kind,quality=quality,file=(dst or src).file,line=(dst or src).line))
        count += 1
    return dict(common=common if source else None,missing=len(originals)-common if source else None,
                extra=len(translated)-common if source else None,usable=usable if source else None,
                eligible=sum(not technical(row.text) for row in originals.values()) if source else None,
                total=len(translated),rows=rows,count=count,page=page,group=group,query=query)


def link_state(con, mid: str, target: str) -> tuple | None:
    row = con.execute("""SELECT provider_mod_id,chosen_manually,covered_keys,source_keys
                      FROM translation_providers WHERE mod_id=? AND target_lang=?""",
                      (mid,target)).fetchone()
    return tuple(row) if row else None


def choose_link(mod: Mod, snapshot: Snapshot, candidate: dict | None, *, previous=...) -> None:
    from ck3loc.core.external_translations import set_manual_choice

    if mod.game!=snapshot.game or not snapshot.complete:
        raise ValueError('Проект изменился')
    if candidate is None and not db.database_path(mod.game).is_file() and previous is ...:
        return
    with closing(db.connect(game=mod.game)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        if previous is not ... and previous != link_state(con,mod.mod_id,snapshot.target):
            raise ValueError('Translation link changed')
        if candidate is None:
            con.execute('DELETE FROM translation_providers WHERE mod_id=? AND target_lang=?',
                        (mod.mod_id,snapshot.target))
            return
        set_manual_choice(con,mod.mod_id,snapshot.target,candidate.get('mod_id',''),
                          candidate.get('covered',0),len(snapshot.rows))


def instructions_default() -> str:
    return settings.get('llm_instructions') or ''


def configure(mod: Mod, snapshot: Snapshot, write_mode: str, build_mode: str,
              mode: str, text: str) -> None:
    if (write_mode not in ('in_mod','patch_mod') or build_mode not in ('auto','full','delta')
            or mode not in ('inherit','custom','off') or mod.game != snapshot.game
            or (mode=='custom' and not text.strip())):
        raise ValueError('Проверьте режим записи и дополнительные указания')
    with closing(db.connect(game=mod.game)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        pair = mod.mod_id,snapshot.source,snapshot.target
        con.execute("""INSERT INTO translation_projects
            (mod_id,source_lang,target_lang,created_at,write_mode,build_mode)
            VALUES(?,?,?,?,?,?) ON CONFLICT(mod_id,source_lang,target_lang) DO UPDATE SET
            write_mode=excluded.write_mode,build_mode=excluded.build_mode""",
            (*pair,store._now(),write_mode,build_mode))
        pid = con.execute("""SELECT id FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?""",pair).fetchone()[0]
        instructions.save(con,pid,{'inherit':None,'custom':text,'off':''}[mode])
