"""Two independent client decisions for one CK3 Workshop submission."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
from pathlib import Path
import time

from ck3loc.core import settings
from ck3loc.infra import steam_setup
from . import chat_changes, publication, workshop, workshop_requests as requests
from .library import Library, inside
from .operations import _digest
from .projects import project_view
from .steam_session import LostUpdateReceipt, Session


def _account() -> str:
    cfg = settings.load()
    account = cfg.get('steam_user')
    if (cfg.get('steam_remember') is not True or cfg.get('steam_reconnect') is not True
            or not isinstance(account, str) or not account):
        raise chat_changes.AuthorizationDenied('SteamCMD reconnect unavailable')
    return account


@contextmanager
def _connected(account: str):
    """Reuse only an explicitly remembered login. Never obtain a secret over MCP."""
    from ck3loc.infra.steam_terminal import Terminal

    def needs_input(_stage):
        raise chat_changes.AuthorizationDenied('Steam sign-in required')

    session = Session(steam_setup.directory() / 'steamcmd.exe', account)
    steam_setup.verify(session.exe)
    try:
        terminal = Terminal(session.exe, ['+login', session.account])
        if not session.authenticate(terminal, needs_input) or not session.steam_id:
            raise chat_changes.AuthorizationDenied('Steam account not verified')
        yield session
    finally:
        session.close()


def _cover(draft: dict) -> bytes | publication.CoverFiles:
    if not draft.get('package'):
        raise ValueError('Prepare a local cover first')
    root = Path(draft['package'])
    path = root / 'thumbnail.png'
    if (not path.is_file() or not inside(path, root) or path.resolve() != path.absolute()
            or path.stat().st_size > 16_000_000):
        raise ValueError('Missing or unsafe thumbnail')
    data = path.read_bytes()
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Expected PNG')
    files = [root / 'workshop' / name for name in ('thumbnail.jpg', 'gallery.jpg')]
    if not any(path.exists() for path in files):
        return data
    images = []
    for path in files:
        if (not path.is_file() or not inside(path, root) or path.resolve() != path.absolute()
                or path.stat().st_size >= 1_000_000):
            raise ValueError('Missing or unsafe Workshop image')
        raw = path.read_bytes()
        if not raw.startswith(b'\xff\xd8') or not raw.endswith(b'\xff\xd9'):
            raise ValueError('Invalid Workshop JPEG')
        images.append(raw)
    return publication.CoverFiles(data, *images)


def _verify_owner(session: Session, item: str, app: str) -> int:
    try:
        updated = workshop.verify_owner(session, _account(), session.steam_id, app, item)
    except PermissionError:
        raise chat_changes.AuthorizationDenied('Steam item owner not verified') from None
    if session.account != _account() or not session.authenticated or not session.steam_id:
        raise chat_changes.AuthorizationDenied('Steam session changed')
    return updated


def change(library: Library, args: dict, expected: str, *, delegation=None) -> dict:
    send = args['action'] == 'workshop_send'
    if set(args) != ({'request_id', 'action', 'action_id'} if send else {'request_id', 'action'}):
        raise ValueError('Invalid Workshop decision')
    key = args['request_id']
    summary = requests.status(library, key)
    mod = next((mod for mod in library.iter_mods() if mod.mod_id == summary['id']), None)
    if not mod or summary['state'] != 'pending':
        raise ValueError('Workshop request unavailable')
    view = project_view(mod.mod_id, library.read(mod.path))
    plan = requests.review(library, key, mod, view)
    account = _account()
    draft = publication.load(library, mod)
    cover = _cover(draft) if plan['includeCover'] else None
    language, item = plan['language'], plan['item']
    page = plan['pages'][language]
    details = dict(game=library.profile.id, app=str(library.profile.app_id),
                   request_id=key, id=mod.mod_id, item=item, visibility=plan['visibility'],
                   account_ref=_digest(account)[:16], source=library.source, target=library.target,
                   language=language, title=page['title'], owned=plan['owned'],
                   include_cover=bool(cover), cover_sha256=hashlib.sha256(
                       cover.png if isinstance(cover, publication.CoverFiles) else cover).hexdigest() if cover else '',
                   require_original=plan['requireOriginal'], versions=plan.get('versions', []),
                   revision=plan['fingerprint'],
                   metadata=workshop.metadata_plan(mod.mod_id, plan['requireOriginal'], plan.get('versions', [])),
                   gallery=isinstance(cover, publication.CoverFiles),
                   description=publication.credited(page['text'], language),
                   rows=[dict(key=k, target=v) for k, v in publication.owned(view)])
    if isinstance(cover, publication.CoverFiles):
        details.update(thumbnail_sha256=hashlib.sha256(cover.thumbnail).hexdigest(),
                       gallery_sha256=hashlib.sha256(cover.gallery).hexdigest())
    rights = dict(action='workshop_rights',
                  decision='Подтверждаю права на эти материалы. Отправки в Steam пока не будет.',
                  **details)
    if not send:
        if not expected:
            return rights
        chat_changes._check(rights, expected)
        return dict(request_id=key, rights=True)

    if delegation is None:
        prior = chat_changes.status(library, args['action_id'])
        if (prior['args'] != dict(action='workshop_rights', request_id=key)
                or prior['state'] != 'completed' or prior['expires'] <= time.time()):
            raise chat_changes.AuthorizationDenied('Separate rights confirmation required')
        chat_changes._check(rights, prior['fingerprint'])
        expires = prior['expires']
    else:
        delegation.check_publication(library, details)
        expires = delegation.policy['expires']
    decision = ('Обновить публикацию и видимость в Steam Workshop?' if item
                else 'Создать публикацию в Steam Workshop с указанной видимостью?')
    decision += ' Автоматически применить Translation, выбранные версии и необходимые предметы.'
    if details['gallery']:
        decision += ' Загрузить миниатюру и иллюстрацию 1600 × 900.'
    proposal = dict(action='workshop_send', action_id=args['action_id'], decision=decision, **details)
    if not expected:
        return proposal
    chat_changes._check(proposal, expected)
    with _connected(account) as session:
        previous = _verify_owner(session, item, details['app'])
        from . import workshop_bundle
        bundle_args = dict(owner=session.steam_id, title=page['title'], versions=details['versions'],
                           require_original=plan['requireOriginal'], cover=cover,
                           visibility=requests.VISIBILITY[plan['visibility']], database=details['metadata']['database'])
        if delegation is not None:
            delegation.check_publication(library, details, owner=session.steam_id)
        if expires <= time.time():
            raise chat_changes.AuthorizationDenied('Rights confirmation expired')
        requests.claim(library, plan, mod, view)
        receipt = ''
        try:
            result = workshop.upload(
                library, mod, view, plan['pages'], language, item, cover,
                executable=str(session.exe), account=account, confirmed=True,
                transport=session.publish, visibility=requests.VISIBILITY[plan['visibility']],
                require_original=plan['requireOriginal'], versions=details['versions'], request_id=key,
                submit_owner=session.steam_id)
            receipt = result['id']
        except LostUpdateReceipt:
            if item and previous and session.authenticated and session.steam_id == bundle_args['owner']:
                bundle = workshop_bundle.complete(library, mod.mod_id, item, after_update=previous, **bundle_args)
                requests.record_bundle(library, key, item, bundle)
            raise OSError('Check workshop_status') from None
        except (ValueError, OSError):
            # Preserve an unknown external effect. No automatic replay.
            if requests.status(library, key)['state'] != 'sending':
                raise
            raise OSError('Check workshop_status') from None
        finally:
            requests.finish(library, plan, receipt)
        bundle = (dict(state='unconfirmed', missing=['owner']) if result.get('saveFailed') else
                  workshop_bundle.complete(library, mod.mod_id, receipt, **bundle_args))
        requests.record_bundle(library, key, receipt, bundle)
        requests.observe_publication(library, key, receipt, session.steam_id)
    return dict(requests.status(library, key), save_failed=bool(result.get('saveFailed')))


def reconcile(library: Library, args: dict, expected: str) -> dict:
    """Confirm an allocated creation ID. A listing cannot prove the contents of an update."""
    from ck3loc.core.workshop_api import fetch_details

    if set(args) != {'action', 'request_id'}:
        raise ValueError('Provide only the original Workshop request')
    key = args['request_id']
    plan, state, receipt = requests._read(library, key)
    if state != 'unconfirmed' or plan['item'] or not receipt or not plan.get('owner'):
        raise ValueError('No unconfirmed creation with an assigned ID')
    mod = next((m for m in library.iter_mods() if m.mod_id == plan['id']), None)
    if not mod:
        raise ValueError('Original mod unavailable')
    account = _account()
    review = dict(args, game=library.profile.id, id=mod.mod_id, assigned_id=receipt,
                  account_ref=_digest(account)[:16], title=plan['pages'][plan['language']]['title'],
                  decision='Сверить присвоенный ID и обновить только локальную квитанцию без повторной отправки.',
                  revision=_digest(plan))
    if not expected:
        return review
    chat_changes._check(review, expected)
    with _connected(account) as session:
        _verify_owner(session, '', str(library.profile.app_id))
        owner = session.steam_id
        if _digest(owner) != plan['owner']:
            raise chat_changes.AuthorizationDenied('Steam account changed')
        from .steam_session import owner_details
        info = owner_details(owner, receipt, fetch_details([receipt], timeout=6).get(receipt))
        if info and info.item_id == receipt:
            _verify_owner(session, '', str(library.profile.app_id))
            if owner != session.steam_id:
                raise chat_changes.AuthorizationDenied('Steam account changed')
            requests.reconcile_creation(library, mod, info, owner, key=key)
    return requests.status(library, key)

