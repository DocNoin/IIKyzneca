"""Общие пути и константы проекта.

Все пути считаются от корня проекта, поэтому приложение работает
независимо от текущей директории запуска.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR: Path = Path(__file__).resolve().parents[1]
DATA_DIR: Path = ROOT_DIR / "data"
TEMPLATES_DIR: Path = ROOT_DIR / "templates"
OUTPUT_DIR: Path = ROOT_DIR / "output"

PRODUCTS_PATH: Path = DATA_DIR / "products.json"
DEMO_PROCUREMENTS_PATH: Path = DATA_DIR / "demo_procurements.json"
TEMPLATE_PATH: Path = TEMPLATES_DIR / "commercial_offer.docx"

# Закупка считается подходящей, если оценка соответствия не ниже этого порога (0–100).
# Оценка предварительная и не гарантирует техническое соответствие.
FIT_THRESHOLD: int = 60

# Минимальный процент совпадения товара каталога с позицией закупки.
MATCH_THRESHOLD: float = 45.0

# Адрес Backend (FastAPI). Можно переопределить переменной окружения BACKEND_URL.
BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000")
BACKEND_TIMEOUT_SEC: float = 5.0

COMPANY_NAME: str = "ПАО «Софтлайн»"
