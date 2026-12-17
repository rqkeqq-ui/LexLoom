"""Bounded read-only pages of persistent records, including uninstalled projects."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import sqlite3

from ck3loc.core import db
from ck3loc.core.glossary_seed import enabled_term_filter
from .library import Library, Snapshot


_VIEWS = {
    'drafts': """SELECT p.mod_id,r.key,r.source_text,r.target_text,r.applied,
                          COALESCE(CASE WHEN json_valid(r.provenance) THEN json_extract(r.provenance,'$.provider') END,j.provider) AS provider,
                          COALESCE(NULLIF(CASE WHEN json_valid(r.provenance) THEN json_extract(r.provenance,'$.model') END,''),j.model) AS model,
                          CASE WHEN json_valid(r.provenance) THEN json_extract(r.provenance,'$.method') END AS method,r.error
                   FROM job_results r JOIN translation_jobs j ON j.id=r.job_id
                   JOIN translation_projects p ON j.project_id=p.id
                   WHERE p.source_lang=? AND p.target_lang=? AND j.id=? ORDER BY r.key""",
    'changes': """SELECT p.mod_id,r.key,json_extract(r.before_json,'$.target_text') AS previous,
                         json_extract(r.after_json,'$.target_text') AS replacement,
                         a.kind,r.undone
                    FROM action_rows r JOIN translation_actions a ON a.id=r.action_id
                    JOIN translation_projects p ON a.project_id=p.id
                    WHERE p.source_lang=? AND p.target_lang=? AND a.id=? ORDER BY r.key""",
    'jobs': """SELECT j.id,p.mod_id,j.provider,j.model,j.state,j.created_at,
                      CASE WHEN json_valid(j.options) AND json_extract(j.options,'$.receipt') IS NOT NULL
                           THEN 'mcp' ELSE '' END AS method,
                      (SELECT COUNT(*) FROM job_results r WHERE r.job_id=j.id
                       AND r.target_text IS NOT NULL AND r.applied=0) AS drafts
                 FROM translation_jobs j JOIN translation_projects p ON j.project_id=p.id
                WHERE p.source_lang=? AND p.target_lang=? ORDER BY j.rowid DESC""",
    'actions': """SELECT a.id,p.mod_id,a.kind,a.created_at,a.undone,
                         (SELECT COUNT(*) FROM action_rows r WHERE r.action_id=a.id) AS changes
                    FROM translation_actions a JOIN translation_projects p ON a.project_id=p.id
                   WHERE p.source_lang=? AND p.target_lang=? ORDER BY a.rowid DESC""",
    'memory': """SELECT source_text,target_text,mod_id,key,provider,approved,origin_kind,method
                   FROM translation_memory WHERE source_lang=? AND target_lang=? ORDER BY id DESC""",
    'glossary': """SELECT id,source_term,target_term,mode,level,mod_id,origin,note
                     FROM glossary_terms WHERE source_lang=? AND target_lang=?{enabled} ORDER BY id DESC""",
    'candidates': """SELECT id,source,target,mod_id,key,origin,confidence,status,evidence,
                            revision AS source_revision
                       FROM term_candidates WHERE active=1 AND source_lang=? AND target_lang=?
                       {enabled}
                       ORDER BY id DESC""",
}
SECTIONS = (*_VIEWS,'storage')
_TABLES = ('translation_projects','translation_units','translation_memory','glossary_terms',
           'translation_jobs','job_results','translation_actions','mod_snapshots')


def records(library: Library, section: str, query: str = '', offset: int = 0,
            limit: int = 100, parent: str = '', *, mod_id: str = '', counts: bool = True) -> dict:
    if section not in SECTIONS or not 1 <= limit <= 500 or offset < 0:
        raise ValueError('Invalid records page')
    if bool(parent) != (section in ('drafts','changes')):
        raise ValueError('Invalid parent')
    params = (library.source,library.target) + ((parent,) if parent else ())
    game = library.profile.id
    path = db.database_path(game)
    result = dict(game=game,source=library.source,target=library.target,section=section,
                  rows=[],more=False,offset=offset,total=0,matched=0)
    if not path.is_file():
        return result
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute('BEGIN')
        version = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0]
        if section == 'storage':
            rows = [dict(table=table,count=con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],
                         schema=version) for table in _TABLES if query.casefold() in table.casefold()]
            result.update(total=len(_TABLES),matched=len(rows))
            rows = rows[offset:offset+limit+1]
        elif section=='candidates' and version!='5':
            return result
        else:
            sql = _VIEWS[section]
            if section in ('glossary','candidates'):
                sql = sql.format(enabled=enabled_term_filter())
            if mod_id and section in ('actions','jobs'):
                sql = 'SELECT * FROM ('+sql+') WHERE mod_id=?'
                params += (mod_id,)
            if counts:
                # Count the pair and filtered view in the same snapshot as the first page.
                result['total'] = con.execute('SELECT COUNT(*) FROM ('+sql+')',params).fetchone()[0]
                result['matched'] = result['total']
            if query:
                needle = query.casefold()
                con.create_function('match_text',-1,lambda *values:any(
                    needle in str(v).casefold() for v in values if v is not None))
                fields = con.execute('SELECT * FROM ('+sql+') LIMIT 0',params).description
                sql = 'SELECT * FROM ('+sql+') WHERE match_text('+','.join(f'"{c[0]}"' for c in fields)+')'
                if counts:
                    result['matched'] = con.execute('SELECT COUNT(*) FROM ('+sql+')',params).fetchone()[0]
            rows = [dict(r) for r in con.execute(sql+' LIMIT ? OFFSET ?',
                    (*params,limit+1,offset))]
    return dict(result,rows=rows[:limit],more=len(rows)>limit)


def review_action(library: Library, action: str, keys: set[str] | None = None,
                  *, snapshot: Snapshot | None = None):
    """A missing selection always means preview. Verify the pair again at apply time."""
    from ck3loc.core import jobs

    with closing(db.connect(game=library.profile.id)) as con, con:
        con.execute('BEGIN' if keys is None else 'BEGIN IMMEDIATE')
        row = con.execute("""SELECT p.mod_id FROM translation_actions a
              JOIN translation_projects p ON p.id=a.project_id
              WHERE a.id=? AND p.source_lang=? AND p.target_lang=?""",
              (action,library.source,library.target)).fetchone()
        if not row:
            raise ValueError('Проект изменился')
        if keys is None:
            preview = jobs.preview_undo(con,action)
            # Removing a manual override reveals the mod's own text in the editor.
            if snapshot and (snapshot.game,snapshot.source,snapshot.target)==(
                    library.profile.id,library.source,library.target):
                native = {r.key:r for r in snapshot.rows}
                return [replace(change,source=change.source or native[change.key].text,
                                after=change.after or native[change.key].target or '')
                        if change.key in native else change for change in preview]
            return preview
        if not keys:
            raise ValueError('Выберите строки')
        return row[0], jobs.undo_action(con,action,keys)


def saved_job(library: Library, job_id: str, *, discard: bool = False) -> dict:
    from ck3loc.core.jobs import discard_job

    with closing(db.connect(game=library.profile.id)) as con, con:
        if discard:
            con.execute('BEGIN IMMEDIATE')
        row = con.execute("""SELECT p.mod_id,j.provider,j.state FROM translation_jobs j
              JOIN translation_projects p ON j.project_id=p.id
              WHERE j.id=? AND p.source_lang=? AND p.target_lang=?""",
              (job_id,library.source,library.target)).fetchone()
        if not row or row['state'] in ('discarded','running'):
            raise ValueError('Задание недоступно')
        if discard:
            discard_job(con,job_id)
        return dict(row)


def change_term(library: Library, action: str, previous: dict, source: str,
                target: str, mode: str) -> None:
    """Edit a specific glossary row only if it still matches the displayed record."""
    with closing(db.connect(game=library.profile.id)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        write_term(con, library, action, previous, source, target, mode)


def write_term(con: sqlite3.Connection, library: Library, action: str, previous: dict,
               source: str, target: str, mode: str, mod_id: str = '') -> int:
    """Apply a reviewed change inside the caller's write transaction."""
    if action not in ('add','edit','delete'):
        raise ValueError('Неизвестная операция')
    if action != 'delete' and (not source.strip() or mode not in ('preferred','required','forbidden')):
        raise ValueError('Проверьте термин и режим')
    pair = library.source, library.target
    values = source.strip(), target.strip(), mode
    if action == 'add':
        return con.execute("""INSERT INTO glossary_terms
                (source_term,target_term,mode,source_lang,target_lang,level,mod_id,origin)
                VALUES (?,?,?,?,?,?,?,'user')""",
                (*values,*pair,'mod' if mod_id else 'global',mod_id)).lastrowid
    term_id = previous.get('id')
    row = con.execute(f"""SELECT id,source_term,target_term,mode,level,mod_id,origin,note
            FROM glossary_terms WHERE source_lang=? AND target_lang=? AND id=? {enabled_term_filter()}""",
            (*pair,term_id)).fetchone()
    if not row or dict(row) != previous:
        raise ValueError('Термин изменился. Обновите глоссарий.')
    if action == 'delete':
        con.execute('DELETE FROM glossary_terms WHERE id=?',(term_id,))
    else:
        con.execute("""UPDATE glossary_terms SET source_term=?,target_term=?,mode=?,origin='user'
                       WHERE id=?""",(*values,term_id))
    return term_id


def refresh_community(library: Library) -> str:
    from pathlib import Path
    from ck3loc.core import community_db, settings

    if library.profile.id != 'ck3':
        raise ValueError('Community Database доступна для CK3')
    cfg = settings.load()
    steam = cfg.get('steam_path')
    result = community_db.discover_community_database(
        Path(steam) if steam else None, enabled=bool(cfg.get('community_db_enabled',True)))
    imported = None
    if result.state == 'ready' and result.database:
        with closing(db.connect(game='ck3')) as con:
            imported = community_db.import_community_glossary(con,result.database)
    return community_db.describe_state(result, source_lang=library.source,
                                       target_lang=library.target, imported=imported)
