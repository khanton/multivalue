"""Pydantic-модели REST API."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

class CustomerBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100, description="имя клиента (атрибут 1)")
    age: int | None = Field(default=None, ge=0, le=130, description="возраст (атрибут 2)")
    city: str | None = Field(default=None, max_length=100, description="город (атрибут 3)")


class CustomerCreate(CustomerBase):
    id: str | None = Field(default=None, max_length=64,
                          description="ключ @ID; если не задан — сгенерируется CUST-000001")


class CustomerUpdate(CustomerBase):
    """PUT: полная замена (все поля обязательны)."""


class CustomerPatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=100)
    age: int | None = Field(default=None, ge=0, le=130)
    city: str | None = Field(default=None, max_length=100)


class Customer(CustomerBase):
    id: str


class CustomerPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[Customer]
