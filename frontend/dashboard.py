"""Главная страница: ключевые показатели по найденным закупкам."""
from __future__ import annotations

from typing import Any

import streamlit as st

from procurements import TABLE_COLUMN_CONFIG
from services.config import FIT_THRESHOLD
from services.procurement_utils import format_money, recent, summarize, to_table


def render(procurements: list[dict[str, Any]]) -> None:
    st.header("Дашборд закупок ПО")
    st.caption(
        f"Подходящей считается закупка с оценкой соответствия от {FIT_THRESHOLD}%. "
        "Оценка предварительная."
    )

    if not procurements:
        st.info("Закупки не загружены. Проверьте источник данных в боковой панели.")
        return

    stats = summarize(procurements)
    col_total, col_suitable, col_high, col_sum = st.columns(4)
    col_total.metric("Найдено закупок", stats["total"])
    col_suitable.metric("Подходящих", stats["suitable"])
    col_high.metric("Высокий приоритет", stats["high_priority"])
    col_sum.metric(
        "Сумма подходящих",
        format_money(stats["suitable_sum"]),
        help="Считаются только подходящие закупки с указанной ценой.",
    )
    if stats["suitable_without_price"]:
        st.caption(
            f"Подходящих закупок без цены: {stats['suitable_without_price']}. "
            "В сумму они не входят."
        )

    st.subheader("Последние найденные закупки")
    latest = recent(procurements, limit=5)
    st.dataframe(
        to_table(latest),
        hide_index=True,
        column_config=TABLE_COLUMN_CONFIG,
    )
