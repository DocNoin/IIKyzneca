"""Pydantic-схемы backend Procurement AI.

Поля добавляются обратно-совместимо: существующие JSON-данные и вызовы API
продолжают работать, а новые ограничения защищают систему от некорректных значений.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProcurementStatus(str, Enum):
    ACCEPTING = "accepting"
    EVALUATION = "evaluation"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class Procurement(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    source: str = "mosreg"
    title: str = Field(min_length=1)
    description: Optional[str] = None
    customer_name: Optional[str] = None
    customer_inn: Optional[str] = None
    nmck: Optional[float] = Field(default=None, ge=0)
    currency: str = "RUB"
    publication_date: Optional[datetime] = None
    application_deadline: Optional[datetime] = None
    procedure_type: Optional[str] = None
    law: Optional[str] = None
    status: ProcurementStatus = ProcurementStatus.UNKNOWN
    has_tz: Optional[bool] = None
    payment_terms: Optional[str] = None
    contract_format: Optional[str] = None
    url: Optional[str] = None
    platform: Optional[str] = None
    okpd2: Optional[List[str]] = None
    keywords_matched: List[str] = Field(default_factory=list)
    raw_data: Optional[Dict[str, Any]] = None
    # Демонстрационные записи нельзя путать с данными, полученными с площадки.
    is_demo: bool = False

    # Поля, заполняемые скорингом.
    score: Optional[float] = Field(default=None, ge=0, le=100)
    score_details: Optional[Dict[str, float]] = None
    priority: Optional[str] = None
    is_suitable: Optional[bool] = None
    match_percentage: Optional[float] = Field(default=None, ge=0, le=100)

    @field_validator("id", "title", mode="before")
    @classmethod
    def strip_required_strings(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value


class Product(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    vendor: Optional[str] = None
    price: Optional[float] = Field(default=None, ge=0)
    currency: str = "RUB"
    url: Optional[str] = None
    category: Optional[str] = None
    description: Optional[str] = None
    sku: Optional[str] = None


class CommercialOfferItem(BaseModel):
    product: Product
    quantity: int = Field(default=1, gt=0)
    unit_price: float = Field(ge=0)
    total_price: float = Field(ge=0)
    margin_percent: Optional[float] = Field(default=None, ge=0)


class CommercialOffer(BaseModel):
    procurement_id: str = Field(min_length=1)
    procurement_title: str = Field(min_length=1)
    customer_name: Optional[str] = None
    nmck: Optional[float] = Field(default=None, ge=0)
    items: List[CommercialOfferItem] = Field(min_length=1)
    total_amount: float = Field(ge=0)
    validity_days: int = Field(default=14, gt=0, le=365)
    payment_terms: Optional[str] = None
    contract_format: Optional[str] = None
    generated_at: datetime = Field(default_factory=datetime.now)
    notes: Optional[str] = None
    file_path: Optional[str] = None


class FilterCriteria(BaseModel):
    max_nmck: float = Field(default=1_000_000.0, gt=0)
    keywords: List[str] = Field(default_factory=lambda: [
        "программное обеспечение", "ПО", "лицензия", "софт",
        "антивирус", "операционная система", "офис", "CRM", "ERP",
        "информационная безопасность", "СЗИ", "крипто"
    ])
    vendors: List[str] = Field(default_factory=lambda: [
        "Kaspersky", "Лаборатория Касперского", "Microsoft", "Astra", "Астра",
        "Базальт", "РЕД СОФТ", "Postgres", "1С", "Битрикс", "Контур",
        "КриптоПро", "Инферит", "Softline"
    ])
    # Флаг оставлен для совместимости. Фильтрация по нему выполняется скорингом.
    require_simplified: bool = True
    exclude_msp_only: bool = True
    min_score: float = Field(default=40.0, ge=0, le=100)

    @field_validator("keywords", "vendors")
    @classmethod
    def clean_terms(cls, values: List[str]) -> List[str]:
        return list(dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip()))


class ReportSummary(BaseModel):
    total_found: int = Field(ge=0)
    suitable_count: int = Field(ge=0)
    high_priority: int = Field(ge=0)
    medium_priority: int = Field(ge=0)
    low_priority: int = Field(ge=0)
    generated_at: datetime = Field(default_factory=datetime.now)
    procurements: List[Procurement] = Field(default_factory=list)


class ParseResult(BaseModel):
    success: bool
    count: int = Field(ge=0)
    procurements: List[Procurement] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    source: str = "mosreg"
    # Дополнительная статистика; старые клиенты могут её игнорировать.
    received_count: int = 0
    filtered_count: int = 0
    saved_count: int = 0
    used_demo: bool = False
