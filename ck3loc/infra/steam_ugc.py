"""Single-operation, isolated Windows Steamworks adapter for CK3 Workshop."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import steam_ugc_native as native


def _binaries() -> Path | None:
    from ck3loc.core.vanilla import find_ck3_game_dir

    if sys.platform != 'win32' or sys.maxsize < 2**32:
        return None
    game = find_ck3_game_dir()
    return game.parent / 'binaries' if game else None


def available() -> bool:
    """Cheap build detection. The worker separately checks signature and live license."""
    directory = _binaries()
    if directory:
        for name in native.BUILDS:
            path = directory / name
            try:
                if path.is_file() and not path.is_symlink() and path.stat().st_size <= 2**20:
                    with path.open('rb') as stream:
                        if hashlib.file_digest(stream, 'sha256').hexdigest() == native.SHA256:
                            return True
            except OSError:
                continue
    return False


def _environment(tmp: str) -> dict:
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        'SYSTEMROOT', 'WINDIR', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA',
        'PROGRAMFILES', 'PROGRAMFILES(X86)', 'PROGRAMW6432', 'PROGRAMDATA'}}
    env.update(TEMP=tmp, TMP=tmp)
    return env


def worker_command(*, search: bool = False) -> list[str]:
    if getattr(sys, 'frozen', False) is True:
        return [sys.executable, '--steam-search' if search else '--steam-ugc']
    args = [sys.executable, '-I', str(Path(native.__file__).resolve())]
    return args + ['--search'] if search else args


def _worker(owner: str, app: str, item: str, proof=None, **change) -> dict:
    native.validate(owner, app, item, proof, **change)
    directory = _binaries()
    if not directory:
        raise OSError('Steamworks requires CK3 and 64-bit Windows')
    request = dict(directory=str(directory), owner=owner, app=app, item=item, proof=proof, **change)
    with TemporaryDirectory(prefix='lexloom-ugc-') as tmp:
        # A terminated worker must not leave staged image bytes in the user's temp root.
        env = _environment(tmp)
        # Valve's development AppID file belongs only to this short-lived worker.
        Path(tmp, 'steam_appid.txt').write_text(app, encoding='ascii')
        try:
            result = subprocess.run(
                worker_command(), cwd=tmp, env=env,
                input=json.dumps(request).encode(), timeout=90,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise OSError('Steamworks timeout. Verify the item before retrying') from None
    try:
        line, = [line for line in result.stdout.splitlines() if line.startswith(b'LEXLOOM:')]
        response = json.loads(line.removeprefix(b'LEXLOOM:'))
    except ValueError:
        response = None
    if not result.returncode and isinstance(response, dict) and response.get('ok') is True:
        data = response.get('data')
        if (isinstance(data, dict) and all(k in data for k in native.REVISION + native.GALLERY + ('statistics',))
                and (data['owner'], data['app'], data['item']) == (owner, app, item)):
            return data
    if isinstance(response, dict) and response.get('error') == 'mismatch':
        raise PermissionError('Steamworks identity, license, library or Workshop revision mismatch')
    raise OSError('Steamworks did not confirm the operation. Check the client and item')


def inspect(owner: str, app: str, item: str) -> dict:
    """Verify ownership. Gallery keys are SDK indices, never Community preview IDs."""
    return _worker(owner, app, item)


def _change(proof: dict, **change) -> None:
    keys = native.REVISION + (native.GALLERY if 'gallery' in change else ())
    selected = {key: proof[key] for key in keys}
    actual = _worker(selected['owner'], selected['app'], selected['item'], selected, **change)
    changed = 'children' if 'dependency' in change else next(iter(change))
    unchanged = tuple(k for k in native.REVISION if k not in ('updated', changed))
    if not native.same_revision(selected, actual, unchanged):
        raise OSError('Unexpected Workshop item change')


def set_tags(proof: dict, tags: list[str]) -> None:
    """Apply a confirmed tag replacement to an unchanged, owner-verified item."""
    _change(proof, tags=tags)


def set_visibility(proof: dict, visibility: int) -> None:
    _change(proof, visibility=visibility)


def dependency(proof: dict, child: str, enabled: bool) -> None:
    _change(proof, dependency=dict(child=child, enabled=enabled))


def put_gallery(proof: dict, path: Path, sha256: str, replace: str | None) -> None:
    """Replace one confirmed SDK index, or append when replace is None."""
    _change(proof, gallery=dict(path=str(path.absolute()), sha256=sha256, replace=replace))


def delete(proof: dict) -> None:
    selected = {k: proof[k] for k in native.REVISION + native.GALLERY}
    response = _worker(selected['owner'], selected['app'], selected['item'], selected, delete=True)
    if (response.get('deleted_item') != selected['item']
            or not native.same_revision(selected, response, native.REVISION + native.GALLERY)):
        raise OSError('Missing Steamworks deletion receipt')
