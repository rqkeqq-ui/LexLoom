"""Recover one missing owned output without regenerating it from the current project."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import tempfile

from ck3loc.core import writer
from .library import Library
from .tasks import check_output_path, project_context


def _mod(library: Library, mid: str):
    mod = next((mod for mod in library.iter_mods() if mod.mod_id == mid), None)
    if not mod:
        raise ValueError('Unknown mod')
    return mod


def _files(ctx, mod):
    if not ctx.project_id:
        return
    for row in writer._latest_outputs(ctx.conn, ctx.project_id):
        path = Path(row['abs_path'])
        mode = row['write_mode']
        check_output_path(ctx, path, mode)
        state = 'missing'
        data = None
        if path.exists():
            actual = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
            state = 'ok' if actual == row['file_hash'] else 'modified'
        else:
            data = writer.output_snapshot(row['file_hash'])
        yield dict(output_id=str(row['id']), path=str(path), mode=mode, state=state,
                   recoverable=data is not None, digest=row['file_hash']), data


def output_rows(ctx, mod) -> list[dict]:
    return [item for item, _ in _files(ctx, mod)]


def verify(library: Library, mid: str) -> dict:
    mod = _mod(library, mid)
    with project_context(library, mod, existing_only=True, output_only=True) as ctx:
        return dict(id=mid, files=output_rows(ctx, mod), write_mode=ctx.project['write_mode'],
                    build_mode=ctx.project.get('build_mode') or 'auto')


def restore_selected(library: Library, mid: str, selected: list[dict]) -> None:
    """Revalidate the displayed identities before restoring any selected output."""
    from .operations import _digest

    pending = []
    for row in selected:
        if not row['recoverable']:
            raise ValueError('Файл изменён или отсутствует проверенная копия')
        args = dict(action='restore', id=mid, output_id=row['output_id'])
        plan = restore(library, args, '')
        if plan['file'] != row:
            raise ValueError('Обновите список файлов')
        pending.append((args, _digest(plan)))
    for args, digest in pending:
        restore(library, args, digest)


def remove(library: Library, args: dict, expected: str) -> dict:
    """Keep the output identity and verified snapshot for a separate, exact restore."""
    from .chat_changes import _check, StalePlan

    if set(args) != {'action', 'id', 'output_id'}:
        raise ValueError('Select one output')
    mod = _mod(library, args['id'])
    with project_context(library, mod, commit=bool(expected), existing_only=True, output_only=True) as ctx:
        if expected:
            ctx.conn.execute('BEGIN IMMEDIATE')
        item = next((f for f, _ in _files(ctx, mod) if f['output_id'] == args['output_id']), None)
        if not item or item['state'] != 'ok':
            raise StalePlan('No matching unmodified output')
        path = Path(item['path'])
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest[:16] != item['digest']:
            raise StalePlan('Output changed')
        plan = dict(game=library.profile.id, source=library.source, target=library.target,
                    project_id=ctx.project_id, file=item, sha256=digest, **args,
                    consequence='Убрать один файл из игры. Сохранить его копию и переводы проекта.')
        if not expected:
            return plan
        _check(plan, expected)
        writer._archive_output(data)
        if writer.output_snapshot(item['digest']) != data:
            raise OSError('Cannot verify recovery snapshot')
        check_output_path(ctx, path, item['mode'])
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            retired = Path(tmp.name)
        try:
            os.replace(path, retired)
        except OSError:
            retired.unlink(missing_ok=True)
            raise
        if retired.is_symlink() or retired.read_bytes() != data:
            # Never overwrite concurrent edits. On a second collision retain both files.
            os.link(retired, path, follow_symlinks=False)
            retired.unlink()
            raise StalePlan('Output changed')
        retired.unlink()
        return dict(removed=item['output_id'], sha256=digest, recovery='restore')


def restore(library: Library, args: dict, expected: str) -> dict:
    from .chat_changes import _check, StalePlan

    if set(args) != {'action', 'id', 'output_id'}:
        raise ValueError('Invalid restore parameters')
    mod = _mod(library, args['id'])
    with project_context(library, mod, commit=bool(expected), existing_only=True, output_only=True) as ctx:
        if expected:
            ctx.conn.execute('BEGIN IMMEDIATE')
        for item, data in _files(ctx, mod):
            if item['output_id'] != args['output_id'] or data is None:
                continue
            plan = dict(game=library.profile.id, source=library.source, target=library.target,
                        project_id=ctx.project_id, file=item, sha256=hashlib.sha256(data).hexdigest(), **args)
            if not expected:
                return plan
            _check(plan, expected)
            path = Path(item['path'])
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                temp = Path(tmp.name)
            try:
                temp.write_bytes(data)
                if temp.read_bytes() != data or path.resolve() != path:
                    raise OSError('Recovery verification failed')
                # Atomic create without replacement, even if another writer races us.
                os.link(temp, path)
                if path.read_bytes() != data:
                    raise OSError('Recovery verification failed')
            finally:
                temp.unlink(missing_ok=True)
            return dict(restored=item['output_id'], sha256=plan['sha256'])
    raise StalePlan('No matching recoverable output')
