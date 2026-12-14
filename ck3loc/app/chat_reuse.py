"""Reviewable project guidance and per-key translation memory exclusions."""
from __future__ import annotations

from contextlib import closing, nullcontext
import sqlite3

from ck3loc.core import db, instructions, settings, store
from .chat_changes import StalePlan, _check
from .chat_editor import _current
from .library import Library
from .operations import _digest


def _guidance(con, pid, scope):
    custom = instructions.override(con, pid) if pid else None
    default = settings.get('llm_instructions') or ''
    data = dict(scope, default=default, effective=default if custom is None else custom,
                guidance_mode='inherit' if custom is None else 'custom' if custom else 'off')
    return dict(data, revision=_digest(data))


def _variants(con, pid, scope, args):
    result = dict(scope, rows=[], more=False, offset=args.get('offset', 0))
    if not con:
        return result
    params = [pid, scope['key'], scope['source'], scope['target'], scope['text']]
    query = """SELECT m.id,m.target_text,m.provider,m.mod_id,m.key,m.origin_kind,m.method,
                      m.approved,m.model,s.memory_id IS NOT NULL AS excluded
            FROM translation_memory m LEFT JOIN memory_suppressions s
              ON s.project_id=? AND s.key=? AND s.memory_id=m.id
            WHERE m.source_lang=? AND m.target_lang=? AND m.source_text=?"""
    if 'memory_id' in args:
        query += ' AND m.id=?'
        params.append(args['memory_id'])
    limit = args.get('limit', 100)
    query += ' ORDER BY m.approved DESC,m.id DESC LIMIT ? OFFSET ?'
    for row in con.execute(query, (*params, limit + 1, result['offset'])):
        if len(result['rows']) == limit:
            result['more'] = True
            break
        item = dict(row, excluded=bool(row['excluded']))
        result['rows'].append(dict(item, revision=_digest([scope, item])))
    return result


def run(library: Library, name: str, args: dict, expected: str = '') -> dict:
    mid = args['id']
    game = library.profile.id
    pair = mid, library.source, library.target
    scope = dict(game=game, id=mid, source=library.source, target=library.target)
    if name.startswith('memory_'):
        line = _current(library, mid, args['key'])
        scope.update(key=line.key, text=line.text)
    elif not any(mod.mod_id == mid for mod in library.iter_mods()):
        raise ValueError('Unknown mod')
    path = db.database_path(game)
    if expected:
        connection = closing(db.connect(game=game))
    elif path.is_file():
        connection = closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True))
    else:
        connection = nullcontext()
    with connection as con, (con if con else nullcontext()):
        pid = 0
        if con:
            con.row_factory = sqlite3.Row
            con.execute('BEGIN IMMEDIATE' if expected else 'BEGIN')
            project = con.execute("""SELECT id FROM translation_projects
                        WHERE mod_id=? AND source_lang=? AND target_lang=?""", pair).fetchone()
            pid = project[0] if project else 0
        scope['project_id'] = pid
        if name.startswith('memory_'):
            variants = _variants(con, pid, scope, args)
            if name == 'memory_variants':
                return variants
            if not variants['rows']:
                raise StalePlan('Unknown memory variant')
            before = variants['rows'][0]
            exclude = name == 'memory_exclude'
            after = dict(excluded=exclude)
            if before['excluded'] == exclude:
                raise StalePlan('Memory exclusion changed')
        else:
            before = _guidance(con, pid, scope)
            if name == 'instructions_get':
                return before
            mode = args['guidance_mode']
            value = {'inherit': None, 'off': '', 'custom': args.get('guidance', '').strip()}[mode]
            after = dict(guidance_mode=mode, effective=before['default'] if value is None else value)
        if args['revision'] != before['revision']:
            raise StalePlan('Project changed')
        plan = dict(scope, action=name, before=before, after=after)
        if not pid:
            plan['write_mode'] = settings.get('write_mode')
        if not expected:
            return plan
        _check(plan, expected)
        if not pid:
            pid = con.execute("""INSERT INTO translation_projects
                (mod_id,source_lang,target_lang,created_at,write_mode) VALUES (?,?,?,?,?)""",
                (*pair, store._now(), plan['write_mode'])).lastrowid
        if name == 'instructions_set':
            instructions.save(con, pid, value)
        else:
            sql = ('INSERT INTO memory_suppressions(project_id,key,memory_id) VALUES(?,?,?)' if exclude
                   else 'DELETE FROM memory_suppressions WHERE project_id=? AND key=? AND memory_id=?')
            con.execute(sql, (pid, args['key'], args['memory_id']))
        return dict(project_id=pid, action=name, **after)
