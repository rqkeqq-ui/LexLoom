"""One local coverage report for the desktop, command line and stdio."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone
import hashlib
import json
import re
import sqlite3
import time
from urllib.parse import urlencode

from .library import Library
from .term_index import installed_views, TermIndex


def _cache(library):
    return library.cache/'index'/library.profile.id/'patch-search.sqlite3'


def _key(library, mod):
    return hashlib.sha256(json.dumps(["title-v2",mod.game,mod.mod_id,mod.name,library.target]).encode()).hexdigest()


def _safe_matches(rows):
    matches = []
    for r in rows:
        mid = str(r.get('mod_id',''))
        if not re.fullmatch('[1-9][0-9]{0,19}',mid) or int(mid)>=2**64:
            continue
        modified = r.get('modified','')
        if modified:
            modified = date.fromisoformat(modified).isoformat()
        matches.append(dict(mod_id=mid,mod_name=str(r.get('mod_name') or 'Workshop '+mid)[:260],modified=modified,
                            source='workshop',installed=False,covered=None,additional=None,
                            effective=None,patch=None,total=None,supported='',compatibility='unknown',
                            suggested=True,reason=str(r.get('reason') or '')[:260],
                            exact=bool(r.get('exact')),dependency=bool(r.get('dependency')),
                            conflict=bool(r.get('conflict')),
                            url='https://steamcommunity.com/sharedfiles/filedetails/?id='+mid))
    matches.sort(key=lambda r:r['modified'],reverse=True)
    matches.sort(key=lambda r:(r['conflict'],not r['dependency'],not r['exact']))
    return matches


def _read_cache(library, mods, *, partial=False):
    """Keep title-v2 records readable. An empty successful search is a result too."""
    path = _cache(library)
    found, dates, unfinished = {}, {}, set()
    if not path.is_file():
        return found, dates, unfinished
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
            has_partial = partial and con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='partial'").fetchone()
            id_checks = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='id_checks'").fetchone()
            for mid, mod in mods.items():
                if mod.source != 'workshop' or mod.game != library.profile.id:
                    continue
                key = _key(library, mod)
                try:
                    item = con.execute('SELECT checked,rows FROM results WHERE id=?', (key,)).fetchone()
                    if item:
                        rows = _safe_matches(json.loads(item[1]))
                        # Empty title-only checks predate the Workshop ID fallback.
                        # Keep positive results and let only those old misses run once more.
                        if rows or (id_checks and con.execute(
                                'SELECT 1 FROM id_checks WHERE id=?', (key,)).fetchone()):
                            found[mid] = rows
                        dates[mid] = datetime.fromtimestamp(item[0]).date().isoformat()
                    if has_partial:
                        draft = con.execute('SELECT rows FROM partial WHERE id=?', (key,)).fetchone()
                        if draft:
                            found[mid] = _safe_matches(json.loads(draft[0]))
                            unfinished.add(mid)
                except (TypeError, AttributeError, KeyError, ValueError, OverflowError, OSError):
                    continue
    except sqlite3.Error:
        pass
    return found, dates, unfinished


def cached(library, mods):
    return _read_cache(library, mods)[0]


def _save_search(library, mod, rows, incomplete):
    path = _cache(library)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = _key(library, mod)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute('CREATE TABLE IF NOT EXISTS results(id TEXT PRIMARY KEY, checked REAL, rows TEXT)')
        con.execute('CREATE TABLE IF NOT EXISTS partial(id TEXT PRIMARY KEY, rows TEXT)')
        if incomplete:
            # Partial pages must not erase a verified dependency or a previous match.
            previous = con.execute('SELECT rows FROM partial WHERE id=?', (key,)).fetchone()
            if not previous:
                previous = con.execute('SELECT rows FROM results WHERE id=?', (key,)).fetchone()
            if previous:
                known = {r['mod_id']:r for r in _safe_matches(json.loads(previous[0]))}
                for row in rows:
                    if row['mod_id'] not in known or row['dependency'] or row['conflict']:
                        known[row['mod_id']] = row
                rows = _safe_matches(known.values())
            if rows:
                con.execute('INSERT OR REPLACE INTO partial VALUES(?,?)', (key, json.dumps(rows)))
        else:
            con.execute('INSERT OR REPLACE INTO results VALUES(?,?,?)', (key, time.time(), json.dumps(rows)))
            con.execute('DELETE FROM partial WHERE id=?', (key,))
            if not rows:
                con.execute('CREATE TABLE IF NOT EXISTS id_checks(id TEXT PRIMARY KEY)')
                con.execute('INSERT OR IGNORE INTO id_checks VALUES(?)', (key,))
    return rows


def refresh_dates(library: Library, mods: dict) -> tuple[dict, int]:
    """Refresh only known Workshop IDs. Never promote a date check to a full search."""
    from ck3loc.core.workshop_api import fetch_details

    saved, _, _ = _read_cache(library, mods, partial=True)
    ids = list(dict.fromkeys(r['mod_id'] for group in saved.values() for r in group))
    dates = {}
    for offset in range(0, len(ids), 80):
        chunk = ids[offset:offset+80]
        details = fetch_details(chunk)
        for mid in chunk:
            item = details.get(mid)
            if (not item or not item.result_ok or item.item_id != mid
                    or item.app_id != str(library.profile.app_id) or not item.time_updated):
                continue
            try:
                dates[mid] = datetime.fromtimestamp(item.time_updated, timezone.utc).date().isoformat()
            except (ValueError, OverflowError, OSError):
                continue
    if dates:
        with closing(sqlite3.connect(_cache(library))) as con, con:
            con.execute('BEGIN IMMEDIATE')
            for table in ('results', 'partial'):
                if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    continue
                for mid in saved:
                    key = _key(library, mods[mid])
                    item = con.execute(f'SELECT rows FROM {table} WHERE id=?', (key,)).fetchone()
                    if not item:
                        continue
                    rows = json.loads(item[0])
                    for row in rows:
                        if row['mod_id'] in dates:
                            row['modified'] = dates[row['mod_id']]
                    con.execute(f'UPDATE {table} SET rows=? WHERE id=?', (json.dumps(rows),key))
    return dates, len(ids)


def search_one(library, mod, batch=None):
    from ck3loc.infra import steam_catalog
    if mod.source!='workshop' or mod.game!=library.profile.id or not mod.mod_id.isdecimal():
        raise ValueError('Нужно публичное название Workshop')
    args = library.profile.app_id,mod.mod_id,mod.name,library.target,True
    result = steam_catalog.search(*args, batch) if batch else steam_catalog.search(*args)
    rows = _safe_matches(result['rows'])
    try:
        rows = _save_search(library,mod,rows,bool(result['warnings']))
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError):
        result['warnings'].append('Кэш поиска недоступен')
    return mod.mod_id,rows,result['warnings']


def playsets(library: Library, args: dict, offset: int, limit: int, *, members: bool) -> dict:
    """Resolve local launcher membership without treating an empty set as all mods."""
    from ck3loc.infra.playsets import read_playsets

    game = library.profile.id
    sets = read_playsets(game)
    mods = {m.mod_id:m for m in library.iter_mods()}
    result = dict(game=game,source=library.source,target=library.target,offset=offset)
    if not members:
        query = args.get('query','').strip().casefold()
        rows = [dict(id=p['id'],name=p['name'],active=p['active'],revision=p['revision'],
                     count=len(p['entries']),installed=len(p['entries'].keys() & mods.keys()))
                for p in sets if query in p['name'].casefold()]
    else:
        if ('id' in args) == ('name' in args):
            raise ValueError('Select by ID or exact name')
        selected = [p for p in sets if (p['id']==args['id'] if 'id' in args else
                    p['name'].casefold()==args['name'].strip().casefold())]
        if len(selected)!=1:
            raise ValueError('Choose a unique playset')
        item = selected[0]
        rows = [dict(id=mid,name=mods[mid].name if mid in mods else '',installed=mid in mods,
                     workshop=mid.isdecimal(),**entry) for mid,entry in item['entries'].items()]
        result.update(id=item['id'],name=item['name'],active=item['active'],revision=item['revision'],
                      missing=sum(not r['installed'] for r in rows))
    return dict(result,total=len(rows),rows=rows[offset:offset+limit])


def scoped_views(library: Library, args: dict) -> tuple[dict, dict, dict] | None:
    """Freeze enabled Launcher order, never interpreting an empty set as all mods."""
    from ck3loc.infra.playsets import read_playsets
    from .chat_changes import StalePlan

    if not ('playset_id' in args or 'playset_revision' in args):
        return None
    if not {'playset_id', 'playset_revision'} <= args.keys():
        raise ValueError('Provide playset_id and playset_revision together')
    item = next((p for p in read_playsets(library.profile.id) if p['id'] == args['playset_id']), None)
    if not item or item['revision'] != args['playset_revision']:
        raise StalePlan('Playset changed')
    entries = item['entries']
    positions = {key: row['position'] for key, row in entries.items() if row['enabled']}
    if 0 in positions.values() or len(set(positions.values())) != len(positions):
        raise ValueError('Ambiguous playset order')
    mods, views = installed_views(library, positions=positions)
    info = dict(id=item['id'], revision=item['revision'], name=item['name'], positions=positions,
                disabled=[mid for mid in entries if mid not in positions],
                missing=[mid for mid in positions if mid not in mods],
                patches=[mid for mid in positions if mid in views and views[mid].snapshot.patch])
    if any(mid not in mods or mid in info['patches'] for mid in args.get('ids', ())):
        raise ValueError('Select enabled installed original mods only')
    return info, mods, views


def _playset(library: Library, playset_id: str) -> dict | None:
    if not playset_id:
        return None
    from ck3loc.infra.playsets import read_playsets
    for item in read_playsets(library.profile.id):
        if item['id'] == playset_id:
            return item['entries']
    raise ValueError('Unknown playset')


def _owned(library: Library, matches: list[dict], verify: bool) -> tuple[set[str], str]:
    """Proof is live and scoped to this request. Never persist it in the public cache."""
    if not verify:
        return set(), 'not_requested'
    from ck3loc.infra import steam_community, workshop_delete

    app = str(library.profile.app_id)
    desired = {r['mod_id'] for r in matches if r.get('source') == 'workshop'}
    client = steam_community.restore()
    if not client:
        return set(), 'disconnected'
    verified = set()
    with closing(client):
        owner = client.owner
        try:
            inventory = workshop_delete.inventory(client, app)
            for mid in sorted(desired.intersection(inventory['items'])):
                details = workshop_delete.inspect(client, app, mid)
                if (details['owner'], details['app'], details['item']) != (owner, app, mid):
                    return set(), 'unverified'
                verified.add(mid)
        except (OSError, ValueError):
            return set(), 'unverified'
        if client.owner != owner:
            return set(), 'unverified'
        return verified, 'verified' if inventory['complete'] else 'partial'


def _snapshots(library: Library, mods: dict, originals: set[str]) -> dict:
    if not originals:
        return {}
    snapshots = {}
    with library.batch() as reader:
        for mid, mod in mods.items():
            snapshot = reader.read(mod.path)
            if mid in originals or snapshot.target_keys:
                snapshots[mid] = snapshot
    return snapshots


def _candidates(snapshots, mods, mod, remote, entries, *, suggested_only):
    from .details import translation_links
    source = snapshots[mod.mod_id]
    if not source.complete:
        raise ValueError('Incomplete index')
    peers = [(mods[mid], snap) for mid, snap in snapshots.items() if mid != mod.mod_id]
    local = translation_links(mod, source, peers, workshop=remote)
    if suggested_only:
        online = {r['mod_id'] for r in remote}
        local = [r for r in local if r['suggested'] or r['mod_id'] in online]
    matches = combine(local, remote, mods)
    for match in matches:
        item = match['mod_id']
        if entries is not None:
            original = entries.get(mod.mod_id, {})
            entry = entries.get(item, {})
            match.update(active=bool(entry.get('enabled')), position=entry.get('position'),
                         connected=bool(original.get('enabled') and entry.get('enabled')
                                        and 0 < original['position'] < entry['position']))
        else:
            match.update(active=None, position=None, connected=None)
    return source.revision, matches


def candidate_page(library: Library, args: dict, offset: int, limit: int) -> dict:
    mods = {m.mod_id: m for m in library.iter_mods()}
    mid = args['id']
    if mid not in mods:
        raise ValueError('Unknown mod')
    mod = mods[mid]
    entries = _playset(library, args.get('playset_id', ''))
    saved = cached(library, {mid:mod}) if args.get('include_cached') else {}
    snapshots = _snapshots(library, mods, {mid})
    revision, matches = _candidates(snapshots, mods, mod, saved.get(mid, []), entries,
                                    suggested_only=False)
    owned, proof = _owned(library, matches, args.get('verify_ownership', False))
    rows = rank_candidates(dict(modified=mod.modified), matches, owned)
    return dict(game=library.profile.id, source=library.source, target=library.target,
                id=mid, revision=revision, ownership=proof, cached=mid in saved,
                offset=offset, total=len(rows), rows=rows[offset:offset+limit])


def search_page(library: Library, ids: list[str], offset: int, limit: int, *,
                playset_id: str = '', verify_ownership: bool = False) -> dict:

    from ck3loc.infra.steam_catalog import retry_seconds
    mods = {m.mod_id:m for m in library.iter_mods()}
    if any(mid not in mods or mods[mid].source!='workshop' for mid in ids):
        raise ValueError('Choose installed Workshop originals')
    entries = _playset(library, playset_id)
    responses = {}
    for mid in ids[offset:offset+limit]:
        try:
            _, remote, warnings = search_one(library,mods[mid])
        except (OSError, ValueError):
            remote, warnings = [], ['Не удалось прочитать результаты Steam']
        responses[mid] = remote, warnings
    # One local pass for the entire page, no open index while waiting for Steam.
    snapshots = _snapshots(library, mods, set(responses))
    rows = []
    for mid, (remote, warnings) in responses.items():
        mod = mods[mid]
        revision, matches = _candidates(snapshots, mods, mod, remote, entries, suggested_only=True)
        status = ('partial' if remote else 'unavailable') if warnings else ('found' if remote else 'empty')
        rows.append(dict(id=mid,name=mod.name,revision=revision,status=status,modified=mod.modified,
                         workshop_date=mod.workshop_date, matches=matches, warnings=warnings,
                         retry_after=retry_seconds() if 'Steam ограничил частоту запросов' in warnings else 0))
    owned, proof = _owned(library, [m for r in rows for m in r['matches']], verify_ownership)
    for group in rows:
        group['matches'] = rank_candidates(group, group['matches'], owned)
        group['own'] = any(m['own'] for m in group['matches'])
    return dict(game=library.profile.id,app_id=library.profile.app_id,source=library.source,
                target=library.target,ownership=proof,total=len(ids),offset=offset,rows=rows)


def rank_candidates(original: dict, rows: list[dict], owned: set[str]) -> list[dict]:
    """Ownership controls display order only. Missing evidence is not compatibility."""
    candidates = []
    for row in rows:
        date = row.get('modified') or ''
        older = bool(date and original.get('modified') and date < original['modified'])
        valid = not (row.get('conflict') or row.get('compatibility')=='different'
                     or row.get('translation_only') is False
                     or row.get('language_match') is False or row.get('game_match') is False)
        same = row.get('compatibility')=='same'
        linked = bool(row.get('dependency') or row.get('linked'))
        coverage = (row.get('effective',row.get('additional')) or 0) / (row.get('eligible') or row.get('total') or 1)
        suitable = valid and linked and same and coverage>0 and not older
        record = dict(row,own=row['mod_id'] in owned,older=older,recommended=False)
        score = (suitable,valid,same,linked,coverage,not older,bool(row.get('exact')),date)
        candidates.append((score,record))
    candidates.sort(key=lambda t:t[1]['mod_id'])
    candidates.sort(key=lambda t:t[0], reverse=True)
    if candidates and candidates[0][0][0] and (len(candidates)==1 or candidates[0][0]!=candidates[1][0]):
        candidates[0][1]['recommended'] = True
    candidates.sort(key=lambda t:not t[1]['own'])
    return [record for _,record in candidates]


def combine(local: list[dict], remote: list[dict], mods=None) -> list[dict]:
    """Merge by identity. No date, installation or title can clear contradictory evidence."""
    rows = {r['mod_id']:dict(r, local_dependency=None, local_conflict=None) for r in remote}
    for installed in local:
        mid = installed['mod_id']
        match = rows.get(mid,{})
        row = dict(match, **installed)
        row.update(local_conflict=installed.get('conflict'), local_dependency=installed.get('dependency'))
        for field in ('dependency','conflict'):
            row[field] = bool(match.get(field) or installed.get(field))
        if match.get('modified'):
            row['modified'] = match['modified']
        if match:
            row['suggested'] = True
            row['reason'] = '    '.join(filter(None, (match.get('reason'), installed.get('reason'))))
            if not installed.get('installed'):
                row['mod_name'] = match['mod_name']
        rows[mid] = row
    # An installed item lacking verified localization is not available for a second installation.
    if mods is not None:
        for mid, row in rows.items():
            if mid in mods and not row.get('installed'):
                row.update(installed=True, language_match=None, effective=None)
    return list(rows.values())


def merge_candidates(original: dict, local: list[dict], remote: list[dict], owned: set[str],
                     mods: dict | None = None) -> list[dict]:
    return rank_candidates(original, combine(local, remote, mods), owned)


def installed_candidates(mod, view, patches, target, cache=None, workshop=()):
    from .details import translation_links
    from .matching import dependency, related
    confirmed = {r['mod_id'] for r in workshop if r['dependency'] and not r['conflict']}
    peers = [(p,s) for p,s in patches if p.mod_id in confirmed or p.mod_id==view.linked or dependency(mod,p.dependencies)
             or related(mod.name,p.name,target)[1]]
    if not peers:
        return []
    if len(peers)==1 and peers[0][0].mod_id==view.linked and peers[0][1].revision==view.linked_revision:
        from .details import _compatibility, patch_count
        from .library import inside
        from ck3loc.core.descriptor import Descriptor
        from ck3loc.core.workshop_api import workshop_page_url

        def version(m):
            return Descriptor.load(m.path).supported_version if inside(m.path/'descriptor.mod',m.path) else ''

        peer,snapshot = peers[0]
        depends = dependency(mod,peer.dependencies)
        return [dict(mod_id=peer.mod_id,mod_name=peer.name,modified=peer.modified,
                     dependency=depends,conflict=bool(peer.dependencies and not depends),
                     installed=True,linked=True,source=peer.source,compatibility=_compatibility(version(mod),version(peer)),
                     covered=sum(line.key in snapshot.target_keys for line in view.lines),
                     patch=len(snapshot.translations),eligible=view.summary['eligible'],
                     usable=patch_count(view,snapshot,cache),
                     effective=view.summary['external'],total=view.summary['eligible'],
                     url=workshop_page_url(peer.mod_id) if peer.source=='workshop' else '')]
    return [r for r in translation_links(mod,view.snapshot,peers,workshop=workshop)
            if r['installed'] and (r['mod_id'] in confirmed or r['linked'] or r['dependency'] or r['known']
                                   or (r.get('exact') and r.get('additional')))]


def patch_date_fits(original: str, patch: str, months: int) -> bool:
    from calendar import monthrange
    try:
        base, candidate = date.fromisoformat(original), date.fromisoformat(patch)
        if months == 0:
            return candidate > base
        if not 1 <= months <= 120:
            return False
        year, month = divmod(base.year * 12 + base.month - 1 - months, 12)
        return candidate >= date(year, month + 1, min(base.day, monthrange(year, month + 1)[1]))
    except ValueError:
        return False


def overview(library, mods, views, counts, ids=None, cache=None):
    rows = []
    saved, dates, unfinished = _read_cache(library,mods,partial=True)
    patches = [(mods[k],v.snapshot) for k,v in views.items() if k in mods and v.snapshot.patch and v.snapshot.complete]
    for mid in sorted(ids if ids is not None else mods):
        if mid not in mods:
            raise ValueError('Unknown mod')
        mod = mods[mid]
        view = views.get(mid)
        if not view or not view.snapshot.complete or view.snapshot.patch or not view.summary['eligible']:
            continue
        patch = mods.get(view.linked)
        suffix = 'RU' if library.target=='russian' else library.target
        query = urlencode(dict(appid=library.profile.app_id,searchtext=mod.name+' '+suffix))
        url = 'https://steamcommunity.com/workshop/browse/?'+query if mod.source=='workshop' else ''
        rows.append(dict(id=mid,name=mod.name,linked=view.linked or '',modified=mod.modified,
                         workshopDate=mod.workshop_date,
                         localPatches=installed_candidates(mod,view,patches,library.target,cache,saved.get(mid,())),
                         matches=saved.get(mid,[]),checked=mid in saved and mid not in unfinished,
                         searchedOn=dates.get(mid,''),warning='Поиск не завершён' if mid in unfinished else '',
                         linked_name=patch.name if patch else '',linked_date=patch.modified if patch else '',
                         glossary=counts.get(mid,0),after_glossary=view.summary['remaining']-counts.get(mid,0),search_url=url,**view.summary))
    return sorted(rows,key=lambda r:(-r['remaining'],r['name'].casefold(),r['id']))


def report(library: Library, ids: list[str] | None, offset: int, limit: int, *, before=None, scope=None) -> dict:
    from collections import Counter
    from ck3loc.core.workshop_api import workshop_page_url

    mods, views = scope[1:] if scope else installed_views(library)
    terms = TermIndex(library,views)
    selected = [mid for mid in ids if mid in mods] if before is not None else ids
    rows = overview(library,mods,views,terms.counts(views),selected)
    for row in rows:
        mid = row['id']
        if scope:
            row['position'] = scope[0]['positions'][mid]
        row['url'] = workshop_page_url(mid) if mods[mid].source=='workshop' else ''
        row['sources'] = dict(Counter(line.origin for line in views[mid].lines
                                      if line.category == 'translated'))
        if before is not None:
            original = before[mid]['summary']
            row.update(before=original,planned_requests=before[mid]['requests'],
                       coverage_change=row['translated']-original['translated'])
    return dict(game=library.profile.id,source=library.source,target=library.target,
                **(dict(playset=scope[0]) if scope else {}),
                unavailable=sorted(set(before or {})-{r['id'] for r in rows}),
                total=len(rows),offset=offset,rows=rows[offset:offset+limit],
                unreadable=[k for k,v in views.items() if not v.snapshot.complete and (not ids or k in ids)],
                remaining=sum(r['remaining'] for r in rows),
                glossary=sum(r['glossary'] for r in rows),after_glossary=sum(r['after_glossary'] for r in rows),
                incomplete_mods=sum(bool(r['remaining']) for r in rows),
                untranslated_mods=sum(not r['translated'] for r in rows))
