"""One decision per immutable plan. Approval comes from a human-facing client."""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import sqlite3
import time
import uuid

from filelock import FileLock, Timeout

from ck3loc.core import db, jobs, store, writer
from . import inbox
from .library import Library, Snapshot
from .operations import _digest, _object, _plan, _scope
from .playset_changes import PlaysetRolledBack
from .tasks import ProjectTask, project_context, write_plan

_FIELDS = {'repair':{'id'}, 'draft':{'receipt'}, 'apply':{'id','job_id'}, 'undo':{'id','action_id'}, 'write':{'id'},
           'write_options':{'id','write_mode','build_mode'},
           'draft_edit':{'id','job_id','key','target','row_revision'}, 'discard':{'id','job_id'},
           'translate':{'plan_id'}, 'resume':{'id','job_id'},
           'playset_apply':{'playset_id','id','patch'}, 'playset_undo':{'backup_id'}}


class OperationConflict(ValueError):
    pass


class AuthorizationDenied(PermissionError):
    """Rejected before dispatch. The external action was never attempted."""


class StalePlan(ValueError):
    pass


def _check(plan: dict, expected: str) -> None:
    if _digest(plan)!=expected:
        raise StalePlan('Изменился план. Запросите новый просмотр.')


def _decision_lock(library: Library, token: str) -> FileLock:
    path, _ = _scope(library)
    return FileLock(path.with_name('decision-' + _digest(token)[:32] + '.lock'), timeout=0)


def _visible(library: Library, token: str, data: dict) -> dict:
    if data['state'] != 'claimed':
        return data
    from .subscription_batch import visible_decision
    if not data.get('worker_lock'):
        # Older servers did not hold a lock throughout execution.
        return visible_decision(library, token, data)
    try:
        # On Windows the worker's file lock can briefly outlive its launcher.
        # Only the readback waits. Claiming or replaying an action stays nonblocking.
        with _decision_lock(library, token).acquire(timeout=0.08, poll_interval=0.01):
            # The worker may have finished between the initial read and the lock.
            current = _object(library, 'decision', token=token)
            if current['state'] != 'claimed':
                return current
            current = visible_decision(library, token, current)
            if current['state'] != 'claimed':
                return current
            return dict(current, state='unknown', result=dict(state='unknown', reason='interrupted'))
    except Timeout:
        return data


def journal(library: Library, client: str | None, offset: int, limit: int) -> dict:
    path, scope = _scope(library)
    if not path.exists():
        return dict(rows=[], more=False)
    rows = []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
        entries = con.execute("""SELECT id, created, payload FROM objects
            WHERE kind='decision' AND scope=? AND (? IS NULL OR json_extract(payload,'$.client')=?)
            ORDER BY created DESC, id LIMIT ? OFFSET ?""", (scope, client, client, limit+1, offset)).fetchall()
    for token, created, raw in entries:
        data = _visible(library, token, json.loads(raw))
        args = data['args']
        state = data['state']
        if state == 'pending' and time.time() >= data['expires']:
            state = 'expired'
        rows.append(dict(request_id=token, client=data['client'], action=args['action'],
                         id=args.get('id'), state=state, created=int(created),
                         expires=data['expires'], updated=data.get('updated', int(created)),
                         decided_by=data.get('decided_by')))
    return dict(rows=rows[:limit], more=len(rows)>limit)


def stop(library: Library, request_id: str, client: str = 'CLI') -> dict:
    data = status(library,request_id)
    if data['state']=='pending':
        return dict(decide(library,request_id,False,client=client),request_id=request_id)
    if data['state']!='claimed' or data['args']['action'] not in (
            'translate', 'resume', 'subscribe_batch', 'unsubscribe_batch'):
        raise ValueError('Not running')
    path,scope = _scope(library)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("INSERT OR IGNORE INTO objects VALUES(?,?,'stop',?,'{}')",
                    ('stop-'+request_id,scope,time.time()))
    return dict(request_id=request_id,state='stop_requested')


def _free_translation(library, plan, expected, token, *, assignment=None):
    from ck3loc.providers.registry import PROVIDERS
    from .service_plan import billing, connection
    if library.profile.id!='ck3':
        raise ValueError('CK3 required')
    mods = {m.mod_id:m for m in library.iter_mods()}
    if plan['action']=='translate':
        saved = _object(library,'plan',token=plan['plan_id'])
        preview = _plan(library,saved['args'])
        _check(preview,saved['digest'])
        plan['preview'] = preview
        task = ProjectTask(library,mods,'','reviewBulk',dict(preview,plan_id=plan['plan_id']))
        task.preview()
        operation = 'start'
    else:
        if plan['id'] not in mods:
            raise ValueError('Unknown mod')
        task = ProjectTask(library,mods,plan['id'],'draft',job=plan['job_id'])
        # Desktop history opens a writable database. An unconfirmed request must
        # instead validate job ownership and state on the read-only connection.
        with project_context(library,mods[task.mid]) as ctx:
            if not ctx.project_id or not ctx.conn.execute(
                    """SELECT 1 FROM translation_jobs WHERE id=? AND project_id=?
                       AND state NOT IN ('running','discarded')""",(task.job,ctx.project_id)).fetchone():
                raise ValueError('Unavailable job')
            task._preview_draft(ctx)
        operation = 'resume'
    if task.provider not in PROVIDERS and task.provider != 'glossary':
        raise ValueError('Use the exchange workflow for external translation')
    if operation=='resume':
        if not task.resume or task.mid!=plan['id']:
            raise ValueError('Unavailable job')
        pending = [row['source'] for row in task.entries if not row['after']]
        batch = min(task.batch, PROVIDERS[task.provider].batch_size)
        requests = (len(pending) + batch - 1) // batch
        if task.options.get('adaptive'):
            from ck3loc.core import adaptive, instructions
            with project_context(library,mods[task.mid]) as ctx:
                overhead = adaptive.estimate(instructions.read(ctx.conn,ctx.project_id))
            requests = sum(1 for _ in adaptive.batches(pending,task.batch,str,task.options,overhead))
        if task.options.get('web_pack'):
            from ck3loc.providers import web_pack
            requests = sum(1 for _ in web_pack.batches(pending, task.batch, lambda text: text, provider=task.provider))
        plan.update(revision=library.read(mods[task.mid].path).revision,
                    options={k:v for k,v in task.options.items() if k != 'account'},
                    outbound=len(pending), requests=requests, **billing(task.provider, requests))
    else:
        plan.update({key:preview[key] for key in ('outbound','requests','billing','cost')})
    if plan['requests'] and not task.provider.endswith('_free'):
        bound = connection(task.provider, task.model)
        if operation == 'resume':
            if task.options.get('service_ref') != bound['service_ref']:
                raise ValueError('Provider changed or unbound. Review a new translation plan.')
        else:
            if preview.get('account_ref') != bound.get('account_ref'):
                raise ValueError('Account changed')
            task.plan['service_ref'] = bound['service_ref']
        plan.update(bound)
    plan.update(provider=task.provider,model=task.model,batch=task.batch,rows=task.entries)
    if not expected:
        return plan
    _check(plan,expected)
    path,scope = _scope(library)
    # The provider can be waiting in a worker while no progress events arrive.
    from threading import Lock
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,check_same_thread=False)) as con:
        lock = Lock()
        def stopped() -> bool:
            with lock:
                if assignment:
                    try:
                        assignment.check(library)
                    except (ValueError, OSError):
                        return True
                    if assignment.paused(con):
                        return True
                return con.execute("SELECT 1 FROM objects WHERE id=? AND scope=? AND kind='stop'",
                                   ('stop-'+token,scope)).fetchone() is not None
        task.token = jobs.CancellationToken(stopped)
        if assignment and task.provider == 'chatgpt':
            task.before_request = assignment.reserve_request
        task.request_id = token
        task.planned_requests = plan['requests']
        task.perform(operation)
        report = _job_report(library,task.drafts or [task.job],task.token.cancelled)
        return dict(report, requests=task.metrics[0])


def _job_report(library, job_ids, stopped=False):
    projects = []
    path = db.database_path(library.profile.id)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        for job in job_ids:
            row = con.execute("""SELECT p.mod_id,j.provider,j.state,COUNT(*),
                SUM(CASE WHEN COALESCE(r.target_text,'')<>'' THEN 1 ELSE 0 END),
                SUM(CASE WHEN COALESCE(r.error,'')<>'' THEN 1 ELSE 0 END)
                FROM translation_jobs j JOIN translation_projects p ON j.project_id=p.id
                JOIN job_results r ON r.job_id=j.id
                WHERE j.id=? AND p.source_lang=? AND p.target_lang=? GROUP BY j.id""",
                (job,library.source,library.target)).fetchone()
            if not row:
                raise ValueError('Job unavailable')
            mid,provider,state,total,ready,errors = row
            url = 'https://steamcommunity.com/sharedfiles/filedetails/?id='+mid if mid.isdecimal() else ''
            projects.append(dict(id=mid,job_id=job,provider=provider,url=url,state=state,
                                 total=total,ready=ready,remaining=total-ready,errors=errors))
    return dict(jobs=job_ids,stopped=stopped,projects=projects)


def _content_digest(file):
    if file.kind == 'manifest':
        # The writer creates this metadata at write time. Keep all other fields in the decision.
        manifest = json.loads(file.data)
        manifest.pop('built_at', None)
        return _digest(manifest)
    return hashlib.sha256(file.data).hexdigest()


@dataclass
class _ActionProject:
    conn: sqlite3.Connection
    project_id: int
    project: dict
    source_values: dict
    units: dict
    rows: list


@contextmanager
def _action_project(snapshot: Snapshot, mid: str, commit: bool, *, optional: bool = False):
    """Apply and undo use the same profile-specific source projection as the editor."""
    from ck3loc.core.status import project_rows

    path = db.database_path(snapshot.game)
    if not path.is_file():
        if optional and not commit:
            yield None
            return
        raise ValueError('Missing project database')
    session = (db.connect(game=snapshot.game) if commit
               else sqlite3.connect(path.as_uri() + '?mode=ro', uri=True))
    with closing(session) as con:
        con.row_factory = sqlite3.Row
        con.execute('BEGIN IMMEDIATE' if commit else 'BEGIN')
        project = con.execute("""SELECT * FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?""",
            (mid, snapshot.source, snapshot.target)).fetchone()
        if not project:
            if optional and not commit:
                yield None
                return
            raise ValueError('Missing project')
        units = store.get_units(con, project['id'])
        sources = {r.key: r.text for r in snapshot.rows}
        native = {r.key: r.target for r in snapshot.rows if r.target}
        rows = project_rows(sources, units, native)
        yield _ActionProject(con, project['id'], dict(project), sources, units, rows)


def _link(library: Library, args: dict, expected: str) -> dict:
    from .details import choose_link, link_state, translation_links

    manual = args['action'] == 'patch_link'
    if set(args) != ({'action','id','patch'} if manual else {'action','id'}):
        raise ValueError('Invalid link')
    mods = {m.mod_id:m for m in library.iter_mods()}
    mid = args['id']
    if mid not in mods or args.get('patch') == mid:
        raise ValueError('Invalid original')
    mod = mods[mid]
    with library.batch() as reader:
        source = reader.read(mod.path)
        if not source.complete or not source.rows:
            raise ValueError('Incomplete original')
        peers = [(m,reader.read(m.path)) for m in mods.values() if m.mod_id != mid]
    rows = translation_links(mod,source,peers)
    previous = None
    path = db.database_path(library.profile.id)
    if path.exists():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
            previous = link_state(con,mid,library.target)
    candidate = None if args['action']=='patch_auto' else {}
    if manual:
        candidate = next((r for r in rows if r['mod_id']==args['patch'] and r['covered']),None)
        if not candidate:
            raise ValueError('Choose an installed translation with common keys')
    plan = dict(game=library.profile.id, target=library.target, scope='mod_target_language',
                name=mod.name, previous=previous, selection=candidate, revision=source.revision,
                linked=[r for r in rows if r['linked']],
                candidates=_digest([(m.mod_id,s.revision) for m,s in peers if s.target_keys]), **args)
    if not expected:
        return plan
    _check(plan,expected)
    choose_link(mod,source,candidate,previous=previous)
    return dict(id=mid, action=args['action'], patch=args.get('patch'))


def _run(library: Library, args: dict, expected: str = '', token: str = '', *, assignment=None) -> dict:
    action = args['action']
    if action in ('workshop_check', 'steamcmd_check', 'workshop_forget', 'steamcmd_forget',
                  'workshop_reconnect', 'steamcmd_reconnect'):
        from .chat_steam_session import change
        return change(args, expected)
    if action == 'workshop_reconcile':
        from .chat_workshop import reconcile
        return reconcile(library, args, expected)
    if action == 'index_rebuild':
        from .index_maintenance import change
        return change(library, args, expected)
    if action in ('local_remove','local_restore'):
        from .local_installation import change
        return change(library, args, expected)
    if action in ('library_hide','library_show'):
        from .queries import change_visibility
        return change_visibility(library, args, expected)
    if action in ('patch_link','patch_auto','patch_disable'):
        return _link(library,args,expected)
    if action in ('subscribe','unsubscribe'):
        from .chat_subscription import subscription
        return subscription(library,args,expected)
    if action in ('subscribe_batch', 'unsubscribe_batch'):
        from .subscription_batch import batch
        return batch(library, args, expected, token)
    if action in ('workshop_detach', 'workshop_attach'):
        from .chat_workshop_owned import change
        return change(library, args, expected)
    if action in ('remove_service_files', 'restore_service_files'):
        from .chat_removal import files
        return files(library, args, expected)
    if action == 'remove_service':
        from ck3loc.core.provenance import REMOVAL_PROVIDERS
        if 'provider' in args and args['provider'] not in REMOVAL_PROVIDERS:
            raise ValueError('Unsupported service removal provider')
        from .chat_removal import run
        return run(library, args, expected)
    if action in ('provider_select', 'provider_check', 'provider_models'):
        from .chat_providers import change
        return change(library, args, expected)
    if action == 'workshop_delete':
        from .chat_workshop_delete import change
        return change(library, args, expected)
    if action in ('workshop_metadata', 'workshop_visibility', 'workshop_gallery'):
        from .chat_metadata import change
        return change(library, args, expected)
    if action in ('publication_edit', 'publication_package'):
        from .chat_publication import change
        return change(library, args, expected)
    if action == 'term_import':
        from .term_exchange import change
        return change(library, args, expected)
    if action in ('workshop_rights', 'workshop_send'):
        from .chat_workshop import change
        return change(library, args, expected)
    if action == 'remove_output':
        from .output_recovery import remove
        return remove(library, args, expected)
    if action=='restore':
        from .output_recovery import restore
        return restore(library,args,expected)
    if action in ('instructions_set','memory_exclude','memory_include'):
        from .chat_reuse import run
        fields = {'action','id','revision'}
        if action == 'instructions_set':
            fields.add('guidance_mode')
            if args.get('guidance_mode') == 'custom':
                fields.add('guidance')
        else:
            fields.update(('key','memory_id'))
        if set(args) != fields:
            raise ValueError('Invalid project arguments')
        return run(library,action,args,expected)
    if action in ('settings_set','settings_reset','settings_pair'):
        from .chat_settings import change
        return change(library,args,expected)
    if action in ('row_edit','row_review'):
        from .chat_editor import change
        return change(library,args,expected)
    if action in ('term_save','term_delete','term_accept','term_reject'):
        from .chat_terms import change
        return change(library,args,expected)
    optional = {'keys'} if action in ('apply','undo','repair') else set()
    if set(args) - optional != _FIELDS[action] | {'action'}:
        raise ValueError('Invalid decision parameters')
    plan = dict(game=library.profile.id,source=library.source,**args)
    plan['target_lang' if action == 'draft_edit' else 'target'] = library.target
    if action=='repair':
        from . import diagnostics
        try:
            report = diagnostics.inspect(library, args['id'])
            rows = [r for r in report['rows'] if r['after']]
            available = {r['key'] for r in rows}
            selected = set(args.get('keys', available))
            if not selected or not selected <= available:
                raise ValueError('Unavailable keys')
            plan.update(rows=[r for r in rows if r['key'] in selected], revision=report['revision'])
            if not expected:
                return plan
            _check(plan, expected)
            return diagnostics.apply(library, args['id'], report, keys=selected)
        except ValueError as exc:
            if expected:
                raise StalePlan('Проверьте исправления заново') from exc
            raise
    if action in ('playset_apply','playset_undo'):
        from .playset_changes import change
        return change(library,args,expected,token)
    if action in ('translate','resume'):
        return _free_translation(library,plan,expected,token,assignment=assignment)
    if action=='draft':
        rows,data = inbox.inspect(library,args['receipt'])
        if len(rows)!=data['total']:
            raise ValueError('Incomplete return')
        plan.update(rows=rows,plan_id=data['plan_id'])
        if not expected:
            return plan
        _check(plan,expected)
        return _job_report(library,inbox.stage(library,args['receipt'],rows))

    mid = args['id']
    mod = next((m for m in library.iter_mods() if m.mod_id==mid),None)
    if not mod:
        raise ValueError('Select an installed mod with a supported profile')
    snapshot = library.read(mod.path)
    if not snapshot.complete:
        raise ValueError('Incomplete index')
    plan.update(name=mod.name,path=str(mod.path),revision=snapshot.revision)
    editing = action in ('apply', 'undo', 'draft_edit', 'discard')
    context = (_action_project(snapshot, mid, bool(expected)) if editing
               else project_context(library, mod, commit=bool(expected), existing_only=True, output_only=True))
    with context as ctx:
        if not ctx.project_id:
            raise ValueError('Missing project')
        if expected and not editing:
            ctx.conn.execute('BEGIN IMMEDIATE')
            ctx.units = store.get_units(ctx.conn,ctx.project_id)
            ctx.project = dict(store.get_project(ctx.conn, ctx.project_id))
        plan['project_id'] = ctx.project_id
        if action == 'write_options':
            if mod.game != 'ck3':
                ctx.scan.check_options(args['write_mode'], args['build_mode'])
                plan['root'] = str(ctx.scan.output_root(args['write_mode']))
            from .output_recovery import output_rows
            plan.update(before=dict(write_mode=ctx.project['write_mode'],
                                    build_mode=ctx.project.get('build_mode') or 'auto'),
                        files=output_rows(ctx, mod), writes_files=False)
            if not expected:
                return plan
            _check(plan, expected)
            with ctx.conn:
                ctx.conn.execute('UPDATE translation_projects SET write_mode=?,build_mode=? WHERE id=?',
                                 (args['write_mode'], args['build_mode'], ctx.project_id))
            return dict(id=mid, write_mode=args['write_mode'], build_mode=args['build_mode'], writes_files=False)
        if action in ('draft_edit', 'discard'):
            from .chat_drafts import change
            return change(ctx, plan, expected)
        if action=='apply':
            job = args['job_id']
            changes = jobs.preview_job(ctx,job)
            keys = set()
            plan['protected'] = {}
            for r in changes:
                if r.change not in ('add','replace'):
                    continue
                unit = dict(ctx.units.get(r.key,{}))
                if jobs.protected_unit(unit):
                    plan['protected'][r.key] = [unit.get('status'),unit.get('provider')]
                else:
                    keys.add(r.key)
            plan['provenance'] = [list(r) for r in ctx.conn.execute(
                'SELECT key,provenance FROM job_results WHERE job_id=? ORDER BY key',(job,))]
        elif action=='undo':
            aid = args['action_id']
            if not ctx.conn.execute('SELECT 1 FROM translation_actions WHERE id=? AND project_id=? '
                                    "AND kind IN ('apply','repair','manual','remove_service')",(aid,ctx.project_id)).fetchone():
                raise ValueError('Unknown action')
            changes = jobs.preview_undo(ctx.conn,aid)
            keys = {r.key for r in changes if r.change=='restore'}
        else:
            output = write_plan(ctx)
            if not output.files and not output.delete_paths:
                raise ValueError('Nothing to write')
            if mod.game == 'ck3':
                root = mod.path if output.write_mode==writer.IN_MOD else writer.pdx_mod_dir().resolve()
            else:
                root = ctx.scan.output_root(output.write_mode)
            # write_plan checks retired files against the previous destination.
            paths = [f.abs_path for f in output.files]
            if any(not p.resolve().is_relative_to(root) or p.resolve()!=p.absolute() for p in paths):
                raise ValueError('Unsafe destination')
            plan.update(root=str(root),mode=output.write_mode,build_mode=output.build_mode,baselines=output.baselines,
                        delete=[str(p) for p in output.delete_paths],skipped=output.skipped_keys,
                        files=[dict(path=str(f.abs_path),keys=f.keys,kind=f.kind,
                                    digest=_content_digest(f)) for f in output.files])
            if not expected:
                return plan
            _check(plan,expected)
            result = writer.apply_write_plan(ctx.conn,ctx.project_id,output,ctx.scan,ctx.units)
            return dict(written=len(result.written),backups=len(result.backups))
        if 'keys' in args:
            if not set(args['keys']) <= keys:
                raise ValueError('Unavailable keys')
            keys = set(args['keys'])
            changes = [r for r in changes if r.key in keys]
        if not keys:
            raise ValueError('No changes available')
        plan.update(rows=[asdict(r) for r in changes],selected=sorted(keys))
        if not expected:
            return plan
        _check(plan,expected)
        if action=='apply':
            if assignment:
                return asdict(jobs.apply_job(ctx, job, keys, action_id=token))
            return asdict(jobs.apply_job(ctx,job,keys))
        return asdict(jobs.undo_action(ctx.conn,aid,keys))


def request(library: Library, args: dict, client: str) -> dict:
    args = dict(args)
    operation = args.pop('operation_id',None)
    path,scope = _scope(library)
    token = _digest([scope,operation])[:32] if operation else uuid.uuid4().hex

    def replay():
        existing = status(library,token)
        if existing['args'] != args:
            raise OperationConflict('Operation ID already in use')
        return existing

    # Check before computing the plan. A completed apply has no remaining changes.
    if operation:
        with closing(sqlite3.connect(path)) as con:
            con.execute('CREATE TABLE IF NOT EXISTS objects(id TEXT PRIMARY KEY,scope TEXT,kind TEXT,created REAL,payload TEXT)')
            if con.execute('SELECT 1 FROM objects WHERE id=?',(token,)).fetchone():
                return replay()
    plan = _run(library,args)
    data = dict(state='pending',args=args,client=client,created=int(time.time()),expires=int(time.time())+900,
                fingerprint=_digest(plan),game=library.profile.id)
    if not operation:
        return status(library,_object(library,'decision',data))
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("INSERT OR IGNORE INTO objects VALUES(?,?,'decision',?,?)",
                    (token,scope,time.time(),json.dumps(data)))
    return replay()


def status(library: Library, request_id: str) -> dict:
    data = _object(library,'decision',token=request_id)
    data = _visible(library, request_id, data)
    if data['state']=='pending':
        if time.time()>=data['expires']:
            data['state']='expired'
        else:
            data['review'] = 'change_review'
    return dict(data,request_id=request_id)


def review(library: Library, request_id: str) -> dict:
    data = status(library,request_id)
    if data['state']!='pending':
        raise ValueError('Запрос уже обработан или истёк')
    plan = _run(library,data['args'])
    _check(plan,data['fingerprint'])
    return dict(data,plan=plan)


def _transition(library, token, data, state, result=None, *, client=None):
    path,scope = _scope(library)
    updated = dict(data,state=state,result=result,updated=int(time.time()))
    if state == 'claimed':
        updated['worker_lock'] = True
    else:
        updated.pop('worker_lock', None)
    if client:
        updated['decided_by'] = client
    with closing(sqlite3.connect(path)) as con, con:
        changed = con.execute("""UPDATE objects SET payload=? WHERE id=? AND scope=?
            AND kind='decision' AND payload=?""",(json.dumps(updated),token,scope,json.dumps(data)))
        if not changed.rowcount:
            raise ValueError('Запрос уже обработан')
    return updated


def decide(library: Library, request_id: str, approve: bool, *, client: str = 'console') -> dict:
    """An interrupted operation stays claimed and cannot be replayed."""
    data = _object(library,'decision',token=request_id)
    if data['state']!='pending' or time.time()>=data['expires']:
        raise ValueError('Запрос уже обработан или истёк')
    if not approve:
        return _transition(library,request_id,data,'cancelled',client=client)
    guard = _decision_lock(library, request_id)
    try:
        guard.acquire()
    except Timeout:
        raise OperationConflict('Decision already in progress') from None
    try:
        return _execute_decision(library, request_id, data, client)
    finally:
        guard.release()


def _execute_decision(library, request_id, data, client):
    claimed = _transition(library,request_id,data,'claimed',client=client)
    try:
        result = _run(library,data['args'],data['fingerprint'],request_id)
    except (ValueError, AuthorizationDenied, PlaysetRolledBack):
        _transition(library,request_id,claimed,'failed')
        raise
    except Exception:
        _transition(library,request_id,claimed,'unknown')
        raise
    state = 'unknown' if result.get('state') in ('unknown','unconfirmed') else 'completed'
    if result.get('state') == 'partial':
        state = 'partial'
    return _transition(library,request_id,claimed,state,result)
