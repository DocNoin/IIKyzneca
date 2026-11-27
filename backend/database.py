"""
Простое хранилище для MVP (JSON-файл + in-memory).
Для продакшена заменить на SQLite / PostgreSQL.
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

from backend.schemas import Procurement

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATA_DIR.mkdir(exist_ok=True)
STORE_PATH = DATA_DIR / "procurements_store.json"

_lock = threading.Lock()
_cache: Dict[str, Procurement] = {}


def _load_store() -> Dict[str, dict]:
    if not STORE_PATH.exists():
        return {}
    try:
        with open(STORE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_store(data: Dict[str, dict]) -> None:
    with open(STORE_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, default=str)


def upsert_procurements(procurements: List[Procurement]) -> int:
    """Сохранить / обновить список закупок. Возвращает количество записанных."""
    with _lock:
        store = _load_store()
        count = 0
        for p in procurements:
            store[p.id] = p.model_dump(mode="json")
            _cache[p.id] = p
            count += 1
        _save_store(store)
        return count


def get_all(limit: int = 200) -> List[Procurement]:
    with _lock:
        if _cache:
            return list(_cache.values())[:limit]

        store = _load_store()
        result = []
        for item in list(store.values())[:limit]:
            try:
                # Восстановление datetime
                for field in ("publication_date", "application_deadline"):
                    if item.get(field) and isinstance(item[field], str):
                        item[field] = datetime.fromisoformat(item[field].replace("Z", "+00:00"))
                result.append(Procurement(**item))
            except Exception:
                continue
        return result


def get_by_id(pid: str) -> Optional[Procurement]:
    with _lock:
        if pid in _cache:
            return _cache[pid]
        store = _load_store()
        item = store.get(pid)
        if not item:
            return None
        try:
            for field in ("publication_date", "application_deadline"):
                if item.get(field) and isinstance(item[field], str):
                    item[field] = datetime.fromisoformat(item[field].replace("Z", "+00:00"))
            return Procurement(**item)
        except Exception:
            return None


def get_suitable(min_score: float = 40.0) -> List[Procurement]:
    return [p for p in get_all() if (p.score or 0) >= min_score]


def clear() -> None:
    with _lock:
        _cache.clear()
        if STORE_PATH.exists():
            STORE_PATH.unlink()
