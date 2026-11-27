"""Проверки основного сценария без Backend и без браузера.

Запуск из корня проекта:  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from docx import Document  # noqa: E402

from services.catalog import load_catalog, match_products, search_products  # noqa: E402
from services.config import DEMO_PROCUREMENTS_PATH, PRODUCTS_PATH, TEMPLATE_PATH  # noqa: E402
from services.document_generator import (  # noqa: E402
    MANUAL_FIELD,
    OfferDetails,
    OfferLine,
    calculate_totals,
    calculate_vat,
    fill_template,
    make_output_path,
)
from services.procurement_utils import (  # noqa: E402
    apply_filters,
    format_money,
    recent,
    summarize,
    to_float,
)
from frontend.api import load_procurements, BackendClient  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CatalogTests(unittest.TestCase):
    def test_catalog_loads_and_keeps_unknown_prices_as_none(self) -> None:
        products = load_catalog(PRODUCTS_PATH)
        self.assertGreater(len(products), 0)
        self.assertTrue(all(p.price is None for p in products), "В демо-каталоге цены не выдуманы")

    def test_missing_catalog_returns_empty_list(self) -> None:
        self.assertEqual(load_catalog(Path("/nonexistent/products.json")), [])

    def test_search_finds_antivirus_first(self) -> None:
        matches = search_products("антивирусное программное обеспечение")
        self.assertTrue(matches)
        self.assertIn("Антивирус", matches[0].product.name)
        scores = [m.score for m in matches]
        self.assertEqual(scores, sorted(scores, reverse=True), "Результаты отсортированы по совпадению")
        self.assertTrue(all(0 <= s <= 100 for s in scores))

    def test_match_products_uses_item_quantities(self) -> None:
        procurement = json.loads(DEMO_PROCUREMENTS_PATH.read_text(encoding="utf-8"))["procurements"][0]
        matches = match_products(procurement)
        self.assertTrue(matches)
        top = matches[0]
        self.assertIn("Антивирус", top.product.name)
        self.assertEqual(top.quantity, 120.0)

    def test_yo_letter_is_normalized(self) -> None:
        self.assertTrue(search_products("учёт"))


class ProcurementUtilsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = json.loads(DEMO_PROCUREMENTS_PATH.read_text(encoding="utf-8"))["procurements"]

    def test_summary_counts(self) -> None:
        stats = summarize(self.data)
        self.assertEqual(stats["total"], 6)
        # Подходящие: fit >= 60 → demo_001 (86), demo_002 (72), demo_005 (79), demo_006 (65)
        self.assertEqual(stats["suitable"], 4)
        self.assertEqual(stats["high_priority"], 2)
        # Подходящие без цены: demo_002 и demo_006
        self.assertEqual(stats["suitable_without_price"], 2)
        self.assertAlmostEqual(stats["suitable_sum"], 1250000.0 + 3400000.0)

    def test_filter_by_tz_and_fit(self) -> None:
        with_tz = apply_filters(self.data, has_tz="Есть")
        self.assertTrue(all(p["has_tz"] for p in with_tz))
        high_fit = apply_filters(self.data, min_fit=80)
        self.assertEqual({p["id"] for p in high_fit}, {"demo_001"})

    def test_unknown_price_is_not_hidden_by_price_filter(self) -> None:
        result = apply_filters(self.data, price_range=(0.0, 100.0))
        ids = {p["id"] for p in result}
        self.assertIn("demo_002", ids, "Закупка без цены не должна молча скрываться")

    def test_deadline_filter(self) -> None:
        result = apply_filters(self.data, deadline_until=date(2026, 12, 1))
        ids = {p["id"] for p in result}
        self.assertNotIn("demo_001", ids)  # срок 10.12.2026
        self.assertIn("demo_006", ids)     # срок 01.12.2026

    def test_recent_is_sorted_by_publication(self) -> None:
        latest = recent(self.data, limit=2)
        self.assertEqual(latest[0]["id"], "demo_006")  # опубликована 26.11.2026

    def test_format_money(self) -> None:
        self.assertEqual(format_money(1250000.0), "1 250 000,00 ₽")
        self.assertEqual(format_money(None), "не указана")
        self.assertEqual(to_float("1 250,5"), 1250.5)
        self.assertIsNone(to_float("abc"))


class DocumentGeneratorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.out_dir = Path(self.tmp.name)
        self.procurement = {
            "id": "demo_001",
            "number": "DEMO-2026-001",
            "title": "Поставка лицензий антивирусного ПО",
            "customer": "Демо-заказчик 1",
            "customer_inn": None,
        }

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_template_is_not_modified(self) -> None:
        before = _sha256(TEMPLATE_PATH)
        fill_template(self.procurement, [OfferLine("Тест", quantity=1, unit_price=10)],
                      self.out_dir / "a.docx")
        self.assertEqual(before, _sha256(TEMPLATE_PATH))

    def test_totals_are_calculated(self) -> None:
        lines = [OfferLine("A", quantity=3, unit_price=100.0), OfferLine("B", quantity=2, unit_price=50.5)]
        total, complete = calculate_totals(lines)
        self.assertEqual(total, 401.0)
        self.assertTrue(complete)

    def test_incomplete_totals_are_marked(self) -> None:
        lines = [OfferLine("A", quantity=3, unit_price=100.0), OfferLine("B", quantity=2, unit_price=None)]
        total, complete = calculate_totals(lines)
        self.assertEqual(total, 300.0)
        self.assertFalse(complete)

    def test_vat_is_included_in_price(self) -> None:
        # 1200 руб. с НДС 20% → 200 руб. НДС
        self.assertEqual(calculate_vat(1200.0, 20.0), 200.0)
        self.assertIsNone(calculate_vat(1200.0, None))

    def test_generated_document_contents(self) -> None:
        lines = [
            OfferLine("Антивирусное ПО", article=None, quantity=120, unit="шт.", unit_price=10000.0),
            OfferLine("Поддержка", article="ART-1", quantity=1, unit="услуга", unit_price=None),
        ]
        details = OfferDetails(customer_name="Демо-заказчик 1", offer_date=date(2026, 11, 27),
                               payment_terms="Постоплата", valid_until=date(2026, 12, 27))
        path = fill_template(self.procurement, lines, self.out_dir / "offer.docx", details)
        doc = Document(str(path))

        full_text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("Демо-заказчик 1", full_text)
        self.assertIn("DEMO-2026-001", full_text)
        self.assertIn("27.11.2026", full_text)
        self.assertIn("27.12.2026", full_text)
        self.assertIn("Постоплата", full_text)
        self.assertIn(MANUAL_FIELD, full_text, "Незаполненные поля помечены")
        self.assertNotIn("{{", full_text, "Плейсхолдеры заменены")

        table = doc.tables[0]
        self.assertEqual(len(table.rows), 1 + len(lines) + 1)  # заголовок + позиции + итого
        first_row = [c.text for c in table.rows[1].cells]
        self.assertEqual(first_row[0], MANUAL_FIELD)         # артикул неизвестен
        self.assertEqual(first_row[4], "1 200 000,00")       # 120 × 10 000
        second_row = [c.text for c in table.rows[2].cells]
        self.assertEqual(second_row[3], MANUAL_FIELD)        # цена не указана
        total_row = [c.text for c in table.rows[-1].cells]
        self.assertIn("Итого", total_row[1])
        self.assertIn("не по всем позициям", total_row[4])

    def test_output_file_name(self) -> None:
        path = make_output_path(self.procurement, self.out_dir, now=datetime(2026, 11, 27, 15, 30, 0))
        self.assertEqual(path.name, "KP_DEMO-2026-001_20261127_153000.docx")


    def test_table_width_and_column_widths(self) -> None:
        from services.document_generator import TABLE_COLUMN_WIDTHS_CM
        lines = [OfferLine("Тест", article="ART-1", quantity=1, unit_price=100.0)]
        path = fill_template(self.procurement, lines, self.out_dir / "widths.docx")
        doc = Document(str(path))
        table = doc.tables[0]
        self.assertFalse(table.autofit)
        actual_cm = [round(c.width.cm, 2) for c in table.rows[1].cells]
        self.assertEqual(actual_cm, list(TABLE_COLUMN_WIDTHS_CM))
        self.assertAlmostEqual(sum(actual_cm), 18.0, places=1)

    def test_long_names_are_normalized_and_breakable(self) -> None:
        long_name = "Сервер\n  стоечный\tModel_SuperLongUnbrokenToken/Part-1234567890"
        lines = [OfferLine(long_name, article="ART-LONG", quantity=1, unit_price=1000.0)]
        path = fill_template(self.procurement, lines, self.out_dir / "long_name.docx")
        doc = Document(str(path))
        cell_text = doc.tables[0].rows[1].cells[1].text
        self.assertNotIn("\n", cell_text)
        self.assertIn("\u200b", cell_text)

    def test_notes_string_or_empty_is_removed_and_real_notes_kept(self) -> None:
        lines = [OfferLine("Товар", article="A1", quantity=1, unit_price=500.0)]
        for empty_notes in (None, "", "   ", "string", "String"):
            details = OfferDetails(notes=empty_notes)
            path = fill_template(self.procurement, lines, self.out_dir / "no_notes.docx", details)
            doc = Document(str(path))
            full_text = "\n".join(par.text for par in doc.paragraphs)
            self.assertNotIn("Примечания:", full_text)
            self.assertNotIn("string", full_text.lower())

        details_with_notes = OfferDetails(notes="Доставка до склада заказчика включена.")
        path = fill_template(self.procurement, lines, self.out_dir / "with_notes.docx", details_with_notes)
        doc = Document(str(path))
        full_text = "\n".join(par.text for par in doc.paragraphs)
        self.assertIn("Примечания: Доставка до склада заказчика включена.", full_text)

    def test_markup_calculation_and_display(self) -> None:
        lines = [
            OfferLine("Позиция 1", article="A1", quantity=2, unit_price=1000.0),
            OfferLine("Позиция 2", article="A2", quantity=1, unit_price=500.0),
        ]
        total, complete = calculate_totals(lines, markup_percent=15.0)
        self.assertEqual(total, 2875.0)
        self.assertTrue(complete)

        details = OfferDetails(markup_percent=15.0, vat_rate=20.0)
        path = fill_template(self.procurement, lines, self.out_dir / "markup.docx", details)
        doc = Document(str(path))
        table = doc.tables[0]
        self.assertEqual(table.rows[1].cells[3].text, "1 150,00")
        self.assertEqual(table.rows[1].cells[4].text, "2 300,00")
        self.assertEqual(table.rows[-1].cells[4].text, "2 875,00")
        full_text = "\n".join(par.text for par in doc.paragraphs)
        self.assertIn("Итоговая стоимость: 2 875,00 ₽", full_text)
        self.assertIn("Наценка: 15%", full_text)

class ApiTests(unittest.TestCase):
    def test_demo_mode_works_without_backend(self) -> None:
        result = load_procurements(use_backend=False)
        self.assertEqual(result.source, "demo")
        self.assertEqual(len(result.procurements), 6)

    def test_unreachable_backend_falls_back_to_demo(self) -> None:
        client = BackendClient("http://127.0.0.1:9", timeout=0.5)  # порт без сервиса
        result = load_procurements(use_backend=True, client=client)
        self.assertEqual(result.source, "demo")
        self.assertIsNotNone(result.warning)
        self.assertTrue(result.procurements)


if __name__ == "__main__":
    unittest.main()
