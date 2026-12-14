# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import copy_metadata

datas = [(str(ROOT / 'ck3loc/lang'), 'ck3loc/lang'), (str(ROOT / 'ck3loc/community_db_config.json'), 'ck3loc')]
datas.append((str(ROOT / 'ck3loc/desktop/qml'), 'ck3loc/desktop/qml'))
datas.append((str(ROOT / 'ck3loc/desktop/mark-outline.svg'), 'ck3loc/desktop'))
hiddenimports = []
datas.append((str(ROOT / 'ck3loc/desktop/rqke-weave.svg'), 'ck3loc/desktop'))
hiddenimports.append('PySide6.QtSvg')
datas += copy_metadata('keyring')
datas += copy_metadata('PyJWT')
datas += copy_metadata('cryptography')
datas += copy_metadata('filelock')
hiddenimports += collect_submodules('keyring.backends')
# Бесплатные веб-переводчики (translators) импортируются лениво, при первом переводе.
hiddenimports += ['translators'] + collect_submodules('exejs')
datas += copy_metadata('translators')


a = Analysis(
    [str(ROOT / 'ck3loc/desktop/__main__.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tests', 'tools', 'pytest', 'unittest', 'doctest', 'tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CK3LocalizationManager',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(ROOT / '.github/rqke.ico') if sys.platform == 'win32' else None,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CK3LocalizationManager',
)


import sys
if sys.platform == 'darwin':
    app = BUNDLE(coll, name='CK3LocalizationManager.app',
                 bundle_identifier='io.github.rqkeqq-ui.ck3translate',
                 info_plist={'NSHighResolutionCapable': True})
