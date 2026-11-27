"""Страница «Закупки»: таблица с фильтрами и подробная карточка закупки.

Логика фильтрации и подготовки таблицы — в services/procurement_utils.py.
Этот модуль отвечает только за отображение.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd
import streamlit as st

from services.config import FIT_THRESHOLD
from services.procurement_utils import (
    PRIORITY_LABELS,
    STATUS_LABELS,
    apply_filters,
    clean_text,
    format_date,
    format_money,
    is_suitable,
    to_float,
    to_table,
)

# Настройка колонок таблицы; используется и на дашборде.
TABLE_COLUMN_CONFIG = {
    "Цена, руб.": st.column_config.NumberColumn("Цена, руб.", format="%.2f"),
    "Срок подачи": st.column_config.DateColumn("Срок подачи", format="DD.MM.YYYY"),
    "Оценка соответствия": st.column_config.ProgressColumn(
        "Оценка соответствия", min_value=0, max_value=100, format="%d%%"
    ),
}

DEADLINE_OPTIONS: dict[str, int | None] = {
    "Любой": None,
    "В ближайшие 7 дней": 7,
    "В ближайшие 14 дней": 14,
    "В ближайшие 30 дней": 30,
}


def _label(procurement: dict[str, Any]) -> str:
    number = clean_text(procurement.get("number")) or "б/н"
    title = clean_text(procurement.get("title")) or "без названия"
    return f"{number} — {title[:90]}"


def _render_filters(procurements: list[dict[str, Any]]) -> dict[str, Any]:
    """Виджеты фильтров. Возвращает параметры для apply_filters."""
    prices = [to_float(p.get("price")) for p in procurements]
    known = [price for price in prices if price is not None]
    price_max = max(known) if known else 1.0

    col_price, col_deadline, col_tz, col_fit = st.columns(4)
    with col_price:
        price_range = st.slider(
            "Цена, руб.",
            min_value=0.0,
            max_value=float(price_max),
            value=(0.0, float(price_max)),
            help="Закупки без указанной цены не скрываются.",
        )
    with col_deadline:
        deadline_label = st.selectbox("Срок подачи предложений", list(DEADLINE_OPTIONS))
    with col_tz:
        has_tz = st.selectbox("Наличие ТЗ", ["Любое", "Есть", "Нет"])
    with col_fit:
        min_fit = st.slider(
            "Оценка соответствия, не ниже %",
            min_value=0,
            max_value=100,
            value=0,
            help=f"Подходящей считается оценка от {FIT_THRESHOLD}%. Оценка предварительная.",
        )

    days = DEADLINE_OPTIONS[deadline_label]
    deadline_until = date.today() + timedelta(days=days) if days is not None else None
    return {
        "price_range": (price_range[0], price_range[1]),
        "deadline_until": deadline_until,
        "has_tz": has_tz,
        "min_fit": float(min_fit),
    }


def _render_card(procurement: dict[str, Any]) -> None:
    """Подробная карточка закупки."""
    st.subheader(clean_text(procurement.get("title")) or "Без названия")
    if procurement.get("is_demo"):
        st.caption("ДЕМО-ЗАПИСЬ: данные вымышлены и служат для проверки интерфейса.")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Номер закупки", clean_text(procurement.get("number")) or "не указан")
    col2.metric("Цена", format_money(to_float(procurement.get("price"))))
    col3.metric("Окончание подачи", format_date(procurement.get("deadline")))
    fit = to_float(procurement.get("fit_score"))
    col4.metric("Оценка соответствия", f"{fit:.0f}%" if fit is not None else "не оценена",
                help="Предварительная оценка релевантности, а не гарантия соответствия ТЗ.")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(f"**Заказчик:** {clean_text(procurement.get('customer')) or 'не указан'}")
        st.markdown(f"**ИНН:** {clean_text(procurement.get('customer_inn')) or 'не указан'}")
        status = STATUS_LABELS.get(procurement.get("status", ""), "не указан")
        priority = PRIORITY_LABELS.get(procurement.get("priority", ""), "не указан")
        st.markdown(f"**Статус:** {status}  |  **Приоритет:** {priority}")
    with col_b:
        has_tz = procurement.get("has_tz")
        tz_text = "не указано" if has_tz is None else ("есть" if has_tz else "нет")
        documents = procurement.get("documents") or []
        doc_names = [clean_text(d.get("name")) for d in documents if isinstance(d, dict)]
        doc_names = [name for name in doc_names if name]
        st.markdown(f"**Техническое задание:** {tz_text}")
        if doc_names:
            st.markdown("**Документы:**")
            for name in doc_names:
                st.markdown(f"- {name}")
        else:
            st.markdown("**Документы:** не указаны")

    description = clean_text(procurement.get("description"))
    if description:
        st.markdown("**Описание**")
        st.write(description)

    items = procurement.get("items") or []
    if items:
        st.markdown("**Товары и количество**")
        items_df = pd.DataFrame(
            [
                {
                    "Наименование": clean_text(item.get("name")) or "не указано",
                    "Количество": to_float(item.get("quantity")),
                    "Ед. изм.": clean_text(item.get("unit")) or "",
                }
                for item in items
                if isinstance(item, dict)
            ]
        )
        st.dataframe(items_df, hide_index=True)

    st.markdown("**Оценка соответствия**")
    reasons = [clean_text(r) for r in (procurement.get("reject_reasons") or [])]
    reasons = [r for r in reasons if r]
    if is_suitable(procurement):
        st.success(f"Закупка подходит: оценка {fit:.0f}% не ниже порога {FIT_THRESHOLD}%.")
    else:
        st.warning("Закупка не подходит под текущие критерии.")
    if reasons:
        st.markdown("**Причины отклонения:**")
        for reason in reasons:
            st.markdown(f"- {reason}")

    url = clean_text(procurement.get("url"))
    if url:
        st.link_button("Открыть оригинальную закупку", url)
    else:
        st.caption("Ссылка на оригинальную закупку не указана.")

    st.button(
        "Подготовить КП по этой закупке",
        key=f"to_offer_{procurement.get('id')}",
        on_click=_open_offer_page,
        args=(procurement.get("id"),),
    )


def _open_offer_page(procurement_id: str) -> None:
    """Колбэк кнопки: переходит на страницу КП с выбранной закупкой.

    Колбэки выполняются до перерисовки виджетов, поэтому изменение
    session_state здесь допустимо (в отличие от прямого присваивания в теле страницы).
    """
    st.session_state["selected_procurement_id"] = procurement_id
    st.session_state["page"] = "Подготовка КП"


def render(procurements: list[dict[str, Any]]) -> None:
    st.header("Закупки")
    if not procurements:
        st.info("Закупки не найдены. Проверьте источник данных в боковой панели.")
        return

    with st.expander("Фильтры", expanded=True):
        filter_params = _render_filters(procurements)

    filtered = apply_filters(procurements, **filter_params)
    st.caption(
        f"Показано закупок: {len(filtered)} из {len(procurements)}. "
        "Пустая цена или оценка означает «не указана» — такие закупки не скрываются."
    )
    st.dataframe(
        to_table(filtered),
        hide_index=True,
        column_config=TABLE_COLUMN_CONFIG,
    )

    if not filtered:
        st.info("Под выбранные фильтры закупки не подходят.")
        return

    st.divider()
    st.subheader("Карточка закупки")
    options = {str(p.get("id")): _label(p) for p in filtered}
    ids = list(options)
    selected_id = st.session_state.get("selected_procurement_id")
    index = ids.index(selected_id) if selected_id in ids else 0
    chosen = st.selectbox(
        "Выберите закупку",
        ids,
        index=index,
        format_func=lambda pid: options[pid],
        key="card_selector",
    )
    selected = next(p for p in filtered if str(p.get("id")) == chosen)
    _render_card(selected)
