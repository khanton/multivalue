"""Конфигурация из rest/.env."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(ENV_PATH)


def _str(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name, "")
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # UniVerse / UOPY
    uv_host: str = _str("UV_HOST", "127.0.0.1")
    uv_port: int = _int("UV_PORT", 31438)
    uv_user: str = _str("UV_USER", "root")
    uv_password: str = _str("UV_PASSWORD", "root")
    uv_account: str = _str("UV_ACCOUNT", "/data/uvtest")
    uv_service: str = _str("UV_SERVICE", "defcs")
    uv_timeout: int = _int("UV_TIMEOUT", 60)
    uv_file: str = _str("UV_FILE", "CUSTOMERS")

    # атрибуты записи (1-based, как в UniVerse)
    attr_name: int = _int("ATTR_NAME", 1)
    attr_age: int = _int("ATTR_AGE", 2)
    attr_city: int = _int("ATTR_CITY", 3)

    # REST / пул
    api_host: str = _str("API_HOST", "127.0.0.1")
    api_port: int = _int("API_PORT", 8099)
    pool_size: int = _int("POOL_SIZE", 4)

    def connection(self) -> dict:
        """kwargs для uopy.connect()."""
        return {
            "host": self.uv_host,
            "port": self.uv_port,
            "user": self.uv_user,
            "password": self.uv_password,
            "account": self.uv_account,
            "service": self.uv_service,
            "timeout": self.uv_timeout,
        }

    def safe_repr(self) -> dict:
        """Параметры без пароля — для /health и логов."""
        data = self.connection()
        data["password"] = "***"
        data["file"] = self.uv_file
        return data


settings = Settings()
