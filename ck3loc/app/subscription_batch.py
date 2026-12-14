"""One interactive decision, ordered Steam operations and durable per-item results."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3
import time

import httpx
from filelock import FileLock, Timeout

from .chat_changes import AuthorizationDenied, StalePlan, _check, status
from .chat_subscription import _account, _status, exclusive
from .library import Library
from .operations import _digest, _scope
from .workshop_direct import change, queue

_ACTIONS = ('subscribe_batch', 'unsubscribe_batch')
_READY = ('already', 'absent', 'subscribed', 'unsubscribed')


def _save(library: Library, report: dict) -> dict:
    report['ready'] = sum(r['state'] in _READY for r in report['rows'])
    report['remaining'] = len(report['rows']) - report['ready']
    report['updated'] = int(time.time())
    path, scope = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute('''CREATE TABLE IF NOT EXISTS subscription_batches (
            request_id TEXT PRIMARY KEY, scope TEXT NOT NULL, payload TEXT NOT NULL)''')
        con.execute('INSERT OR REPLACE INTO subscription_batches VALUES(?,?,?)',
                    (report['request_id'], scope, json.dumps(report)))
    return report


def _saved(library: Library, token: str) -> dict | None:
    path, scope = _scope(library)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_schema WHERE name='subscription_batches'").fetchone():
            return None
        row = con.execute('SELECT payload FROM subscription_batches WHERE request_id=? AND scope=?',
                          (token, scope)).fetchone()
        return json.loads(row[0]) if row else None


def _lease(library: Library, token: str) -> FileLock:
    path, _ = _scope(library)
    return FileLock(path.with_name('subscription-' + _digest(token)[:32] + '.lock'), timeout=0)


def visible_decision(library: Library, request_id: str, decision: dict) -> dict:
    """Project a lost process in both the journal and status without claiming its work."""
    if decision['state'] != 'claimed' or decision['args']['action'] not in _ACTIONS:
        return decision
    report = _saved(library, request_id)
    if not report:
        return decision
    try:
        with _lease(library, request_id):
            # The worker may have finished between the first read and acquisition.
            report = _saved(library, request_id)
            if report['state'] == 'running':
                report.update(state='unknown', reason='interrupted')
                for row in report['rows']:
                    if row['state'] == 'sending':
                        row.update(state='unknown', subscribed=None)
    except Timeout:
        return decision
    return dict(decision, state=report['state'], result=report, updated=report['updated'])


def progress(library: Library, request_id: str) -> dict:
    decision = status(library, request_id)
    args = decision['args']
    if args['action'] not in _ACTIONS:
        raise ValueError('Not a subscription batch')
    report = decision.get('result') or _saved(library, request_id)
    if report:
        return report
    return dict(request_id=request_id, state=decision['state'], ready=0,
                remaining=len(args['ids']), rows=[dict(item=i, state='pending') for i in args['ids']])


def _preview(library: Library, args: dict) -> dict:
    if set(args) - {'previous_request_id'} != {'action', 'ids'} or args['action'] not in _ACTIONS:
        raise ValueError('Select Workshop items')
    app = str(library.profile.app_id)
    ids = queue(args['ids'])
    if ids != args['ids']:
        raise ValueError('Duplicate item')
    previous = None
    if 'previous_request_id' in args:
        previous = _saved(library, args['previous_request_id'])
        if (not previous or previous['state'] == 'completed' or previous['action'] != args['action']
                or previous['ids'] != ids or previous['app'] != app):
            raise ValueError('Different or completed batch')
    subscribe = args['action'] == 'subscribe_batch'
    rows = []
    with closing(_account()) as client:
        owner = client.owner
        queue([owner, app])
        account = _digest(owner)[:16]
        if previous and previous['account_ref'] != account:
            raise AuthorizationDenied('Different Steam owner')
        for index, item in enumerate(ids):
            current = _status(client, app, item)
            if type(current) is not bool or client.owner != owner:
                raise AuthorizationDenied('Cannot verify owner, game and item')
            state = 'pending'
            if current is subscribe:
                state = 'already' if subscribe else 'absent'
            elif previous and previous['rows'][index]['state'] in _READY:
                raise StalePlan('Previously confirmed subscription changed')
            rows.append(dict(item=item, subscribed=current, state=state,
                             url='https://steamcommunity.com/sharedfiles/filedetails/?id=' + item))
    selected = [r['item'] for r in rows if r['state'] == 'pending']
    return dict(game=library.profile.id, app=app, account_ref=account, target=library.target,
                selected=selected, rows=rows, **args)


def _stopped(library: Library, token: str) -> bool:
    path, scope = _scope(library)
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        return bool(con.execute("SELECT 1 FROM objects WHERE id=? AND scope=? AND kind='stop'",
                                ('stop-' + token, scope)).fetchone())


def _execute(library: Library, plan: dict, token: str) -> dict:
    subscribe = plan['action'] == 'subscribe_batch'
    expires = status(library, token)['expires']
    report = _save(library, dict(plan, request_id=token, state='running', reason=''))
    for row in report['rows']:
        if row['state'] in _READY:
            continue
        if _stopped(library, token) or time.time() >= expires:
            report.update(state='partial', reason='expired' if time.time() >= expires else 'stopped')
            break
        # Reopen the active vault entry between items. A live cookie belonging to
        # the previous owner must not outlast an account switch or local logout.
        try:
            client = _account()
        except PermissionError:
            report.update(state='partial', reason='account_unavailable')
            break
        with closing(client):
            if _digest(client.owner)[:16] != plan['account_ref']:
                report.update(state='partial', reason='account_changed')
                break
            row.update(state='sending', subscribed=None)
            _save(library, report)
            try:
                outcome = change(client, client.owner, plan['app'], row['item'], subscribe)
            except (ValueError, httpx.HTTPError, OSError):
                outcome = 'unknown'
            row.update(state=outcome, subscribed=subscribe if outcome in _READY else None)
            if outcome not in _READY:
                report.update(state='unknown', reason='check_subscription')
                break
            _save(library, report)
    else:
        report['state'] = 'completed'
    return _save(library, report)


def batch(library: Library, args: dict, expected: str, token: str) -> dict:
    """Release the process lock on crash, retain the last durable sending marker."""
    with exclusive(library):
        plan = _preview(library, args)
        if not expected:
            return plan
        _check(plan, expected)
        with _lease(library, token):
            return _execute(library, plan, token)
