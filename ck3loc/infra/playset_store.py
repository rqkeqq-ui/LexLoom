"""Narrow CK3 playset editor. Refuse unknown layouts and ambiguous Workshop mappings."""
from __future__ import annotations

from contextlib import closing, contextmanager
import csv
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from .playsets import launcher_path


_PLAYSETS = """id name isActive loadOrder pdxId pdxUserId createdOn updatedOn syncedOn
deprecatedLastServerChecksum isRemoved hasNotApprovedChanges syncState state owned author
subscribersCount ratingsCount coverImagePath description offDisk version lastSyncAttemptAt
coverImageUpdatedOn lastUsedAt modConflictCompositionHash modConflictResult""".split()
_MODS = """id pdxId steamId gameRegistryId name displayName descriptionDeprecated thumbnailUrl
thumbnailPath version tags requiredVersion arch os repositoryPath dirPath archivePath status
source cause timeUpdated isNew createdDate subscribedDate size metadataId remotePdxId
remoteSteamId metadataVersion isMetadataApplied metadataStatus metadataGameId descriptionPdx
descriptionSteam shortDescriptionPdx keepLatest userVersion remotePdxUserId remoteSteamUserId state""".split()


def ensure_closed() -> None:
    if sys.platform != 'win32':
        raise ValueError('Редактирование набора доступно только в Windows')
    tool = Path(os.environ['SystemRoot'])/'System32/tasklist.exe'
    try:
        process = subprocess.run([str(tool),'/FO','CSV','/NH'], capture_output=True,
                                 timeout=5, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.SubprocessError as exc:
        raise ValueError('Не удалось проверить процессы') from exc
    rows = list(csv.reader(process.stdout.decode('latin1').splitlines()))
    if not rows or any(len(row) < 2 or not row[1].isdigit() or
                       row[0].lower() in {'ck3.exe','dowser.exe','paradox launcher.exe',
                                          'paradox launcher v2.exe','bootstrapper-v2.exe'}
                       for row in rows):
        raise ValueError('Закройте игру и лаунчер')


@contextmanager
def session(write: bool):
    path = launcher_path('ck3')
    if not path or path.resolve() != path.absolute() or path.stat().st_nlink != 1:
        raise ValueError('Недоступная база лаунчера')
    if write:
        ensure_closed()
    mode = 'rw' if write else 'ro'
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode='+mode, uri=True, timeout=.4)) as con, con:
        con.execute('PRAGMA trusted_schema=OFF')
        con.execute('PRAGMA foreign_keys=ON')
        con.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield con, path


def supported(con: sqlite3.Connection) -> bool:
    if con.execute('PRAGMA user_version').fetchone() != (0,):
        return False
    for table, names in [('mods',_MODS),('playsets',_PLAYSETS)]:
        columns = list(con.execute(f'PRAGMA table_xinfo({table})'))
        if [c[1] for c in columns] != names or columns[0][5] != 1 or any(c[6] for c in columns):
            return False
    if list(con.execute('PRAGMA table_xinfo(playsets_mods)')) != [
            (0,'playsetId','char(36)',1,None,0,0), (1,'modId','char(36)',1,None,0,0),
            (2,'enabled','boolean',0,"'1'",0,0), (3,'position','INTEGER',0,None,0,0)]:
        return False
    foreign = [r[2:] for r in con.execute('PRAGMA foreign_key_list(playsets_mods)')]
    if sorted(foreign) != [('mods','modId','id','NO ACTION','CASCADE','NONE'),
                           ('playsets','playsetId','id','NO ACTION','CASCADE','NONE')]:
        return False
    if con.execute("""SELECT 1 FROM sqlite_schema WHERE tbl_name='playsets_mods' AND type!='table'
                      OR name IN ('mods','playsets') AND type!='table'""").fetchone():
        return False
    # Incoming foreign keys could cascade a removal outside the selected playset.
    return not con.execute("""SELECT 1 FROM sqlite_schema s, pragma_foreign_key_list(s.name) f
                              WHERE s.type='table' AND lower(f."table")='playsets_mods'""").fetchone()


def snapshot(con: sqlite3.Connection, path: Path, pid: str, patch: str, mods: dict) -> dict:
    header = con.execute('SELECT * FROM playsets WHERE id=? AND isRemoved=0',(pid,))
    info = dict(zip([c[0] for c in header.description],header.fetchone() or ()))
    if not info:
        raise ValueError('Unknown playset')
    writable = (supported(con) and info['owned']==1 and info['state']=='private'
                and not info['offDisk'] and not info['hasNotApprovedChanges'] and not info['pdxId']
                and not info['syncedOn'] and not info['syncState'])
    rows = []
    identities = {}
    seen = set()
    for key,mid,enabled,pos in con.execute("""
            SELECT p.modId,m.steamId,p.enabled,p.position
            FROM playsets_mods p LEFT JOIN mods m ON m.id=p.modId
            WHERE p.playsetId=? ORDER BY p.position""",(pid,)):
        if (not isinstance(mid,str) or not mid.isdecimal() or mid in seen or
                enabled not in (0,1) or type(pos) is not int or pos != len(rows)):
            raise ValueError('Unresolved membership or order')
        seen.add(mid)
        rows.append(dict(id=mid,enabled=bool(enabled),position=pos+1,
                         installed=mid in mods,name=mods[mid].name if mid in mods else ''))
    if writable:
        for mid in sorted(seen | {patch}):
            items = con.execute('SELECT id,dirPath,status,source FROM mods WHERE steamId=?',(mid,)).fetchall()
            if (len(items)!=1 or mid not in mods or not items[0][1] or
                    Path(items[0][1])!=mods[mid].path or items[0][2:]!=('ready_to_play','steam')):
                writable = False
                break
            identities[mid] = items[0][0]
    revision = hashlib.sha256(repr((str(path.resolve()),path.stat().st_ino,info,identities)).encode()).hexdigest()
    return dict(name=info['name'],active=bool(info['isActive']),revision=revision,
                writable=writable,rows=rows,identities=identities)


def replace_members(con: sqlite3.Connection, pid: str, identities: dict, rows: list[dict]) -> None:
    ensure_closed()
    con.execute('DELETE FROM playsets_mods WHERE playsetId=?',(pid,))
    con.executemany('INSERT INTO playsets_mods(playsetId,modId,enabled,position) VALUES(?,?,?,?)',
                    [(pid,identities[r['id']],r['enabled'],r['position']-1) for r in rows])
