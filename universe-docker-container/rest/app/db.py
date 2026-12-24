"""Слой доступа к UniVerse через UOPY: пул сессий + CRUD для CUSTOMERS."""

from __future__ import annotations

import queue
import threading
from contextlib import contextmanager

import uopy

from .config import settings
from .models import Customer

NOT_FOUND_CODE = "30001"


class UniVerseUnavailable(RuntimeError):
    """Не удалось подключиться к UniVerse."""


class Conflict(RuntimeError):
    """Запись уже существует."""


class NotFound(RuntimeError):
    """Запись не найдена."""


# --------------------------------------------------------------------- session


class SessionPool:
    """Простой LIFO-пул UOPY-сессий: одна сессия на запрос, без переоткрытия."""

    def __init__(self, size: int) -> None:
        self.size = max(1, size)
        self._free: queue.LifoQueue = queue.LifoQueue()
        self._lock = threading.Lock()
        self._created = 0

    def _new(self) -> uopy.Session:
        try:
            session = uopy.connect(**settings.connection())
        except Exception as exc:  # noqa: BLE001 - сеть/аутентификация
            raise UniVerseUnavailable(str(exc)) from exc
        with self._lock:
            self._created += 1
        return session

    def acquire(self) -> uopy.Session:
        try:
            return self._free.get_nowait()
        except queue.Empty:
            return self._new()

    def release(self, session: uopy.Session) -> None:
        if self._free.qsize() < self.size:
            self._free.put_nowait(session)
        else:
            session.close()

    @staticmethod
    def discard(session: uopy.Session) -> None:
        try:
            session.close()
        except Exception:  # noqa: BLE001 - сессия уже мертва
            pass

    def close_all(self) -> None:
        while True:
            try:
                self._free.get_nowait().close()
            except queue.Empty:
                return
            except Exception:  # noqa: BLE001
                continue


pool = SessionPool(settings.pool_size)


@contextmanager
def session():
    sess = pool.acquire()
    try:
        yield sess
    except Exception:
        pool.discard(sess)
        raise
    else:
        pool.release(sess)


# ------------------------------------------------------------------ conversion


def _dyn(sess: uopy.Session, name: str, age: int | None, city: str | None) -> uopy.DynArray:
    values = {settings.attr_name: name,
              settings.attr_age: "" if age is None else str(age),
              settings.attr_city: "" if city is None else city}
    top = max(values)
    return uopy.DynArray([values.get(i, "") for i in range(1, top + 1)], session=sess)


def _to_customer(rec_id: str, values: list) -> Customer:
    def attr(n: int) -> str:
        return str(values[n - 1]) if len(values) >= n and values[n - 1] is not None else ""

    age_raw = attr(settings.attr_age).strip()
    return Customer(
        id=str(rec_id),
        name=attr(settings.attr_name),
        age=int(age_raw) if age_raw.isdigit() else None,
        city=attr(settings.attr_city) or None,
    )


def _is_not_found(exc: Exception) -> bool:
    return NOT_FOUND_CODE in str(exc)


# ------------------------------------------------------------------------ CRUD


def _open(sess: uopy.Session) -> uopy.File:
    return uopy.File(settings.uv_file, session=sess)


def _select_ids(sess: uopy.Session) -> list[str]:
    uopy.Command(f"SELECT {settings.uv_file}", session=sess).run()
    keys: list[str] = []
    lst = uopy.List(0, session=sess)
    while True:
        item = lst.next()
        if not item:
            break
        parts = item.to_list() if hasattr(item, "to_list") else [item]
        keys.append(str(parts[0]))
    return keys


def list_customers(limit: int = 100, offset: int = 0) -> tuple[list[Customer], int]:
    with session() as sess:
        ids = _select_ids(sess)
        total = len(ids)
        page = ids[offset:offset + limit]
        if not page:
            return [], total
        f = _open(sess)
        rc, _status, rid, recs = f.read_records(page)
        out: list[Customer] = []
        pos = 0
        for code, record_id in zip(rc, rid):
            if str(code) == "0" and pos < len(recs):
                out.append(_to_customer(record_id, recs[pos]))
                pos += 1
        return out, total


def get_customer(rec_id: str) -> Customer:
    with session() as sess:
        try:
            rec = _open(sess).read(rec_id)
        except uopy.UOError as exc:
            if _is_not_found(exc):
                raise NotFound(rec_id) from exc
            raise
        return _to_customer(rec_id, rec.to_list())


def _exists(sess: uopy.Session, rec_id: str) -> bool:
    try:
        _open(sess).read(rec_id)
        return True
    except uopy.UOError as exc:
        if _is_not_found(exc):
            return False
        raise


def _next_id(sess: uopy.Session, prefix: str = "CUST-") -> str:
    ids = _select_ids(sess)
    used = {i for i in ids if i.startswith(prefix)}
    n = 1
    while f"{prefix}{n:06d}" in used:
        n += 1
    return f"{prefix}{n:06d}"


def create_customer(name: str, age: int | None, city: str | None,
                    rec_id: str | None = None) -> Customer:
    with session() as sess:
        f = _open(sess)
        rec_id = rec_id or _next_id(sess)
        if _exists(sess, rec_id):
            raise Conflict(rec_id)
        f.write(rec_id, _dyn(sess, name, age, city))
        return _to_customer(rec_id, f.read(rec_id).to_list())


def replace_customer(rec_id: str, name: str, age: int | None, city: str | None) -> Customer:
    with session() as sess:
        f = _open(sess)
        if not _exists(sess, rec_id):
            raise NotFound(rec_id)
        f.write(rec_id, _dyn(sess, name, age, city))
        return _to_customer(rec_id, f.read(rec_id).to_list())


def patch_customer(rec_id: str, changes: dict) -> Customer:
    """Частичное обновление: транзакция + эксклюзивная блокировка записи."""
    with session() as sess:
        f = _open(sess)
        sess.tx_start()
        try:
            try:
                rec = f.read(rec_id, lock_flag=uopy.LOCK_EXCLUSIVE)
            except uopy.UOError as exc:
                if _is_not_found(exc):
                    sess.tx_rollback()
                    raise NotFound(rec_id) from exc
                raise
            current = _to_customer(rec_id, rec.to_list())
            name = changes.get("name", current.name)
            age = changes["age"] if "age" in changes else current.age
            city = changes["city"] if "city" in changes else current.city
            f.write(rec_id, _dyn(sess, name, age, city))
            result = _to_customer(rec_id, f.read(rec_id).to_list())
            sess.tx_commit()
            return result
        except Exception:
            try:
                sess.tx_rollback()
            except Exception:  # noqa: BLE001 - транзакция уже закрыта
                pass
            raise
        finally:
            try:
                f.unlock(rec_id)
            except Exception:  # noqa: BLE001 - блокировки нет
                pass


def delete_customer(rec_id: str) -> None:
    with session() as sess:
        f = _open(sess)
        if not _exists(sess, rec_id):
            raise NotFound(rec_id)
        f.delete(rec_id)


# -------------------------------------------------------------------- служебное


def health() -> dict:
    """Проверка соединения и доступности файла."""
    with session() as sess:
        cmd = uopy.Command(f"COUNT {settings.uv_file}", session=sess)
        try:
            cmd.run()
            reply = [ln for ln in cmd.response.splitlines() if ln.strip()]
            return {"universe": "ok", "file": settings.uv_file,
                    "reply": reply[-1].strip() if reply else ""}
        except uopy.UOError as exc:
            if _is_not_found(exc) or "not" in str(exc).lower():
                return {"universe": "ok", "file": settings.uv_file, "reply": "file missing"}
            raise


def ensure_file(file_type: int = 18, modulo: int = 101, separation: int = 4) -> list[str]:
    """Создать файл и описать колонки, если их ещё нет. Возвращает список действий."""
    actions: list[str] = []
    with session() as sess:
        try:
            uopy.File(settings.uv_file, session=sess)  # открывается в конструкторе
        except uopy.UOError:
            uopy.Command(f"CREATE.FILE {settings.uv_file} {file_type} {modulo} {separation}",
                         session=sess).run()
            actions.append(f"created file {settings.uv_file} (type {file_type}, modulo {modulo})")

        dictionary = uopy.File(settings.uv_file, dict_flag=uopy.DICT_FILE, session=sess)
        fields = {"NAME": settings.attr_name, "AGE": settings.attr_age, "CITY": settings.attr_city}
        for field_name, attr in fields.items():
            try:
                dictionary.read(field_name)
                continue
            except uopy.UOError:
                pass
            dictionary.write(field_name,
                             uopy.DynArray(["D", str(attr), "", "", "", "", field_name],
                                           session=sess))
            actions.append(f"added dictionary item {field_name} -> attribute {attr}")
    return actions
