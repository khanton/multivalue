# rest/Makefile — запуск REST API над UniVerse (uv + FastAPI + UOPY)
#
#   make help         список целей
#   make run          запуск в foreground (Ctrl+C — остановить)
#   make start/stop   запуск в фоне (pid в .uvicorn.pid, лог в logs/api.log)
SHELL := /bin/bash

UV      ?= uv
ENVFILE := .env
PIDFILE := .uvicorn.pid
LOGFILE := logs/api.log

# значения по умолчанию (перекрываются переменными из .env)
HOST ?= 127.0.0.1
PORT ?= 8099

.PHONY: help install lock bootstrap seed reset run dev start stop restart status \
        health smoke logs docs shell clean distclean

help: ## показать список целей
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## создать/обновить окружение по pyproject.toml (uv sync)
	$(UV) sync

lock: ## обновить uv.lock
	$(UV) lock

bootstrap: ## создать файл CUSTOMERS и колонки, если их нет (идемпотентно)
	$(UV) run python bootstrap.py

seed: ## добавить 5 демо-записей
	$(UV) run python bootstrap.py --seed 5

reset: ## удалить файл CUSTOMERS и создать заново + 5 записей
	$(UV) run python bootstrap.py --reset --seed 5

run: ## запустить сервер в foreground (uv run + uvicorn)
	@set -a; . ./$(ENVFILE); set +a; \
	exec $(UV) run uvicorn app.main:app \
	  --host "$${API_HOST:-$(HOST)}" --port "$${API_PORT:-$(PORT)}"

dev: ## то же, но с авто-перезагрузкой (--reload)
	@set -a; . ./$(ENVFILE); set +a; \
	exec $(UV) run uvicorn app.main:app --reload \
	  --host "$${API_HOST:-$(HOST)}" --port "$${API_PORT:-$(PORT)}"

start: ## запустить в фоне (pid -> .uvicorn.pid, лог -> logs/api.log)
	@mkdir -p logs
	@set -a; . ./$(ENVFILE); set +a; \
	if [ -f $(PIDFILE) ] && kill -0 $$(cat $(PIDFILE)) 2>/dev/null; then \
	  echo "already running (pid $$(cat $(PIDFILE)))"; exit 0; fi; \
	host="$${API_HOST:-$(HOST)}"; port="$${API_PORT:-$(PORT)}"; \
	if ss -lnt 2>/dev/null | grep -q "$$host:$$port "; then \
	  echo "port $$port is busy - остановите старый процесс (make stop или kill)"; exit 1; fi; \
	nohup .venv/bin/uvicorn app.main:app --host "$$host" --port "$$port" >> $(LOGFILE) 2>&1 & \
	echo $$! > $(PIDFILE); \
	for i in $$(seq 1 15); do \
	  sleep 1; \
	  if curl -sf "http://$$host:$$port/health" >/dev/null 2>&1; then \
	    echo "started: pid=$$(cat $(PIDFILE)), http://$$host:$$port, log=$(LOGFILE)"; exit 0; fi; \
	done; \
	echo "не поднялся, последние строки $(LOGFILE):"; tail -5 $(LOGFILE); \
	kill $$(cat $(PIDFILE)) 2>/dev/null || true; rm -f $(PIDFILE); exit 1

stop: ## остановить фоновый сервер (ждёт graceful shutdown)
	@if [ ! -f $(PIDFILE) ]; then echo 'not running (нет $(PIDFILE))'; exit 0; fi; \
	pid=$$(cat $(PIDFILE)); \
	kill $$pid 2>/dev/null || true; \
	for i in $$(seq 1 15); do kill -0 $$pid 2>/dev/null || break; sleep 1; done; \
	kill -9 $$pid 2>/dev/null || true; \
	rm -f $(PIDFILE); echo "stopped (pid $$pid)"

restart: stop start ## перезапустить фоновый сервер

status: ## показать, запущен ли фоновый сервер
	@if [ -f $(PIDFILE) ] && kill -0 $$(cat $(PIDFILE)) 2>/dev/null; then \
	  echo "running (pid $$(cat $(PIDFILE)))"; \
	else echo 'not running'; fi

health: ## GET /health
	@set -a; . ./$(ENVFILE); set +a; \
	curl -s "http://$${API_HOST:-$(HOST)}:$${API_PORT:-$(PORT)}/health" | python3 -m json.tool

smoke: ## сквозной CRUD-прогон (нужен запущенный сервер)
	@set -a; . ./$(ENVFILE); set +a; \
	./smoke.sh "http://$${API_HOST:-$(HOST)}:$${API_PORT:-$(PORT)}"

logs: ## tail -f лога фонового сервера
	@tail -f $(LOGFILE)

docs: ## напечатать адрес Swagger UI
	@set -a; . ./$(ENVFILE); set +a; echo "http://$${API_HOST:-$(HOST)}:$${API_PORT:-$(PORT)}/docs"

shell: ## python с зависимостями проекта
	$(UV) run python

clean: ## убрать кеши, логи и pid-файл
	rm -rf app/__pycache__ __pycache__ logs $(PIDFILE)

distclean: clean ## clean + удалить .venv и uv.lock
	rm -rf .venv uv.lock
