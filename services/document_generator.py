"""Генерация коммерческого предложения в Word по templates/commercial_offer.docx.

Правила:
- Исходный шаблон не изменяется: каждый раз открывается заново, а сохраняется копия.
- Для каждой закупки создаётся отдельный файл в output/.
- Данные не выдумываются. Всё неизвестное помечается «[заполнить вручную]»
  и подсвечивается жёлтым, чтобы менеджер увидел поле.
- Общая стоимость считается автоматически. Если у какой-то позиции нет цены
  или количества, итог помечается как неполный.
"""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.shared import Pt
from docx.table import _Cell
from docx.text.paragraph import Paragraph

from services.config import OUTPUT_DIR, TEMPLATE_PATH
from services.procurement_utils import clean_text, format_money

# Текст, которым помечаются поля для ручного заполнения
MANUAL_FIELD = "[заполнить вручную]"


@dataclass
class OfferLine:
    """Одна позиция коммерческого предложения."""

    name: str
    article: Optional[str] = None      # артикул; если неизвестен — None
    quantity: Optional[float] = None
    unit: str = "шт."
    unit_price: Optional[float] = None  # цена за единицу, с учётом всех налогов

    @property
    def total(self) -> Optional[float]:
        """Сумма по позиции или None, если не хватает количества или цены."""
        if self.quantity is None or self.unit_price is None:
            return None
        return round(self.quantity * self.unit_price, 2)


@dataclass
class OfferDetails:
    """Реквизиты предложения, которые вводит менеджер на странице КП."""

    customer_name: Optional[str] = None
    customer_inn: Optional[str] = None
    offer_number: str = "бн"            # по шаблону: «Исх. № бн»
    offer_date: date = field(default_factory=date.today)
    payment_terms: Optional[str] = None
    delivery_term: Optional[str] = None
    valid_until: Optional[date] = None
    vat_rate: Optional[float] = None    # ставка НДС в %, если менеджер её указал
    signer_name: Optional[str] = "Бондаренко Александр"
    signer_position: Optional[str] = "Директор департамента"


def calculate_totals(lines: Iterable[OfferLine]) -> tuple[Optional[float], bool]:
    """Возвращает (общая сумма по известным позициям, полный ли итог).

    Итог полный, только если у каждой позиции есть количество и цена.
    """
    line_list = list(lines)
    if not line_list:
        return None, False
    totals = [line.total for line in line_list]
    known = [t for t in totals if t is not None]
    return round(sum(known), 2), all(t is not None for t in totals)


def calculate_vat(total: Optional[float], vat_rate: Optional[float]) -> Optional[float]:
    """Сумма НДС, которая уже включена в цену: сумма × ставка / (100 + ставка)."""
    if total is None or vat_rate is None:
        return None
    return round(total * vat_rate / (100 + vat_rate), 2)


def make_output_path(procurement: dict[str, Any], output_dir: Path = OUTPUT_DIR,
                     now: Optional[datetime] = None) -> Path:
    """Имя файла вида KP_DEMO-2026-001_20261127_153000.docx."""
    moment = now or datetime.now()
    number = clean_text(procurement.get("number")) or "bez_nomera"
    safe_number = re.sub(r"[^\w.-]+", "_", number)
    return output_dir / f"KP_{safe_number}_{moment:%Y%m%d_%H%M%S}.docx"


def _value_or_manual(value: Optional[str]) -> str:
    return clean_text(value) or MANUAL_FIELD


def _iter_paragraphs(doc: DocumentObject) -> Iterable[Paragraph]:
    """Все абзацы документа: основной текст и текст внутри таблиц."""
    yield from doc.paragraphs
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs


def _replace_placeholders(paragraph: Paragraph, values: dict[str, str]) -> None:
    """Заменяет плейсхолдеры в абзаце, сохраняя оформление run.

    Если плейсхолдер разбит на несколько run, текст абзаца склеивается
    в первом run. Оформление всего абзаца при этом сохраняется.
    """
    for run in paragraph.runs:
        for key, value in values.items():
            if key in run.text:
                run.text = run.text.replace(key, value)
                if MANUAL_FIELD in value:
                    run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    # Запасной вариант: плейсхолдер разбит между run.
    if "{{" in paragraph.text and paragraph.runs:
        full_text = paragraph.text
        for key, value in values.items():
            full_text = full_text.replace(key, value)
        paragraph.runs[0].text = full_text
        for run in paragraph.runs[1:]:
            run.text = ""


def _set_cell_text(cell: _Cell, text: str, *, bold: bool = False,
                   highlight: bool = False,
                   align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.CENTER) -> None:
    """Пишет текст в ячейку, очищая предыдущее содержимое."""
    paragraph = cell.paragraphs[0]
    for run in list(paragraph.runs):
        run._r.getparent().remove(run._r)
    paragraph.alignment = align
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.size = Pt(9)
    if highlight:
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _fill_offer_table(doc: DocumentObject, lines: Sequence[OfferLine],
                      vat_rate: Optional[float]) -> None:
    """Заполняет таблицу позиций: строки добавляются перед «Итого», образец удаляется."""
    table = doc.tables[0]
    sample_tr = table.rows[1]._tr
    total_tr = table.rows[-1]._tr

    total_sum, complete = calculate_totals(lines)

    if not lines:
        # Позиций нет: одна строка с пометкой, чтобы менеджер её заполнил.
        lines_to_write: list[OfferLine] = [OfferLine(name="")]
    else:
        lines_to_write = list(lines)

    for line in lines_to_write:
        new_tr = deepcopy(sample_tr)
        total_tr.addprevious(new_tr)
        cells = [_Cell(tc, table) for tc in new_tr.tc_lst]

        _set_cell_text(cells[0], line.article or MANUAL_FIELD,
                       highlight=line.article is None)
        _set_cell_text(cells[1], line.name or MANUAL_FIELD,
                       highlight=not line.name, align=WD_ALIGN_PARAGRAPH.LEFT)
        qty_text = _format_quantity(line.quantity, line.unit)
        _set_cell_text(cells[2], qty_text or MANUAL_FIELD, highlight=qty_text is None)
        _set_cell_text(cells[3], format_money(line.unit_price, with_currency=False)
                       if line.unit_price is not None else MANUAL_FIELD,
                       highlight=line.unit_price is None)
        line_total = line.total
        _set_cell_text(cells[4], format_money(line_total, with_currency=False)
                       if line_total is not None else MANUAL_FIELD,
                       highlight=line_total is None)
        line_vat = calculate_vat(line_total, vat_rate)
        _set_cell_text(cells[5], format_money(line_vat, with_currency=False)
                       if line_vat is not None else MANUAL_FIELD,
                       highlight=line_vat is None)

    # Строка «Итого»
    total_cells = [_Cell(tc, table) for tc in total_tr.tc_lst]
    if total_sum is None:
        sum_text, sum_highlight = MANUAL_FIELD, True
    else:
        sum_text = format_money(total_sum, with_currency=False)
        if not complete:
            sum_text += " (не по всем позициям)"
            sum_highlight = True
        else:
            sum_highlight = False
    _set_cell_text(total_cells[4], sum_text, bold=True, highlight=sum_highlight)

    total_vat = calculate_vat(total_sum if complete else None, vat_rate)
    if total_vat is not None:
        _set_cell_text(total_cells[5], format_money(total_vat, with_currency=False), bold=True)
    else:
        _set_cell_text(total_cells[5], MANUAL_FIELD, bold=True, highlight=True)

    # Удаляем пустой образец строки из шаблона
    sample_tr.getparent().remove(sample_tr)


def _format_quantity(quantity: Optional[float], unit: str) -> Optional[str]:
    if quantity is None:
        return None
    number = f"{quantity:g}"
    return f"{number} {unit}".strip()


def fill_template(
    procurement: dict[str, Any],
    products: Sequence[OfferLine],
    output_path: Path | str,
    details: Optional[OfferDetails] = None,
) -> Path:
    """Заполняет копию шаблона данными закупки и позициями, сохраняет в output_path.

    Исходный файл templates/commercial_offer.docx не изменяется.
    Возвращает путь к сохранённому файлу.
    """
    details = details or OfferDetails(
        customer_name=clean_text(procurement.get("customer")),
        customer_inn=clean_text(procurement.get("customer_inn")),
    )

    # Открываем шаблон заново: изменения касаются только памяти, а не файла шаблона.
    document = Document(str(TEMPLATE_PATH))

    values: dict[str, str] = {
        "{{customer_name}}": _value_or_manual(details.customer_name),
        "{{customer_inn}}": _value_or_manual(details.customer_inn),
        "{{offer_number}}": _value_or_manual(details.offer_number),
        "{{offer_date}}": details.offer_date.strftime("%d.%m.%Y"),
        "{{procurement_number}}": _value_or_manual(procurement.get("number")),
        "{{procurement_title}}": _value_or_manual(procurement.get("title")),
        "{{payment_terms}}": _value_or_manual(details.payment_terms),
        "{{delivery_term}}": _value_or_manual(details.delivery_term),
        "{{valid_until}}": (details.valid_until.strftime("%d.%m.%Y")
                            if details.valid_until else MANUAL_FIELD),
        "{{signer_name}}": _value_or_manual(details.signer_name),
        "{{signer_position}}": _value_or_manual(details.signer_position),
    }

    for paragraph in _iter_paragraphs(document):
        if "{{" in paragraph.text:
            _replace_placeholders(paragraph, values)

    _fill_offer_table(document, products, details.vat_rate)
    return save_offer(document, Path(output_path))


def save_offer(document: DocumentObject, output_path: Path | str) -> Path:
    """Сохраняет документ в output_path, создавая директорию при необходимости."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(path))
    return path
