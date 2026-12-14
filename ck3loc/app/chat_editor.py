"""Single-row operations shared by CLI operation and MCP."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import sqlite3

from ck3loc.core import db
from ck3loc.core.tokens import validate_translation
from .library import Library
from .projects import Line, edit, installed_view


def catalog(text: dict, paging: dict) -> dict:
    return {
        'key_references': (
            'Find exact physical definitions and literal script references in the active game. '
            'Project includes the selected mod and its linked translation. Use scope=library for '
            'all installed mods. Vanilla is opt-in. Check completeness and conflicts before inferring priority.',
            dict(paging, id=text, key=text, scope=dict(text, enum=['project', 'library']),
                 kind=dict(text, enum=['all', 'definitions', 'scripts']), include_vanilla={'type': 'boolean'}),
            ['id', 'key']),
        'row_validate': ('Check proposed text against the installed source without saving. '
                         'Use row_revision for a separate row_edit request.',
                         dict(id=text, key=text, target=dict(text, maxLength=32000)),
                         ['id', 'key', 'target']),
        'row_history': ('Inspect project changes to one exact localization key, newest first.',
                        dict(paging, id=text, key=text), ['id', 'key']),
    }


def revision(line: Line) -> str:
    """Include project state and the effective linked translation as well as file state."""
    data = (line.scope, line.key, line.revision, line.text, line.target, line.origin,
            line.provider, line.baseline)
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def _current(library: Library, mid: str, key: str) -> Line:
    mods = {m.mod_id: m for m in library.iter_mods()}
    if mid not in mods:
        raise ValueError('Unknown mod')
    mod = mods[mid]
    snapshot = library.read(mod.path)
    if not snapshot.complete or snapshot.patch:
        raise ValueError('Source unavailable')
    view = installed_view(library, mod, snapshot, mods)
    for line in view.lines:
        if line.key == key:
            return line
    raise ValueError('Unknown key')


def _history(library: Library, mid: str, key: str, offset: int, limit: int) -> dict:
    game = library.profile.id
    path = db.database_path(game)
    result = dict(game=game, source=library.source, target=library.target, id=mid, key=key,
                  offset=offset, more=False, rows=[])
    if not path.is_file():
        return result
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
        rows = con.execute("""
            SELECT a.id, a.kind, a.created_at, r.before_json, r.after_json, r.undone
            FROM translation_projects p
            JOIN translation_actions a ON a.project_id=p.id
            JOIN action_rows r ON r.action_id=a.id
            WHERE p.mod_id=? AND p.source_lang=? AND p.target_lang=? AND r.key=?
            ORDER BY a.rowid DESC LIMIT ? OFFSET ?
        """, (mid, library.source, library.target, key, limit + 1, offset)).fetchall()
    result['more'] = len(rows) > limit
    result['rows'] = [dict(action_id=aid, kind=kind, created_at=created,
                           before=json.loads(before), after=json.loads(after), undone=bool(undone))
                      for aid, kind, created, before, after, undone in rows[:limit]]
    return result


def read(library: Library, name: str, args: dict) -> dict:
    if name == 'key_references':
        from .references import references
        return references(library, args)
    mid, key = args['id'], args['key']
    if name == 'row_history':
        return _history(library, mid, key, args.get('offset', 0), args.get('limit', 100))
    line = _current(library, mid, key)
    errors = validate_translation(line.text, args['target'])
    return dict(id=mid, key=key, text=line.text, active=line.target, row_revision=revision(line),
                valid=not errors, errors=errors)


def change(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import StalePlan, _check

    value = 'target' if args['action'] == 'row_edit' else 'review'
    if set(args) != {'action', 'id', 'key', 'row_revision', value}:
        raise ValueError('Invalid decision parameters')
    mid, key = args['id'], args['key']
    line = _current(library, mid, key)
    if revision(line) != args['row_revision']:
        raise StalePlan('Stale row revision')
    if args['action'] == 'row_edit':
        after = args['target']
        review = 'reviewed'
        if after == line.target:
            raise ValueError('No changes available')
    else:
        after = line.target
        review = args['review']
        if review == line.review or line.category != 'translated':
            raise ValueError('No reviewable translation')
    errors = validate_translation(line.text, after)
    if errors:
        raise ValueError(', '.join(errors))
    plan = dict(game=library.profile.id, source=library.source, target_lang=library.target,
                text=line.text, before=line.target, after=after, origin=line.origin,
                provider=line.provider, previous_review=line.review, new_review=review, **args)
    if not expected:
        return plan
    _check(plan, expected)
    action_id = edit(library, mid, line, after, review)
    return dict(id=mid, key=key, action_id=action_id, changed=[key], review=review)
