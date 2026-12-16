"""Translation identity hints. Only an unambiguous installed match can supply text."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import lru_cache
import re
import unicodedata

from .library import Mod, Snapshot

_MARKERS = {
    'russian': {'ru','rus','рус','ру','русский','русская','русификатор','russian','русификация'},
    'french': {'fr','french','français'}, 'german': {'de','deutsch','german'},
    'spanish': {'es','spanish','español'}, 'english': {'en','english'},
    'polish': {'pl','polish','polski'}, 'korean': {'ko','korean','한국어'},
    'simp_chinese': {'zh','chinese','简体中文'}, 'japanese': {'ja','japanese','日本語'},
}
_COMMON = {'перевод','локализация','localization','localisation','translation','перевода','мода','для'}


@lru_cache(maxsize=4096)
def tokens(name: str) -> tuple[str,...]:
    return tuple(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',name).casefold()))


def language_hint(name: str, target: str) -> bool:
    markers = _MARKERS.get(target,{target})
    if target=='russian':
        markers = markers | {'перевод','локализация'}
    return bool(markers.intersection(tokens(name)))


def related(original: str, candidate: str, target: str) -> tuple[bool,bool]:
    """Return exact base title and weaker family match after removing language words."""
    base, title = tokens(original), tokens(candidate)
    markers = _MARKERS.get(target,set())
    if not base or not (markers.intersection(title) or _COMMON.intersection(title)):
        return False,False
    remove = (markers | _COMMON) - set(base)
    stripped = tuple(t for t in title if t not in remove)
    if not stripped or stripped==title:
        return False,False
    exact = base==stripped
    # An expansion and its compatibility addon often share a whole title segment.
    # Require explicit dependency evidence for such partial matches.
    if not exact and any(re.search(r'\s[-–—]\s|[–—:]', s) for s in (original, candidate)):
        return False, False
    small, large = sorted((base,stripped),key=len)
    family = (len(small)>=2 or len(small[0])>=5) and any(
        large[i:i+len(small)]==small for i in range(len(large)-len(small)+1))
    return exact,exact or family


def dependency(mod: Mod, deps: tuple[str,...]) -> bool:
    return any(d.strip()==mod.mod_id or tokens(d)==tokens(mod.name) for d in deps)


def automatic(mod: Mod, snapshot: Snapshot, mods: Iterable[Mod],
              resolve: Callable[[str], Snapshot | None], cfg: dict, *, workshop=()) -> str:
    if not cfg['provider_detect'] or not snapshot.complete or not snapshot.rows or snapshot.patch:
        return ''
    evidence = {row['mod_id']:row for row in workshop} if mod.source == 'workshop' else {}
    matches = []
    for peer in mods:
        if peer.game!=mod.game or peer.mod_id==mod.mod_id:
            continue
        direct = dependency(mod,peer.dependencies)
        remote = evidence.get(peer.mod_id, {}) if peer.source == 'workshop' else {}
        if remote.get('conflict'):
            continue
        if not direct and (peer.dependencies or not (
                remote.get('dependency') or related(mod.name,peer.name,snapshot.target)[0])):
            continue
        patch = resolve(peer.mod_id)
        if not patch or not patch.patch or (patch.game,patch.source,patch.target)!=(
                snapshot.game,snapshot.source,snapshot.target):
            continue
        covered = sum(row.key in patch.target_keys for row in snapshot.rows)
        if covered and (direct or (covered>=cfg['provider_min_keys'] and
                                   covered/len(snapshot.rows)>=cfg['provider_min_ratio'])):
            matches.append(peer.mod_id)
            if len(matches)>1:
                return ''
    return matches[0] if matches else ''
