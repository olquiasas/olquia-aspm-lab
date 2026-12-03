# Imagen del servicio `app`: Python 3.12 + uv. Todo lint/mypy/pytest/run corre aqui adentro.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    E2E_TELEMETRY_DISABLED=1

WORKDIR /workspace

# Capa de dependencias separada del codigo: `docker compose run` con el repo montado
# en /workspace no invalida /opt/venv, asi no se reinstala nada en cada comando.
COPY pyproject.toml ./
RUN uv sync --no-install-project

# Runtime e2e (Node >= 24.8 copiado de node:24-slim; los navegadores no se instalan:
# se usa CDP contra aspm-browser). Antes de `COPY . .` para cachear la capa.
COPY --from=node:24-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:24-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
COPY docker/e2e/ /opt/e2e/
RUN cd /opt/e2e && npm ci && mkdir -p pruebas
ENV ASPM_PRUEBAS_DIR=/opt/e2e/pruebas \
    PATH="/opt/e2e/node_modules/.bin:$PATH"

COPY . .
RUN uv sync --no-install-project

CMD ["bash"]
