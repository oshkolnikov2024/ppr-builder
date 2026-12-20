"""Опросный лист для разработки ППР.

Поля в этом модуле — то, что заказчик и производитель работ должны
предоставить разработчику ППР до начала работы. Здесь же описано, какие
сведения обязательны, а какие переносятся в ППР пометкой «не предоставлено».
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, fields
from datetime import datetime
from pathlib import Path

DATE_FORMAT = "%d.%m.%Y"
MONTHS = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)
OBJECT_STATES = (
    "Новое строительство",
    "Действующий объект (реконструкция, ремонт, эксплуатируемый объект)",
)

TAB_COMMON, TAB_A, TAB_B, TAB_C = "common", "A", "B", "C"
TAB_TITLES = {
    TAB_COMMON: "Стороны и договор",
    TAB_A: "А. Документальные",
    TAB_B: "Б. Организационные",
    TAB_C: "В. Фактические условия",
}


@dataclass(frozen=True)
class FieldSpec:
    """Одно поле опросного листа."""

    name: str
    label: str
    tab: str
    item: int = 0  # номер пункта опросного листа; 0 — реквизиты и оформление
    required: bool = False
    kind: str = "text"  # text | memo | date | choice
    choices: tuple[str, ...] = ()
    hint: str = ""
    question: int = 0  # номер дополнительного вопроса, если поле отвечает на него


@dataclass(frozen=True)
class ColumnSpec:
    """Столбец ведомости (таблицы) опросного листа."""

    name: str
    label: str
    required: bool = True
    kind: str = "text"  # text | number | integer | work_type
    width: int = 1  # относительная ширина столбца


@dataclass(frozen=True)
class TableSpec:
    name: str
    label: str
    tab: str
    item: int
    required: bool
    columns: tuple[ColumnSpec, ...]
    hint: str = ""


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("customer", "Заказчик (застройщик, технический заказчик)", TAB_COMMON, required=True),
    FieldSpec("general_contractor", "Генподрядная организация", TAB_COMMON, hint="Если генподрядчика нет — напишите «нет»."),
    FieldSpec("contractor", "Производитель работ (подрядная организация)", TAB_COMMON, required=True),
    FieldSpec("ppr_author_org", "Разработчик ППР (организация)", TAB_COMMON, required=True),
    FieldSpec("contract_number", "Номер договора", TAB_COMMON),
    FieldSpec("contract_date", "Дата договора", TAB_COMMON, kind="date", hint="дд.мм.гггг"),
    FieldSpec("ppr_code", "Шифр ППР", TAB_COMMON),

    FieldSpec("object_name", "Наименование объекта", TAB_A, item=1, required=True),
    FieldSpec(
        "work_boundaries",
        "Границы работ: какие работы выполнить, на каком участке, в каких границах",
        TAB_A, item=1, required=True, kind="memo",
    ),
    FieldSpec("address", "Место производства работ: адрес объекта", TAB_A, item=2, required=True),
    FieldSpec(
        "location_details",
        "Участок, пикетаж, координаты, привязка к существующим сооружениям",
        TAB_A, item=2, kind="memo",
    ),
    FieldSpec(
        "customer_technology",
        "Технология выполнения работ, определённая заказчиком",
        TAB_A, item=5, kind="memo",
        hint="Если технология заказчиком не определена — напишите «не определена».",
    ),

    FieldSpec("work_start", "Дата начала работ", TAB_B, item=6, required=True, kind="date", hint="дд.мм.гггг"),
    FieldSpec("work_end", "Дата окончания работ", TAB_B, item=6, required=True, kind="date", hint="дд.мм.гггг"),
    FieldSpec("deadline_notes", "Промежуточные сроки и ограничения по времени", TAB_B, item=6, kind="memo"),

    FieldSpec("developed_by_position", "ППР разработал: должность", TAB_B, required=True),
    FieldSpec("developed_by_name", "ППР разработал: ФИО", TAB_B, required=True, hint="Например: Иванов И. И."),
    FieldSpec("approved_by_position", "ППР утвердил: должность", TAB_B, required=True),
    FieldSpec("approved_by_name", "ППР утвердил: ФИО", TAB_B, required=True),

    FieldSpec("object_state", "Объект", TAB_C, item=12, required=True, kind="choice", choices=OBJECT_STATES),
    FieldSpec("existing_utilities", "Действующие коммуникации и сети на участке", TAB_C, item=12, kind="memo"),
    FieldSpec(
        "site_limitations",
        "Ограничения на площадке: доступ, действующее оборудование, остановки, пересечения",
        TAB_C, item=12, question=3, kind="memo",
    ),
    FieldSpec(
        "admission_conditions",
        "Условия допуска на объект: пропуска, инструктажи, медосмотры, обучение, допуски, наряды-допуски",
        TAB_C, item=13, kind="memo",
    ),
    FieldSpec(
        "simultaneous_works",
        "Одновременные работы: точки пересечения и взаимодействия бригад",
        TAB_C, item=14, question=4, kind="memo",
        hint="Если одновременных работ нет — напишите «нет».",
    ),
    FieldSpec(
        "special_requirements",
        "Особые требования заказчика: организация работ, качество, безопасность, уборка и восстановление территории",
        TAB_C, item=15, kind="memo",
    ),
    FieldSpec(
        "complex_operations",
        "Другие нестандартные или сложные операции",
        TAB_C, question=5, kind="memo",
        hint="Если сложных операций нет — напишите «нет».",
    ),
)

TABLES: tuple[TableSpec, ...] = (
    TableSpec("volumes", "Ведомость объёмов работ", TAB_A, item=3, required=True, columns=(
        ColumnSpec("name", "Наименование работ", width=3),
        ColumnSpec("unit", "Ед. изм.", width=1),
        ColumnSpec("quantity", "Количество", kind="number", width=1),
    )),
    TableSpec("design_docs", "Рабочая документация: чертежи, схемы, спецификации", TAB_A, item=4, required=True, columns=(
        ColumnSpec("code", "Шифр", width=1),
        ColumnSpec("title", "Наименование документа", width=3),
    )),
    TableSpec("sequence", "Последовательность выполнения работ: этапы и операции от начала до завершения", TAB_B, item=7, required=True, columns=(
        ColumnSpec("name", "Этап, операция", width=3),
        ColumnSpec("work_type", "Вид работ", required=False, kind="work_type", width=2),
    )),
    TableSpec("personnel", "Персонал: количество работников, специальности, квалификация", TAB_B, item=8, required=True, columns=(
        ColumnSpec("profession", "Профессия, должность", width=2),
        ColumnSpec("count", "Кол-во чел.", kind="integer", width=1),
        ColumnSpec("qualification", "Квалификация, разряд", required=False, width=2),
    )),
    TableSpec("responsible", "Ответственные лица", TAB_B, item=9, required=True, columns=(
        ColumnSpec("role", "Ответственность", width=2),
        ColumnSpec("position", "Должность", width=2),
        ColumnSpec("name", "ФИО", width=2),
        ColumnSpec("phone", "Телефон", required=False, width=1),
    )),
    TableSpec("machinery", "Строительная техника: машины, механизмы, оборудование, инструмент", TAB_B, item=10, required=True, columns=(
        ColumnSpec("name", "Наименование", width=2),
        ColumnSpec("model", "Марка, модель", required=False, width=2),
        ColumnSpec("count", "Кол-во", kind="integer", width=1),
    )),
    TableSpec("materials", "Материалы и оборудование: кто поставляет и в какой срок", TAB_B, item=11, required=True, columns=(
        ColumnSpec("name", "Наименование", width=2),
        ColumnSpec("supplier", "Кто поставляет (заказчик или подрядчик)", width=2),
        ColumnSpec("delivery", "Срок поставки", width=2),
    )),
    TableSpec("other_organizations", "Другие организации на площадке и смежные работы", TAB_C, item=14, required=False, columns=(
        ColumnSpec("organization", "Организация, подрядчик", width=2),
        ColumnSpec("works", "Смежные (параллельные) работы", width=3),
        ColumnSpec("coordinator", "Кто координирует", required=False, width=2),
    )),
)

FIELD_SPECS = {spec.name: spec for spec in FIELDS}
TABLE_SPECS = {spec.name: spec for spec in TABLES}

# Опросный лист: номер пункта, название, что именно запросить.
QUESTIONNAIRE = (
    (1, "Наименование и границы работ", "какие конкретно работы необходимо выполнить, на каком участке, в каких границах"),
    (2, "Место производства работ", "адрес объекта, участок, пикетаж, координаты, привязка к существующим сооружениям"),
    (3, "Объёмы работ", "ведомость объёмов с указанием единиц измерения и количества"),
    (4, "Рабочая документация", "чертежи, схемы, спецификации, проектные решения"),
    (5, "Технология выполнения работ", "как предполагается выполнять работы, если технология уже определена заказчиком"),
    (6, "Сроки выполнения", "дата начала, окончания, промежуточные сроки, ограничения по времени"),
    (7, "Последовательность выполнения", "очередность этапов, захваток, участков, взаимодействие с другими подрядчиками"),
    (8, "Персонал", "количество работников, специальности, квалификация, состав бригад"),
    (9, "Ответственные лица", "производитель работ, мастер, ответственный за ОТ, ответственный за электрохозяйство и другие"),
    (10, "Строительная техника", "перечень имеющихся машин, механизмов, оборудования и инструмента"),
    (11, "Материалы и оборудование", "что предоставляет заказчик, что поставляет подрядчик, сроки поставки"),
    (12, "Условия производства работ", "действующий объект или новое строительство, действующие коммуникации, ограничения доступа"),
    (13, "Условия допуска", "пропуска, инструктажи, медицинские осмотры, обучение, допуски, наряды-допуски"),
    (14, "Взаимодействие с другими организациями", "кто работает параллельно, какие смежные работы выполняются, кто координирует"),
    (15, "Особые требования", "требования к организации работ, качеству, безопасности, уборке и восстановлению территории"),
)
# Пять вопросов, которые обязательно уточняют у производителя работ дополнительно.
QUESTIONS = (
    (1, "Как фактически планируется выполнять работы?", "нужна последовательность операций от начала до завершения"),
    (2, "Какие ресурсы реально будут задействованы?", "не теоретически необходимые, а фактически имеющиеся"),
    (3, "Какие ограничения существуют на площадке?", "доступ, действующее оборудование, остановки, пересечения с другими работами"),
    (4, "Какие работы будут выполняться одновременно?", "необходимо определить точки пересечения и взаимодействия бригад"),
    (5, "Какие нестандартные или сложные операции предстоят?", "монтаж, демонтаж, подъём грузов, работы на высоте, переключения, испытания"),
)
ITEM_TITLES = {number: title for number, title, _ in QUESTIONNAIRE}
REQUISITES_TITLE = "Реквизиты договора и оформление ППР"


@dataclass
class InputData:
    """Все сведения опросного листа. Пустая строка или пустой список — сведения не предоставлены."""

    # Стороны и договор
    customer: str = ""
    general_contractor: str = ""
    contractor: str = ""
    ppr_author_org: str = ""
    contract_number: str = ""
    contract_date: str = ""
    ppr_code: str = ""
    # А. Документальные данные
    work_types: list[str] = field(default_factory=list)  # отмеченные виды работ, id из базы
    object_name: str = ""
    work_boundaries: str = ""
    address: str = ""
    location_details: str = ""
    volumes: list[dict[str, str]] = field(default_factory=list)
    design_docs: list[dict[str, str]] = field(default_factory=list)
    customer_technology: str = ""
    # Б. Организационные данные
    work_start: str = ""
    work_end: str = ""
    deadline_notes: str = ""
    sequence: list[dict[str, str]] = field(default_factory=list)
    personnel: list[dict[str, str]] = field(default_factory=list)
    responsible: list[dict[str, str]] = field(default_factory=list)
    machinery: list[dict[str, str]] = field(default_factory=list)
    materials: list[dict[str, str]] = field(default_factory=list)
    developed_by_position: str = ""
    developed_by_name: str = ""
    approved_by_position: str = ""
    approved_by_name: str = ""
    # В. Фактические условия
    object_state: str = ""
    existing_utilities: str = ""
    site_limitations: str = ""
    admission_conditions: str = ""
    other_organizations: list[dict[str, str]] = field(default_factory=list)
    simultaneous_works: str = ""
    special_requirements: str = ""
    special_factors: list[str] = field(default_factory=list)  # id особых условий из базы
    complex_operations: str = ""

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: dict) -> "InputData":
        known = {f.name for f in fields(cls)}
        if unknown := sorted(set(data) - known):
            raise ValueError(f"Неизвестные поля исходных данных: {', '.join(unknown)}")
        return cls(**data)


@dataclass(frozen=True)
class Issue:
    """Ошибка в исходных данных: какое поле и что с ним не так."""

    field: str
    message: str


@dataclass(frozen=True)
class Missing:
    """Сведение из опросного листа, которое не предоставили."""

    title: str  # пункт опросного листа или дополнительный вопрос
    detail: str  # каких именно сведений нет


def clean_text(value: str) -> str:
    """Обрезает пробелы по краям и схлопывает лишние пробелы внутри строки."""

    return re.sub(r"\s+", " ", str(value or "")).strip()


def clean_memo(value: str) -> str:
    """Как clean_text, но сохраняет переносы строк: один пункт — одна строка."""

    lines = [clean_text(line) for line in str(value or "").replace("\r\n", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def normalize(data: InputData) -> InputData:
    """Возвращает копию с очищенными значениями: текст без лишних пробелов,
    в ведомостях — только заполненные строки."""

    cleaned = InputData.from_dict(data.to_dict())
    for spec in FIELDS:
        value = getattr(cleaned, spec.name)
        setattr(cleaned, spec.name, clean_memo(value) if spec.kind == "memo" else clean_text(value))
    for spec in TABLES:
        rows = []
        for row in getattr(cleaned, spec.name):
            cells = {col.name: clean_text(row.get(col.name, "")) for col in spec.columns}
            if any(cells.values()):
                rows.append(cells)
        setattr(cleaned, spec.name, rows)
    cleaned.work_types = list(dict.fromkeys(cleaned.work_types))
    cleaned.special_factors = list(dict.fromkeys(cleaned.special_factors))
    return cleaned


def parse_date(value: str) -> datetime:
    return datetime.strptime(value, DATE_FORMAT)


def format_date(value: str) -> str:
    """«01.02.2027» → «1 февраля 2027 г.»"""

    moment = parse_date(value)
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year} г."


def format_number(value: str) -> str:
    """Количество из ведомости: «1 200,5» → «1200,5» без потери значения."""

    number = float(value.replace(" ", "").replace(",", "."))
    if number.is_integer():
        return str(int(number))
    return f"{number:.10f}".rstrip("0").rstrip(".").replace(".", ",")


def row_error(spec: TableSpec, row: dict, index: int, work_names: set[str]) -> str | None:
    """Ошибка в одной строке ведомости; None — строка корректна."""
    for col in spec.columns:
        value = row.get(col.name, "")
        if not value:
            if col.required:
                return f"Строка {index}: заполните столбец «{col.label}»."
            continue
        if col.kind == "number":
            try:
                number = float(value.replace(" ", "").replace(",", "."))
            except ValueError:
                return f"Строка {index}: в столбце «{col.label}» укажите число."
            if number < 0:
                return f"Строка {index}: в столбце «{col.label}» — отрицательное число."
        elif col.kind == "integer":
            if not value.isdigit() or int(value) < 1:
                return f"Строка {index}: в столбце «{col.label}» укажите целое число от 1."
        elif col.kind == "work_type" and value not in work_names:
            return f"Строка {index}: вид работ «{value}» не отмечен в перечне видов работ."
    return None


def validate(data: InputData, work_types: dict[str, str], special_factors: dict[str, str]) -> list[Issue]:
    """Проверяет обязательные сведения. Пустое необязательное поле — не ошибка,
    такое сведение попадёт в список missing(). Аргументы work_types и
    special_factors — допустимые идентификаторы из базы с их названиями."""

    data = normalize(data)
    issues = []
    for spec in FIELDS:
        value = getattr(data, spec.name)
        if not value:
            if spec.required:
                issues.append(Issue(spec.name, "Заполните поле."))
            continue
        if spec.kind == "date":
            try:
                parse_date(value)
            except ValueError:
                issues.append(Issue(spec.name, "Укажите дату в формате дд.мм.гггг."))
        elif spec.kind == "choice" and value not in spec.choices:
            issues.append(Issue(spec.name, "Выберите значение из списка."))

    try:
        if parse_date(data.work_end) < parse_date(data.work_start):
            issues.append(Issue("work_end", "Дата окончания раньше даты начала работ."))
    except ValueError:
        pass  # ошибка формата уже добавлена выше

    selected = set(data.work_types)
    if unknown := sorted(selected - set(work_types)):
        issues.append(Issue("work_types", "Отмечен неизвестный вид работ: " + ", ".join(unknown) + "."))
    elif not selected:
        issues.append(Issue("work_types", "Отметьте хотя бы один вид работ."))
    if unknown := sorted(set(data.special_factors) - set(special_factors)):
        issues.append(Issue("special_factors", "Отмечено неизвестное особое условие: " + ", ".join(unknown) + "."))

    for spec in TABLES:
        rows = getattr(data, spec.name)
        if not rows:
            if spec.required:
                issues.append(Issue(spec.name, "Добавьте хотя бы одну строку."))
            continue
        work_names = {work_types[name] for name in selected if name in work_types}
        for index, row in enumerate(rows, start=1):
            if message := row_error(spec, row, index, work_names):
                issues.append(Issue(spec.name, message))
                break
    return issues


def missing(data: InputData) -> list[Missing]:
    """Необязательные сведения, которые не предоставили, — по пунктам опросного листа."""

    data = normalize(data)
    result = []
    for spec in FIELDS:
        if not spec.required and not getattr(data, spec.name):
            if spec.question and not spec.item:
                title = QUESTIONS[spec.question - 1][1]
            else:
                title = ITEM_TITLES.get(spec.item, REQUISITES_TITLE)
            result.append(Missing(title, spec.label))
    for spec in TABLES:
        if not spec.required and not getattr(data, spec.name):
            result.append(Missing(ITEM_TITLES.get(spec.item, REQUISITES_TITLE), spec.label))
    if not data.special_factors and not data.complex_operations:
        result.append(Missing(QUESTIONS[4][1], "не отмечено ни одно особое условие и не описаны сложные операции"))
    return result


def completeness(data: InputData) -> tuple[list[int], list[int]]:
    """Номера пунктов опросного листа (из 15), которые предоставлены полностью и частично."""

    data = normalize(data)
    complete, partial = [], []
    for number, _, _ in QUESTIONNAIRE:
        specs = [f for f in FIELDS if f.item == number] + [t for t in TABLES if t.item == number]
        (complete if all(getattr(data, s.name) for s in specs) else partial).append(number)
    return complete, partial


def question_status(data: InputData) -> dict[int, bool]:
    """Ответы на пять дополнительных вопросов: получен ли каждый из них."""

    data = normalize(data)
    return {
        1: bool(data.sequence),
        2: bool(data.personnel) and bool(data.machinery),
        3: bool(data.site_limitations),
        4: bool(data.simultaneous_works),
        5: bool(data.special_factors) or bool(data.complex_operations),
    }


def load_example(path: str | Path) -> InputData:
    return InputData.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
