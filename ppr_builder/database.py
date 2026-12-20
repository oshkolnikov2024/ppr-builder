"""База нормативных документов и её проверка при загрузке.

База лежит в папке data в виде JSON:
- normatives.json — документы: обозначение, наименование, статус, источник проверки;
- works.json — виды работ: какие документы и требования относятся к каждому виду;
- factors.json — особые условия (краны, работы на высоте и т. п.);
- structure.json — состав ППР и общие тексты.
Программа ничего здесь не дополняет и не выдумывает: если файл повреждён
или ссылается на несуществующий документ, база не загружается.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
STATUSES = ("действует", "действует с изменениями", "носит рекомендательный характер")
GROUPS = (
    "Федеральные законы",
    "Постановления Правительства",
    "Приказы и правила",
    "Своды правил",
    "Государственные стандарты",
    "Рекомендации",
)
REQUIREMENT_LISTS = ("technology", "quality", "safety", "requirements", "general_safety")


class DatabaseError(Exception):
    """База повреждена или неполна — показывается пользователю вместо старта."""


@dataclass(frozen=True)
class Database:
    normatives: dict[str, dict]
    works: dict[str, dict]
    factors: dict[str, dict]
    structure: dict

    @property
    def work_types(self) -> dict[str, str]:
        return {key: work["name"] for key, work in self.works.items()}

    @property
    def special_factors(self) -> dict[str, str]:
        return {key: factor["name"] for key, factor in self.factors.items()}

    def normative(self, key: str) -> dict:
        return self.normatives[key]

    def sorted(self, keys) -> list[dict]:
        """Документы по группам, внутри группы — по обозначению."""
        return sorted(
            (self.normatives[key] for key in keys),
            key=lambda doc: (GROUPS.index(doc["group"]), _natural_key(doc["number"])),
        )


def _natural_key(text: str) -> list:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", text)]


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DatabaseError(f"Не найден файл базы: {path.name}") from None
    except OSError:
        raise DatabaseError(f"Файл {path.name} не удаётся прочитать.") from None
    except json.JSONDecodeError as error:
        raise DatabaseError(f"Файл {path.name} повреждён (ошибка JSON, строка {error.lineno}).") from None


def _indexed(items, label: str, file: str) -> dict[str, dict]:
    if not isinstance(items, list) or not items:
        raise DatabaseError(f"Файл {file}: нет ни одной записи «{label}».")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise DatabaseError(f"Файл {file}: запись «{label}» должна быть объектом.")
        key = item.get("id")
        if not key:
            raise DatabaseError(f"Файл {file}: у записи «{label}» нет id.")
        if key in result:
            raise DatabaseError(f"Файл {file}: повторяющийся id «{key}».")
        result[key] = item
    return result


def _check_requirements(block: dict, normatives: dict[str, dict], where: str) -> None:
    for name, docs in block.items():
        if name not in REQUIREMENT_LISTS:
            continue
        for requirement in docs:
            if not requirement.get("text", "").strip():
                raise DatabaseError(f"{where}: пустой текст требования в «{name}».")
            for ref in requirement.get("refs", []):
                if ref not in normatives:
                    raise DatabaseError(f"{where}: ссылка на неизвестный документ «{ref}».")


def _validate(normatives: dict, works: dict, factors: dict, structure: dict) -> None:
    numbers = set()
    for key, doc in normatives.items():
        for field_name in ("number", "title", "status", "group", "source", "verified"):
            if not str(doc.get(field_name, "")).strip():
                raise DatabaseError(f"normatives.json («{key}»): не заполнено поле «{field_name}».")
        if doc["status"] not in STATUSES:
            raise DatabaseError(f"normatives.json («{key}»): неизвестный статус «{doc['status']}».")
        if doc["group"] not in GROUPS:
            raise DatabaseError(f"normatives.json («{key}»): неизвестная группа «{doc['group']}».")
        if doc["number"] in numbers:
            raise DatabaseError(f"normatives.json: повторяется обозначение «{doc['number']}».")
        numbers.add(doc["number"])
        if not isinstance(doc.get("applies_to"), list):
            raise DatabaseError(f"normatives.json («{key}»): applies_to должен быть списком.")

    for key, work in works.items():
        for ref in work.get("normatives", []):
            if ref not in normatives:
                raise DatabaseError(f"works.json («{key}»): ссылка на неизвестный документ «{ref}».")
        if not work.get("normatives"):
            raise DatabaseError(f"works.json («{key}»): не указан ни один нормативный документ.")
        _check_requirements(work, normatives, f"works.json («{key}»)")
    for key, factor in factors.items():
        for ref in factor.get("normatives", []):
            if ref not in normatives:
                raise DatabaseError(f"factors.json («{key}»): ссылка на неизвестный документ «{ref}».")
        _check_requirements(factor, normatives, f"factors.json («{key}»)")
    for ref in structure.get("basis", []):
        if ref not in normatives:
            raise DatabaseError(f"structure.json: в «basis» неизвестный документ «{ref}».")
    _check_requirements(structure, normatives, "structure.json")
    for name in ("general_safety", "genplan_items", "temp_networks_items", "developer_tasks"):
        if not structure.get(name):
            raise DatabaseError(f"structure.json: не заполнен список «{name}».")


def load(data_dir: str | Path | None = None) -> Database:
    """Загружает базу и проверяет её целостность. При ошибке бросает DatabaseError."""

    folder = Path(data_dir) if data_dir else DATA_DIR
    normatives = _indexed(_read_json(folder / "normatives.json").get("normatives"), "document", "normatives.json")
    works = _indexed(_read_json(folder / "works.json").get("works"), "work", "works.json")
    factors = _indexed(_read_json(folder / "factors.json").get("factors"), "factor", "factors.json")
    structure = _read_json(folder / "structure.json")
    if not isinstance(structure, dict):
        raise DatabaseError("Файл structure.json должен содержать объект.")
    _validate(normatives, works, factors, structure)
    return Database(normatives, works, factors, structure)
