"""uv.py — минимальный клиент UniVerse для Python (stdlib, без ORM).

Работает через `uvsh` в контейнере (docker compose exec) или по SSH и через
небольшой BASIC-мост, который раскладывается в аккаунт автоматически.

Протокол обмена:
  * bulk load  : <@ID> \\x1f <attr1> \\x1f <attr2> ...   (по строке на запись)
  * dump       : NDJSON, по объекту на строку: {"_id": "...", "a1": "...", ...}

Пример:
    uv = UniVerse(account="/data/uvtest")
    uv.create_file("CUSTOMERS", file_type=18, modulo=101, separation=4)
    uv.define_fields("CUSTOMERS", {"NAME": 1, "AGE": (2, "MR2"), "CITY": 3})
    uv.insert("CUSTOMERS", [{"_id": "C001", "a1": "Alice", "a2": "30", "a3": "Oslo"}])
    print(uv.select("CUSTOMERS", columns={"NAME": 1, "AGE": 2, "CITY": 3}))
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path

__all__ = ["UniVerse", "UniVerseError"]

SEP = "\x1f"  # разделитель полей в wire-файле (ASCII Unit Separator)
WIRE_PATH = "/tmp/uvpy_wire.txt"
BRIDGE = ("UVPY.LOAD", "UVPY.DUMP", "UVPY.META", "UVPY.DEL", "UVPY.GET")


class UniVerseError(RuntimeError):
    """Ошибка выполнения команды в UniVerse."""


class UniVerse:
    """Доступ к файлам UniVerse внутри контейнера.

    account      — путь аккаунта UniVerse внутри контейнера (cwd для uvsh)
    container    — имя docker-контейнера (режим docker)
    compose_dir  — каталог с docker-compose.yml (режим docker)
    ssh          — "user@host" (режим ssh вместо docker), плюс ssh_key/ssh_port
    """

    def __init__(
        self,
        account: str = "/data/uvtest",
        container: str = "universe-server",
        compose_dir: str | Path | None = None,
        ssh: str | None = None,
        ssh_key: str | None = None,
        ssh_port: int = 20022,
        ssh_options: list[str] | None = None,
        uvhome: str = "/usr/uv",
        timeout: int = 180,
    ) -> None:
        self.account = account
        self.container = container
        self.compose_dir = Path(compose_dir or Path(__file__).resolve().parent.parent)
        self.ssh = ssh
        self.ssh_key = ssh_key
        self.ssh_port = ssh_port
        # для контейнеров host key меняется при пересборке: можно передать
        # ["-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null"]
        self.ssh_options = ssh_options if ssh_options is not None else [
            "-o", "StrictHostKeyChecking=accept-new"]
        self.uvhome = uvhome
        self.timeout = timeout
        self._bridge_ready = False

    # ---------------------------------------------------------------- transport

    def _run(self, argv: list[str], stdin: str | None = None, timeout: int | None = None,
             check: bool = True) -> str:
        if self.ssh:
            remote = "cd %s && %s" % (shlex.quote(self.account), " ".join(shlex.quote(a) for a in argv))
            cmd = ["ssh", "-p", str(self.ssh_port), "-o", "BatchMode=yes", *self.ssh_options]
            if self.ssh_key:
                cmd += ["-i", self.ssh_key]
            cmd += [self.ssh, remote]
            cwd = None
        else:
            cmd = ["docker", "compose", "exec", "-T", "-u", "root", "-w", self.account,
                   self.container, *argv]
            cwd = self.compose_dir
        try:
            p = subprocess.run(cmd, input=stdin, capture_output=True, text=True,
                               errors="replace", timeout=timeout or self.timeout, cwd=cwd)
        except subprocess.TimeoutExpired as exc:
            raise UniVerseError(f"timeout: {' '.join(argv)}") from exc
        if check and p.returncode != 0:
            raise UniVerseError(f"{' '.join(argv)} -> rc={p.returncode}: "
                                f"{(p.stderr or p.stdout).strip()[:400]}")
        return p.stdout

    def sentence(self, text: str, timeout: int | None = None) -> str:
        """Выполнить TCL-предложение (uvsh "<text>")."""
        return self._run([f"{self.uvhome}/bin/uvsh", text], timeout=timeout)

    def push_file(self, path: str, text: str) -> None:
        """Записать текстовый файл внутри контейнера."""
        self._run(["sh", "-c", f"cat > {shlex.quote(path)}"], stdin=text)

    # ------------------------------------------------------------------- bridge

    def ensure_bridge(self) -> None:
        """Разложить и скомпилировать BASIC-программы моста (идемпотентно)."""
        if self._bridge_ready:
            return
        src_dir = Path(__file__).resolve().parent / "basic"
        for name in BRIDGE:
            src = (src_dir / name).read_text()
            self.push_file(f"{self.account}/BP/{name}", src)
            out = self.sentence(f"BASIC BP {name}")
            if "Errors detected" in out:
                raise UniVerseError(f"BASIC {name} failed:\n{out}")
            self.sentence(f"CATALOG BP {name}")
        self._bridge_ready = True

    def _wire(self, lines: list[str]) -> str:
        return "".join(line + "\n" for line in lines)

    # --------------------------------------------------------------------- DDL

    def create_file(self, name: str, file_type: int = 18, modulo: int = 101,
                    separation: int = 4, recreate: bool = False) -> str:
        """Создать файл. Типы 2..18 — хеш с фиксированным модулем,
        type 30 — динамический, type 19 — каталог."""
        if recreate:
            self.delete_file(name, missing_ok=True)
        out = self.sentence(f"CREATE.FILE {name} {file_type} {modulo} {separation}")
        if "Errors detected" in out or "not created" in out or "Invalid type" in out:
            raise UniVerseError(f"CREATE.FILE {name} failed:\n{out}")
        if "already exists" in out and not recreate:
            raise UniVerseError(f"file {name} already exists")
        return out

    def delete_file(self, name: str, missing_ok: bool = False) -> None:
        out = self.sentence(f"DELETE.FILE {name}")
        if "not found" in out.lower() or "no such" in out.lower():
            if not missing_ok:
                raise UniVerseError(f"DELETE.FILE {name}: {out.strip()}")

    def define_fields(self, name: str, fields: dict) -> int:
        """Описать атрибуты файла (SQL-колонки).

        fields: {"NAME": 1, "AGE": (2, "MR2"), "CITY": (3, "", "Город")}
        (значение — номер атрибута или (атрибут, конверсия[, заголовок])).
        """
        self.ensure_bridge()
        lines = []
        for fname, spec in fields.items():
            if isinstance(spec, (list, tuple)):
                attr = spec[0]
                conv = spec[1] if len(spec) > 1 else ""
                head = spec[2] if len(spec) > 2 else fname
            else:
                attr, conv, head = spec, "", fname
            lines.append(SEP.join([fname, str(attr), str(conv), str(head)]))
        self.push_file(WIRE_PATH, self._wire(lines))
        out = self.sentence(f"UVPY.META {name} {WIRE_PATH}")
        if not out.startswith("OK"):
            raise UniVerseError(f"UVPY.META {name}: {out.strip()}")
        return int(out.split()[1])

    # --------------------------------------------------------------------- DML

    @staticmethod
    def _check_id(rec_id: str) -> str:
        if not rec_id or any(c in rec_id for c in (" ", "\t", "\n")) or SEP in rec_id:
            raise UniVerseError(f"invalid @ID (no spaces/control chars): {rec_id!r}")
        return rec_id

    @staticmethod
    def _record_to_wire(rec: dict, key: str) -> str:
        rec_id = UniVerse._check_id(str(rec[key]))
        attrs: dict[int, str] = {}
        for k, v in rec.items():
            if k == key:
                continue
            if isinstance(k, int):
                attrs[k] = "" if v is None else str(v)
            elif isinstance(k, str) and k.startswith("a") and k[1:].isdigit():
                attrs[int(k[1:])] = "" if v is None else str(v)
            else:
                raise UniVerseError(f"unknown attribute key {k!r} (use 'a1', 'a2', ... or ints)")
        if not attrs:
            return rec_id
        top = max(attrs)
        values = [attrs.get(i, "") for i in range(1, top + 1)]
        for v in [rec_id, *values]:
            if "\n" in v or SEP in v:
                raise UniVerseError("values must not contain newlines or 0x1f")
        return SEP.join([rec_id, *values])

    def insert(self, name: str, records) -> int:
        """Пакетно записать записи: один вызов uvsh на весь батч."""
        self.ensure_bridge()
        lines = [self._record_to_wire(rec, rec.get("_key", "_id")) for rec in records]
        if not lines:
            return 0
        self.push_file(WIRE_PATH, self._wire(lines))
        out = self.sentence(f"UVPY.LOAD {name} {WIRE_PATH}")
        if not out.startswith("OK"):
            raise UniVerseError(f"UVPY.LOAD {name}: {out.strip()}")
        return int(out.split()[1])

    def select(self, name: str, limit: int | None = None,
               columns: dict | None = None) -> list[dict]:
        """Прочитать записи файла (NDJSON) и при необходимости переименовать атрибуты."""
        self.ensure_bridge()
        sentence = f"UVPY.DUMP {name}" + (f" {limit}" if limit else "")
        rows = []
        for line in self.sentence(sentence).splitlines():
            line = line.strip()
            if line.startswith("{"):
                rows.append(json.loads(line))
        return [self._rename(row, columns) for row in rows]

    @staticmethod
    def _rename(row: dict, columns: dict | None) -> dict:
        if not columns:
            return row
        out = {"_id": row["_id"]}
        for col, spec in columns.items():
            attr = spec[0] if isinstance(spec, (list, tuple)) else spec
            out[col] = row.get(f"a{attr}", "")
        return out

    def get(self, name: str, rec_id: str, columns: dict | None = None) -> dict | None:
        rec_id = self._check_id(rec_id)
        sentence = f"UVPY.DUMP {name}"
        if not columns:
            # быстрый путь: чтение по ключу одной записью
            out = self.sentence(f"UVPY.GET {name} {rec_id}")
            for line in out.splitlines():
                if line.strip().startswith("{"):
                    return json.loads(line)
            return None
        for row in self.select(name, columns=columns):
            if row["_id"] == rec_id:
                return row
        return None

    def delete(self, name: str, rec_id: str) -> None:
        self.ensure_bridge()
        out = self.sentence(f"UVPY.DEL {name} {self._check_id(rec_id)}")
        if not out.startswith("OK"):
            raise UniVerseError(f"UVPY.DEL {name} {rec_id}: {out.strip()}")

    # -------------------------------------------------------------------- misc

    def count(self, name: str) -> int:
        out = self.sentence(f"COUNT {name}")
        m = re.search(r"(\d+)\s+records?", out)
        if not m:
            raise UniVerseError(f"COUNT {name}: {out.strip()}")
        return int(m.group(1))

    def stats(self, name: str) -> dict:
        """Тип файла и модуль (по заголовку файла через filepeek)."""
        # filepeek интерактивный: на EOF возвращает rc=1, вывод при этом полный
        out = self._run([f"{self.uvhome}/bin/filepeek", name], timeout=30, check=False)
        info: dict[str, str] = {}
        for key in ("File type", "Modulo", "Separation", "Current Modulus", "Base Modulus"):
            m = re.search(rf"{key}\s*\.*\s*(\S+)", out)
            if m:
                info[key.replace(" ", "_").lower()] = m.group(1)
        info["records"] = self.count(name)
        return info

    def sql(self, query: str) -> str:
        """Выполнить SQL/RetrieVe-предложение из TCL (вывод — как в терминале)."""
        return self.sentence(query)

    # ------------------------------------------------------------------ context

    def __enter__(self) -> "UniVerse":
        return self

    def __exit__(self, *exc) -> None:
        return None
