# Guía para desarrolladores: funcionalidad del toolkit

Resumen de lo que el toolkit ofrece a quien desarrolla agentes: qué hace cada pieza,
cómo se usa y qué reglas hay que respetar. Para el detalle fino ver los demás
documentos de `docs/` y los README por componente.

## 1. Qué problema resuelve

Crear agentes de dominio **sin tocar el framework**. Un orquestador (Deep Agent)
recibe el pedido y lo delega al subagente cuyo `description` calce mejor. Cada
subagente es una carpeta en `agents/`. Agregar un agente = copiar una carpeta.

## 2. Funcionalidades

### 2.1 Descubrimiento automático de agentes (`app/loader.py`)

- Recorre `agents/*/agent.yaml` y arma un `SubAgent` por carpeta.
- Ignora carpetas que empiezan con `_` (por ejemplo `_template`).
- No hay que editar `app/` para agregar agentes: se detectan en el próximo arranque.

### 2.2 Orquestador (`app/main.py`)

- `build_agent()` crea el Deep Agent con `load_subagents()`.
- Modelo configurable con `ORCHESTRATOR_MODEL` (default `anthropic:claude-sonnet-5`).
- Si ningún subagente calza, el orquestador lo dice en vez de improvisar.
- Estado actual: solo se puede invocar desde Python/`python -m app.main`. Endpoint HTTP (FastAPI) pendiente.

### 2.3 Configuración declarativa por `agent.yaml`

| Campo | Qué hace |
|---|---|
| `name`, `description` | Identidad. El orquestador enruta por `description` |
| `model` | Modelo del subagente |
| `prompt` | Archivo con el system prompt |
| `tools` | Referencias `modulo:funcion` cargadas desde la carpeta del agente |
| `skills` | Carpeta con subcarpetas que contienen `SKILL.md` |
| `require_approval` | Tools pausadas hasta aprobación humana (`interrupt_on`) |
| `rag` (opcional) | Agrega la tool `buscar_documentos` sobre una `collection` |
| `mcp_servers` (opcional) | Agrega tools de servidores MCP externos |
| `evals` | Carpeta de evals del agente |

### 2.4 Plantilla de agente (`agents/_template/`)

Agente "hola mundo" listo para copiar: `agent.yaml`, `prompt.md`, `tools.py`,
`skills/example/SKILL.md`, `evals/`.

### 2.5 Agente de ejemplo (`agents/cotizador/`)

Cotiza y confirma envíos por zona y fecha de tarifario.

- `cotizar_envio`: solo lectura.
- `confirmar_cotizacion`: tiene efecto (crea orden), por eso está en `require_approval`.
- La lógica vive en `domain/cotizador_core/` (`cotizador`, `tarifario`, `zonas`).
- Los valores del tarifario son `PLACEHOLDER`, no reales.

### 2.6 Capa de dominio (`domain/`)

Lógica de negocio en Python puro y testeable. El LLM **no calcula**: solo elige tools,
y las tools llaman a `domain/`.

### 2.7 RAG genérico (`rag/`)

Chunking, embeddings OpenAI y almacenamiento en Postgres/pgvector.

- Probar sin agente por terminal:
  ```bash
  make rag-init-db
  make rag-ingest COLLECTION=demo SRC=agents/_template/skills
  make rag-query COLLECTION=demo Q="que es esta skill?"
  ```
- Cablear a un agente: bloque `rag:` en `agent.yaml`. El loader crea `buscar_documentos`,
  que devuelve cada pasaje con su `fuente` para que el agente la cite.
- Multi-tenant: una `collection` por tenant. La columna `tenant_id` existe pero falta conectarla al endpoint HTTP.
- Cambiar de proveedor de embeddings: solo tocar `rag/embeddings.py`.

### 2.8 Infraestructura opcional (`infra/`)

Clientes genéricos, sin lógica de negocio. Se activan con `COMPOSE_PROFILES`.

| Módulo | Función | Profile |
|---|---|---|
| `redis_client.py` | `get_redis()` | `redis` |
| `qdrant_client.py` | `get_qdrant_client()` | `qdrant` |
| `queue.py` | `get_queue()` cola RQ (el `worker` corre con profile `redis`) | `redis` |
| `object_store.py` | `get_object_store()` cliente S3 (Garage en dev) | `garage` |
| `mcp.py` | Tools de servidores MCP vía `mcp_servers:` | — |

Otros profiles: `sandbox` (ejecución de código sin red), `langfuse`, `traefik`
(sin utilidad hasta que exista HTTP). `docker.sock` no se monta en ningún servicio.

### 2.9 Herramientas de calidad

Todo corre en contenedores con `make`:

| Comando | Qué hace |
|---|---|
| `make build` | Construye imágenes |
| `make check` | lint (ruff) + tipos (mypy strict) + tests + cobertura |
| `make test` / `make evals` | Tests / evals de resultado conocido (`@pytest.mark.eval`) |
| `make coverage` | `domain/` exige >= 90% |
| `make run` | Levanta `app` y `postgres` |
| `make shell` / `make down` / `make lock` | Shell, bajar servicios, regenerar `uv.lock` |

Tests del framework en `tests/`: loader, loader con MCP, loader con RAG y
`test_no_framework_imports.py`, que falla si `domain/` o `rag/` importan
`deepagents`, `langchain` o `langgraph`.

## 3. Flujo de trabajo para crear un agente

1. `cp -r agents/_template agents/mi-agente`
2. Editar `agent.yaml` (`name`, `description`, `tools`, `require_approval`) y `prompt.md`.
3. Escribir la lógica en `domain/<nombre>_core/` con tests (>= 90%).
4. En `tools.py`, funciones planas con docstring claro que solo formateen entrada/salida y llamen a `domain/`.
5. Opcional: `skills/`, `rag:`, `mcp_servers:`.
6. Agregar evals con resultado conocido.
7. `make check` y `make evals`.

## 4. Reglas que hay que respetar

1. `domain/` y `rag/` no importan frameworks de agentes (lo verifica un test).
2. El LLM no calcula: elige tools; el cálculo vive en `domain/`.
3. Tools con efecto real van en `require_approval`.
4. `agents/` es solo pegamento; `infra/` no tiene lógica de negocio.
5. Respuestas legales/fiscales necesitan fuente y aprobación humana antes de salir al cliente.
6. Nunca commitear `.env`.

## 5. Limitaciones conocidas

- Sin endpoint HTTP todavía (FastAPI pendiente).
- `tenant_id` de RAG sin conectar a la request.
- Formato exacto de `SubAgent.skills` (carpeta vs archivo `SKILL.md`) sin verificar; ver `docs/open-questions.md`.
- Ningún agente usa aún Redis, Qdrant ni object store.
- `cotizador` usa valores `PLACEHOLDER`.
