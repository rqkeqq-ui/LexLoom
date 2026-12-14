"""Service translation removal and separately confirmed file updates."""
from __future__ import annotations

from dataclasses import asdict

from ck3loc.core import jobs
from .chat_changes import StalePlan, _action_project, _check
from .library import Library
from .operations import _digest


def run(library: Library, args: dict, expected: str = '') -> dict:
    change = 'action' in args
    if change and set(args) - {'provider'} != {'action', 'id', 'revision', 'keys'}:
        raise ValueError('Expected a reviewed selection of keys')
    mid = args['id']
    mod = next((mod for mod in library.iter_mods() if mod.mod_id == mid), None)
    if not mod:
        raise ValueError('Unavailable mod')
    snapshot = library.read(mod.path)
    if not snapshot.complete:
        raise ValueError('Incomplete index')
    provider = args.get('provider')
    with _action_project(snapshot, mid, bool(expected), optional=not change) as ctx:
        scope = dict(game=snapshot.game, id=mid, project_id=ctx.project_id if ctx else 0, name=mod.name,
                     path=str(mod.path), source=snapshot.source, target=snapshot.target,
                     source_revision=snapshot.revision, provider=provider)
        candidates = []
        for row in jobs.preview_service_removal(ctx) if ctx else []:
            unit = ctx.units[row.key]
            if provider and provider != unit['provider']:
                continue
            candidates.append(dict(key=row.key, source=ctx.source_values[row.key],
                                   translated_source=row.source, before=row.before,
                                   provider=unit['provider'], review=unit['status'],
                                   revision=_digest(jobs.unit_value(unit))))
        candidates.sort(key=lambda row: row['key'])
        revision = _digest([scope, candidates])
        if not change:
            offset, limit = args.get('offset', 0), args.get('limit', 100)
            return dict(scope, rows=candidates[offset:offset+limit], revision=revision,
                        total=len(candidates), offset=offset, more=offset+limit < len(candidates))
        if args['revision'] != revision:
            raise StalePlan('Service translations changed')
        selected = set(args['keys'])
        rows = [row for row in candidates if row['key'] in selected]
        if not selected or len(rows) != len(selected):
            raise ValueError('Unavailable or protected translation')
        plan = dict(scope, action='remove_service', revision=revision, selected=sorted(selected),
                    rows=rows, writes_files=False, suppress_project_memory=True)
        if not expected:
            return plan
        _check(plan, expected)
        baselines = {row['key']: jobs.unit_value(ctx.units[row['key']]) for row in rows}
        return asdict(jobs.remove_service_translations(ctx, baselines))


def files(library: Library, args: dict, expected: str = '') -> dict:
    from ck3loc.core import service_removal
    from .tasks import project_context

    if set(args) != {'action', 'id', 'action_id'}:
        raise ValueError('Expected one removal action in this project')
    mid = args['id']
    mod = next((mod for mod in library.iter_mods() if mod.mod_id == mid), None)
    if not mod:
        raise ValueError('Unavailable mod')
    restore = args['action'] == 'restore_service_files'
    with project_context(library, mod, commit=bool(expected), existing_only=True, output_only=True) as ctx:
        ctx.conn.execute('BEGIN IMMEDIATE' if expected else 'BEGIN')
        try:
            changes = service_removal.plan_action(ctx, args['action_id'], restore=restore)
            if not changes:
                raise ValueError('No matching files')
        except ValueError as exc:
            if expected:
                raise StalePlan('Review the file changes again') from exc
            raise
        plan = dict(game=library.profile.id, name=mod.name, project_id=ctx.project_id,
                    source=library.source, target=library.target, mode=ctx.project['write_mode'],
                    revision=library.read(mod.path).revision,
                    files=[change.describe() for change in changes], **args)
        if not expected:
            return plan
        _check(plan, expected)
        result = service_removal.apply_files(ctx, args['action_id'], changes, restore=restore)
        return dict(written=len(result.written), backups=len(result.backups),
                    deleted=sum(c.after is None for c in changes), action_id=args['action_id'])
