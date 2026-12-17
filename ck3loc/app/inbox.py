"""Agent proposals in the selection cache, isolated from project and game writes."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
import sqlite3
import time

from ck3loc.core.status import placeholder, prose
from ck3loc.core.tokens import validate_translation
from .operations import _object, _scope, preview_rows

TTL = 86400


def pending(library, offset=0, limit=50):
    path, scope = _scope(library)
    rows = []
    if path.exists():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
            for token,created,raw in con.execute("""
                    SELECT id,created,payload FROM objects WHERE scope=? AND kind='inbox'
                    AND created>? ORDER BY created DESC,id LIMIT ? OFFSET ?""",
                    (scope,time.time()-TTL,limit+1,offset)):
                data = json.loads(raw)
                rows.append(dict(id=token,created_at=datetime.fromtimestamp(created).isoformat(),
                                 changes=len(data['rows'])+data.get('local',0),count=data['total']+data.get('local',0),provider='external_llm'))
    return dict(game=library.profile.id,rows=rows[:limit],more=len(rows)>limit)


def rejection_reason(source: str, target: str, *, key: str = '', game: str = '',
                     english_to_russian: bool = False) -> str:
    if '\x00' in target or not target.strip():
        return 'blank'
    if not prose(target) and source.strip().lower() not in ('a','an','the'):
        return 'no_prose'
    if placeholder(source, target, key=key, game=game, english_to_russian=english_to_russian):
        return 'placeholder'
    return 'game_codes' if validate_translation(source,target) else ''


def check_target(source: str, target: str, *, key: str = '', game: str = '',
                 english_to_russian: bool = False) -> None:
    if rejection_reason(source,target,key=key,game=game,english_to_russian=english_to_russian):
        raise ValueError('Проверьте мод, ключ и игровые коды')


def _check_row(row, proposed):
    if row['route']!='export' or (row['id'],row['key'])!=(proposed['id'],proposed['key']):
        raise ValueError('Проверьте мод, ключ и игровые коды')
    check_target(row['text'], proposed['target'])


def submit(library, plan_id: str, offset: int, rows: list[dict], *, delegation=None) -> dict:
    if not rows and offset:
        raise ValueError('Expected offset zero')
    return submit_indexed(library, plan_id, dict(enumerate(rows, offset)), delegation=delegation)


def submit_indexed(library, plan_id: str, rows: dict[int, dict], *, delegation=None) -> dict:
    """Validate all returned positions and commit them together, even across gaps."""
    saved = _object(library,'plan',token=plan_id)
    if 'assignment' in saved:
        if not delegation or delegation.key != saved['assignment']:
            raise PermissionError('Different assignment')
        delegation.check(library)
    config = saved['args']
    if config['provider']!='external_llm':
        raise ValueError('Нужен план для внешней LLM')
    if rows and min(rows) < 0:
        raise ValueError('Неверные границы ответа')
    offset = min(rows, default=0)
    length = max(rows, default=-1) - offset + 1
    page = preview_rows(library,plan_id,offset,length)
    if not rows:
        if page['total'] or not page['reused']:
            raise ValueError('Expected a complete local plan')
    if len(page['rows']) != length:
        raise ValueError('Неверные границы ответа')
    for pos, proposed in rows.items():
        _check_row(page['rows'][pos-offset],proposed)
    token = 'agent-'+plan_id
    path, scope = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        parent = con.execute("SELECT created FROM objects WHERE id=? AND scope=? AND kind='plan'",
                             (plan_id,scope)).fetchone()
        if not parent or parent[0]<=time.time()-TTL:
            raise ValueError('План истёк')
        item = con.execute('SELECT kind,payload FROM objects WHERE id=? AND scope=?',(token,scope)).fetchone()
        data = json.loads(item[1]) if item else dict(plan_id=plan_id,total=page['total'],local=page['reused'],rows={})
        for i,row in rows.items():
            existing = data['rows'].get(str(i))
            if existing!=row and (existing or item and item[0]!='inbox'):
                raise ValueError('Конфликт ответа')
            data['rows'][str(i)] = row
        if not item or item[0]=='inbox':
            con.execute('INSERT OR REPLACE INTO objects VALUES(?,?,?,?,?)',
                        (token,scope,'inbox',parent[0],json.dumps(data,ensure_ascii=False)))
    return dict(receipt=token,status='accepted' if item and item[0]=='accepted' else 'pending',
                received=len(data['rows']),remaining=data['total']-len(data['rows']))


def inspect(library, token):
    data = _object(library,'inbox',token=token)
    # Agent offsets refer only to outbound rows. Rebuild the full review in
    # project order, using local proposals exclusively from the verified plan.
    total = data['total'] + data.get('local',0)
    plan = preview_rows(library,data['plan_id'],0,total,include_reused=True)
    if plan['total'] != total:
        raise ValueError('Refresh plan')
    rows = []
    offset = 0
    for source in plan['rows']:
        if source['route'] in ('glossary','memory','vanilla','draft'):
            rows.append(source)
            continue
        proposed = data['rows'].get(str(offset))
        offset += 1
        if proposed:
            _check_row(source,proposed)
            rows.append(dict(source,proposed=proposed['target']))
    return rows, dict(data,total=total,outbound=data['total'])


@dataclass(frozen=True)
class _DraftProject:
    conn: sqlite3.Connection
    project_id: int


def stage(library, receipt: str, proposals: list[dict]) -> list[str]:
    """Create drafts only after interactive review of the exact profile-specific rows."""
    from ck3loc.core import db, jobs, settings, store
    rows, data = inspect(library,receipt)
    if rows!=proposals or len(rows)!=data['total']:
        raise ValueError('Ответ изменился или получен не полностью')
    groups = {}
    for row in rows:
        groups.setdefault(row['id'],[]).append(row)
    path, scope = _scope(library)
    drafts = []
    model = _object(library,'plan',token=data['plan_id'])['args'].get('model','')
    mods = {m.mod_id:m for m in library.iter_mods()}
    with closing(sqlite3.connect(path)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        current = con.execute("SELECT payload FROM objects WHERE id=? AND scope=? AND kind='inbox' AND created>?",
                              (receipt,scope,time.time()-TTL)).fetchone()
        original = dict(data)
        original['total'] = original.pop('outbound')
        if not current or json.loads(current[0])!=original:
            raise ValueError('Обновите список входящих')
        for mid, group in groups.items():
            if mid not in mods:
                raise ValueError('Обновите план')
            snapshot = library.read(mods[mid].path)
            sources = {r.key:r.text for r in snapshot.rows}
            if not snapshot.complete or any(sources.get(r['key'])!=r['text'] for r in group):
                raise ValueError('Обновите план')
            with closing(db.connect(game=library.profile.id)) as project:
                pid = store.ensure_project(project,mid,library.source,library.target,settings.get('write_mode'))
                ctx = _DraftProject(project,pid)
                options = dict(receipt=receipt)
                job = ctx.conn.execute("""SELECT id FROM translation_jobs WHERE project_id=?
                    AND provider='external_llm' AND json_extract(options,'$.receipt')=?""",
                    (ctx.project_id,receipt)).fetchone()
                jid = job[0] if job else jobs.create_job(ctx,[dict(key=r['key'],source=r['text']) for r in group],
                                                       'external_llm',model=model,options=options)
                with ctx.conn:
                    for r in group:
                        if r['route'] in ('glossary','memory','vanilla','draft'):
                            jobs.stage_result(ctx.conn,jid,r['key'],r['proposed'],r['reuse_provider'],
                                              kind=r['reuse_origin'],method=r.get('draft_method',r['route']),
                                              model=r.get('reuse_model',''))
                        else:
                            jobs.stage_result(ctx.conn,jid,r['key'],r['proposed'],'external_llm',kind='llm',method='mcp',model=model)
                drafts.append(jid)
        con.execute("UPDATE objects SET kind='accepted' WHERE id=? AND scope=?",(receipt,scope))
    return drafts


def accept(task):
    task.drafts = stage(task.library,task.job,task.proposals)
    task.job = task.drafts[0]
    task.kind = 'draft'
    task.message = f'Черновиков создано: {len(task.drafts)}'
    task.preview()
