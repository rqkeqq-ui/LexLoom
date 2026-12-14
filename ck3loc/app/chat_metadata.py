"""Independent owner decisions for Workshop metadata and visibility."""
from __future__ import annotations

from contextlib import closing, nullcontext
from pathlib import Path

from filelock import FileLock, Timeout

from ck3loc.infra import steam_catalog, steam_community, workshop_metadata
from ck3loc.infra.steam_ugc_native import same_revision
from . import chat_changes, publication, workshop, workshop_requests
from .library import Library
from .operations import _digest
from .workshop_direct import queue

_NAMES = {code: name for name, code in workshop_requests.VISIBILITY.items()}


def _connection(client):
    if client is not None:
        return nullcontext(client)
    account = steam_community.restore()
    if not account:
        raise chat_changes.AuthorizationDenied('Workshop sign-in required')
    return closing(account)


def _public(info: dict) -> dict:
    data = dict(info)
    data['owner_ref'] = _digest(data.pop('owner'))[:16]
    data['visibility'] = _NAMES[data['visibility']]
    return data


def inspect(library: Library, item: str, *, client=None) -> dict:
    queue([item])
    with _connection(client) as account:
        return _public(workshop_metadata.inspect(account, str(library.profile.app_id), item))


def _validate_project(library: Library, args: dict) -> None:
    if args['action'] == 'workshop_visibility':
        if set(args) != {'action', 'item', 'visibility'} or args['visibility'] not in _NAMES.values():
            raise ValueError('Invalid Workshop visibility')
        return
    if (args['action'] != 'workshop_metadata' or library.profile.id != 'ck3'
            or set(args) != {'action', 'item', 'id', 'versions', 'require_original'}
            or type(args['require_original']) is not bool or not isinstance(args['versions'], list)):
        raise ValueError('Invalid Workshop metadata')
    mod = next((m for m in library.iter_mods() if m.mod_id == args['id'] and m.source == 'workshop'), None)
    if not mod or publication.load(library, mod)['id'] != args['item']:
        raise ValueError('Workshop item does not match this project')


def _plan(library: Library, args: dict, info: dict) -> dict:
    before = _public(info)
    # Views and subscriptions can change while the user reads the form.
    before.pop('statistics')
    plan = dict(args, app=info['app'], title=info['title'], game=library.profile.id,
                owner_ref=before['owner_ref'], revision=_digest(before))
    if args['action'] == 'workshop_visibility':
        return dict(plan, before=before['visibility'], consequence='Изменить видимость публикации в Steam.')
    original = args['id']
    versions = args['versions']
    known = steam_catalog.versions(int(info['app']))
    if not known or not set(versions) <= set(known) or len(versions) != len(set(versions)):
        raise ValueError('Check compatible versions')
    database = workshop.metadata_plan(original, args['require_original'], versions)['database']
    if not database or len(queue([database, original, info['item']])) != 3:
        raise ValueError('Invalid Workshop dependencies')
    desired = [database] + ([original] if args['require_original'] else [])
    remove = [original] if original in info['children'] and not args['require_original'] else []
    tags = publication.version_tags([*info['tags'], 'Translation'], known, versions)
    return dict(plan, database=database, tags=tags, before=before,
                add=[key for key in desired if key not in info['children']], remove=remove,
                consequence='Обновить необходимые предметы и метки Workshop. Плейсет и файлы игры не изменятся.')


def _missing(plan, now):
    if plan['action'] == 'workshop_visibility':
        return [] if _NAMES[now['visibility']] == plan['visibility'] else ['visibility']
    checks = dict(database=plan['database'] in now['children'],
                  original=(plan['id'] in now['children']) == plan['require_original'],
                  tags=set(plan['tags']) == set(now['tags']))
    return [k for k, ok in checks.items() if not ok]


def _apply(account, plan, info):
    if plan['action'] == 'workshop_visibility':
        steps = [('visibility', workshop_requests.VISIBILITY[plan['visibility']])] if _missing(plan, info) else []
    else:
        steps = [('add', child) for child in plan['add']] + [('remove', child) for child in plan['remove']]
        if set(plan['tags']) != set(info['tags']):
            steps.append(('tags', plan['tags']))
    now = info
    for operation, value in steps:
        try:
            workshop_metadata.mutate(account, now, operation, value)
        except OSError:
            pass  # The response may be lost even after Steam committed the change.
        try:
            current = workshop_metadata.inspect(account, info['app'], info['item'])
        except (OSError, ValueError):
            return dict(item=info['item'], state='unconfirmed', missing=None)
        if any(current[k] != info[k] for k in ('owner', 'app', 'item', 'title')):
            return dict(item=info['item'], state='unconfirmed', missing=None)
        # An independent edit is not covered by the original decision.
        allowed = dict(tags='tags', add='children', remove='children', visibility='visibility')[operation]
        fields = tuple(k for k in ('tags', 'children', 'visibility', 'gallery') if k != allowed)
        if not same_revision(now, current, fields):
            return dict(item=info['item'], state='unconfirmed', missing=None)
        if operation in ('add', 'remove') and (set(current['children']) ^ set(now['children'])) - {value}:
            return dict(item=info['item'], state='unconfirmed', missing=None)
        now = current
    missing = _missing(plan, now)
    return dict(state='partial' if missing else 'confirmed', missing=missing, **_public(now))


def change(library: Library, args: dict, expected: str, *, client=None) -> dict:
    item = args.get('item', '')
    queue([item])
    folder = Path(library.cache) / 'workshop-locks'
    if expected:
        folder.mkdir(parents=True, exist_ok=True)
    guard = FileLock(str(folder / (item + '.lock')), timeout=0) if expected else nullcontext()
    try:
        with guard, _connection(client) as account:
            if args['action'] != 'workshop_gallery':
                _validate_project(library, args)
            try:
                info = workshop_metadata.inspect(account, str(library.profile.app_id), item)
            except PermissionError:
                raise chat_changes.AuthorizationDenied('Workshop owner not verified') from None
            if args['action'] == 'workshop_gallery':
                from . import chat_gallery
                return chat_gallery.change(library, account, args, expected, info)
            plan = _plan(library, args, info)
            if not expected:
                return plan
            chat_changes._check(plan, expected)
            _validate_project(library, args)
            return _apply(account, plan, info)
    except Timeout:
        raise chat_changes.OperationConflict('Workshop edit already in progress') from None
