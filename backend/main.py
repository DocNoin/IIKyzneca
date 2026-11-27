"""
FastAPI backend для системы мониторинга закупок ПО (Mosreg).
"""

import logging
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.schemas import (
    Procurement,
    FilterCriteria,
    ReportSummary,
    ParseResult,
    CommercialOffer,
)
from backend.parser import run_parse, get_cached_procurements, get_procurement
from backend.reports import build_summary, save_json_report
from services.catalog import search_products, get_product
from services.document_generator import generate_commercial_offer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Procurement AI — Mosreg",
    description="Автоматизация поиска и квалификации закупок ПО малого объёма (Московская область)",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ParseRequest(BaseModel):
    max_nmck: float = 1_000_000
    keywords: Optional[List[str]] = None
    vendors: Optional[List[str]] = None
    limit: int = 40
    use_demo: bool = True
    min_score: float = 40.0


class OfferRequest(BaseModel):
    procurement_id: str
    product_ids: List[str]
    quantities: Optional[List[int]] = None
    validity_days: int = 14
    notes: Optional[str] = None
    margin_percent: Optional[float] = 12.0


@app.on_event("startup")
def seed_demo_if_empty() -> None:
    """Предзагружает демо-закупки при старте, если база ещё пуста."""
    if not get_cached_procurements(limit=1):
        try:
            run_parse(use_demo=True, limit=40, save=True)
            logger.info("Demo procurements seeded on startup")
        except Exception:
            logger.exception("Failed to seed demo procurements on startup")


@app.get("/")
def root():
    return {
        "service": "Procurement AI (Mosreg)",
        "status": "ok",
        "endpoints": [
            "/health",
            "/parse",
            "/procurements",
            "/procurements/{id}",
            "/report",
            "/products/search",
            "/offer/generate",
        ],
    }


@app.get("/health")
def health():
    return {"status": "healthy", "source": "mosreg"}


@app.post("/parse", response_model=ParseResult)
def parse_endpoint(req: ParseRequest):
    """Запустить поиск + фильтрацию + скоринг."""
    criteria = FilterCriteria(
        max_nmck=req.max_nmck,
        min_score=req.min_score,
    )
    if req.keywords:
        criteria.keywords = req.keywords
    if req.vendors:
        criteria.vendors = req.vendors

    result = run_parse(
        criteria=criteria,
        limit=req.limit,
        use_demo=req.use_demo,
        save=True,
    )
    return result


@app.get("/procurements", response_model=List[Procurement])
def list_procurements(
    suitable_only: bool = Query(False),
    min_score: float = Query(0),
    limit: int = Query(50, le=200),
):
    items = get_cached_procurements(limit=limit)
    if suitable_only:
        items = [p for p in items if p.is_suitable]
    if min_score > 0:
        items = [p for p in items if (p.score or 0) >= min_score]
    return items


@app.get("/procurements/{pid}", response_model=Procurement)
def get_one(pid: str):
    p = get_procurement(pid)
    if not p:
        raise HTTPException(status_code=404, detail="Procurement not found")
    return p


@app.get("/report", response_model=ReportSummary)
def get_report(save: bool = Query(False)):
    items = get_cached_procurements(limit=200)
    summary = build_summary(items)
    if save:
        path = save_json_report(summary)
        logger.info(f"Report saved to {path}")
    return summary


@app.get("/products/search")
def products_search(q: str = Query("", description="Поисковый запрос"), limit: int = 10):
    """Поиск товаров в каталоге Softline (demo / локальный)."""
    return search_products(q, limit=limit)


@app.get("/products/{product_id}")
def product_detail(product_id: str):
    prod = get_product(product_id)
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found")
    return prod


@app.post("/offer/generate", response_model=CommercialOffer)
def create_offer(req: OfferRequest):
    """Сгенерировать коммерческое предложение."""
    proc = get_procurement(req.procurement_id)
    if not proc:
        raise HTTPException(status_code=404, detail="Procurement not found")

    products = []
    quantities = req.quantities or [1] * len(req.product_ids)
    for pid, qty in zip(req.product_ids, quantities):
        prod = get_product(pid)
        if not prod:
            raise HTTPException(status_code=404, detail=f"Product {pid} not found")
        products.append((prod, qty))

    raw_notes = (req.notes or "").strip()
    clean_notes = None if (not raw_notes or raw_notes.lower() == "string") else raw_notes
    margin = 12.0 if req.margin_percent is None else float(req.margin_percent)

    offer = generate_commercial_offer(
        procurement=proc,
        products_with_qty=products,
        validity_days=req.validity_days,
        notes=clean_notes,
        margin_percent_default=margin,
    )
    return offer


# Для локального запуска: uvicorn backend.main:app --reload --port 8000
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
