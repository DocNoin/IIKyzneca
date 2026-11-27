"""
Фильтрация закупок по бизнес-критериям хакатона.
"""

from typing import List
from backend.schemas import Procurement, FilterCriteria


def apply_filters(
    procurements: List[Procurement],
    criteria: FilterCriteria,
) -> List[Procurement]:
    """
    Применяет все фильтры из критериев.
    Возвращает только подходящие закупки.
    """
    result = []

    for p in procurements:
        if not _passes_nmck(p, criteria):
            continue
        if not _passes_keywords(p, criteria):
            continue
        if criteria.exclude_msp_only and _is_msp_only(p):
            continue
        if criteria.require_simplified and not _is_simplified(p):
            # не жёстко отсекаем, а помечаем — скоринг разберётся
            pass

        result.append(p)

    return result


def _passes_nmck(p: Procurement, criteria: FilterCriteria) -> bool:
    if p.nmck is None:
        return True  # неизвестная сумма — оставляем, менеджер разберётся
    return p.nmck <= criteria.max_nmck


def _passes_keywords(p: Procurement, criteria: FilterCriteria) -> bool:
    if not criteria.keywords and not criteria.vendors:
        return True

    text = f"{p.title or ''} {p.description or ''}".lower()
    for kw in criteria.keywords:
        if kw.lower() in text:
            return True
    for v in criteria.vendors:
        if v.lower() in text:
            return True

    # Если уже есть keywords_matched от источника — считаем ok
    if p.keywords_matched:
        return True

    return False


def _is_msp_only(p: Procurement) -> bool:
    """Грубая эвристика: только для субъектов МСП."""
    text = f"{p.title or ''} {p.description or ''} {p.procedure_type or ''}".lower()
    markers = [
        "только для субъектов малого",
        "только мсп",
        "исключительно для мсп",
        "участники — субъекты малого и среднего предпринимательства",
    ]
    return any(m in text for m in markers)


def _is_simplified(p: Procurement) -> bool:
    """Упрощённая процедура / запрос котировок / без конкурса."""
    text = f"{p.procedure_type or ''} {p.title or ''}".lower()
    markers = [
        "запрос котировок",
        "запрос предложений",
        "упрощённ",
        "без конкурс",
        "единственный поставщик",
        "закупка у единственного",
    ]
    return any(m in text for m in markers)
