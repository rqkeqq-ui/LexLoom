"""Local provider selection for MCP. Credentials never cross the tool boundary."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
import sqlite3
import time
from urllib.parse import urlsplit

from ck3loc.core import db, settings
from ck3loc.core.atomicio import write_atomic
from ck3loc.providers import chatgpt, presets, registry
from .library import Library
from .operations import _digest
from .provider_checks import check_failure, connection_status
from .service_plan import account_ref, billing


@dataclass(frozen=True)
class _Option:
    public: dict
    destination: str
    revision: str


def _model(value: str) -> str:
    if (not isinstance(value, str) or not re.fullmatch(r'[\w][\w.:/@+-]{0,255}', value)
            or '://' in value or value.lower().startswith(('sk-', 'aiza', 'bearer'))):
        return ''
    return value


def _options(cfg: dict, submitted_model: str = '') -> list[_Option]:
    result = []
    for name, cls in registry.PROVIDERS.items():
        def append(*, preset='', active=True, recipient=cls.info.title, destination='',
                   model='', credential='not_required', key='', **extra):
            if key and key in submitted_model:
                raise ValueError('Invalid model')
            if key and isinstance(model, str) and key in model:
                model = ''
            public = dict(provider=name, preset=preset, recipient=recipient, model=_model(model),
                          batch=cls.batch_size, credential=credential, active_profile=active,
                          selected=active and cfg['provider'] == name,
                          **billing(name, 1), **extra)
            result.append(_Option(public, destination, _digest([public, destination, key])))

        if name == 'openai':
            try:
                address = presets.endpoint(cfg['openai_base_url'])
            except ValueError:
                address = ''
                append(credential='missing', preset='invalid', recipient='', issue='invalid_address')
            profiles = {p.base_url: p for p in presets.saved_presets(cfg) if p.base_url}
            # Profiles predating per-address model history have just one active URL.
            if address and address not in profiles:
                profiles[address] = presets.LlmPreset(address, address, address, '', False)
            for url, profile in profiles.items():
                custom = presets.preset_for_url(url) == 'custom'
                code = 'custom-' + _digest(url)[:20] if custom else profile.id
                key = registry.get_api_key(name, base_url=url)
                state = 'present' if key else 'missing' if profile.needs_key else 'optional'
                model = cfg['openai_model'] if url == address else profile.model
                if not model and url == presets.endpoint(''):
                    model = cls.default_model
                origin = urlsplit(url)._replace(path='').geturl()
                append(preset=code, active=url == address, recipient=origin if custom else url,
                       model=model, credential=state, key=key, destination=url)
        elif name == 'chatgpt':
            current = cfg.get('chatgpt_account', '')
            accounts = {a['client_id']: a for a in cfg.get('chatgpt_accounts', []) if a.get('client_id')}
            if not accounts:
                append(credential='missing', account_ref='')
            for registration, account in accounts.items():
                ref = account_ref(registration)
                append(preset=ref, account_ref=ref, active=registration == current,
                       model=cfg.get('chatgpt_model', '') if registration == current else '',
                       credential='present' if chatgpt.is_signed_in(registration) else 'missing',
                       destination=registration, key=account.get('sub', ''))
        elif cls.info.needs_key:
            key = registry.get_api_key(name)
            model = cfg.get(name + '_model') or getattr(cls, 'default_model', '')
            append(credential='present' if key else 'missing', key=key,
                   destination=cfg.get('yandex_folder_id', '') if name == 'yandex' else '',
                   model=model)
        else:
            append()
    return result


def catalog(library: Library) -> dict:
    options = _options(settings.load())
    path = library.cache / 'provider-checks.sqlite3'
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checks'").fetchone():
                history = dict(con.execute('SELECT revision, report FROM checks'))
                for item in options:
                    if item.revision in history:
                        item.public['last_check'] = json.loads(history[item.revision])
    return dict(game=library.profile.id, scope='application', network_checked=False,
                providers=[o.public for o in options])


def _remember(library: Library, target: _Option, started: int, report: dict) -> None:
    """Keep only the most recent probe per profile. Never cache model lists here."""
    snapshot = {k:v for k,v in report.items() if k != 'models'}
    library.cache.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(library.cache / 'provider-checks.sqlite3')) as con, con:
        con.execute('''CREATE TABLE IF NOT EXISTS checks(provider TEXT, preset TEXT, started INTEGER,
                       revision TEXT, report TEXT, PRIMARY KEY(provider, preset))''')
        con.execute('''INSERT INTO checks VALUES(?,?,?,?,?)
                       ON CONFLICT(provider, preset) DO UPDATE SET started=excluded.started,
                       revision=excluded.revision, report=excluded.report
                       WHERE excluded.started > checks.started''',
                    (report['provider'], report['preset'], started, target.revision, json.dumps(snapshot)))


def _target(profiles: list[_Option], args: dict) -> tuple[_Option | None, _Option]:
    candidates = [o for o in profiles if o.public['provider'] == args.get('provider')]
    active = next((o for o in candidates if o.public['active_profile']), None)
    target = active
    if 'preset' in args:
        target = next((o for o in candidates if o.public['preset'] == args['preset']), None)
    if not target or target.public.get('issue'):
        raise ValueError('Select a configured provider')
    return active, target


def _probe(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import _check, StalePlan

    name = args.get('provider')
    include_models = args['action'] == 'provider_models'
    supports_catalogue = name in ('openai', 'chatgpt')
    if (set(args) - {'provider', 'action', 'preset'} or
            (not supports_catalogue and (include_models or 'preset' in args))):
        raise ValueError('Invalid catalogue parameters')
    active, target = _target(_options(settings.load()), args)
    profile = target.public
    remote = supports_catalogue and profile['credential'] != 'missing'
    plan = dict(game=library.profile.id, action=args['action'], provider=name,
                preset=profile['preset'], recipient=profile['recipient'], model=profile['model'],
                credential=profile['credential'], translation_requests=0, catalogue_requests=int(remote),
                operation='GET /models' if remote else 'local_status', refresh_session=False,
                revision=_digest([active.revision if active else '', target.revision]))
    if not expected:
        return plan
    _check(plan, expected)
    key = None
    if name == 'openai':
        key = registry.get_api_key(name, base_url=target.destination)
        if _digest([profile, target.destination, key]) != target.revision:
            raise StalePlan('Credential changed')
    cfg = {name + '_model': profile['model']}
    if name == 'openai':
        cfg['openai_base_url'] = target.destination
    elif name == 'chatgpt':
        cfg['chatgpt_account'] = target.destination
    started = time.time_ns()
    try:
        status = connection_status(name, cfg, key=key, include_models=include_models, allow_catalogue=remote)
    except Exception as exc:
        status = check_failure(exc)
    if 'models' in status:
        status['models'] = [m for m in status['models'] if _model(m)]
    report = dict(provider=name, preset=profile['preset'], limits=None,
                  checked_at=datetime.now(timezone.utc).isoformat(), translation_requests=0, **status)
    _remember(library, target, started, report)
    return report


def _prepare(library: Library, args: dict) -> tuple[dict, dict]:
    name = args.get('provider')
    if (name not in registry.PROVIDERS or set(args) - {'action', 'provider', 'preset', 'model'}
            or ('model' in args and registry.PROVIDERS[name].info.wave != 2)
            or ('preset' in args and name not in ('openai', 'chatgpt'))):
        raise ValueError('Invalid provider parameters')
    path = settings._path()
    raw = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(raw, dict):
        raise ValueError('Invalid settings')
    cfg = {**settings.DEFAULTS, **raw}
    profiles = _options(cfg, args.get('model', ''))
    before = next((o for o in profiles if o.public['selected']), None)
    active, target = _target(profiles, args)
    if target.public['credential'] == 'missing':
        raise ValueError('Select a configured provider')
    model = _model(args.get('model', target.public['model']))
    if registry.PROVIDERS[name].info.wave == 2 and not model:
        raise ValueError('Select a model')
    changes = dict(provider=name)
    if name == 'openai':
        changes.update(presets.profile_values(target.destination, model, cfg=cfg))
    if name == 'chatgpt':
        changes.update(chatgpt_account=target.destination, chatgpt_model=model)
    if name == 'claude':
        changes.update(claude_model=model)
    revision = _digest([before.revision if before else '', active.revision if active else '',
                        target.revision, changes])
    plan = dict(game=library.profile.id, action='provider_select', scope='application',
                before=before.public if before else None,
                after=dict(target.public, selected=True, active_profile=True, model=model),
                revision=revision,
                network_checked=False, requests=0)
    return plan, {**raw, **changes}


def change(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import _check

    if args['action'] in ('provider_models', 'provider_check'):
        return _probe(library, args, expected)
    if args['action'] != 'provider_select':
        raise ValueError('Invalid provider action')
    if not expected:
        return _prepare(library, args)[0]
    # Share serialization with settings_set, including across game profiles.
    with closing(sqlite3.connect(db.data_dir() / 'settings-lock.sqlite3')) as lock:
        lock.execute('BEGIN IMMEDIATE')
        plan, raw = _prepare(library, args)
        _check(plan, expected)
        path = settings._path()
        write_atomic(path, json.dumps(raw, ensure_ascii=False, indent=1).encode('utf-8'))
        if json.loads(path.read_text(encoding='utf-8')) != raw:
            raise OSError('Settings did not persist')
        return dict(scope='application', selected=plan['after'], network_checked=False)
