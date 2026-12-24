"""REST API для файла CUSTOMERS в UniVerse (FastAPI + UOPY).

Запуск:
    cd rest && .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8099
Документация: http://127.0.0.1:8099/docs
"""

from __future__ import annotations

from contextlib import asynccontextmanager

import uopy
from fastapi import FastAPI, Query, Request, Response, status
from fastapi.responses import JSONResponse

from . import db
from .config import settings
from .models import Customer, CustomerCreate, CustomerPage, CustomerPatch, CustomerUpdate


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    db.pool.close_all()


app = FastAPI(
    title="UniVerse CUSTOMERS REST API",
    version="1.0.0",
    description="CRUD над файлом UniVerse через UOPY (UniRPC)",
    lifespan=lifespan,
)


# ------------------------------------------------------------------- handlers


@app.exception_handler(db.NotFound)
async def _not_found(_: Request, exc: db.NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": f"customer not found: {exc}"})


@app.exception_handler(db.Conflict)
async def _conflict(_: Request, exc: db.Conflict) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": f"customer already exists: {exc}"})


@app.exception_handler(db.UniVerseUnavailable)
async def _unavailable(_: Request, exc: db.UniVerseUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": f"UniVerse unavailable: {exc}"})


@app.exception_handler(uopy.UOError)
async def _uopy_error(_: Request, exc: uopy.UOError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"UniVerse error: {exc}"})


# ------------------------------------------------------------------ endpoints


@app.get("/health", tags=["service"], summary="Проверка соединения с UniVerse")
def health() -> dict:
    info = db.health()
    return {"status": "ok", **info, "connection": settings.safe_repr()}


@app.get("/customers", response_model=CustomerPage, tags=["customers"],
         summary="Список клиентов (пагинация)")
def list_customers(
    limit: int = Query(100, ge=1, le=1000, description="размер страницы"),
    offset: int = Query(0, ge=0, description="смещение"),
) -> CustomerPage:
    items, total = db.list_customers(limit=limit, offset=offset)
    return CustomerPage(total=total, limit=limit, offset=offset, items=items)


@app.post("/customers", response_model=Customer, status_code=status.HTTP_201_CREATED,
          tags=["customers"], summary="Создать клиента")
def create_customer(payload: CustomerCreate, response: Response) -> Customer:
    customer = db.create_customer(payload.name, payload.age, payload.city, payload.id)
    response.headers["Location"] = f"/customers/{customer.id}"
    return customer


@app.get("/customers/{customer_id}", response_model=Customer, tags=["customers"],
         summary="Прочитать клиента")
def get_customer(customer_id: str) -> Customer:
    return db.get_customer(customer_id)


@app.put("/customers/{customer_id}", response_model=Customer, tags=["customers"],
         summary="Заменить клиента (полная замена)")
def replace_customer(customer_id: str, payload: CustomerUpdate) -> Customer:
    return db.replace_customer(customer_id, payload.name, payload.age, payload.city)


@app.patch("/customers/{customer_id}", response_model=Customer, tags=["customers"],
           summary="Частично обновить клиента (в транзакции, с блокировкой записи)")
def patch_customer(customer_id: str, payload: CustomerPatch) -> Customer:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return db.get_customer(customer_id)
    return db.patch_customer(customer_id, changes)


@app.delete("/customers/{customer_id}", status_code=status.HTTP_204_NO_CONTENT,
            tags=["customers"], summary="Удалить клиента")
def delete_customer(customer_id: str) -> Response:
    db.delete_customer(customer_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
