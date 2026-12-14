"""A separate human decision for one owned Workshop item. Never delete local work."""
from __future__ import annotations

from contextlib import closing, nullcontext
from datetime import datetime
import sqlite3

from ck3loc.core.workshop_api import workshop_page_url
from filelock import FileLock, Timeout

from ck3loc.infra import steam_community, steam_ugc, workshop_delete, workshop_metadata
from . import chat_changes, publication
from .library import Library
from .operations import _digest, _scope
from .workshop_direct import queue


def _reserve(library: Library, item: str, *, submit: bool) -> None:
    """A second client must not repeat a delete after losing the first response."""
    path, _ = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("""CREATE TABLE IF NOT EXISTS workshop_deletions(
            item TEXT PRIMARY KEY, created INTEGER NOT NULL, state TEXT NOT NULL)""")
        if submit:
            reserved = con.execute("""INSERT OR IGNORE INTO workshop_deletions
                VALUES(?,unixepoch(),'unconfirmed')""", (item,)).rowcount
        else:
            reserved = not con.execute('SELECT 1 FROM workshop_deletions WHERE item=?', (item,)).fetchone()
        if not reserved:
            raise chat_changes.OperationConflict('Deletion already submitted. Check the original request.')


def _record(library: Library, item: str) -> None:
    """Only retire matching references, preserving packages, drafts and project history."""
    path, _ = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("UPDATE workshop_deletions SET state='deleted' WHERE item=?", (item,))
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    for mod in library.iter_mods():
        root = publication._directory(library, mod)
        if (root / 'draft.json').is_file() and publication.load(library, mod)['id'] == item:
            publication._atomic_json(root / f'deleted-{item}.json', dict(item=item, checkedAt=stamp))


def change(library: Library, args: dict, expected: str,
           *, client: steam_community.Community | None = None) -> dict:
    if set(args) != {'action', 'item'} or args['action'] != 'workshop_delete':
        raise ValueError('Expected one Workshop item')
    app = str(library.profile.app_id)
    item = args['item']
    queue([app, item])
    if not expected:
        return _change(library, client, app, item, expected)
    folder = library.cache / 'workshop-locks'
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with FileLock(str(folder / (item + '.lock')), timeout=0):
            return _change(library, client, app, item, expected)
    except Timeout:
        raise chat_changes.OperationConflict('Workshop edit already in progress') from None


def _change(library: Library, client, app: str, item: str, expected: str) -> dict:
    _reserve(library, item, submit=False)
    current = client if client is not None else steam_community.restore()
    if current is None:
        raise chat_changes.AuthorizationDenied('Workshop sign-in required')
    with nullcontext(current) if client is not None else closing(current):
        try:
            native = app == '1158310' and workshop_metadata.native_session(current.owner)
            proof = (workshop_metadata.inspect(current, app, item) if native else
                     workshop_delete.inspect(current, app, item))
        except PermissionError:
            raise chat_changes.AuthorizationDenied('Workshop owner not verified') from None
        plan = dict(action='workshop_delete', game=library.profile.id, item=item, app=app,
                    owner_ref=_digest(proof['owner'])[:16], title=proof['title'], url=workshop_page_url(item),
                    consequence='Безвозвратно удалить эту публикацию из Steam Workshop. '
                                'Локальные переводы, файлы и история сохранятся.')
        plan['revision'] = _digest({k: v for k, v in proof.items() if k != 'statistics'})
        if not expected:
            return plan
        chat_changes._check(plan, expected)
        _reserve(library, item, submit=True)
        if native:
            verified = False
            try:
                if current.owner == proof['owner'] and proof.get('transport') == 'steamworks':
                    steam_ugc.delete(proof)
                    after = workshop_delete.inventory(current, app)
                    verified = (current.owner == proof['owner'] and after['complete'] and item not in after['items'])
            except (OSError, ValueError):
                pass  # Keep the reservation until a trusted read confirms the outcome.
        else:
            verified = workshop_delete.delete(current, proof)
        result = dict(state='deleted' if verified else 'unconfirmed', retryable=False,
                      item=item, title=plan['title'], url=plan['url'])
        if verified:
            try:
                _record(library, item)
            except (OSError, sqlite3.Error, ValueError, TypeError, KeyError):
                result['local_sync_required'] = True
        return result
