"""Resume only interrupted free tasks explicitly opted in on a clean shutdown."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

from ck3loc.core import db, jobs, settings
from ck3loc.providers.registry import PROVIDERS
from .tasks import ProjectTask


def interrupted(library, mods) -> list[ProjectTask]:
    path = db.database_path(library.profile.id)
    if library.profile.id!='ck3' or not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        pending = con.execute("""SELECT j.id,p.mod_id,j.options FROM translation_jobs j
            JOIN translation_projects p ON j.project_id=p.id
            WHERE p.source_lang=? AND p.target_lang=? AND j.state IN ('paused','stopped','failed')
              AND EXISTS(SELECT 1 FROM job_results r WHERE r.job_id=j.id AND r.applied=0
                         AND r.target_text IS NULL)
            ORDER BY j.created_at""",(library.source,library.target)).fetchall()
    result = []
    for jid,mid,raw in pending:
        if mid not in mods:
            continue
        try:
            if not json.loads(raw or '{}').get('queue_mode'):
                continue
            task = ProjectTask(library,mods,mid,'draft',job=jid)
            with task.context() as ctx:
                task._preview_draft(ctx)
            result.append(task)
        except (KeyError,ValueError,TypeError,OSError,sqlite3.Error):
            continue
    return result


def claim(task: ProjectTask) -> bool:
    if (not task.options.get('resume_on_start') or not task.resume
            or not task.provider.endswith('_free') or task.provider not in PROVIDERS
            or PROVIDERS[task.provider].info.needs_key or task.options.get('account')
            or not settings.get('resume_free_on_start') or task.token.cancelled):
        return False
    snap = task.library.read(task.mods[task.mid].path)
    if not snap.complete or task.options.get('revision')!=snap.revision:
        return False
    with task.context(commit=True) as ctx, ctx.conn:
        ctx.conn.execute('BEGIN IMMEDIATE')
        job = ctx.conn.execute("""SELECT options FROM translation_jobs WHERE id=? AND project_id=?
            AND provider=? AND model=? AND state='stopped'""",
            (task.job,ctx.project_id,task.provider,task.model)).fetchone()
        if not job or json.loads(job[0])!=task.options:
            return False
        sources = ctx.source_values
        for r in ctx.conn.execute('SELECT * FROM job_results WHERE job_id=?',(task.job,)):
            unit = ctx.units.get(r['key'])
            if (r['applied'] or r['source_text']!=sources.get(r['key']) or jobs.protected_unit(unit)
                    or jobs.unit_value(unit)!=r['baseline']):
                return False
        ctx.conn.execute('UPDATE translation_jobs SET options=? WHERE id=?',
                         (jobs.encode(dict(task.options,resume_on_start=False)),task.job))
        return True
