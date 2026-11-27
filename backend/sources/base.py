from abc import ABC, abstractmethod
from typing import List, Optional
from backend.schemas import Procurement, FilterCriteria


class BaseSource(ABC):
    """Базовый класс источника закупок."""

    name: str = "base"

    @abstractmethod
    def search(self, criteria: FilterCriteria, limit: int = 50) -> List[Procurement]:
        """Поиск закупок по критериям."""
        pass

    @abstractmethod
    def get_by_id(self, procurement_id: str) -> Optional[Procurement]:
        """Получить детальную информацию по ID."""
        pass

    def health_check(self) -> bool:
        """Проверка доступности источника."""
        return True
