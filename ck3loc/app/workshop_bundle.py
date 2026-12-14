"""Finish only the attachments covered by a confirmed SteamCMD submission."""
from __future__ import annotations

from contextlib import closing, nullcontext
from hashlib import sha256
from pathlib import Path

from filelock import FileLock
import httpx

from ck3loc.infra import steam_community, workshop_metadata
from ck3loc.infra.steam_ugc_native import same_revision
from . import chat_gallery, chat_metadata, publication
from .library import Library
from .workshop_direct import queue


def complete(library: Library, original: str, item: str, *, owner: str, title: str,
             versions: list[str], require_original: bool, cover: publication.CoverFiles | bytes | None,
             visibility: int, database: str = '', after_update: int | None = None) -> dict:
    """Never create or retransmit an item. Keep the receipt even on readback failure."""
    missing = ['owner']
    if not owner or len(owner) != 17 or not owner.isdecimal() or library.profile.id != 'ck3':
        return dict(state='unconfirmed', missing=missing)
    try:
        queue([item])
        folder = Path(library.cache) / 'workshop-locks'
        folder.mkdir(parents=True, exist_ok=True)
        client = steam_community.restore()
        connection = (closing(client) if client is not None
                      else nullcontext(workshop_metadata.NativeOwner(owner)))
        with connection as account, FileLock(str(folder / (item + '.lock')), timeout=0):
            app = str(library.profile.app_id)
            if account.owner != owner:
                return dict(state='unconfirmed', missing=missing)
            info = workshop_metadata.inspect(account, app, item)
            if (info['owner'], info['app'], info['item'], info['title']) != (owner, app, item, title):
                return dict(state='unconfirmed', missing=missing)
            if after_update is not None and not 0 < after_update < info.get('updated', 0):
                return dict(state='unconfirmed', missing=missing)
            if info['visibility'] != visibility:
                return dict(state='partial', missing=['visibility'])
            args = dict(action='workshop_metadata', id=original, item=item, versions=list(versions),
                        require_original=require_original)
            missing = ['database', 'original', 'tags']
            gallery = isinstance(cover, publication.CoverFiles)
            if gallery:
                missing.append('gallery')
            chat_metadata._validate_project(library, args)
            plan = chat_metadata._plan(library, args, info)
            if database and database != plan['database']:
                return dict(state='unconfirmed', missing=missing)
            result = chat_metadata._apply(account, plan, info)
            if result['state'] == 'unconfirmed':
                return dict(state='unconfirmed', missing=missing)
            missing = list(result['missing'])
            if gallery:
                missing.append('gallery')
                now = workshop_metadata.inspect(account, app, item)
                fields = ('owner_ref', 'app', 'item', 'title', 'tags', 'children', 'visibility', 'gallery')
                if not same_revision(result, chat_metadata._public(now), fields):
                    return dict(state='unconfirmed', missing=missing)
                image = chat_gallery.change(
                    library, account, dict(action='workshop_gallery', item=item, id=original), '', now,
                    published_digest=sha256(cover.gallery).hexdigest())
                if image['state'] != 'confirmed':
                    return dict(state='unconfirmed', missing=missing)
                missing.remove('gallery')
            return dict(state='partial' if missing else 'confirmed', missing=missing)
    except (OSError, ValueError, KeyError, TypeError, httpx.HTTPError):
        return dict(state='unconfirmed', missing=missing)
