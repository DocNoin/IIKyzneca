"""Создаёт templates/commercial_offer.docx по макету КП ПАО «Софтлайн» (PDF).

Запуск из корня проекта:  python templates/build_template.py

Исходный PDF-макет не изменяется. Печать и подпись из PDF намеренно не
воспроизводятся: их ставит менеджер вручную.

Плейсхолдеры вида {{name}} заменяет services/document_generator.py.
Если организаторы дадут официальный .docx, сохраните эти плейсхолдеры в нём
или поправьте словарь подстановок в document_generator.py.

Дополнения относительно PDF (которых в макете не было): строка о закупке,
строка с ИНН заказчика, подпись-поле и текст «Digital Transformation...» в подвале.
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

HERE = Path(__file__).resolve().parent
LOGO_PATH = HERE / "softline_logo.jpg"
OUTPUT_PATH = HERE / "commercial_offer.docx"

FONT_NAME = "Arial"
GREY = RGBColor(0x40, 0x40, 0x40)
# Ширины колонок таблицы в сантиметрах (в сумме 18 см = A4 минус поля)
TABLE_COLUMN_WIDTHS_CM = (2.6, 6.4, 1.8, 2.4, 2.4, 2.4)


def _set_font(run, size: float = 10, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    # Заставляем Word использовать Arial и для кириллицы.
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME)


def _para(container, text: str = "", *, align=None, size: float = 10,
          bold: bool = False, color: RGBColor | None = None,
          space_after: float = 2) -> Paragraph:
    """Добавляет абзац с одним run. Текст может содержать плейсхолдеры."""
    paragraph = container.add_paragraph()
    if text:
        _set_font(paragraph.add_run(text), size=size, bold=bold, color=color)
    if align is not None:
        paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(space_after)
    paragraph.paragraph_format.space_before = Pt(0)
    return paragraph


def _labelled(container, label: str, placeholder: str, *, align=None) -> Paragraph:
    """Абзац «Подпись: {{плейсхолдер}}» — подпись и значение в разных run."""
    paragraph = _para(container, align=align)
    _set_font(paragraph.add_run(label), size=10)
    _set_font(paragraph.add_run(placeholder), size=10)
    return paragraph


def _set_cell(cell, text: str, *, bold: bool = False,
              align=WD_ALIGN_PARAGRAPH.CENTER, size: float = 9) -> None:
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_after = Pt(0)
    if text:
        _set_font(paragraph.add_run(text), size=size, bold=bold)


def _build_offer_table(doc: Document) -> None:
    """Таблица позиций: заголовок, одна пустая строка-образец и строка «Итого»."""
    headers = ("Артикул", "Наименование", "Кол-во", "Цена, руб.", "Сумма, руб.", "В т.ч. НДС, руб.")
    table = doc.add_table(rows=3, cols=len(headers))
    table.style = doc.styles["Table Grid"]
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    for col_index, header in enumerate(headers):
        _set_cell(table.rows[0].cells[col_index], header, bold=True)

    # Строка 1 — пустой образец, по которому генератор копирует позиции.
    # Плейсхолдеры в ней не нужны: значения пишутся напрямую.
    for cell in table.rows[1].cells:
        _set_cell(cell, "")

    _set_cell(table.rows[2].cells[0], "")
    _set_cell(table.rows[2].cells[1], "Итого", bold=True)
    for col_index in (2, 3, 4, 5):
        _set_cell(table.rows[2].cells[col_index], "")

    for row in table.rows:
        for col_index, width in enumerate(TABLE_COLUMN_WIDTHS_CM):
            row.cells[col_index].width = Cm(width)
    # Для корректной ширины в Word задаём ширины колонок таблицы.
    for col_index, width in enumerate(TABLE_COLUMN_WIDTHS_CM):
        table.columns[col_index].width = Cm(width)


def _add_footer(doc: Document) -> None:
    footer = doc.sections[0].footer
    paragraph = footer.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(paragraph.add_run("We know we can"), size=11, color=GREY)
    line = footer.add_paragraph()
    line.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_font(line.add_run("Digital Transformation and Cybersecurity Solution Service Provider"),
              size=8, color=GREY)


def build_template(output_path: Path = OUTPUT_PATH) -> Path:
    doc = Document()

    # Поля страницы A4
    section = doc.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(1.5)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(1.5)

    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = Pt(10)

    # Шапка: логотип и реквизиты компании
    logo_paragraph = doc.add_paragraph()
    logo_paragraph.add_run().add_picture(str(LOGO_PATH), width=Cm(4.5))
    logo_paragraph.paragraph_format.space_after = Pt(4)

    for line in (
        "119021, город Москва, ул Льва Толстого, д. 5 стр. 1, этаж 3, помещ. 1, ком. №2, 2а (а-311)",
        "Т +7 495 232 00 23 | info@softline.com",
        "www.softline.ru | www.softline.com",
    ):
        _para(doc, line, size=8.5, color=GREY, space_after=0)

    # Реквизиты адресата и номер/дата — справа
    right = WD_ALIGN_PARAGRAPH.RIGHT
    _para(doc, "", space_after=10)
    _labelled(doc, "Куда: ", "{{customer_name}}", align=right)
    _labelled(doc, "ИНН заказчика: ", "{{customer_inn}}", align=right)
    number_line = _para(doc, align=right)
    _set_font(number_line.add_run("Исх. № "), size=10)
    _set_font(number_line.add_run("{{offer_number}}"), size=10)
    _set_font(number_line.add_run(" от "), size=10)
    _set_font(number_line.add_run("{{offer_date}}"), size=10)

    _para(doc, "", space_after=14)
    _para(doc, "Уважаемый заказчик!", align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)
    _para(doc, "ПАО «Софтлайн» предлагает Вашему вниманию коммерческое предложение "
               "на следующих условиях:", space_after=4)
    # Строка о закупке добавлена относительно PDF-макета — нужна по ТЗ.
    _para(doc, "Предложение подготовлено в ответ на закупку № {{procurement_number}}: "
               "«{{procurement_title}}».", space_after=8)

    _build_offer_table(doc)

    _para(doc, "", space_after=6)
    _para(doc, "Цена указана с учетом всех налогов, сборов, и других обязательных платежей.",
          size=9, space_after=2)
    _labelled(doc, "Условия оплаты: ", "{{payment_terms}}.")
    _labelled(doc, "Срок поставки: ", "{{delivery_term}}.")
    _labelled(doc, "Срок действия коммерческого предложения - до ", "{{valid_until}}.")

    _para(doc, "", space_after=36)
    _para(doc, "{{signer_name}}", space_after=0)
    _para(doc, "{{signer_position}}", space_after=18)
    _para(doc, "Подпись: ______________________      М.П. [печать организации]", size=9)

    _add_footer(doc)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)
    return output_path


if __name__ == "__main__":
    path = build_template()
    print(f"Шаблон создан: {path}")
