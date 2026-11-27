# Procurement AI (Mosreg)

MVP системы автоматизации поиска и квалификации закупок ПО малого объёма  
(Московская область, источник: ЕАСУЗ / easuz.mosreg.ru) + подготовка КП по каталогу Softline.

## Что умеет

1. **Поиск и скоринг** — загрузка/парсинг закупок (demo + попытка live), фильтрация по критериям хакатона, скоринг 0–100, приоритеты.
2. **Отчётность** — структурированный отчёт (JSON / Excel), список подходящих заявок.
3. **Каталог** — поиск товаров (локальный каталог, имитация store.softline.ru).
4. **КП** — генерация коммерческого предложения в .docx по шаблону.

## Структура

```
procurement_ai/
├── backend/
│   ├── main.py          # FastAPI
│   ├── schemas.py
│   ├── parser.py
│   ├── filters.py
│   ├── scoring.py
│   ├── reports.py
│   ├── database.py
│   └── sources/
│       ├── base.py
│       └── mosreg.py    # только Mosreg
├── services/
│   ├── catalog.py
│   └── document_generator.py
├── frontend/            # Streamlit (друг)
├── data/
│   ├── demo_procurements.json
│   └── products.json
├── templates/
│   └── commercial_offer.docx
├── output/
├── requirements.txt
└── README.md
```

## Быстрый старт

```bash
cd procurement_ai
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Backend
uvicorn backend.main:app --reload --port 8000
```

API: http://localhost:8000/docs

### Основные эндпоинты

| Метод | Путь | Описание |
|-------|------|----------|
| POST | `/parse` | Запуск поиска + фильтр + скоринг |
| GET  | `/procurements` | Список закупок (можно `suitable_only=true`) |
| GET  | `/procurements/{id}` | Одна закупка |
| GET  | `/report` | Сводка |
| GET  | `/products/search?q=...` | Поиск в каталоге Softline |
| POST | `/offer/generate` | Генерация КП |

Пример запуска парсинга (demo):

```bash
curl -X POST http://localhost:8000/parse \
  -H "Content-Type: application/json" \
  -d '{"use_demo": true, "limit": 20, "min_score": 40}'
```

## Критерии отбора (из задания хакатона)

- ПО (инфраструктурное / отраслевое), ключевые вендоры
- Сумма (НМЦК) ≤ 1 000 000 ₽
- Упрощённая подача КП (запрос котировок / предложений)
- Исключить «только для МСП»
- Фиксировать наличие ТЗ, условия оплаты, формат договора
- Каталог товаров: store.softline.ru (в MVP — локальный JSON)

## Замечания

- Live-парсинг Mosreg часто упирается в JS. По умолчанию `use_demo=true` — стабильные данные для демо.
- Для продакшена: Playwright + ротация прокси или официальный агрегатор/API.
- Маржинальность в КП — фиксированный % (по умолчанию 12%), на сайте Softline маржа не указана.

## Frontend

Друг делает Streamlit-дашборд в `frontend/`. Backend готов принимать CORS с любого origin.
