"""Separate remembered identities, checked sign-in and local startup preferences."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import httpx

from ck3loc.core import db, settings
from ck3loc.core.atomicio import write_atomic
from ck3loc.infra import steam_community, workshop_delete
from . import chat_changes, chat_workshop
from .operations import _digest


def _identity(service: str, cfg: dict) -> tuple[dict, str]:
    revision = ''
    if service == 'community':
        try:
            identity, revision = steam_community.saved_identity()
        except PermissionError:
            return dict(status='unavailable', reconnect=cfg.get('workshop_reconnect') is True), ''
        reconnect = cfg.get('workshop_reconnect') is True
    else:
        identity = cfg.get('steam_user') if cfg.get('steam_remember') is True else ''
        if not isinstance(identity, str):
            identity = ''
        reconnect = cfg.get('steam_reconnect') is True
    return dict(status='unverified' if identity else 'not_configured', reconnect=reconnect,
                account_ref=_digest(identity)[:16] if identity else None), revision


def read() -> dict:
    cfg = settings.load()
    return {service: _identity(service, cfg)[0] for service in ('community', 'steamcmd')}


def _verify(service: str, account: str, revision: str) -> dict:
    owner = ''
    try:
        if service == 'community':
            client = steam_community.restore()
            if client:
                with closing(client):
                    if (steam_community.saved_identity() == (client.owner, revision)
                            and workshop_delete.verify_login(client)
                            and steam_community.saved_identity() == (client.owner, revision)):
                        owner = client.owner
        else:
            login = chat_workshop._account()
            if _digest(login)[:16] != account:
                raise chat_changes.StalePlan('Steam account changed')
            with chat_workshop._connected(login) as session:
                if session.authenticated and chat_workshop._account() == login:
                    owner = session.steam_id
    except (httpx.HTTPError, OSError):
        pass
    return dict(service=service, status='verified' if owner else 'unverified',
                owner_ref=_digest(str(owner))[:16] if owner else None)


def change(args: dict, expected: str) -> dict:
    prefix, operation = args['action'].split('_')
    if set(args) != ({'action', 'enabled'} if operation == 'reconnect' else {'action'}):
        raise ValueError('Invalid session options')
    service = 'community' if prefix == 'workshop' else 'steamcmd'
    flag = 'workshop_reconnect' if service == 'community' else 'steam_reconnect'
    path = settings._path()
    # Serialize local preference changes with the other MCP settings operations.
    with closing(sqlite3.connect(db.data_dir() / 'settings-lock.sqlite3')) as lock:
        if expected and operation != 'check':
            lock.execute('BEGIN IMMEDIATE')
        cfg = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
        state, revision = _identity(service, cfg)
        plan = dict(args, scope='global', service=service, before=state,
                    network=operation == 'check', local_only=operation != 'check')
        if operation == 'forget':
            plan['effect'] = 'Forget locally saved access and disable startup login. Does not revoke other devices.'
        if revision:
            plan['generation'] = revision
        if expected:
            chat_changes._check(plan, expected)
        if state['status'] != 'unverified' and args.get('enabled') is not False:
            raise ValueError('Remember a session first')
        if operation == 'check' and service == 'steamcmd' and not state['reconnect']:
            raise ValueError('SteamCMD reconnect disabled')
        if not expected:
            return plan
        if operation != 'check':
            cfg[flag] = args.get('enabled', False)
            if operation == 'forget':
                if service == 'community':
                    steam_community.forget(revision)
                else:
                    cfg.update(steam_remember=False, steam_user='')
            write_atomic(path, json.dumps(cfg, ensure_ascii=False, indent=1).encode('utf-8'))
            after = read()[service]
            if (after['reconnect'] != cfg[flag] or
                    (operation == 'forget' and after['status'] != 'not_configured')):
                raise OSError('Session state not confirmed')
            return dict(service=service, after=after)
    return _verify(service, state['account_ref'], revision)
