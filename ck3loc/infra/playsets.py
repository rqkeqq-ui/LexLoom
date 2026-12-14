"""Read the supported launcher layout in a single read-only SQLite transaction."""
from __future__ import annotations

from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3

from ck3loc.core import settings
from ck3loc.core.mod_library import documents_dir, path_key
from ck3loc.core.profiles import profile


def launcher_path(game: str) -> Path | None:
    selected = profile(game)
    explicit = (settings.get('launchers') or {}).get(game)
    if explicit:
        path = Path(explicit)
    elif os.getenv('CK3LOC_PDX_MOD_DIR') or os.getenv('CK3LOC_DATA'):
        return None
    else:
        path = documents_dir()/'Paradox Interactive'/selected.documents/'launcher-v2.sqlite'
    return path if path.is_file() else None


def launcher_mods(game: str) -> dict[str,tuple[str,str,Path | None,str]]:
    """Local fallback only. Never read arbitrary paths from the launcher database."""
    path = launcher_path(game)
    if not path:
        return {}
    result = {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=0.25)) as con:
            cols = {r[1] for r in con.execute('PRAGMA table_info(mods)')}
            fields = ','.join(k if k in cols else 'NULL' for k in
                              ('steamId','dirPath','displayName','thumbnailPath','thumbnailUrl'))
            for mid,folder,name,picture,url in con.execute('SELECT '+fields+' FROM mods'):
                if not mid or not str(mid).isdecimal() or not folder:
                    continue
                root = path.parent/'.launcher-cache'/f'steam-mod-thumbnail-{mid}'
                image = Path(picture) if picture else None
                if image and (image.parent != root or not image.resolve().is_relative_to(path.parent.resolve())):
                    image = None
                result[str(mid)] = (folder,name or '',image,url or '')
    except (sqlite3.Error,OSError,ValueError):
        return {}
    return result


def read_playsets(game: str) -> list[dict]:
    path = launcher_path(game)
    if not path:
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=0.5)) as con:
        con.execute('BEGIN')
        sets = {str(i):dict(id=str(i),name=name,active=bool(active),entries={})
                for i,name,active in con.execute(
                    'SELECT id,name,isActive FROM playsets WHERE NOT isRemoved ORDER BY isActive DESC,name,id')}
        for pid,sid,folder,position,enabled in con.execute("""
            SELECT p.playsetId,m.steamId,m.dirPath,p.position,p.enabled
            FROM playsets_mods p JOIN mods m ON m.id=p.modId ORDER BY p.position"""):
            if str(pid) not in sets:
                continue
            if sid and str(sid).isdecimal():
                key = str(sid)
            elif folder and Path(folder).is_absolute():
                key = 'local_'+hashlib.sha256(path_key(Path(folder)).encode()).hexdigest()
            else:
                continue
            number = position+1 if isinstance(position,int) and position>=0 else 0
            sets[str(pid)]['entries'][key] = dict(position=number,enabled=bool(enabled))
        for item in sets.values():
            item['revision'] = hashlib.sha256(repr(item['entries']).encode()).hexdigest()
        return list(sets.values())
