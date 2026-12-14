"""Checked layouts for local translation submods and ownership manifests."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re

from ck3loc.core import writer
from ck3loc.core.descriptor import Descriptor
from ck3loc.core.locparser import Line
from ck3loc.core.profiles import profile
from . import jomini_output as jomini

GAMES = frozenset({'hoi4', 'stellaris', 'eu4'})
EU4_SLOTS = frozenset({'english', 'french', 'german', 'spanish'})
PATCH_GAMES = GAMES.union(jomini.LANGUAGES)
LANGUAGES = frozenset('english french german spanish braz_por polish russian japanese simp_chinese korean'.split())
_CODES = re.compile(r'£[a-zA-Z0-9_.:-]+(?:\|\d+)?£?|@[A-Z0-9]{3}(?![a-zA-Z0-9_])|\\t|\[\[')
_COLORS = re.compile(r'§.')
_EU4_MARKERS = re.compile(r'@\[[^\]]+\]|¤|\\\\')


def valid_codes(source: str, target: str) -> bool:
    """Preserve each icon/flag and the ordered colour delimiters."""
    return (not re.search(r'§(?![!-~])', target)
            and _COLORS.findall(source) == _COLORS.findall(target)
            and sorted(_CODES.findall(source)) == sorted(_CODES.findall(target))
            and source.count('£') == target.count('£'))


def languages(game: str) -> frozenset[str]:
    if game == 'eu4':
        return EU4_SLOTS
    return jomini.LANGUAGES.get(game, LANGUAGES)


def render_eu4(entry: Line, target: str) -> bytes:
    """Validate stock font coverage, retaining UTF-8 bytes and the input line ending."""
    try:
        target.encode('cp1252')
    except UnicodeEncodeError as error:
        raise ValueError(f'EU4: символ вне штатного шрифта в {entry.key}') from error
    before = entry.value or ''
    if (not re.fullmatch(r'[A-Za-z0-9_.-]+', entry.key or '')
            or not re.fullmatch(r'(?:[^\x00-\x1f\\]|\\[n\\])*', target)
            or sorted(_EU4_MARKERS.findall(before)) != sorted(_EU4_MARKERS.findall(target))):
        raise ValueError(f'EU4: проверьте формат и коды в {entry.key}')
    tail = entry.text[entry.q2 + 1:]
    if tail.strip() and not tail.lstrip().startswith('#'):
        raise ValueError(f'EU4: неизвестный остаток строки {entry.key}')
    # EU4 uses one space on each side of the key field and literal inner quotes.
    return f' {entry.key}:{entry.number or ""} "{target}"{tail}'.encode('utf-8') + entry.eol


def folder(game: str, target: str, base: Path, override: bool = False) -> Path:
    if game == 'eu4':
        return base / 'replace' if override else base
    if not override:
        return base / target
    if game == 'imperator':
        return base / 'replace' / target
    if game == 'stellaris':
        return base / 'replace'
    return base / target / 'replace'


def output_folders(game: str, target: str) -> set[Path]:
    return {folder(game, target, Path(base), override)
            for base in profile(game).roots for override in (False, True)}


def available(root: Path, owned: set[Path]) -> bool:
    """Only our expected directories and registered files, without following links."""
    if not re.fullmatch(r'lexloom_[a-z0-9]+_(?:[0-9]+|local_[a-f0-9]{64})_[a-z0-9_]+', root.name):
        return False
    game = root.name.split('_')[1]
    if game not in PATCH_GAMES:
        return False
    target = next((lang for lang in languages(game) if root.name.endswith('_' + lang)), '')
    if not target or root.is_symlink() or root.is_junction():
        return False
    directories = {root / '.ck3loc'}
    for subdir in output_folders(game, target):
        directories.add(root / subdir)
        directories.update(root / parent for parent in subdir.parents if parent.parts)
    if game in jomini.JSON_GAMES:
        directories.add(root / '.metadata')
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as children:
            for entry in children:
                path = Path(entry.path)
                if entry.is_symlink() or entry.is_junction():
                    return False
                if path in directories and entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                elif path not in owned or not entry.is_file(follow_symlinks=False):
                    return False
    return True


@dataclass(frozen=True)
class Patch:
    root: Path
    game: str
    mod_id: str
    source: str
    target: str

    @property
    def metadata(self) -> tuple[Path, ...]:
        descriptor = self.root / profile(self.game).metadata
        index = self.root / '.ck3loc/manifest.json'
        if self.game in jomini.JSON_GAMES:
            return descriptor, index
        return descriptor, index, self.root.with_suffix('.mod')

    def descriptor(self, source_dir: Path) -> tuple[bytes, bytes | None]:
        if self.game in jomini.JSON_GAMES:
            return jomini.patch_metadata(self.game, source_dir, self.root, self.target), None
        path = source_dir / 'descriptor.mod'
        if path.resolve() != path or not path.is_file():
            raise ValueError('Не найден дескриптор исходного мода')
        name = Descriptor.load(source_dir).name
        if not name.strip() or not name.isprintable() or '\\' in name:
            raise ValueError('Проверьте название зависимости оригинального мода')
        name = name.replace('"', '\\"')
        launcher = self.root.as_posix()
        if self.game == 'hoi4' and self.root.parent.name == 'mod':
            launcher = 'mod/' + self.root.name
        if (not launcher.isprintable() or '"' in launcher or '\\' in launcher
                or (self.game == 'hoi4' and not launcher.isascii())):
            raise ValueError('Проверьте путь патча для лаунчера')
        # No supported_version claim and no parent Workshop identity. The
        # launcher-only path does not belong in the portable descriptor.
        inner = (f'name="[LexLoom {self.target}] {name}"\n'
                 f'dependencies={{\n\t"{name}"\n}}\n')
        return inner.encode(), (inner + f'path="{launcher}"\n').encode()

    def add_metadata(self, source_dir: Path, plan: writer.WritePlan) -> None:
        inner, outer = self.descriptor(source_dir)
        manifest = dict(game=self.game, mod_id=self.mod_id, source_lang=self.source, target_lang=self.target,
                        keys=sorted(k for f in plan.files for k in f.keys))
        descriptor, index, *launcher = self.metadata
        data = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
        plan.files.extend([writer.PlannedFile(descriptor, inner, [], 'descriptor'),
                           writer.PlannedFile(index, data, [], 'manifest')])
        if outer is not None:
            plan.files.append(writer.PlannedFile(launcher[0], outer, [], 'dot_mod'))

    def retire_metadata(self, conn, pid: int, plan: writer.WritePlan, check_path) -> None:
        """After undo of the last row, retire the patch descriptors with its YML."""
        for row in writer._latest_outputs(conn, pid):
            path = Path(row['abs_path'])
            if row['write_mode'] != writer.PATCH_MOD or path not in self.metadata:
                continue
            check_path(path, writer.PATCH_MOD)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else None
            if digest is not None and digest != row['file_hash']:
                raise ValueError('Изменились файлы патча. Проверьте проект.')
            plan.baselines[str(path)] = digest
            plan.delete_paths.append(path)
