"""Remove only selected service translations from owned files, preserving other edits."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from . import jobs, store, writer
from .locparser import ENTRY, LocFile
from .provenance import removable


def _sha(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


@dataclass(frozen=True)
class FileChange:
    path: Path
    before: bytes | None
    after: bytes | None
    keys: list[str]
    kind: str

    def describe(self) -> dict:
        return dict(path=str(self.path), keys=self.keys, kind=self.kind,
                    before=_sha(self.before), after=_sha(self.after), delete=self.after is None)


def _check_path(ctx, path: Path) -> None:
    mode = ctx.project['write_mode']
    if not path.is_absolute() or path.resolve() != path or path.is_symlink() or '..' in path.parts:
        raise ValueError('Unsafe output path')
    if hasattr(ctx.scan, 'check_path'):
        ctx.scan.check_path(path)
        if mode != writer.IN_MOD:
            raise ValueError('Unsupported output mode')
    elif mode == writer.IN_MOD:
        if not path.is_relative_to(ctx.scan.mod_dir.resolve() / 'localization'):
            raise ValueError('Output outside this mod')
    elif mode == writer.PATCH_MOD:
        root = writer.pdx_mod_dir().resolve() / f"ck3loc_{ctx.project['mod_id']}_{ctx.project['target_lang']}"
        if (not path.is_relative_to(root / 'localization') and
                path != root / '.ck3loc/manifest.json'):
            raise ValueError('Output outside this patch')
    else:
        raise ValueError('Unknown output mode')
    if path.suffix.casefold() == '.yml' and not path.name.startswith('zz_ck3loc_'):
        raise ValueError('Not a generated translation file')
    if ctx.conn.execute('SELECT 1 FROM generated_outputs WHERE abs_path=? AND project_id<>?',
                        (str(path), ctx.project_id)).fetchone():
        raise ValueError('Output belongs to another project')


def _owned_bytes(row, path: Path, keys: set[str]) -> bytes | None:
    data = path.read_bytes() if path.exists() else None
    if data is not None and _sha(data)[:16] == row['file_hash']:
        return data
    # An edited unrelated file is not a reason to rewrite it or refuse the
    # removal. Use the archived version to detect keys removed outside LexLoom.
    original = writer.output_snapshot(row['file_hash'])
    if original is not None and not any(
            line.key in keys for payload in (original, data or b'')
            for line in LocFile.parse_bytes(payload).entries()):
        return None
    raise ValueError(f'Owned output changed or disappeared: {path}')


def _edit(ctx, path: Path, data: bytes, chosen: dict[str, dict]) -> FileChange | None:
    if path.name == 'manifest.json' and ctx.project['write_mode'] == writer.PATCH_MOD:
        manifest = json.loads(data)
        if any(manifest.get(k) != ctx.project[k] for k in ('mod_id', 'source_lang', 'target_lang')):
            raise ValueError('Wrong patch manifest')
        manifest['keys'] = [key for key in manifest['keys'] if key not in chosen]
        updated = json.dumps(manifest, ensure_ascii=False, indent=1).encode('utf-8')
        return FileChange(path, data, updated, sorted(chosen), 'manifest')
    if path.suffix.casefold() != '.yml':
        raise ValueError('Wrong output type')
    loc = LocFile.parse_bytes(data)
    entries = loc.entries()
    selected = [line for line in entries if line.key in chosen]
    if not selected:
        return None
    if loc.header_lang != ctx.project['target_lang'] or any(
            line.value != chosen[line.key]['target_text'] for line in selected):
        raise ValueError(f'The written translation differs from the reviewed selection: {path}')
    remaining = b''.join(line.raw for line in loc.lines if line.kind != ENTRY or line.key not in chosen)
    matched = sorted({line.key for line in selected})
    return FileChange(path, data, remaining if len(entries) > len(selected) else None,
                      matched, 'new_lang')


def plan_removal(ctx, chosen: dict[str, dict]) -> list[FileChange]:
    """Keep neighbouring bytes and their written hashes independent of current DB edits."""
    outputs = [r for r in writer._latest_outputs(ctx.conn, ctx.project_id)
               if r['write_mode'] == ctx.project['write_mode']]
    changes = []
    removed = set()
    keys = set(chosen)
    for row in sorted(outputs, key=lambda r: r['abs_path']):
        path = Path(row['abs_path'])
        if path.suffix.casefold() != '.yml':
            continue
        _check_path(ctx, path)
        data = _owned_bytes(row, path, keys)
        if data is None:
            continue
        change = _edit(ctx, path, data, chosen)
        if change:
            removed.update(change.keys)
            changes.append(change)
    if removed and ctx.project['write_mode'] == writer.PATCH_MOD:
        for row in outputs:
            path = Path(row['abs_path'])
            if path.name != 'manifest.json':
                continue
            _check_path(ctx, path)
            data = path.read_bytes()
            if _sha(data)[:16] != row['file_hash']:
                raise ValueError('Patch manifest was edited')
            changes.append(_edit(ctx, path, data, {key: chosen[key] for key in removed}))
    return changes


def plan_action(ctx, action_id: str, *, restore: bool) -> list[FileChange]:
    """File removal follows the database action. Restore follows its explicit undo."""
    rows = ctx.conn.execute("""SELECT r.key,r.before_json,r.undone FROM action_rows r
        JOIN translation_actions a ON r.action_id=a.id
        WHERE a.id=? AND a.project_id=? AND a.kind='remove_service'""",
        (action_id, ctx.project_id)).fetchall()
    if not rows or any(row['undone'] != restore for row in rows):
        raise ValueError('Removal or undo is incomplete')
    units = store.get_units(ctx.conn, ctx.project_id)
    chosen = {row['key']: json.loads(row['before_json']) for row in rows}
    for key, unit in chosen.items():
        expected = unit if restore else None
        if (not removable(unit) or unit['project_id'] != ctx.project_id or unit['key'] != key
                or jobs.unit_value(units.get(key)) != jobs.unit_value(expected)):
            raise ValueError('Later changes are protected')
    record = ctx.conn.execute('SELECT value FROM meta WHERE key=?',
                              ('service_files:' + action_id,)).fetchone()
    if not restore:
        if record:
            raise ValueError('Files already updated')
        return plan_removal(ctx, chosen)
    if not record:
        raise ValueError('No file receipt')
    receipt = json.loads(record[0])
    if receipt['mode'] != ctx.project['write_mode'] or receipt.get('restored'):
        raise ValueError('File receipt is no longer applicable')
    latest = {row['abs_path']: row for row in writer._latest_outputs(ctx.conn, ctx.project_id)}
    changes = []
    for item in receipt['files']:
        path = Path(item['path'])
        _check_path(ctx, path)
        if not item['keys'] or not set(item['keys']) <= chosen.keys():
            raise ValueError('Invalid receipt keys')
        current = path.read_bytes() if path.exists() else None
        if _sha(current) != item['after']:
            raise ValueError('Output changed after removal')
        owner = latest.get(str(path))
        if current is None:
            if owner or not ctx.conn.execute('SELECT 1 FROM output_paths WHERE project_id=? AND abs_path=?',
                                             (ctx.project_id, str(path))).fetchone():
                raise ValueError('Missing ownership record')
        elif not owner or owner['file_hash'] != item['after'][:16]:
            raise ValueError('Output ownership changed')
        original = writer.output_snapshot(item['before'][:16])
        if original is None or _sha(original) != item['before']:
            raise ValueError('Missing or damaged original snapshot')
        # A valid snapshot of another file must not be accepted as this file's
        # pre-removal content. Reproduce the exact change in memory.
        check = _edit(ctx, path, original, {key: chosen[key] for key in item['keys']})
        if not check or check.describe() != item:
            raise ValueError('Original snapshot does not match the removal')
        changes.append(FileChange(path, current, original, item['keys'], item['kind']))
    return changes


def apply_files(ctx, action_id: str, changes: list[FileChange], *, restore: bool = False) -> writer.WriteResult:
    """Commit receipts, project changes and writer history under the writer's rollback guard."""
    if not changes or not ctx.conn.in_transaction:
        raise ValueError('File changes require an open transaction')
    plan = writer.WritePlan(ctx.project['write_mode'], 'delta')
    for change in changes:
        _check_path(ctx, change.path)
        if change.before is not None:
            writer._archive_output(change.before)
        plan.baselines[str(change.path)] = _sha(change.before)[:16] if change.before is not None else None
        if change.after is None:
            plan.delete_paths.append(change.path)
        else:
            keys = change.keys if restore and change.kind != 'manifest' else []
            plan.files.append(writer.PlannedFile(change.path, change.after, keys, change.kind))
    key = 'service_files:' + action_id
    if restore:
        receipt = json.loads(ctx.conn.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()[0])
        receipt['restored'] = True
        ctx.conn.execute('UPDATE meta SET value=? WHERE key=?', (jobs.encode(receipt), key))
    else:
        receipt = dict(mode=plan.write_mode, files=[c.describe() for c in changes])
        ctx.conn.execute('INSERT INTO meta(key,value) VALUES (?,?)', (key, jobs.encode(receipt)))
    # The retained translations may differ from the live project. Never mark
    # their newer database values as written.
    units = store.get_units(ctx.conn, ctx.project_id) if restore else {}
    return writer.apply_write_plan(ctx.conn, ctx.project_id, plan, ctx.scan, units)
