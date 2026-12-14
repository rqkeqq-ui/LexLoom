"""Preview the same ordered rows, boundaries and instructions the CK3 exporter uses."""
from __future__ import annotations

import os
import zlib

from ck3loc.core import exchange
from ck3loc.core.bundle import jsonl_line
from ck3loc.core.glossary_seed import load_glossary
from ck3loc.core.xliff import xliff_payload

SPLITS = {'keys':'rows_per_archive', 'archives':'archives', 'characters':'chars_per_archive'}


def split_options(mode: str, amount: int) -> dict:
    if mode not in SPLITS or type(amount) is not int or not 1 <= amount <= 100_000_000:
        raise ValueError('Проверьте параметры разбиения')
    return {SPLITS[mode]:amount}


def ordered_rows(plan: exchange.ExportPlan) -> list[dict]:
    return sorted((r for part in plan.parts for r in part.rows),key=lambda r:r['key'])


def _sizes(plan: exchange.ExportPlan, rows: list[dict]) -> tuple[int, int]:
    # Keep estimates stable across revalidation. Registration generates a fresh UUID.
    placeholder = '0123456789abcdef0123456789abcdef'
    if plan.fmt == 'jsonl':
        files = [''.join(jsonl_line(row, placeholder, f'u{i:04d}') + os.linesep
                         for i, row in enumerate(rows, 1)).encode('utf8')]
    elif plan.fmt == 'xliff':
        files = [xliff_payload(rows, plan.source_lang, plan.target_lang, placeholder)[0]]
    else:
        groups = {}
        for row in rows:
            groups.setdefault(row['rel_path'], []).append(row)
        files = [exchange.yml_payload(group, plan.target_lang, placeholder) for group in groups.values()]
    return sum(map(len, files)), sum(len(zlib.compress(data)) + 140 for data in files)


def preview(ctx, plan: exchange.ExportPlan, mode: str, amount: int, name: str) -> dict:
    rows = ordered_rows(plan)
    sizes = exchange.split_preview([rows],**split_options(mode,amount))
    names = exchange.package_names(name,len(sizes))
    archives = []
    offset = 0
    for filename,count in zip(names,sizes):
        group = rows[offset:offset+count]
        offset += count
        raw, compressed = _sizes(plan, group)
        archives.append(dict(name=filename,keys=count,characters=sum(len(r['source']) for r in group),
                             bytes=raw,compressed=compressed))
    source,target = plan.source_lang,plan.target_lang
    glossary = dict(load_glossary(ctx.conn,ctx.project['mod_id'],source,target))
    folder = exchange._slug(name)
    prompt = exchange.package_prompt(names,plan.fmt,{(source,target)},glossary,
                                     [r['source'] for r in rows],{folder:plan.guidance} if plan.guidance else {}) if rows else ''
    return dict(archives=archives,prompt=prompt,characters=sum(r['characters'] for r in archives),
                bytes=sum(r['bytes'] for r in archives),
                compressed=sum(r['compressed'] for r in archives),mode=mode,amount=amount,
                maxCharacters=max((r['characters'] for r in archives),default=1))
