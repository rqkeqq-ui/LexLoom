"""Read the current context and review changes to non-sensitive application preferences."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3

from ck3loc import __version__
from ck3loc.core import db, i18n, settings
from ck3loc.core.atomicio import write_atomic
from ck3loc.core.profiles import PROFILES
from ck3loc.core.scanner import DEFAULT_LANGUAGES
from .library import Library

_CHOICES = {
    'theme': ['system', 'dark', 'light'],
    'ui_lang': list(i18n.UI_LANGUAGES),
    'coverage_format': ['numbers', 'percent', 'both'],
    'date_format': ['dmy', 'mdy', 'ymd'],
    'write_mode': ['in_mod', 'patch_mod'],
}
_FLAGS = {
    'compact': False, 'collapsed': False, 'show_covers_in_list': True,
    'notify_translation': True, 'notify_glossary': True, 'notify_settings': True, 'notify_mcp': True,
    'community_db_enabled': True, 'community_db_prompt_enabled': True, 'provider_detect': True,
}
_LIMITS = {'translate_workers': (1, 8), 'translate_pause': (0, 600)}
_DEFAULTS = {**{k: settings.DEFAULTS[k] for k in _CHOICES}, **_FLAGS,
             **{k: limits[0] for k, limits in _LIMITS.items()}}
_DEFAULTS['ui_lang'] = i18n.DEFAULT_UI_LANG
SETTING_NAMES = list(_DEFAULTS)
LANG = dict(type='string', enum=DEFAULT_LANGUAGES)
CATALOG = {
    'profiles_list': ('List the seven game contexts and current session. No version support is implied.',
                      {}, []),
    'profile_select': ('Switch the current MCP session only. Optional source_lang and target_lang '
                       'retain their session values if omitted. Re-read library_list after switching.',
                       dict(game=dict(type='string', enum=list(PROFILES)), source_lang=LANG,
                            target_lang=LANG), ['game']),
    'settings_get': ('Read safe global preferences, revision, version and current profile storage. '
                     'Use change_request settings_set with setting, revision and choice, number or enabled. '
                     'settings_pair with revision, source_lang and target_lang sets defaults for new sessions. '
                     'Use settings_reset with setting and revision to restore one default.', {}, []),
}


def select(library: Library, data: dict, *, folder: Path | None, steam: str | None) -> Library:
    """Only reuse paths provided at server launch or discovered for the selected profile."""
    game = data['game']
    if game != library.profile.id:
        library = (Library.for_folder(game, folder, library.cache) if folder is not None
                   else Library.installed(game, steam_path=Path(steam) if steam else None))
    return replace(library, source=data['source_lang'], target=data['target_lang'])


def _storage(path: Path, *, index: bool = False) -> dict:
    result = dict(exists=path.is_file())
    if not result['exists']:
        return result
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=1)) as con:
            if index:
                result['files'] = con.execute('SELECT COUNT(*) FROM files').fetchone()[0]
            else:
                row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
                result['schema'] = int(row[0]) if row else None
                result['mod_snapshots'] = con.execute('SELECT COUNT(*) FROM mod_snapshots').fetchone()[0]
        result['readable'] = True
    except (sqlite3.Error, TypeError, ValueError):
        result['readable'] = False
    return result


def _preferences() -> tuple[dict, dict, str]:
    from .operations import _digest

    path = settings._path()
    raw = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(raw, dict):
        raise ValueError('Invalid settings')
    values = {k: raw.get(k, default) for k, default in _DEFAULTS.items()}
    for key in ('source_lang', 'target_lang'):
        values[key] = raw.get(key, settings.DEFAULTS[key])
        if values[key] not in DEFAULT_LANGUAGES:
            raise ValueError('Invalid language')
    for key, value in values.items():
        if key in _LIMITS:
            low, high = _LIMITS[key]
            accepted = (int, float) if key == 'translate_pause' else (int,)
            if type(value) not in accepted or not low <= value <= high:
                raise ValueError('Invalid number')
        if key in _FLAGS and type(value) is not bool:
            raise ValueError('Invalid stored flag')
        if key in _CHOICES and value not in _CHOICES[key] and not (key == 'ui_lang' and value == ''):
            raise ValueError('Invalid stored choice')
    return raw, values, _digest(values)


def read(library: Library, name: str, args: dict) -> dict:
    session = dict(game=library.profile.id, source_lang=library.source, target_lang=library.target)
    if name == 'profile_select':
        session.update(args)
        if session['source_lang'] == session['target_lang']:
            raise ValueError('Choose distinct languages')
        return dict(session, scope='session')
    if name == 'profiles_list':
        return dict(session=session, profiles=[
            dict(id=p.id, name=p.name, app_id=p.app_id, localization_roots=list(p.roots))
            for p in PROFILES.values()])
    _, values, revision = _preferences()
    path = db.database_path(library.profile.id)
    index = library.cache / 'index' / library.profile.id / 'files-v1.sqlite3'
    migrations = sum(p.is_file() for p in path.parent.glob(path.name + '.v*.bak'))
    return dict(session=session, scope='global', version=__version__, revision=revision,
                values=values, defaults=_DEFAULTS, choices=_CHOICES, limits=_LIMITS,
                index=_storage(index, index=True),
                database=dict(_storage(path), migration_backups=migrations))


def _updates(args: dict) -> dict:
    if args['action'] == 'settings_pair':
        if set(args) != {'action', 'source_lang', 'target_lang', 'revision'}:
            raise ValueError('Missing language pair')
        if args['source_lang'] == args['target_lang']:
            raise ValueError('Choose distinct languages')
        return {key: args[key] for key in ('source_lang', 'target_lang')}
    field = args.get('setting')
    value_key = 'enabled' if field in _FLAGS else 'number' if field in _LIMITS else 'choice'
    required = {'action', 'setting', 'revision'}
    if args['action'] == 'settings_set':
        required.add(value_key)
    if field not in _DEFAULTS or set(args) != required:
        raise ValueError('Invalid setting')
    value = args.get(value_key, _DEFAULTS[field])
    if field in _CHOICES and value not in _CHOICES[field]:
        raise ValueError('Invalid choice')
    if field in _LIMITS and not _LIMITS[field][0] <= value <= _LIMITS[field][1]:
        raise ValueError('Invalid number')
    return {field: value}


def change(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import StalePlan, _check

    changes = _updates(args)

    # All profiles share settings.json. Serialize MCP writers across profiles.
    def prepare():
        raw, values, revision = _preferences()
        if revision != args['revision']:
            raise StalePlan('Settings changed')
        return raw, dict(game=library.profile.id, scope='global', action=args['action'],
                         revision=revision, before={k: values[k] for k in changes}, after=changes)

    if not expected:
        return prepare()[1]
    with closing(sqlite3.connect(db.data_dir() / 'settings-lock.sqlite3')) as lock:
        lock.execute('BEGIN IMMEDIATE')
        raw, plan = prepare()
        _check(plan, expected)
        raw.update(changes)
        write_atomic(settings._path(), json.dumps(raw, ensure_ascii=False, indent=1).encode('utf-8'))
        _, current, revision = _preferences()
        if any(current[k] != value for k, value in changes.items()):
            raise OSError('Settings did not persist')
        return dict(scope='global', changed=changes, revision=revision)
