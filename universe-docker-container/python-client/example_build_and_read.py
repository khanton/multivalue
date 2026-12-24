#!/usr/bin/env python3
"""Создать файл UniVerse, загрузить в него данные и прочитать обратно.

Запуск (с хоста, где работает docker compose):
    python3 python-client/example_build_and_read.py
"""

import time

from uv import UniVerse

ACCOUNT = "/data/uvtest"
FILE = "CUSTOMERS"
CITIES = ["Oslo", "Berlin", "Lisbon", "Warsaw"]
# описание словаря: имя -> (атрибут, конверсия, заголовок)
FIELDS = {"NAME": 1, "AGE": (2, "MR2"), "CITY": (3, "", "CITY")}
COLUMNS = {"NAME": 1, "AGE": 2, "CITY": 3}


def main() -> None:
    uv = UniVerse(account=ACCOUNT)
    uv.ensure_bridge()

    # 1. создаём файл: type 18 — хеш с ФИКСИРОВАННЫМ модулем/separation
    uv.create_file(FILE, file_type=18, modulo=101, separation=4, recreate=True)
    n_fields = uv.define_fields(FILE, FIELDS)
    print(f"[1] создан файл {FILE}: type 18, modulo 101, separation 4, колонок: {n_fields}")

    # 2. пакетная загрузка: один вызов uvsh на весь батч
    rows = [
        {
            "_id": f"C{i:05d}",
            "a1": f"Customer {i}",
            "a2": str(20 + i % 50),
            "a3": CITIES[i % len(CITIES)],
        }
        for i in range(1, 1001)
    ]
    t0 = time.perf_counter()
    written = uv.insert(FILE, rows)
    print(f"[2] загружено {written} записей за {time.perf_counter() - t0:.2f} c")

    # 3. чтение всех записей с именами колонок
    t0 = time.perf_counter()
    data = uv.select(FILE, columns=COLUMNS)
    print(f"[3] прочитано {len(data)} записей за {time.perf_counter() - t0:.2f} c")
    print("    пример:", data[0])
    print("    пример:", data[999])

    # 4. чтение одной записи по ключу
    print("[4] get C00042:", uv.get(FILE, "C00042"))

    # 5. удаление и проверка
    uv.delete(FILE, "C00042")
    print("[5] после удаления get C00042:", uv.get(FILE, "C00042"), "| count:", uv.count(FILE))

    # 6. метаданные файла: модуль должен остаться 101 (fix hashed)
    print("[6] stats:", uv.stats(FILE))

    # 7. тот же файл можно читать и через SQL из TCL
    sql_out = [ln for ln in uv.sql(f"SELECT COUNT(*) FROM {FILE};").splitlines() if ln.strip()]
    print("[7] SQL COUNT:", sql_out[:3])


if __name__ == "__main__":
    main()
