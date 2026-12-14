"""MCP review of individual draft proposals and removal of unapplied results."""
from __future__ import annotations

import json

from ck3loc.core import jobs
from . import inbox
from .operations import _digest


def describe(job_id: str, record) -> dict:
    row = dict(record)
    row['row_revision'] = _digest([job_id, row])
    provenance = json.loads(row['provenance'] or '{}')
    row['provenance'] = {key: provenance.get(key, '') for key in
                         ('provider', 'origin_kind', 'model', 'method')}
    return row


def change(ctx, plan: dict, expected: str) -> dict:
    """Use the caller's project transaction for the final check and mutation."""
    from .chat_changes import StalePlan, _check

    job = plan['job_id']
    state = ctx.conn.execute('SELECT state FROM translation_jobs WHERE id=? AND project_id=?',
                             (job, ctx.project_id)).fetchone()
    if not state or state[0] not in ('draft', 'partially_applied', 'completed',
                                     'paused', 'stopped', 'failed'):
        raise ValueError('Job is not editable')
    plan['state'] = state[0]
    query = """SELECT key,source_text,target_text,applied,provenance FROM job_results
               WHERE job_id=? AND applied=0"""
    if plan['action'] == 'discard':
        rows = [describe(job, row) for row in ctx.conn.execute(query+' ORDER BY key', (job,))]
        if not rows:
            raise ValueError('No unapplied results')
        plan['rows'] = rows
        if not expected:
            return plan
        _check(plan, expected)
        jobs.discard_job(ctx.conn, job)
        return dict(id=plan['id'], job_id=job, discarded=[row['key'] for row in rows])

    key, target = plan['key'], plan['target']
    result = ctx.conn.execute(query+' AND key=?', (job, key)).fetchone()
    if not result:
        raise ValueError('Unknown or applied draft row')
    row = describe(job, result)
    if (row['row_revision'] != plan['row_revision']
            or ctx.source_values.get(key) != row['source_text']):
        raise StalePlan('Draft or source changed')
    if target in (row['target_text'], row['source_text']):
        raise ValueError('Unchanged proposal or copy of source')
    inbox.check_target(row['source_text'], target, key=key, game=plan['game'],
                       english_to_russian=(plan['source'], plan['target_lang']) == ('english', 'russian'))
    plan['rows'] = [dict(row, after=target)]
    if not expected:
        return plan
    _check(plan, expected)
    with ctx.conn:
        jobs.stage_result(ctx.conn, job, key, target, 'external_llm', method='mcp_edit')
    return dict(id=plan['id'], job_id=job, changed=[key])
