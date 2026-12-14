"""Review local publication copy and build a bounded package without SteamCMD."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from filelock import FileLock

from . import chat_changes, publication, workshop_requests
from .library import Library, Mod, inside
from .operations import _digest
from .projects import project_view


def _render(library: Library, mod: Mod) -> publication.CoverFiles:
    data = dict(game=mod.game, id=mod.mod_id, path=str(mod.path), source=mod.source,
                picture=mod.picture, launcher=str(mod.launcher_picture or ''),
                cache=str(library.cache), target=library.target)
    try:
        worker = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'ck3loc.infra.cover_worker'],
                                cwd=Path(__file__).resolve().parents[2], input=json.dumps(data),
                                capture_output=True, timeout=30, encoding='utf-8',
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise OSError('Cover rendering timed out') from None
    if worker.returncode:
        raise ValueError('No usable cover for the selected mod')
    return publication.CoverFiles(*(base64.b64decode(blob, validate=True)
                                    for blob in json.loads(worker.stdout)))


def _paths(library: Library, mod: Mod) -> set[str]:
    return {library.profile.metadata, 'thumbnail.png', 'workshop/thumbnail.jpg',
            'workshop/gallery.jpg', 'workshop/versions.json',
            f'{library.profile.roots[0]}/replace/{library.target}/zz_lexloom_{mod.mod_id}_l_{library.target}.yml',
            *(f'workshop/{code}.txt' for code in publication.LANGUAGES)}


def _safe_file(folder: Path, name: str) -> Path:
    path = folder / name
    if path.resolve() != path.absolute() or not inside(path, folder):
        raise ValueError('Unsafe publication path')
    return path


def describe(library: Library, mod: Mod, draft: dict) -> dict:
    result = dict(draft_revision=_digest(draft), pages=draft['pages'], include_cover=draft['includeCover'],
                  package_id='', files=[])
    if draft.get('package'):
        folder = Path(draft['package'])
        for name in sorted(_paths(library, mod)):
            path = _safe_file(folder, name)
            if path.is_file():
                with path.open('rb') as stream:
                    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                result['files'].append(dict(file=name, size=path.stat().st_size, sha256=digest))
        result['package_id'] = _digest([mod.game, mod.mod_id, folder.name, result['files']])
    return result


def _mod(library: Library, mid: str) -> Mod:
    mod = next((m for m in library.iter_mods() if m.mod_id == mid), None)
    if not mod or mod.game != 'ck3':
        raise ValueError('Select an installed CK3 mod')
    return mod


def read(library: Library, args: dict) -> dict:
    mod = _mod(library, args['id'])
    draft = publication.load(library, mod)
    info = describe(library, mod, draft)
    if info['package_id'] != args['package_id']:
        raise chat_changes.StalePlan('Publication package has changed')
    entry = next((f for f in info['files'] if f['file'] == args['file']), None)
    if not entry:
        raise ValueError('File not in the current package')
    offset, limit = args.get('offset', 0), args.get('limit', 65536)
    path = _safe_file(Path(draft['package']), entry['file'])
    with path.open('rb') as stream:
        stream.seek(offset)
        chunk = stream.read(limit)
    return dict(entry, offset=offset, more=offset + len(chunk) < entry['size'],
                data=base64.b64encode(chunk).decode('ascii'), encoding='base64')


def change(library: Library, args: dict, expected: str) -> dict:
    edit = args['action'] == 'publication_edit'
    fields = {'action', 'id', 'revision'}
    if edit:
        fields.update(('language', 'title', 'description'))
        if set(args) != fields or args['language'] not in publication.LANGUAGES:
            raise ValueError('Invalid draft page')
    elif args.keys() - {'include_cover', 'require_original', 'versions'} != fields:
        raise ValueError('Invalid package options')
    mod = _mod(library, args['id'])
    draft = publication.load(library, mod)
    if _digest(draft) != args['revision']:
        raise chat_changes.StalePlan('Draft changed')
    pages = draft['pages']
    plan = dict(args, game=mod.game, target=library.target, source=library.source, name=mod.name,
                item=draft['id'], steam_upload=False, path=str(mod.path))
    if edit:
        language = args['language']
        plan['before'] = pages.get(language)
        pages[language] = dict(title=args['title'], text=args['description'], cursor=0)
        plan['rendered'] = publication.credited(args['description'], language)
    else:
        language = draft['language']
        view = project_view(mod.mod_id, library.read(mod.path))
        rows = publication.owned(view)
        if not rows or not view.snapshot.complete or view.snapshot.patch:
            raise ValueError('No publishable translations')
        cover = _render(library, mod) if args.get('include_cover', draft['includeCover']) else None
        plan.update(pages=pages, language=language, owned=len(rows), revision_source=view.snapshot.revision,
                    rows=[dict(key=k, target=v) for k, v in rows],
                    include_cover=bool(cover), require_original=args.get('require_original', draft.get('requireOriginal', True)),
                    versions=workshop_requests._versions(library.profile.app_id,
                                                        args, draft))
        if cover:
            plan['images'] = [dict(role=role, sha256=hashlib.sha256(blob).hexdigest(), size=len(blob))
                              for role, blob in [('thumbnail', cover.thumbnail), ('gallery', cover.gallery)]]
    if not expected:
        return plan
    chat_changes._check(plan, expected)
    root = publication._directory(library, mod)
    root.mkdir(exist_ok=True, parents=True)
    with FileLock(str(root / 'package.lock'), timeout=2):
        if _digest(publication.load(library, mod)) != args['revision']:
            raise chat_changes.StalePlan('Draft changed')
        if edit:
            saved = publication.save(library, mod, pages, language, draft['id'],
                                     include_cover=draft['includeCover'], require_original=draft.get('requireOriginal', True),
                                     versions=draft.get('versions', []))
            return dict(id=mod.mod_id, language=language, draft_revision=_digest(saved))
        package = publication.prepare(library, mod, view, pages, language, draft['id'], cover,
                                      include_cover=bool(cover), require_original=plan['require_original'],
                                      versions=plan['versions'])
        saved = publication.load(library, mod)
        return dict(id=mod.mod_id, package=str(package), steam_upload=False, **describe(library, mod, saved))
