"""
Формирование структурированных отчётов.
"""

import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from backend.schemas import Procurement, ReportSummary


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"
OUTPUT_DIR.mkdir(exist_ok=True)


def build_summary(procurements: List[Procurement]) -> ReportSummary:
    suitable = [p for p in procurements if p.is_suitable]
    high = [p for p in procurements if p.priority == "high"]
    medium = [p for p in procurements if p.priority == "medium"]
    low = [p for p in procurements if p.priority == "low"]

    return ReportSummary(
        total_found=len(procurements),
        suitable_count=len(suitable),
        high_priority=len(high),
        medium_priority=len(medium),
        low_priority=len(low),
        procurements=procurements,
    )


def save_json_report(summary: ReportSummary, filename: Optional[str] = None) -> Path:
    if not filename:
        filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    path = OUTPUT_DIR / filename

    data = {
        "generated_at": summary.generated_at.isoformat(),
        "total_found": summary.total_found,
        "suitable_count": summary.suitable_count,
        "high_priority": summary.high_priority,
        "medium_priority": summary.medium_priority,
        "low_priority": summary.low_priority,
        "procurements": [p.model_dump(mode="json") for p in summary.procurements],
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)

    return path


def save_excel_report(summary: ReportSummary, filename: Optional[str] = None) -> Path:
    """Простой Excel-отчёт через pandas (если установлен)."""
    try:
        import pandas as pd
    except ImportError:
        raise RuntimeError("pandas не установлен. Добавьте в requirements.txt")

    if not filename:
        filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    path = OUTPUT_DIR / filename

    rows = []
    for p in summary.procurements:
        rows.append({
            "ID": p.id,
            "Название": p.title,
            "Заказчик": p.customer_name,
            "НМЦК": p.nmck,
            "Срок подачи": p.application_deadline.isoformat() if p.application_deadline else None,
            "Score": p.score,
            "Приоритет": p.priority,
            "Подходит": "Да" if p.is_suitable else "Нет",
            "Ключевые слова": ", ".join(p.keywords_matched or []),
            "Ссылка": p.url,
            "Площадка": p.platform,
            "ТЗ": "Есть" if p.has_tz else ("Нет" if p.has_tz is False else "Неизвестно"),
            "Условия оплаты": p.payment_terms,
        })

    df = pd.DataFrame(rows)
    df.to_excel(path, index=False, engine="openpyxl")
    return path


def print_console_report(summary: ReportSummary) -> None:
    print("=" * 60)
    print(f"ОТЧЁТ ПО ЗАКУПКАМ  |  {summary.generated_at.strftime('%d.%m.%Y %H:%M')}")
    print("=" * 60)
    print(f"Всего найдено:     {summary.total_found}")
    print(f"Подходящих:        {summary.suitable_count}")
    print(f"  high priority:   {summary.high_priority}")
    print(f"  medium priority: {summary.medium_priority}")
    print(f"  low priority:    {summary.low_priority}")
    print("-" * 60)

    for i, p in enumerate(summary.procurements[:15], 1):
        mark = "✅" if p.is_suitable else "  "
        print(f"{mark} {i:2}. [{p.priority or '?' :6}] {p.score or 0:5.1f} | {p.title[:70]}")
        if p.nmck:
            print(f"       НМЦК: {p.nmck:,.0f} ₽  |  {p.customer_name or '—'}")
    print("=" * 60)
