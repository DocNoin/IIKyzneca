"""Связь фронтенда с Backend (FastAPI) и источник демо-данных.

ВНИМАНИЕ: перечисленные эндпоинты предложены и ещё НЕ подтверждены участником,
который пишет Backend. Согласуйте пути, параметры и имена полей до интеграции.
Пока Backend не готов, приложение работает на data/demo_procurements.json.

Предлагаемые эндпоинты:
    GET  /procurements                       — список закупок
    GET  /procurements/{procurement_id}      — одна закупка
    GET  /procurements/{procurement_id}/products — подобранные товары (необязательный)
    POST /offers/generate                    — генерация КП на стороне Backend (необязательный)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Optional

import requests

from services.config import BACKEND_TIMEOUT_SEC, BACKEND_URL, DEMO_PROCUREMENTS_PATH


class BackendError(Exception):
    """Ошибка при обращении к Backend. Содержит HTTP-код, если он был получен."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class BackendClient:
    """Минимальный HTTP-клиент. Все сетевые ошибки превращаются в BackendError."""

    def __init__(self, base_url: str = BACKEND_URL, timeout: float = BACKEND_TIMEOUT_SEC) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"
        try:
            response = requests.request(method, url, timeout=self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise BackendError(f"Нет связи с Backend ({url}): {exc}") from exc

        if not response.ok:
            raise BackendError(
                f"Backend вернул ошибку {response.status_code} на {path}",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise BackendError(f"Backend вернул ответ, который не является JSON: {path}") from exc

    def get_procurements(self) -> list[dict[str, Any]]:
        """GET /procurements — список закупок."""
        data = self._request("GET", "/procurements")
        if not isinstance(data, list):
            raise BackendError("Ожидался список закупок, получен другой формат ответа")
        return data

    def get_procurement(self, procurement_id: str) -> dict[str, Any]:
        """GET /procurements/{id} — одна закупка."""
        data = self._request("GET", f"/procurements/{procurement_id}")
        if not isinstance(data, dict):
            raise BackendError("Ожидался объект закупки, получен другой формат ответа")
        return data

    def get_procurement_products(self, procurement_id: str) -> Optional[list[dict[str, Any]]]:
        """GET /procurements/{id}/products. Возвращает None, если эндпоинт ещё не реализован."""
        try:
            data = self._request("GET", f"/procurements/{procurement_id}/products")
        except BackendError as exc:
            if exc.status_code == 404:
                return None
            raise
        return data if isinstance(data, list) else None

    def generate_offer(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST /offers/generate — генерация КП на стороне Backend (необязательный метод)."""
        data = self._request("POST", "/offers/generate", json=payload)
        if not isinstance(data, dict):
            raise BackendError("Ожидался объект с результатом генерации КП")
        return data


def load_demo_procurements(path=DEMO_PROCUREMENTS_PATH) -> list[dict[str, Any]]:
    """Читает демонстрационные закупки. При ошибке чтения возвращает пустой список."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = raw.get("procurements", []) if isinstance(raw, dict) else raw
    return [item for item in items if isinstance(item, dict)]


@dataclass
class LoadResult:
    """Результат загрузки закупок вместе с источником и предупреждением."""

    procurements: list[dict[str, Any]]
    source: str                 # "demo" или "backend"
    warning: Optional[str] = None


def load_procurements(use_backend: bool, client: Optional[BackendClient] = None) -> LoadResult:
    """Загружает закупки из Backend. Если Backend недоступен, переходит на демо-данные."""
    if not use_backend:
        return LoadResult(load_demo_procurements(), source="demo")

    client = client or BackendClient()
    try:
        return LoadResult(client.get_procurements(), source="backend")
    except BackendError as exc:
        return LoadResult(
            load_demo_procurements(),
            source="demo",
            warning=f"Backend недоступен, показаны демо-данные. {exc}",
        )
