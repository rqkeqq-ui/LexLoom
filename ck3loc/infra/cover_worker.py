"""Render the same two Workshop formats as the desktop, without opening a window."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import sys


def main() -> int:
    from ck3loc.app.library import Mod
    from ck3loc.desktop.browser_assets import decode_cover
    from ck3loc.desktop.workshop_art import workshop_artwork

    data = json.load(sys.stdin)
    launcher = data['launcher']
    mod = Mod(data['game'], data['id'], Path(data['path']), '', data['source'],
              data['picture'], Path(launcher) if launcher else None)
    image, _ = decode_cover(mod, Path(data['cache']))
    art = workshop_artwork(image, data['target'])
    if not art:
        return 1
    json.dump([base64.b64encode(blob).decode('ascii') for blob in
               (art.files.png, art.files.thumbnail, art.files.gallery)], sys.stdout)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
