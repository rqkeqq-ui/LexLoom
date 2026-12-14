"""Find installed game data without launching a game or requiring Steam."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .profiles import PROFILES, GameProfile
from .steam import steam_libraries


_BINARIES = {
    'ck3': 'binaries/ck3',
    'hoi4': 'hoi4',
    'stellaris': 'stellaris',
    'vic3': 'binaries/victoria3',
    'imperator': 'binaries/imperator',
    'eu5': 'binaries/eu5',
    'eu4': 'eu4',
}
_ARCHIVE_SIGNATURES = {
    '.rar': b'Rar!\x1a\x07',
    '.zip': b'PK\x03\x04',
    '.7z': b"7z\xbc\xaf'\x1c",
}


@dataclass(frozen=True, slots=True)
class Installation:
    roots: tuple[Path, ...] = ()
    origin: str = ''
    archive: Path | None = None


def _directory(value: object) -> Path | None:
    if not isinstance(value, str) or not value.strip() or '\0' in value:
        return None
    try:
        path = Path(value.strip()).expanduser()
        return path.resolve() if path.is_absolute() and path.is_dir() else None
    except (OSError, RuntimeError):
        return None


def _children(path: Path) -> list[Path]:
    try:
        return sorted(path.iterdir(), key=lambda item: item.name.casefold())
    except OSError:
        return []


def _data_root(candidate: Path, game: GameProfile) -> Path | None:
    try:
        nested = game.install.endswith('/game')
        root = candidate.parent if nested and candidate.name.casefold() == 'game' else candidate
        data = root / 'game' if nested else root
        binary = root / _BINARIES[game.id]
        if ((binary.with_suffix('.exe').is_file() or binary.is_file())
                and any((data / part).is_dir() for part in game.roots)):
            return data.resolve()
    except (OSError, RuntimeError):
        pass
    return None


def _archive(candidates: list[Path], game: GameProfile) -> Path | None:
    names = {game.name.casefold(), game.install.split('/')[0].casefold()}
    for path in candidates:
        signature = _ARCHIVE_SIGNATURES.get(path.suffix.casefold())
        if not signature or path.stem.casefold() not in names:
            continue
        try:
            if path.is_file():
                with path.open('rb') as stream:
                    if stream.read(len(signature)) == signature:
                        return path
        except OSError:
            continue
    return None


def find_installations(steam_root: Path | None, games_path: str = '',
                       game_paths: dict[str, str] | None = None) -> dict[str, Installation]:
    """Prefer a selected game folder, then a shared folder, then Steam."""
    shared = _directory(games_path)
    entries = _children(shared) if shared else []
    folders = [p for p in entries if p.is_dir()]
    candidates = [shared, *folders] if shared else []
    libraries = steam_libraries(steam_root) if steam_root else []
    overrides = game_paths if isinstance(game_paths, dict) else {}
    found = {}
    for game in PROFILES.values():
        custom = _directory(overrides.get(game.id))
        local = next((data for p in ([custom, *candidates] if custom else candidates)
                      if (data := _data_root(p, game))), None)
        if local:
            found[game.id] = Installation((local,), 'local')
            continue
        roots = tuple(dict.fromkeys(
            path.resolve() for library in libraries
            if (path := library / 'steamapps/common' / game.install).is_dir()))
        if roots:
            found[game.id] = Installation(roots, 'steam')
            continue
        # Inspect only the shared folder and game-named children, never unpack anything.
        archive_entries = entries.copy()
        name = game.name.casefold()
        for folder in folders:
            if folder.name.casefold() == name or folder.name.casefold().startswith(name + ' ('):
                archive_entries.extend(_children(folder))
        if custom:
            archive_entries.extend(_children(custom))
        if (archive := _archive(archive_entries, game)):
            found[game.id] = Installation(archive=archive)
    return found
