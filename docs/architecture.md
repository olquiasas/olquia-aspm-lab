# Arquitectura

## Flujo de un pedido

1. `app/main.py` arma un Deep Agent orquestador (`create_deep_agent`).
2. `app/loader.py` recorre `agents/*/agent.yaml` (ignora carpetas que empiezan con `_`)
   y convierte cada una en un `SubAgent`.
3. El orquestador no resuelve nada: delega al subagente cuyo `description` calce mejor.
   Si ninguno calza, lo dice.
4. El subagente llama tools (`agents/<x>/tools.py`), que delegan en `domain/`.
5. Tools listadas en `require_approval` quedan pausadas (`interrupt_on`) hasta
   aprobación humana.

## Qué arma el loader desde `agent.yaml`

| Campo | Resultado |
|---|---|
| `name`, `description`, `model` | Identidad y modelo del subagente |
| `prompt` | Contenido de ese archivo como system prompt |
| `tools` | Referencias `modulo:funcion` cargadas desde la carpeta del agente |
| `skills` | Carpeta (relativa al agente o absoluta) con subcarpetas que tienen `SKILL.md`; se monta en solo lectura en `/skills/<agente>/` |
| `require_approval` | `interrupt_on` para esas tools |
| `rag` (opcional) | Tool `buscar_documentos` sobre una `collection` |
| `mcp_servers` (opcional) | Tools de servidores MCP externos |

## Capas y reglas

- `domain/`: lógica de negocio pura. Sin imports de deepagents/LangChain/LangGraph
  (lo verifica `tests/test_no_framework_imports.py`). Cobertura >= 90%.
- `rag/`: igual restricción de imports. Postgres/pgvector + embeddings OpenAI.
  Proveedor de embeddings aislado en `rag/embeddings.py`.
- `infra/`: sí puede importar LangChain/MCP. Sin lógica de negocio.
- `agents/`: solo pegamento. El LLM elige tools; no calcula.
- Efectos reales requieren aprobación humana.
  El agente `seguridad` es solo pasivo (sus tools hacen solo GET); la prohibición de
  acciones con efecto en el navegador la impone el prompt, porque pasan por la tool MCP
  genérica `call`. Camino de mejora: un wrapper de `call` que solo deje pasar acciones
  de lectura (`observe`, `navigate`, `screenshot`...).
- `docker.sock` no se monta en ningún servicio. El navegador del agente `seguridad` corre solo
  en el servicio `aspm-browser`: sin `docker.sock`, con salida a
  internet solo vía `aspm-proxy`, que bloquea destinos no públicos.

## Servicios de Compose

`app`, `postgres` (imagen pgvector) siempre. Opcionales por profile: `sandbox`,
`redis` + `worker`, `qdrant`, `garage`, `langfuse`, `traefik`, `aspm` (`make aspm-up`):

- `aspm-browser`: Chromium + noVNC + CDP, solo en `aspm-internal`.
- `aspm-proxy`: unica salida a internet de `aspm-internal`; bloquea destinos no publicos.
- `aspm-vnc`: puente noVNC hacia el host (127.0.0.1).
- `aspm-cdp`: puente CDP entre `aspm-ctl` y `aspm-internal` (el navegador no ve a `aspm-server`).
- `aspm-server`: `langgraph dev` con el orquestador (127.0.0.1:2024).
- `aspm-frontend`: Vite dev server (127.0.0.1:5173).
- `aspm-buggy-app`: app de evaluacion con un bug sembrado, solo en `aspm-internal`.

Redes: `aspm-internal` (`internal: true`, navegador, proxy, app de eval) y `aspm-ctl`
(`internal: true`, `aspm-server` <-> `aspm-cdp`).

## Multi-tenant (RAG)

Aislamiento por `collection` (una por tenant). La columna `tenant_id` existe pero
falta conectarla al endpoint HTTP. Ver `rag/README.md`.
