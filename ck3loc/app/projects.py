"""Shared projection of one game, mod and language pair. Reading never creates projects."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from functools import lru_cache
import re
import sqlite3
import uuid

from ck3loc.core import db, jobs, status, store
from ck3loc.core.scanner import semantic_hash
from ck3loc.core.tokens import validate_translation
from .library import Library, Row, Snapshot


@dataclass(frozen=True, slots=True)
class Line:
    key: str
    text: str
    target: str
    file: str
    line: int
    category: str
    origin: str
    provider: str
    review: str
    previous: str
    updated: str
    baseline: str
    scope: tuple[str, str, str, str]
    revision: str
    errors: tuple[str, ...]
    method: str = ''
    model: str = ''

    def matches(self, group: str) -> bool:
        if group == 'all':
            return True
        if group == 'errors':
            return bool(self.errors)
        if group == 'remaining':
            return self.category in ('missing', 'placeholder', 'stale', 'invalid')
        if group == 'external':
            return self.origin == 'external_mod' and self.category == 'translated'
        if group == 'unchanged':
            return (self.category == 'translated' and self.review not in ('approved','reviewed')
                    and status.prose(self.text).casefold() == status.prose(self.target).casefold())
        return self.category == group


@dataclass(frozen=True, slots=True)
class ProjectView:
    lines: tuple[Line, ...]
    summary: dict[str, int]
    segments: dict[str, int]
    snapshot: Snapshot
    sources: frozenset[tuple[str, str]]
    updated: str
    linked: str = ''
    linked_revision: str = ''
    inferred: bool = False
    diagnostic_count: int = 0
    llm_drafts: int = 0
    mcp_drafts: int = 0
    mcp_active: int = 0


def _key_references(game: str, rows: tuple[Row, ...]) -> set[str]:
    """CK3 dynamic localization can return another key to a script as literal data."""
    if game != 'ck3':
        return set()
    candidates = {r.text for r in rows if r.text != r.key and '_' in r.text
                  and re.fullmatch(r'[\w.-]+', r.text)}
    return candidates.intersection(r.key for r in rows) if candidates else set()


def _line(scope: tuple, revision: str, row: Row, unit: sqlite3.Row | None, catalog: bool,
          references: set[str]) -> Line:
    data = dict(unit or {})
    own = data.get('target_text')
    target = own or row.target or ''
    origin = data.get('origin_kind', 'unknown') if own else 'native' if target else ''
    errors = tuple(validate_translation(row.text, target)) if target else ()
    if (row.text != row.key and row.text in references) or status.technical(row.text):
        category = 'technical'
    elif not target.strip():
        category = 'missing'
    elif own and data['source_hash'] != semantic_hash(row.text):
        category = 'stale'
    elif errors:
        category = 'invalid'
    elif own and data.get('status')=='approved':
        category = 'translated'
    elif (own and scope[0] == 'ck3' and scope[2:] == ('english','russian')
          and not jobs.protected_unit(unit) and status.english_prose(target, row.key, row.file)):
        category = 'placeholder'
    elif status.placeholder(row.text, target, catalog=catalog and not own, key=row.key, file=row.file,
                            game=scope[0], english_to_russian=scope[2:]==('english','russian') and not own):
        category = 'placeholder'
    else:
        category = 'translated'
    return Line(row.key, row.text, target, row.file, row.line, category, origin,
                data.get('provider', ''), data.get('status', ''), data.get('source_text', ''),
                data.get('updated_at', ''), jobs.unit_value(unit), scope, revision, errors,
                data.get('method',''), data.get('model',''))


def usable_external(line: Line, target: str | None) -> bool:
    return bool(target and target.strip() and line.category in ('missing','placeholder','invalid')
                and line.origin in ('','native') and not status.placeholder(
                    line.text,target,key=line.key,file=line.file,game=line.scope[0],
                    english_to_russian=line.scope[2:]==('english','russian'),
                    catalog=line.category=='placeholder')
                and not validate_translation(line.text,target))


def _copied_files(rows: tuple[Row, ...]) -> set[str]:
    """A translated file in the same mod does not validate unrelated copied titles."""
    groups = defaultdict(list)
    for row in rows:
        if row.target:
            groups[row.file].append(row)
    if not groups:
        return set()
    if status.copied_catalog((row.text, row.target) for rows in groups.values() for row in rows):
        return set(groups)
    return {file for file, rows in groups.items() if len(rows) >= 10 and
            status.copied_catalog((row.text, row.target) for row in rows)}


@lru_cache(maxsize=256)
def _native_lines(scope: tuple, revision: str, rows: tuple[Row, ...]) -> tuple[Line, ...]:
    """Only immutable file data. Project units and linked mods are read on every call."""
    copied = _copied_files(rows)
    references = _key_references(scope[0], rows)
    return tuple(_line(scope, revision, row, None, row.file in copied, references) for row in rows)


def project_view(mod_id: str, snapshot: Snapshot,
                 resolve: Callable[[str], Snapshot | None] | None = None, *,
                 suggestion: str = '') -> ProjectView:
    scope = snapshot.game, mod_id, snapshot.source, snapshot.target
    path = db.database_path(snapshot.game)
    units = {}
    llm_drafts = mcp_drafts = 0
    linked = ''
    choice = None
    if path.is_file():
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as con:
            con.row_factory = sqlite3.Row
            project = con.execute("""SELECT id FROM translation_projects
                WHERE mod_id=? AND source_lang=? AND target_lang=?""", scope[1:]).fetchone()
            if project:
                units = store.get_units(con, project[0])
                llm_drafts, mcp_drafts = con.execute("""
                    SELECT COUNT(DISTINCT r.key),
                           COUNT(DISTINCT CASE WHEN json_extract(r.provenance,'$.method')='mcp' THEN r.key END)
                    FROM translation_jobs j JOIN job_results r ON r.job_id=j.id
                    WHERE j.project_id=? AND j.state IN ('draft','completed','partially_applied','failed','paused','stopped')
                      AND r.applied=0 AND r.target_text<>'' AND json_valid(r.provenance)
                      AND json_extract(r.provenance,'$.origin_kind')='llm'
                """, (project[0],)).fetchone()
            choice = con.execute("""SELECT provider_mod_id FROM translation_providers
                WHERE mod_id=? AND target_lang=?""", (mod_id,snapshot.target)).fetchone()
            if choice and choice[0] != mod_id:
                linked = choice[0]
    if not choice:
        linked = suggestion
    patch = resolve(linked) if linked and resolve else None
    external = {}
    if patch and patch.complete and (patch.game,patch.source,patch.target)==(snapshot.game,snapshot.source,snapshot.target):
        external = {r.key:r.text for r in patch.translations}

    def effective(row):
        unit = units.get(row.key)
        line = _line(scope, snapshot.revision, row, unit, row.file in copied, references)
        target = external.get(row.key)
        if usable_external(line,target) and not (unit and unit['target_text']):
            return replace(line, target=target, origin='external_mod', provider=linked,
                           category='translated', errors=())
        return line

    if (snapshot.complete and not units and not linked and len(snapshot.rows) <= 512
            and sum(len(r.text)+len(r.target or '')+len(r.key) for r in snapshot.rows) <= 65536):
        lines = _native_lines(scope, snapshot.revision, snapshot.rows)
    else:
        copied = _copied_files(snapshot.rows)
        references = _key_references(scope[0], snapshot.rows)
        lines = tuple(effective(row) for row in snapshot.rows)
    counts = Counter(line.category for line in lines)
    eligible = len(lines) - counts['technical']
    summary = {k: counts[k] for k in ('translated','stale','technical','placeholder','missing','invalid')}
    summary.update(all=len(lines), eligible=eligible, remaining=eligible-counts['translated'],
                   errors=sum(bool(r.errors) for r in lines), external=sum(r.matches('external') for r in lines))
    segments = Counter(line.origin if line.category == 'translated' else line.category
                       for line in lines if line.category != 'technical')
    sources = frozenset((r.provider, r.origin) for r in lines if r.category == 'translated' and r.origin)
    updated = max((r.updated for r in lines if r.updated), default='')[:10]
    # The diagnostic table lists each faulty line once, even when it is also stale.
    warnings = sum(r.category=='stale' and not r.errors for r in lines) if counts['stale'] else 0
    diagnostics = len(snapshot.issues) + summary['errors'] + warnings
    return ProjectView(lines, summary, dict(segments), snapshot, sources, updated,
                       linked, patch.revision if patch else '',bool(linked and not choice),diagnostics,
                       llm_drafts,mcp_drafts,sum(r.method=='mcp' and r.origin=='llm'
                                                and r.category=='translated' for r in lines) if units else 0)


def installed_view(library: Library, mod, snapshot: Snapshot, mods: dict) -> ProjectView:
    from ck3loc.core import settings
    from .matching import automatic
    cache = {}
    def resolve(mid):
        if mid in mods and mid not in cache:
            cache[mid] = library.read(mods[mid].path)
        return cache.get(mid)
    from .collection import cached
    evidence = cached(library,{mod.mod_id:mod})
    suggested = automatic(mod,snapshot,mods.values(),resolve,settings.load(),
                          workshop=evidence.get(mod.mod_id,()))
    return project_view(mod.mod_id,snapshot,resolve,suggestion=suggested)


def edit(library: Library, mod_id: str, original: Line, target: str,
         review: str = 'reviewed') -> str:
    """Save an explicit manual edit. Optimistic concurrency is checked under the write lock."""
    if (library.profile.id, mod_id, library.source, library.target) != original.scope:
        raise ValueError('Проект изменился')
    if review not in ('reviewed','approved') or not target.strip():
        raise ValueError('Укажите перевод и статус проверки')
    problems = validate_translation(original.text, target)
    if problems:
        raise ValueError(', '.join(problems))
    mod = next((m for m in library.iter_mods() if m.mod_id == mod_id), None)
    if not mod or (snapshot := library.read(mod.path)).revision != original.revision or not snapshot.complete:
        raise ValueError('Состав файлов изменился. Обновите проект.')
    if not any(r.key == original.key and r.text == original.text for r in snapshot.rows):
        raise ValueError('Исходник изменился')
    with closing(db.connect(game=library.profile.id)) as con, con:
        con.execute('BEGIN IMMEDIATE')
        pair = original.scope[1:]
        con.execute("""INSERT OR IGNORE INTO translation_projects
            (mod_id,source_lang,target_lang,created_at) VALUES(?,?,?,?)""", (*pair, store._now()))
        pid = con.execute("""SELECT id FROM translation_projects
            WHERE mod_id=? AND source_lang=? AND target_lang=?""", pair).fetchone()[0]

        def current():
            return con.execute("SELECT * FROM translation_units WHERE project_id=? AND key=?",
                               (pid,original.key)).fetchone()

        before = current()
        if jobs.unit_value(before) != original.baseline:
            raise ValueError('Перевод уже изменён. Обновите проект.')
        provenance = dict(provider='manual')
        if target == original.target:
            if before and before['target_text']:
                provenance = {k: before[k] for k in ('provider','origin_kind','method','model','job_id')}
            elif original.origin == 'external_mod':
                provenance = dict(provider=original.provider, origin_kind='external_mod')
            else:
                provenance = dict(provider='native')
        store.upsert_unit(con,pid,original.key,original.text,semantic_hash(original.text),
                          target,review,**provenance)
        action = uuid.uuid4().hex
        con.execute("INSERT INTO translation_actions VALUES(?,?,?,?,0)",
                    (action,pid,'manual',store._now()))
        con.execute("""INSERT INTO action_rows(action_id,key,before_json,after_json)
                       VALUES(?,?,?,?)""", (action,original.key,original.baseline,jobs.unit_value(current())))
        return action
