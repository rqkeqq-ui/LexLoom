"""Static CK3 file coverage. A key on disk is not proof of runtime resolution."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re

from .locparser import LocFile


def missing_keys(log: Path) -> set[str]:
    """CK3 reports missing script keys and GUI identifiers separately."""
    keys = set()
    with log.open(encoding='utf-8-sig', errors='replace') as lines:
        for line in lines:
            if 'Key is missing localization: ' in line:
                keys.add(line.partition('Key is missing localization: ')[2].strip())
            elif 'Unlocalized text ' in line:
                match = re.search(r"Unlocalized text '([\w.-]+)' at gui/", line)
                if match:
                    keys.add(match[1])
            elif 'Unrecognized loc key ' in line or 'Missing loc ' in line:
                match = re.search(r'(?:Unrecognized loc key ([\w.-]+)\. |Missing loc ([\w.-]+):)', line)
                if match:
                    keys.add(match[1] or match[2])
    return keys


def engine_conflicts(log: Path) -> list[tuple[str, str]]:
    """Definitions colliding inside the engine cannot be checked by presence alone."""
    with log.open(encoding='utf-8-sig', errors='replace') as lines:
        return sorted({(m[1], m[2]) for line in lines if 'hash collision' in line
                       if (m := re.search(r"Key '([^']+)' and '([^']+)' have the same hash", line))})


def cultural_keys(text: str) -> set[str]:
    """Collect name-list references, ignoring comments and quoted display text."""
    text = re.sub(r'"(?:\\.|[^"\\])*"|#[^\n]*', ' ', text)
    return set(re.findall(r'\bname_list_[\w.-]+\s*=\s*(cn_[\w.-]+)', text))


@dataclass
class Coverage:
    available: set[str] = field(default_factory=set)
    locations: dict[str, list[tuple[Path, Path]]] = field(default_factory=dict)
    blank: set[str] = field(default_factory=set)
    empty_sources: set[str] = field(default_factory=set)
    source_locations: dict[str, list[tuple[Path, Path]]] = field(default_factory=dict)
    duplicates: set[str] = field(default_factory=set)
    references: dict[Path, set[str]] = field(default_factory=dict)
    shadowed: list[Path] = field(default_factory=list)
    unreadable: list[Path] = field(default_factory=list)

    def report(self, logged: set[str]) -> dict:
        missing = set().union(*self.references.values()) - self.available
        return dict(check='static', missing_cultural=len(missing),
                    logged=len(logged), logged_still_absent=len(logged-self.available),
                    blank_only=len(self.blank-self.available), duplicates=len(self.duplicates),
                    shadowed_files=len(self.shadowed), unreadable_files=len(self.unreadable),
                    examples=sorted(missing | (logged-self.available))[:20])


def scan_files(roots: list[Path], language: str, *, track=frozenset(), source='', cancelled=None) -> Coverage:
    """Roots must be in load order, including the base game first.

    Apply relative path masking before inspecting content. Do not select a
    winner for duplicate keys across separate files: report that ambiguity.
    """
    result = Coverage()
    files: dict[str, Path] = {}
    owners = {}
    for root in roots:
        if cancelled and cancelled():
            raise InterruptedError
        if not root.is_dir():
            result.unreadable.append(root)
            continue
        descriptor = root / 'descriptor.mod'
        if descriptor.is_file():
            text = descriptor.read_text(encoding='utf-8-sig', errors='replace')
            for entry in re.findall(r'(?m)^\s*replace_path\s*=\s*"([^"]+)"', text):
                prefix = entry.replace('\\', '/').casefold().strip('/') + '/'
                for old in list(files):
                    if old.startswith(prefix):
                        result.shadowed.append(files.pop(old))
        for folder, pattern in [('localization', '*.yml'), ('common/landed_titles', '*.txt')]:
            for path in (root / folder).rglob(pattern):
                key = path.relative_to(root).as_posix().casefold()
                if key in files:
                    result.shadowed.append(files[key])
                files[key] = path
                owners[path] = root

    nonempty_sources = set()
    for key, path in files.items():
        if cancelled and cancelled():
            raise InterruptedError
        try:
            if key.startswith('common/'):
                refs = cultural_keys(path.read_text(encoding='utf-8-sig', errors='replace'))
                if refs:
                    result.references[path] = refs
                continue
            with path.open('rb') as stream:
                header = stream.read(4096)
                if ('l_' + language + ':').encode() not in header:
                    if not (source and track and ('l_' + source + ':').encode() in header):
                        continue
            loc = LocFile.load(path)
            if loc.header_lang != language:
                if source and loc.header_lang == source:
                    for line in loc.entries():
                        if line.key not in track:
                            continue
                        if not line.decode_ok or (line.value or '').strip():
                            nonempty_sources.add(line.key)
                        else:
                            result.empty_sources.add(line.key)
                            result.source_locations.setdefault(line.key, []).append((owners[path], path))
                continue
            for line in loc.entries():
                if not line.decode_ok:
                    result.unreadable.append(path)
                    break
                if line.key in track:
                    result.locations.setdefault(line.key, []).append((owners[path], path))
                if not (line.value or '').strip():
                    result.blank.add(line.key)
                elif line.key in result.available:
                    result.duplicates.add(line.key)
                else:
                    result.available.add(line.key)
        except (OSError, UnicodeError):
            result.unreadable.append(path)
    result.empty_sources.difference_update(nonempty_sources)
    return result


def gap_values(rows, available: set[str]) -> dict[str, str]:
    """Recover missing expressions or already validated translations in load order.

    Never synthesize prose from an untranslated source. Keep intentionally
    empty labels and reject conflicting candidates rather than guessing.
    """
    from .status import technical
    from .tokens import validate_translation
    from .writer import game_value

    candidates: dict[str, set[str]] = {}
    for key, source, target in rows:
        if key in available or not source.strip():
            continue
        value = target if target and target.strip() else source if technical(source) else ''
        if value and not validate_translation(source, value):
            candidates.setdefault(key, set()).add(game_value(value))
    return {k: next(iter(v)) for k, v in candidates.items() if len(v) == 1}


def supplement(language: str, values: dict[str, str], occupied: set[str]) -> bytes:
    """Prepare a separate, additive file with a lossless parser readback."""
    from .locparser import build_new_file
    if not values or occupied.intersection(values):
        raise ValueError('Empty supplement or existing keys')
    for key, value in values.items():
        if not re.fullmatch(r'[\w.-]+', key) or not value.strip() or any(
                char in value for char in ('\x00', '\r', '\n')):
            raise ValueError(f'Unsafe localization entry {key!r}')
    data = build_new_file(language, sorted(values.items()))
    parsed = LocFile.parse_bytes(data)
    if parsed.header_lang != language or {r.key: r.value for r in parsed.entries()} != values:
        raise ValueError('Localization round trip failed')
    return data


def preview_name_conflicts(script: bytes, definitions: dict[str, str],
                           conflicts: list[tuple[str, str]], occupied: set[str]
                           ) -> tuple[bytes, dict[str, str]]:
    """Plan a reversible rename of cultural references, without editing files.

    Rename one generated key per pair, never vanilla or third-party keys.
    Reject uncovered references and preserve comments, BOM and EOL bytes.
    """
    import hashlib

    names = cultural_keys(script.decode('utf-8-sig'))
    owned = definitions.keys() & names
    aliases = {}
    taken = occupied | names | definitions.keys()
    for pair in conflicts:
        if aliases.keys() & set(pair):
            continue
        options = sorted(owned.intersection(pair))
        if not options:
            continue
        source = options[0]
        alias = 'cn_lexloom_' + hashlib.sha256(source.encode()).hexdigest()[:16]
        if alias in taken:
            raise ValueError('Replacement name already in use')
        aliases[source] = alias
        taken.add(alias)
    pattern = re.compile(rb'"(?:\\.|[^"\\])*"|#[^\r\n]*|(\bname_list_[\w.-]+[ \t]*=[ \t]*)(cn_[\w.-]+)')

    def replace(match: re.Match[bytes]) -> bytes:
        if not match[1]:
            return match[0]
        key = match[2].decode('ascii')
        return match[1] + aliases.get(key, key).encode('ascii')

    updated = pattern.sub(replace, script)
    expected = names - aliases.keys() | set(aliases.values())
    if cultural_keys(updated.decode('utf-8-sig')) != expected:
        raise ValueError('Not all references can be safely remapped')
    return updated, aliases
