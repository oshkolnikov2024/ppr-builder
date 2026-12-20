"""Запись документа Word (.docx) только стандартной библиотекой.

Файл .docx — это ZIP-архив с XML-частями. Здесь собираются минимально
нужные части: документ, стили и нижний колонтитул с номером страницы.
Оформление — как принято в российской проектной документации: A4, поля
30/15/20/20 мм, Times New Roman 14 пт.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from . import blocks

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
OFFICE_REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

PAGE = (11906, 16838)  # A4 в твипах (1/20 пункта)
MARGINS = {"top": 1134, "left": 1701, "bottom": 1134, "right": 850}
TEXT_WIDTH = PAGE[0] - MARGINS["left"] - MARGINS["right"]

FONT = "Times New Roman"
BODY_SIZE = 28  # 14 пт
TABLE_SIZE = 24  # 12 пт

_XML_DECL = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_FORBIDDEN_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
# В Word нет значения justify: выравнивание по ширине называется both.
ALIGN = {"left": "left", "center": "center", "right": "right", "justify": "both"}


def _text(value: str) -> str:
    """Чистит строку для XML: убирает служебные символы, экранирует разметку."""

    cleaned = _FORBIDDEN_CHARS.sub("", str(value)).replace("\t", " ").replace("\n", " ")
    return escape(cleaned)


def _runs(text: str, *, bold: bool = False, size: int = BODY_SIZE) -> str:
    """Собирает отрезки текста; фрагменты в **звёздочках** — полужирные."""

    runs = []
    for index, chunk in enumerate(text.split("**")):
        if not chunk:
            continue
        strong = bold or index % 2 == 1
        props = f'<w:rPr>{"<w:b/>" if strong else ""}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>'
        runs.append(f'<w:r>{props}<w:t xml:space="preserve">{_text(chunk)}</w:t></w:r>')
    return "".join(runs)


def _para(
    text: str = "",
    *,
    style: str | None = None,
    align: str | None = None,
    bold: bool = False,
    size: int = BODY_SIZE,
    first_line: int | None = None,
    left: int | None = None,
    hanging: int | None = None,
    before: int = 0,
    after: int = 0,
    keep_next: bool = False,
    page_break_before: bool = False,
) -> str:
    """Один абзац. Элементы pPr идут в порядке схемы: pStyle, keepNext,
    pageBreakBefore, spacing, ind, jc."""

    props = []
    if style:
        props.append(f'<w:pStyle w:val="{style}"/>')
    if keep_next:
        props.append("<w:keepNext/>")
    if page_break_before:
        props.append("<w:pageBreakBefore/>")
    if before or after:
        props.append(f'<w:spacing w:before="{before}" w:after="{after}"/>')
    if left is not None or hanging is not None or first_line is not None:
        attrs = ""
        if left is not None:
            attrs += f' w:left="{left}"'
        if hanging is not None:
            attrs += f' w:hanging="{hanging}"'
        if first_line is not None:
            attrs += f' w:firstLine="{first_line}"'
        props.append(f"<w:ind{attrs}/>")
    if align:
        props.append(f'<w:jc w:val="{ALIGN[align]}"/>')
    ppr = f"<w:pPr>{''.join(props)}</w:pPr>" if props else ""
    return f"<w:p>{ppr}{_runs(text, bold=bold, size=size)}</w:p>"


def _table(table: blocks.Table) -> str:
    """Таблица с рамками; шапка повторяется на каждой странице."""

    columns = max(len(row) for row in table.rows)
    weights = table.widths or tuple(1 for _ in range(columns))
    unit = TEXT_WIDTH / sum(weights[:columns])
    widths = [int(unit * weight) for weight in weights[:columns]]
    widths[-1] += TEXT_WIDTH - sum(widths)

    out = [
        "<w:tbl><w:tblPr>"
        '<w:tblW w:w="5000" w:type="pct"/><w:jc w:val="center"/>'
        "<w:tblBorders>"
        + "".join(
            f'<w:{edge} w:val="single" w:sz="4" w:space="0" w:color="000000"/>'
            for edge in ("top", "left", "bottom", "right", "insideH", "insideV")
        )
        + "</w:tblBorders>"
        '<w:tblLayout w:type="fixed"/>'
        '<w:tblCellMar><w:left w:w="113" w:type="dxa"/><w:right w:w="113" w:type="dxa"/></w:tblCellMar>'
        "</w:tblPr><w:tblGrid>"
        + "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
        + "</w:tblGrid>"
    ]
    for index, row in enumerate(table.rows):
        is_header = table.header and index == 0
        row_props = "<w:trPr><w:cantSplit/>" + ("<w:tblHeader/>" if is_header else "") + "</w:trPr>"
        cells = []
        for column in range(columns):
            cell_text = row[column] if column < len(row) else ""
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>' if is_header else ""
            cell = (
                f'<w:tc><w:tcPr><w:tcW w:w="{widths[column]}" w:type="dxa"/>{shade}'
                '<w:vAlign w:val="center"/></w:tcPr>'
            )
            lines = str(cell_text).split("\n") or [""]
            cell += "".join(
                _para(line, style="TableText", align="center" if is_header else "left", bold=is_header, size=TABLE_SIZE)
                for line in lines
            )
            cell += "</w:tc>"
            cells.append(cell)
        out.append(f"<w:tr>{row_props}{''.join(cells)}</w:tr>")
    out.append("</w:tbl>")
    # после таблицы всегда должен идти абзац, иначе Word не примет документ
    out.append(_para("", size=12, after=80))
    return "".join(out)


def render(document: list[blocks.Block]) -> str:
    """Собирает тело document.xml из блоков."""

    body = []
    page_break_pending = False
    for block in document:
        if isinstance(block, blocks.PageBreak):
            page_break_pending = True
            continue
        if isinstance(block, blocks.Heading):
            level = max(1, min(3, block.level))
            body.append(
                _para(block.text, style=f"Heading{level}", page_break_before=page_break_pending)
            )
        elif isinstance(block, blocks.Para):
            size = block.size * 2
            first_line = 709 if block.indent else 0
            body.append(
                _para(
                    block.text,
                    align=block.align,
                    bold=block.bold,
                    size=size,
                    first_line=first_line,
                    before=block.space_before * 20,
                    after=block.space_after * 20,
                    page_break_before=page_break_pending,
                )
            )
        elif isinstance(block, blocks.ListBlock):
            for offset, item in enumerate(block.items):
                if block.numbered:
                    marker, left, hanging = f"{block.start + offset}. ", 709, 354
                else:
                    marker, left, hanging = "– ", 709, 284
                body.append(_para(marker + item, left=left, hanging=hanging))
            body.append(_para("", size=14, after=40))
        elif isinstance(block, blocks.Table):
            if page_break_pending:
                body.append(_para("", page_break_before=True))
            body.append(_table(block))
        page_break_pending = False

    body.append(_para("", size=14))
    sectpr = (
        "<w:sectPr>"
        f'<w:footerReference w:type="default" r:id="rIdFooter"/>'
        f'<w:footerReference w:type="first" r:id="rIdFooterFirst"/>'
        f'<w:pgSz w:w="{PAGE[0]}" w:h="{PAGE[1]}"/>'
        f'<w:pgMar w:top="{MARGINS["top"]}" w:right="{MARGINS["right"]}"'
        f' w:bottom="{MARGINS["bottom"]}" w:left="{MARGINS["left"]}"'
        ' w:header="567" w:footer="567" w:gutter="0"/>'
        "<w:titlePg/>"
        "</w:sectPr>"
    )
    return (
        f"{_XML_DECL}<w:document xmlns:w=\"{W_NS}\" xmlns:r=\"{R_NS}\"><w:body>"
        + "".join(body)
        + sectpr
        + "</w:body></w:document>"
    )


def _heading_style(style_id: str, name: str, before: int, after: int, align: str, level: int) -> str:
    """Стиль заголовка; level 0–2 задаёт уровень в навигации Word."""

    return (
        f'<w:style w:type="paragraph" w:styleId="{style_id}"><w:name w:val="{name}"/>'
        '<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
        f'<w:pPr><w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="{after}"'
        f' w:line="276" w:lineRule="auto"/><w:jc w:val="{align}"/><w:outlineLvl w:val="{level}"/></w:pPr>'
        f'<w:rPr><w:b/><w:sz w:val="{BODY_SIZE}"/><w:szCs w:val="{BODY_SIZE}"/></w:rPr></w:style>'
    )


def _styles() -> str:
    return (
        f"{_XML_DECL}<w:styles xmlns:w=\"{W_NS}\">"
        "<w:docDefaults><w:rPrDefault><w:rPr>"
        f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}" w:eastAsia="{FONT}"/>'
        f'<w:sz w:val="{BODY_SIZE}"/><w:szCs w:val="{BODY_SIZE}"/><w:lang w:val="ru-RU"/>'
        "</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>"
        '<w:spacing w:after="0" w:line="276" w:lineRule="auto"/>'
        "</w:pPr></w:pPrDefault></w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        + _heading_style("Heading1", "heading 1", 360, 180, "center", 0)
        + _heading_style("Heading2", "heading 2", 280, 120, "left", 1)
        + _heading_style("Heading3", "heading 3", 200, 80, "left", 2)
        + '<w:style w:type="paragraph" w:styleId="TableText"><w:name w:val="Table Text"/>'
        '<w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:spacing w:before="40" w:after="40" w:line="240" w:lineRule="auto"/></w:pPr>'
        f'<w:rPr><w:sz w:val="{TABLE_SIZE}"/><w:szCs w:val="{TABLE_SIZE}"/></w:rPr></w:style>'
        "</w:styles>"
    )


def _footer(number: bool) -> str:
    body = (
        '<w:p><w:pPr><w:jc w:val="center"/></w:pPr>'
        '<w:fldSimple w:instr=" PAGE "><w:r><w:rPr><w:sz w:val="20"/></w:rPr><w:t>2</w:t></w:r></w:fldSimple></w:p>'
        if number
        else "<w:p/>"
    )
    return f'{_XML_DECL}<w:ftr xmlns:w="{W_NS}" xmlns:r="{R_NS}">{body}</w:ftr>'


def _core(title: str, author: str, moment: dt.datetime) -> str:
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"{_XML_DECL}<cp:coreProperties"
        ' xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/"'
        ' xmlns:dcterms="http://purl.org/dc/terms/"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_text(title)}</dc:title><dc:creator>{_text(author)}</dc:creator>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{stamp}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{stamp}</dcterms:modified>'
        "</cp:coreProperties>"
    )


_CONTENT_TYPES = (
    f"{_XML_DECL}<Types"
    ' xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/settings.xml"'
    ' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
    + "".join(
        f'<Override PartName="/word/{name}"'
        ' ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
        for name in ("footer.xml", "footer-first.xml")
    )
    + '<Override PartName="/docProps/core.xml"'
    ' ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    "</Types>"
)

_ROOT_RELS = (
    f"{_XML_DECL}<Relationships xmlns=\"{PKG_REL_NS}\">"
    f'<Relationship Id="rIdDocument" Type="{OFFICE_REL_NS}/officeDocument" Target="word/document.xml"/>'
    '<Relationship Id="rIdCore"'
    ' Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"'
    ' Target="docProps/core.xml"/>'
    "</Relationships>"
)

_DOCUMENT_RELS = (
    f"{_XML_DECL}<Relationships xmlns=\"{PKG_REL_NS}\">"
    f'<Relationship Id="rIdStyles" Type="{OFFICE_REL_NS}/styles" Target="styles.xml"/>'
    f'<Relationship Id="rIdSettings" Type="{OFFICE_REL_NS}/settings" Target="settings.xml"/>'
    f'<Relationship Id="rIdFooter" Type="{OFFICE_REL_NS}/footer" Target="footer.xml"/>'
    f'<Relationship Id="rIdFooterFirst" Type="{OFFICE_REL_NS}/footer" Target="footer-first.xml"/>'
    "</Relationships>"
)

_SETTINGS = (
    f"{_XML_DECL}<w:settings xmlns:w=\"{W_NS}\">"
    '<w:defaultTabStop w:val="708"/><w:compat/></w:settings>'
)


def write_docx(path: str | Path, document: list[blocks.Block], *, title: str, author: str) -> Path:
    """Записывает документ в файл .docx и возвращает путь к нему."""

    target = Path(path)
    moment = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    parts = {
        "[Content_Types].xml": _CONTENT_TYPES,
        "_rels/.rels": _ROOT_RELS,
        "docProps/core.xml": _core(title, author, moment),
        "word/document.xml": render(document),
        "word/_rels/document.xml.rels": _DOCUMENT_RELS,
        "word/styles.xml": _styles(),
        "word/settings.xml": _SETTINGS,
        "word/footer.xml": _footer(number=True),
        "word/footer-first.xml": _footer(number=False),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in parts.items():
            archive.writestr(name, content.encode("utf-8"))
    return target
