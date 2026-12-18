"""Apply a completed, explicitly approved session in one undoable library transaction."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
import json
import sqlite3
import time
from types import SimpleNamespace

from ck3loc.core import db, jobs, store


def apply_session(library, queue, sid: str, meta: dict) -> dict:
    from .chat_exchange import _guidance
    from .operations import _digest, _object, _plan
    from .inbox import _check_row, rejection_reason

    with closing(db.connect(game=library.profile.id)) as con, con:
        # Keep a durable receipt in the same commit as the changes. If the
        # queue process exits before acknowledging it, retry cannot reapply.
        receipt_key = 'session.apply.'+sid
        saved = con.execute('SELECT value FROM meta WHERE key=?', (receipt_key,)).fetchone()
        if saved:
            return json.loads(saved[0])
        version = con.execute('PRAGMA data_version').fetchone()[0]
        config = meta['args'].copy()
        if 'selection_id' in config:
            selection = queue.execute('SELECT data FROM selections WHERE sid=?', (sid,)).fetchone()
            config['selection_id'] = _object(library, 'selection', json.loads(selection[0]))
        rows = []
        plan = _plan(library, config, rows, 0, meta['total'])
        if _digest(plan) != meta['digest'] or len(rows) != meta['total']:
            raise ValueError('Translation plan changed. Refresh preview.')
        outbound = {r['id'] for r in rows if r['route'] == 'export'}
        if _digest(_guidance(library, outbound)) != meta['guidance']:
            raise ValueError('Glossary changed')
        cursor = queue.execute('SELECT mid,payload,target FROM units WHERE sid=? ORDER BY pos', (sid,))
        groups = defaultdict(list)
        for row in rows:
            if row['route'] == 'export':
                item = cursor.fetchone()
                if not item or not item[2]:
                    raise ValueError('Incomplete session')
                mid, payload, target = item
                _check_row(row, dict(id=mid, key=json.loads(payload)[0], target=target))
                row['proposed'] = target
            groups[row['id']].append(row)
        if cursor.fetchone():
            raise ValueError('Unexpected translation')
        con.execute('BEGIN IMMEDIATE')
        if version != con.execute('PRAGMA data_version').fetchone()[0]:
            raise ValueError('Library changed during validation')
        writes = {p['id']:p['write'] for p in plan['projects']}
        result = dict(status='applied', received=meta['outbound'], remaining=0,
                      applied=0, skipped=0, preserved=0, actions={})
        model = config.get('model','')
        for mid, group in groups.items():
            pid = store.ensure_project(con, mid, library.source, library.target, writes[mid], commit=False)
            units = store.get_units(con, pid)
            # A copied catalog can contain genuine names. Record an explicit
            # validated keep-original answer, never infer it from equality alone.
            preserved = {r['key'] for r in group if r['category']=='placeholder'
                         and r['key'] not in units and r['origin']=='native'
                         and r['text']==r['target']==r['proposed']
                         and not rejection_reason(r['text'],r['proposed'],key=r['key'],
                              game=library.profile.id,
                              english_to_russian=(library.source,library.target)==('english','russian'))}
            result['preserved'] += len(preserved)
            safe = [r for r in group if r['category'] in ('missing','placeholder','invalid','stale')
                    and not jobs.protected_unit(units.get(r['key']))
                    and (r['proposed'] != r['target'] or r['key'] in preserved)]
            result['skipped'] += len(group)-len(safe)
            if not safe:
                continue
            ctx = SimpleNamespace(conn=con, project_id=pid, project=store.get_project(con,pid),
                                  source_values={r['key']:r['text'] for r in safe},
                                  rows=[SimpleNamespace(key=r['key'], target_text='' if r['key'] in preserved else r['target'],
                                                       native_target='') for r in safe])
            job = jobs.insert_job(ctx, [dict(key=r['key'], source=r['text']) for r in safe],
                                  'external_llm', model=model, options=dict(session=sid))
            for r in safe:
                if r['route']=='export':
                    jobs.stage_result(con,job,r['key'],r['proposed'],'external_llm',
                                      kind='llm',method='mcp',model=model)
                else:
                    jobs.stage_result(con,job,r['key'],r['proposed'],r['reuse_provider'],
                                      kind=r['reuse_origin'],method=r.get('draft_method',r['route']),
                                      model=r.get('reuse_model',''))
            action = jobs.apply_job(ctx,job,set(ctx.source_values),commit=False)
            if action.conflicts or len(action.changed)!=len(safe):
                raise ValueError('Application conflict')
            result['actions'][mid] = action.action_id
            result['applied'] += len(action.changed)
        result.update(applied_at=time.time(), source=library.source, target=library.target)
        con.execute('INSERT INTO meta(key,value) VALUES(?,?)', (receipt_key,json.dumps(result)))
        return result


def applied_changes(library, cursor: int, since: float) -> tuple[int, set[str]]:
    """Refresh only affected projects when another process commits translations."""
    path = db.database_path(library.profile.id)
    changed = set()
    if not path.is_file():
        return cursor, changed
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=1)) as con:
        for seq, payload in con.execute(
                "SELECT rowid,value FROM meta WHERE rowid>? AND key GLOB 'session.apply.*' ORDER BY rowid",
                (cursor,)):
            cursor = seq
            data = json.loads(payload)
            if (data['applied_at'] >= since and data['source'] == library.source
                    and data['target'] == library.target):
                changed.update(data['actions'])
    return cursor, changed


def output_revision(units) -> str:
    from .operations import _digest
    return _digest(sorted((key, jobs.unit_value(unit)) for key, unit in units.items()))


def pending_outputs(library, projects: list[dict]) -> dict[str, str]:
    """An empty translation queue can still have active work to write."""
    from ck3loc.core import writer
    from ck3loc.core.scanner import semantic_hash

    path = db.database_path(library.profile.id)
    if not path.is_file():
        return {}
    pending = {}
    mods = None
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
        con.row_factory = sqlite3.Row
        for project in projects:
            if project['keys'] or project['reused']:
                continue
            mid = project['id']
            row = con.execute('''SELECT id,build_mode FROM translation_projects
                WHERE mod_id=? AND source_lang=? AND target_lang=?''',
                (mid, library.source, library.target)).fetchone()
            if not row:
                continue
            units = store.get_units(con, row[0])
            if not any(u['target_text'] for u in units.values()):
                continue
            dirty = {k for k, u in units.items() if u['target_text']
                     and u['target_hash_written'] != semantic_hash(u['target_text'])}
            changed = any(f.state != 'ok' for f in writer.verify_outputs(con, row[0]))
            if dirty or changed:
                if library.profile.id == 'ck3' and not changed:
                    # Orphaned translations remain in history after an update.
                    # They cannot be output for the new version of the mod.
                    if mods is None:
                        mods = {m.mod_id: m for m in library.iter_mods()}
                    if mid not in mods:
                        raise ValueError('Mod no longer installed')
                    from ck3loc.core.status import technical
                    current = library.read(mods[mid].path)
                    # Delta builds omit native matches, so these units may never
                    # acquire a written hash. A prior override still needs removal.
                    if current.complete and not any(
                            r.key in dirty and not technical(r.text)
                            and (row['build_mode'] == 'full' or units[r.key]['target_hash_written']
                                 or r.target != writer.game_value(units[r.key]['target_text']))
                            for r in current.rows):
                        continue
                pending[mid] = output_revision(units)
    return pending


def write_session(library, sid: str, receipt: dict, destinations: dict, pending=None) -> dict:
    """Write approved project outputs. A failed retry never rewrites finished projects."""
    from ck3loc.core import writer
    from ck3loc.core.scanner import semantic_hash
    from .tasks import project_context, write_plan

    mods = {m.mod_id:m for m in library.iter_mods()}
    written = {}
    pending = pending or {}
    for mid in dict.fromkeys([*receipt['actions'], *pending]):
        action = receipt['actions'].get(mid)
        if mid not in mods:
            raise ValueError('Mod no longer installed')
        with project_context(library,mods[mid],commit=True,existing_only=True,output_only=True) as ctx:
            con = ctx.conn
            output_key = 'session.output.'+sid+'.'+mid
            saved = con.execute('SELECT value FROM meta WHERE key=?',(output_key,)).fetchone()
            if saved:
                written[mid] = int(saved[0])
                continue
            if ctx.project['write_mode'] != destinations[mid]:
                raise ValueError('Project destination changed')
            con.execute('BEGIN IMMEDIATE')
            active = store.get_units(con,ctx.project_id)
            if set(active)!=set(ctx.units) or any(jobs.unit_value(u)!=jobs.unit_value(ctx.units[k])
                                                  for k,u in active.items()):
                raise ValueError('Project changed during write preview')
            expected = dict(con.execute('SELECT key,after_json FROM action_rows WHERE action_id=?',(action,)))
            if not action and output_revision(active) != pending[mid]:
                raise ValueError('Active translations changed after preview')
            if (action and not expected) or any(jobs.unit_value(active.get(k))!=v for k,v in expected.items()):
                raise ValueError('Translations changed after application')
            plan = write_plan(ctx)
            keys = {k for f in plan.files for k in f.keys}
            native = (ctx.native_values if library.profile.id=='ck3' else
                      {r.key:r.target for r in ctx.scan.snapshot.rows})
            required = expected.keys() if action else {k for k,u in active.items() if u['target_text']}
            if not action and library.profile.id == 'ck3':
                from ck3loc.core.status import technical
                required &= {k for k, text in ctx.source_values.items() if not technical(text)}
            if any(native.get(k)!=active[k]['target_text'] for k in required-keys):
                raise ValueError('Some applied keys cannot be written')
            if library.profile.id=='ck3':
                sources = ctx.source_values
                if any(k not in sources or semantic_hash(sources[k])!=active[k]['source_hash']
                       for k in keys if k in active):
                    raise ValueError('Original text changed before writing')
            # Commit the receipt with the writer's own rollback-protected transaction.
            con.execute('INSERT INTO meta(key,value) VALUES(?,?)',(output_key,str(len(plan.files))))
            result = writer.apply_write_plan(con,ctx.project_id,plan,ctx.scan,active)
            written[mid] = len(result.written)
    return dict(receipt, status='written', files=sum(written.values()), written_projects=len(written))
