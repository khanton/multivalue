#!/usr/bin/env python3
"""UOPY — нативный Python-доступ к UniVerse (через UniRPC 31438).

Ни `uvsh`, ни BASIC-мост не нужны: клиент говорит с сервером по своему
протоколу, соединение постоянное, есть транзакции и блокировки.

Подготовка:
    python3 -m venv /tmp/uopy-venv && /tmp/uopy-venv/bin/pip install uopy
Запуск:
    /tmp/uopy-venv/bin/python python-client/example_uopy.py

Переменные окружения: UV_HOST, UV_PORT, UV_USER, UV_PASSWORD, UV_ACCOUNT, UV_FILE.
"""

import os
import time

import uopy

FILE = os.environ.get("UV_FILE", "CUSTOMERS")


def ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000


def main() -> None:
    t0 = time.perf_counter()
    session = uopy.connect(
        host=os.environ.get("UV_HOST", "127.0.0.1"),
        port=int(os.environ.get("UV_PORT", "31438")),
        user=os.environ.get("UV_USER", "root"),
        password=os.environ.get("UV_PASSWORD", "root"),
        account=os.environ.get("UV_ACCOUNT", "/data/uvtest"),
    )
    print(f"[1] connect {ms(t0):.0f} ms | service={session.config.get('service')} "
          f"account={session.config.get('account')}")

    f = uopy.File(FILE, session=session)

    t0 = time.perf_counter()
    rec = f.read("C00001")
    print(f"[2] read C00001 за {ms(t0):.2f} ms: {rec.to_list()}")

    ids = [f"C{i:05d}" for i in range(1, 1001)]
    t0 = time.perf_counter()
    rc, st, rids, recs = f.read_records(ids)
    errors = sum(1 for code in rc if str(code) not in ("0", ""))
    print(f"[3] read_records 1000 за {ms(t0):.0f} ms, ошибок: {errors}, пример: {recs[0]}")

    t0 = time.perf_counter()
    for _ in range(100):
        f.read("C00001")
    print(f"[4] 100 одиночных read: {ms(t0):.0f} ms ({ms(t0) / 100:.2f} ms/read)")

    # запись / чтение / удаление
    f.write("C09999", uopy.DynArray(["Uopy Customer", "99", "Porto"], session=session))
    print("[5] write + read:", f.read("C09999").to_list())
    f.delete("C09999")
    try:
        f.read("C09999")
    except uopy.UOError:
        print("    delete: записи больше нет (UOError 30001)")

    # транзакции: откат и коммит
    session.tx_start()
    f.write("C08888", uopy.DynArray(["rollback me", "1", "Oslo"], session=session))
    inside = f.read("C08888").to_list()
    session.tx_rollback()
    try:
        f.read("C08888")
        gone = False
    except uopy.UOError:
        gone = True
    print(f"[6] tx: внутри транзакции {inside}, после rollback запись исчезла: {gone}")

    session.tx_start()
    f.write("C07777", uopy.DynArray(["commit me", "2", "Berlin"], session=session))
    session.tx_commit()
    print("[7] tx commit:", f.read("C07777").to_list())
    f.delete("C07777")

    # блокировка записи
    f.read("C00002", lock_flag=uopy.LOCK_EXCLUSIVE)
    print("[8] lock C00002:", f.is_locked("C00002"))
    f.unlock("C00002")

    # произвольная TCL-команда
    cmd = uopy.Command(f"COUNT {FILE}", session=session)
    cmd.run()
    tail = [ln for ln in cmd.response.splitlines() if ln.strip()][-1]
    print("[9] TCL:", tail.strip())

    session.close()


if __name__ == "__main__":
    main()
