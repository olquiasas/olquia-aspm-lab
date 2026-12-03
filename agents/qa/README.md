# qa

Subagente que prueba una web por URL manejando un navegador con `e2e mcp`
(CDP hacia `qa-browser`, ver `docker/`). Guarda casos, hallazgos, capturas,
tests `.e2e.ts` e informe en Garage bajo `qa/<prueba_id>/`.

- Tools: `tools.py` (pegamento; la logica vive en `domain/qa_core`).
- Env: `QA_BUCKET`, `QA_PRUEBAS_DIR`, `QA_HOSTS_PERMITIDOS` (hosts internos permitidos, separados por coma).
- Skills: la skill `e2e` que trae el paquete npm `e2e` (`/opt/e2e/node_modules/e2e/skills`, Apache-2.0), montada en solo lectura. Sin copia en el repo: sigue la version instalada.

## Uso

`make qa-up` levanta Garage, navegador, proxy, VNC, servidor y frontend. URLs (solo localhost):

- Frontend: http://127.0.0.1:5173
- API (langgraph dev): http://127.0.0.1:2024
- Navegador en vivo (noVNC): http://127.0.0.1:6080/vnc_lite.html. Si el 6080 esta ocupado, definir `QA_VNC_PORT` en `.env`.

## Limites del MVP

- Una prueba a la vez (`open_session` usa siempre `pruebas/actual/e2e.config.ts`).
- Solo web. Sin auth: solo para uso en localhost.
- El gating de aprobacion (pedir OK antes de acciones con efecto) lo impone el prompt, no el codigo.
- Si una sesion MCP muere, reiniciar `qa-server`.
- Los tests `.e2e.ts` generados solo se guardan, no se ejecutan.

## Eval de punta a punta

`make qa-evals` corre `evals/test_qa_evals.py` en `qa-server`: el agente prueba `qa-buggy-app`
(`docker/qa-buggy-app/`, registro que acepta cualquier email) y el eval exige un hallazgo
sobre el email. `QA_HOSTS_PERMITIDOS=qa-buggy-app.localhost` se pasa solo en ese target. Se salta
sola si falta `MINIMAX_API_KEY` o si `qa-cdp:9223` no responde.

## Pendiente

1. Sandbox de Chromium: `qa-browser` aun no arranca. Decision del usuario, por aplicar a mano:
   `--no-sandbox` + `read_only` + `tmpfs` + `make qa-reset`.
   Decision del usuario (2026-10-20): Chromium con --no-sandbox; contencion por contenedor (sin root, solo qa-internal con salida via qa-proxy, sin docker.sock, sin capacidades extra, fs de solo lectura + tmpfs, reinicio por prueba con make qa-reset). Pendiente de aplicar manualmente: el modo automatico bloquea que un agente escriba ese cambio.
2. `MINIMAX_API_KEY` vacia en `.env`: hace falta para correr el agente y el eval.
3. El eval no se ha ejecutado de verdad (depende de 1 y 2). Corridas pasadas de 3: pendiente
   (el LLM no es determinista; anotar aqui el resultado al medirlo).

## Checklist manual tras aplicar el sandbox

1. `make qa-smoke` en verde.
2. Checks de contencion: `id -u` != 0 en `qa-browser`, fs de solo lectura, noVNC visible.
3. Sondas por el proxy (deben fallar): `[::ffff:127.0.0.1]`, `169.254.169.254`, `garage:3900`, `qa-server:2024`; y `qa-server:2024` directo desde `qa-browser` (no debe resolver ni conectar).
4. Corrida desde el frontend, incluida una de rechazo donde aprobacion y accion podrian venir juntas: confirmar que el formulario NO se envio, y que el interrupt aparece desde dentro del subagente.
5. `make qa-evals` x3; anotar aqui los resultados.
