#!/usr/bin/env python3
"""Подготовка файла CUSTOMERS в UniVerse (файл + колонки).

    cd rest && .venv/bin/python bootstrap.py [--seed N]
"""

from __future__ import annotations

import argparse

from app import db
from app.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="ensure CUSTOMERS file in UniVerse")
    parser.add_argument("--seed", type=int, default=0,
                        help="загрузить N демо-записей (по умолчанию 0)")
    parser.add_argument("--reset", action="store_true",
                        help="удалить существующий файл и создать заново")
    args = parser.parse_args()

    if args.reset:
        with db.session() as sess:
            import uopy
            uopy.Command(f"DELETE.FILE {settings.uv_file}", session=sess).run()
        print(f"[reset] файл {settings.uv_file} удалён")

    actions = db.ensure_file()
    for action in actions or ["файл и колонки уже на месте"]:
        print(f"[bootstrap] {action}")

    if args.seed:
        cities = ["Oslo", "Berlin", "Lisbon", "Warsaw"]
        created = 0
        for i in range(1, args.seed + 1):
            try:
                db.create_customer(f"Customer {i}", 20 + i % 50, cities[i % len(cities)])
                created += 1
            except db.Conflict:
                continue
        print(f"[seed] добавлено {created} записей")

    print("[health]", db.health())


if __name__ == "__main__":
    main()
