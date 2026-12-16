"""Host-delegated work. Only the local launch configuration grants authority."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time
import uuid

from filelock import FileLock, Timeout

from . import chat_changes
from .library import Library
from .operations import _digest, _object, _plan, _scope, execute


def progress(state: dict, offset: int = 0, limit: int = 100, details: bool = False) -> dict:
    """Keep normal tool responses bounded even for large playsets and draft jobs."""
    rows = state.get('rows', [])
    page = []
    for row in rows[offset:offset+limit]:
        if details:
            page.append(row)
            continue
        item = {k:v for k,v in row.items() if k not in ('keys','matches','steps','guidance')}
        item['steps'] = {k:step['state'] for k,step in row['steps'].items()}
        if 'matches' in row:
            item['candidates'] = len(row['matches'])
            item['matches'] = row['matches'][:3]
        if row['state'] == 'waiting_agent':
            item['guidance'] = row.get('guidance', '')
        page.append(item)
    return dict(state, offset=offset, total=len(rows), rows=page,
                counts=dict(Counter(r['state'] for r in rows)),
                outbound=sum(r['outbound'] for r in rows))


class _Paused(Exception):
    pass


def _translation_digest(plan: dict) -> str:
    """Order may shift when another patch arrives. Keep all actual translation inputs."""
    project, = plan['projects']
    content = {k:v for k,v in project.items() if k != 'position'}
    return _digest(dict(plan, playset=None, projects=[content]))


class Delegation:
    def __init__(self, library: Library, path: Path, client: str):
        self.path = path
        self.client = client
        self.library = library
        self.policy = json.loads(path.read_text(encoding='utf-8-sig'))
        p = self.policy
        if (not isinstance(p, dict) or not isinstance(p.get('actions'), list)
                or not all(isinstance(a, str) for a in p['actions'])
                or not isinstance(client, str) or not isinstance(p.get('mod', ''), str)
                or not isinstance(p.get('playset', ''), str)):
            raise ValueError('Malformed assignment')
        self.store, self.scope = _scope(library)
        self.key = _digest([client, p.get('task'), p])
        self.identity = _digest([client, p.get('task')])
        self.actions = set(p.get('actions', []))
        self.provider = p.get('provider', 'external_llm')

    def check(self, library: Library) -> None:
        p = self.policy
        if (library is not self.library or not self.client or self.client != p.get('client')
                or not isinstance(p.get('task'), str) or not p['task'].strip()
                or (library.profile.id, library.source, library.target) !=
                (p.get('game'), p.get('source'), p.get('target'))
                or type(p.get('expires')) is not int or time.time() >= p['expires']
                or type(p.get('max_rows')) is not int or p['max_rows'] < 0
                or type(p.get('replace_service',False)) is not bool
                or p.get('replace_service') and ('translate' not in self.actions or self.provider=='google_free')
                or ('max_patch_age_months' in p and (
                    type(p['max_patch_age_months']) is not int or not 0 <= p['max_patch_age_months'] <= 120))
                or self.provider not in ('external_llm', 'google_free', 'chatgpt')
                or self.provider != 'external_llm' and p['game'] != 'ck3'
                or self.provider == 'chatgpt' and (
                    not p.get('provider_ref') or not isinstance(p.get('model'), str) or not p['model'].strip()
                    or type(p.get('max_requests')) is not int or p['max_requests'] < 1
                    or type(p.get('batch')) is not int or not 1 <= p['batch'] <= 250)
                or not self.actions or self.actions - {'search','install','translate','apply','write','publish'}
                or ('publish' in self.actions and (
                    not p.get('mod') or p['game'] != 'ck3' or p.get('rights') is not True
                    or not p.get('owner_ref') or not isinstance(p.get('item'), str)
                    or p.get('visibility') not in ('private','friends','unlisted','public')
                    or type(p.get('require_original')) is not bool or not isinstance(p.get('versions'), list)
                    or 'translate' in self.actions and 'apply' not in self.actions))
                or ('install' in self.actions and ('search' not in self.actions or not p.get('account_ref')
                                                   or p['game'] != 'ck3' or not p.get('playset')))
                or ('apply' in self.actions and 'translate' not in self.actions)
                or ('write' in self.actions and 'apply' not in self.actions)
                or bool(p.get('playset')) == bool(p.get('mod'))
                or json.loads(self.path.read_text(encoding='utf-8-sig')) != p):
            raise PermissionError('Invalid or revoked delegation')

    def check_publication(self, library: Library, details: dict, *, owner: str | None = None) -> None:
        self.check(library)
        p = self.policy
        with closing(sqlite3.connect(self.store)) as con:
            state = self._load(con)
        if ('publish' not in self.actions or not state or len(state['rows']) != 1
                or state['rows'][0]['id'] != details['id'] or not details['gallery']
                or state['rows'][0].get('request_id') != details['request_id']
                or any(p[k] != details[k] for k in ('visibility','item','versions','require_original'))
                or owner is not None and _digest(owner)[:16] != p['owner_ref']):
            raise PermissionError('Outside publication scope')

    def paused(self, con: sqlite3.Connection) -> bool:
        return bool(con.execute('SELECT 1 FROM assignment_pauses WHERE id=?', (self.key,)).fetchone())

    def reserve_request(self) -> None:
        """Charge a slot before each provider call, including incomplete-batch splits."""
        from ck3loc.providers.base import ProviderPaused

        self.check(self.library)
        with closing(sqlite3.connect(self.store)) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS assignment_usage(id TEXT PRIMARY KEY, calls INTEGER)')
            con.execute('INSERT OR IGNORE INTO assignment_usage VALUES(?,0)', (self.key,))
            if self.paused(con) or not con.execute(
                    'UPDATE assignment_usage SET calls=calls+1 WHERE id=? AND calls<?',
                    (self.key, self.policy['max_requests'])).rowcount:
                raise ProviderPaused('Assignment paused or request limit reached')

    def execute(self, library: Library, operation: str) -> dict:
        self.check(library)
        with closing(sqlite3.connect(self.store)) as con:
            con.execute('CREATE TABLE IF NOT EXISTS assignments(id TEXT PRIMARY KEY, scope TEXT, '
                        'authority TEXT, payload TEXT)')
            con.execute('CREATE TABLE IF NOT EXISTS assignment_pauses(id TEXT PRIMARY KEY)')
            if operation in ('assignment_status','assignment_stop'):
                state = self._load(con) or dict(state='new')
                if operation == 'assignment_stop':
                    with con:
                        con.execute('INSERT OR IGNORE INTO assignment_pauses VALUES(?)', (self.key,))
                return dict(state, paused=True) if self.paused(con) else state
            try:
                with FileLock(self.store.with_suffix('.assignment.lock'), timeout=0):
                    state = self._load(con)
                    if operation == 'assignment_resume':
                        with con:
                            con.execute('DELETE FROM assignment_pauses WHERE id=?', (self.key,))
                        if state and state.pop('provider_paused', False):
                            for row in state['rows']:
                                if row.get('reason') == 'provider_paused' and 'job_id' not in row:
                                    row.update(state='ready')
                                    row.pop('reason')
                    if self.paused(con):
                        return dict(state or dict(state='new'), paused=True)
                    state = state or self._start()
                    if state['state'] == 'completed':
                        return state
                    runner = _Runner(self, con, state)
                    try:
                        return runner.advance()
                    except _Paused:
                        runner.save()
                        return dict(state, paused=True)
            except Timeout:
                raise chat_changes.OperationConflict('Assignment running') from None

    def _load(self, con):
        entry = con.execute('SELECT scope,authority,payload FROM assignments WHERE id=?',
                            (self.identity,)).fetchone()
        if entry and entry[:2] != (self.scope, self.key):
            raise PermissionError('Changed assignment')
        return json.loads(entry[2]) if entry else None

    def _start(self):
        p = self.policy
        state = dict(task=p['task'], game=p['game'], source=p['source'], target=p['target'],
                     actions=sorted(self.actions), expires=p['expires'], max_rows=p['max_rows'],
                     provider=self.provider, requests=0, rows=[], state='running')
        if self.provider == 'chatgpt':
            state['max_requests'] = p['max_requests']
        ids = [p.get('mod')]
        if p.get('playset'):
            from ck3loc.infra.playsets import read_playsets
            sets = read_playsets(p['game'])
            selected = [s for s in sets if (s['active'] if p['playset']=='active'
                                             else s['id']==p['playset'])]
            if not selected and p['playset'] != 'active':
                selected = [s for s in sets if s['name'].casefold()==p['playset'].casefold()]
            if len(selected) != 1:
                return dict(state, state='choose_playset',
                            choices=[dict(id=s['id'], name=s['name']) for s in sets])
            item = selected[0]
            state.update(playset_id=item['id'], revision=item['revision'])
            ids = [mid for mid, entry in item['entries'].items() if entry['enabled']]
        mods = {m.mod_id:m for m in self.library.iter_mods()}
        if p.get('mod') and p['mod'] not in mods:
            ids = [m.mod_id for m in mods.values() if m.name.casefold()==p['mod'].casefold()]
            if len(ids) != 1:
                return dict(state, state='choose_mod', choices=ids)
        for mid in ids:
            row = dict(id=mid, state='new', outbound=0, requests=0, steps={}, rollback=[])
            state['rows'].append(row)
            if mid not in mods:
                row.update(state='skipped', reason='missing')
                continue
            snapshot = self.library.read(mods[mid].path)
            row.update(name=mods[mid].name, revision=snapshot.revision)
            if not snapshot.complete or snapshot.patch:
                row.update(state='skipped', reason='patch' if snapshot.patch else 'incomplete')
        return state


class _Runner:
    def __init__(self, grant, con, state):
        self.grant = grant
        self.library = grant.library
        self.con = con
        self.state = state
        self.actions = grant.actions

    def save(self):
        g = self.grant
        with self.con:
            self.con.execute('INSERT OR REPLACE INTO assignments VALUES(?,?,?,?)',
                             (g.identity, g.scope, g.key, json.dumps(self.state)))

    def call(self, name, **args):
        return execute(self.library, name, args, client=self.grant.client)

    def members(self):
        from ck3loc.infra.playsets import read_playsets
        for item in read_playsets(self.library.profile.id):
            if item['id'] == self.state['playset_id']:
                return item
        raise chat_changes.StalePlan('Playset unavailable')

    def confirm_order(self, row, step):
        from .playset_changes import _backup_store, _read_backup

        backup = _read_backup(*_backup_store(self.library), step['token'])
        if (_digest(backup) != step['fingerprint'] or backup['id'] != row['id']
                or backup['patch'] != row['patch'] or backup['playset_id'] != self.state['playset_id']):
            raise chat_changes.StalePlan('Backup mismatch')
        current = self.members()
        expected = {r['id']:dict(enabled=r['enabled'], position=r['position']) for r in backup['after']}
        if current['entries'] != expected:
            raise chat_changes.StalePlan('Unexpected launcher changes')
        row['backup_id'] = step['token']
        self.state['revision'] = current['revision']
        undo = dict(action='playset_undo', backup_id=step['token'])
        if undo not in row['rollback']:
            row['rollback'].insert(0, undo)
        if 'result' not in step:
            step.update(state='recovered', result=dict(backup_id=step['token'], status=backup['status']))
        self.save()

    def guard(self, row):
        if self.grant.paused(self.con):
            raise _Paused
        self.grant.check(self.library)
        if 'playset_id' in self.state:
            current = self.members()
            if (current['revision'] != self.state['revision'] or
                    self.grant.policy.get('playset') == 'active' and not current['active']):
                raise chat_changes.StalePlan('Playset changed')
        mod = next((m for m in self.library.iter_mods() if m.mod_id == row['id']), None)
        if not mod or self.library.read(mod.path).revision != row['revision']:
            raise chat_changes.StalePlan('Original changed')

    def recover_local(self, row, action, step):
        """Recover from committed evidence only. A matching filename alone is insufficient."""
        from ck3loc.core import db, jobs

        if action == 'write':
            outputs = self.call('outputs_verify', id=row['id'])['files']
            actual = {f['path']: f['digest'] for f in outputs if f['state'] == 'ok'}
            expected = step.get('outputs')
            if expected and all(actual.get(k) == v for k,v in expected.items()):
                return dict(written=len(expected), backups=None)
        if action in ('apply','draft'):
            path = db.database_path(self.library.profile.id)
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
                con.row_factory = sqlite3.Row
                project = con.execute('''SELECT id FROM translation_projects WHERE mod_id=?
                    AND source_lang=? AND target_lang=?''',
                    (row['id'], self.library.source, self.library.target)).fetchone()
                if project and action == 'draft':
                    receipt = 'agent-' + row['plan_id']
                    accepted = _object(self.library, 'accepted', token=receipt)
                    job = con.execute("""SELECT id FROM translation_jobs WHERE project_id=?
                        AND provider='external_llm' AND json_extract(options,'$.receipt')=?""",
                        (project['id'], receipt)).fetchone()
                    if job and accepted['plan_id'] == row['plan_id']:
                        return chat_changes._job_report(self.library, [job['id']])
                if project and action == 'apply':
                    token = step['token']
                    if con.execute("""SELECT 1 FROM translation_actions WHERE id=? AND project_id=?
                                       AND kind='apply'""", (token, project['id'])).fetchone():
                        safe = {r.key for r in jobs.preview_undo(con, token) if r.change == 'restore'}
                        if safe == set(row['keys']):
                            return dict(action_id=token, changed=sorted(safe), conflicts=[])
        raise RuntimeError('Unconfirmed change')

    def change(self, row, action, *, label=None, **args):
        steps = row['steps']
        label = label or action
        if label in steps:
            step = steps[label]
            if 'result' not in step:
                result = self.recover_local(row, action, step)
                step.update(result=result, state='recovered')
                self.save()
            return step['result']
        self.guard(row)
        args.update(action=action)
        plan = chat_changes._run(self.library, args)
        if action in ('translate','resume'):
            policy = self.grant.policy
            if (plan['provider'] != self.grant.provider or plan['billing'] not in ('none','subscription')
                    or plan['provider'] == 'chatgpt' and (
                        plan['account_ref'] != policy['provider_ref'] or plan['model'] != policy['model']
                        or plan['batch'] != policy['batch'])):
                raise PermissionError('Different service or cost')
        if action == 'subscribe' and plan['account_ref'] != self.grant.policy['account_ref']:
            raise PermissionError('Account changed')
        if action == 'write' and (plan['delete'] or plan['skipped'] or plan['mode'] != row['write_mode']
                                  or not set(row['keys']) <= {k for f in plan['files'] for k in f['keys']}):
            raise ValueError('Review output changes')
        if action == 'apply' and set(plan['selected']) != set(row['keys']):
            raise ValueError('Review draft changes')
        if action == 'patch_link' and plan['previous'] and plan['previous'][1]:
            raise ValueError('Existing manual selection')
        if action == 'playset_apply' and plan['compatibility'] != 'same':
            raise chat_changes.StalePlan('Patch changed')
        self.guard(row)
        step = dict(token=uuid.uuid4().hex, fingerprint=_digest(plan), state='unconfirmed')
        if action == 'write':
            step['outputs'] = {f['path']: f['digest'][:16] for f in plan['files']
                               if f['kind'] != 'manifest'}
        steps[label] = step
        self.save()
        self.grant.check(self.library)
        result = chat_changes._run(self.library, args, step['fingerprint'], step['token'],
                                   assignment=self.grant)
        step.update(result=result, state='unconfirmed' if result.get('state') in ('unknown','unconfirmed')
                    else 'completed')
        if action == 'subscribe' and not plan['subscribed'] and result.get('state') == 'subscribed':
            row['rollback'].insert(0, dict(action='unsubscribe', item=args['item']))
        if action == 'playset_apply':
            self.confirm_order(row, step)
        if action == 'patch_link':
            row['rollback'].insert(0, dict(action='patch_auto', id=row['id']))
        self.save()
        return result

    def advance(self):
        if self.state['state'] in ('choose_playset','choose_mod'):
            return self.state
        self.state['state'] = 'running'
        self.save()
        for phase in (self.connect, self.translate):
            for row in self.state['rows']:
                if phase == self.translate and row.get('reason') == 'check_workshop_status':
                    row.update(state='recovering')
                if row['state'] in ('completed','skipped','review'):
                    continue
                try:
                    if self.grant.paused(self.con):
                        raise _Paused
                    phase(row)
                except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                    row.update(state='review', reason=type(exc).__name__)
                self.save()
        states = {r['state'] for r in self.state['rows']}
        self.state['state'] = next((s for s in ('waiting_agent','installing','waiting_steam','review') if s in states),
                                   'completed')
        self.save()
        return self.state

    def connect(self, row):
        if row['state'] == 'waiting_steam':
            if row['retry_at'] > time.time():
                return
            row.pop('retry_at')
            row.update(state='new')
        if row['state'] not in ('new','installing'):
            return
        if 'playset_apply' in row['steps'] and 'backup_id' not in row:
            self.confirm_order(row, row['steps']['playset_apply'])
        self.guard(row)
        mid = row['id']
        scope = self.scope()
        if 'search' not in self.actions or not mid.isdecimal():
            row.update(state='ready')
            return
        if 'patch' not in row:
            report = self.call('collection_report', ids=[mid], **scope)
            row['before'] = report['remaining']
            if not row['before']:
                row.update(state='ready', remaining=0)
                return
            if self.state.get('steam_retry_at',0) > time.time():
                row.update(state='waiting_steam', retry_at=self.state['steam_retry_at'])
                return
            self.state.pop('steam_retry_at',None)
            group, = self.call('workshop_search', ids=[mid])['rows']
            row.update(search=group['status'], matches=group['matches'])
            if group.get('retry_after'):
                retry_at = time.time() + group['retry_after']
                self.state['steam_retry_at'] = retry_at
                if not row.get('search_retried'):
                    row.update(state='waiting_steam', retry_at=retry_at, search_retried=True)
                    return
            if group['status'] in ('partial','unavailable'):
                row.update(state='review', reason='search_incomplete')
                return
            from ck3loc.core.community_db import configured_workshop_id
            excluded = {'3799038632', configured_workshop_id()}
            candidates = [m for m in group['matches'] if m['dependency'] and not m['conflict']
                          and m['compatibility'] != 'different' and m['mod_id'] not in excluded
                          and m.get('language_match') is not False and m.get('game_match') is not False]
            if 'max_patch_age_months' in self.grant.policy:
                from .collection import patch_date_fits
                age = self.grant.policy['max_patch_age_months']
                candidates = [m for m in candidates if patch_date_fits(
                    group.get('workshop_date',''),m.get('modified') or '',age)]
            if 'install' not in self.actions or not candidates:
                row.update(state='ready')
                return
            if len(candidates) != 1 or not scope:
                row.update(state='review', reason='choose_patch_or_playset')
                return
            candidate, = candidates
            row.update(patch=candidate['mod_id'], download=not candidate['installed'], state='installing')
            self.save()
        item = row['patch']
        if row['download']:
            if 'subscribe' not in row['steps']:
                self.change(row, 'subscribe', item=item)
            status = self.call('workshop_installation', item=item, wait_seconds=2)
            if status['account_ref'] != self.grant.policy['account_ref']:
                raise PermissionError('Account changed')
            row['installation'] = status
            if not status['subscribed'] or not status['installed']:
                return
        pair = dict(id=mid, patch=item)
        choice = dict(pair, playset_id=scope['playset_id'])
        plan = self.call('collection_patch_plan', **choice)
        row.update(covered=plan.get('covered'), compatibility=plan.get('compatibility'))
        if plan['blockers'] or plan.get('compatibility') != 'same':
            row.update(state='review', reason='patch_unverified')
            return
        if not plan['connected']:
            self.change(row, 'playset_apply', **choice)
        if not self.call('collection_patch_plan', **choice)['connected']:
            raise ValueError('Order not confirmed')
        self.change(row, 'patch_link', **pair)
        row.update(state='ready', connected=True)

    def scope(self):
        if 'playset_id' not in self.state:
            return {}
        return dict(playset_id=self.state['playset_id'], playset_revision=self.state['revision'])

    def refresh_order(self, row):
        """Retain a pending agent response only across our own verified order changes."""
        saved = _object(self.library, 'plan', token=row['plan_id'])
        if saved['args']['playset_revision'] == self.state['revision']:
            return
        args = dict(saved['args'], **self.scope())
        plan = _plan(self.library, args)
        if (saved.get('assignment') != self.grant.key
                or saved.get('content') != _translation_digest(plan)):
            raise chat_changes.StalePlan('Translation inputs changed')
        updated = dict(saved, args=args, digest=_digest(plan))
        with self.con:
            changed = self.con.execute("""UPDATE objects SET payload=? WHERE id=? AND scope=?
                AND kind='plan' AND payload=?""", (json.dumps(updated), row['plan_id'],
                                                   self.grant.scope, json.dumps(saved)))
            if not changed.rowcount:
                raise chat_changes.StalePlan('Plan unavailable')

    def translate(self, row):
        if row['state'] in ('installing','waiting_steam'):
            return
        if self.state.get('provider_paused') and 'plan_id' not in row:
            row.update(state='review', reason='provider_paused')
            return
        if 'translate' not in self.actions or 'publication_package' in row['steps']:
            self.finish(row)
            return
        self.guard(row)
        mid = row['id']
        if row.get('plan_id') and self.scope() and row['state'] == 'waiting_agent' and 'draft' not in row['steps']:
            self.refresh_order(row)
        if 'plan_id' not in row:
            args = dict(ids=[mid], provider=self.grant.provider, use_memory=False, workers=1, **self.scope())
            if self.grant.policy.get('replace_service'):
                args['replace_service'] = True
            if self.grant.provider == 'chatgpt':
                args.update(model=self.grant.policy['model'], batch=self.grant.policy['batch'])
            plan = _plan(self.library, args)
            if args.get('replace_service'):
                row['replace_count'] = plan['replace_count']
            row['glossary'] = plan['glossary']
            if not plan['total']:
                row.update(remaining=0)
                self.finish(row)
                return
            if (sum(r['outbound']+r.get('glossary',0) for r in self.state['rows'] if r is not row)
                    + plan['total'] > self.state['max_rows']):
                row.update(state='review', reason='row_limit')
                return
            project, = plan['projects']
            if plan['provider'] == 'chatgpt':
                row.update(model=plan['model'], provider_ref=plan['account_ref'], batch=plan['batch'])
                if self.state['requests'] + plan['requests'] > self.grant.policy['max_requests']:
                    row.update(state='review', reason='request_limit')
                    return
            saved = dict(args=args, digest=_digest(plan), assignment=self.grant.key, content=_translation_digest(plan),
                         coverage={mid:dict(summary=project['summary'], requests=plan['requests'])})
            row.update(plan_id=_object(self.library,'plan',saved), keys=project['keys']+[hit['key'] for hit in project['reused']],
                       outbound=plan['outbound'], provider=plan['provider'], planned_requests=plan['requests'],
                       parts=plan['parts'], guidance=project['guidance'], write_mode=project['write'],
                       state='waiting_agent' if plan['provider']=='external_llm' else 'translating')
        job = self.agent_draft(row) if row['provider']=='external_llm' else self.service_draft(row)
        if job is None:
            return
        if row.get('glossary'):
            row.update(state='review', reason='glossary_review', job_id=job['job_id'])
            return
        self.apply(row, job)

    def agent_draft(self, row):
        receipt = 'agent-' + row['plan_id']
        if 'draft' not in row['steps']:
            item = self.con.execute("SELECT payload FROM objects WHERE id=? AND scope=? AND kind='inbox'",
                                    (receipt,self.grant.scope)).fetchone()
            if not item and not row['outbound']:
                from .inbox import submit
                submit(self.library,row['plan_id'],0,[],delegation=self.grant)
            rows = json.loads(item[0])['rows'] if item else {}
            row['received'] = len(rows)
            row['next_offset'] = next((i for i in range(row['outbound']) if str(i) not in rows), None)
            if row['next_offset'] is not None:
                return
        job, = self.change(row, 'draft', receipt=receipt)['projects']
        return job

    def service_draft(self, row):
        result = self.change(row, 'translate', plan_id=row['plan_id'])
        attempt = 0
        while True:
            row['requests'] = sum(s['result']['requests'] for s in row['steps'].values()
                                  if 'requests' in s.get('result', {}))
            self.state['requests'] = sum(r['requests'] for r in self.state['rows'])
            job, = result['projects']
            row.update(job_id=job['job_id'], ready=job['ready'])
            if job['state'] == 'paused':
                self.state['provider_paused'] = True
                reason = ('request_limit' if self.grant.provider == 'chatgpt'
                          and self.state['requests'] >= self.grant.policy['max_requests']
                          else 'provider_paused')
                row.update(state='review', reason=reason)
                return None
            if not result['stopped'] or job['ready'] == len(row['keys']):
                return job
            self.guard(row)
            attempt += 1
            result = self.change(row, 'resume', label=f'resume_{attempt}',
                                 id=row['id'], job_id=job['job_id'])

    def apply(self, row, job):
        mid = row['id']
        row.update(job_id=job['job_id'])
        if job['errors'] or job['ready'] != row['outbound']:
            raise ValueError('Incomplete draft')
        if 'apply' in self.actions:
            applied = self.change(row, 'apply', id=mid, job_id=job['job_id'])
            row.update(action_id=applied['action_id'])
            undo = dict(action='undo', id=mid, action_id=row['action_id'])
            if undo not in row['rollback']:
                row['rollback'].insert(0, undo)
            if self.call('diagnostics', id=mid)['total']:
                raise ValueError('Review diagnostics')
            if 'write' in self.actions:
                self.change(row, 'write', id=mid)
                files = self.call('outputs_verify', id=mid)['files']
                row['verified'] = bool(files) and all(f['state']=='ok' for f in files)
                if not row['verified']:
                    raise ValueError('Output mismatch')
        report, = self.call('collection_report', ids=[mid], **self.scope())['rows']
        row.update(remaining=report['remaining'], translated=report['translated'], sources=report['sources'])
        self.finish(row)

    def finish(self, row):
        if 'publish' not in self.actions:
            row.update(state='completed')
            return
        from . import chat_workshop

        self.guard(row)
        p = self.grant.policy
        mid = row['id']
        options = dict(id=mid, include_cover=True, versions=p['versions'],
                       require_original=p['require_original'])
        if 'request_id' not in row:
            draft = self.call('publication_preview', id=mid)
            if draft['item'] != p['item'] or row.get('remaining'):
                raise ValueError('Publication target or coverage changed')
            language = draft['language']
            page = draft['pages'][language]
            if not p['item'] and not page['text'].strip() and 'publication_edit' not in row['steps']:
                description = p.get('description') or (
                    f"Локализация мода «{row['name']}». Строк в переводе — {draft['owned']}."
                    if language == 'ru' else
                    f"Localization for {row['name']}. Includes {draft['owned']} translated entries.")
                self.change(row, 'publication_edit', id=mid, language=language, title=page['title'],
                            description=description, revision=draft['draft_revision'])
                draft = self.call('publication_preview', id=mid)
            self.change(row, 'publication_package', revision=draft['draft_revision'], **options)
            if p['item']:
                options['item'] = p['item']
            request = self.call('workshop_request', visibility=p['visibility'], **options)
            row.update(request_id=request['request_id'])
            self.save()
        key = row['request_id']
        status = self.call('workshop_status', request_id=key)
        if status['state'] == 'pending':
            args = dict(action='workshop_send', action_id=self.grant.identity, request_id=key)
            plan = chat_workshop.change(self.library, args, '', delegation=self.grant)
            row.update(gallery_digest=plan['gallery_sha256'], database=plan['metadata']['database'])
            self.save()
            self.guard(row)
            try:
                status = chat_workshop.change(self.library, args, _digest(plan), delegation=self.grant)
            except OSError:
                status = self.call('workshop_status', request_id=key)
        elif status['state'] == 'unconfirmed' and status.get('assigned_id') and not p['item']:
            # Creation can be confirmed by an allocated ID and matching Steam evidence.
            # An updated timestamp cannot establish which files an existing item contains.
            from . import workshop_requests
            saved, _, _ = workshop_requests._read(self.library, key)
            if saved.get('owner', '')[:16] != p['owner_ref']:
                raise PermissionError('Owner changed')
            args = dict(action='workshop_reconcile', request_id=key)
            review = chat_workshop.reconcile(self.library, args, '')
            self.guard(row)
            try:
                status = chat_workshop.reconcile(self.library, args, _digest(review))
            except OSError:
                status = self.call('workshop_status', request_id=key)
        if (status['state'] == 'published' and (not status.get('metadata_confirmed')
                or status.get('observed_visibility') != p['visibility'])
                and row.get('reason') == 'check_workshop_status'):
            status = self.recover_bundle(row, status)
        previous = row.get('publication', {})
        if 'save_failed' in previous:
            status.setdefault('save_failed', previous['save_failed'])
        observed = status.get('observed_visibility')
        visibility = 'unconfirmed' if observed is None else (
            'confirmed' if observed == p['visibility'] else 'mismatch')
        row.update(publication=status, files_status=status['state'], visibility_status=visibility,
                   metadata_status=status.get('bundle', {}).get('state','unconfirmed'))
        if status['state'] == 'published' and status.get('metadata_confirmed') and visibility == 'confirmed':
            row.update(state='completed')
            row.pop('reason', None)
        else:
            row.update(state='review', reason='check_workshop_status')

    def recover_bundle(self, row, status):
        """Only reconcile attachments for a receipted upload, never replay the upload."""
        import hashlib
        from . import chat_workshop, publication, workshop_bundle, workshop_requests
        from .chat_subscription import _account

        item = status['published_id']
        mod = next(m for m in self.library.iter_mods() if m.mod_id == row['id'])
        draft = publication.load(self.library, mod)
        cover = chat_workshop._cover(draft)
        if (draft['id'] != item or not isinstance(cover, publication.CoverFiles)
                or hashlib.sha256(cover.gallery).hexdigest() != row['gallery_digest']):
            raise chat_changes.StalePlan('Publication changed')
        try:
            with closing(_account()) as account:
                owner = account.owner
        except PermissionError:
            return status
        if _digest(owner)[:16] != self.grant.policy['owner_ref']:
            raise PermissionError('Owner changed')
        self.guard(row)
        result = workshop_bundle.complete(
            self.library, row['id'], item, owner=owner, title=status['title'], versions=status['versions'],
            require_original=status['require_original'], cover=cover, database=row['database'],
            visibility=workshop_requests.VISIBILITY[status['visibility']])
        workshop_requests.record_bundle(self.library, row['request_id'], item, result)
        return self.call('workshop_status', request_id=row['request_id'])
