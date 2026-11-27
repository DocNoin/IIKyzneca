"""Страница «Подготовка КП»: выбор позиций, цены, условий и генерация Word.

Финальное решение принимает менеджер. Приложение НЕ отправляет КП на площадку.
Подбор товаров и расчёт сумм — в services/. Здесь только форма и отображение.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import streamlit as st

from services.catalog import load_catalog, match_products
from services.config import MATCH_THRESHOLD, OUTPUT_DIR
from services.document_generator import (
    OfferDetails,
    OfferLine,
    calculate_totals,
    fill_template,
    make_output_path,
)
from services.procurement_utils import clean_text, format_money, to_float

VAT_OPTIONS: dict[str, Optional[float]] = {
    "Заполнить вручную": None,
    "22 %": 22.0,
    "20 %": 20.0,
    "Без НДС": 0.0,
}

PAYMENT_OPTIONS = ["Предоплата", "Постоплата", "Другое (указать ниже)"]

COL_INCLUDE = "Включить"
COL_ID = "ID товара"
COL_NAME = "Наименование"
COL_CATEGORY = "Категория"
COL_SCORE = "Совпадение, %"
COL_QUERY = "Позиция закупки"
COL_ARTICLE = "Артикул"
COL_QTY = "Количество"
COL_UNIT = "Ед. изм."
COL_PRICE = "Цена за ед., руб."


def _procurement_label(procurement: dict[str, Any]) -> str:
    number = clean_text(procurement.get("number")) or "б/н"
    title = clean_text(procurement.get("title")) or "без названия"
    return f"{number} — {title[:90]}"


def _build_match_table(procurement: dict[str, Any]) -> pd.DataFrame:
    """Таблица подобранных товаров для редактирования менеджером."""
    matches = match_products(procurement, load_catalog(), limit=10, threshold=MATCH_THRESHOLD)
    rows = []
    for match in matches:
        product = match.product
        rows.append(
            {
                COL_INCLUDE: False,
                COL_ID: product.id,
                COL_NAME: product.name,
                COL_CATEGORY: product.category or "не указана",
                COL_SCORE: match.score,
                COL_QUERY: match.query,
                COL_ARTICLE: product.article,
                COL_QTY: match.quantity,
                COL_UNIT: "шт.",
                COL_PRICE: product.price,
            }
        )
    return pd.DataFrame(rows, columns=[
        COL_INCLUDE, COL_ID, COL_NAME, COL_CATEGORY, COL_SCORE, COL_QUERY,
        COL_ARTICLE, COL_QTY, COL_UNIT, COL_PRICE,
    ])


def _lines_from_editor(edited: pd.DataFrame) -> list[OfferLine]:
    """Переводит отмеченные строки редактора в позиции КП."""
    lines: list[OfferLine] = []
    for _, row in edited.iterrows():
        if not bool(row.get(COL_INCLUDE)):
            continue
        lines.append(
            OfferLine(
                name=clean_text(row.get(COL_NAME)) or "",
                article=clean_text(row.get(COL_ARTICLE)),
                quantity=to_float(row.get(COL_QTY)),
                unit=clean_text(row.get(COL_UNIT)) or "шт.",
                unit_price=to_float(row.get(COL_PRICE)),
            )
        )
    return lines


def _render_products(procurement: dict[str, Any]) -> list[OfferLine]:
    st.subheader("Подобранные товары")
    st.caption(
        "Совпадение — предварительная оценка по названию, категории и ключевым словам. "
        "Техническое соответствие проверяет менеджер. Цены берутся из каталога, "
        "если их там нет — введите вручную."
    )
    table = _build_match_table(procurement)
    if table.empty:
        st.warning(
            "Подходящие товары в каталоге не найдены. Добавьте позиции в data/products.json "
            "или проверьте, что каталог загружен."
        )
        return []

    edited = st.data_editor(
        table,
        key=f"lines_{procurement.get('id')}",
        hide_index=True,
        disabled=[COL_ID, COL_NAME, COL_CATEGORY, COL_SCORE, COL_QUERY],
        column_config={
            COL_INCLUDE: st.column_config.CheckboxColumn(COL_INCLUDE, default=False),
            COL_SCORE: st.column_config.ProgressColumn(COL_SCORE, min_value=0, max_value=100, format="%d%%"),
            COL_ARTICLE: st.column_config.TextColumn(COL_ARTICLE, help="Артикул вводится вручную, если не известен."),
            COL_QTY: st.column_config.NumberColumn(COL_QTY, min_value=0.0, step=1.0),
            COL_UNIT: st.column_config.TextColumn(COL_UNIT),
            COL_PRICE: st.column_config.NumberColumn(
                COL_PRICE,
                min_value=0.0,
                step=0.01,
                format="%.2f",
                help="Цена с учётом всех налогов и обязательных платежей (как в шаблоне КП).",
            ),
        },
    )
    return _lines_from_editor(edited)


def _render_totals(lines: list[OfferLine]) -> None:
    total, complete = calculate_totals(lines)
    col_count, col_total = st.columns(2)
    col_count.metric("Выбрано позиций", len(lines))
    col_total.metric(
        "Общая стоимость, руб.",
        format_money(total, with_currency=False) if total is not None else "—",
        help="Сумма количества × цены по всем выбранным позициям.",
    )
    if lines and not complete:
        st.warning(
            "Не у всех выбранных позиций заполнены количество или цена. "
            "В документе такие поля будут помечены «[заполнить вручную]», "
            "а итог — как неполный."
        )


def _render_conditions(procurement: dict[str, Any]) -> OfferDetails:
    """Форма условий КП. Возвращает реквизиты для генерации документа."""
    st.subheader("Условия коммерческого предложения")
    col_left, col_right = st.columns(2)

    with col_left:
        offer_number = st.text_input(
            "Исходящий номер",
            value="бн",
            help="По шаблону «бн» означает без номера.",
        )
        payment_choice = st.selectbox("Условия оплаты", PAYMENT_OPTIONS)
        payment_custom = ""
        if payment_choice == PAYMENT_OPTIONS[-1]:
            payment_custom = st.text_input("Условия оплаты (свободный текст)")
        payment_terms = payment_custom if payment_choice == PAYMENT_OPTIONS[-1] else payment_choice
        delivery_term = st.text_input(
            "Срок поставки",
            help="Не заполнено — в документе будет «[заполнить вручную]».",
        )

    with col_right:
        valid_until = st.date_input(
            "Срок действия КП — до",
            value=date.today() + timedelta(days=30),
            help="Значение по умолчанию (+30 дней) — предположение. Измените при необходимости.",
        )
        vat_choice = st.selectbox(
            "Ставка НДС для колонки «В т.ч. НДС»",
            list(VAT_OPTIONS),
            help="Ставка зависит от налогового режима и вида товара. Уточните у бухгалтерии.",
        )
        signer_name = st.text_input("Подписант", value="Бондаренко Александр")
        signer_position = st.text_input("Должность подписанта", value="Директор департамента")

    customer_name = clean_text(procurement.get("customer"))
    customer_inn = clean_text(procurement.get("customer_inn"))
    details = OfferDetails(
        customer_name=customer_name,
        customer_inn=customer_inn,
        offer_number=clean_text(offer_number) or "бн",
        offer_date=date.today(),
        payment_terms=clean_text(payment_terms),
        delivery_term=clean_text(delivery_term),
        valid_until=valid_until if isinstance(valid_until, date) else None,
        vat_rate=VAT_OPTIONS[vat_choice],
        signer_name=clean_text(signer_name),
        signer_position=clean_text(signer_position),
    )
    return details


def render(procurements: list[dict[str, Any]]) -> None:
    st.header("Подготовка коммерческого предложения")
    if not procurements:
        st.info("Нет закупок для подготовки КП. Проверьте источник данных в боковой панели.")
        return

    ids = [str(p.get("id")) for p in procurements]
    by_id = {str(p.get("id")): p for p in procurements}
    preselected = st.session_state.get("selected_procurement_id")
    index = ids.index(preselected) if preselected in ids else 0
    chosen_id = st.selectbox(
        "1. Выберите закупку",
        ids,
        index=index,
        format_func=lambda pid: _procurement_label(by_id[pid]),
        key="offer_procurement",
    )
    procurement = by_id[chosen_id]

    col_customer, col_deadline = st.columns(2)
    col_customer.markdown(f"**Заказчик:** {clean_text(procurement.get('customer')) or 'не указан'}")
    col_deadline.markdown(
        f"**Окончание подачи:** {clean_text(procurement.get('deadline')) or 'не указано'}"
    )

    lines = _render_products(procurement)
    st.divider()
    _render_totals(lines)
    st.divider()
    details = _render_conditions(procurement)

    st.divider()
    st.caption(
        "Документ формируется как черновик. Он не отправляется на площадку автоматически. "
        "Проверьте данные, подпишите и передайте заказчику самостоятельно."
    )
    if st.button("Сформировать Word-документ", type="primary", key=f"generate_{chosen_id}"):
        if not lines:
            st.error("Выберите хотя бы одну позицию товара.")
        else:
            output_path = make_output_path(procurement, OUTPUT_DIR)
            try:
                saved = fill_template(procurement, lines, output_path, details)
            except FileNotFoundError:
                st.error("Не найден шаблон templates/commercial_offer.docx. Создайте его скриптом templates/build_template.py.")
            except Exception as exc:  # показываем ошибку пользователю, приложение не падает
                st.error(f"Не удалось сформировать документ: {exc}")
            else:
                st.session_state[f"offer_file_{chosen_id}"] = str(saved)
                st.success(f"Документ сохранён: {saved.name}")

    saved_path = st.session_state.get(f"offer_file_{chosen_id}")
    if saved_path and Path(saved_path).exists():
        st.download_button(
            "Скачать Word-документ",
            data=Path(saved_path).read_bytes(),
            file_name=Path(saved_path).name,
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key=f"download_{chosen_id}",
        )
