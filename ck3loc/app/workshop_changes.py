"""Refresh only Workshop items that Steam added, replaced or removed."""
from __future__ import annotations

import os
from typing import Callable

from ck3loc.core.steam import read_installed_items
from .library import Library, Mod
from .projects import ProjectView, project_view


def changes(library: Library, known: dict[str, Mod], previous: dict | None,
            cancelled: Callable[[], bool]) -> tuple[dict, list[tuple[Mod, ProjectView]], set[str]]:
    current = {}
    watched = set()
    for root, source in library.roots:
        if source != 'workshop':
            continue
        acf = root.parent.parent / f'appworkshop_{library.profile.app_id}.acf'
        entries = read_installed_items(acf)
        # An inaccessible Steam drive is not evidence of an uninstallation.
        with os.scandir(root) as items:
            for item in items:
                if item.name.isdecimal() and item.is_dir(follow_symlinks=False):
                    entry = entries.get(item.name)
                    current.setdefault(item.name, (item.path, item.stat().st_mtime_ns,
                                                   entry.manifest if entry else ''))
        watched.add(root)
    existing = {k for k,m in known.items() if m.source == 'workshop' and m.path.parent in watched}
    removed = existing - current.keys()
    # New folders can appear before Steam finishes writing their contents.
    # Require two identical observations. Keep excluded folders out of the scan.
    ready = set()
    observed = {}
    for mid, stamp in current.items():
        old, state = (previous or {}).get(mid, (None, ''))
        if mid in existing and (previous is None or (stamp == old and state == 'indexed')):
            observed[mid] = stamp, 'indexed'
        elif stamp == old and state == 'excluded':
            observed[mid] = stamp, 'excluded'
        elif stamp == old and state == 'pending':
            ready.add(mid)
            observed[mid] = stamp, 'excluded'
        else:
            observed[mid] = stamp, 'pending'
    added = []
    if ready:
        for mod in library.iter_mods():
            if cancelled():
                break
            if mod.source != 'workshop' or mod.mod_id not in ready:
                continue
            try:
                snapshot = library.read(mod.path, cancelled=cancelled)
                if snapshot.complete:
                    added.append((mod, project_view(mod.mod_id, snapshot)))
                    observed[mod.mod_id] = current[mod.mod_id], 'indexed'
                else:
                    observed[mod.mod_id] = current[mod.mod_id], 'pending'
            except (OSError, ValueError):
                observed[mod.mod_id] = current[mod.mod_id], 'pending'
    return observed, added, removed
