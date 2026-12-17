"""Scoped CK3 operations. Keeping a preview open holds no SQLite handles."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from time import monotonic
from uuid import uuid4

from ck3loc.core import db, exchange, jobs, ops, pipeline, settings, store, writer
from ck3loc.core.scanner import DEFAULT_LANGUAGES
from ck3loc.providers import registry

from .operations import preview_rows
from . import packages
from .projects import installed_view
from .records import saved_job
from .profile_output import OutputSource


@contextmanager
def project_context(library, mod, *, commit=False, existing_only=False, output_only=False):
    if ((library.profile.id != 'ck3' and not output_only)
            or mod.game != library.profile.id or not mod.path.is_dir()):
        raise ValueError('Мод недоступен')
    path = db.database_path(library.profile.id)
    if existing_only and commit:
        if not path.is_file():
            raise ValueError('Missing project database')
        con = sqlite3.connect(path.as_uri()+'?mode=rw',uri=True)
        con.row_factory = sqlite3.Row
        con.execute('PRAGMA foreign_keys=ON')
    elif commit:
        con = db.connect(game=library.profile.id)
    elif path.exists():
        con = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)
        con.row_factory = sqlite3.Row
    else:
        con = db.connect(Path(':memory:'))
    with closing(con):
        mid = mod.mod_id
        pair = mid, library.source, library.target
        record = con.execute('''SELECT * FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?''', pair).fetchone()
        mode = settings.get('write_mode')
        if not record and commit and not existing_only:
            pid = store.ensure_project(con, *pair, write_mode=mode)
            record = store.get_project(con, pid)
        project = dict(record) if record else dict(id=0, mod_id=mid, source_lang=library.source,
                                                   target_lang=library.target, write_mode=mode)
        pid = project['id']
        units = store.get_units(con, pid)
        if library.profile.id != 'ck3':
            from .profile_output import OutputContext
            yield OutputContext(con, OutputSource(mid, mod.path, library.read(mod.path), library), project, pid, units)
            return
        owned = {str(Path(r[0]).resolve()) for r in con.execute('SELECT abs_path FROM generated_outputs')}
        scan = ops.scan_mod(mod.path, [*DEFAULT_LANGUAGES, *pair[1:]], mod_id=mid, owned_paths=owned)
        ctx = ops.ProjectContext(con, scan, project, pid, units, [])
        ctx.rows = ops.project_rows(ctx.source_values, {k:dict(u) for k,u in units.items()},
                                    ctx.native_values, external_keys=ops.provider_keys_for(con, mid, library.target))
        ctx.provider = ops.get_provider(con, mid, library.target)
        yield ctx


def row(key, status, source='', before='', after='', selectable=False, mid=''):
    return dict(key=key, status=status, source=source, before=before, after=after,
                selectable=selectable, mid=mid)


def write_plan(ctx, *, built_at=''):
    if isinstance(ctx.scan, OutputSource):
        return ctx.scan.plan(ctx.conn, ctx.project, ctx.units)
    plan = writer.build_write_plan(ctx.scan, ctx.project, ctx.units,
                                   ctx.project.get('build_mode') or 'auto', bool(ctx.provider), built_at=built_at)
    if plan.write_mode not in (writer.IN_MOD, writer.PATCH_MOD):
        raise ValueError('Неизвестный режим записи')
    def check_path(path: Path) -> None:
        check_output_path(ctx, path, plan.write_mode)

    return writer.prepare_write_plan(ctx.conn, ctx.project_id, plan, check_path=check_path,
                                     check_retired=lambda path, mode: check_output_path(ctx, path, mode))


def check_output_path(ctx, path: Path, mode: str) -> None:
    """Check current and previous destinations against their own project roots."""
    if isinstance(ctx.scan, OutputSource):
        ctx.scan.check_output_path(path, mode)
        return
    if not path.is_absolute() or path.resolve() != path or '..' in path.parts or path.is_symlink():
        raise ValueError('Недопустимый путь прежней записи')
    target = ctx.project['target_lang']
    if mode == writer.IN_MOD:
        if not path.is_relative_to(ctx.scan.mod_dir / 'localization'):
            raise ValueError('Путь вне каталога локализации')
    elif mode == writer.PATCH_MOD:
        patch = writer.pdx_mod_dir().resolve() / f"ck3loc_{ctx.project['mod_id']}_{target}"
        if patch.parent != writer.pdx_mod_dir().resolve():
            raise ValueError('Недопустимый каталог патча')
        if path in (patch / 'descriptor.mod', patch / '.ck3loc/manifest.json',
                    patch.with_suffix('.mod')):
            return
        if not path.is_relative_to(patch / 'localization'):
            raise ValueError('Путь вне каталога патча')
    else:
        raise ValueError('Неизвестный режим прежней записи')
    if not path.name.startswith('zz_ck3loc_') or not path.name.endswith(f'_l_{target}.yml'):
        raise ValueError('Неизвестный файл прежней записи')


class ProjectTask:
    removal_files = ('removeServiceFiles', 'restoreServiceFiles')

    def __init__(self, library, mods, mid, kind, plan=None, job=''):
        self.library, self.mods, self.mid = library, mods, mid
        self.kind, self.job = kind, job
        self.plan = plan or {}
        self.batch = self.plan.get('batch', 40)
        self.provider = self.plan.get('provider', '')
        self.model = self.plan.get('model', '')
        self.entries = []
        self.selected = set()
        self.token = jobs.CancellationToken()
        self.paths = []
        self.folder = library.cache / 'exports' / uuid4().hex
        self.fmt, self.scope, self.size = 'jsonl', 'outdated', 500
        self.split = 'keys'
        self.package = {}
        self.package_name = 'LL_' + exchange._slug(mods[mid].name)[:18] + '_' + self.folder.name[:6] if mid in mods else ''
        self.message = ''
        self.progress = None
        self.metrics = (0, 0, 0)
        self.request_id = ''
        self.planned_requests = 0
        self.before_request = None
        self.live_rows = None
        self.waiting = (0, 0)
        self.on_wait = None
        self.pause_reason = ''
        self.drafts = []
        self.resume = False
        self.allowed = ''
        self.applied = None
        self.closing = False
        self.queue_mode = ''

    def context(self, mid='', commit=False):
        return project_context(self.library, self.mods[mid or self.mid], commit=commit,
                               output_only=self.kind in ('write', 'verify'))

    def preview(self):
        self.selected.clear()
        self.allowed = ''
        if self.kind in self.removal_files:
            return self._preview_removal_files()
        if self.kind=='reviewAgent':
            from .inbox import inspect
            self.proposals, data = inspect(self.library,self.job)
            def route(r):
                if r['route']=='glossary':
                    return 'Глоссарий · '+r['donor_name']
                if r['route']=='memory':
                    return 'Память · '+r['donor']
                return 'Строки игры' if r['route']=='vanilla' else 'MCP'
            self.entries = [row(r['key'],route(r),r['text'],r['target'],r['proposed'],mid=r['name'])
                            for r in self.proposals]
            self.message = f"Получено {len(self.entries)} из {data['total']}. Сверьте переводы перед созданием черновика."
            if self.entries and len(self.entries)==data['total']:
                self.allowed = 'acceptAgent'
            return
        if self.kind in ('reviewQuick', 'reviewBulk'):
            return self._preview_run()
        if self.kind == 'importMany':
            if self.paths:
                self._preview_imports()
            return
        if self.job:
            self.mid = saved_job(self.library, self.job)['mod_id']
            self.kind = 'draft'
        with self.context() as ctx:
            if self.job:
                self._preview_draft(ctx)
            elif self.kind == 'write':
                self.output = write_plan(ctx)
                self.entries = [row(str(f.abs_path), f.kind, ', '.join(f.keys))
                                for f in self.output.files]
                self.entries += [row(str(p), 'Удаление') for p in self.output.delete_paths]
                self.entries += [row(k, 'Пропуск', reason) for k,reason in self.output.skipped_keys]
                if self.output.files or self.output.delete_paths:
                    self.allowed = 'write'
            elif self.kind == 'verify':
                from .output_recovery import output_rows
                files = output_rows(ctx, self.mods[self.mid])
                self.entries = [row(item['path'], item['state'], selectable=item['recoverable'])
                                for item in files]
                self.baselines = {item['path']: item for item in files if item['recoverable']}
                if self.baselines:
                    self.allowed = 'restore'
            elif self.kind == 'remove':
                self.removal_project = ctx.project_id
                self.removal_sources = ctx.source_values
                self.entries = [row(r.key, ctx.units[r.key]['provider'], self.removal_sources[r.key], r.before, '', True)
                                for r in jobs.preview_service_removal(ctx)]
                self.baselines = {r['key']:jobs.unit_value(ctx.units[r['key']]) for r in self.entries}
                self.allowed = 'remove'
            elif self.kind == 'export':
                self.output = self._export(ctx)
                self.package = packages.preview(ctx,self.output,self.split,self.size,self.package_name)
                self.message = ''
                self.entries = [row(r['key'], p.path.name, r['source'], r['current_target'])
                                for p in self.output.parts for r in p.rows]
                if self.entries:
                    self.allowed = 'export'
            elif self.kind == 'import' and self.paths:
                self.report = exchange.import_files(ctx, self.paths)
                self.message = self.report.fatal or '    '.join(self.report.warnings)
                source = ctx.source_values
                self.entries = [row(r.key, 'Принято', source[r.key], after=r.target)
                                for r in self.report.accepted]
                self.entries += [row(r.key, 'Отклонено', r.reason) for r in self.report.rejected]
                if self.report.ok and self.report.accepted:
                    self.allowed = 'import'

    def _preview_removal_files(self):
        from .chat_removal import files
        from .operations import _digest

        restore = self.kind == 'restoreServiceFiles'
        self.file_args = dict(action='restore_service_files' if restore else 'remove_service_files',
                              id=self.mid, action_id=self.removal_id)
        self.entries = []
        try:
            plan = files(self.library, self.file_args)
        except ValueError as exc:
            self.message = {
                'No matching files': 'В игровых файлах нет выбранных переводов.',
                'No file receipt': 'Для этого удаления нет сохранённых копий файлов.',
                'Files already updated': 'Файлы уже обновлены.',
                'Removal or undo is incomplete': 'Сначала верните все строки этой операции.',
            }.get(str(exc), 'Файлы или проект изменились. Проверьте историю операций.')
            return
        self.files_revision = _digest(plan)
        for item in plan['files']:
            status = 'Восстановить' if restore else 'Удаление' if item['delete'] else 'Обновить'
            self.entries.append(row(Path(item['path']).name, status, item['path'],
                                    before=', '.join(item['keys'])))
        self.message = ('Проверьте файлы перед возвратом сохранённых копий.' if restore else
                        'Переводы удалены из проекта. Проверьте изменения перед записью в игру.')
        self.allowed = self.kind

    def _export(self, ctx):
        mod = self.mods[self.mid]
        snapshot = self.library.read(mod.path)
        if not snapshot.complete:
            raise ValueError('Не все файлы прочитаны')
        view = installed_view(self.library,mod,snapshot,self.mods)
        group = 'remaining' if self.scope=='outdated' else self.scope
        keys = {r.key for r in view.lines if r.category!='technical' and r.matches(group)}
        plan = exchange.plan_export(ctx,self.folder,self.fmt,'selected',keys,
                                    part_size=self.size if self.split=='keys' else None)
        if plan.unit_count!=len(keys):
            raise ValueError('Изменились строки экспорта')
        return plan

    def _preview_draft(self, ctx):
        job = ctx.conn.execute('SELECT * FROM translation_jobs WHERE id=?', (self.job,)).fetchone()
        self.provider, self.model = job['provider'], job['model']
        self.options = json.loads(job['options'] or '{}')
        self.batch = self.options.get('rows_per_request') or 40
        self.entries = [row(r.key, r.reason or r.change, r.source, r.before, r.after,
                            r.change in ('add','replace')) for r in jobs.preview_job(ctx, self.job)]
        self.resume = self.provider in registry.PROVIDERS and any(not r['after'] for r in self.entries)
        self.allowed = 'apply'

    def _preview_run(self):
        self.projects = [p for p in self.plan['projects'] if p['keys'] or p['reused']]
        if not self.projects or (self.kind == 'reviewQuick' and [p['id'] for p in self.projects] != [self.mid]):
            raise ValueError('Нет строк для перевода')
        self.mid = self.projects[0]['id']
        self.entries = []
        self.inputs = {}
        for p in self.projects:
            mid = p['id']
            memory = {r['key']:r for r in p['reused']}
            keys = set(p['keys']) | memory.keys()
            with self.context(mid) as ctx:
                rows = ops.rows_to_translate(ctx, 'selected', keys)
            if len(rows) != len(keys):
                raise ValueError('Состав строк изменился')
            self.inputs[mid] = rows
            for r in rows:
                hit = memory.get(r['key'], {})
                route = ('Глоссарий    '+str(hit['donor_name']) if hit.get('method')=='glossary' else
                         'Строки игры' if hit.get('method')=='vanilla' else
                         'Память    '+hit['provider'] if hit else self.provider)
                self.entries.append(row(r['key'], route, r['source'], r['current_target'],
                                        hit.get('target',''), mid=p['name']))
        if self.provider=='external_llm':
            self.allowed = 'export' if self.plan['parts'] else 'start'
            if self.plan['reused']:
                self.message = (f"В черновики из локальных источников: {self.plan['reused']}. "
                                f"Во внешнюю LLM: {self.plan['outbound']}.")
        else:
            self.allowed = 'start'

    def _export_projects(self):
        preview_rows(self.library, self.plan['plan_id'], 0, 1)
        written = 0
        for i,p in enumerate(self.projects,1):
            if not p['keys']:
                continue
            mid = p['id']
            with self.context(mid,True) as ctx:
                plan = exchange.plan_export(ctx,self.folder/f'mod-{i:04d}',what='selected',
                                            keys=set(p['keys']),part_size=self.plan['part_size'])
                expected = {r['key']:r for r in self.inputs[mid]}
                if (len(plan.parts)!=p['parts'] or plan.unit_count!=len(p['keys']) or
                        any(expected[r['key']]!=r for part in plan.parts for r in part.rows)):
                    raise ValueError('Изменились строки экспорта')
                exchange.write_export(ctx,plan)
                written += len(plan.parts)
        self.allowed = ''
        if self.plan['reused']:
            self._run(local_only=True)
        self.message = f'Частей выгружено: {written}    {self.folder}'

    def _preview_imports(self):
        self.entries = []
        self.reports = {}
        with closing(db.connect(game=self.library.profile.id)) as con:
            routes, errors = exchange.route_files(con,self.paths)
            for pid,paths in routes.items():
                project = store.get_project(con,pid)
                if (not project or project['mod_id'] not in self.mods or
                        (project['source_lang'],project['target_lang'])!=(self.library.source,self.library.target)):
                    errors.append(f'Проект {pid} недоступен для текущей языковой пары')
                    continue
                mid = project['mod_id']
                with self.context(mid) as ctx:
                    report = exchange.import_files(ctx,paths)
                    sources = ctx.source_values
                    errors.extend(report.warnings)
                    name = f'{self.mods[mid].name}    {mid}'
                    self.entries.extend(row(r.key,'Принято',sources[r.key],after=r.target,mid=name)
                                        for r in report.accepted)
                    self.entries.extend(row(r.key,'Отклонено',r.reason,mid=name) for r in report.rejected)
                    if report.ok and report.accepted:
                        self.reports[mid] = (paths,report)
        self.message = '    '.join(errors)
        self.allowed = 'import' if self.reports else ''

    def _stage_projects(self):
        self.allowed = ''
        for mid,(paths,report) in self.reports.items():
            with self.context(mid,True) as ctx:
                if exchange.import_files(ctx,paths)!=report:
                    raise ValueError('Изменился импорт. Проверьте уже созданные черновики.')
                self.drafts.append(exchange.stage_import(ctx,report))
        self.job = self.drafts[0]
        self.kind = 'draft'
        self.message = f'Черновиков создано: {len(self.drafts)}'
        self.preview()

    def _translate(self, ctx, rows, jid):
        options = {'model':self.model} if self.model else {}
        if self.provider == 'openai':
            from ck3loc.providers.presets import endpoint
            address = self.options.get('base_url')
            if not address or address != endpoint(settings.get('openai_base_url')):
                raise ValueError('Проверьте адрес сервера и создайте новый план')
            options['base_url'] = address
        if self.options.get('web_pack'):
            options['web_pack'] = True
            options['web_workers'] = self.options.get('workers',1)
        if self.options.get('response_tokens'):
            options['response_tokens'] = self.options['response_tokens']
        provider = registry.make_provider(self.provider, **options)
        if self.options.get('service_ref'):
            from .service_plan import service_ref
            if self.options['service_ref'] != service_ref(provider):
                raise ValueError('Подключение изменилось. Проверьте план перевода.')
        if self.options.get('account') and self.options['account'] != getattr(provider, 'registration', ''):
            raise ValueError('Аккаунт изменился')
        if self.options.get('adaptive') or self.provider.endswith('_free') and hasattr(provider,'cooldown'):
            from ck3loc.providers.cooldown import Cooldown

            def waiting(until, attempt):
                self.waiting = (until, attempt)
                if self.on_wait:
                    self.on_wait()

            service = self.provider
            if self.options.get('adaptive'):
                from .service_plan import service_ref
                service += '-' + service_ref(provider)
            provider.cooldown = Cooldown(self.library.cache, service, self.token, notify=waiting)
        previous = self.metrics
        prior = self.options.get('mcp_progress', {}).get('requests') if self.kind == 'draft' else 0
        started = monotonic()
        baseline = None

        def metrics(requests, ready, errors):
            nonlocal baseline
            self.metrics = (previous[0]+requests, previous[1]+ready, previous[2]+errors)
            if not self.request_id:
                return
            first = baseline is None
            if first:
                baseline = ready  # Reused rows and results of an earlier run.
            elapsed = monotonic() - started
            progress = dict(request_id=self.request_id, planned_requests=self.planned_requests,
                            run_requests=requests, requests=None if prior is None else prior + requests,
                            rows_per_second=(ready - baseline) / elapsed if requests and elapsed else None)
            ctx.conn.execute("""UPDATE translation_jobs SET options=json_set(options,
                '$.mcp_progress', json(?)) WHERE id=? AND state='running'""", (jobs.encode(progress), jid))
            # The first callback follows pipeline setup and precedes any HTTP call.
            # Later snapshots commit together with their result rows at the end of each wave.
            if first:
                ctx.conn.commit()

        stats = pipeline.translate_rows(
            ctx, rows, provider, vanilla_lookup={}, job_id=jid, progress_cb=self.progress, metrics_cb=metrics,
            cancellation=self.token, rows_per_request=self.batch, before_request=self.before_request, live_rows=self.live_rows,
            workers=self.options.get('workers', 1),
            request_pause=self.options.get('request_pause', 0),
            use_vanilla=False, use_memory=False, allow_service_memory=False)
        if (self.closing and self.token.cancelled and stats.state=='stopped' and self.waiting[0]
                and self.provider.endswith('_free') and settings.get('resume_free_on_start')):
            with ctx.conn:
                raw = ctx.conn.execute('SELECT options FROM translation_jobs WHERE id=?',(jid,)).fetchone()[0]
                options = dict(json.loads(raw),resume_on_start=True,until=self.waiting[0])
                ctx.conn.execute("UPDATE translation_jobs SET options=? WHERE id=? AND state='stopped'",
                                 (jobs.encode(options),jid))
        self.pause_reason = stats.failed[-1][1] if stats.state == 'paused' and stats.failed else ''

    def _run(self, *, local_only=False):
        preview_rows(self.library, self.plan['plan_id'], 0, 1)
        self.options = dict(workers=self.plan.get('workers',1),response_tokens=self.plan.get('response_tokens',0),
                            request_pause=self.plan.get('request_pause',0),
                            rows_per_request=self.batch,web_pack=self.plan.get('web_pack',False))
        if self.plan.get('adaptive'):
            for field in ('adaptive','context_window','reserve_percent'):
                self.options[field] = self.plan[field]
        if self.provider == 'openai':
            self.options['base_url'] = self.plan['base_url']
        if self.plan.get('service_ref'):
            self.options['service_ref'] = self.plan['service_ref']
        for p in self.projects:
            if self.token.cancelled:
                break
            mid = p['id']
            if local_only and not p['reused']:
                continue
            with self.context(mid, True) as ctx:
                rows = self.inputs[mid]
                if local_only:
                    local_keys = {hit['key'] for hit in p['reused']}
                    rows = [r for r in rows if r['key'] in local_keys]
                if rows != ops.rows_to_translate(ctx, 'selected', {r['key'] for r in rows}):
                    raise ValueError('Строки изменились. Обновите план')
                if self.queue_mode:
                    self.options.update(queue_mode=self.queue_mode,
                                        revision=self.library.read(self.mods[mid].path).revision)
                jid = jobs.create_job(ctx, rows, 'glossary' if local_only else self.provider, self.model,
                                      options=self.options)
                self.drafts.append(jid)
                with ctx.conn:
                    for hit in p['reused']:
                        jobs.stage_result(ctx.conn, jid, hit['key'], hit['target'], hit['provider'],
                                          kind=hit['origin'], method=hit.get('method','memory'),model=hit.get('model',''))
                if p['keys'] and not local_only:
                    self.planned_requests = p['requests']
                    self._translate(ctx, rows, jid)
                    if self.pause_reason:
                        break
        if self.drafts:
            self.job = self.drafts[0]
            self.kind = 'draft'
            self.message = self.pause_reason or f'Черновиков создано: {len(self.drafts)}'
            self.preview()

    def run_quick(self, apply: bool) -> None:
        """One explicit single-project action. Applying never invokes the writer."""
        if self.kind!='reviewQuick' or self.provider=='external_llm' or self.library.profile.id!='ck3':
            raise ValueError('Откройте план перевода одного мода')
        if apply and self.plan.get('adaptive'):
            raise ValueError('Проверьте черновик перед применением')
        if apply and self.plan.get('glossary'):
            raise ValueError('Проверьте подстановки из глоссария перед применением')
        self.preview()
        self.perform('start')
        if not apply or not self.job:
            return
        ready = sum(bool(r['after']) for r in self.entries)
        self.message = self.pause_reason or (
            f'Готово {ready} из {len(self.entries)}. Проверьте сохранённые строки.' if ready else
            'Сервис не вернул пригодный перевод. Проверьте подключение и повторите запрос.')
        if self.token.cancelled or not self.entries or any(not r['after'] for r in self.entries):
            return
        # A long request may have outlived its source files or a manual edit.
        preview_rows(self.library,self.plan['plan_id'],0,1)
        with self.context(commit=True) as ctx, ctx.conn:
            ctx.conn.execute('BEGIN IMMEDIATE')
            ctx.units = store.get_units(ctx.conn,ctx.project_id)
            preview = jobs.preview_job(ctx,self.job)
            if any(jobs.protected_unit(ctx.units.get(r.key)) for r in preview):
                self.message = 'Сохранён черновик. В проекте есть ручные или проверенные строки.'
                return
            if self.token.cancelled or any(r.change=='blocked' for r in preview):
                return
            self.applied = jobs.apply_job(ctx,self.job,{r.key for r in preview})
        self.message = f'Перевод применён к проекту ({len(self.applied.changed)} строк). Запись в игру доступна отдельно.'
        self.allowed = ''

    def perform(self, action):
        if action == 'resume' and self.resume:
            with self.context(commit=True) as ctx:
                saved_job(self.library, self.job)
                keys = {r['key']:r['source'] for r in self.entries if not r['after']}
                rows = ops.rows_to_translate(ctx, 'selected', set(keys))
                if {r['key']:r['source'] for r in rows} != keys:
                    raise ValueError('Изменился исходный текст')
                self._translate(ctx, rows, self.job)
                self.message = self.pause_reason
            self.preview()
            return
        archive = action=='archive' and self.kind=='export' and self.allowed=='export'
        if not action or (action != self.allowed and not archive):
            raise ValueError('Обновите предпросмотр')
        if action in self.removal_files:
            from .chat_removal import files
            try:
                files(self.library, self.file_args, self.files_revision)
            except ValueError as exc:
                raise ValueError('Файлы или проект изменились. Проверьте историю операций.') from exc
            self.allowed = ''
            self.message = 'Файлы восстановлены.' if action == 'restoreServiceFiles' else 'Файлы обновлены.'
            for entry in self.entries:
                entry['status'] = 'Готово'
            return
        if action=='acceptAgent' and self.kind=='reviewAgent':
            from .inbox import accept
            return accept(self)
        if action=='export' and self.provider=='external_llm':
            return self._export_projects()
        if action=='import' and self.kind=='importMany':
            return self._stage_projects()
        if action == 'start':
            self.allowed = ''
            self._run(local_only=self.provider=='external_llm')
            return
        if action in ('apply', 'remove', 'restore') and not self.selected:
            raise ValueError('Выберите строки')
        if action == 'restore':
            from .output_recovery import restore_selected
            restore_selected(self.library, self.mid, [self.baselines[key] for key in sorted(self.selected)])
            self.message = ''
            self.preview()
            return
        with self.context(commit=True) as ctx:
            if action == 'write':
                if self.output != write_plan(ctx, built_at=self.output.built_at):
                    raise ValueError('Изменился план записи')
                writer.apply_write_plan(ctx.conn, ctx.project_id, self.output, ctx.scan, ctx.units)
                self.kind = 'verify'
                self.message = 'Запись завершена'
            elif action == 'apply':
                result = jobs.apply_job(ctx, self.job, self.selected)
            elif action == 'remove':
                sources = ctx.source_values
                if ctx.project_id != self.removal_project or any(
                        sources.get(k) != self.removal_sources[k] for k in self.selected):
                    raise ValueError('Изменился исходный текст')
                result = jobs.remove_service_translations(ctx, {k:self.baselines[k] for k in self.selected})
                if result.changed:
                    self.kind = 'removeServiceFiles'
                    self.removal_id = result.action_id
                    self.applied = result
            elif action == 'import':
                if exchange.import_files(ctx, self.paths) != self.report:
                    raise ValueError('Изменился импорт')
                self.job = exchange.stage_import(ctx, self.report)
                self.kind = 'draft'
                self.message = 'Импортировано в черновик'
            elif action in ('archive','export'):
                current = self._export(ctx)
                def manifest(plan):
                    return [(p.path.relative_to(plan.root), p.rows) for p in plan.parts]
                if manifest(self.output) != manifest(current) or self.output.guidance != current.guidance:
                    raise ValueError('Изменился состав экспорта')
                if archive:
                    check = packages.preview(ctx,current,self.split,self.size,self.package_name)
                    if check!=self.package:
                        raise ValueError('Изменились параметры архива или инструкция')
                    exchange.write_package([(ctx,packages.ordered_rows(current))],self.folder,
                                           self.fmt,name=self.package_name,single_folder=exchange._slug(self.package_name),
                                           **packages.split_options(self.split,self.size))
                else:
                    exchange.write_export(ctx, current)
                self.allowed = ''
                self.message = str(self.folder)
                return
            if action in ('apply','remove'):
                self.message = f'Изменено: {len(result.changed)}    Конфликты: {len(result.conflicts)}'
        self.preview()
