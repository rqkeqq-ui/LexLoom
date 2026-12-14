"""One-shot Workshop plans shared by desktop and interactive MCP review."""
from __future__ import annotations

from contextlib import contextmanager, closing
import json
import sqlite3
import time
import uuid

from . import publication
from .library import Library, Mod
from .operations import _digest, _scope
from .projects import ProjectView, project_view

VISIBILITY = {'private': 2, 'unlisted': 3, 'friends': 1, 'public': 0}
TTL = 1800


@contextmanager
def _store(library):
    if library.profile.id != 'ck3':
        raise ValueError('Отправка доступна только для CK3')
    path, scope = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("""CREATE TABLE IF NOT EXISTS workshop_requests(
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, expires INTEGER NOT NULL,
            plan TEXT NOT NULL, state TEXT NOT NULL, receipt TEXT NOT NULL DEFAULT '')""")
        yield con, scope


def _fingerprint(mod: Mod, view: ProjectView, draft: dict) -> str:
    rows = publication.owned(view)
    if not view.snapshot.complete or view.snapshot.patch or not rows:
        raise ValueError('Нет собственных актуальных переводов')
    return _digest([mod.mod_id, str(mod.path.resolve()), mod.name, view.snapshot.revision, rows, draft])


def _summary(plan, state, receipt=''):
    result = {k: plan[k] for k in ('request_id','id','name','item','visibility','language','owned','expires','client')}
    result.update(state=state,title=plan['pages'][plan['language']]['title'],
                  versions=list(plan.get('versions', [])),
                  require_original=plan.get('requireOriginal',True),include_cover=plan['includeCover'])
    result['observed_visibility'] = plan.get('observed_visibility')
    if receipt and not plan['item']:
        result['assigned_id'] = receipt
    if receipt and state == 'published':
        result.update(published_id=receipt,url='https://steamcommunity.com/sharedfiles/filedetails/?id='+receipt)
        bundle = plan.get('bundle')
        if bundle:
            result.update(bundle=bundle, metadata_confirmed=bundle['state']=='confirmed')
        result['next'] = 'workshop_item'
        if not bundle or bundle['state'] != 'confirmed':
            result['next'] += ' · Сверьте недостающие элементы. Не повторяйте отправку пакета.'
            missing = set(bundle['missing']) if bundle else {'owner'}
            if missing - {'gallery', 'visibility'}:
                result['next'] += ' Теги и зависимости можно исправить через workshop_metadata.'
            if plan['includeCover'] and missing & {'owner', 'gallery'}:
                result['next'] += ' Для иллюстрации доступна workshop_gallery.'
    if state in ('sending', 'unconfirmed'):
        result.update(retryable=False, next='Сверьте состояние в Steam от имени владельца')
        if plan.get('bundle'):
            result.update(bundle=plan['bundle'], metadata_confirmed=plan['bundle']['state']=='confirmed')
    if state=='pending':
        result['next'] = 'change_request workshop_rights → change_review → change_request workshop_send → change_review'
    return result


def _check_available(con, scope: str, library: Library, mod_id: str, own: str = '') -> None:
    rows = con.execute("""SELECT id,scope,plan FROM workshop_requests
                          WHERE state IN ('sending','unconfirmed')""")
    for key, previous_scope, payload in rows:
        plan = json.loads(payload)
        # A change in the set of library roots does not change the publication.
        same = previous_scope == scope or plan.get('pair') == [library.source, library.target]
        if same and plan['id'] == mod_id and key != own:
            raise ValueError('Не подтверждён результат прежней отправки. Сверьте его в Steam.')


def check_available(library: Library, mod_id: str, own: str = '') -> None:
    with _store(library) as (con, scope):
        _check_available(con, scope, library, mod_id, own)
        if own:
            row = con.execute("""SELECT 1 FROM workshop_requests WHERE scope=? AND id=?
                AND state='sending' AND json_extract(plan,'$.id')=?
                AND json_extract(plan,'$.submitted') IS NULL""", (scope, own, mod_id)).fetchone()
            if not row:
                raise ValueError('Запрос уже обработан или истёк')


def begin_submission(library: Library, key: str, mod_id: str) -> None:
    with _store(library) as (con, scope):
        changed = con.execute("""UPDATE workshop_requests SET plan=json_set(plan,'$.submitted',1)
            WHERE scope=? AND id=? AND state='sending' AND json_extract(plan,'$.id')=?
            AND json_extract(plan,'$.submitted') IS NULL AND expires>?""",
            (scope, key, mod_id, time.time()))
        if not changed.rowcount:
            raise ValueError('Запрос уже обработан или истёк')


def allocated_item(library: Library, mod_id: str) -> str:
    """Recover one allocated ID without rewriting the user's editable draft."""
    path, scope = _scope(library)
    if not path.is_file():
        return ''
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='workshop_requests'").fetchone():
            return ''
        rows = con.execute("""SELECT DISTINCT receipt FROM workshop_requests
            WHERE scope=? AND state IN ('sending','unconfirmed','published') AND receipt!=''
            AND json_extract(plan,'$.owner') IS NOT NULL
            AND json_extract(plan,'$.id')=? AND json_extract(plan,'$.item')=''""",
            (scope, mod_id)).fetchall()
    return rows[0][0] if len(rows) == 1 else ''


def _versions(app_id: str, args: dict, draft: dict) -> list[str]:
    selected = args.get('versions', draft.get('versions', []))
    if not isinstance(selected, list) or selected != publication.version_tags([], [], selected):
        raise ValueError('Проверьте выбранные версии')
    if 'versions' in args and set(selected) - set(publication.VERSION_OPTIONS.get(str(app_id), [])):
        from ck3loc.infra import steam_catalog
        import httpx

        try:
            current = steam_catalog.versions(int(app_id))
        except (httpx.HTTPError, KeyError, TypeError, AttributeError) as exc:
            raise OSError('Не удалось получить версии Steam Workshop') from exc
        if not set(selected).issubset(current):
            raise ValueError('Выберите версии из фильтра совместимости Steam Workshop')
    return list(selected)


def create(library: Library, args: dict, client: str) -> dict:
    mod = next((m for m in library.iter_mods() if m.mod_id==args['id']),None)
    if not mod or mod.game!='ck3':
        raise ValueError('Выберите установленный мод CK3')
    view = project_view(mod.mod_id,library.read(mod.path))
    draft = publication.load(library,mod)
    fingerprint = _fingerprint(mod,view,draft)
    language = args.get('language',draft['language'])
    item = args.get('item','')
    if draft['id'] and item!=draft['id']:
        raise ValueError('Укажите ID существующей публикации')
    pages = draft['pages']
    page = pages.setdefault(language,dict(title=pages[draft['language']]['title'],text='',cursor=0))
    if 'title' in args:
        page['title'] = args['title']
    if 'description' in args:
        page.update(text=args['description'],cursor=0)
    publication._validate(mod,pages,language,item)
    plan = dict(request_id=uuid.uuid4().hex,client=client,id=mod.mod_id,name=mod.name,
                pages=pages,language=language,item=item,visibility=args.get('visibility','private'),
                pair=[library.source, library.target],
                versions=_versions(library.profile.app_id, args, draft),
                requireOriginal=args.get('require_original',draft.get('requireOriginal',True)),
                includeCover=args.get('include_cover',True),fingerprint=fingerprint,
                expires=int(time.time())+TTL,owned=len(publication.owned(view)))
    with _store(library) as (con,scope):
        con.execute("""DELETE FROM workshop_requests WHERE expires<?
                       AND state IN ('pending','cancelled')""", (time.time()-86400,))
        _check_available(con, scope, library, mod.mod_id)
        con.execute("INSERT INTO workshop_requests(id,scope,expires,plan,state) VALUES(?,?,?,?,'pending')",
                    (plan['request_id'],scope,plan['expires'],json.dumps(plan)))
    return _summary(plan,'pending')


def listing(library: Library, offset: int, limit: int, *, active_only: bool = False) -> dict:
    """Keep ambiguous submissions visible until independently reconciled."""
    now = time.time()
    with _store(library) as (con, scope):
        con.execute('BEGIN')
        condition = 'scope=?'
        params = [scope]
        if active_only:
            condition += " AND (state IN ('sending','unconfirmed') OR (state='pending' AND expires>?))"
            params.append(now)
        table = ' FROM workshop_requests WHERE ' + condition
        total = con.execute('SELECT count(*)' + table, params).fetchone()[0]
        rows = con.execute('SELECT plan,state,receipt,expires' + table +
                           ' ORDER BY rowid DESC LIMIT ? OFFSET ?', [*params, limit, offset])
        results = [_summary(json.loads(data),
                            'expired' if state == 'pending' and expires <= now else state, receipt)
                   for data, state, receipt, expires in rows]
    return dict(rows=results, total=total, offset=offset, more=offset + len(results) < total)


def pending(library: Library) -> list[dict]:
    with _store(library) as (con,scope):
        rows = con.execute("""SELECT plan FROM workshop_requests WHERE scope=? AND state='pending'
                            AND expires>? ORDER BY expires""",(scope,time.time()))
        return [_summary(json.loads(row[0]),'pending') for row in rows]


def _read(library, key, cancel=False):
    with _store(library) as (con,scope):
        if cancel:
            con.execute("""UPDATE workshop_requests SET state='cancelled'
                WHERE id=? AND scope=? AND state='pending' AND expires>?""",(key,scope,time.time()))
        row = con.execute('SELECT plan,state,receipt,expires FROM workshop_requests WHERE id=? AND scope=?',
                          (key,scope)).fetchone()
        if not row:
            raise ValueError('Не найден запрос Workshop')
        data,state,receipt,expires = row
        if state=='pending' and expires<=time.time():
            state = 'expired'
        return json.loads(data),state,receipt


def status(library: Library, request_id: str, *, cancel: bool = False) -> dict:
    return _summary(*_read(library,request_id,cancel))


def review(library: Library, key: str, mod: Mod, view: ProjectView) -> dict:
    plan,state,_ = _read(library,key)
    draft = publication.load(library,mod)
    if (state!='pending' or plan['id']!=mod.mod_id or plan['request_id']!=key or
            ('versions' not in plan and draft.get('versions')) or
            plan['fingerprint']!=_fingerprint(mod,view,draft)):
        raise ValueError('Запрос устарел или изменился перевод. Создайте новый запрос.')
    return plan


def claim(library: Library, plan: dict, mod: Mod, view: ProjectView) -> None:
    key = plan['request_id']
    if review(library,key,mod,view)!=plan:
        raise ValueError('Изменились параметры публикации')
    with _store(library) as (con,scope):
        con.execute('BEGIN IMMEDIATE')
        _check_available(con, scope, library, mod.mod_id)
        changed = con.execute("""UPDATE workshop_requests SET state='sending'
            WHERE id=? AND scope=? AND state='pending' AND expires>? AND plan=?""",
            (key,scope,time.time(),json.dumps(plan)))
        if not changed.rowcount:
            raise ValueError('Запрос уже обработан или истёк')


def assigned(library: Library, key: str, item: str, owner: str) -> None:
    """Persist the allocation before public readback or any further draft writes."""
    with _store(library) as (con, scope):
        changed = con.execute("""UPDATE workshop_requests
            SET receipt=?, plan=json_set(plan,'$.owner',?)
            WHERE id=? AND scope=? AND state='sending' AND receipt=''
            AND json_extract(plan,'$.item')=''""", (item, _digest(owner), key, scope))
        if not changed.rowcount:
            raise ValueError('Не удалось связать ID публикации с запросом')


def reconcile_creation(library: Library, mod: Mod, info, owner: str, *, key: str = '') -> None:
    """An existing item proves creation only. It cannot prove a later upload."""
    if (not owner or info.creator != owner or info.app_id != str(library.profile.app_id)
            or not info.result_ok):
        return
    visibility = next((name for name, value in VISIBILITY.items() if value == info.visibility), None)
    with _store(library) as (con, scope):
        con.execute("""UPDATE workshop_requests
            SET state='published', plan=json_set(plan,'$.observed_visibility',?)
            WHERE scope=? AND receipt=? AND (?='' OR id=?) AND state IN ('unconfirmed','sending')
            AND json_extract(plan,'$.item')='' AND json_extract(plan,'$.id')=?
            AND json_extract(plan,'$.owner')=?
            AND json_extract(plan,'$.pages.' || json_extract(plan,'$.language') || '.title')=?""",
            (visibility, scope, info.item_id, key, key, mod.mod_id, _digest(owner), info.title))


def record_bundle(library: Library, key: str, receipt: str, bundle: dict) -> None:
    with _store(library) as (con, scope):
        # A complete owner read checks the requested visibility before any metadata edit.
        con.execute("""UPDATE workshop_requests SET plan=json_set(plan,'$.bundle',json(?),
                       '$.observed_visibility', CASE WHEN ?='confirmed' THEN json_extract(plan,'$.visibility')
                       ELSE json_extract(plan,'$.observed_visibility') END)
                       WHERE scope=? AND id=? AND ((receipt=? AND state='published') OR
                       (state='sending' AND json_extract(plan,'$.item')=? AND json_extract(plan,'$.submitted')=1))""",
                    (json.dumps(bundle), bundle['state'], scope, key, receipt, receipt))


def observe_publication(library: Library, key: str, receipt: str, owner: str) -> None:
    """Keep the requested access and the access read from Steam separate."""
    from ck3loc.core.workshop_api import fetch_details
    from .steam_session import owner_details
    info = owner_details(owner, receipt, fetch_details([receipt], timeout=6).get(receipt))
    if (not owner or not info or not info.result_ok or info.item_id != receipt
            or info.creator != owner or info.app_id != str(library.profile.app_id)):
        return
    visibility = next((name for name, value in VISIBILITY.items() if value == info.visibility), None)
    with _store(library) as (con, scope):
        con.execute("""UPDATE workshop_requests SET plan=json_set(plan,'$.observed_visibility',?)
                       WHERE scope=? AND id=? AND receipt=? AND state='published'""",
                    (visibility, scope, key, receipt))


def finish(library: Library, plan: dict, receipt: str) -> None:
    with _store(library) as (con,scope):
        con.execute("""UPDATE workshop_requests SET state=CASE
                      WHEN ?!='' THEN 'published'
                      WHEN json_extract(plan,'$.submitted') IS NULL AND receipt='' THEN 'cancelled'
                      ELSE 'unconfirmed' END,
                    receipt=coalesce(nullif(?,''),receipt)
                    WHERE id=? AND scope=? AND state='sending'
                    AND (receipt='' OR ?='' OR receipt=?)""",
                    (receipt,receipt,plan['request_id'],scope,receipt,receipt))
