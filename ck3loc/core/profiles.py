"""Read-only format profiles. Paths are candidates, not version support claims."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True, slots=True)
class GameProfile:
    id: str
    name: str
    app_id: str
    roots: tuple[str, ...]
    install: str
    documents: str
    metadata: str = "descriptor.mod"


_Z = ("localization",)
_S = ("localisation",)
_JSON = ".metadata/metadata.json"
_GAMES = (
    GameProfile("ck3", "Crusader Kings III", "1158310", _Z,
                "Crusader Kings III/game", "Crusader Kings III"),
    GameProfile("hoi4", "Hearts of Iron IV", "394360", _S,
                "Hearts of Iron IV", "Hearts of Iron IV"),
    GameProfile("stellaris", "Stellaris", "281990", _S, "Stellaris", "Stellaris"),
    GameProfile("vic3", "Victoria 3", "529340", _Z, "Victoria 3/game", "Victoria 3", _JSON),
    GameProfile("imperator", "Imperator: Rome", "859580", _Z, "ImperatorRome/game", "Imperator"),
    GameProfile("eu5", "Europa Universalis V", "3450310",
                ("main_menu/localization", "in_game/localization", "loading_screen/localization"),
                "Europa Universalis V/game", "Europa Universalis V", _JSON),
    GameProfile("eu4", "Europa Universalis IV", "236850", _S,
                "Europa Universalis IV", "Europa Universalis IV"),
)
PROFILES = MappingProxyType({game.id: game for game in _GAMES})


def profile(game: str) -> GameProfile:
    if game not in PROFILES:
        raise ValueError(f"Unknown game: {game}")
    return PROFILES[game]
