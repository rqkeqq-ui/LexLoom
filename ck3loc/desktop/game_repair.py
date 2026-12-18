"""Preview and run the same remaining-lines session as a Codex MCP client."""
from __future__ import annotations

from ck3loc.app.game_audit import launch_mods
from ck3loc.app.operations import execute
from ck3loc.app.translation_sessions import CODEX_MODEL
from ck3loc.cli.translation_worker import _subscription_ready, codex_batch, run
from ck3loc.infra.playsets import read_playsets


def launch_scope(library) -> dict:
    _, enabled, unavailable = launch_mods(library)
    ids = [mod.mod_id for mod in enabled]
    if not unavailable and ids:
        for ps in read_playsets('ck3'):
            ordered = sorted((entry['position'], mid) for mid, entry in ps['entries'].items()
                             if entry['enabled'])
            if ids == [mid for _, mid in ordered]:
                return dict(playset_id=ps['id'], playset_revision=ps['revision'])
    raise ValueError('CK3 playset unavailable or changed')


def preview(library) -> dict:
    scope = launch_scope(library)
    plan = execute(library, 'translation_session_create',
                   dict(scope, group='remaining', client='codex', model=CODEX_MODEL, finish='write'))
    plan['launch_scope'] = scope
    return plan


def discard_preview(library, sid: str) -> None:
    execute(library, 'translation_session_control',
            dict(session_id=sid, action='discard', preview_only=True))


def page(library, plan: dict, offset: int) -> list:
    local = offset >= plan['outbound']
    return execute(library, 'translation_session_status',
                   dict(session_id=plan['session_id'], include_local=local, limit=50,
                        offset=offset - plan['outbound'] if local else offset))['rows']


def apply(library, plan: dict) -> dict:
    if launch_scope(library) != plan['launch_scope']:
        raise ValueError('CK3 playset changed')
    if plan['outbound'] and not _subscription_ready():
        raise ValueError('Codex CLI • ChatGPT login required')
    sid = plan['session_id']
    session = dict(session_id=sid)
    current = execute(library, 'translation_session_status', session)
    if current['state'] != 'preview' or current['finish'] != 'write':
        raise ValueError('Translation session changed')
    result = execute(library, 'translation_session_control', dict(session, action='resume', preview_only=True))
    if result['state'] == 'running':
        packets = max(1, plan['initial_batches'])
        result = run(library, sid, codex_batch, workers=plan['parallelism'],
                     max_requests=min(100000, packets + min(plan['outbound'], plan['parallelism'])
                                      + max(1, packets // 10)))
    if result['state'] not in ('complete', 'reviewed'):
        if result['state'] == 'running':
            execute(library, 'translation_session_control', dict(session, action='pause'))
        raise ValueError(f"MCP • {sid} • {result['done']} / {plan['outbound']}")
    return execute(library, 'translation_session_review', session)
