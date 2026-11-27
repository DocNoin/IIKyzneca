"""Создаёт templates/commercial_offer.docx по макету КП ПАО «Софтлайн» (PDF).

Запуск из корня проекта:  python templates/build_template.py

Исходный PDF-макет не изменяется. Печать и подпись из PDF намеренно не
воспроизводятся: их ставит менеджер вручную.

Плейсхолдеры вида {{name}} заменяет services/document_generator.py.
Если организаторы дадут официальный .docx, сохраните эти плейсхолдеры в нём
или поправьте словарь подстановок в document_generator.py.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

HERE = Path(__file__).resolve().parent
LOGO_PATH = HERE / "softline_logo.jpg"
OUTPUT_PATH = HERE / "commercial_offer.docx"

FONT_NAME = "Arial"
GREY = RGBColor(0x4B, 0x55, 0x63)
DARK = RGBColor(0x1F, 0x29, 0x37)
ACCENT = RGBColor(0xB9, 0x1C, 0x1C)  # фирменный красный акцент Softline

# Поля A4: 21.0 - 1.5 - 1.5 = 18.0 см полезной ширины
# Ширины колонок таблицы в сантиметрах (в сумме 18.0 см)
TABLE_COLUMN_WIDTHS_CM = (2.5, 7.0, 1.6, 2.2, 2.3, 2.4)
TABLE_WIDTH_CM = sum(TABLE_COLUMN_WIDTHS_CM)


def _set_font(run, size: float = 10, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    # Заставляем Word и LibreOffice использовать Arial и для кириллицы.
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), FONT_NAME)
    rfonts.set(qn("w:hAnsi"), FONT_NAME)
    rfonts.set(qn("w:cs"), FONT_NAME)
    rfonts.set(qn("w:eastAsia"), FONT_NAME)


def _para(container, text: str = "", *, align=None, size: float = 10,
          bold: bool = False, color: RGBColor | None = None,
          space_before: float = 0, space_after: float = 3,
          line_spacing: float = 1.15) -> Paragraph:
    """Добавляет абзац с одним run. Текст может содержать плейсхолдеры."""
    paragraph = container.add_paragraph()
    if text:
        _set_font(paragraph.add_run(text), size=size, bold=bold, color=color)
    if align is not None:
        paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(space_before)
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.line_spacing = line_spacing
    return paragraph


def _labelled(container, label: str, placeholder: str, *, align=None,
              size: float = 9.5, space_after: float = 2.5,
              bold_label: bool = False, suffix: str = "") -> Paragraph:
    """Абзац «Подпись: {{плейсхолдер}}» — подпись и значение в разных run."""
    paragraph = _para(container, align=align, size=size, space_after=space_after)
    _set_font(paragraph.add_run(label), size=size, bold=bold_label, color=DARK if bold_label else None)
    _set_font(paragraph.add_run(placeholder), size=size)
    if suffix:
        _set_font(paragraph.add_run(suffix), size=size)
    return paragraph


def _add_bottom_border(paragraph: Paragraph, color_hex: str = "D1D5DB", sz: str = "6") -> None:
    ppr = paragraph._p.get_or_add_pPr()
    pbdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="6" w:color="{color_hex}"/>'
        f'</w:pBdr>'
    )
    ppr.append(pbdr)


def _set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def _set_cell_margins(cell, top: int = 90, bottom: int = 90, left: int = 110, right: int = 110) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tc_pr.append(tc_mar)


def _set_table_borders(table, color_hex: str = "CBD5E1", sz: str = "4") -> None:
    tbl_pr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'  <w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
        f'  <w:bottom w:val="single" w:sz="8" w:space="0" w:color="94A3B8"/>'
        f'  <w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
        f'  <w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
        f'  <w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
        f'  <w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
        f'</w:tblBorders>'
    )
    tbl_pr.append(borders)


def _set_fixed_table_layout(table, widths_cm: tuple[float, ...]) -> None:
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

    for row in table.rows:
        for col_index, width in enumerate(widths_cm):
            cell = row.cells[col_index]
            cell.width = Cm(width)
            tc_pr = cell._tc.get_or_add_tcPr()
            old_w = tc_pr.find(qn("w:tcW"))
            if old_w is not None:
                tc_pr.remove(old_w)
            col_dxa = int(round(width * 567))
            tc_pr.append(parse_xml(f'<w:tcW {nsdecls("w")} w:w="{col_dxa}" w:type="dxa"/>'))


def _set_cell(cell, text: str, *, bold: bool = False,
              align=WD_ALIGN_PARAGRAPH.CENTER, size: float = 9,
              color: RGBColor | None = None, fill_hex: str | None = None) -> None:
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if fill_hex:
        _set_cell_shading(cell, fill_hex)
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.15
    if text:
        _set_font(paragraph.add_run(text), size=size, bold=bold, color=color)


def _build_offer_table(doc: Document) -> None:
    """Таблица позиций: заголовок, одна пустая строка-образец и строка «Итого»."""
    headers = ("Артикул", "Наименование", "Кол-во", "Цена, руб.", "Сумма, руб.", "В т.ч. НДС, руб.")
    table = doc.add_table(rows=3, cols=len(headers))
    table.style = doc.styles["Table Grid"]
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _set_table_borders(table)

    # Заголовок таблицы (повторяется на каждой странице)
    header_tr = table.rows[0]._tr
    header_tr_pr = header_tr.get_or_add_trPr()
    header_tr_pr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    header_tr_pr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))

    for col_index, header in enumerate(headers):
        _set_cell(
            table.rows[0].cells[col_index],
            header,
            bold=True,
            size=8.5,
            color=DARK,
            fill_hex="EEF2F6",
        )

    # Строка 1 — пустой образец, по которому генератор копирует позиции.
    table.rows[1]._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
    for cell in table.rows[1].cells:
        _set_cell(cell, "")

    # Строка «Итого»
    table.rows[2]._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
    _set_cell(table.rows[2].cells[0], "", fill_hex="F8FAFC")
    _set_cell(table.rows[2].cells[1], "Итого", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT, color=DARK, fill_hex="F8FAFC")
    for col_index in (2, 3, 4, 5):
        align = WD_ALIGN_PARAGRAPH.RIGHT if col_index in (3, 4, 5) else WD_ALIGN_PARAGRAPH.CENTER
        _set_cell(table.rows[2].cells[col_index], "", bold=True, align=align, color=DARK, fill_hex="F8FAFC")

    _set_fixed_table_layout(table, TABLE_COLUMN_WIDTHS_CM)


def _add_footer(doc: Document) -> None:
    footer = doc.sections[0].footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(1)
    _set_font(paragraph.add_run("We know we can"), size=10.5, color=GREY)
    line = footer.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    line.paragraph_format.space_before = Pt(0)
    _set_font(line.add_run("Digital Transformation and Cybersecurity Solution Service Provider"),
              size=8, color=GREY)


def build_template(output_path: Path = OUTPUT_PATH) -> Path:
    doc = Document()

    # Поля страницы A4 (18.0 см полезной ширины)
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.top_margin = Cm(1.4)
    section.bottom_margin = Cm(1.4)
    section.left_margin = Cm(1.5)
    section.right_margin = Cm(1.5)

    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = Pt(10)

    # Шапка: логотип и реквизиты компании
    logo_paragraph = doc.add_paragraph()
    logo_paragraph.add_run().add_picture(str(LOGO_PATH), width=Cm(4.2))
    logo_paragraph.paragraph_format.space_before = Pt(0)
    logo_paragraph.paragraph_format.space_after = Pt(4)

    _para(doc, "ПАО «Софтлайн»", size=9.5, bold=True, color=DARK, space_after=1)
    _para(
        doc,
        "119021, г. Москва, ул. Льва Толстого, д. 5, стр. 1, этаж 3, помещ. 1, ком. №2, 2а (а-311)",
        size=8.5,
        color=GREY,
        space_after=0.5,
    )
    _para(doc, "Тел.: +7 495 232 00 23  |  info@softline.com  |  www.softline.ru",
          size=8.5, color=GREY, space_after=4)
    divider_p = _para(doc, "", size=4, space_after=8)
    _add_bottom_border(divider_p, color_hex="CBD5E1", sz="6")

    # Реквизиты адресата и номер/дата — справа, аккуратным блоком
    right = WD_ALIGN_PARAGRAPH.RIGHT
    _labelled(doc, "Куда: ", "{{customer_name}}", align=right, size=9.5, space_after=1.5, bold_label=True)
    _labelled(doc, "ИНН заказчика: ", "{{customer_inn}}", align=right, size=9.5, space_after=1.5, bold_label=True)
    number_line = _para(doc, align=right, size=9.5, space_after=10)
    _set_font(number_line.add_run("Исх. № "), size=9.5, bold=True, color=DARK)
    _set_font(number_line.add_run("{{offer_number}}"), size=9.5)
    _set_font(number_line.add_run(" от "), size=9.5)
    _set_font(number_line.add_run("{{offer_date}}"), size=9.5)

    # Заголовок документа
    _para(
        doc,
        "КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ",
        align=WD_ALIGN_PARAGRAPH.CENTER,
        size=13,
        bold=True,
        color=DARK,
        space_before=2,
        space_after=4,
    )
    _para(doc, "Уважаемый заказчик!", align=WD_ALIGN_PARAGRAPH.CENTER, size=10, color=GREY, space_after=8)
    _para(
        doc,
        "ПАО «Софтлайн» предлагает Вашему вниманию коммерческое предложение на следующих условиях:",
        size=9.5,
        space_after=3,
    )
    _para(
        doc,
        "Предложение подготовлено в ответ на закупку № {{procurement_number}}: «{{procurement_title}}».",
        size=9.5,
        space_after=8,
    )

    # Таблица позиций (doc.tables[0])
    _build_offer_table(doc)

    # Итоговая сводка и наценка (управляется generator'ом)
    _para(doc, "{{total_summary}}", align=WD_ALIGN_PARAGRAPH.RIGHT, size=9.5, bold=True, color=DARK, space_before=6, space_after=2)
    _para(doc, "{{markup_summary}}", align=WD_ALIGN_PARAGRAPH.RIGHT, size=9, color=GREY, space_after=6)

    # Условия КП
    _para(
        doc,
        "Цена указана с учётом всех налогов, сборов и других обязательных платежей.",
        size=9,
        color=GREY,
        space_after=4,
    )
    _labelled(doc, "Условия оплаты: ", "{{payment_terms}}", size=9.5, space_after=2, bold_label=True, suffix=".")
    _labelled(doc, "Срок поставки: ", "{{delivery_term}}", size=9.5, space_after=2, bold_label=True, suffix=".")
    _labelled(
        doc,
        "Срок действия коммерческого предложения: ",
        "до {{valid_until}}",
        size=9.5,
        space_after=2,
        bold_label=True,
        suffix=".",
    )
    _labelled(doc, "Примечания: ", "{{notes}}", size=9.5, space_after=4, bold_label=True)

    # Подпись и реквизиты подписанта
    _para(doc, "", space_after=14)
    sign_para = _para(doc, "", size=9.5, space_after=2)
    _add_bottom_border(sign_para, color_hex="E2E8F0", sz="4")
    _para(doc, "{{signer_name}}", size=10, bold=True, color=DARK, space_before=6, space_after=1)
    _para(doc, "{{signer_position}}", size=9.5, color=GREY, space_after=14)
    _para(doc, "Подпись: ______________________        М.П. [печать организации]", size=9.5, color=DARK, space_after=4)

    _add_footer(doc)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path


if __name__ == "__main__":
    path = build_template()
    print(f"Шаблон создан: {path}")
