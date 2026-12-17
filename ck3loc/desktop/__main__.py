"""GUI bootstrap with startup diagnostics for windowed bundles."""
from __future__ import annotations

import sys


def _run_worker() -> int:
    if sys.platform == "win32":
        # The windowed bootloader leaves Python streams unset even with redirected pipes.
        import ctypes
        import msvcrt
        import os
        from ctypes import wintypes

        get_handle = ctypes.WinDLL("kernel32").GetStdHandle
        get_handle.argtypes = [wintypes.DWORD]
        get_handle.restype = wintypes.HANDLE
        for name, number, mode, flags in (
            ("stdin", -10, "r", os.O_RDONLY),
            ("stdout", -11, "w", os.O_WRONLY),
            ("stderr", -12, "w", os.O_WRONLY),
        ):
            if getattr(sys, name) is None:
                handle = get_handle(number)
                if handle in (None, ctypes.c_void_p(-1).value):
                    if name != "stderr":
                        return 2
                    stream = open(os.devnull, mode, encoding="utf-8")
                else:
                    fd = msvcrt.open_osfhandle(handle, flags | os.O_BINARY)
                    stream = open(fd, mode, encoding="utf-8", buffering=1)
                setattr(sys, name, stream)

    if sys.argv[1] == "--translation-worker":
        from ck3loc.cli.translation_worker import main as worker_main
        del sys.argv[1]
        worker_main()
        return 0
    if sys.argv[1] in ("--steam-search", "--steam-ugc"):
        from ck3loc.infra import steam_ugc_native
        if sys.argv[1] == "--steam-search":
            steam_ugc_native._search_main()
        else:
            steam_ugc_native._main()
        return 0
    from ck3loc.cli.main import main

    return main()


if getattr(sys, "frozen", False) and sys.argv[1:2] in (["mcp"], ["--translation-worker"], ["--steam-search"], ["--steam-ugc"]):
    raise SystemExit(_run_worker())

try:
    from ck3loc.desktop.app import main

    result = main()
except Exception as exc:
    from ck3loc.desktop.app import startup_failure

    startup_failure(exc)
    result = 1
raise SystemExit(result)
