"""Preview, independently approve and reverse a single CK3 Workshop patch change."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from ck3loc.core.community_db import configured_workshop_id
from ck3loc.core.descriptor import Descriptor
from ck3loc.infra import playset_store as store
from .details import translation_links
from .library import Library, inside
from .operations import _digest, _scope


class PlaysetRolledBack(sqlite3.OperationalError):
    """The launcher transaction and the backup claim have both been reverted."""


def _check_dependencies(rows, mods):
    enabled = set()
    issues = []
    for row in rows:
        mid = row['id']
        if mid not in mods:
            issues.append(dict(id=mid,reason='missing'))
        elif row['enabled']:
            for dep in mods[mid].dependencies:
                matches = [dep] if dep.isdecimal() else [
                    key for key,mod in mods.items() if mod.name.casefold()==dep.strip().casefold()]
                if len(matches)!=1 or matches[0] not in enabled:
                    issues.append(dict(id=mid,reason='dependency_or_order',dependency=dep))
            enabled.add(mid)
    return issues


def _plan(library, args, current, mods):
    mid, patch = args['id'],args['patch']
    before = current['rows']
    by_id = {r['id']:r for r in before}
    forbidden = {'3799038632',configured_workshop_id()}
    if mid==patch or forbidden.intersection({mid,patch,*by_id}) or mid not in by_id:
        raise ValueError('Invalid Workshop selection')
    row = by_id.get(patch)
    connected = bool(row and row['enabled'] and by_id[mid]['enabled']
                     and row['position']>by_id[mid]['position'])
    plan = dict(game='ck3',source=library.source,target=library.target,playset_id=args['playset_id'],
                id=mid,patch=patch,name=current['name'],active=current['active'],revision=current['revision'],
                installed=patch in mods,connected=connected,member=bool(row),enabled=bool(row and row['enabled']),
                writable=current['writable'],before=before,after=before,status='blocked',blockers=[])
    issues = plan['blockers']
    for key in (mid,patch):
        mod = mods.get(key)
        if not mod or mod.source!='workshop' or not inside(mod.path/'descriptor.mod',mod.path):
            issues.append(dict(id=key,reason='not_installed'))
        else:
            desc = Descriptor.load(mod.path)
            if not desc.exists or desc.remote_file_id and desc.remote_file_id!=key:
                issues.append(dict(id=key,reason='identity'))
    if issues:
        return plan
    original,peer = mods[mid],mods[patch]
    with library.batch() as reader:
        source, target = reader.read(original.path),reader.read(peer.path)
        links = translation_links(original,source,[(peer,target)])
    link = next((r for r in links if r['mod_id']==patch),{})
    plan.update(source_revision=source.revision,patch_revision=target.revision,
                dependencies=list(peer.dependencies),compatibility=link.get('compatibility','unknown'),
                covered=link.get('covered',0),usable=link.get('additional',0))
    if (not target.patch or source.patch or not link.get('dependency') or link.get('conflict')
            or not plan['usable'] or plan['compatibility']=='different'):
        issues.append(dict(id=patch,reason='unverified_patch'))
    if not by_id[mid]['enabled']:
        issues.append(dict(id=mid,reason='disabled'))
    after = [r for r in before if r['id']!=patch]
    index = next(i for i,r in enumerate(after) if r['id']==mid)+1
    if row and row['position']>by_id[mid]['position']:
        index = row['position']-1
    after.insert(index,dict(id=patch,name=peer.name,installed=True,enabled=True))
    after = [dict(r,position=i) for i,r in enumerate(after,1)]
    issues.extend(_check_dependencies(after,mods))
    if issues:
        return plan
    plan['after'] = after
    if not row:
        plan['status'] = 'add'
    elif row['position'] < by_id[mid]['position']:
        plan['status'] = 'move' if row['enabled'] else 'move_enable'
    else:
        plan['status'] = 'connected' if connected else 'enable'
    return plan


def preview(library: Library, args: dict) -> dict:
    return change(library,dict(args,action='playset_apply'),inspect_only=True)


def _backup_store(library: Library) -> tuple[Path,str]:
    _, scope = _scope(library)
    return library.cache/'playsets'/'ck3'/'backups.sqlite3', scope


def _read_backup(path: Path, scope: str, key: str) -> dict:
    if not path.is_file():
        raise ValueError('Unknown playset backup')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        row = con.execute("""SELECT payload FROM backups WHERE id=? AND scope=? AND state='applied'""",
                          (key,scope)).fetchone()
        if not row:
            raise ValueError('Unknown playset backup')
        return json.loads(row[0])


def change(library: Library, args: dict, expected: str = '', token: str = '',
           *, inspect_only: bool = False) -> dict:
    if library.profile.id!='ck3':
        raise ValueError('CK3 required')
    undo = args['action']=='playset_undo'
    mods = {m.mod_id:m for m in library.iter_mods()}
    with store.session(bool(expected)) as (con,path):
        if undo:
            backup = _read_backup(*_backup_store(library),args['backup_id'])
            args = dict(backup,**args)
        pid = args['playset_id']
        current = store.snapshot(con,path,pid,args['patch'],mods)
        if undo:
            if current['revision']!=backup['revision'] or current['rows']!=backup['after']:
                raise ValueError('Набор изменился после подключения перевода')
            plan = dict(args,before=current['rows'],after=backup['before'],status='restore')
        else:
            plan = dict(_plan(library,args,current,mods),action=args['action'])
        if inspect_only:
            return plan
        if not current['writable'] or plan['status'] in ('blocked','connected'):
            raise ValueError('Набор недоступен для изменения')
        if not expected:
            return plan
        if _digest(plan)!=expected:
            raise ValueError('План изменился')
        history,scope = _backup_store(library)
        history.parent.mkdir(parents=True,exist_ok=True)
        # A committed snapshot survives even an interrupted Launcher transaction.
        with closing(sqlite3.connect(history)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS backups(
                id TEXT PRIMARY KEY, scope TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL)''')
            db.execute("INSERT INTO backups VALUES(?,?,?,'pending')",(token,scope,json.dumps(plan)))
            if undo:
                # Claim before restoration so even a crash cannot replay this backup.
                changed = db.execute("""UPDATE backups SET state='claimed'
                    WHERE id=? AND scope=? AND state='applied'""",(args['backup_id'],scope))
                if changed.rowcount!=1:
                    raise ValueError('Backup already used')
        try:
            store.replace_members(con,pid,current['identities'],plan['after'])
            if store.snapshot(con,path,pid,args['patch'],mods) != dict(current,rows=plan['after']):
                raise ValueError('Не удалось сверить состав набора')
        except Exception as exc:
            # Release a claim only after an explicit rollback. A crash or
            # uncertain commit still requires reconciliation, never replay.
            if con.in_transaction:
                con.rollback()
                with closing(sqlite3.connect(history)) as db, db:
                    db.execute("UPDATE backups SET state='failed' WHERE id=?",(token,))
                    if undo:
                        db.execute("UPDATE backups SET state='applied' WHERE id=? AND scope=? AND state='claimed'",
                                   (args['backup_id'],scope))
                if isinstance(exc, sqlite3.OperationalError):
                    raise PlaysetRolledBack('Launcher transaction rolled back') from exc
            raise
    with closing(sqlite3.connect(history)) as db, db:
        db.execute('UPDATE backups SET state=? WHERE id=?',('restored' if undo else 'applied',token))
        if undo:
            db.execute("UPDATE backups SET state='consumed' WHERE id=?",(args['backup_id'],))
    return dict(playset_id=pid,backup_id=token,status=plan['status'],rows=plan['after'])
