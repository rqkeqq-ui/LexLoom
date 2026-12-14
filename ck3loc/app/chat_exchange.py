"""Profile-scoped external translation files over MCP. No client filesystem access."""
from __future__ import annotations

from base64 import b64decode, b64encode
from contextlib import closing
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import zipfile
import zlib

from ck3loc.core import bundle, db, exchange, instructions, settings, xliff
from ck3loc.core.glossary_seed import load_glossary, relevant_glossary
from ck3loc.core.scanner import semantic_hash
from .library import Library

_TEXT = dict(type='string', minLength=1, maxLength=512)
_COUNT = dict(type='integer', minimum=1, maximum=10000000)
_FLAG = dict(type='boolean')
_ATTACHMENT = dict(type='object', additionalProperties=False, required=['name', 'content'],
                   properties=dict(name=_TEXT, content=dict(_TEXT, maxLength=8 * 1024 * 1024)))
CATALOG = {
    'exchange_preview': (
        'Prepare external_llm files without automatic reuse. Split per project by plan part_size, '
        'or specify archives per project OR characters per part. Returns a 24h exchange_id.',
        dict(plan_id=_TEXT, format=dict(_TEXT, enum=sorted(exchange.FORMATS)),
             archives=_COUNT, characters=_COUNT), ['plan_id', 'format']),
    'exchange_part': (
        'Download a numbered part as base64 with its prompt and manifest. Optional ZIP includes '
        'both documents. remaining_only skips returned keys. Never writes to client paths.',
        dict(exchange_id=_TEXT, part=_COUNT, zip=_FLAG, remaining_only=_FLAG), ['exchange_id', 'part']),
    'exchange_status': (
        'Revalidate a file exchange after reconnect and list outstanding counts per part.',
        dict(exchange_id=_TEXT), ['exchange_id']),
    'exchange_import': (
        'Validate returned files (base64 content, name only) or ZIPs. dry_run validates without storing. '
        'Otherwise submit valid translations to the agent inbox. Inspect with agent_review and request '
        'draft separately once complete. Never applies or writes game files.',
        dict(exchange_id=_TEXT, dry_run=_FLAG,
             files=dict(type='array', minItems=1, maxItems=32, items=_ATTACHMENT)),
        ['exchange_id', 'files']),
}


def _guidance(library, ids):
    path = db.database_path(library.profile.id)
    default = settings.get('llm_instructions') or ''
    if not path.is_file():
        return {mid: (default, []) for mid in ids}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
        con.row_factory = sqlite3.Row
        con.execute('BEGIN')
        result = {}
        for mid in ids:
            row = con.execute("""SELECT id FROM translation_projects
                WHERE mod_id=? AND source_lang=? AND target_lang=?""",
                (mid, library.source, library.target)).fetchone()
            text = instructions.read(con, row[0]) if row else default
            result[mid] = text, load_glossary(con, mid, library.source, library.target)
        return result


def _layout(rows, options, size):
    from itertools import groupby

    offset = 0
    for mid, group in groupby(rows, key=lambda row: row['id']):
        lengths = [len(row['text']) for row in group]
        sizes = exchange.package_sizes(len(lengths), archives=options.get('archives'),
                                       chars_per_archive=options.get('characters'), lengths=lengths,
                                       rows_per_archive=None if 'archives' in options else size)
        for count in sizes:
            yield dict(id=mid, offset=offset, count=count)
            offset += count


def _received(library, plan_id):
    from .operations import _scope

    path, scope = _scope(library)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as con:
        item = con.execute("""SELECT payload FROM objects WHERE id=? AND scope=?
            AND kind IN ('inbox','accepted')""", ('agent-'+plan_id, scope)).fetchone()
    return {int(i): row for i, row in json.loads(item[0])['rows'].items()} if item else {}


def execute(library: Library, name: str, args: dict) -> dict:
    from .operations import _object, _digest, preview_rows

    preview = name == 'exchange_preview'
    if preview and 'archives' in args and 'characters' in args:
        raise ValueError('Choose one split mode')
    eid = args.get('exchange_id')
    options = args if preview else _object(library, 'exchange', token=eid)
    plan_id = options['plan_id']
    config = _object(library, 'plan', token=plan_id)['args']
    if config['provider'] != 'external_llm' or config.get('use_memory', True) or config.get('use_vanilla'):
        raise ValueError('Choose external_llm with use_memory=false and use_vanilla=false')
    rows = preview_rows(library, plan_id, 0, 10000000)['rows']
    guidance = _guidance(library, {row['id'] for row in rows})
    if preview:
        eid = _object(library, 'exchange', dict(options, guidance=_digest(guidance)))
    elif options['guidance'] != _digest(guidance):
        raise ValueError('Exchange instructions changed')
    parts = list(_layout(rows, options, config.get('part_size', 500)))
    received = _received(library, plan_id)
    for i, part in enumerate(parts, 1):
        start = part['offset']
        part.update(part=i, export_id=_digest([eid, i])[:32],
                    remaining=sum(j not in received for j in range(start, start+part['count'])))
    fmt = options['format']
    if name == 'exchange_part':
        if args['part'] > len(parts):
            raise ValueError('Unknown part')
        part = parts[args['part']-1]
        return _download(library, part, rows, fmt, guidance[part['id']], args,
                         received if args.get('remaining_only') else {})
    if name == 'exchange_import':
        return _upload(library, plan_id, args, parts, rows, fmt, received)
    return dict(game=library.profile.id, source=library.source, target=library.target,
                exchange_id=eid, plan_id=plan_id, format=fmt, total=len(rows), parts=parts,
                received=len(received), remaining=len(rows)-len(received))


def _download(library, part, rows, fmt, guidance, args, skip):
    first = part['offset']
    indexed = [(i-first, dict(key=rows[i]['key'], source=rows[i]['text'],
                              current_target=rows[i]['target']))
               for i in range(first, first+part['count']) if i not in skip]
    if not indexed:
        raise ValueError('Part already returned')
    selected = [row for _, row in indexed]
    token = part['export_id']
    base = f"part_{part['part']:03d}"
    filename = base + (f'_l_{library.target}.yml' if fmt == 'yml' else '.'+fmt)
    if fmt == 'jsonl':
        data = ''.join(bundle.jsonl_line(row, token, f'u{i+1:04d}')+'\n'
                       for i, row in indexed).encode()
    elif fmt == 'yml':
        data = exchange.yml_payload(selected, library.target, token)
    else:
        data, _ = xliff.xliff_payload(selected, library.source, library.target, token)
        if skip:
            root = ET.fromstring(data)
            for unit, (i, _) in zip(root.iter(f'{{{xliff.NS}}}unit'), indexed):
                unit.set('id', f'u{i+1:04d}')
            data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    manifest = dict(game=library.profile.id, source=library.source, target=library.target,
                    name=filename, export_id=token, id=part['id'], keys=[r['key'] for r in selected])
    text, terms = guidance
    relevant = relevant_glossary(terms, [r['source'] for r in selected])
    prompt = (f'{library.profile.name} · {library.source} → {library.target} · {filename}\n'
              + exchange.FORMAT_RULES[fmt][1]
              + '\nСохрани коды игры и маркеры ⟦T1⟧ без изменений. Верни весь файл.'
              + ''.join(f'\n{s} → {t}' for s, t in relevant))
    prompt = instructions.append(prompt, text)
    if args.get('zip'):
        buffer = BytesIO()
        with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(filename, data)
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
            archive.writestr('PROMPT.txt', prompt)
        filename, data = base+'.zip', buffer.getvalue()
    return dict(name=filename, content=b64encode(data).decode('ascii'), bytes=len(data),
                manifest=manifest, prompt=prompt)


def _safe_path(name):
    path = PurePosixPath(name)
    return (bool(path.name) and not path.is_absolute() and '..' not in path.parts
            and ':' not in name and '\\' not in name and '\0' not in name)


def _attachment(item, budget):
    name = item['name']
    if not _safe_path(name) or '/' in name:
        raise ValueError('Unsafe name')
    data = b64decode(item['content'], validate=True)
    if not name.lower().endswith('.zip'):
        if len(data) > budget:
            raise ValueError('Attachment limit exceeded')
        return [(name, data)]
    with zipfile.ZipFile(BytesIO(data)) as archive:
        files = archive.infolist()
        if (len(files) > 256 or sum(f.file_size for f in files) > budget
                or any(not _safe_path(f.filename) or f.flag_bits & 1 for f in files)
                or len({f.filename.casefold() for f in files}) != len(files)):
            raise ValueError('Unsafe archive')
        return [(f.filename, archive.read(f)) for f in files
                if not f.is_dir() and PurePosixPath(f.filename).suffix.lower() in exchange.SUPPORTED]


def _register(con, token, source):
    con.execute('DELETE FROM export_units')
    con.execute('DELETE FROM exports')
    con.execute("INSERT INTO exports VALUES (?,1,'','',?)", (token, len(source)))
    con.executemany('INSERT INTO export_units VALUES (?,?,?,?,?)', [
        (token, f'u{i:04d}', row['key'], row['text'], semantic_hash(row['text']))
        for i, row in enumerate(source, 1)])


def _read(con, root, filename, data, parts, rows, fmt, library):
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix != '.' + fmt and not (fmt == 'xliff' and suffix == '.xlf'):
        raise ValueError('Unexpected file type')
    # Never extract an archive member by its name. Reuse the core file validators
    # with a private export registry derived from the exact revalidated plan.
    path = root / ('result.' + fmt)
    if fmt == 'xliff':
        xml = data.decode('utf-8-sig')
        if '<!DOCTYPE' in xml or '\0' in xml:
            raise ValueError('Unsupported XML declaration')
        document = ET.fromstring(xml)
        ns = '{' + xliff.NS + '}'
        if document.tag != ns+'xliff' or len(document.findall(ns+'file')) != 1:
            raise ValueError('Expected one XLIFF file')
        # Core XLIFF uses protected text markers. Accepting nested XML would
        # silently lose text after the first child because the parser uses .text.
        for unit in document.iter(ns+'unit'):
            segments = unit.findall(ns+'segment')
            if len(segments) != 1:
                raise ValueError('Expected one XLIFF segment per unit')
            for tag in ('source', 'target'):
                nodes = segments[0].findall(ns+tag)
                if len(nodes) > 1 or any(len(node) for node in nodes):
                    raise ValueError('Use protected text markers in XLIFF')
    path.write_bytes(data)
    token = exchange.file_export_id(path)
    if token not in parts:
        raise ValueError('Unknown export ID')
    part = parts[token]
    first = part['offset']
    source = rows[first:first+part['count']]
    _register(con, token, source)
    values = {row['key']: row['text'] for row in source}
    positions = {row['key']: i for i, row in enumerate(source, first)}
    if fmt == 'jsonl':
        report = bundle.import_jsonl(con, path, values, token)
        if not report.fatal:
            lines = (json.loads(line) for line in data.decode('utf-8-sig').splitlines() if line.strip())
            original = {str(obj.get('id', '')): obj for obj in lines}
            valid = []
            for item in report.accepted:
                i = positions[item.key] - first
                uid = f'u{i+1:04d}'
                row = dict(key=item.key, source=source[i]['text'], current_target=source[i]['target'])
                expected = json.loads(bundle.jsonl_line(row, token, uid))
                if dict(original[uid], target='') != expected:
                    report.rejected.append(bundle.RejectedUnit(item.key, uid, 'Metadata changed'))
                else:
                    valid.append(item)
            report.accepted = valid
    elif fmt == 'xliff':
        report = xliff.import_xliff(con, path, values)
    else:
        ctx = SimpleNamespace(conn=con, source_values=values, project={'target_lang': library.target})
        report = exchange.import_yml(ctx, path, token)
        valid = []
        for item in report.accepted:
            row = rows[positions[item.key]]
            if item.target == (row['target'] or row['text']):
                report.rejected.append(bundle.RejectedUnit(item.key, '', 'Unchanged export value'))
            else:
                valid.append(item)
        report.accepted = valid
    if report.fatal:
        raise ValueError('Invalid file or language')
    return report, positions


def _upload(library, plan_id, args, parts, rows, fmt, received):
    from . import inbox

    registry = {p['export_id']: p for p in parts}
    rejected, valid, conflicted = [], {}, set()
    duplicates = 0
    budget = 32 * 1024 * 1024
    with TemporaryDirectory(prefix='lexloom-exchange-') as tmp, closing(sqlite3.connect(':memory:')) as con:
        con.row_factory = sqlite3.Row
        con.executescript(db.SCHEMA)
        con.execute('INSERT INTO translation_projects(id,mod_id,source_lang,target_lang) VALUES(1,?,?,?)',
                    ('', library.source, library.target))
        for index, item in enumerate(args['files']):
            try:
                files = _attachment(item, budget)
                if not files:
                    raise ValueError('No translation files')
            except (ValueError, zipfile.BadZipFile, RuntimeError, zlib.error, EOFError):
                rejected.append(dict(index=index, reason='Invalid, unsafe, oversized or empty attachment'))
                continue
            for filename, data in files:
                budget -= len(data)
                try:
                    report, positions = _read(con, Path(tmp), filename, data, registry, rows, fmt, library)
                except (ValueError, ET.ParseError, TypeError, RecursionError, LookupError):
                    rejected.append(dict(index=index, file=filename, reason='Invalid file, language or export ID'))
                    continue
                rejected.extend(dict(index=index, file=filename, key=r.key, reason=r.reason)
                                for r in report.rejected)
                for unit in report.accepted:
                    position = positions[unit.key]
                    row = rows[position]
                    proposal = dict(id=row['id'], key=unit.key, target=unit.target)
                    try:
                        inbox._check_row(row, proposal)
                    except ValueError:
                        rejected.append(dict(index=index, key=unit.key, reason='Invalid translation'))
                        continue
                    previous = received.get(position) or valid.get(position)
                    if previous == proposal:
                        duplicates += 1
                    elif previous or position in conflicted:
                        valid.pop(position, None)
                        conflicted.add(position)
                        rejected.append(dict(index=index, key=unit.key, reason='Conflicting translations'))
                    else:
                        valid[position] = proposal
    dry_run = args.get('dry_run', False)
    count = len(received)
    if not dry_run and valid:
        count = inbox.submit_indexed(library, plan_id, valid)['received']
    return dict(dry_run=dry_run, accepted=len(valid), received=count, remaining=len(rows)-count,
                duplicates=duplicates, rejected=rejected, receipt='agent-'+plan_id if count else None)
