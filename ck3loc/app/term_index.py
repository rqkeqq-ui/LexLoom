"""Derived glossary. Installed content is an overlay, never written on discovery."""
from __future__ import annotations

from contextlib import closing
import sqlite3

from ck3loc.core import db
from ck3loc.core.glossary_seed import enabled_term_filter
from ck3loc.core.status import placeholder
from ck3loc.core.tokens import validate_translation
from .library import Library
from .projects import Line, ProjectView, project_view


class TermIndex:
    def __init__(self, library: Library, views: dict[str,ProjectView]):
        self.pair = library.profile.id, library.source, library.target
        self.manual = {}
        self.auto = {}
        self.llm_sources = {}
        self.suppressed = set()
        path = db.database_path(library.profile.id)
        if path.is_file():
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
                if con.execute("SELECT 1 FROM sqlite_master WHERE name='memory_suppressions'").fetchone():
                    self.suppressed.update(con.execute('''
                        SELECT p.mod_id,s.key,m.source_text,m.target_text
                        FROM memory_suppressions s JOIN translation_projects p ON p.id=s.project_id
                        JOIN translation_memory m ON m.id=s.memory_id
                        WHERE p.source_lang=? AND p.target_lang=?''',self.pair[1:]))
                for level, mid, source, target, mode, origin in con.execute(f"""
                    SELECT level,mod_id,source_term,target_term,mode,origin FROM glossary_terms
                    WHERE source_lang=? AND target_lang=? AND level IN ('global','mod')
                    {enabled_term_filter()}
                    ORDER BY origin='user',id""", self.pair[1:]):
                    key = (mid if level=='mod' else '',source)
                    if mode=='forbidden':
                        self.manual[key] = None
                    elif key not in self.manual or self.manual[key] is not None:
                        self.manual[key] = (target,origin)
        for mid,view in sorted(views.items()):
            if view.snapshot.patch or not view.snapshot.complete or not view.summary['translated']:
                continue
            for line in view.lines:
                if (line.category!='translated' or line.target==line.text
                        or line.scope != (self.pair[0],mid,*self.pair[1:])):
                    continue
                if line.origin not in ('native','external_mod') and line.review not in ('approved','reviewed'):
                    continue
                key = (line.key,line.text)
                value = (line.target,mid,line.origin)
                if line.origin=='llm' and key not in self.auto:
                    self.llm_sources[key] = (line.provider,line.model)
                previous = self.auto.setdefault(key,value)
                if previous and previous[0]!=line.target:
                    self.auto[key] = None

    def lookup(self, mid: str, line: Line) -> dict | None:
        if (not line.matches('remaining') or line.scope!=(self.pair[0],mid,*self.pair[1:])
                or line.origin=='manual' or line.review in ('manual','reviewed','approved')):
            return None
        specific = (mid,line.text)
        general = ('',line.text)
        if specific in self.manual or general in self.manual:
            term = self.manual.get(specific,self.manual.get(general))
            if not term:
                return None
            target, donor = term
            provider, origin = 'glossary','unknown'
        else:
            term = self.auto.get((line.key,line.text))
            if not term or term[1]==mid:
                return None
            target, donor, _ = term
            provider, origin = donor,'external_mod'
            if term[2]=='llm':
                provider, model = self.llm_sources[(line.key,line.text)]
                origin = 'llm'
        if ((mid,line.key,line.text,target) in self.suppressed
                or not target.strip() or target==line.target or placeholder(
                    line.text,target,key=line.key,file=line.file,game=self.pair[0],
                    english_to_russian=self.pair[1:]==('english','russian'))
                or validate_translation(line.text,target)):
            return None
        return dict(key=line.key, target=target, provider=provider, origin=origin,
                    method='glossary', donor=donor, **({'model':model} if origin=='llm' else {}))

    def counts(self, views: dict[str,ProjectView]) -> dict[str,int]:
        populated = bool(self.manual or self.auto)
        return {mid:sum(self.lookup(mid,r) is not None for r in v.lines) if populated and v.summary['remaining'] else 0
                for mid,v in views.items() if not v.snapshot.patch and v.snapshot.complete}

    def candidates(self):
        for (key,source),term in self.auto.items():
            if term:
                target,mid,origin = term
                yield dict(key=key,source=source,target=target,mod_id=mid,origin=origin)


def installed_views(library: Library, *, positions: dict[str, int] | None = None) -> tuple[dict,dict]:
    from .matching import automatic
    from .collection import cached
    from ck3loc.core import settings
    mods = {m.mod_id:m for m in library.iter_mods() if positions is None or m.mod_id in positions}
    with library.batch() as reader:
        snapshots = {mid:reader.read(mod.path) for mid,mod in mods.items()}
    patches = [mods[mid] for mid,snap in snapshots.items() if snap.patch]
    cfg = settings.load()
    evidence = cached(library,mods) if patches else {}
    views = {}
    for mid,snap in snapshots.items():
        def resolve(peer: str, original=mid):
            if positions is not None and positions.get(peer, 0) <= positions[original]:
                return None
            return snapshots.get(peer)
        suggestion = automatic(mods[mid],snap,patches,resolve,cfg,workshop=evidence.get(mid,())) if patches else ''
        views[mid] = project_view(mid,snap,resolve,suggestion=suggestion)
    return mods,views
