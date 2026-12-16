"""One interrupted desktop Workshop search per game, language pair and playset."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from .collection import _cache, _key
from .library import Library


def queue_path(library: Library, playset: str) -> Path:
    scope = json.dumps([library.source, library.target, playset]).encode()
    return _cache(library).with_name('patch-queue-' + hashlib.sha256(scope).hexdigest() + '.json')


def save(library: Library, playset: str, mods: dict, pending: list[str], *,
         total: int, failed: int, paused: bool, progress: dict) -> None:
    path = queue_path(library, playset)
    if not pending:
        path.unlink(missing_ok=True)
        return
    data = dict(pending=[[mid, _key(library,mods[mid])] for mid in pending if mid in mods],
                total=total, failed=failed, paused=paused, progress=progress)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.' + uuid4().hex + '.tmp')
    try:
        temp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def load(library: Library, playset: str, mods: dict, rows: list[dict]) -> dict | None:
    path = queue_path(library, playset)
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        allowed = {r['id'] for r in rows if r['search_url']}
        pending = data['pending']
        total, failed = data['total'], data['failed']
        if not (isinstance(total,int) and isinstance(failed,int) and
                0 <= failed <= total-len(pending) and isinstance(data['paused'],bool)):
            return None
        ids = []
        for mid, digest in pending:
            if (mid not in allowed or mods[mid].source != 'workshop' or
                    digest != _key(library,mods[mid])):
                continue
            ids.append(mid)
        if not ids or len(set(ids)) != len(ids):
            return None
        return dict(ids=ids, total=total-len(pending)+len(ids), failed=failed,
                    paused=data['paused'], bulk=total>1,
                    progress=data['progress'] if ids[0]==pending[0][0] else {})
    except (OSError,ValueError,TypeError,KeyError,IndexError,RecursionError):
        return None
