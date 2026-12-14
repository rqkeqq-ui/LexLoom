"""An owner decision targets one immutable widescreen image and one Workshop item."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx

from ck3loc.infra import steam_ugc, workshop_gallery, workshop_metadata
from ck3loc.infra.steam_ugc_native import same_revision
from . import chat_changes, publication
from .chat_publication import _safe_file
from .library import Library
from .operations import _digest


def _image(library: Library, args: dict) -> tuple[bytes, str, Path]:
    if library.profile.id != 'ck3' or set(args) != {'action', 'id', 'item'}:
        raise ValueError('Invalid Workshop gallery request')
    mod = next((m for m in library.iter_mods() if m.mod_id == args['id'] and m.source == 'workshop'), None)
    if not mod or mod.mod_id == args['item']:
        raise ValueError('Missing Workshop original')
    draft = publication.load(library, mod)
    if not draft.get('package') or not draft.get('includeCover') or draft['id'] != args['item']:
        raise ValueError('Build an illustrated package for this item first')
    package = Path(draft['package'])
    path = _safe_file(package, 'workshop/gallery.jpg')
    with path.open('rb') as stream:
        image = stream.read(2097153)
    if len(image) > 2097152 or not image.startswith(b'\xff\xd8') or not image.endswith(b'\xff\xd9'):
        raise ValueError('Invalid gallery JPEG')
    # Read the JPEG frame header without importing Qt in the server.
    offset = 2
    while offset + 9 < len(image) and image[offset] == 255:
        marker = image[offset + 1]
        size = int.from_bytes(image[offset+2:offset+4], 'big')
        if size < 2 or offset + 2 + size > len(image):
            break
        if marker in (0xc0, 0xc1, 0xc2):
            if image[offset+5:offset+9] == b'\x03\x84\x06\x40':
                return image, _digest(draft), path
            break
        offset += size + 2
    raise ValueError('Expected a 1600 × 900 Workshop image')


def _readback(account, before: dict) -> dict:
    now = workshop_metadata.inspect(account, before['app'], before['item'])
    if not same_revision(before, now, ('owner', 'app', 'item', 'title', 'tags', 'children', 'visibility')):
        raise ValueError('Workshop item changed')
    return now


def change(library: Library, account, args: dict, expected: str, info: dict, *,
           published_digest: str = '') -> dict:
    image, revision, path = _image(library, args)
    digest = hashlib.sha256(image).hexdigest()
    if published_digest and digest != published_digest:
        raise chat_changes.StalePlan('Gallery image differs from approved submission')
    item = info['item']
    owner_ref = _digest(info['owner'])[:16]
    folder = library.cache / 'workshop-locks'
    log = _safe_file(folder, f'{owner_ref}-{item}-gallery.json')
    history = json.loads(log.read_text('utf8')) if log.exists() else {}
    names = info['gallery_hashes']
    old = history.get('managed')
    if not old or names.get(old) != history.get('sha256') or names.get(old) == digest:
        old = None
    existing = [pid for pid, sha in names.items() if sha == digest]
    pending = history.get('pending')
    if len(existing) > 1 or (pending and pending != digest):
        raise chat_changes.OperationConflict('Reconcile previous Workshop image first')
    plan = dict(args, app=info['app'], game=library.profile.id, title=info['title'], owner_ref=owner_ref,
                sha256=digest, size=len(image), file='workshop/gallery.jpg', width=1600, height=900,
                before=info['gallery'], replace_preview=old, existing=existing, pending=bool(pending),
                revision=_digest([revision, history, {k: v for k, v in info.items() if k != 'statistics'}]),
                consequence='Загрузить иллюстрацию 1600 × 900 в галерею Workshop.' if not old else
                            'Заменить иллюстрацию LexLoom в галерее Workshop после проверки новой.')
    native = info.get('transport') == 'steamworks'
    upload = not existing and not pending
    form = workshop_gallery.prepare(account, info) if upload and not native else None
    if not expected and not published_digest:
        return plan
    if expected:
        chat_changes._check(plan, expected)
    if _image(library, args) != (image, revision, path):
        raise chat_changes.StalePlan('Gallery package changed')
    unknown = dict(item=item, state='unconfirmed', missing=None)
    now = info
    try:
        if upload:
            if account.owner != info['owner']:
                raise PermissionError('Workshop owner changed')
            publication._atomic_json(log, dict(history, pending=digest))
            try:
                if native:
                    steam_ugc.put_gallery(info, path, digest, old)
                else:
                    workshop_gallery.submit(account, info, form, 'lexloom-' + digest + '.jpg', image)
            except (OSError, httpx.HTTPError):
                pass
            now = _readback(account, info)
            existing = [pid for pid, sha in now['gallery_hashes'].items() if sha == digest]
            previous = [pid for pid in info['gallery'] if not native or pid != old]
            if (now.get('transport') != info.get('transport')
                    or [pid for pid in now['gallery'] if pid not in existing] != previous):
                return unknown
        if len(existing) != 1:
            return unknown
        pid = existing[0]
        if old and not native:
            try:
                workshop_gallery.remove(account, now, old)
            except (OSError, httpx.HTTPError):
                pass
            expected_order = [v for v in now['gallery'] if v != old]
            now = _readback(account, now)
            if now['gallery'] != expected_order or now['gallery_hashes'].get(pid) != digest:
                return unknown
        if upload or pending or old:
            publication._atomic_json(log, dict(managed=pid, sha256=digest))
        return dict(state='confirmed', item=item, gallery=now['gallery'], preview_id=pid,
                    sha256=digest, missing=[])
    except (OSError, ValueError, httpx.HTTPError):
        return unknown
