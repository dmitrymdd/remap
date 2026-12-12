"""Хранилище пользовательских карт и профилей на диске (без Qt и без UI).

Структура: <root>/maps/*.json (карты нот), <root>/profiles/*.json (RemapProfile).
ID записи — имя файла без расширения; отображаемое имя — внутри данных.
Старые карты <root>/maps/*.txt (REAPER MIDINoteNames) читаются как legacy (имя карты = ID);
если есть .json с тем же ID, .txt скрыт. Запись — всегда .json; при перезаписи legacy .txt удаляется.
"""
from __future__ import annotations

import contextlib
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .core.fileio import atomic_write_bytes
from .core.notemap import NoteMap, map_from_json, map_to_json
from .core.notenames import ParseIssue, load_notenames
from .core.profile import RemapProfile

APP_DIR_NAME = "REMAP"
MAP_EXT = ".json"
LEGACY_MAP_EXT = ".txt"
PROFILE_EXT = ".json"
MAX_ID_LEN = 100

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# имена устройств Windows (и с расширением): цифры 1–9 и надстрочные ¹ ² ³, CONIN$ / CONOUT$ — как os.path.isreserved()
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
             *(f"{dev}{d}" for dev in ("COM", "LPT") for d in "123456789¹²³")}


def default_root() -> Path:
    """%APPDATA%\\REMAP на Windows, иначе ~/.remap."""
    appdata = os.environ.get("APPDATA")
    if sys.platform == "win32" and appdata:
        return Path(appdata) / APP_DIR_NAME
    return Path.home() / ".remap"


def sanitize_id(name: str) -> str:
    """Имя -> допустимое в Windows имя файла (без расширения)."""
    s = _INVALID_CHARS.sub("_", name).strip()
    s = s[:MAX_ID_LEN].rstrip(" .")  # Windows молча отрезает точки и пробелы в конце
    if not s:
        return "untitled"
    if s.split(".")[0].strip().upper() in _RESERVED:  # CON, nul.txt, "COM1 .x" и т.п.
        s = "_" + s
    return s


def id_taken(name: str, ids: Iterable[str], exclude_id: str | None = None) -> bool:
    """Запись с именем name заняла бы файл одной из ids (кроме exclude_id — переименуемой записи).
    Сравнение без учёта регистра: Windows не различает «Kit» и «kit»."""
    taken = {i.casefold() for i in ids} - {(exclude_id or "").casefold()}
    return sanitize_id(name).casefold() in taken


@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    path: Path


@dataclass(frozen=True)
class StorageIssue:
    path: Path
    message: str


class Storage:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root is not None else default_root()
        self.maps_dir = self.root / "maps"
        self.profiles_dir = self.root / "profiles"

    # --- карты нот (JSON; legacy .txt — только чтение) ---

    def list_maps(self) -> tuple[list[Entry], list[StorageIssue]]:
        entries, issues = [], []
        json_files = _files(self.maps_dir, MAP_EXT)
        json_ids = {p.stem.casefold() for p in json_files}  # Windows: «kit.txt» — та же карта, что «Kit.json»
        for path in json_files:
            try:
                m = map_from_json(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as e:  # MapFormatError и UnicodeDecodeError — тоже ValueError
                issues.append(StorageIssue(path, f"cannot read map: {e}"))
                continue
            entries.append(Entry(path.stem, m.name, path))
        for path in _files(self.maps_dir, LEGACY_MAP_EXT):
            if path.stem.casefold() in json_ids:
                continue
            try:
                m, _ = load_notenames(path)
            except (OSError, ValueError) as e:
                issues.append(StorageIssue(path, f"cannot read map: {e}"))
                continue
            entries.append(Entry(path.stem, m.name, path))
        entries.sort(key=lambda e: e.id.casefold())
        return entries, issues

    def load_map(self, map_id: str) -> tuple[NoteMap, list[ParseIssue]]:
        """JSON, если есть; иначе legacy .txt (с замечаниями парсера). Нет ни того, ни другого — FileNotFoundError."""
        path = self._path(self.maps_dir, map_id, MAP_EXT)
        if path.is_file():
            return map_from_json(path.read_text(encoding="utf-8-sig")), []
        legacy = self.legacy_map_file(map_id)
        if legacy is not None:
            return load_notenames(legacy)
        raise FileNotFoundError(f"map not found: {map_id}")

    def legacy_map_file(self, map_id: str) -> Path | None:
        """Старый .txt (REAPER MIDINoteNames), из которого читается карта map_id: он есть, а .json с тем же ID нет.
        Иначе None (карта в JSON или её нет)."""
        if self._path(self.maps_dir, map_id, MAP_EXT).is_file():
            return None
        legacy = self._path(self.maps_dir, map_id, LEGACY_MAP_EXT)
        return legacy if legacy.is_file() else None

    def save_map(self, m: NoteMap, map_id: str | None = None, overwrite: bool = False) -> str:
        map_id = sanitize_id(m.name) if map_id is None else _check_id(map_id)
        path = self.maps_dir / (map_id + MAP_EXT)
        legacy = self.maps_dir / (map_id + LEGACY_MAP_EXT)
        if legacy.exists() and not overwrite:
            raise FileExistsError(f"file already exists: {legacy}")
        _atomic_write(path, map_to_json(m).encode("utf-8"), overwrite)
        if legacy.is_file():  # карта перенесена в JSON — старый .txt больше не нужен
            # карта уже сохранена, а .txt скрыт за .json: не удалился (занят другой программой) — не ошибка
            with contextlib.suppress(OSError):
                legacy.unlink()
        return map_id

    def rename_map(self, map_id: str, m: NoteMap) -> str:
        """Карта m (с новым именем) вместо map_id; возвращает её ID (см. _rename)."""
        return self._rename(map_id, sanitize_id(m.name),
                            lambda i, ow: self.save_map(m, map_id=i, overwrite=ow), self.delete_map)

    def delete_map(self, map_id: str) -> None:
        """Удаляет карту (и .json, и legacy .txt с этим ID). Нет ни того, ни другого — FileNotFoundError.

        Сначала .txt: он перекрыт .json, и сбой на нём не теряет карту (на это опирается откат в _rename)."""
        paths = [self._path(self.maps_dir, map_id, ext) for ext in (LEGACY_MAP_EXT, MAP_EXT)]
        existing = [p for p in paths if p.is_file()]
        if not existing:
            raise FileNotFoundError(f"map not found: {map_id}")
        for p in existing:
            p.unlink()

    # --- профили ремапа (JSON) ---

    def list_profiles(self) -> tuple[list[Entry], list[StorageIssue]]:
        entries, issues = [], []
        for path in _files(self.profiles_dir, PROFILE_EXT):
            try:
                p = RemapProfile.from_json(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as e:  # ProfileFormatError и UnicodeDecodeError — тоже ValueError
                issues.append(StorageIssue(path, f"cannot read profile: {e}"))
                continue
            entries.append(Entry(path.stem, p.name, path))
        return entries, issues

    def seed_profiles(self, defaults: list[RemapProfile]) -> bool:
        """Первый запуск: папки профилей ещё нет — создать её и сохранить defaults как обычные профили.

        Папка уже есть (в т.ч. пустая, если пользователь удалил всё) — ничего не делать: удалённое
        не возвращается. True — профили засеяны."""
        if self.profiles_dir.exists():
            return False
        self.profiles_dir.mkdir(parents=True)
        for p in defaults:
            self.save_profile(p)
        return True

    def load_profile(self, profile_id: str) -> RemapProfile:
        path = self._path(self.profiles_dir, profile_id, PROFILE_EXT)
        return RemapProfile.from_json(path.read_text(encoding="utf-8-sig"))

    def save_profile(self, p: RemapProfile, profile_id: str | None = None, overwrite: bool = False) -> str:
        profile_id = sanitize_id(p.name) if profile_id is None else _check_id(profile_id)
        path = self.profiles_dir / (profile_id + PROFILE_EXT)
        _atomic_write(path, p.to_json().encode("utf-8"), overwrite)
        return profile_id

    def rename_profile(self, profile_id: str, p: RemapProfile) -> str:
        """Профиль p (с новым именем) вместо profile_id; возвращает его ID (см. _rename)."""
        return self._rename(profile_id, sanitize_id(p.name),
                            lambda i, ow: self.save_profile(p, profile_id=i, overwrite=ow), self.delete_profile)

    def delete_profile(self, profile_id: str) -> None:
        self._path(self.profiles_dir, profile_id, PROFILE_EXT).unlink()

    @staticmethod
    def _rename(old_id: str, new_id: str, save, delete) -> str:
        """Новый ID отличается от старого только регистром — тот же файл (Windows регистр не различает):
        перезапись на месте, ID прежний. Иначе — запись под новым ID (занят — FileExistsError, старый файл цел),
        затем удаление старого. Старый не удалился — новый убирается (откат) и ошибка идёт дальше: на диске
        остаётся прежняя запись, а не две."""
        if new_id.casefold() == old_id.casefold():
            save(old_id, True)
            return old_id
        save(new_id, False)
        try:
            delete(old_id)
        except BaseException:
            with contextlib.suppress(OSError):
                delete(new_id)
            raise
        return new_id

    @staticmethod
    def _path(folder: Path, entry_id: str, ext: str) -> Path:
        return folder / (_check_id(entry_id) + ext)


def _check_id(entry_id: str) -> str:
    """ID должен уже быть безопасным именем файла (в т.ч. без ../ и разделителей пути)."""
    if sanitize_id(entry_id) != entry_id:
        raise ValueError(f"invalid entry ID: {entry_id!r}")
    return entry_id


def _files(folder: Path, ext: str) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if p.suffix.lower() == ext and p.is_file()),
                  key=lambda p: p.name.casefold())


def _atomic_write(path: Path, data: bytes, overwrite: bool) -> None:
    """Запись через временный файл + os.replace: при сбое старый файл остаётся целым."""
    if path.exists() and not overwrite:
        raise FileExistsError(f"file already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, data)
