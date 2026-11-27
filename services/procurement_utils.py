"""Бизнес-логика по закупкам: разбор значений, фильтры, сводка и форматирование.

Модуль не зависит от Streamlit, поэтому его можно тестировать отдельно.
Неизвестные значения (цена, дата, ИНН) не подменяются выдуманными:
они остаются None и отображаются как «не указана».
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd

from services.config import FIT_THRESHOLD

STATUS_LABELS: dict[str, str] = {
    "new": "Новая",
    "in_work": "В работе",
    "offer_prepared": "КП подготовлено",
    "skipped": "Пропущена",
    "won": "Выиграна",
    "lost": "Проиграна",
}

PRIORITY_LABELS: dict[str, str] = {
    "high": "Высокий",
    "medium": "Средний",
    "low": "Низкий",
}

_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%Y-%m-%dT%H:%M:%S")


def to_float(value: Any) -> Optional[float]:
    """Превращает значение в float. Пустые, NaN и нечисловые значения → None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".").strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            return None
    return None if math.isnan(number) else number


def clean_text(value: Any) -> Optional[str]:
    """Возвращает очищенную строку или None для пустых значений и NaN."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    return text or None


def parse_date(value: Any) -> Optional[date]:
    """Разбирает дату из ISO (YYYY-MM-DD) или ДД.ММ.ГГГГ. Иначе возвращает None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def format_money(value: Optional[float], *, with_currency: bool = True) -> str:
    """Форматирует сумму: 1250000 → «1 250 000,00 ₽». None → «не указана»."""
    if value is None:
        return "не указана"
    text = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{text} ₽" if with_currency else text


def format_date(value: Any) -> str:
    """Форматирует дату как ДД.ММ.ГГГГ. Неизвестная дата → «не указана»."""
    parsed = parse_date(value)
    return parsed.strftime("%d.%m.%Y") if parsed else "не указана"


def is_suitable(procurement: dict[str, Any]) -> bool:
    """Закупка подходит, если оценка соответствия не ниже FIT_THRESHOLD."""
    fit = to_float(procurement.get("fit_score"))
    return fit is not None and fit >= FIT_THRESHOLD


def summarize(procurements: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Считает показатели для дашборда."""
    items = list(procurements)
    suitable = [p for p in items if is_suitable(p)]
    suitable_prices = [to_float(p.get("price")) for p in suitable]
    known_prices = [price for price in suitable_prices if price is not None]
    return {
        "total": len(items),
        "suitable": len(suitable),
        "high_priority": sum(1 for p in items if p.get("priority") == "high"),
        "suitable_sum": sum(known_prices),
        "suitable_without_price": len(suitable) - len(known_prices),
    }


def recent(procurements: Iterable[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    """Последние найденные закупки по дате публикации. Без даты — в конце списка."""
    items = list(procurements)
    dated = [p for p in items if parse_date(p.get("published_at")) is not None]
    undated = [p for p in items if parse_date(p.get("published_at")) is None]
    # Новые закупки выше; закупки без даты публикации — в конце.
    dated.sort(key=lambda p: parse_date(p.get("published_at")), reverse=True)
    return (dated + undated)[:limit]


def apply_filters(
    procurements: Iterable[dict[str, Any]],
    *,
    price_range: Optional[tuple[float, float]] = None,
    deadline_until: Optional[date] = None,
    has_tz: str = "Любое",
    min_fit: float = 0.0,
) -> list[dict[str, Any]]:
    """Фильтрует закупки.

    Правило для неизвестных значений: закупка без цены или срока не скрывается
    молча, а остаётся в списке и помечается «не указана».
    """
    result: list[dict[str, Any]] = []
    for p in procurements:
        price = to_float(p.get("price"))
        if price_range is not None and price is not None:
            low, high = price_range
            if not (low <= price <= high):
                continue

        if deadline_until is not None:
            deadline = parse_date(p.get("deadline"))
            if deadline is not None and deadline > deadline_until:
                continue

        if has_tz != "Любое":
            tz_flag = p.get("has_tz")
            if tz_flag is not None:
                if has_tz == "Есть" and not tz_flag:
                    continue
                if has_tz == "Нет" and tz_flag:
                    continue

        fit = to_float(p.get("fit_score"))
        if fit is not None and fit < min_fit:
            continue

        result.append(p)
    return result


def to_table(procurements: Iterable[dict[str, Any]]) -> pd.DataFrame:
    """Таблица закупок для st.dataframe. Цена и срок остаются числом и датой для сортировки."""
    rows = []
    for p in procurements:
        has_tz = p.get("has_tz")
        rows.append(
            {
                "Номер": clean_text(p.get("number")) or "б/н",
                "Название": clean_text(p.get("title")) or "без названия",
                "Заказчик": clean_text(p.get("customer")) or "не указан",
                "Цена, руб.": to_float(p.get("price")),
                "Срок подачи": parse_date(p.get("deadline")),
                "ТЗ": "Нет данных" if has_tz is None else ("Есть" if has_tz else "Нет"),
                "Оценка соответствия": to_float(p.get("fit_score")),
                "Статус": STATUS_LABELS.get(p.get("status", ""), "Не указан"),
            }
        )
    return pd.DataFrame(rows)
