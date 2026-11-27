"""
Каталог товаров (имитация store.softline.ru для MVP).
В продакшене — API Softline / парсинг / прайс-лист.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List, Optional

from backend.schemas import Product

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PRODUCTS_PATH = DATA_DIR / "products.json"

_cache: List[Product] = []


def _load_products() -> List[Product]:
    global _cache
    if _cache:
        return _cache

    if not PRODUCTS_PATH.exists():
        logger.warning("products.json not found, using built-in fallback")
        _cache = _builtin_products()
        return _cache

    try:
        with open(PRODUCTS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        _cache = [Product(**item) for item in raw]
    except Exception as e:
        logger.error(f"Failed to load products.json: {e}")
        _cache = _builtin_products()
    return _cache


def _builtin_products() -> List[Product]:
    """Минимальный fallback, если JSON отсутствует."""
    return [
        Product(
            id="sl-kas-001",
            name="Kaspersky Endpoint Security для бизнеса — Стандартный (1 год, на узел)",
            vendor="Лаборатория Касперского",
            price=2850.0,
            url="https://store.softline.ru/",
            category="Информационная безопасность",
            sku="KES-STD-1Y",
        ),
        Product(
            id="sl-astra-001",
            name="Astra Linux Special Edition 1.7 (лицензия на 1 устройство)",
            vendor="Группа Астра",
            price=12500.0,
            url="https://store.softline.ru/",
            category="Операционные системы",
            sku="AL-SE-1.7",
        ),
        Product(
            id="sl-crypto-001",
            name="КриптоПро CSP 5.0 (лицензия на 1 рабочее место)",
            vendor="КриптоПро",
            price=3200.0,
            url="https://store.softline.ru/",
            category="Криптография / СЗИ",
            sku="CSP-5.0-WS",
        ),
    ]


def search_products(query: str, limit: int = 10) -> List[Product]:
    """
    Поиск по названию, вендору, категории, SKU.
    Регистронезависимый, простое вхождение подстроки.
    """
    q = (query or "").strip().lower()
    if not q:
        return []

    products = _load_products()
    scored = []
    for p in products:
        text = " ".join(
            filter(
                None,
                [p.name, p.vendor, p.category, p.sku, p.description or ""],
            )
        ).lower()
        if q in text:
            # простой boost: точное совпадение вендора/названия выше
            score = 0
            if p.vendor and q in p.vendor.lower():
                score += 30
            if p.name and q in p.name.lower():
                score += 20
            if p.sku and q in p.sku.lower():
                score += 25
            if p.category and q in p.category.lower():
                score += 10
            scored.append((score, p))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [p for _, p in scored[:limit]]


def get_product(product_id: str) -> Optional[Product]:
    products = _load_products()
    for p in products:
        if p.id == product_id:
            return p
    return None


def list_products(limit: int = 50) -> List[Product]:
    return _load_products()[:limit]
