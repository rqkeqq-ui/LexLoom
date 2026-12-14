"""Pair-scoped glossary decisions shared by the standalone clients."""
from __future__ import annotations

from contextlib import closing
import sqlite3

from ck3loc.core import db
from ck3loc.core.glossary_seed import enabled_term_filter
from ck3loc.core.tokens import validate_translation
from .chat_changes import StalePlan, _check
from .library import Library
from .operations import _digest
from .records import _VIEWS, write_term


def revision(library: Library, section: str, row: dict) -> str:
    return _digest([library.profile.id, library.source, library.target, section, row])


def _validate(library: Library, args: dict) -> None:
    action = args['action']
    if action == 'term_save':
        fields = {'source_term', 'target_term', 'mode'}
        if 'term_id' in args:
            fields.update(('revision', 'term_id'))
        elif 'id' in args:
            fields.add('id')
            if not any(mod.mod_id == args['id'] for mod in library.iter_mods()):
                raise ValueError('Unknown mod')
    elif action == 'term_delete':
        fields = {'term_id', 'revision'}
    elif action in ('term_accept', 'term_reject'):
        fields = {'candidate_id', 'revision'}
    else:
        raise ValueError('Unknown glossary action')
    if set(args) != fields | {'action'}:
        raise ValueError('Invalid glossary arguments')


def _before(con: sqlite3.Connection | None, library: Library, args: dict) -> dict:
    if 'revision' not in args:
        return {}
    section = 'candidates' if 'candidate_id' in args else 'glossary'
    if con is None or (section == 'candidates' and
                       con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0] != '5'):
        raise ValueError('Record unavailable')
    query = _VIEWS[section].format(enabled=enabled_term_filter())
    row_id = args.get('candidate_id', args.get('term_id'))
    row = con.execute(f'SELECT * FROM ({query}) WHERE id=?',
                      (library.source, library.target, row_id)).fetchone()
    if not row or revision(library, section, dict(row)) != args['revision']:
        raise StalePlan('Record changed')
    if section == 'candidates' and row['status'] != 'pending':
        raise StalePlan('Suggestion already reviewed')
    return dict(row)


def _plan(con: sqlite3.Connection | None, library: Library, args: dict) -> dict:
    previous = _before(con, library, args)
    action = args['action']
    plan = dict(game=library.profile.id, source=library.source, target=library.target,
                action=action, before=previous, after=None)
    if action in ('term_delete', 'term_reject'):
        return plan
    accepting = action == 'term_accept'
    source = (previous['source'] if accepting else args['source_term']) or ''
    target = (previous['target'] if accepting else args['target_term']) or ''
    source, target = source.strip(), target.strip()
    mode = 'preferred' if accepting else args['mode']
    if not source or (mode != 'forbidden' and (not target or validate_translation(source, target))):
        raise ValueError('Invalid term or tokens')
    mod_id = previous.get('mod_id') or args.get('id', '')
    level = 'mod' if mod_id else 'global'
    if 'term_id' in args and previous['level'] != level:
        raise ValueError('Unsupported glossary scope')
    if con and con.execute("""SELECT 1 FROM glossary_terms
            WHERE source_lang=? AND target_lang=? AND source_term=? AND level=?
            AND mod_id=? AND origin='user' AND id<>?""",
            (library.source, library.target, source, level, mod_id, args.get('term_id', 0))).fetchone():
        raise ValueError('Existing user term. Review it before editing.')
    plan['after'] = dict(source_term=source, target_term=target, mode=mode,
                         level=level, mod_id=mod_id, origin='user')
    return plan


def change(library: Library, args: dict, expected: str = '') -> dict:
    """Rebuild the exact preview under a writer lock before accepting a decision."""
    _validate(library, args)
    path = db.database_path(library.profile.id)
    if not expected and not path.is_file():
        return _plan(None, library, args)
    connection = (db.connect(game=library.profile.id) if expected
                  else sqlite3.connect(path.as_uri() + '?mode=ro', uri=True))
    with closing(connection) as con, con:
        con.row_factory = sqlite3.Row
        con.execute('BEGIN IMMEDIATE' if expected else 'BEGIN')
        plan = _plan(con, library, args)
        if not expected:
            return plan
        _check(plan, expected)
        result = dict(action=args['action'])
        if args['action'] != 'term_reject':
            action = ('delete' if args['action'] == 'term_delete'
                      else 'edit' if 'term_id' in args else 'add')
            row = plan['after'] or plan['before']
            result['term_id'] = write_term(con, library, action, plan['before'],
                                           row['source_term'], row['target_term'], row['mode'], row['mod_id'])
        if 'candidate_id' in args:
            status = 'accepted' if args['action'] == 'term_accept' else 'rejected'
            con.execute('UPDATE term_candidates SET status=?,active=0 WHERE id=?',
                        (status, args['candidate_id']))
            result.update(candidate_id=args['candidate_id'], status=status)
        return result
