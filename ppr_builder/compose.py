"""Сборка черновика ППР.

Сведения опросного листа вставляются в разделы документа как есть.
Нормативные документы и требования по видам работ добавляются из базы.
Чего производитель работ не предоставил — не выдумывается, а переносится
в приложение Б отдельным списком.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import blocks, docx, model
from .database import Database

NOT_PROVIDED = "Сведения не предоставлены производителем работ (см. приложение Б)."


@dataclass(frozen=True)
class BuildResult:
    document: list[blocks.Block]
    normatives: list[dict]  # приложение А
    missing: list[model.Missing]  # приложение Б
    duration_days: int
    total_workers: int


def _table(header: tuple[str, ...], rows: list[tuple[str, ...]], widths: tuple[int, ...]) -> blocks.Table:
    return blocks.Table((header, *rows), widths=widths)


def _lines(memo: str) -> blocks.ListBlock:
    return blocks.ListBlock(tuple(memo.split("\n")))


def _or_missing(value: str) -> blocks.ListBlock | blocks.Para:
    return _lines(value) if value else blocks.Para(NOT_PROVIDED)


def document_text(document: list[blocks.Block]) -> str:
    """Весь текст блоков одной строкой — для проверок и сравнения документов."""

    parts = []
    for block in document:
        if isinstance(block, (blocks.Heading, blocks.Para)):
            parts.append(block.text)
        elif isinstance(block, blocks.ListBlock):
            parts.extend(block.items)
        elif isinstance(block, blocks.Table):
            parts.extend(cell for row in block.rows for cell in row)
    return "\n".join(parts)


class _Builder:
    """Накопитель блоков; помечает документы, на которые в тексте уже есть ссылка."""

    def __init__(self, data: model.InputData, db: Database):
        self.data = data
        self.db = db
        self.out: list[blocks.Block] = []
        self.referenced: dict[str, None] = {}

    def heading(self, text: str, level: int = 1) -> None:
        self.out.append(blocks.Heading(text, level))

    def para(self, text: str, **kwargs) -> None:
        self.out.append(blocks.Para(text, **kwargs))

    def list(self, items, numbered: bool = False) -> None:
        self.out.append(blocks.ListBlock(tuple(items), numbered=numbered))

    def cite(self, refs: list[str]) -> str:
        """Ссылка на документы в скобках; документы попадают в приложение А."""

        for ref in refs:
            if ref not in self.db.normatives:
                raise KeyError(ref)
            self.referenced.setdefault(ref)
        return "(" + ", ".join(self.db.normative(ref)["number"] for ref in refs) + ")" if refs else ""

    def requirements(self, items: list[dict]) -> blocks.ListBlock:
        return blocks.ListBlock(
            tuple(item["text"] + (" " + self.cite(item.get("refs", [])) if item.get("refs") else "") for item in items)
        )

    def statement(self, label: str, value: str, **kwargs) -> None:
        if value:
            self.para(f"**{label}**", **kwargs)
            self.out.append(_lines(value))
        else:
            self.para(f"**{label}** {NOT_PROVIDED}", **kwargs)


def _title_page(b: _Builder) -> None:
    d, start, end = b.data, model.format_date(b.data.work_start), model.format_date(b.data.work_end)
    contract = "№ " + d.contract_number if d.contract_number else "№ ____"
    contract += " от " + model.format_date(d.contract_date) if d.contract_date else ""
    b.para("УТВЕРЖДАЮ", align="left", indent=False, bold=True)
    b.para(d.approved_by_position, align="left", indent=False)
    b.para(f"_________________ / {d.approved_by_name} /", align="left", indent=False)
    b.para("«____» ______________ 20___ г.", align="left", indent=False, space_after=360)

    b.para("ПРОЕКТ ПРОИЗВОДСТВА РАБОТ", align="center", indent=False, bold=True, size=18, space_before=360)
    b.para("(ППР)", align="center", indent=False, bold=True, space_after=360)
    b.para(d.object_name, align="center", indent=False, bold=True, size=16, space_after=200)
    b.para(f"Место производства работ: {d.address}", align="center", indent=False, space_after=400)
    b.para(f"Шифр: {d.ppr_code or 'не присвоен'}", align="center", indent=False)
    b.para(f"Договор {contract}", align="center", indent=False, space_after=200)
    b.para(f"Заказчик: {d.customer}", align="center", indent=False)
    b.para(f"Производитель работ: {d.contractor}", align="center", indent=False, space_after=200)
    b.para(f"Сроки выполнения работ: с {start} по {end}", align="center", indent=False, space_after=600)
    b.para(f"Разработчик ППР: {d.ppr_author_org}", align="center", indent=False)
    b.para(f"Разработал: {d.developed_by_position}", align="center", indent=False)
    b.para(f"_________________ / {d.developed_by_name} /", align="center", indent=False)
    b.para(str(model.parse_date(d.work_start).year), align="center", indent=False, space_before=480)
    b.out.append(blocks.PageBreak())


def _general(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"1 {titles[0]}")
    rows = [
        ("Наименование объекта", d.object_name),
        ("Адрес объекта", d.address),
        ("Участок, привязка к существующим сооружениям", d.location_details or "не предоставлено"),
        ("Объект", d.object_state),
        ("Границы работ", d.work_boundaries),
        ("Заказчик", d.customer),
        ("Генподрядная организация", d.general_contractor or "не предоставлено"),
        ("Производитель работ", d.contractor),
        ("Разработчик ППР", d.ppr_author_org),
        ("Договор", f"№ {d.contract_number} от {model.format_date(d.contract_date)}" if d.contract_number and d.contract_date else "не предоставлено"),
        ("Шифр ППР", d.ppr_code or "не предоставлено"),
        ("Сроки выполнения работ", f"с {model.format_date(d.work_start)} по {model.format_date(d.work_end)} ({b.days} календарных дней)"),
    ]
    b.out.append(_table(("Параметр", "Значение"), rows, widths=(34, 66)))
    basis = b.cite(b.db.structure["basis"])
    b.para(
        "Настоящий проект производства работ (ППР) разработан на основании рабочей документации (раздел 2) "
        "и сведений, предоставлённых заказчиком и производителем работ, в соответствии с требованиями "
        + basis + "."
    )
    b.para("Виды работ, на которые разработан ППР:")
    b.list(
        [f"{b.db.works[key]['name']} — {b.db.works[key]['description']}" for key in d.work_types],
        numbered=True,
    )
    if d.special_factors:
        b.para("Особые условия производства работ:")
        b.list([f"{b.db.factors[key]['name']} — {b.db.factors[key]['description']}" for key in d.special_factors], numbered=True)
    b.statement("Нестандартные и сложные операции по сведениям производителя работ:", d.complex_operations)
    b.para("Состав ППР:")
    b.list(
        [f"{number} {title}" for number, title in enumerate(titles, start=1)]
        + [f"Приложение {letter}. {title}" for letter, title in zip("АБВ", b.db.structure["appendices"])],
        numbered=True,
    )


def _source_data(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"2 {titles[1]}")
    b.heading("2.1 Рабочая документация", 2)
    b.out.append(
        _table(
            ("№", "Шифр", "Наименование документа"),
            [(str(n), row["code"], row["title"]) for n, row in enumerate(d.design_docs, start=1)],
            widths=(6, 24, 70),
        )
    )
    b.heading("2.2 Ведомость объёмов работ", 2)
    b.out.append(
        _table(
            ("№", "Наименование работ", "Ед. изм.", "Количество"),
            [
                (str(n), row["name"], row["unit"], model.format_number(row["quantity"]))
                for n, row in enumerate(d.volumes, start=1)
            ],
            widths=(6, 56, 14, 24),
        )
    )
    b.heading("2.3 Технология выполнения работ, определённая заказчиком", 2)
    if d.customer_technology:
        for line in d.customer_technology.split("\n"):
            b.para(line)
    else:
        b.para(NOT_PROVIDED)


def _calendar(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"3 {titles[2]}")
    b.para(
        f"Сроки выполнения работ по сведениям производителя работ: с {model.format_date(d.work_start)} "
        f"по {model.format_date(d.work_end)} — {b.days} календарных дней."
    )
    b.statement("Промежуточные сроки и ограничения по времени:", d.deadline_notes)
    b.para(
        "Последовательность этапов приведена в таблице. Календарные даты и продолжительность этапов "
        "разработчик ППР устанавливает по согласованию с производителем работ."
    )
    rows = [
        (str(n), row["name"], row["work_type"], "", "", "")
        for n, row in enumerate(d.sequence, start=1)
    ]
    b.out.append(_table(("№", "Этап, операция", "Вид работ", "Начало", "Окончание", "Продолжительность, дн."), rows, widths=(5, 38, 20, 12, 12, 13)))


def _genplan(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"4 {titles[3]}")
    b.para(
        "Строительный генеральный план выполняется графически на основании рабочей документации. "
        "При его разработке учитываются предоставлённые производителем работ сведения:"
    )
    b.list(
        [
            f"границы работ: {d.work_boundaries}",
            f"ограничения на площадке: {d.site_limitations or 'не предоставлены (приложение Б)'}",
            f"действующие коммуникации и сети: {d.existing_utilities or 'не предоставлены (приложение Б)'}",
            f"одновременные работы: {d.simultaneous_works or 'не предоставлены (приложение Б)'}",
        ]
    )
    b.para("На строительном генеральном плане отображаются:")
    b.list(b.db.structure["genplan_items"])


def _technology(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"5 {titles[4]}")
    b.heading("5.1 Общая последовательность выполнения работ", 2)
    b.para("По сведениям производителя работ работы выполняются в следующей последовательности:")
    b.list(
        [
            row["name"] + (f" ({row['work_type']})" if row["work_type"] else "")
            for row in d.sequence
        ],
        numbered=True,
    )
    for number, key in enumerate(d.work_types, start=2):
        work = b.db.works[key]
        b.heading(f"5.{number} {work['name']}", 2)
        stages = [
            f"этап {n}: {row['name']}"
            for n, row in enumerate(d.sequence, start=1)
            if row["work_type"] == work["name"]
        ]
        b.para("**Этапы и операции по сведениям производителя работ:**")
        if stages:
            b.list(stages)
        else:
            b.para("Производитель работ не отнёс к этому виду работ ни одного этапа.")
        b.para("**Требования к технологическим решениям, отражаемые в ППР:**")
        b.out.append(b.requirements(work["technology"]))
        b.para("**Контроль качества:**")
        b.out.append(b.requirements(work["quality"]))


def _schedules(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"6 {titles[5]}")
    b.out.append(
        _table(
            ("№", "Наименование", "Кто поставляет", "Срок поставки"),
            [
                (str(n), row["name"], row["supplier"], row["delivery"])
                for n, row in enumerate(d.materials, start=1)
            ],
            widths=(5, 40, 32, 23),
        )
    )
    b.heading(f"7 {titles[6]}")
    b.para(
        f"Общая численность работников по сведениям производителя работ — {b.workers} чел. "
        "Движение рабочих кадров по этапам (месяцам) разработчик ППР заполняет по согласованию с производителем работ."
    )
    b.out.append(
        _table(
            ("№", "Профессия, должность", "Кол-во чел.", "Квалификация, разряд"),
            [
                (str(n), row["profession"], row["count"], row["qualification"])
                for n, row in enumerate(d.personnel, start=1)
            ],
            widths=(5, 38, 15, 42),
        )
    )
    b.heading(f"8 {titles[7]}")
    b.out.append(
        _table(
            ("№", "Наименование", "Марка, модель", "Кол-во"),
            [
                (str(n), row["name"], row["model"], row["count"])
                for n, row in enumerate(d.machinery, start=1)
            ],
            widths=(5, 45, 38, 12),
        )
    )


def _safety(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"9 {titles[8]}")
    b.heading("9.1 Ответственные лица", 2)
    b.out.append(
        _table(
            ("№", "Ответственность", "Должность", "ФИО", "Телефон"),
            [
                (str(n), row["role"], row["position"], row["name"], row["phone"])
                for n, row in enumerate(d.responsible, start=1)
            ],
            widths=(5, 24, 24, 24, 23),
        )
    )
    b.heading("9.2 Общие требования", 2)
    b.out.append(b.requirements(b.db.structure["general_safety"]))
    b.heading("9.3 Требования по видам работ", 2)
    for key in d.work_types:
        work = b.db.works[key]
        b.para(f"**{work['name']}:**")
        b.out.append(b.requirements(work["safety"]))
    if d.special_factors:
        b.heading("9.4 Особые условия производства работ", 2)
        for key in d.special_factors:
            factor = b.db.factors[key]
            b.para(f"**{factor['name']}:**")
            b.out.append(b.requirements(factor["requirements"]))
    b.heading("9.5 Условия допуска на объект", 2)
    b.statement("", d.admission_conditions)
    b.heading("9.6 Особые требования заказчика", 2)
    b.statement("", d.special_requirements)


def _interaction(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"10 {titles[9]}")
    if d.other_organizations:
        b.para("Другие организации на площадке и смежные работы по сведениям производителя работ:")
        b.out.append(
            _table(
                ("№", "Организация, подрядчик", "Смежные (параллельные) работы", "Кто координирует"),
                [
                    (str(n), row["organization"], row["works"], row["coordinator"])
                    for n, row in enumerate(d.other_organizations, start=1)
                ],
                widths=(5, 27, 46, 27),
            )
        )
    else:
        b.para(f"Другие организации на площадке и смежные работы: {NOT_PROVIDED}")
    b.statement("Одновременные работы, точки пересечения и взаимодействия бригад:", d.simultaneous_works)


def _explanatory(b: _Builder, titles: list[str]) -> None:
    d = b.data
    b.heading(f"11 {titles[10]}")
    b.para(
        "Источники и схемы временных сетей в предоставленных сведениях не указаны. "
        "Разработчику ППР необходимо получить у производителя работ и отразить:"
    )
    b.list(b.db.structure["temp_networks_items"])
    b.heading(f"12 {titles[11]}")
    b.para(
        f"ППР разработан для объекта «{d.object_name}» по адресу: {d.address}. "
        f"Объект: {d.object_state.lower()}. Границы работ: {d.work_boundaries}."
    )
    b.para(
        f"Работы выполняются с {model.format_date(d.work_start)} по {model.format_date(d.work_end)} "
        f"({b.days} календарных дней). Предусмотрено {len(d.sequence)} этапов (операций), "
        f"общая численность работников — {b.workers} чел., задействовано {len(d.machinery)} наименований "
        f"машин, механизмов и оборудования, планируется поступление {len(d.materials)} наименований "
        "материалов и оборудования."
    )
    b.para(
        "Черновик ППР собран по сведениям опросного листа. Техника, персонал, последовательность работ "
        "и условия производства перенесены из сведений производителя работ без дополнений. "
        "Нормативные документы и требования по видам работ добавлены из базы программы."
    )
    b.para("Разработчику ППР необходимо доработать:")
    b.list(b.db.structure["developer_tasks"], numbered=True)


def _appendices(b: _Builder) -> None:
    d, structure = b.data, b.db.structure
    b.out.append(blocks.PageBreak())
    b.heading(f"Приложение А. {structure['appendices'][0]}")
    docs = b.db.sorted(b.referenced)
    b.out.append(
        _table(
            ("№", "Обозначение", "Наименование", "Статус"),
            [
                (str(n), doc["number"], doc["title"], doc["status"] + (f", {doc['note']}" if doc.get("note") else ""))
                for n, doc in enumerate(docs, start=1)
            ],
            widths=(5, 27, 48, 20),
        )
    )
    b.para(
        f"Обозначения, наименования и статус документов сверены с открытыми источниками {structure['verified_on']}. "
        "Перед применением ППР проверьте актуальность документов."
    )
    b.heading(f"Приложение Б. {structure['appendices'][1]}", level=1)
    missing = model.missing(d)
    if missing:
        b.para(
            "Эти сведения опросного листа производитель работ не предоставил до разработки ППР. "
            "Разработчик ППР их не дополняет: сведения нужно запросить и учесть."
        )
        current = None
        for item in missing:
            prefix = "" if item.title == current else f"**{item.title}:** "
            current = item.title
            b.para(prefix + item.detail, indent=False)
    else:
        b.para("Все сведения опросного листа предоставлены.", indent=False)
    b.normatives = docs
    b.heading(f"Приложение В. {structure['appendices'][2]}", level=1)
    b.para(
        "Ознакомление ответственного персонала с положениями ППР проводится до начала работ; "
        "лист заполняется на строительной площадке."
    )
    blank = [("", "", "") for _ in range(10)]
    b.out.append(
        _table(
            ("№", "ФИО", "Должность", "Ознакомлен (подпись), дата"),
            [(str(n), *row) for n, row in enumerate(blank, start=1)],
            widths=(6, 32, 32, 30),
        )
    )


def build(data: model.InputData, db: Database) -> BuildResult:
    """Собирает документ. Данные обязаны пройти проверку model.validate."""

    data = model.normalize(data)
    if issues := model.validate(data, db.work_types, db.special_factors):
        raise ValueError("Исходные данные не прошли проверку: " + "; ".join(f"{i.field} — {i.message}" for i in issues))

    b = _Builder(data, db)
    b.days = (model.parse_date(data.work_end) - model.parse_date(data.work_start)).days + 1
    b.workers = sum(int(row["count"]) for row in data.personnel)
    titles = db.structure["sections"]

    _title_page(b)
    _general(b, titles)
    _source_data(b, titles)
    _calendar(b, titles)
    _genplan(b, titles)
    _technology(b, titles)
    _schedules(b, titles)
    _safety(b, titles)
    _interaction(b, titles)
    _explanatory(b, titles)

    # Приложение А собирает все документы, положенные в основу ППР:
    # основа из structure.json, документы отмеченных видов работ и особых условий
    # плюс все, на которые есть ссылки в тексте требований.
    for key in data.work_types:
        for ref in db.works[key]["normatives"]:
            b.referenced.setdefault(ref)
    for key in data.special_factors:
        for ref in db.factors[key]["normatives"]:
            b.referenced.setdefault(ref)
    _appendices(b)

    return BuildResult(b.out, b.normatives, model.missing(data), b.days, b.workers)


def save(result: BuildResult, path: str | Path, data: model.InputData) -> Path:
    """Записывает собранный документ в файл .docx."""

    data = model.normalize(data)
    return docx.write_docx(
        path,
        result.document,
        title=f"Проект производства работ. {data.object_name}",
        author=data.ppr_author_org,
    )


def generate(data: model.InputData, db: Database, path: str | Path) -> tuple[BuildResult, Path]:
    result = build(data, db)
    return result, save(result, path, data)
