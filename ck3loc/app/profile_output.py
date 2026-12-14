"""Plan isolated profile output, without assuming CK3 paths or descriptors."""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
import hashlib
from pathlib import Path
import re
import sqlite3

from ck3loc.core import settings, writer
from ck3loc.core.locparser import BOM, LocFile
from ck3loc.core.profiles import profile
from ck3loc.core.scanner import semantic_hash
from ck3loc.core.status import WRITABLE
from ck3loc.core.tokens import validate_translation
from . import clausewitz_output as clausewitz
from .jomini_output import JSON_GAMES
from .library import Library, Snapshot


@dataclass
class OutputContext:
    conn: sqlite3.Connection
    scan: OutputSource
    project: dict
    project_id: int
    units: dict


@dataclass(frozen=True)
class OutputSource:
    mod_id: str
    mod_dir: Path
    snapshot: Snapshot
    library: Library

    @property
    def _stock_eu4(self) -> bool:
        return (self.snapshot.game == 'eu4' and
                {self.snapshot.source, self.snapshot.target} <= clausewitz.EU4_SLOTS)

    @property
    def _can_override(self) -> bool:
        if self.snapshot.game == 'eu4':
            return self._stock_eu4
        return self.snapshot.game in clausewitz.PATCH_GAMES

    @cached_property
    def _patch(self) -> clausewitz.Patch:
        game, source, target = self.snapshot.game, self.snapshot.source, self.snapshot.target
        if game not in clausewitz.PATCH_GAMES:
            raise ValueError('Отдельный патч для этой игры пока не поддерживается')
        if (source == target or {source, target} - clausewitz.languages(game)
                or not re.fullmatch('[0-9]+|local_[a-f0-9]{64}', self.mod_id)):
            raise ValueError('Проверьте мод и языки патча')
        cfg = settings.load()
        configured = (cfg.get('folders') or {}).get(game)
        extras = {Path(p).expanduser().resolve() for p in (cfg.get('extra_mod_folders') or {}).get(game, [])}
        roots = {p for p, kind in self.library.roots if kind == 'local'}
        # Additional scan directories are never implicit write destinations.
        roots = roots & {Path(configured).expanduser().resolve()} if configured else roots - extras
        if len(roots) != 1:
            raise ValueError('Укажите локальный каталог модов этой игры')
        folder, = roots
        if (not folder.is_dir() or folder.resolve() != folder or folder.is_relative_to(self.mod_dir)
                or folder.is_relative_to(self.library.cache)
                or any(folder.is_relative_to(p) for p, kind in self.library.roots if kind == 'workshop')):
            raise ValueError('Проверьте локальный каталог для патча')
        directory = folder / f'lexloom_{game}_{self.mod_id}_{source}_{target}'
        return clausewitz.Patch(directory, game, self.mod_id, source, target)

    def output_root(self, mode: str) -> Path:
        return self.mod_dir if mode == writer.IN_MOD else self._patch.root.parent

    def check_options(self, mode: str, build: str) -> str:
        """Resolve the same mode for every caller, before filtering any rows."""
        if mode not in (writer.IN_MOD, writer.PATCH_MOD) or build not in ('auto', 'full', 'delta'):
            raise ValueError('Неизвестный режим записи или сборки')
        if self.snapshot.game == 'eu4' and not self._stock_eu4 and (mode == writer.PATCH_MOD or build == 'full'):
            raise ValueError('EU4: для патча и полной сборки нужны штатные языки english, french, german, spanish')
        if build == 'full' and not self._can_override:
            raise ValueError('Для этой игры доступна только сборка изменений')
        if mode == writer.PATCH_MOD:
            self._patch.descriptor(self.mod_dir)
        if build == 'auto':
            return 'full' if self._can_override and not self.snapshot.target_keys else 'delta'
        return build

    def check_output_path(self, path: Path, mode: str) -> None:
        if not path.is_absolute() or path.resolve() != path or '..' in path.parts or path.is_symlink():
            raise ValueError('Недопустимый путь записи')
        if mode == writer.IN_MOD:
            self.check_path(path)
        elif mode == writer.PATCH_MOD:
            patch = self._patch
            if path in patch.metadata:
                return
            folders = clausewitz.output_folders(patch.game, patch.target)
            if not path.parent.is_relative_to(patch.root) or path.parent.relative_to(patch.root) not in folders:
                raise ValueError('Путь вне каталога патча')
        else:
            raise ValueError('Неизвестный режим записи')
        prefixes = ('zz_ck3loc_',)
        if self.snapshot.game in JSON_GAMES:
            prefixes += (f'00_ck3loc_{self.snapshot.game}_',)
        if not path.name.startswith(prefixes) or not path.name.endswith(f'_l_{self.snapshot.target}.yml'):
            raise ValueError('Проверьте имя файла локализации')

    def check_path(self, path: Path) -> None:
        roots = profile(self.snapshot.game).roots
        if (not path.is_absolute() or path.resolve() != path or '..' in path.parts
                or not any(path.is_relative_to(self.mod_dir / part) for part in roots)):
            raise ValueError('Путь вне каталогов локализации игры')

    def plan(self, conn, project, units) -> writer.WritePlan:
        snapshot = self.snapshot
        mode = project['write_mode']
        build = self.check_options(mode, project.get('build_mode') or 'auto')
        patch = self._patch if mode == writer.PATCH_MOD else None
        if not snapshot.complete:
            raise ValueError('Индекс локализации неполный. Обновите библиотеку.')
        source, target = snapshot.source, snapshot.target
        if source == target or not all(re.fullmatch('[a-z][a-z0-9_]*', lang) for lang in (source, target)):
            raise ValueError('Проверьте пару языков')
        plan = writer.WritePlan(mode, build)
        ambiguous = {row.key for row in snapshot.duplicates}
        grouped = {}
        for row in snapshot.rows:
            unit = dict(units.get(row.key, {}))
            text = unit.get('target_text')
            if not text or unit.get('status') not in WRITABLE:
                continue
            if row.key in ambiguous:
                plan.skipped_keys.append((row.key, 'Ключ повторяется в исходном или целевом языке'))
                continue
            override = row.key in snapshot.target_keys
            if override and (not self._can_override or (build == 'delta' and row.target == text)):
                plan.skipped_keys.append((row.key, 'Ключ уже задан автором'))
                continue
            if (unit.get('source_hash') != semantic_hash(row.text) or validate_translation(row.text, text)
                    or (snapshot.game in clausewitz.GAMES and not clausewitz.valid_codes(row.text, text))):
                raise ValueError('Проверьте источник и коды перевода для ' + row.key)
            if snapshot.game in ('eu4', 'eu5') and self._can_override:
                # Sources already in a replacement folder may target base game keys.
                override |= 'replace' in (part.casefold() for part in Path(row.file).parent.parts)
            grouped.setdefault((row.file, override), {})[row.key] = (row.text, text)

        for (relative, override), values in sorted(grouped.items()):
            path = self.mod_dir / relative
            self.check_path(path)
            loc = LocFile.load(path)
            if loc.header_lang != source:
                raise ValueError('Язык файла не совпадает с исходным')
            folders = Path(relative).parent.parts
            no_slot = snapshot.game == 'eu5' and source not in (p.casefold() for p in folders)
            if patch or override or self._stock_eu4 or no_slot:
                root = patch.root if patch else self.mod_dir
                base = next(Path(b) for b in profile(snapshot.game).roots if Path(relative).is_relative_to(b))
                subdir = clausewitz.folder(snapshot.game, target, base, override)
                suffix = hashlib.sha256(relative.encode()).hexdigest()[:12]
                prefix = '00' if snapshot.game in JSON_GAMES else 'zz'
                destination = root / subdir / f'{prefix}_ck3loc_{snapshot.game}_{self.mod_id}_{suffix}_l_{target}.yml'
            else:
                parts = [target if p.casefold() == source else p for p in folders]
                name = 'zz_ck3loc_' + writer._mirror_name(relative, source, target)
                destination = self.mod_dir.joinpath(*parts, name)
            eol = next((line.eol for line in loc.lines if line.eol), b'\r\n')
            content = [BOM + f'l_{target}:'.encode() + eol]
            keys = []
            seen = set()
            for entry in loc.entries():
                if entry.key not in values:
                    continue
                before, after = values[entry.key]
                if before != entry.value or entry.key in seen:
                    raise ValueError('Изменился исходный файл')
                if self._stock_eu4:
                    content.append(clausewitz.render_eu4(entry, after))
                else:
                    entry.set_value(after)
                    content.append(entry.render())
                keys.append(entry.key)
                seen.add(entry.key)
            if len(keys) != len(values):
                raise ValueError('Изменился состав исходного файла')
            data = b''.join(content)
            reread = LocFile.parse_bytes(data)
            if [(e.key, e.value) for e in reread.entries()] != [(k, values[k][1]) for k in keys]:
                raise ValueError('Не удалось проверить сохранение переводов')
            plan.files.append(writer.PlannedFile(destination, data, keys, 'replace' if override else 'new_lang'))

        if patch and plan.files:
            owned = {Path(r['abs_path']) for r in writer._latest_outputs(conn, project['id'])
                     if r['write_mode'] == writer.PATCH_MOD}
            if patch.root.exists() and not clausewitz.available(patch.root, owned):
                raise ValueError('В папке будущего патча найдены посторонние файлы')
            patch.add_metadata(self.mod_dir, plan)
        writer.prepare_write_plan(conn, project['id'], plan,
                                  check_path=lambda path: self.check_output_path(path, mode),
                                  check_retired=self.check_output_path)
        if patch and not plan.files:
            patch.retire_metadata(conn, project['id'], plan, self.check_output_path)
        for path in [f.abs_path for f in plan.files] + plan.delete_paths:
            temp = path.with_name(path.name + '.ck3loc-tmp')
            if temp.exists() or temp.is_symlink():
                raise ValueError('Временный файл уже существует. Проверьте каталог записи.')
        return plan
