"""Расчёт оценки привлекательности закупок (0–100) и приоритета."""

from datetime import datetime, timezone
from typing import Dict, List

from backend.schemas import FilterCriteria, Procurement


WEIGHTS = {
    "keywords_vendors": 40.0,
    "nmck": 25.0,
    "simplified": 15.0,
    "deadline": 10.0,
    "has_tz": 5.0,
    "completeness": 5.0,
}


def score_procurements(
    procurements: List[Procurement],
    criteria: FilterCriteria,
) -> List[Procurement]:
    """Заполняет score, score_details, match_percentage и priority."""
    scored: List[Procurement] = []
    for procurement in procurements:
        details = _calculate_score_details(procurement, criteria)
        score = round(min(100.0, max(0.0, sum(details.values()))), 1)

        procurement.score = score
        procurement.score_details = {key: round(value, 1) for key, value in details.items()}
        procurement.match_percentage = score
        procurement.is_suitable = score >= criteria.min_score
        procurement.priority = _priority_from_score(score)
        scored.append(procurement)

    return sorted(scored, key=lambda item: item.score or 0.0, reverse=True)


def _calculate_score_details(p: Procurement, criteria: FilterCriteria) -> Dict[str, float]:
    details: Dict[str, float] = {}
    text = f"{p.title or ''} {p.description or ''}".casefold()

    # 1. Релевантность предмета закупки: максимум 40.
    keyword_hits = sum(1 for term in criteria.keywords if term.casefold() in text)
    vendor_hits = sum(1 for vendor in criteria.vendors if vendor.casefold() in text)
    keyword_score = min(40.0, keyword_hits * 8.0 + vendor_hits * 20.0)
    # Источник может передать совпадения, даже если текст карточки сокращён.
    if p.keywords_matched and keyword_score == 0:
        keyword_score = min(40.0, len(set(p.keywords_matched)) * 10.0)
    details["keywords_vendors"] = keyword_score

    # 2. НМЦК: максимум 25. Неизвестная сумма не получает высокий балл.
    if p.nmck is None:
        details["nmck"] = 8.0
    elif p.nmck < 0 or p.nmck > criteria.max_nmck:
        details["nmck"] = 0.0
    elif 100_000 <= p.nmck <= 600_000:
        details["nmck"] = 25.0
    elif p.nmck < 100_000:
        details["nmck"] = 22.0
    else:
        details["nmck"] = 18.0

    # 3. Тип процедуры: анализируем не только отдельное поле, но и название.
    procedure_text = f"{p.procedure_type or ''} {p.title or ''}".casefold()
    # Явное отрицание имеет приоритет: например, «упрощённая процедура не применяется».
    simplified_markers = (
        "котиров", "запрос предложен", "упрощ", "единственн", "малой закуп",
    )
    negative_simplified = (
        "упрощённая процедура не применяется",
        "упрощенная процедура не применяется",
        "не является упрощённой",
        "не является упрощенной",
    )
    is_explicitly_not_simplified = any(x in procedure_text for x in negative_simplified)
    is_simplified = any(x in procedure_text for x in simplified_markers)
    details["simplified"] = 15.0 if is_simplified and not is_explicitly_not_simplified else 5.0

    # 4. Срок подачи: просроченная закупка не должна получать баллы за актуальность.
    if p.application_deadline is None:
        details["deadline"] = 3.0
    else:
        deadline = p.application_deadline
        now = datetime.now(deadline.tzinfo) if deadline.tzinfo else datetime.now()
        details["deadline"] = 10.0 if deadline >= now else 0.0

    # 5. Наличие технического задания.
    if p.has_tz is True:
        details["has_tz"] = 5.0
    elif p.has_tz is False:
        details["has_tz"] = 2.0
    else:
        details["has_tz"] = 1.0

    # 6. Полнота карточки.
    completeness = 0.0
    if p.customer_name:
        completeness += 1.5
    if p.nmck is not None:
        completeness += 1.5
    if p.url:
        completeness += 1.0
    if p.payment_terms:
        completeness += 1.0
    details["completeness"] = min(5.0, completeness)

    # Защита от случайного изменения весов выше 100.
    return {key: min(WEIGHTS[key], max(0.0, value)) for key, value in details.items()}


def _priority_from_score(score: float) -> str:
    if score >= 70:
        return "high"
    if score >= 45:
        return "medium"
    return "low"
