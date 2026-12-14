"""Report file and translation problems, preserving uncertain and reviewed text."""
from __future__ import annotations

from contextlib import closing
import json
import re
import uuid

from ck3loc.core import db, jobs, store
from ck3loc.core.tokens import validate_translation
from .library import Library
from .projects import Line, installed_view

_VARIABLE = re.compile(r'\$[a-zA-Z0-9_]+\$')


def proposal(line: Line) -> str:
    if not line.errors or line.category != 'invalid' or line.origin not in ('llm','service'):
        return ''
    if jobs.protected_unit(json.loads(line.baseline)):
        return ''
    names = {}
    for value in _VARIABLE.findall(line.text):
        key = value.casefold()
        if names.setdefault(key,value)!=value:
            return ''
    target = _VARIABLE.sub(lambda m:names.get(m[0].casefold(),m[0]),line.target)
    return target if target!=line.target and not validate_translation(line.text,target) else ''


def inspect(library: Library, mid: str) -> dict:
    mods = {m.mod_id:m for m in library.iter_mods()}
    if mid not in mods:
        raise ValueError('Мод не найден')
    snapshot = library.read(mods[mid].path)
    view = installed_view(library,mods[mid],snapshot,mods)
    return report(view, mid=mid)


def report(view, *, mid: str = '') -> dict:
    snapshot = view.snapshot
    ambiguous = {row.key for row in snapshot.duplicates}
    rows = [dict(key='',reason=issue,after='') for issue in snapshot.issues]
    for line in view.lines:
        if line.errors or line.category=='stale':
            after = proposal(line) if snapshot.complete and line.key not in ambiguous else ''
            rows.append(dict(key=line.key,file=line.file,line=line.line,source=line.text,
                             before=line.target,after=after,reason=', '.join(line.errors) or 'Исходник изменился',
                             baseline=line.baseline if after else ''))
    return dict(game=snapshot.game, source=snapshot.source, target=snapshot.target,
                id=view.lines[0].scope[1] if view.lines else mid,
                rows=rows,revision=snapshot.revision,total=len(rows),
                fixable=sum(bool(row['after']) for row in rows))


def apply(library: Library, mid: str, plan: dict, *, keys: set[str] | None = None) -> dict:
    if not db.database_path(library.profile.id).is_file():
        raise ValueError('Проект изменился')
    aid = uuid.uuid4().hex
    with closing(db.connect(game=library.profile.id)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        # A writer may have waited for another client. Rebuild proposals after
        # acquiring the lock and only write values derived from the current files.
        actual = inspect(library, mid)
        selected = [r for r in actual['rows'] if r['after'] and (keys is None or r['key'] in keys)]
        if keys is not None and keys != {row['key'] for row in selected}:
            raise ValueError('Unavailable keys')
        if plan != actual or not selected:
            raise ValueError('Проверка устарела или исправлять нечего')
        project = con.execute("""SELECT id FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?""",(mid,library.source,library.target)).fetchone()
        if not project:
            raise ValueError('Проект изменился')
        pid = project[0]
        con.execute('INSERT INTO translation_actions VALUES(?,?,?,?,0)',(aid,pid,'repair',store._now()))
        for row in selected:
            args = pid,row['key']
            def unit():
                return jobs.unit_value(con.execute('SELECT * FROM translation_units WHERE project_id=? AND key=?',args).fetchone())
            if unit()!=row['baseline']:
                raise ValueError('Проект изменился')
            con.execute('UPDATE translation_units SET target_text=?,updated_at=? WHERE project_id=? AND key=?',
                        (row['after'],store._now(),*args))
            con.execute('INSERT INTO action_rows(action_id,key,before_json,after_json) VALUES(?,?,?,?)',
                        (aid,row['key'],row['baseline'],unit()))
    return dict(action_id=aid,count=len(selected))
