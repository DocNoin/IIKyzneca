"""Источник закупок Московской области.

Живой HTML-поиск оставлен best-effort: структура площадки может меняться и
часть страниц формируется JavaScript. Если живой поиск не дал пригодных
результатов, при включённом флаге используется явно помеченный demo-набор.
"""

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from backend.schemas import FilterCriteria, Procurement, ProcurementStatus
from backend.sources.base import BaseSource

logger = logging.getLogger(__name__)

BASE_URL = "https://easuz.mosreg.ru"
SEARCH_URL = f"{BASE_URL}/tenders"


class MosregSource(BaseSource):
    name = "mosreg"

    def __init__(self, use_demo_fallback: bool = True, timeout: int = 15):
        self.use_demo_fallback = use_demo_fallback
        self.timeout = max(1, int(timeout))
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        })

    def search(self, criteria: FilterCriteria, limit: int = 50) -> List[Procurement]:
        """Ищет живые закупки; если после фильтрации их нет — включает demo fallback."""
        if limit <= 0:
            return []

        live_results: List[Procurement] = []
        try:
            live_results = self._try_live_search(criteria, limit)
            logger.info("Mosreg live search returned %s raw items", len(live_results))
        except requests.RequestException as exc:
            logger.warning("Mosreg live search request failed: %s", exc)
        except Exception:
            logger.exception("Unexpected error during Mosreg live search")

        live_filtered = self._apply_criteria(live_results, criteria)
        if live_filtered:
            return live_filtered[:limit]

        if self.use_demo_fallback:
            logger.info("No suitable live Mosreg records; loading demo fallback")
            demo_items = self._load_demo(criteria, limit)
            demo_filtered = self._apply_criteria(demo_items, criteria)
            return demo_filtered[:limit]

        return []

    def get_by_id(self, procurement_id: str) -> Optional[Procurement]:
        """Ищет закупку сначала в demo-наборе, затем пробует открыть live-карточку."""
        if not procurement_id:
            return None

        for item in self._load_demo(FilterCriteria(), limit=1000):
            if item.id == procurement_id or item.id.endswith(str(procurement_id)):
                return item

        raw_id = procurement_id.removeprefix("mosreg-")
        url = f"{BASE_URL}/tenders/{raw_id}"
        try:
            response = self.session.get(url, timeout=self.timeout)
            response.raise_for_status()
            return self._parse_detail_page(response.text, raw_id, response.url)
        except requests.RequestException as exc:
            logger.warning("Could not fetch Mosreg procurement %s: %s", procurement_id, exc)
            return None

    def health_check(self) -> bool:
        try:
            response = self.session.get(BASE_URL, timeout=min(self.timeout, 5))
            return response.status_code < 500
        except requests.RequestException:
            return False

    def _try_live_search(self, criteria: FilterCriteria, limit: int) -> List[Procurement]:
        """Best-effort HTML search. Selectors and URL must be verified against the live site."""
        params = {"search": "программное обеспечение", "page": 1}
        response = self.session.get(SEARCH_URL, params=params, timeout=self.timeout)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        cards = soup.select(
            ".tender-card, .procurement-item, [data-tender-id], .list-item"
        )
        if not cards:
            cards = soup.find_all("a", href=re.compile(r"/(?:tenders|Trade/ViewTrade)/\d+", re.I))

        results: List[Procurement] = []
        seen = set()
        for card in cards:
            try:
                item = self._parse_card(card)
                if item and item.id not in seen:
                    results.append(item)
                    seen.add(item.id)
                if len(results) >= limit:
                    break
            except (AttributeError, TypeError, ValueError):
                logger.debug("Skipping malformed Mosreg search card", exc_info=True)
        return results

    def _parse_card(self, card) -> Optional[Procurement]:
        """Извлекает доступные поля из элемента списка закупок."""
        link = card if getattr(card, "name", None) == "a" else card.find("a", href=True)
        if not link:
            return None

        href = (link.get("href") or "").strip()
        if not href:
            return None
        full_url = urljoin(BASE_URL, href)
        match = re.search(r"(?:/tenders/|/Trade/ViewTrade/)(\d+)", href, re.I)
        pid = match.group(1) if match else href.rstrip("/").split("/")[-1]
        if not pid:
            return None

        title = self._clean_text(link.get_text(" ", strip=True))
        if len(title) < 8 and getattr(card, "name", None) != "a":
            title = self._clean_text(card.get_text(" ", strip=True))
        if len(title) < 8:
            return None

        card_text = self._clean_text(card.get_text(" ", strip=True))
        nmck = self._extract_money(card_text)
        return Procurement(
            id=f"mosreg-{pid}", source=self.name, title=title[:500],
            description=card_text[:2000] if card_text != title else None,
            nmck=nmck, url=full_url, platform="ЕАСУЗ Московской области",
            raw_data={"source": "live_html_card", "href": href}, is_demo=False,
        )

    def _parse_detail_page(self, html: str, pid: str, url: str) -> Optional[Procurement]:
        """Пытается извлечь поля карточки из HTML; неизвестные поля оставляет пустыми."""
        soup = BeautifulSoup(html, "html.parser")
        page_text = self._clean_text(soup.get_text(" ", strip=True))
        title_el = soup.find("h1") or soup.select_one(
            ".tender-title, .page-title, [class*='title']"
        )
        title = self._clean_text(title_el.get_text(" ", strip=True)) if title_el else ""
        if not title:
            title = f"Закупка {pid}"

        customer = self._extract_label_value(soup, page_text, (
            "Заказчик", "Наименование заказчика", "Организация-заказчик",
        ))
        inn = self._extract_inn(page_text)
        nmck = self._extract_labeled_money(soup, page_text)
        deadline_text = self._extract_label_value(soup, page_text, (
            "Окончание подачи заявок", "Дата окончания подачи заявок",
            "Срок подачи заявок", "Окончание срока подачи предложений",
        ))
        publication_text = self._extract_label_value(soup, page_text, (
            "Дата размещения", "Дата публикации", "Размещено",
        ))
        procedure = self._extract_label_value(soup, page_text, (
            "Способ определения поставщика", "Способ закупки", "Тип процедуры",
        ))
        law = self._extract_label_value(soup, page_text, ("Закон", "Правовое основание"))
        status = self._parse_status(page_text)

        return Procurement(
            id=f"mosreg-{pid}", source=self.name, title=title[:500],
            description=page_text[:5000] if page_text else None,
            customer_name=customer, customer_inn=inn, nmck=nmck,
            publication_date=self._parse_datetime(publication_text),
            application_deadline=self._parse_datetime(deadline_text),
            procedure_type=procedure, law=law, status=status,
            has_tz=self._detect_tz(soup, page_text), url=url,
            platform="ЕАСУЗ Московской области", is_demo=False,
            raw_data={"source": "live_html_detail", "page_title": title},
        )

    def _load_demo(self, criteria: FilterCriteria, limit: int) -> List[Procurement]:
        """Загружает демонстрационный JSON; каждая такая запись помечается is_demo=True."""
        demo_path = Path(__file__).resolve().parents[2] / "data" / "demo_procurements.json"
        if not demo_path.exists():
            logger.warning("Demo file not found: %s; generating sample records", demo_path)
            return self._generate_synthetic_demo(criteria, limit)

        try:
            with demo_path.open("r", encoding="utf-8") as file:
                raw = json.load(file)
            if not isinstance(raw, list):
                raise ValueError("Корневой элемент demo_procurements.json должен быть списком")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.error("Could not read demo procurements: %s", exc)
            return self._generate_synthetic_demo(criteria, limit)

        result: List[Procurement] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                logger.warning("Skipping demo row %s: expected object", index)
                continue
            try:
                payload = dict(item)
                payload["id"] = str(payload.get("id") or f"mosreg-demo-{index + 1}")
                payload["source"] = self.name
                payload["title"] = str(payload.get("title") or "").strip()
                payload["publication_date"] = self._parse_datetime(payload.get("publication_date"))
                payload["application_deadline"] = self._parse_datetime(payload.get("application_deadline"))
                payload["platform"] = payload.get("platform") or "ЕАСУЗ МО / демоданные"
                payload["raw_data"] = item
                payload["is_demo"] = True
                result.append(Procurement.model_validate(payload))
            except Exception as exc:
                logger.warning("Skipping invalid demo row %s: %s", index, exc)
        return result[:limit]

    def _generate_synthetic_demo(self, criteria: FilterCriteria, limit: int) -> List[Procurement]:
        """Минимальный резервный набор, если JSON-файл отсутствует или повреждён."""
        now = datetime.now(timezone.utc)
        samples = [
            ("Поставка лицензий на антивирусное программное обеспечение Kaspersky", 485000,
             "ГКУ МО «Центр информационной безопасности»", ["антивирус", "Kaspersky", "ПО"]),
            ("Права использования серверной ОС Astra Linux", 720000,
             "Министерство цифрового развития МО", ["операционная система", "Astra", "ПО"]),
            ("Поставка офисного программного обеспечения", 310000,
             "ГБУЗ МО «Наро-Фоминская больница»", ["программное обеспечение", "офис"]),
            ("Средства криптографической защиты информации КриптоПро", 195000,
             "ГКУ МО «Центр информационной безопасности»", ["крипто", "КриптоПро", "СЗИ"]),
        ]
        result = []
        for index, (title, nmck, customer, keywords) in enumerate(samples[:limit]):
            result.append(Procurement(
                id=f"mosreg-synth-{index + 1}", source=self.name, title=title,
                customer_name=customer, nmck=nmck,
                publication_date=now - timedelta(days=3 + index),
                application_deadline=now + timedelta(days=7 + index * 2),
                procedure_type="Запрос котировок", law="44-ФЗ",
                has_tz=index % 2 == 0,
                payment_terms="30 дней с момента поставки",
                contract_format="по шаблону заказчика",
                url=f"{BASE_URL}/tenders/{100000 + index}",
                platform="Демонстрационные данные", keywords_matched=keywords,
                is_demo=True, raw_data={"synthetic_demo": True},
            ))
        return result

    def _apply_criteria(self, items: List[Procurement], criteria: FilterCriteria) -> List[Procurement]:
        """Лёгкая фильтрация источника; бизнес-фильтры повторно применяет parser."""
        filtered: List[Procurement] = []
        terms = [term for term in (criteria.keywords + criteria.vendors) if term.strip()]
        for item in items:
            if item.nmck is not None and item.nmck > criteria.max_nmck:
                continue
            text = f"{item.title or ''} {item.description or ''}".casefold()
            matched = [term for term in terms if term.casefold() in text]
            # Если карточка содержит уже рассчитанные совпадения, сохраняем их.
            if not matched and item.keywords_matched:
                matched = list(item.keywords_matched)
            if terms and not matched:
                continue
            item.keywords_matched = list(dict.fromkeys(matched))
            filtered.append(item)
        return filtered

    @staticmethod
    def _clean_text(value: str) -> str:
        return re.sub(r"\s+", " ", value or "").strip()

    @staticmethod
    def _extract_money(text: str, require_currency: bool = True) -> Optional[float]:
        suffix = r"\s*(?:₽|руб(?:\.|лей|ля)?|RUB)" if require_currency else r"(?:\s*(?:₽|руб(?:\.|лей|ля)?|RUB))?"
        match = re.search(r"(?<!\d)(\d[\d\s\u00a0]*(?:[,.]\d{1,2})?)" + suffix, text, re.I)
        if not match:
            return None
        try:
            return float(re.sub(r"[\s\u00a0]", "", match.group(1)).replace(",", "."))
        except ValueError:
            return None

    def _extract_labeled_money(self, soup: BeautifulSoup, page_text: str) -> Optional[float]:
        labels = ("Начальная (максимальная) цена", "Начальная цена", "НМЦК", "Цена контракта")
        for label in labels:
            value = self._extract_label_value(soup, page_text, (label,))
            amount = self._extract_money(value or "", require_currency=False)
            if amount is not None:
                return amount
        return self._extract_money(page_text)

    @staticmethod
    def _extract_label_value(soup: BeautifulSoup, page_text: str, labels) -> Optional[str]:
        # Сначала пробуем пары label/value в DOM.
        for label in labels:
            node = soup.find(string=re.compile(re.escape(label), re.I))
            if node and node.parent:
                parent = node.parent
                candidate = parent.get_text(" ", strip=True)
                if candidate.casefold() == label.casefold() and parent.parent:
                    candidate = parent.parent.get_text(" ", strip=True)
                candidate = re.sub(re.escape(label), "", candidate, count=1, flags=re.I).strip(" :\t")
                if candidate:
                    return candidate[:500]
            # Fallback по сплошному тексту страницы.
            match = re.search(re.escape(label) + r"\s*[:—-]?\s*(.{1,250}?)(?=\s{2,}|$)", page_text, re.I)
            if match:
                return match.group(1).strip()
        return None

    @staticmethod
    def _extract_inn(text: str) -> Optional[str]:
        match = re.search(r"(?:ИНН\s*[:№]?\s*)(\d{10}|\d{12})", text, re.I)
        return match.group(1) if match else None

    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or not value.strip():
            return None
        value = value.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed
        except ValueError:
            pass
        for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _parse_status(text: str) -> ProcurementStatus:
        lowered = text.casefold()
        if any(word in lowered for word in ("отменена", "отменён", "отменен")):
            return ProcurementStatus.CANCELLED
        if any(word in lowered for word in ("прием предложений", "приём предложений", "подача заявок", "прием заявок")):
            return ProcurementStatus.ACCEPTING
        if any(word in lowered for word in ("подведение итогов", "рассмотрение заявок", "оценка заявок")):
            return ProcurementStatus.EVALUATION
        if any(word in lowered for word in ("закупка завершена", "контракт заключен", "контракт заключён", "определен поставщик")):
            return ProcurementStatus.FINISHED
        return ProcurementStatus.UNKNOWN

    @staticmethod
    def _detect_tz(soup: BeautifulSoup, text: str) -> Optional[bool]:
        if re.search(r"техническ(?:ое|ого) задани|описание объекта закупки", text, re.I):
            return True
        if soup.select_one("a[href*='document'], a[href*='download'], .documents a"):
            return True
        return None


def get_mosreg_source(use_demo: bool = True) -> MosregSource:
    return MosregSource(use_demo_fallback=use_demo)
