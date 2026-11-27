"""
Streamlit frontend.
Запуск: streamlit run frontend/app.py
Backend должен быть запущен на http://localhost:8000:
    uvicorn backend.main:app --reload --port 8000
"""

import streamlit as st
import httpx
from typing import Any, Dict, List

st.set_page_config(page_title="Procurement AI — Mosreg", layout="wide")

API = st.sidebar.text_input("API URL", "http://localhost:8000").rstrip("/")

st.title("Procurement AI · Мониторинг закупок ПО (Mosreg)")

tabs = st.tabs(["Поиск и отчёт", "Каталог Softline", "Генерация КП"])


def api_get(path: str, params: Dict | None = None) -> Any:
    r = httpx.get(f"{API}{path}", params=params or {}, timeout=30)
    r.raise_for_status()
    return r.json()


def api_post(path: str, body: Dict) -> Any:
    r = httpx.post(f"{API}{path}", json=body, timeout=60)
    r.raise_for_status()
    return r.json()


def _show_backend_error(exc: Exception) -> None:
    if isinstance(exc, httpx.HTTPStatusError):
        detail = ""
        try:
            payload = exc.response.json()
            if isinstance(payload, dict) and payload.get("detail"):
                detail = f" — {payload['detail']}"
        except Exception:
            pass
        st.error(f"Ошибка Backend ({exc.response.status_code}){detail}")
        return
    st.error(
        f"Нет связи с Backend ({API}): {exc}\n\n"
        "Запустите Backend в отдельном терминале:\n"
        "`uvicorn backend.main:app --reload --port 8000`"
    )


with tabs[0]:
    st.subheader("Запуск парсинга")
    col1, col2, col3 = st.columns(3)
    with col1:
        use_demo = st.checkbox("Demo-данные", value=True)
    with col2:
        limit = st.number_input("Лимит", 5, 100, 20)
    with col3:
        min_score = st.slider("Мин. score", 0, 100, 40)

    if st.button("▶ Запустить поиск + скоринг", type="primary"):
        with st.spinner("Парсинг..."):
            try:
                result = api_post(
                    "/parse",
                    {"use_demo": use_demo, "limit": int(limit), "min_score": float(min_score)},
                )
                st.success(f"Найдено: {result.get('count', 0)}")
                if result.get("errors"):
                    st.warning(result["errors"])
            except Exception as e:
                _show_backend_error(e)

    st.subheader("Закупки")
    suitable_only = st.checkbox("Только подходящие", value=True)
    try:
        items: List[Dict] = api_get(
            "/procurements",
            {"suitable_only": suitable_only, "min_score": min_score, "limit": 50},
        )
        if not items:
            st.info("Пока пусто — запустите парсинг")
        else:
            for p in items:
                with st.expander(
                    f"{'✅' if p.get('is_suitable') else '·'} [{p.get('priority','?')}] "
                    f"{p.get('score', 0):.0f} · {p.get('title','')[:80]}"
                ):
                    st.write(f"**Заказчик:** {p.get('customer_name') or '—'}")
                    st.write(f"**НМЦК:** {p.get('nmck') or '—'} ₽")
                    st.write(f"**Срок подачи:** {p.get('application_deadline') or '—'}")
                    st.write(f"**Процедура:** {p.get('procedure_type') or '—'}")
                    st.write(f"**ТЗ:** {p.get('has_tz')}")
                    st.write(f"**Оплата:** {p.get('payment_terms') or '—'}")
                    if p.get("url"):
                        st.markdown(f"[Открыть на площадке]({p['url']})")
                    st.caption(f"ID: `{p.get('id')}`")
    except Exception as e:
        _show_backend_error(e)


with tabs[1]:
    st.subheader("Поиск в каталоге Softline")
    q = st.text_input("Запрос", "Kaspersky").strip()
    if not q:
        st.info("Введите название товара, вендора или артикул для поиска.")
    else:
        try:
            products = api_get("/products/search", {"q": q, "limit": 15})
            if not products:
                st.info("По вашему запросу товары не найдены.")
            for prod in products:
                st.markdown(
                    f"**{prod.get('name')}**  \n"
                    f"{prod.get('vendor')} · {prod.get('price')} ₽ · `{prod.get('id')}`"
                )
        except Exception as e:
            _show_backend_error(e)


with tabs[2]:
    st.subheader("Генерация коммерческого предложения")
    pid = st.text_input("ID закупки", "mosreg-100241")
    product_ids_raw = st.text_input("ID товаров через запятую", "sl-kas-001")
    qty_raw = st.text_input("Количества через запятую", "50")
    col_val, col_margin = st.columns(2)
    with col_val:
        validity = st.number_input("Срок действия КП (дней)", 7, 60, 14)
    with col_margin:
        margin_percent = st.number_input("Наценка, %", min_value=0.0, max_value=500.0, value=12.0, step=1.0)
    notes = st.text_area("Примечания (необязательно)", placeholder="Если оставить пустым, строка не попадёт в документ")

    if st.button("Сформировать КП"):
        product_ids = [x.strip() for x in product_ids_raw.split(",") if x.strip()]
        quantities = [int(x.strip()) for x in qty_raw.split(",") if x.strip()]
        if len(quantities) < len(product_ids):
            quantities += [1] * (len(product_ids) - len(quantities))
        try:
            offer = api_post(
                "/offer/generate",
                {
                    "procurement_id": pid,
                    "product_ids": product_ids,
                    "quantities": quantities,
                    "validity_days": int(validity),
                    "margin_percent": float(margin_percent),
                    "notes": notes.strip() or None,
                },
            )
            st.success(f"Итого: {offer.get('total_amount'):,.2f} ₽".replace(",", " "))
            st.json(offer)
            if offer.get("file_path"):
                st.info(f"Файл: {offer['file_path']}")
        except Exception as e:
            _show_backend_error(e)
