"""Install the Valve bootstrap for the current Windows user, outside the project."""
from __future__ import annotations

import hashlib
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import sleep
import urllib.request
from zipfile import BadZipFile, ZipFile

URL = 'https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip'
BOOTSTRAP_HASH = 'fc103a323d70caaac475ae1cfcacfd8eec4c6b1e130005c4793f2013b4b019f8'
LIMIT = 8 * 1024 * 1024


def directory() -> Path:
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.local/share')))/'LexLoom'/'SteamCMD'


def download() -> bytes:
    with urllib.request.urlopen(URL, timeout=30) as response:
        if not response.url.startswith('https://'):
            raise ValueError('Нужен защищённый источник SteamCMD')
        data = response.read(LIMIT+1)
        if len(data) > LIMIT:
            raise ValueError('Превышен размер загрузки SteamCMD')
        return data


def verify(exe: Path) -> None:
    if os.name != 'nt' or not exe.is_absolute() or exe.name.lower() != 'steamcmd.exe' or not exe.is_file():
        raise ValueError('Укажите steamcmd.exe для Windows')
    shell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    check = r"""
$ErrorActionPreference = 'Stop'
$s = Get-AuthenticodeSignature -LiteralPath $env:LEXLOOM_CHECK_FILE
if ($s.Status -ne 'Valid') { exit 1 }
$s.SignerCertificate.GetNameInfo('SimpleName', $false)
"""
    env = {k:v for k,v in os.environ.items() if k.upper() != 'PSMODULEPATH'}
    result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', check],
                            env=dict(env, LEXLOOM_CHECK_FILE=str(exe)),
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW, timeout=30)
    if result.returncode or result.stdout.strip() not in (b'Valve',b'Valve Corp.',b'Valve Corp',b'Valve Corporation'):
        raise ValueError('Не удалось подтвердить подпись Valve для SteamCMD')


def install(folder: Path) -> Path:
    exe = folder/'steamcmd.exe'
    if exe.exists():
        verify(exe)
        return exe
    try:
        with ZipFile(BytesIO(download())) as archive:
            entry = archive.getinfo('steamcmd.exe')
            if entry.file_size > LIMIT:
                raise ValueError('Неожиданный размер SteamCMD')
            data = archive.read(entry)
    except (BadZipFile, KeyError) as exc:
        raise ValueError('Повреждена загрузка SteamCMD') from exc
    if hashlib.sha256(data).hexdigest() != BOOTSTRAP_HASH:
        raise ValueError('Установщик SteamCMD изменился. Выберите подписанную копию Valve вручную.')
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        staged = Path(temp)/exe.name
        staged.write_bytes(data)
        verify(staged)
        # Windows rename fails if another instance won the installation race.
        staged.rename(exe)
    return exe


def initialize(exe: Path) -> None:
    """The bootstrap replaces itself, exits with 7 and starts the updated executable."""
    for attempt in range(3):
        verify(exe)
        result = subprocess.run([str(exe),'+quit'],cwd=exe.parent,stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=180)
        if result.returncode == 0:
            verify(exe)
            return
        if result.returncode != 7:
            break
        sleep(3)
    raise ValueError('SteamCMD не завершил обновление. Проверьте сеть и повторите установку.')
