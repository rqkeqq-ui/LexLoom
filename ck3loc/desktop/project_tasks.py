"""One foreground operation and independently tracked translation workers."""
from __future__ import annotations

from pathlib import Path
from time import monotonic

from PySide6.QtCore import QObject, Property, QThreadPool, QTimer, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from ck3loc.app.tasks import ProjectTask
from ck3loc.core import settings
from ck3loc.core.jobs import CancellationToken


class TaskController(QObject):
    changed = Signal()
    finished = Signal(object, str, object)
    processesChanged = Signal()
    progressed = Signal(object, int, int)
    waiting = Signal(object)
    liveRows = Signal(object, object)
    recovered = Signal(int,object)

    def __init__(self, bridge, parent):
        super().__init__(parent)
        self.bridge = bridge
        self.task = None
        self.background = {}
        self.serial = 0
        self._data = {}
        self.checked = set()
        self.recovering = None
        self.recovered.connect(self._recover,Qt.QueuedConnection)
        bridge.progressChanged.connect(self._load_queue)
        bridge.backgroundRequested.connect(self.minimize)
        self.changed.connect(self.processesChanged)
        self.finished.connect(self._receive, Qt.QueuedConnection)
        self.waiting.connect(self._waiting, Qt.QueuedConnection)
        self.liveRows.connect(self._live_rows, Qt.QueuedConnection)
        self.progressed.connect(self._progress, Qt.QueuedConnection)

    @Slot()
    def _load_queue(self):
        from ck3loc.app.recovery import interrupted
        b = self.bridge
        library,epoch = b.library,b.generation
        if not b.state['complete'] or not library or library.profile.id!='ck3':
            return
        scope = (library.profile.id,library.source,library.target)
        if scope in self.checked or self.recovering == epoch:
            return
        self.recovering = epoch
        mods,stop = b.mods.copy(),b.stop
        def read():
            try:
                tasks = interrupted(library,mods)
            except Exception:
                tasks = []
            if not stop.is_set():
                self.recovered.emit(epoch,tasks)
        QThreadPool.globalInstance().start(read,-1)

    @Slot(int,object)
    def _recover(self, epoch, tasks):
        from ck3loc.app.recovery import claim
        if self.bridge.generation!=epoch or self.bridge.stop.is_set():
            return
        library = self.bridge.library
        self.checked.add((library.profile.id,library.source,library.target))
        self.recovering = None
        for task in tasks:
            self.serial += 1
            task.started = monotonic()
            ready = sum(bool(r['after']) for r in task.entries)
            task.metrics = (0,ready,0)
            display = dict(id=self.serial,foreground=False,game=task.library.profile.id,
                           name=task.mods[task.mid].name,state='paused',done=ready,
                           total=len(task.entries),message='Проверьте черновик перед продолжением')
            self._details(task,display)
            self.background[task.token] = dict(task=task,display=display,
                data=dict(kind='draft',processId=self.serial,done=ready,runTotal=len(task.entries)))
            if (task.options.get('resume_on_start') and task.provider.endswith('_free')
                    and settings.get('resume_free_on_start')):
                display.update(state='running')
                def resume(t=task):
                    try:
                        if not claim(t):
                            t.pause_reason = 'Требуется подтверждение продолжения'
                        else:
                            prior = t.metrics[1]
                            t.progress = lambda done,total:self.progressed.emit(t.token,prior+done,prior+total)
                            t.on_wait = lambda:self.waiting.emit(t.token)
                            t.perform('resume')
                            t.message = 'Проверьте черновик перед применением'
                    except Exception as exc:
                        self.finished.emit(t.token,'resume',exc)
                    else:
                        self.finished.emit(t.token,'resume',None)
                    finally:
                        t.progress = t.on_wait = None
                QThreadPool.globalInstance().start(resume)
        self.processesChanged.emit()

    @Property('QVariantMap', notify=changed)
    def data(self):
        return self._data

    @Property('QVariantList',notify=processesChanged)
    def processes(self):
        rows = [r['display'] for r in reversed(self.background.values())]
        if self.task and self._data.get('stopping'):
            rows.insert(0,self._running_display(True))
        return rows

    def _running_display(self, foreground: bool) -> dict:
        task = self.task
        display = dict(id=self._data['processId'],foreground=foreground,
                       state='stopping' if task.token.cancelled else 'running',game=task.library.profile.id,
                       name=task.mods[task.mid].name if task.mid in task.mods else 'Массовый перевод',
                       done=self._data.get('done',0),total=self._data.get('runTotal') or self._data.get('total',0),
                       message='')
        self._details(task,display)
        return display

    @staticmethod
    def _details(task, display):
        requests, ready, errors = task.metrics
        elapsed = monotonic() - task.started
        rate = ready / elapsed if elapsed >= 2 and ready >= 3 else 0
        left = max(0, display['total'] - ready)
        display.update(until=task.waiting[0],attempt=task.waiting[1])
        display.update(provider=task.plan.get('provider') or task.provider, model=task.model or '', ready=ready, requests=requests,
                       errors=errors, planned=task.plan.get('requests',0), rate=round(rate*60),
                       eta=round(left/rate) if rate else 0)

    @Slot()
    def minimize(self):
        b,task = self.bridge,self.task
        if not task or not self._data.get('stopping') or b.state['system']!='task':
            return
        display = self._running_display(False)
        self.background[task.token] = dict(task=task,display=display,data=self._data)
        self.task = None
        self._data = {}
        b._emit(busy=False,system='')
        self.changed.emit()
        self.processesChanged.emit()

    def _entry(self, number):
        return next((r for r in self.background.values() if r['display']['id']==number),None)

    @Slot(int)
    def stopBackground(self, number):
        if self.task and self._data.get('stopping') and self._data.get('processId') == number:
            self.perform('stop')
            return
        record = self._entry(number)
        if record:
            record['task'].token.cancel()
            if record['display']['state']=='running':
                record['display']['state']='stopping'
            self.processesChanged.emit()

    @Slot(int)
    def restore(self, number):
        record = self._entry(number)
        b = self.bridge
        if not record or b.state['busy'] or b.state['system'] in ('task','publication','quick','bulk'):
            return
        task = record['task']
        if task.library!=b.library:
            b.note('Выберите исходную игру и языковую пару')
            return
        if task.mid in b.mods:
            b.openMod(task.mid)
        self.task = task
        del self.background[task.token]
        self.page = 0
        running = record['display']['state'] in ('running','stopping')
        self._data = record['data']
        if running:
            self.changed.emit()
        else:
            self._publish(record['data'].get('error',''))
        b._emit(system='task',busy=running)
        self.processesChanged.emit()

    def shutdown(self) -> bool:
        running = False
        for token,record in self.background.items():
            if record['display']['state'] in ('running','stopping'):
                if not token.cancelled:
                    record['task'].closing = True
                token.cancel()
                running = True
        return running

    def open(self, name: str, mid: str) -> None:
        b = self.bridge
        if b.state['busy']:
            return
        plan = b.state['plan'] if name in ('reviewQuick','reviewBulk') else None
        self.task = ProjectTask(b.library, b.mods.copy(), mid, name, plan,
                                b.record_parent if name in ('reviewSaved','reviewAgent') else '')
        if name in ProjectTask.removal_files:
            self.task.removal_id = b.record_parent
        self._data = dict(kind=name, rows=[], total=0, selected=0, page=0, pages=1)
        self.page = 0
        self.changed.emit()
        self._submit('preview')

    @Slot(int)
    def reviewRemovalFiles(self, index: int) -> None:
        b = self.bridge
        if (b.state['system'] != 'records' or b.state['section'] != 'changes' or
                b.state['busy'] or b.state['loadingRecords'] or not b.record_parent):
            return
        record = b._record(index)
        if record.get('kind') != 'remove_service' or record.get('mod_id') not in b.mods:
            return
        self.open('restoreServiceFiles' if record['undone'] else 'removeServiceFiles', record['mod_id'])

    @Slot(bool)
    def runQuick(self, apply: bool) -> None:
        b = self.bridge
        s = b.state
        if (s['system']!='quick' or s['advanced'] or s['game']!='ck3' or s['busy']
                or s['planning'] or s['planError'] or not s['plan'].get('total')
                or (s['planProvider']=='chatgpt' and s['plan']['outbound'] and not s['plan']['model'])
                or s['planProvider']=='external_llm' or s['active'] not in b.mods):
            return
        self.task = ProjectTask(b.library,b.mods.copy(),s['active'],'reviewQuick',s['plan'])
        self.page = 0
        self._data = dict(kind='reviewQuick', rows=[], total=s['plan']['total'], selected=0,
                          page=0, pages=1, name=s['name'], provider=s['planProvider'],
                          batch=self.task.batch, message='Перевод выполняется…')
        self._submit('quickApply' if apply else 'quickDraft')

    def _submit(self, action):
        task = self.task
        token = task.token = CancellationToken()
        task.waiting = (0,0)
        task.started = monotonic()
        task.metrics = (0,0,0)
        self._data.update(stopping=action in ('start','resume','quickApply','quickDraft'),
                          done=0, runTotal=0, error='')
        if self._data['stopping']:
            self.serial += 1
            self._data['processId'] = self.serial
        self.changed.emit()
        task.queue_mode = action
        self.bridge._emit(system='task', busy=True)
        def run():
            last = 0.0
            def progress(done, total):
                nonlocal last
                now = monotonic()
                if done <= 1 or done == total or now - last >= 0.1:
                    self.progressed.emit(token, done, total)
                    last = now
            task.progress = progress
            task.live_rows = lambda rows: self.liveRows.emit(token, rows)
            task.on_wait = lambda: self.waiting.emit(token)
            try:
                if action == 'preview':
                    task.preview()
                elif action in ('quickApply','quickDraft'):
                    task.run_quick(action=='quickApply')
                else:
                    task.perform(action)
            except Exception as exc:
                self.finished.emit(token, action, exc)
            else:
                self.finished.emit(token, action, None)
            finally:
                task.live_rows = task.progress = task.on_wait = None
        QThreadPool.globalInstance().start(run, 5)

    @Slot(object)
    def _waiting(self, token):
        if record := self.background.get(token):
            self._details(record['task'],record['display'])
            self.processesChanged.emit()
        elif self.task and self.task.token is token:
            until, attempt = self.task.waiting
            self._data.update(until=until,attempt=attempt,
                              message='Лимит запросов. Продолжим автоматически.' if until else 'Перевод выполняется…')
            self.changed.emit()

    @Slot(object, object)
    def _live_rows(self, token, rows):
        if record := self.background.get(token):
            record['data']['rows'] = rows
        elif self.task and self.task.token is token and self._data.get('stopping'):
            self._data['rows'] = rows
            self.changed.emit()

    @Slot(object, int, int)
    def _progress(self, token, done, total):
        if record := self.background.get(token):
            record['display'].update(done=done,total=total)
            self._details(record['task'],record['display'])
            record['data'].update(done=done,runTotal=total)
            self.processesChanged.emit()
            return
        if self.task and self.task.token is token and self._data.get('stopping'):
            self._data.update(done=done, runTotal=total)
            self.changed.emit()

    def _refresh_applied(self, task):
        b = self.bridge
        if b.library!=task.library or b.stop.is_set():
            return
        if b.state['busy']:
            QTimer.singleShot(200,self,lambda:self._refresh_applied(task))
        else:
            b.reconcile({task.mid})

    @Slot(object, str, object)
    def _receive(self, token, action, error):
        b = self.bridge
        if record := self.background.get(token):
            task = record['task']
            if error:
                task.allowed = ''
                task.resume = False
            record['data'].update(error=str(error) if error else '',stopping=False)
            state = 'stopped' if token.cancelled else 'paused' if task.pause_reason else 'done'
            display = record['display']
            task.waiting = (0,0)
            self._details(task,display)
            if state == 'done' and display['errors']:
                state = 'partial' if display['ready'] else 'error'
            display.update(state='error' if error else state,
                           message='Не удалось завершить перевод' if error else task.pause_reason or task.message)
            self.processesChanged.emit()
            if action=='quickApply' and task.applied is not None and not error:
                self._refresh_applied(task)
            return
        if not self.task or token is not self.task.token:
            return
        self.page = 0
        if error:
            self.task.allowed = ''
            self.task.resume = False
        if (action=='quickApply' and not error and not token.cancelled and self.task.applied is None
                and self.task.job and not any(r['after'] for r in self.task.entries)):
            b._emit(busy=False,system='quick',quickFailure=self.task.message)
            self.task = None
            self._data = {}
            self.changed.emit()
            return
        self._publish(str(error) if error else '')
        b._emit(busy=False)
        if action=='quickApply' and self.task.applied is not None and not error:
            b.command('home')
            b.note(self.task.message,'translation')
            b.reconcile({self.task.mid})
        elif action=='acceptAgent' and not error:
            b.reconcile({r['id'] for r in self.task.proposals})
        elif action in ('write', 'restore', 'remove', 'apply') or action in ProjectTask.removal_files:
            b.reconcile({self.task.mid}, disk=action in ('write', 'restore') or action in ProjectTask.removal_files)

    def _publish(self, error=''):
        t = self.task
        rows = [dict(r, selected=r['key'] in t.selected)
                for r in t.entries[self.page*50:self.page*50+50]]
        self._data = dict(kind=t.kind, mid=t.mid, job=t.job, name=t.mods[t.mid].name if t.mid in t.mods else '',
                          provider=t.provider, model=t.model, batch=t.batch, message=t.message,
                          selected=len(t.selected), rows=rows, total=len(t.entries), action=t.allowed,
                          reuse=t.plan.get('reused',0),
                          page=self.page, pages=max(1,(len(t.entries)+49)//50), error=error,
                          resume=t.resume, drafts=len(t.drafts), stopping=False, package=t.package,
                          parts=len(t.output.parts) if t.kind=='export' and hasattr(t,'output') else t.plan.get('parts',0))
        if t.kind in ProjectTask.removal_files and t.applied:
            self._data.update(removed=len(t.applied.changed), conflicts=len(t.applied.conflicts))
        self.changed.emit()

    @Slot(str, int)
    def select(self, action, index):
        t = self.task
        if self.bridge.state['busy'] or not t:
            return
        if action == 'page' and 0 <= index < self.data['pages']:
            self.page = index
        elif action == 'all':
            t.selected = {r['key'] for r in t.entries if r['selectable']}
        elif action == 'none':
            t.selected.clear()
        elif action == 'toggle' and 0 <= index < len(self.data['rows']):
            r = self.data['rows'][index]
            if r['selectable']:
                t.selected.symmetric_difference_update({r['key']})
        elif action == 'draft' and 0 <= index < len(t.drafts):
            t.job = t.drafts[index]
            self._submit('preview')
            return
        self._publish(self.data.get('error',''))

    @Slot(str, str, int)
    def configure(self, fmt, scope, size):
        self.packageOptions(fmt,scope,'keys',size)

    @Slot(str,str,str,int)
    def packageOptions(self, fmt, scope, mode, size):
        if (self.task and self.task.kind=='export' and self.bridge.state['system']=='task'
                and not self.bridge.state['busy']):
            self.task.split = mode
            self.task.fmt, self.task.scope, self.task.size = fmt, scope, size
            self._submit('preview')

    @Slot(str)
    def perform(self, action):
        t = self.task
        if not t or self.bridge.state['system'] != 'task':
            return
        if action == 'stop':
            t.token.cancel()
            self.processesChanged.emit()
            return
        if self.bridge.state['busy']:
            return
        if action in ProjectTask.removal_files and t.library != self.bridge.library:
            self.bridge.note('Выберите исходную игру и языковую пару')
            return
        if action == 'pick' and t.kind in ('import','importMany'):
            filters = '*.jsonl *.xliff *.xlf *.yml' + (' *.zip' if t.kind=='import' else '')
            files, _ = QFileDialog.getOpenFileNames(self.parent(), 'Импорт', '',f'Переводы ({filters})')
            if not files:
                return
            t.paths = list(map(Path, files))
            action = 'preview'
        elif action in ('export','archive') and t.allowed == 'export':
            path = QFileDialog.getExistingDirectory(self.parent(), 'Экспорт')
            if not path:
                return
            t.folder = Path(path) / t.folder.name
        self._submit(action)
