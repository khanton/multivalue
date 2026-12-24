# python-client — доступ к UniVerse из Python (без ORM)

Минимальный клиент: **stdlib, без зависимостей**. Работает через `uvsh` в контейнере
(`docker compose exec`) либо по SSH, и через BASIC-мост `UVPY.*`, который
раскладывается в аккаунт автоматически при первом вызове.

## Быстрый старт

```bash
python3 python-client/example_build_and_read.py
```

```python
from uv import UniVerse

uv = UniVerse(account="/data/uvtest")                 # docker compose exec
# uv = UniVerse(account="/data/uvtest",               # или по SSH, без docker socket
#               ssh="root@127.0.0.1", ssh_port=20022, ssh_key="/path/id_uv",
#               ssh_options=["-o", "StrictHostKeyChecking=no",
#                            "-o", "UserKnownHostsFile=/dev/null"])

uv.ensure_bridge()                                    # BASIC-мост + каталогизация

# создать файл: type 18 = хеш с ФИКСИРОВАННЫМ модулем; 30 = динамический; 19 = каталог
uv.create_file("CUSTOMERS", file_type=18, modulo=101, separation=4, recreate=True)

# словарь (SQL-колонки): имя -> атрибут | (атрибут, конверсия, заголовок)
uv.define_fields("CUSTOMERS", {"NAME": 1, "AGE": (2, "MR2"), "CITY": (3, "", "CITY")})

# пакетная запись: один вызов uvsh на весь батч, upsert по @ID
uv.insert("CUSTOMERS", [
    {"_id": "C001", "a1": "Alice", "a2": "30", "a3": "Oslo"},
    {"_id": "C002", "a1": "Bob",   "a2": "41", "a3": "Berlin"},
])

uv.select("CUSTOMERS", columns={"NAME": 1, "AGE": 2, "CITY": 3})
# [{'CITY': 'Berlin', 'NAME': 'Bob', 'AGE': '41', '_id': 'C002'},
#  {'CITY': 'Oslo', 'NAME': 'Alice', 'AGE': '30', '_id': 'C001'}]

uv.get("CUSTOMERS", "C001")        # одна запись или None
uv.delete("CUSTOMERS", "C002")
uv.count("CUSTOMERS")              # 1
uv.stats("CUSTOMERS")              # {'file_type': '18', 'modulo': '101', 'separation': '4', 'records': 1}
uv.sql("SELECT COUNT(*) FROM CUSTOMERS;")   # SQL из TCL (вывод «как в терминале»)
```

## API

| метод | назначение |
|---|---|
| `ensure_bridge()` | разложить и скомпилировать `UVPY.*` в `BP` аккаунта (идемпотентно) |
| `create_file(name, file_type=18, modulo=101, separation=4, recreate=False)` | `CREATE.FILE` |
| `delete_file(name)` | `DELETE.FILE` |
| `define_fields(name, fields)` | элементы словаря (D-тип) → колонки для `SELECT`/`LIST` |
| `insert(name, records)` | пакетная запись/upsert, ключи `_id` + `a1..aN` или `1..N` |
| `select(name, limit=None, columns=None)` | чтение всех записей (NDJSON из BASIC) |
| `get(name, rec_id, columns=None)` | чтение одной записи |
| `delete(name, rec_id)` | удаление записи |
| `count(name)` / `stats(name)` | число записей / тип, модуль, separation, число записей |
| `sentence(tcl)` / `sql(query)` | произвольное TCL-предложение / SQL |

## Как это устроено

* `basic/UVPY.LOAD` — читает wire-файл (`/tmp/uvpy_wire.txt`) и делает `WRITE` по строке
  на запись; поля разделены `CHAR(31)`. Один вызов на весь батч.
* `basic/UVPY.DUMP` — `SELECT` + `READNEXT` + `READ`, печатает NDJSON (по объекту на строку),
  экранирование делает сам BASIC.
* `basic/UVPY.GET`, `UVPY.DEL`, `UVPY.META` — чтение одной записи, удаление, словарь.
* Python только формирует wire-файл/предложение и парсит JSON — никаких зависимостей.

Замеры на этом стенде (контейнер `universe-server`, аккаунт `/data/uvtest`):

| операция | время |
|---|---|
| запись 1000 записей (один батч) | ~0.34 c |
| чтение 1000 записей (NDJSON) | ~0.22 c |
| одиночный `get`/`count` (docker exec) | ~150–200 мс (накладные расходы процесса) |

## Ограничения (важно)

* Нет ORM, миграций и распределённых транзакций: каждая операция — отдельная сессия
  `uvsh`; согласованность держится на блокировках записей внутри UniVerse.
  Многошаговую транзакцию нужно писать как BASIC-сабрутину и вызывать её целиком.
* Значения не должны содержать `\n` и `0x1f` (разделитель wire-файла); `@ID` — без пробелов.
  Для произвольных бинарных данных нужен другой протокол (UCI/UOPY или base64-поля).
* Вывод `sql()` — экранный (переносы по ширине), не для машинного парсинга;
  для данных используйте `select()`.
* Нужен доступ к контейнеру: docker socket на хосте либо SSH-ключ внутри контейнера.
  Порт UniRPC (31438) для этого способа не используется.

## UOPY — нативный Python-доступ (если лицензия позволяет)

`uopy` — штатный Python API Rocket: постоянное соединение по UniRPC (31438),
транзакции, блокировки, `DynArray`, вызов BASIC-сабрутин. В UniVerse 14.2.1
серверная часть **уже встроена** — на сервер ничего ставить не нужно (проверено).

### Что нужно завести

1. **Клиент**: `pip install uopy` (проверено: uopy 1.5.0, Python 3.13).
2. **UniRPC 31438** доступен с клиента (в `docker-compose.yml` уже
   `31438:31438`; внутри docker-сети — `universe-server:31438`).
3. **ОС-пользователь контейнера с паролем** — UOPY аутентифицируется по
   системным пользователям, а не по `UV_USERS`:
   `root/root`, `qa/no1wayQA`, `u2dev/u2dev` работают;
   пустой пароль или `uvdb` → `UOError [80011] user name or password is incorrect`.
   Для прода завести отдельного пользователя в `Dockerfile`
   (`useradd ... -p $(openssl passwd -1 ...)`) — не `root`.
4. **Аккаунт UniVerse**: каталог, например `/data/uvtest`.
5. **Лицензия**: каждая UOPY-сессия считается пользователем UV — проверить
   `uvregen -u N` / покрытие лицензии.

### Пример

```python
import uopy

s = uopy.connect(host="127.0.0.1", port=31438, user="qa", password="no1wayQA",
                 account="/data/uvtest")
f = uopy.File("CUSTOMERS", session=s)
f.read("C00001").to_list()                        # ['Customer 1', '21', 'Berlin']
f.write("C09999", uopy.DynArray(["X", "1", "Oslo"], session=s))
s.tx_start(); ...; s.tx_commit()                  # транзакции
uopy.Command("COUNT CUSTOMERS", session=s).run()  # TCL
s.close()
```

Полный сценарий: `python3 python-client/example_uopy.py`
(нужен venv с `uopy`: `python3 -m venv /tmp/v && /tmp/v/bin/pip install -r python-client/requirements-uopy.txt`).

### Замеры на этом стенде

| операция | UOPY | uvsh + BASIC-мост |
|---|---|---|
| connect | 56 мс | — |
| одиночное чтение | **0.3 мс** | ~150–200 мс |
| 1000 записей (`read_records`) | **10 мс** | 220 мс |
| транзакции / блокировки записей | да (`tx_*`, `LOCK_*`) | нет (только внутри одной BASIC-программы) |

Вывод: если UOPY доступен — для интеграции лучше он; `uvsh`-мост остаётся
вариантом «без зависимостей и без лицензионных вопросов».

## Если нужен «настоящий» SQL/ORM

* **UV/ODBC client driver** от Rocket + `pyodbc` (серверная часть в образе уже есть:
  `uvodbc.config`, DSN `<localuv>` → service `uvserver`; клиентского драйвера в поставке нет).
* **U2 JDBC** (`uvjdbc.jar`) + `jaydebeapi`.
* **UOPY** (`pip install uopy`) — нативный Python-доступ к файлам и сабрутинам через UniRPC
  (на этом стенде **проверено работает**, см. раздел выше).
* Либо ETL нужных файлов в Postgres и обычный Django ORM по реплике.
