# Agente QA con frontend (MVP): diseño

Fecha: 2026-10-20. Estado: aprobado para planificar.

## 1. Intención

Un agente QA universal: el usuario pega una URL de cualquier web en un frontend,
opcionalmente dice qué probar, y mira en vivo cómo el agente navega, prueba y
documenta casos y hallazgos. No se reinventa nada: el control del navegador lo
pone [`tester-army/e2e`](https://github.com/tester-army/e2e) (servidor MCP
`e2e mcp`), el razonamiento y el enrutamiento los pone este toolkit
(orquestador Deep Agent + subagente en `agents/`).

## 2. Objetivos, no objetivos, anti-objetivos

Objetivos (MVP):
- Probar cualquier URL web pública pegada en el frontend, sin configurar nada
  por app.
- Ver en vivo, en un iframe, el navegador real que maneja el agente.
- Al terminar una prueba: hallazgos estructurados, casos probados y tests
  `.e2e.ts` reutilizables, guardados en object store.
- Acciones con efecto real pausan hasta aprobación humana en el frontend.

No objetivos (MVP):
- Mobile (iOS/Android).
- Varias pruebas en paralelo (un solo navegador/display a la vez).
- Login de usuarios del frontend, multi-tenant, CI (`@e2e-dev/github`).

Anti-objetivos (fracaso aunque "funcione"):
- Reimplementar control de navegador, locators o capturas que e2e ya da.
- Un iframe que muestre la web original en vez del navegador del agente.
- Que el agente pueda apuntar a la red interna (SSRF).
- Hallazgos sin evidencia (pasos + captura) que nadie pueda reproducir.

## 3. Hechos verificados en el spike (2026-10-19)

Spike descartable, fuera del repo. Imagen Python 3.12 + Node 24 + e2e 0.21.2 +
Chromium headless.

- `langchain-mcp-adapters==0.3.2` (la versión del repo) carga `npx e2e mcp`
  por stdio. Tools MCP: `open_session`, `tools`, `call`, `close_session`.
- `open_session {config: <ruta>}` acepta un config distinto por sesión:
  universalidad = generar un config por URL, sin reiniciar el servidor.
- `call {tool: "observe"}` devuelve nodos con id, rol y nombre. Catálogo de 25
  tools (`tap`, `type`, `navigate`, `screenshot`, `locate`, ...). El servidor
  no necesita modelo.
- **Bloqueo**: `infra/mcp.py` usa `client.get_tools()`, que abre un proceso MCP
  nuevo por cada tool call. Tras `open_session`, el `call` siguiente devuelve
  `NO_SESSION: no session is open; call open_session first`. Con
  `async with client.session("e2e")` + `load_mcp_tools(session)` funciona.
- e2e exige Node >= 24.8 (o >= 22.22.3). Instalar Chromium con deps tarda
  > 10 min: necesita capa de Docker cacheada.

## 4. Arquitectura

```
Frontend (React + @langchain/langgraph-sdk useStream)
   │  chat, streaming, interrupts (aprobar)
   ▼
LangGraph server (langgraph.json -> app.main:build_agent)
   ▼
Orquestador (Deep Agent, app/main.py) -- enruta por description
   ▼
Subagente agents/qa/
   ├─ mcp_servers.e2e: npx e2e mcp --headed  (sesión MCP persistente)
   ├─ skills copiadas de e2e: explore, bug-bash, writing-tests
   └─ tools.py: preparar_target, registrar_hallazgo, guardar_test
        └─ lógica en domain/qa_core/
   ▼
Chromium headed sobre Xvfb, expuesto con noVNC  ──► iframe del frontend
Garage (infra/object_store.py): capturas, informe .md, tests .e2e.ts
```

### 4.1 Decisiones tomadas con el usuario
- Frontend propio que habla con el orquestador de este toolkit.
- Se usa `tester-army/e2e` como dependencia, no se reescribe.
- Panel con el navegador del agente en vivo dentro de un iframe.
- El agente documenta pruebas y hallazgos.
- Alcance MVP según §2.
- Corre solo en localhost (máquina del desarrollador): sin auth en el server
  LangGraph ni en noVNC; todos los puertos publicados en `127.0.0.1`.
  Exponerlo en red es un cambio de alcance (auth, Traefik).
- Se modifica la regla de `docs/architecture.md` ("El código del agente QA solo
  corre en el servicio `sandbox` (sin red)") por: el navegador del agente QA
  corre solo en el servicio `qa-browser`, sin `docker.sock`, con salida a
  internet solo vía el proxy de egreso (§6). Actualizar `architecture.md` y el
  comentario del servicio `sandbox` en `docker-compose.yml`.
- En el MVP los tests `.e2e.ts` generados solo se guardan, no se ejecutan.
  Botón "Repetir" con `e2e run`: fuera del MVP.
- Decision del usuario (2026-10-20): Chromium con `--no-sandbox`; contencion por contenedor (sin root, solo qa-internal con salida via qa-proxy, sin docker.sock, sin capacidades extra, fs de solo lectura + tmpfs, reinicio por prueba con `make qa-reset`). Pendiente de aplicar manualmente: el modo automatico bloquea que un agente escriba ese cambio.

### 4.2 Decisiones tomadas por Claude (revisables)
- Web primero; universal = cualquier URL pública.
- Vista en vivo con Xvfb + noVNC (sin código propio, sin servicio pago). Kernel
  hosted browsers (`@e2e-dev/kernel`) queda como alternativa paga.
- Backend HTTP = LangGraph server (`langgraph dev` en dev) en vez de escribir
  FastAPI: da streaming, threads e interrupts.
- Frontend = una página React con `useStream` del SDK de LangGraph, layout
  propio de 3 zonas (chat, navegador, hallazgos). Si `agent-chat-ui` resulta
  más corto de adaptar, el builder puede usarlo.
- Entregables: informe para leer **y** tests `.e2e.ts` (documentación
  ejecutable, replay sin modelo con `e2e run`).

## 5. Componentes

### 5.1 `infra/mcp.py`: sesión persistente (prerrequisito)
Mantener una `client.session(name)` abierta por servidor durante la vida del
proceso y cargar tools con `load_mcp_tools(session)`. Debe seguir sirviendo a
cualquier servidor MCP declarado en `agent.yaml` (no solo e2e). Test que lo
pruebe con un servidor MCP stdio con estado mínimo (falla con el código actual).
Cerrar las sesiones al apagar el proceso.

### 5.2 `domain/qa_core/` (Python puro, cobertura >= 90%)
- `validar_url(url)`: solo `http`/`https`; resolver DNS y rechazar loopback,
  privadas, link-local (incluida metadata cloud 169.254.169.254), multicast y
  reservadas, en IPv4 e IPv6. Rechazar puertos fuera de 80/443 salvo allowlist
  por env.
- `generar_config(url, dir) -> Path`: escribe un `e2e.config.ts` con un único
  target `web()` y `app.url` = URL validada; `output` dentro del dir de la
  prueba. Sin `app.command`.
- `Hallazgo`: título, severidad (`alta|media|baja`), pasos, esperado, real,
  URL, ruta de captura.
- `Caso` (decisión de Claude): título, pasos, resultado (`paso|fallo`),
  hallazgo asociado opcional. Un caso fallido sin hallazgo es inválido.
- `informe_markdown(hallazgos, casos) -> str`.

### 5.3 `agents/qa/`
- `agent.yaml`: `description` que capte "probar/QA/testear una web/URL";
  `mcp_servers.e2e` stdio `npx e2e mcp --headed`; `require_approval` en las
  tools con efecto (ver §6).
- `prompt.md`: rol QA. Flujo: `preparar_target` -> `open_session {config}` ->
  explorar -> `registrar_hallazgo` por bug -> `guardar_test` por caso
  relevante -> `close_session` -> resumen.
- `skills/`: `explore`, `bug-bash`, `writing-tests` copiadas de
  `tester-army/e2e/skills/e2e/references/`, con su licencia Apache-2.0 y NOTICE.
- `tools.py` (pegamento hacia `domain/qa_core` e `infra/object_store`):
  `preparar_target(url)`, `registrar_caso(...)`, `registrar_hallazgo(...)`,
  `guardar_test(nombre, codigo)`. La pestaña Casos del frontend lee
  `registrar_caso`.
- `evals/`: contra una app con bug sembrado (ver §7).

### 5.4 Contenedor del navegador
Servicio en `docker-compose.yml` (profile `qa`) con Node 24, e2e +
`@e2e-dev/web`, Chromium, Xvfb y noVNC. `e2e mcp` corre donde está el display.
Cómo conecta el proceso Python con ese servidor stdio (mismo contenedor que el
server LangGraph o MCP remoto) queda al builder; restricción: el Chromium que
maneja el agente es el que se ve por noVNC.

### 5.5 Server LangGraph
`langgraph.json` apuntando a `app.main:build_agent`. `make` target para
levantarlo. Las variables (`ANTHROPIC_API_KEY`, etc.) vienen de `.env`.

### 5.6 Frontend
Una página: campo URL + foco + botón; chat con streaming; iframe a noVNC;
pestañas Hallazgos / Casos / Tests; botones Aprobar/Rechazar para interrupts.
Los hallazgos aparecen en vivo a partir de las tool calls `registrar_hallazgo`
en el stream (subgrafos incluidos).

## 6. Seguridad
- SSRF (decisión de Claude): dos capas.
  1. `validar_url` sobre la URL inicial (falla rápido con mensaje claro).
  2. **Control a nivel de red, obligatorio**: el contenedor del navegador solo
     sale a internet por un proxy de egreso que resuelve DNS él mismo y
     bloquea loopback, privadas, link-local y metadata cloud. Cubre
     redirects, DNS rebinding, subrecursos y links clickeados, que un
     wrapper de `navigate` no cubre. Sin ruta directa a la red de compose
     (postgres, garage, etc.).
  - Hosts: cualquier host público está permitido (login y pagos de terceros
    funcionan); lo prohibido son destinos no públicos. Excepción solo para
    evals: el host de la app con bug sembrado, por env.
- `require_approval`: enviar formularios que crean datos reales, pagos, borrar.
  Como todo pasa por la tool MCP genérica `call`, el gating por nombre de tool
  no alcanza. El builder decide el mecanismo (wrapper de `call` que pida
  aprobación para acciones de envío, o aprobar `call` entero en el MVP).
- Decision del usuario (2026-10-20): Chromium con `--no-sandbox`; contencion por contenedor (sin root, solo qa-internal con salida via qa-proxy, sin docker.sock, sin capacidades extra, fs de solo lectura + tmpfs, reinicio por prueba con `make qa-reset`). Pendiente de aplicar manualmente: el modo automatico bloquea que un agente escriba ese cambio.
- Credenciales de la app bajo prueba solo vía `type_secret`, nunca en el chat.
  Videos de `start_recording` no se enmascaran.
- noVNC sin contraseña: publicado solo en `127.0.0.1`.
- Telemetría de e2e desactivada: `E2E_TELEMETRY_DISABLED=1`.

## 7. Verificación
- `make check` en verde (incluye `test_no_framework_imports.py`: `domain/qa_core`
  no importa frameworks de agentes).
- Test de `infra/mcp.py` con servidor stdio con estado.
- Tests de `validar_url` con casos SSRF (127.0.0.1, ::1, 10/8, 169.254.169.254,
  DNS que resuelve a privada, `file:`).
- Eval: app con un bug sembrado conocido (por ejemplo, un formulario que acepta
  un email inválido), servida en la red de compose y en la allowlist solo para
  evals; pasa si el agente registra ese hallazgo.
- Prueba manual de punta a punta: pegar URL, ver el navegador en el iframe,
  recibir informe.

## 8. Queda al builder
- Mecanismo de transporte MCP entre el server Python y el contenedor del navegador.
- Mecanismo exacto de enforcement de host y de aprobación sobre `call`.
- Estructura de carpetas en Garage por prueba (`qa/<thread_id>/...`).
- Stack del frontend (Vite + React por defecto) y su ubicación en el repo.
- Modelo del subagente (default del toolkit).
