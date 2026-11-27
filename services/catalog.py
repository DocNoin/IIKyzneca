"""Каталог товаров Softline: загрузка, поиск и сопоставление с закупками.

Источник данных — data/products.json. Цены, ссылки и характеристики берутся
только оттуда: если поле неизвестно, оно остаётся None. Ничего не придумывается.

Процент совпадения — предварительная оценка релевантности (0–100),
а не подтверждение технического соответствия. Её должен проверять менеджер.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from rapidfuzz import fuzz

from services.config import MATCH_THRESHOLD, PRODUCTS_PATH
from services.procurement_utils import clean_text, to_float

logger = logging.getLogger(__name__)

# Вес каждого поля: совпадение по названию важнее совпадения по описанию.
FIELD_WEIGHTS: dict[str, float] = {
    "name": 1.0,
    "keywords": 0.9,
    "category": 0.8,
    "manufacturer": 0.7,
    "description": 0.4,
}

FIELD_LABELS: dict[str, str] = {
    "name": "название",
    "keywords": "ключевые слова",
    "category": "категория",
    "manufacturer": "производитель",
    "description": "описание",
}


@dataclass
class Product:
    """Товар каталога. Необязательные поля могут быть None."""

    id: str
    name: str
    category: Optional[str] = None
    manufacturer: Optional[str] = None
    description: Optional[str] = None
    keywords: list[str] = field(default_factory=list)
    article: Optional[str] = None
    price: Optional[float] = None
    url: Optional[str] = None
    source: str = "Softline"
    is_demo: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Product":
        """Создаёт товар из словаря JSON, безопасно обрабатывая отсутствующие поля."""
        raw_keywords = raw.get("keywords") or []
        if isinstance(raw_keywords, str):
            raw_keywords = raw_keywords.split(",")
        keywords = [k for k in (clean_text(x) for x in raw_keywords) if k]
        return cls(
            id=clean_text(raw.get("id")) or "",
            name=clean_text(raw.get("name")) or "",
            category=clean_text(raw.get("category")),
            manufacturer=clean_text(raw.get("manufacturer")),
            description=clean_text(raw.get("description")),
            keywords=keywords,
            article=clean_text(raw.get("article")),
            price=to_float(raw.get("price")),
            url=clean_text(raw.get("url")),
            source=clean_text(raw.get("source")) or "Softline",
            is_demo=bool(raw.get("is_demo", False)),
        )


@dataclass
class ProductMatch:
    """Результат сопоставления товара с запросом (позицией закупки или текстом)."""

    product: Product
    score: float                      # 0–100, предварительная оценка
    matched_field: str                # поле, по которому найдено лучшее совпадение
    query: str                        # текст запроса (например, позиция закупки)
    quantity: Optional[float] = None  # количество из закупки, если известно

    @property
    def matched_field_label(self) -> str:
        return FIELD_LABELS.get(self.matched_field, self.matched_field)


def normalize(text: Optional[str]) -> str:
    """Приводит текст к нижнему регистру, заменяет «ё» и убирает знаки препинания."""
    if not text:
        return ""
    lowered = text.lower().replace("ё", "е")
    cleaned = re.sub(r"[^0-9a-zа-я]+", " ", lowered)
    return " ".join(cleaned.split())


def load_catalog(path: Path = PRODUCTS_PATH) -> list[Product]:
    """Загружает каталог из JSON. При ошибке чтения возвращает пустой список, а не падает."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.warning("Файл каталога не найден: %s", path)
        return []
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Не удалось прочитать каталог %s: %s", path, exc)
        return []

    items = raw.get("products", []) if isinstance(raw, dict) else raw
    products: list[Product] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        product = Product.from_dict(item)
        if product.id and product.name:
            products.append(product)
    return products


def _best_field_score(query_norm: str, product: Product) -> tuple[float, str]:
    """Возвращает лучший взвешенный балл товара по всем полям и имя поля."""
    fields: dict[str, str] = {
        "name": product.name,
        "keywords": " ".join(product.keywords),
        "category": product.category or "",
        "manufacturer": product.manufacturer or "",
        "description": product.description or "",
    }
    best_score, best_field = 0.0, ""
    for field_name, text in fields.items():
        text_norm = normalize(text)
        if not text_norm:
            continue
        # token_set_ratio устойчив к порядку слов и лишним словам в запросе.
        weighted = fuzz.token_set_ratio(query_norm, text_norm) * FIELD_WEIGHTS[field_name]
        if weighted > best_score:
            best_score, best_field = weighted, field_name
    return best_score, best_field


def search_products(
    query: str,
    catalog: Optional[list[Product]] = None,
    *,
    limit: int = 10,
    threshold: float = MATCH_THRESHOLD,
) -> list[ProductMatch]:
    """Ищет товары по произвольному тексту. Результаты сортируются по убыванию совпадения."""
    products = load_catalog() if catalog is None else catalog
    query_norm = normalize(query)
    if not query_norm:
        return []

    matches: list[ProductMatch] = []
    for product in products:
        score, matched_field = _best_field_score(query_norm, product)
        if score >= threshold:
            matches.append(ProductMatch(product, round(score, 1), matched_field, query))
    matches.sort(key=lambda m: m.score, reverse=True)
    return matches[:limit]


def _procurement_queries(procurement: dict[str, Any]) -> list[tuple[str, Optional[float]]]:
    """Запросы для сопоставления: по одной позиции закупки. Если позиций нет — по названию."""
    queries: list[tuple[str, Optional[float]]] = []
    for item in procurement.get("items") or []:
        if isinstance(item, dict):
            name = clean_text(item.get("name"))
            if name:
                queries.append((name, to_float(item.get("quantity"))))
    if not queries:
        title = clean_text(procurement.get("title"))
        if title:
            queries.append((title, None))
    return queries


def match_products(
    procurement: dict[str, Any],
    catalog: Optional[list[Product]] = None,
    *,
    limit: int = 10,
    threshold: float = MATCH_THRESHOLD,
) -> list[ProductMatch]:
    """Сопоставляет закупку с каталогом.

    Для каждой позиции закупки ищутся подходящие товары. Если товар подошёл
    к нескольким позициям, сохраняется лучшее совпадение.
    """
    products = load_catalog() if catalog is None else catalog
    best: dict[str, ProductMatch] = {}

    for query_text, quantity in _procurement_queries(procurement):
        query_norm = normalize(query_text)
        if not query_norm:
            continue
        for product in products:
            score, matched_field = _best_field_score(query_norm, product)
            if score < threshold:
                continue
            current = best.get(product.id)
            if current is None or score > current.score:
                best[product.id] = ProductMatch(
                    product, round(score, 1), matched_field, query_text, quantity
                )

    ranked = sorted(best.values(), key=lambda m: m.score, reverse=True)
    return ranked[:limit]
