"""Round-trip active global and mod terminology as scoped UTF-8 CSV over MCP."""
from __future__ import annotations

from contextlib import closing, nullcontext
import csv
import io
import re
import sqlite3

from ck3loc.core import db, settings
from ck3loc.core.glossary_seed import enabled_term_filter
from ck3loc.core.tokens import validate_translation
from .library import Library

_FIELDS = ('game', 'source_lang', 'target_lang', 'level', 'mod_id', 'source_term',
           'target_term', 'mode', 'note', 'origin')
_CAP = 1_000_000
_ROWS = 500
MAX_FILE_BYTES = 32 * 1024 * 1024
_FILE_ROWS = 100000
CATALOG = {
    'term_export': (
        'Export active glossary to terms.csv as csv_text. Optional mod id includes global terms. '
        'Each page has its own header. Follow next_offset while more is true. '
        'An initial apostrophe escapes formula-like cells and literal apostrophes.',
        dict(id=dict(type='string', minLength=1, maxLength=512),
             offset=dict(type='integer', minimum=0, maximum=10000000),
             limit=dict(type='integer', minimum=1, maximum=_ROWS)), []),
    'term_import_preview': (
        'Validate a terms.csv page using the term_export header. Up to 500 records. '
        'Check new, matching, conflicting and invalid rows. Defaults to skipping conflicts. '
        'Any invalid row blocks the page. Only change_request term_import with plan_id can add terms.',
        dict(csv_text=dict(type='string', minLength=1, maxLength=_CAP),
             conflicts=dict(type='string', enum=['skip', 'abort'])), ['csv_text']),
}


def _scope(library: Library) -> dict:
    return dict(game=library.profile.id, source_lang=library.source, target_lang=library.target)


def _needs_escape(text: str) -> bool:
    return text.startswith(("'", '\r', '\n', '\t')) or text.lstrip().startswith(
        ('=', '+', '-', '@', '＝', '＋', '－', '＠'))


def _reader(library: Library):
    path = db.database_path(library.profile.id)
    if not path.is_file():
        return nullcontext()
    con = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    con.execute('BEGIN')
    return closing(con)


def _export(library: Library, args: dict, *, max_chars: int = _CAP) -> dict:
    scope = _scope(library)
    offset, limit = args.get('offset', 0), args.get('limit', 100)
    out = io.StringIO(newline='')
    writer = csv.writer(out)
    writer.writerow(_FIELDS)
    total = sent = 0
    with _reader(library) as con:
        if con:
            clause = """ FROM glossary_terms WHERE source_lang=? AND target_lang=?
                         AND level IN ('global','mod')""" + enabled_term_filter()
            params = [library.source, library.target]
            if 'id' in args:
                clause += " AND (level='global' OR mod_id=?)"
                params.append(args['id'])
            total = con.execute('SELECT COUNT(*)' + clause, params).fetchone()[0]
            query = 'SELECT ' + ','.join(_FIELDS[3:]) + clause + ' ORDER BY id LIMIT ? OFFSET ?'
            for row in con.execute(query, (*params, limit, offset)):
                pos = out.tell()
                writer.writerow((*scope.values(), *("'" + s if s and _needs_escape(s) else s for s in row)))
                if out.tell() > max_chars:
                    if not sent:
                        raise ValueError('Term too large for export')
                    out.truncate(pos)
                    break
                sent += 1
    return dict(scope, filename='terms.csv', csv_text=out.getvalue(), total=total, offset=offset,
                next_offset=offset + sent, more=offset + sent < total)


def _parse(text: str, max_rows: int) -> list[list[str]]:
    reader = csv.reader(io.StringIO(text.removeprefix('\ufeff'), newline=''), strict=True)
    try:
        if next(reader, []) != list(_FIELDS):
            raise ValueError('Invalid glossary header')
        rows = []
        for row in reader:
            if len(rows) == max_rows:
                raise ValueError('Split the glossary into smaller pages')
            rows.append([s[1:] if s.startswith("'") and _needs_escape(s[1:]) else s for s in row])
    except csv.Error as exc:
        raise ValueError('Invalid CSV') from exc
    if not rows:
        raise ValueError('Empty glossary')
    return rows


def _invalid(scope: dict, row: dict, community: bool) -> str:
    if any(row[key] != value for key, value in scope.items()):
        return 'game_or_language_mismatch'
    if any('\x00' in text or len(text) > 32000 for text in row.values()):
        return 'invalid_field'
    mid = row['mod_id']
    if (row['level'] not in ('global', 'mod') or bool(mid) != (row['level'] == 'mod')
            or mid != mid.strip() or len(mid) > 512):
        return 'invalid_scope'
    if row['origin'] not in ('user', 'builtin'):
        if not re.fullmatch(r'community:(?:[0-9]+|staging)', row['origin']):
            return 'invalid_origin'
        if not community:
            return 'community_disabled'
    if row['mode'] not in ('preferred', 'required', 'forbidden'):
        return 'invalid_mode'
    source, target = row['source_term'], row['target_term']
    if not source.strip() or (row['mode'] != 'forbidden' and not target.strip()):
        return 'missing_term'
    if row['mode'] != 'forbidden' and validate_translation(source, target):
        return 'invalid_tokens'
    return ''


def _preview(library: Library, con: sqlite3.Connection | None, args: dict, *, max_rows: int = _ROWS) -> dict:
    scope = _scope(library)
    counts = dict(new=0, matching=0, conflict=0, invalid=0)
    plan = dict(scope, action='term_import', conflicts=args.get('conflicts', 'skip'),
                counts=counts, rows=[])
    community = bool(settings.get('community_db_enabled'))
    query = """SELECT level,mod_id,source_term,target_term,mode,note,origin
               FROM glossary_terms WHERE source_lang=? AND target_lang=?
               AND level=? AND mod_id=? AND source_term=?""" + enabled_term_filter() + ' ORDER BY id'
    groups = {}
    for index, fields in enumerate(_parse(args['csv_text'], max_rows), 1):
        row = dict(zip(_FIELDS, fields))
        reason = (_invalid(scope, row, community) if len(fields) == len(_FIELDS)
                  else 'wrong_column_count')
        entry = dict(record=index, term=row)
        if reason:
            entry.update(status='invalid', reason=reason)
        else:
            key = row['level'], row['mod_id'], row['source_term']
            groups.setdefault(key, []).append(entry)
        plan['rows'].append(entry)
    for key, entries in groups.items():
        params = (library.source, library.target, *key)
        existing = [dict(scope, **dict(r)) for r in con.execute(query, params)] if con else []
        if existing:
            for entry in entries:
                if entry['term'] in existing:
                    entry['status'] = 'matching'
                else:
                    entry.update(status='conflict', existing=existing)
        elif any(entry['term'] != entries[0]['term'] for entry in entries):
            for entry in entries:
                entry.update(status='conflict', reason='conflicting_input')
        else:
            for i, entry in enumerate(entries):
                entry['status'] = 'matching' if i else 'new'
    for entry in plan['rows']:
        counts[entry['status']] += 1
    return plan


def can_import(plan: dict) -> bool:
    counts = plan['counts']
    return bool(counts['new'] and not counts['invalid']
                and not (counts['conflict'] and plan['conflicts'] == 'abort'))


def export_document(library: Library) -> dict:
    """Local CSV files use one snapshot across all records, independent of stdio paging."""
    data = _export(library, {'limit': _FILE_ROWS}, max_chars=MAX_FILE_BYTES)
    if data['more'] or len(data['csv_text'].encode('utf-8-sig')) > MAX_FILE_BYTES:
        raise ValueError('Glossary too large for a single file')
    return data


def preview_document(library: Library, text: str, conflicts: str) -> dict:
    if conflicts not in ('abort', 'skip'):
        raise ValueError('Invalid conflict policy')
    with _reader(library) as con:
        return _preview(library, con, dict(csv_text=text, conflicts=conflicts), max_rows=_FILE_ROWS)


def execute(library: Library, name: str, args: dict) -> dict:
    from .operations import _digest, _object

    if name == 'term_export':
        return _export(library, args)
    with _reader(library) as con:
        plan = _preview(library, con, args)
    token = None
    if can_import(plan):
        token = _object(library, 'term_import', dict(args=args, digest=_digest(plan)))
    return dict(plan, plan_id=token)


def change(library: Library, args: dict, expected: str = '') -> dict:
    from .chat_changes import StalePlan, _check
    from .operations import _object

    if set(args) != {'action', 'plan_id'} or args['action'] != 'term_import':
        raise ValueError('Invalid import arguments')
    saved = _object(library, 'term_import', token=args['plan_id'])
    if not expected:
        with _reader(library) as con:
            plan = _preview(library, con, saved['args'])
        _check(plan, saved['digest'])
        return plan
    if expected != saved['digest']:
        raise StalePlan('Glossary preview changed')
    return import_document(library, saved['args'], expected, max_rows=_ROWS, plan_id=args['plan_id'])


def import_document(library: Library, options: dict, expected: str, *,
                    max_rows: int = _FILE_ROWS, plan_id: str = '') -> dict:
    from .chat_changes import _check

    with closing(db.connect(game=library.profile.id)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        plan = _preview(library, con, options, max_rows=max_rows)
        _check(plan, expected)
        if not can_import(plan):
            raise ValueError('No valid additions')
        additions = [entry['term'] for entry in plan['rows'] if entry['status'] == 'new']
        try:
            con.executemany("""INSERT INTO glossary_terms
                (source_lang,target_lang,level,mod_id,source_term,target_term,mode,note,origin)
                VALUES (:source_lang,:target_lang,:level,:mod_id,:source_term,:target_term,:mode,:note,:origin)""",
                additions)
        except sqlite3.IntegrityError as exc:
            # Only a successful rollback may be reported as a definite failure.
            con.rollback()
            raise ValueError('Glossary terms rejected by storage constraints') from exc
        return dict(added=len(additions), counts=plan['counts'], plan_id=plan_id)
