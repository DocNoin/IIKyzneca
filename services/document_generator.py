"""
Генерация коммерческого предложения (КП) по шаблону.
Использует python-docx. Если шаблона нет — создаёт документ с нуля.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, List, Optional, Tuple

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

from backend.schemas import (
    CommercialOffer,
    CommercialOfferItem,
    Procurement,
    Product,
)

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_PATH = PROJECT_ROOT / "templates" / "commercial_offer.docx"
OUTPUT_DIR = PROJECT_ROOT / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

FONT_NAME = "Arial"
DARK_TEXT = RGBColor(0x1F, 0x29, 0x37)
GREY_TEXT = RGBColor(0x4B, 0x55, 0x63)

# Поля A4: 21.0 - 1.5 - 1.5 = 18.0 см полезной ширины
# Ширины 5 столбцов: Наименование, Вендор, Кол-во, Цена, Сумма
TABLE_COLUMN_WIDTHS_CM: tuple[float, ...] = (7.8, 3.0, 1.8, 2.7, 2.7)


def _clean_optional_text(value: Any) -> Optional[str]:
    """Очищает строку и отбрасывает заглушку 'string' (например, из Swagger/API)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() == "string":
        return None
    return text


def _format_money(value: Optional[float], *, with_currency: bool = True) -> str:
    if value is None:
        return "—"
    text = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{text} ₽" if with_currency else text


def _format_product_name(name: Optional[str]) -> str:
    """Нормализует длинное название и добавляет мягкие переносы в длинных кодах."""
    text = _clean_optional_text(name) or "—"
    normalized = re.sub(r"\s+", " ", text).strip()

    def _break_long_token(match: re.Match[str]) -> str:
        token = match.group(0)
        if len(token) <= 20:
            return token
        return re.sub(r"([/_-])", "\\1\u200b", token)

    return re.sub(r"\S+", _break_long_token, normalized)


def apply_markup(price: float, margin_percent: Optional[float]) -> float:
    """Применяет наценку в процентах к цене за единицу."""
    if not margin_percent:
        return round(price, 2)
    return round(price * (1.0 + margin_percent / 100.0), 2)


def generate_commercial_offer(
    procurement: Procurement,
    products_with_qty: List[Tuple[Product, int]],
    validity_days: int = 14,
    notes: Optional[str] = None,
    margin_percent_default: float = 12.0,
) -> CommercialOffer:
    """
    Собирает CommercialOffer с учётом наценки и сохраняет .docx в output/.
    """
    items: List[CommercialOfferItem] = []
    base_total = 0.0
    total = 0.0
    margin = float(margin_percent_default or 0.0)

    for product, qty in products_with_qty:
        base_unit = float(product.price or 0.0)
        unit_with_margin = apply_markup(base_unit, margin)
        line_total = round(unit_with_margin * qty, 2)
        base_total += round(base_unit * qty, 2)
        total += line_total
        items.append(
            CommercialOfferItem(
                product=product,
                quantity=qty,
                unit_price=unit_with_margin,
                total_price=line_total,
                margin_percent=margin,
            )
        )

    base_total = round(base_total, 2)
    total = round(total, 2)
    cleaned_notes = _clean_optional_text(notes)

    offer = CommercialOffer(
        procurement_id=procurement.id,
        procurement_title=procurement.title,
        customer_name=procurement.customer_name,
        nmck=procurement.nmck,
        items=items,
        total_amount=total,
        validity_days=validity_days,
        payment_terms=procurement.payment_terms or "По согласованию / 30 дней с момента поставки",
        contract_format=procurement.contract_format or "По шаблону поставщика",
        generated_at=datetime.now(),
        notes=cleaned_notes,
    )

    try:
        path = _render_docx(offer, procurement, base_total=base_total, margin_percent=margin)
        offer.file_path = str(path)
    except Exception as e:
        logger.exception("DOCX generation failed")
        offer.notes = (offer.notes + " " if offer.notes else "") + f"[Файл не создан: {e}]"

    return offer


def _set_run_font(run, size: float = 9.5, bold: bool = False,
                  color: Optional[RGBColor] = None) -> None:
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), FONT_NAME)
    rfonts.set(qn("w:hAnsi"), FONT_NAME)
    rfonts.set(qn("w:cs"), FONT_NAME)
    rfonts.set(qn("w:eastAsia"), FONT_NAME)


def _set_cell_margins(cell, top: int = 90, bottom: int = 90,
                      left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    old = tc_pr.find(qn("w:tcMar"))
    if old is not None:
        tc_pr.remove(old)
    tc_pr.append(
        parse_xml(
            f'<w:tcMar {nsdecls("w")}>'
            f'  <w:top w:w="{top}" w:type="dxa"/>'
            f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
            f'  <w:left w:w="{left}" w:type="dxa"/>'
            f'  <w:right w:w="{right}" w:type="dxa"/>'
            f'</w:tcMar>'
        )
    )


def _set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    old = tc_pr.find(qn("w:shd"))
    if old is not None:
        tc_pr.remove(old)
    tc_pr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def _set_table_borders(table, color_hex: str = "CBD5E1", sz: str = "4") -> None:
    tbl_pr = table._tbl.tblPr
    old = tbl_pr.find(qn("w:tblBorders"))
    if old is not None:
        tbl_pr.remove(old)
    tbl_pr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            f'  <w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'  <w:bottom w:val="single" w:sz="8" w:space="0" w:color="94A3B8"/>'
            f'  <w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'  <w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'  <w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'  <w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'</w:tblBorders>'
        )
    )


def _ensure_row_cant_split(tr) -> None:
    tr_pr = tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))


def _configure_table_layout(table, widths_cm: tuple[float, ...] = TABLE_COLUMN_WIDTHS_CM) -> None:
    """Фиксирует ширину таблицы (18.0 см) и ширины всех столбцов во всех строках."""
    if len(table.columns) != len(widths_cm):
        return
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table)

    total_dxa = int(round(sum(widths_cm) * 567))
    tbl_pr = table._tbl.tblPr
    for tag in ("w:tblW", "w:tblLayout"):
        old = tbl_pr.find(qn(tag))
        if old is not None:
            tbl_pr.remove(old)
    tbl_pr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_dxa}" w:type="dxa"/>'))
    tbl_pr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))

    tbl_grid = table._tbl.tblGrid
    for grid_col in list(tbl_grid):
        tbl_grid.remove(grid_col)
    for width in widths_cm:
        col_dxa = int(round(width * 567))
        tbl_grid.append(parse_xml(f'<w:gridCol {nsdecls("w")} w:w="{col_dxa}"/>'))

    for row_idx, row in enumerate(table.rows):
        _ensure_row_cant_split(row._tr)
        if row_idx == 0:
            tr_pr = row._tr.get_or_add_trPr()
            if tr_pr.find(qn("w:tblHeader")) is None:
                tr_pr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
        for col_index, width in enumerate(widths_cm):
            cell = row.cells[col_index]
            cell.width = Cm(width)
            tc_pr = cell._tc.get_or_add_tcPr()
            old_w = tc_pr.find(qn("w:tcW"))
            if old_w is not None:
                tc_pr.remove(old_w)
            col_dxa = int(round(width * 567))
            tc_pr.append(parse_xml(f'<w:tcW {nsdecls("w")} w:w="{col_dxa}" w:type="dxa"/>'))


def _set_cell_text(cell, text: str, *, bold: bool = False,
                   align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
                   size: float = 9.0, color: Optional[RGBColor] = DARK_TEXT,
                   fill_hex: Optional[str] = None) -> None:
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if fill_hex:
        _set_cell_shading(cell, fill_hex)
    paragraph = cell.paragraphs[0]
    for run in list(paragraph.runs):
        run._r.getparent().remove(run._r)
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.15
    run = paragraph.add_run(text)
    _set_run_font(run, size=size, bold=bold, color=color)


def _remove_paragraph(paragraph: Paragraph) -> None:
    element = paragraph._element
    parent = element.getparent()
    if parent is not None:
        parent.remove(element)


def _add_bottom_border(paragraph: Paragraph, color_hex: str = "CBD5E1", sz: str = "6") -> None:
    ppr = paragraph._p.get_or_add_pPr()
    ppr.append(
        parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            f'  <w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color_hex}"/>'
            f'</w:pBdr>'
        )
    )


def _style_page_margins(doc: Document) -> None:
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.top_margin = Cm(1.4)
    section.bottom_margin = Cm(1.4)
    section.left_margin = Cm(1.5)
    section.right_margin = Cm(1.5)


def _build_markup_line(base_total: float, total_amount: float, margin_percent: float) -> Optional[str]:
    if not margin_percent:
        return None
    markup_amount = round(total_amount - base_total, 2)
    sign = "+" if markup_amount >= 0 else ""
    return (
        f"Наценка: {margin_percent:g}% "
        f"({sign}{_format_money(markup_amount)}, базовая стоимость: {_format_money(base_total)})"
    )


def _render_docx(
    offer: CommercialOffer,
    procurement: Procurement,
    *,
    base_total: float = 0.0,
    margin_percent: float = 0.0,
) -> Path:
    """Рендер .docx. Если есть шаблон — заполняем; иначе создаём с нуля."""
    if TEMPLATE_PATH.exists():
        doc = Document(str(TEMPLATE_PATH))
        _style_page_margins(doc)
        _fill_template_placeholders(
            doc, offer, procurement, base_total=base_total, margin_percent=margin_percent
        )
    else:
        doc = Document()
        _style_page_margins(doc)
        _build_document_from_scratch(
            doc, offer, procurement, base_total=base_total, margin_percent=margin_percent
        )

    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in offer.procurement_id)
    filename = f"KP_{safe_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx"
    out_path = OUTPUT_DIR / filename
    doc.save(str(out_path))
    logger.info(f"Commercial offer saved: {out_path}")
    return out_path


def _fill_template_placeholders(
    doc: Document,
    offer: CommercialOffer,
    procurement: Procurement,
    *,
    base_total: float = 0.0,
    margin_percent: float = 0.0,
) -> None:
    """Замена плейсхолдеров вида {{key}} с аккуратным форматированием и удалением пустых примечаний."""
    notes_clean = _clean_optional_text(offer.notes)
    markup_line = _build_markup_line(base_total, offer.total_amount, margin_percent)

    mapping = {
        "{{procurement_id}}": offer.procurement_id,
        "{{procurement_title}}": _format_product_name(offer.procurement_title),
        "{{customer_name}}": _clean_optional_text(offer.customer_name) or "—",
        "{{nmck}}": _format_money(offer.nmck) if offer.nmck is not None else "—",
        "{{total_amount}}": _format_money(offer.total_amount),
        "{{validity_days}}": str(offer.validity_days),
        "{{valid_until}}": (datetime.now() + timedelta(days=offer.validity_days)).strftime("%d.%m.%Y"),
        "{{payment_terms}}": _clean_optional_text(offer.payment_terms) or "—",
        "{{contract_format}}": _clean_optional_text(offer.contract_format) or "—",
        "{{generated_at}}": offer.generated_at.strftime("%d.%m.%Y %H:%M"),
        "{{items_table}}": "",
    }
    if notes_clean is not None:
        mapping["{{notes}}"] = notes_clean
    if markup_line is not None:
        mapping["{{markup_summary}}"] = markup_line

    has_markup_placeholder = any("{{markup_summary}}" in p.text for p in doc.paragraphs)

    def replace_in_paragraph(paragraph: Paragraph) -> None:
        full = paragraph.text
        if "{{notes}}" in full and notes_clean is None:
            _remove_paragraph(paragraph)
            return
        if "{{markup_summary}}" in full and markup_line is None:
            _remove_paragraph(paragraph)
            return

        for run in paragraph.runs:
            for key, val in mapping.items():
                if key in run.text:
                    run.text = run.text.replace(key, str(val))

        if "{{" in paragraph.text and paragraph.runs:
            updated = paragraph.text
            for key, val in mapping.items():
                updated = updated.replace(key, str(val))
            paragraph.runs[0].text = updated
            for run in paragraph.runs[1:]:
                run.text = ""

        # Если шаблон старый (без {{markup_summary}}), вставляем строку наценки сразу после «Итого:»
        if not has_markup_placeholder and "Итого:" in paragraph.text and markup_line:
            p_elem = paragraph._p
            new_p = OxmlElement("w:p")
            p_elem.addnext(new_p)
            markup_para = Paragraph(new_p, paragraph._parent)
            markup_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            markup_para.paragraph_format.space_before = Pt(1)
            markup_para.paragraph_format.space_after = Pt(6)
            _set_run_font(markup_para.add_run(markup_line), size=9.0, color=GREY_TEXT)

    for p in list(doc.paragraphs):
        replace_in_paragraph(p)

    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for p in list(cell.paragraphs):
                    replace_in_paragraph(p)

    _append_items_to_first_table(doc, offer)


def _append_items_to_first_table(doc: Document, offer: CommercialOffer) -> None:
    if not doc.tables:
        return
    table = doc.tables[0]

    # Стилизуем шапку таблицы
    for col_idx, cell in enumerate(table.rows[0].cells):
        align = WD_ALIGN_PARAGRAPH.RIGHT if col_idx in (3, 4) else (
            WD_ALIGN_PARAGRAPH.CENTER if col_idx in (1, 2) else WD_ALIGN_PARAGRAPH.LEFT
        )
        _set_cell_text(
            cell,
            cell.text.strip(),
            bold=True,
            align=align,
            size=9.0,
            color=DARK_TEXT,
            fill_hex="EEF2F6",
        )

    for item in offer.items:
        row = table.add_row()
        cells = row.cells
        values = [
            (_format_product_name(item.product.name), WD_ALIGN_PARAGRAPH.LEFT),
            (_clean_optional_text(item.product.vendor) or "—", WD_ALIGN_PARAGRAPH.CENTER),
            (str(item.quantity), WD_ALIGN_PARAGRAPH.CENTER),
            (_format_money(item.unit_price, with_currency=False), WD_ALIGN_PARAGRAPH.RIGHT),
            (_format_money(item.total_price, with_currency=False), WD_ALIGN_PARAGRAPH.RIGHT),
        ]
        for i, (val, align) in enumerate(values):
            if i < len(cells):
                _set_cell_text(cells[i], val, align=align, size=9.0, color=DARK_TEXT)

    _configure_table_layout(table, TABLE_COLUMN_WIDTHS_CM)


def _build_document_from_scratch(
    doc: Document,
    offer: CommercialOffer,
    procurement: Procurement,
    *,
    base_total: float = 0.0,
    margin_percent: float = 0.0,
) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = Pt(10)

    # Заголовок
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(4)
    _set_run_font(title.add_run("КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ"), size=14.0, bold=True, color=DARK_TEXT)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    meta.paragraph_format.space_after = Pt(8)
    valid_until = (datetime.now() + timedelta(days=offer.validity_days)).strftime("%d.%m.%Y")
    _set_run_font(
        meta.add_run(
            f"от {offer.generated_at.strftime('%d.%m.%Y')}  |  "
            f"Действительно до {valid_until} ({offer.validity_days} дн.)"
        ),
        size=9.0,
        color=GREY_TEXT,
    )
    _add_bottom_border(meta, color_hex="CBD5E1", sz="6")

    # Реквизиты
    for label, value in (
        ("Заказчик: ", _clean_optional_text(offer.customer_name) or "—"),
        (f"Закупка (ID {offer.procurement_id}): ", _format_product_name(offer.procurement_title)),
        ("НМЦК: ", _format_money(offer.nmck) if offer.nmck is not None else "—"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2.5)
        p.paragraph_format.line_spacing = 1.15
        _set_run_font(p.add_run(label), size=9.5, bold=True, color=DARK_TEXT)
        _set_run_font(p.add_run(value), size=9.5, color=DARK_TEXT)

    if procurement.url:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        _set_run_font(p.add_run("Ссылка: "), size=9.0, bold=True, color=GREY_TEXT)
        _set_run_font(p.add_run(procurement.url), size=9.0, color=GREY_TEXT)

    sub = doc.add_paragraph()
    sub.paragraph_format.space_before = Pt(4)
    sub.paragraph_format.space_after = Pt(4)
    _set_run_font(sub.add_run("Предлагаемые позиции:"), size=10.0, bold=True, color=DARK_TEXT)

    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    headers = [
        ("Наименование", WD_ALIGN_PARAGRAPH.LEFT),
        ("Вендор", WD_ALIGN_PARAGRAPH.CENTER),
        ("Кол-во", WD_ALIGN_PARAGRAPH.CENTER),
        ("Цена, ₽", WD_ALIGN_PARAGRAPH.RIGHT),
        ("Сумма, ₽", WD_ALIGN_PARAGRAPH.RIGHT),
    ]
    for i, (h, align) in enumerate(headers):
        _set_cell_text(
            table.rows[0].cells[i],
            h,
            bold=True,
            align=align,
            size=9.0,
            color=DARK_TEXT,
            fill_hex="EEF2F6",
        )

    for item in offer.items:
        row = table.add_row().cells
        row_values = [
            (_format_product_name(item.product.name), WD_ALIGN_PARAGRAPH.LEFT),
            (_clean_optional_text(item.product.vendor) or "—", WD_ALIGN_PARAGRAPH.CENTER),
            (str(item.quantity), WD_ALIGN_PARAGRAPH.CENTER),
            (_format_money(item.unit_price, with_currency=False), WD_ALIGN_PARAGRAPH.RIGHT),
            (_format_money(item.total_price, with_currency=False), WD_ALIGN_PARAGRAPH.RIGHT),
        ]
        for i, (val, align) in enumerate(row_values):
            _set_cell_text(row[i], val, align=align, size=9.0, color=DARK_TEXT)

    _configure_table_layout(table, TABLE_COLUMN_WIDTHS_CM)

    # Итоговая сумма и наценка
    total_p = doc.add_paragraph()
    total_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    total_p.paragraph_format.space_before = Pt(6)
    total_p.paragraph_format.space_after = Pt(2)
    _set_run_font(
        total_p.add_run(f"Итого: {_format_money(offer.total_amount)}"),
        size=11.0,
        bold=True,
        color=DARK_TEXT,
    )

    markup_line = _build_markup_line(base_total, offer.total_amount, margin_percent)
    if markup_line:
        mp = doc.add_paragraph()
        mp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        mp.paragraph_format.space_after = Pt(6)
        _set_run_font(mp.add_run(markup_line), size=9.0, color=GREY_TEXT)

    # Условия и примечания
    for label, value in (
        ("Условия оплаты: ", _clean_optional_text(offer.payment_terms) or "—"),
        ("Формат договора: ", _clean_optional_text(offer.contract_format) or "—"),
    ):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(2.5)
        _set_run_font(p.add_run(label), size=9.5, bold=True, color=DARK_TEXT)
        _set_run_font(p.add_run(value), size=9.5, color=DARK_TEXT)

    notes_clean = _clean_optional_text(offer.notes)
    if notes_clean is not None:
        np = doc.add_paragraph()
        np.paragraph_format.space_after = Pt(4)
        _set_run_font(np.add_run("Примечания: "), size=9.5, bold=True, color=DARK_TEXT)
        _set_run_font(np.add_run(notes_clean), size=9.5, color=DARK_TEXT)

    foot = doc.add_paragraph()
    foot.paragraph_format.space_before = Pt(8)
    _set_run_font(
        foot.add_run(
            "Цены указаны ориентировочно по каталогу Softline / прайсу поставщика. "
            "Финальные условия согласуются менеджером перед подачей."
        ),
        size=8.5,
        color=GREY_TEXT,
    )
