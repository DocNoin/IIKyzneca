"""Точка входа Streamlit.

Запуск из корня проекта:
    streamlit run frontend/app.py

По умолчанию приложение работает на демо-данных (data/demo_procurements.json),
Backend не требуется. Переключатель в боковой панели включает Backend API.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Корень проекта нужен для импорта пакета services, даже если запуск из другой директории.
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st  # noqa: E402

import dashboard  # noqa: E402
import offer  # noqa: E402
import procurements  # noqa: E402
from api import BackendClient, LoadResult, load_procurements  # noqa: E402
from services.config import BACKEND_URL  # noqa: E402

PAGES = ["Дашборд", "Закупки", "Подготовка КП"]


@st.cache_data(ttl=60, show_spinner=False)
def _cached_load(use_backend: bool, backend_url: str) -> LoadResult:
    """Кэширует загрузку на 60 секунд, чтобы недоступный Backend не тормозил каждый клик."""
    client = BackendClient(backend_url) if use_backend else None
    return load_procurements(use_backend, client)


def _init_session() -> None:
    st.session_state.setdefault("page", PAGES[0])
    st.session_state.setdefault("selected_procurement_id", None)


def main() -> None:
    st.set_page_config(page_title="Закупки ПО · Softline", page_icon="📋", layout="wide")
    _init_session()

    with st.sidebar:
        st.title("Закупки ПО")
        st.radio("Раздел", PAGES, key="page")
        st.divider()
        use_backend = st.toggle(
            "Использовать Backend API",
            value=False,
            help="Выключено — работаем на демо-данных без Backend.",
        )
        backend_url = st.text_input("Адрес Backend", value=BACKEND_URL, disabled=not use_backend)

    result = _cached_load(use_backend, backend_url)
    with st.sidebar:
        if result.warning:
            st.warning(result.warning)
        source_name = "Backend API" if result.source == "backend" else "демо-файл"
        st.caption(f"Источник данных: {source_name}. Закупок: {len(result.procurements)}.")

    page = st.session_state["page"]
    if page == "Дашборд":
        dashboard.render(result.procurements)
    elif page == "Закупки":
        procurements.render(result.procurements)
    else:
        offer.render(result.procurements)


main()
