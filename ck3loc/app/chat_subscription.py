"""Steam Community status and consent-bound subscription changes for one item."""
from __future__ import annotations

from contextlib import closing, contextmanager
import time

import httpx
from filelock import FileLock, Timeout

from ck3loc.infra import steam_community
from .library import Library
from .operations import _digest, _scope
from .workshop_direct import change, queue


@contextmanager
def exclusive(library: Library):
    """Keep local subscription changes serialized across stdio clients."""
    from .chat_changes import OperationConflict

    path, _ = _scope(library)
    lock = FileLock(path.with_name('subscription.lock'), timeout=0)
    try:
        lock.acquire()
    except Timeout:
        raise OperationConflict('Another Steam operation is running') from None
    try:
        yield
    finally:
        lock.release()


def _account():
    client = steam_community.restore()
    if not client:
        raise PermissionError('Connect Steam Community first')
    return client


def _local(library: Library, item: str, wait_seconds: int = 0) -> dict:
    deadline = time.monotonic() + wait_seconds
    while True:
        mod = next((mod for mod in library.iter_mods()
                    if mod.source == 'workshop' and mod.mod_id == item), None)
        snapshot = library.read(mod.path) if mod else None
        ready = bool(snapshot and snapshot.complete and snapshot.target_keys)
        remaining = deadline - time.monotonic()
        if ready or remaining <= 0:
            return dict(installed=ready, detected=mod is not None, target=library.target,
                        target_keys=len(snapshot.target_keys) if snapshot else 0,
                        revision=snapshot.revision if snapshot else '')
        time.sleep(min(remaining, 0.5))


def _status(client, app, item):
    try:
        return client.status(app, item)
    except (httpx.HTTPError, OSError):
        return None


def installation(library: Library, item: str, wait_seconds: int) -> dict:
    app = str(library.profile.app_id)
    queue([app, item])
    with closing(_account()) as client:
        subscribed = _status(client, app, item)
        return dict(game=library.profile.id, item=item, subscribed=subscribed,
                    account_ref=_digest(client.owner)[:16],
                    **_local(library, item, wait_seconds if subscribed else 0))


def subscription(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import _check, AuthorizationDenied

    if set(args) != {'action', 'item'}:
        raise ValueError('Specify one Workshop item')
    app, item = str(library.profile.app_id), args['item']
    queue([app, item])
    with exclusive(library), closing(_account()) as client:
        owner = client.owner
        before = _status(client, app, item)
        if before is None or client.owner != owner:
            raise AuthorizationDenied('Cannot establish account or subscription')
        plan = dict(game=library.profile.id, app=app, account_ref=_digest(owner)[:16],
                    subscribed=before, target=library.target,
                    url='https://steamcommunity.com/sharedfiles/filedetails/?id=' + item, **args)
        if not expected:
            return plan
        _check(plan, expected)
        try:
            state = change(client, owner, app, item, args['action'] == 'subscribe')
        except (ValueError, httpx.HTTPError, OSError):
            state = 'unknown'
        return dict(item=item, state=state, account_ref=plan['account_ref'], **_local(library, item))
