COMPOSE = docker compose
RUN = $(COMPOSE) run --rm app

.PHONY: build lock check lint format typecheck test coverage evals run shell down logs \
	rag-init-db rag-ingest rag-query qa-up qa-reset qa-smoke qa-evals

build:
	$(COMPOSE) build

# Genera/actualiza uv.lock dentro del contenedor (unico lugar con uv). Correr tras
# tocar pyproject.toml y commitear el uv.lock resultante.
lock:
	$(RUN) uv lock

check: lint typecheck test coverage

lint:
	$(RUN) uv run ruff check .

format:
	$(RUN) uv run ruff format .

typecheck:
	$(RUN) uv run mypy .

test:
	$(RUN) uv run pytest -m "not eval"

# Regla del framework: domain/ (logica de negocio) exige >=90% de cobertura.
coverage:
	$(RUN) uv run pytest domain --cov=domain --cov-report=term-missing --cov-fail-under=90

evals:
	$(RUN) uv run pytest -m eval

run:
	$(COMPOSE) up app postgres

shell:
	$(RUN) bash

down:
	$(COMPOSE) down -v

# Ver rag/README.md. Ej: make rag-ingest COLLECTION=demo SRC=agents/_template/skills
rag-init-db:
	$(RUN) uv run python -m rag.cli init-db

rag-ingest:
	$(RUN) uv run python -m rag.cli ingest $(COLLECTION) $(SRC)

rag-query:
	$(RUN) uv run python -m rag.cli query $(COLLECTION) "$(Q)"

# Navegador aislado del agente QA (profile qa). noVNC: http://127.0.0.1:<QA_VNC_PORT, default 6080>/vnc_lite.html
# Incluye garage (informes) y qa-server (langgraph dev en 127.0.0.1:2024).
qa-up:
	$(COMPOSE) --profile qa --profile garage up -d garage qa-browser qa-cdp qa-proxy qa-vnc qa-server qa-frontend

# Navegador limpio entre pruebas: recrear vacia los tmpfs (perfil, cookies, cache).
qa-reset:
	$(COMPOSE) --profile qa up -d --force-recreate qa-browser

# Humo del runtime e2e contra qa-browser por CDP (requiere make qa-up).
qa-smoke:
	$(COMPOSE) --profile qa run --rm qa-server uv run python -m scripts.qa_smoke

# Eval de punta a punta contra qa-buggy-app (requiere make qa-up y MINIMAX_API_KEY; sin ellos se salta).
# QA_HOSTS_PERMITIDOS solo aqui: no forma parte del entorno normal de qa-server.
qa-evals:
	$(COMPOSE) --profile qa up -d qa-buggy-app
	$(COMPOSE) --profile qa run --rm -e QA_HOSTS_PERMITIDOS=qa-buggy-app.localhost qa-server uv run pytest -m eval agents/qa/evals -v -rs
