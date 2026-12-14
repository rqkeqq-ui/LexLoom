"""Correlate SteamCMD's successful item, preview path and app without a public lookup."""
from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path
import re

_START = re.compile(r'Upload starting for workshop item ([1-9]\d*) by AppID (\d+)$')
_PREVIEW = 'Uploaded new workshop preview file '


def receipts(directory: Path, app_id: str = '1158310') -> dict[Path, tuple[str, int]]:
    try:
        with (directory/'logs/workshop_log.txt').open('rb') as stream:
            stream.seek(max(0,stream.seek(0,2)-2_000_000))
            lines = stream.read().decode('utf8','replace').splitlines()
    except OSError:
        return {}
    result = {}
    item = path = None
    for line in lines:
        if f'[AppID {app_id}] ' not in line:
            continue
        message = line.split(f'[AppID {app_id}] ',1)[1]
        if start := _START.fullmatch(message):
            item = start[1] if start[2]==str(app_id) else None
            path = None
        elif item and message.startswith(_PREVIEW):
            preview = Path(message[len(_PREVIEW):])
            if preview.parent.name=='content' and preview.name in ('thumbnail.png','thumbnail.jpg'):
                path = preview.parent.parent
        elif message.startswith('Upload finished'):
            if item and path and message==f'Upload finished for workshop item {item} : OK':
                try:
                    stamp = int(datetime.strptime(line[1:20],'%Y-%m-%d %H:%M:%S').timestamp())
                except ValueError:
                    stamp = 0
                result[path] = (item,stamp)
            item = path = None
    return result


def staging_prefix(root: Path) -> str:
    # Bind an out-of-tree ASCII handoff to one project and language pair.
    return 'lexloom-' + hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:24] + '-'


def recover(root: Path, app_id: str) -> tuple[str,int]:
    from ck3loc.infra import steam_setup
    import tempfile
    directory = steam_setup.directory()
    prefix = staging_prefix(root)
    matches = [pair for path, pair in receipts(directory, app_id).items()
               if (path.parent == root and path.name.startswith('steam-'))
               or (path.parent in (directory, Path(tempfile.gettempdir())) and path.name.startswith(prefix))]
    if len({item for item,_ in matches})!=1:
        return '',0
    return max(matches)
