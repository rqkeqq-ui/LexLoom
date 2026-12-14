"""Non-modal desktop preferences. Credentials never become QML model properties."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from PySide6.QtCore import QObject, Property, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from ck3loc.app import publication
from ck3loc.app.provider_checks import check_failure, connection_status, model_ids
from ck3loc.core import i18n, settings
from ck3loc.core.i18n import tr
from ck3loc.core.profiles import PROFILES
from ck3loc.core.jobs import CancellationToken
from ck3loc.providers import chatgpt, registry
from ck3loc.providers.presets import preset_for_url, profile_values, saved_presets
from .first_run import CK3_LANG_TITLES


_FLAGS = {'resume_free_on_start','check_workshop_on_open','compact','collapsed','fetch_covers','show_covers_in_list','provider_detect',
          'notify_mcp','notify_translation','notify_glossary','notify_settings',
          'community_db_prompt_enabled','community_db_enabled','check_updates_on_start'}
_TEXT = {'llm_instructions','local_mods_path','steam_path','games_path','publication_description'}
_CHOICES = {'theme':('light','dark','system'),'write_mode':('in_mod','patch_mod'),
            'date_format':('dmy','mdy','ymd'),
            'coverage_format':('numbers','percent','both'),
            'publication_title':(publication.TITLE,'[{lang}] {mod}','{mod} ({lang})'),
            'source_lang':CK3_LANG_TITLES,'target_lang':CK3_LANG_TITLES,'ui_lang':i18n.UI_LANGUAGES}
_RANGES = {'provider_min_ratio':(.05,1.0),'provider_min_keys':(1,5000),
           'translate_workers':(1,8),'translate_pause':(0,600)}
_INDEX = {'source_lang','target_lang','steam_path','games_path','game_install_paths','local_mods_path'}


class Preferences(QObject):
    changed = Signal()
    finished = Signal(int,object)
    checked = Signal(str,int,object)

    def __init__(self, bridge, parent=None):
        super().__init__(parent)
        self.bridge = bridge
        self.serial = 0
        self.login_token = None
        self.pending = False
        self.finished.connect(self._receive,Qt.QueuedConnection)
        self.checked.connect(self._checked,Qt.QueuedConnection)
        self.check_ids = dict.fromkeys(registry.PROVIDERS,0)
        self._data = dict(
            health={name:dict(state='unchecked') for name in registry.PROVIDERS},
            current='',notice='',checking=False,saved=False,models=[],accounts=[],account='',
            providers=sorted((dict(id=k,title=v.info.title,key=v.info.needs_key,
                                    llm=v.info.wave==2,batch=v.batch_size,
                                    group=3 if k=='chatgpt' else 2 if v.info.wave==2 else int(v.info.needs_key))
                              for k,v in registry.PROVIDERS.items()),key=lambda p:p['group']),
            legacy=False,
            templates=list(_CHOICES['publication_title']),
            codes=list(CK3_LANG_TITLES),languages=list(CK3_LANG_TITLES.values()),
            locales=list(i18n.UI_LANGUAGES),titles=[name for name,_ in i18n.UI_LANGUAGES.values()])
        self._load()

    @Property('QVariantMap',notify=changed)
    def data(self):
        return self._data

    @Slot(str,str,str,result=str)
    def publicationTitle(self, name, target, template):
        return publication.title_for(name,target or 'russian',template)

    def sync(self) -> None:
        self._load()
        self.changed.emit()

    def _load(self):
        cfg = settings.load(default_covers=True)
        allowed = _FLAGS | _TEXT | _CHOICES.keys() | _RANGES.keys()
        values = {k:cfg[k] for k in allowed if k in cfg}
        if values.get('publication_title') in (None,publication.LEGACY_TITLE):
            values['publication_title'] = publication.TITLE
        values.update(provider=cfg['provider'])
        paths = cfg['game_install_paths']
        values['game_install_paths'] = paths if isinstance(paths, dict) else {}
        self._data['values'] = values
        self._data['accounts'] = [dict(id=a['client_id'],title=a.get('email') or a.get('label',''))
                                  for a in cfg.get('chatgpt_accounts',[]) if a.get('client_id')]
        self._data['account'] = cfg.get('chatgpt_account','')
        name = self._data['current']
        self._data['presets'] = [asdict(p) for p in saved_presets(cfg)]
        self._data.update(url=cfg.get('openai_base_url',''),model=cfg.get(name+'_model',''),
                          folder=cfg.get('yandex_folder_id',''),
                          preset=preset_for_url(cfg.get('openai_base_url','')))

    def _notify(self,message):
        self._data['notice'] = tr(message)
        self.changed.emit()

    @Slot(str, result=str)
    def folder(self, current: str) -> str:
        return QFileDialog.getExistingDirectory(self.parent(), tr('Выбрать папку'), current) or current

    @Slot('QVariantMap')
    def apply(self, values):
        cfg = settings.load(default_covers=True)
        for k,v in values.items():
            valid = ((k in _FLAGS and type(v) is bool) or (k in _TEXT and isinstance(v,str))
                     or (k == 'game_install_paths' and isinstance(v, dict)
                         and all(game in PROFILES and isinstance(path, str) for game, path in v.items()))
                     or (k in _CHOICES and isinstance(v,str) and v in _CHOICES[k])
                     or (k in _RANGES and type(v) in (float,int) and _RANGES[k][0]<=v<=_RANGES[k][1]))
            if not valid:
                self._notify('Проверьте параметры')
                return
        if values.get('source_lang',cfg['source_lang'])==values.get('target_lang',cfg['target_lang']):
            self._notify('Выберите разные языки')
            return
        diff = {k:v for k,v in values.items() if v!=cfg.get(k)}
        if self.bridge.state['busy'] and diff.keys() & _INDEX:
            self._notify('Дождитесь сохранения')
            return
        if diff:
            try:
                settings.save(diff)
            except OSError:
                self._notify('Не удалось сохранить настройки')
                return
            self.bridge.preferencesChanged(diff)
        self._load()
        self._notify('Настройки сохранены')

    def _invalidate(self, name):
        self.check_ids[name] += 1
        self._data['health'][name] = dict(state='unchecked')

    @Slot(str)
    def checkConnection(self, name):
        if name not in registry.PROVIDERS or self.pending:
            return
        self._invalidate(name)
        token = self.check_ids[name]
        cfg = settings.load()
        self._data['health'][name] = dict(state='checking')
        self.changed.emit()
        send = self.checked.emit

        def probe():
            try:
                status = connection_status(name,cfg)
            except Exception as exc:
                status = check_failure(exc)
            status['checked'] = datetime.now().isoformat(timespec='minutes')
            try:
                send(name,token,status)
            except RuntimeError:
                pass
        QThreadPool.globalInstance().start(probe)

    @Slot(str,int,object)
    def _checked(self, name, token, result):
        if self.check_ids[name]==token:
            self._data['health'][name] = result
            self.changed.emit()

    def _start(self, function, *, exclusive=False):
        self.serial += 1
        token = self.serial
        self.pending = exclusive
        self._data.update(checking=True,notice='')
        self.changed.emit()
        send = self.finished.emit
        def run():
            try:
                result = function()
            except Exception:
                # A provider exception may contain a request URL or a server response.
                result = dict(notice=tr('Не удалось выполнить операцию. Проверьте подключение и доступ.'))
            try:
                send(token,result)
            except RuntimeError:
                pass
        QThreadPool.globalInstance().start(run,5)

    @Slot(int,object)
    def _receive(self, serial, result):
        if serial!=self.serial:
            return
        self.login_token = None
        self.pending = False
        self._data.update(checking=False,login=False)
        self._data.update(result)
        if self._data['current']=='chatgpt':
            self._load()
        self.changed.emit()

    @Slot(str)
    def selectProvider(self, name):
        if self.pending or name not in registry.PROVIDERS:
            return
        self.serial += 1
        self._data.update(current=name,notice='',models=[],saved=False,legacy=False,checking=False,login=False)
        self._load()
        if name=='chatgpt':
            self._start(lambda:dict(saved=chatgpt.is_signed_in()))
        elif name == 'openai':
            self._refresh_endpoint()
        elif registry.PROVIDERS[name].info.needs_key:
            self._start(lambda:dict(saved=bool(registry.get_api_key(name))))
        else:
            self.changed.emit()

    def _refresh_endpoint(self):
        url = self._data['url']
        self._data.update(models=[], saved=False, legacy=False)
        self._start(lambda:dict(saved=bool(registry.get_api_key('openai', base_url=url)),
                                legacy=registry.has_legacy_key(url)))

    @Slot(str,str,str,str,bool)
    def saveProvider(self,name,url,model,folder,primary):
        if self.pending or name!=self._data['current'] or name not in registry.PROVIDERS:
            return
        values = {}
        if name=='openai':
            try:
                values.update(profile_values(url, model.strip()))
            except ValueError:
                self._notify('Проверьте адрес сервера')
                return
        if name in ('claude','chatgpt'):
            values[name+'_model'] = model.strip()
        if name=='yandex':
            values['yandex_folder_id'] = folder.strip()
        if primary:
            values['provider'] = name
        try:
            settings.save(values)
        except OSError:
            self._notify('Не удалось сохранить настройки')
            return
        if primary:
            self.bridge._emit(provider=name)
        self._invalidate(name)
        self._load()
        if name == 'openai':
            self._refresh_endpoint()
        self._notify('Настройки сохранены')

    @Slot(str,str,str)
    def keyAction(self,name,action,key):
        if (self.pending or name!=self._data['current'] or name not in registry.PROVIDERS
                or not registry.PROVIDERS[name].info.needs_key or action not in ('store','remove','bind')):
            return
        if action == 'bind' and (name != 'openai' or not self._data['legacy']):
            return
        options = dict(base_url=self._data['url']) if name == 'openai' else {}
        value = key.strip() if action=='store' else ''
        if action=='store' and not value:
            self._notify('Введите ключ')
            return
        def change():
            if action == 'bind':
                registry.bind_legacy_key(**options)
                return dict(saved=True, legacy=False, notice=tr('Ключ сохранён'))
            registry.set_api_key(name,value,**options)
            actual = registry.get_api_key(name,**options)
            if actual!=value:
                raise ValueError
            return dict(saved=bool(actual),notice=tr('Ключ сохранён' if actual else 'Ключ удалён'))
        self._invalidate(name)
        self._start(change,exclusive=True)

    @Slot()
    def loadModels(self):
        if self._data['checking']:
            return
        if self._data['current']=='openai':
            address = self._data['url'] or 'https://api.openai.com/v1'
            self._start(lambda:dict(models=model_ids('openai', address)))
        elif self._data['current']=='chatgpt':
            account = self._data['account']
            self._start(lambda:dict(models=model_ids('chatgpt', account)))

    @Slot(str,str)
    def accountAction(self,action,account):
        if action=='cancel' and self.login_token:
            self.login_token.cancel()
            return
        if self._data['checking'] or self._data['current']!='chatgpt':
            return
        if action=='login':
            self.login_token = token = CancellationToken()
            self._data['login'] = True
        elif action not in ('logout','switch') or not account:
            return
        def operation():
            if action=='login':
                chatgpt.login(account if not chatgpt.is_signed_in() else '',cancellation=token)
            elif action=='logout':
                chatgpt.logout(account)
            else:
                chatgpt.use_account(account)
            return dict(saved=chatgpt.is_signed_in(),models=[])
        self._invalidate('chatgpt')
        self._start(operation,exclusive=True)
