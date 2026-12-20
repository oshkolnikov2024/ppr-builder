"""Блоки документа: из них сборщик составляет ППР, а писатель делает файл Word."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Heading:
    """Заголовок раздела (уровень 1–3)."""

    text: str
    level: int = 1


@dataclass(frozen=True)
class Para:
    """Абзац текста. Фрагменты в **двух звёздочках** выводятся полужирным."""

    text: str
    align: str = "justify"  # left | center | right | justify
    bold: bool = False
    indent: bool = True
    size: int = 14
    space_before: int = 0
    space_after: int = 0


@dataclass(frozen=True)
class ListBlock:
    """Маркированный или нумерованный список; номера расставляет сборщик документа."""

    items: tuple[str, ...]
    numbered: bool = False
    start: int = 1


@dataclass(frozen=True)
class Table:
    """Таблица; первая строка — шапка, если header=True."""

    rows: tuple[tuple[str, ...], ...]
    widths: tuple[int, ...] = ()  # относительные ширины столбцов
    header: bool = True


@dataclass(frozen=True)
class PageBreak:
    """Следующий блок начинается с новой страницы."""

    pass


Block = Heading | Para | ListBlock | Table | PageBreak


def paragraphs(text: str, **kwargs) -> list[Para]:
    """Многострочный текст превращает в отдельные абзацы по пустой строке."""

    chunks = [chunk.strip() for chunk in text.replace("\r\n", "\n").split("\n\n")]
    return [Para(chunk.replace("\n", " "), **kwargs) for chunk in chunks if chunk]
