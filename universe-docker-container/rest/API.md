# API — CUSTOMERS (UniVerse через UOPY)

Базовый URL: `http://{API_HOST}:{API_PORT}` из `.env` (по умолчанию `http://127.0.0.1:8099`).

Документация: `GET /docs` (Swagger UI), `GET /redoc`, `GET /openapi.json`.

## Список ручек

| # | Метод | Путь | Назначение | Успех | Ошибки |
|---|---|---|---|---|---|
| 1 | GET | `/health` | соединение с UniVerse + число записей | 200 | 502, 503 |
| 2 | GET | `/customers` | список с пагинацией | 200 | 502, 503 |
| 3 | POST | `/customers` | создать клиента | 201 + `Location` | 409, 422, 502, 503 |
| 4 | GET | `/customers/{customer_id}` | прочитать клиента | 200 | 404, 422, 502 |
| 5 | PUT | `/customers/{customer_id}` | полная замена | 200 | 404, 422, 502 |
| 6 | PATCH | `/customers/{customer_id}` | частичное обновление | 200 | 404, 422, 502 |
| 7 | DELETE | `/customers/{customer_id}` | удалить клиента | 204 | 404, 422, 502 |

Плюс служебные (генерирует FastAPI): `GET /docs`, `GET /redoc`, `GET /openapi.json`.

Аутентификации на уровне приложения нет — сервис рассчитан на доверенную сеть
(в проде ставить за reverse-proxy с API-key/mTLS).

## Модель Customer

```json
{ "id": "CUST-000001", "name": "Alice", "age": 30, "city": "Oslo" }
```

| поле | тип | обязательность | ограничения | атрибут UniVerse |
|---|---|---|---|---|
| `id` | string | в ответах всегда; при создании опционально (≤64) | без пробелов, `@ID` файла | `@ID` |
| `name` | string | да (кроме PATCH) | 1…100 символов | 1 (`ATTR_NAME`) |
| `age` | int \| null | нет | 0…130 | 2 (`ATTR_AGE`) |
| `city` | string \| null | нет | ≤100 символов | 3 (`ATTR_CITY`) |

`id` при создании можно не передавать — сервер выдаст `CUST-000001`, `CUST-000002`, …

## 1. GET /health

Проверяет, что UniRPC доступен и файл открывается, возвращает секцию `connection` без пароля.

```bash
curl -s http://127.0.0.1:8099/health
```
```json
{
  "status": "ok",
  "universe": "ok",
  "file": "CUSTOMERS",
  "reply": "6 records counted.",
  "connection": {
    "host": "127.0.0.1", "port": 31438, "user": "root", "password": "***",
    "account": "/data/uvtest", "service": "defcs", "timeout": 60, "file": "CUSTOMERS"
  }
}
```
`503` — UniVerse недоступен, `502` — ошибка UniVerse.

## 2. GET /customers

Параметры запроса:

| имя | тип | по умолчанию | описание |
|---|---|---|---|
| `limit` | int | 100 | размер страницы, 1…1000 |
| `offset` | int | 0 | смещение, ≥0 |

```bash
curl -s "http://127.0.0.1:8099/customers?limit=3&offset=0"
```
```json
{
  "total": 6,
  "limit": 3,
  "offset": 0,
  "items": [
    {"id": "CUST-000001", "name": "Customer 1", "age": 21, "city": "Berlin"},
    {"id": "CUST-000002", "name": "Customer 2", "age": 22, "city": "Lisbon"},
    {"id": "CUST-000003", "name": "Customer 3", "age": 23, "city": "Warsaw"}
  ]
}
```
`total` — всего записей в файле (не зависимо от страницы).

## 3. POST /customers

```bash
curl -s -X POST http://127.0.0.1:8099/customers \
  -H 'Content-Type: application/json' \
  -d '{"name":"Alice","age":30,"city":"Oslo"}'
```
```
HTTP/1.1 201 Created
location: /customers/CUST-000006
```
```json
{"id": "CUST-000006", "name": "Alice", "age": 30, "city": "Oslo"}
```
* `409` — запись с таким `id` уже есть (`{"detail":"customer already exists: ..."}`)
* `422` — не прошла валидация (`age=999`, пустое `name` и т. п.)

## 4. GET /customers/{customer_id}

```bash
curl -s http://127.0.0.1:8099/customers/CUST-000001
```
```json
{"id": "CUST-000001", "name": "Customer 1", "age": 21, "city": "Berlin"}
```
`404` — `{"detail":"customer not found: CUST-000001"}`.

## 5. PUT /customers/{customer_id}

Полная замена: `name` обязателен, отсутствующие `age`/`city` становятся пустыми.

```bash
curl -s -X PUT http://127.0.0.1:8099/customers/CUST-000001 \
  -H 'Content-Type: application/json' \
  -d '{"name":"Alice Cooper","age":32,"city":"Oslo"}'
```
```json
{"id": "CUST-000001", "name": "Alice Cooper", "age": 32, "city": "Oslo"}
```
`404` — записи нет (upsert не делается намеренно).

## 6. PATCH /customers/{customer_id}

Меняет только переданные поля. Внутри: `tx_start()` → `read(lock_flag=LOCK_EXCLUSIVE)`
→ `write` → `tx_commit()`, при ошибке — `tx_rollback()`.

```bash
curl -s -X PATCH http://127.0.0.1:8099/customers/CUST-000001 \
  -H 'Content-Type: application/json' -d '{"age":31}'
```
```json
{"id": "CUST-000001", "name": "Customer 1", "age": 31, "city": "Berlin"}
```
Пустое тело `{}` — вернёт текущее состояние без записи.

## 7. DELETE /customers/{customer_id}

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X DELETE \
  http://127.0.0.1:8099/customers/CUST-000001
```
```
204
```
Повторный `DELETE` (или `GET` после него) → `404`.

## Форматы ошибок

| код | тело | когда |
|---|---|---|
| 404 | `{"detail":"customer not found: ID"}` | записи нет |
| 409 | `{"detail":"customer already exists: ID"}` | `POST` с занятым `id` |
| 422 | `{"detail":[{"loc":["body","age"],"msg":"Input should be less than or equal to 130","type":"less_than_equal"}]}` | валидация pydantic |
| 502 | `{"detail":"UniVerse error: ..."}` | `uopy.UOError` |
| 503 | `{"detail":"UniVerse unavailable: ..."}` | не удалось подключиться к UniRPC |

Полный CRUD-прогон в одну команду: `./smoke.sh` (или `make smoke`).
