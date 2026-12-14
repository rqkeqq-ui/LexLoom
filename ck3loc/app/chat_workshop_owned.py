"""Read the connected owner's Workshop items and separately approve local links."""
from __future__ import annotations

from contextlib import ExitStack
import json

from filelock import FileLock, Timeout

from ck3loc.core import workshop_api
from ck3loc.infra import steam_community, workshop_delete
from . import chat_changes, chat_metadata, publication
from .library import Library, Mod, inside
from .operations import _digest
from .workshop_direct import queue


def _links(library: Library, items: list[str]) -> dict:
    """An original and its translation need not be installed to retain the binding."""
    result = {key: [] for key in items}
    if not result:
        return result
    mods = {m.mod_id: m for m in library.iter_mods()}
    root = library.cache / 'publications' / library.profile.id
    if not inside(root, library.cache):
        raise ValueError('Unsafe publication root')
    for path in root.glob('*/draft.json'):
        if not inside(path, root):
            continue
        try:
            raw = json.loads(path.read_text('utf8'))
            mid = raw.get('original')
            if not isinstance(mid, str) or not mid:
                continue
            mod = mods.get(mid) or Mod(library.profile.id, mid, path.parent, '', 'unknown')
            if publication._directory(library, mod) != path.parent:
                continue
            data = publication.load(library, mod)
            if data['id'] in result:
                result[data['id']].append(dict(id=mid, name=mod.name, installed=mid in mods,
                                              created=data.get('created') or None))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return result


def _freshness(rows: list[dict], app: str) -> None:
    originals = sorted({entry['id'] for row in rows for entry in row['links']
                        if entry['id'].isascii() and entry['id'].isdecimal()})
    details = {}
    for start in range(0, len(originals), 80):
        details.update(workshop_api.fetch_details(originals[start:start + 80]))
    for row in rows:
        for link in row['links']:
            info = details.get(link['id'])
            stamp = (info.time_updated if info and info.result_ok and info.item_id == link['id']
                     and info.app_id == app else None)
            link.update(original_updated=stamp or None,
                        stale=stamp > row['updated'] if stamp and row['updated'] else None)


def owned(library: Library, offset: int = 0, limit: int = 50, *,
          client: steam_community.Community | None = None) -> dict:
    app = str(library.profile.app_id)
    with chat_metadata._connection(client) as account:
        owner = account.owner
        owner_ref = _digest(owner)[:16]
        try:
            data = workshop_delete.inventory(account, app)
            page = data['items'][offset:offset + limit]
            links = _links(library, page)
            rows = []
            unverified = []
            for item in page:
                try:
                    row = chat_metadata.inspect(library, item, client=account)
                except PermissionError:
                    raise
                except OSError:
                    data['complete'] = False
                    unverified.append(item)
                    continue
                if row['owner_ref'] != owner_ref or row['app'] != app or row['item'] != item:
                    raise PermissionError
                rows.append(dict(row, links=links[item], url=workshop_api.workshop_page_url(item)))
            if account.owner != owner:
                raise PermissionError
        except PermissionError:
            raise chat_changes.AuthorizationDenied('Workshop ownership not verified') from None
        _freshness(rows, app)
        end = offset + len(page)
        more = end < len(data['items'])
        return dict(game=library.profile.id, app=app, owner_ref=owner_ref, rows=rows,
                    total=data['total'], complete=data['complete'], more=more, unverified=unverified,
                    next_offset=end if more else None)


def change(library: Library, args: dict, expected: str,
           *, client: steam_community.Community | None = None) -> dict:
    if set(args) != {'action', 'id', 'item'} or args['action'] not in ('workshop_attach', 'workshop_detach'):
        raise ValueError('Expected an original and its Workshop translation')
    mid, item = args['id'], args['item']
    queue([item])
    mod = next((m for m in library.iter_mods() if m.mod_id == mid), None)
    if mid == item:
        raise ValueError('Invalid Workshop target')
    if mod is None:
        mod = Mod(library.profile.id, mid, library.cache, '', 'unknown')
        if not (publication._directory(library, mod) / 'draft.json').is_file():
            raise ValueError('Missing project and draft')
    attach = args['action'] == 'workshop_attach'
    with ExitStack() as locks:
        if expected:
            folder = library.cache / 'workshop-locks'
            folder.mkdir(parents=True, exist_ok=True)
            try:
                for key in (item, _digest([mod.game, mid, library.source, library.target])):
                    locks.enter_context(FileLock(str(folder / (key + '.lock')), timeout=0))
            except Timeout:
                raise chat_changes.OperationConflict('Workshop item is busy') from None
        draft = publication.load(library, mod)
        plan = dict(args, name=mod.name, game=mod.game, source=library.source, target=library.target,
                    revision=_digest(draft), url=workshop_api.workshop_page_url(item),
                    local_title=draft['pages'][draft['language']]['title'])
        if attach:
            if (draft['id'] or (publication._directory(library, mod) / f'deleted-{item}.json').exists()
                    or _links(library, [item])[item]):
                raise ValueError('Unavailable Workshop binding')
            try:
                info = chat_metadata.inspect(library, item, client=client)
            except PermissionError:
                raise chat_changes.AuthorizationDenied('Workshop owner not verified') from None
            plan.update(title=info['title'], owner_ref=info['owner_ref'], updated=info['updated'],
                        consequence='Связать публикацию с проектом локально. Steam и файлы игры не изменятся.')
        else:
            if draft['id'] != item:
                raise ValueError('Draft binding mismatch')
            plan['consequence'] = 'Убрать только связь с проектом. Публикация, переводы и история сохранятся.'
        if not expected:
            return plan
        chat_changes._check(plan, expected)
        if publication.load(library, mod) != draft:
            raise chat_changes.StalePlan('Publication changed')
        if attach:
            publication.attach(library, mod, item, draft)
        else:
            publication.detach(library, mod, item)
        return dict(state='attached' if attach else 'detached', id=mid, item=item, remote_changed=False)
