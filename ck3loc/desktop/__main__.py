"""GUI bootstrap with startup diagnostics for windowed bundles."""
from __future__ import annotations

try:
    from ck3loc.desktop.app import main

    result = main()
except Exception as exc:
    from ck3loc.desktop.app import startup_failure

    startup_failure(exc)
    result = 1
raise SystemExit(result)
