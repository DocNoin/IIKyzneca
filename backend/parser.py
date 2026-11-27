"""Оркестратор: источник → фильтры → скоринг → сохранение."""

import logging
from typing import List, Optional

from backend import database as db
from backend.filters import apply_filters
from backend.schemas import FilterCriteria, ParseResult, Procurement
from backend.scoring import score_procurements
from backend.sources.mosreg import get_mosreg_source

logger = logging.getLogger(__name__)


def run_parse(
    criteria: Optional[FilterCriteria] = None,
    limit: int = 50,
    use_demo: bool = True,
    save: bool = True,
) -> ParseResult:
    """Выполняет полный цикл обработки закупок и возвращает статистику этапов."""
    criteria = criteria or FilterCriteria()
    if limit < 1:
        return ParseResult(
            success=False, count=0, procurements=[],
            errors=["Параметр limit должен быть больше нуля"], source="mosreg",
        )

    source = get_mosreg_source(use_demo=use_demo)
    try:
        raw = source.search(criteria, limit=limit)
    except Exception as exc:
        logger.exception("Mosreg search failed")
        return ParseResult(
            success=False, count=0, procurements=[],
            errors=[f"Ошибка получения закупок: {exc}"],
            source=getattr(source, "name", "mosreg"),
        )

    received_count = len(raw)
    if not raw:
        return ParseResult(
            success=True, count=0, procurements=[],
            errors=["Источник не вернул закупок"],
            source=getattr(source, "name", "mosreg"),
            received_count=0, filtered_count=0, saved_count=0,
            used_demo=False,
        )

    try:
        filtered = apply_filters(raw, criteria)
        scored = score_procurements(filtered, criteria)
    except Exception as exc:
        logger.exception("Procurement processing failed")
        return ParseResult(
            success=False, count=0, procurements=[],
            errors=[f"Ошибка обработки закупок: {exc}"],
            source=getattr(source, "name", "mosreg"),
            received_count=received_count,
        )

    saved_count = 0
    errors: List[str] = []
    if save and scored:
        try:
            db.upsert_procurements(scored)
            saved_count = len(scored)
        except Exception as exc:
            logger.exception("Could not save procurements")
            errors.append(f"Не удалось сохранить закупки: {exc}")

    used_demo = any(item.is_demo for item in raw)
    return ParseResult(
        success=not errors,
        count=len(scored),
        procurements=scored,
        errors=errors,
        source=getattr(source, "name", "mosreg"),
        received_count=received_count,
        filtered_count=len(filtered),
        saved_count=saved_count,
        used_demo=used_demo,
    )


def get_cached_procurements(limit: int = 100) -> List[Procurement]:
    return db.get_all(limit=limit)


def get_procurement(pid: str) -> Optional[Procurement]:
    return db.get_by_id(pid)
