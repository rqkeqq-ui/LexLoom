"""Local presentation data for the game chooser and the optional glossary."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from ck3loc.core import db, net, settings
from ck3loc.core.installations import find_installations

from PySide6.QtGui import QGuiApplication, QImageReader
from PySide6.QtCore import Qt

from ck3loc.core.profiles import PROFILES
from ck3loc.core.steam import find_steam_root


def uses_dark(theme: str) -> bool:
    return theme=='dark' or (theme=='system' and QGuiApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark)


def _fetch_banner(url: str) -> bytes:
    with net.client(url, timeout=6) as client, client.stream('GET', url) as response:
        response.raise_for_status()
        data = bytearray()
        for block in response.iter_bytes():
            data.extend(block)
            if len(data) > 4_000_000:
                raise ValueError('Oversized Steam image')
        return bytes(data)


def _banner(app_id: str) -> Path:
    return db.data_dir()/'game-art'/f'{app_id}.jpg'


def cache_banner(game: str, fetch: Callable[[str], bytes] = _fetch_banner) -> str:
    from PySide6.QtCore import QSaveFile, QIODevice
    from PySide6.QtGui import QImage
    app_id = PROFILES[game].app_id
    target = _banner(app_id)
    target.parent.mkdir(parents=True, exist_ok=True)
    import json
    from urllib.parse import urlsplit
    prefix = f'/store_item_assets/steam/apps/{app_id}/'
    try:
        data = fetch(f'https://shared.fastly.steamstatic.com{prefix}header.jpg')
    except (OSError, net.httpx.HTTPError):
        # Newer app pages serve only content-addressed assets.
        details = json.loads(fetch(f'https://store.steampowered.com/api/appdetails?appids={app_id}'))
        url = details[app_id]['data']['header_image']
        parts = urlsplit(url)
        if (parts.scheme!='https' or not (parts.hostname or '').endswith('.steamstatic.com')
                or not parts.path.startswith(prefix) or not parts.path.endswith('/header.jpg')):
            return ''
        data = fetch(url)
    image = QImage.fromData(data, 'JPG')
    if image.width()<300 or image.height()<100 or image.width()*image.height()>16_000_000:
        return ''
    out = QSaveFile(str(target))
    if not out.open(QIODevice.WriteOnly) or out.write(data)!=len(data) or not out.commit():
        return ''
    return target.absolute().as_uri()


def game_tiles(path: str, *, config: dict | None = None) -> list[dict]:
    cfg = settings.load() if config is None else config
    root = find_steam_root(Path(path) if path else None)
    installations = find_installations(root, cfg.get('games_path', ''), cfg.get('game_install_paths'))
    cache = root/'appcache/librarycache' if root else None

    def cover(app_id):
        files = [_banner(app_id)]
        if cache:
            folder = cache/app_id
            for name in ('library_hero.jpg','library_header.jpg','header.jpg','library_600x900.jpg'):
                files.extend((folder/name,cache/f'{app_id}_{name}'))
                if folder.is_dir():
                    files.extend(sorted(folder.glob('*/'+name)))
            if folder.is_dir():
                files.extend(sorted(folder.glob('*.jpg')))
        for file in files:
            if file.is_file():
                size = QImageReader(str(file)).size()
                if size.width()>=300 and size.height()>=100 and size.width()*size.height()<=16_000_000 and not QImageReader(str(file)).read().isNull():
                    return file.absolute().as_uri()
        return ''

    games = []
    for game in PROFILES.values():
        tile = dict(id=game.id, name=game.name, cover=cover(game.app_id), install='', installPath='')
        install = installations.get(game.id)
        if install:
            tile.update(install=install.origin or 'archive',
                        installPath=str(install.roots[0] if install.roots else install.archive))
        games.append(tile)
    return games


def community_summary(result, source: str, target: str) -> dict:
    data = dict(state='invalid' if isinstance(result,Exception) else result.state,
                checked=datetime.now().isoformat(timespec='minutes'),version='',terms=0)
    if data['state'] in ('ready','incompatible') and result.database:
        db = result.database
        data.update(version=db.database_version,terms=sum(
            (term.source_lang,term.target_lang)==(source,target) for term in db.glossaries))
    return data
