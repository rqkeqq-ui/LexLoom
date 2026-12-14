"""Translation patch rules for Victoria 3, EU5 and Imperator."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

JSON_GAMES = {'vic3': 'victoria3', 'eu5': 'eu5'}
_SLOTS = frozenset('english french german spanish japanese korean polish braz_por russian simp_chinese turkish'.split())
LANGUAGES = {
    'imperator': frozenset('english french german russian simp_chinese spanish'.split()),
    'vic3': _SLOTS,
    'eu5': _SLOTS,
}


def patch_metadata(game: str, original: Path, root: Path, target: str) -> bytes:
    """Keep the original mod identity distinct from Steam and from our patch."""
    game_id = JSON_GAMES[game]
    if game == 'vic3' and not root.as_posix().isascii():
        raise ValueError('Укажите для патча Victoria 3 каталог с путём в ASCII')
    source = original / '.metadata/metadata.json'
    if source.resolve() != source or not source.is_file():
        raise ValueError('Не найден безопасный файл .metadata/metadata.json исходного мода')
    meta = json.loads(source.read_text(encoding='utf-8-sig'))
    if not isinstance(meta, dict) or meta.get('game_id', game_id) != game_id:
        raise ValueError('Проверьте game_id в .metadata/metadata.json оригинала')
    name, dependency = meta.get('name'), meta.get('id')
    if not all(isinstance(s, str) and s.strip() and s.isprintable() for s in (name, dependency)):
        raise ValueError('Проверьте name и id в .metadata/metadata.json оригинала')
    # A stable ID follows the project, even if its display name changes.
    patch_id = f'lexloom.{game}.' + hashlib.sha256(root.name.encode()).hexdigest()[:32]
    if dependency == patch_id:
        raise ValueError('Циклическая зависимость в .metadata/metadata.json')
    types = ('dependency', 'load_after') if game == 'vic3' else ('dependency',)
    relations = [dict(rel_type=kind, id=dependency, display_name=name, resource_type='mod', version='*')
                 for kind in types]
    patch = dict(name=f'[LexLoom {target}] {name}', id=patch_id, game_id=game_id,
                 version='1.0.0', short_description=f'{name} ({target})', tags=['Translation'],
                 relationships=relations, game_custom_data=dict(multiplayer_synchronized=True))
    return json.dumps(patch, ensure_ascii=False, indent=2).encode()
