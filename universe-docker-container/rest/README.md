# rest — REST API над UniVerse (FastAPI + UOPY)

CRUD для файла `CUSTOMERS` в UniVerse. Доступ к данным — через **UOPY** (UniRPC),
с пулом сессий, транзакциями и блокировками.

```
rest/
├── .env                 # параметры стенда (уже заполнен)
├── .env.example         # шаблон
├── requirements.txt
├── bootstrap.py         # создаёт файл CUSTOMERS и колонки (идемпотентно)
├── smoke.sh             # прогон полного CRUD через curl
└── app/
    ├── config.py        # чтение .env
    ├── models.py        # pydantic-модели
    ├── db.py            # пул сессий UOPY + CRUD-примитивы
    └── main.py          # FastAPI-эндпоинты
```

## Установка

Окружение управляется через [uv](https://docs.astral.sh/uv/) (`pyproject.toml`):

```bash
cd rest
uv sync                 # создаст .venv и поставит зависимости
```

Вариант без uv (pip):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

`.env` уже создан; параметры:

| переменная | смысл | пример |
|---|---|---|
| `UV_HOST`, `UV_PORT` | адрес UniRPC | `127.0.0.1`, `31438` |
| `UV_USER`, `UV_PASSWORD` | **ОС-пользователь контейнера** (не `UV_USERS`) | `root` / `root` |
| `UV_ACCOUNT` | аккаунт UniVerse | `/data/uvtest` |
| `UV_SERVICE` | сервис UniRPC | `defcs` |
| `UV_FILE` | имя файла | `CUSTOMERS` |
| `ATTR_NAME/AGE/CITY` | номера атрибутов | `1/2/3` |
| `API_HOST/API_PORT` | адрес самого REST | `127.0.0.1` / `8099` |
| `POOL_SIZE` | сессий UOPY на процесс | `4` |

## Подготовка данных и запуск

```bash
uv run python bootstrap.py --seed 5        # файл + колонки + 5 демо-записей

uv run uvicorn app.main:app --host 127.0.0.1 --port 8099        # foreground
uv run uvicorn app.main:app --reload --port 8099                # с авто-перезагрузкой
# Swagger UI: http://127.0.0.1:8099/docs
```

То же через `make`:

| команда | что делает |
|---|---|
| `make install` | `uv sync` (создать/обновить `.venv`) |
| `make run` | сервер в foreground через `uv run` |
| `make dev` | то же с `--reload` |
| `make start` / `make stop` / `make restart` | фоновый запуск (pid в `.uvicorn.pid`, лог `logs/api.log`) |
| `make status` / `make logs` | состояние / `tail -f` лога |
| `make bootstrap` / `make seed` / `make reset` | файл и колонки / +5 записей / пересоздать файл |
| `make health` / `make smoke` / `make docs` | `/health`, сквозной CRUD, адрес Swagger |
| `make shell` | `uv run python` с зависимостями проекта |
| `make clean` / `make distclean` | кеши и логи / + удалить `.venv` и `uv.lock` |

> `uv run` запускает команду дочерним процессом, поэтому для фонового режима
> `make start` использует `.venv/bin/uvicorn` напрямую — `kill` по pid из
> `uv run` может оставить uvicorn сиротой и держать порт.

`bootstrap.py --reset` удаляет файл и создаёт заново (type 18, modulo 101,
separation 4 — хеш с фиксированным модулем).

## Эндпоинты

Подробная спецификация с примерами запросов/ответов: [API.md](API.md).


| метод | путь | что делает | коды |
|---|---|---|---|
| GET | `/health` | соединение с UV + число записей | 200, 502, 503 |
| GET | `/customers?limit=&offset=` | список с пагинацией | 200 |
| POST | `/customers` | создать (`id` опционален) | 201 + `Location`, 409, 422 |
| GET | `/customers/{id}` | прочитать | 200, 404 |
| PUT | `/customers/{id}` | полная замена | 200, 404, 422 |
| PATCH | `/customers/{id}` | частичное обновление (транзакция + блокировка) | 200, 404 |
| DELETE | `/customers/{id}` | удалить | 204, 404 |

```bash
B=http://127.0.0.1:8099
curl -s $B/health

curl -s -X POST $B/customers -H 'Content-Type: application/json' \
     -d '{"name":"Alice","age":30,"city":"Oslo"}'
curl -s "$B/customers?limit=3&offset=0"
curl -s $B/customers/CUST-000001
curl -s -X PATCH $B/customers/CUST-000001 -H 'Content-Type: application/json' -d '{"age":31}'
curl -s -X PUT   $B/customers/CUST-000001 -H 'Content-Type: application/json' \
     -d '{"name":"Alice Cooper","age":32,"city":"Oslo"}'
curl -s -o /dev/null -w '%{http_code}\n' -X DELETE $B/customers/CUST-000001
```

Полный прогон: `./smoke.sh` (нужен запущенный сервер).

## Как устроено

* `app/db.py` — LIFO-пул UOPY-сессий (`POOL_SIZE`), одна сессия на запрос,
  переоткрытия нет. `PATCH` выполняется в `tx_start()/tx_commit()` с
  `LOCK_EXCLUSIVE` на записи, с `tx_rollback()` при ошибке.
* `app/main.py` — синхронные вьюхи (FastAPI уводит их в threadpool), поэтому
  UOPY-сессии не блокируют event loop.
* Ошибки UniVerse (`uopy.UOError`) → 502, недоступность сервера → 503,
  отсутствие записи → 404, дубль `@ID` → 409.

## Ограничения и прод

* `UV_USER=root/root` — только для dev. Заведите отдельного ОС-пользователя в
  `Dockerfile` и положите его в `.env` (файл стоит исключить из git).
* `GET /customers` сначала получает все ключи (`SELECT` + `LIST`), затем читает
  страницу батчем. Для больших файлов (сотни тысяч записей) это дорого —
  выносите фильтры/пагинацию в TCL-запрос или в отдельный ключ-индекс.
* Пул сессий живёт в процессе: при запуске нескольких воркеров (`--workers N`)
  каждая реплика создаёт свои `POOL_SIZE` соединений (и каждая сессия считается
  пользователем в лицензии UV).
* Транзакции/блокировки — штатные средства UniVerse; для распределённых
  сценариев (UV + Postgres и т.п.) нужен свой outbox/saga.
