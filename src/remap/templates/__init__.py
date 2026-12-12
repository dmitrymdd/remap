"""Встроенные шаблоны карт (только чтение): данные пакета templates/maps/*.json.

Генерируются скриптом tools/build_map_templates.py из samples/maps/*.txt.
"""
from __future__ import annotations

import logging
from importlib.resources import files

from ..core.notemap import NoteMap, map_from_json

_MAPS = files(__name__) / "maps"
log = logging.getLogger(__name__)


def list_map_templates() -> list[tuple[str, NoteMap]]:
    """(ID шаблона = имя файла без .json, карта), по алфавиту.

    Неполная распаковка программы (нет папки шаблонов) или битый файл шаблона не должны мешать запуску: такие
    шаблоны пропускаются (с записью в журнал), остальное работает."""
    try:
        names = [f.name for f in _MAPS.iterdir()]
    except OSError as e:
        log.warning("built-in map templates are missing: %s", e)
        return []
    out = []
    for i in sorted((n[:-5] for n in names if n.endswith(".json")), key=str.casefold):
        try:
            out.append((i, load_map_template(i)))
        except (OSError, ValueError, KeyError) as e:
            log.warning("built-in map template %r is unreadable: %s", i, e)
    return out


def load_map_template(template_id: str) -> NoteMap:
    f = _MAPS / (template_id + ".json")
    if "/" in template_id or "\\" in template_id or not f.is_file():
        raise KeyError(f"no built-in map template {template_id!r}")
    return map_from_json(f.read_text(encoding="utf-8"))
