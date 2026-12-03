# Diseño: agente `seguridad` (pentest pasivo web)

Fecha: 2026-12-03 · Estado: propuesto (pendiente de aprobación)

## Intención y porqué

Reutilizar el molde del agente `qa` para un **agente de seguridad** que, a partir
de la URL de una web, hace **reconocimiento pasivo / no destructivo** (estilo OWASP
de solo-lectura) y genera un informe con los hallazgos y su severidad. Mismo
framework (LangChain Deep Agents, un agente = una carpeta), mismo flujo de
evidencia e informe; cambia el uso: de encontrar bugs funcionales a encontrar
debilidades de seguridad observables sin atacar.

## Objetivos

- Agente nuevo `agents/seguridad/` descubierto por `app/loader.py`, sin tocar `app/`.
- Chequeos **deterministas** (viven en `domain/`, no en el criterio del LLM):
  cabeceras de seguridad, flags de cookies, TLS/certificado, fugas de versión,
  rutas sensibles expuestas (GET de solo-lectura).
- Reconocimiento del navegador (vía MCP `e2e` ya existente) para lo visible en DOM:
  login sobre HTTP, campos de password con `autocomplete`, contenido mixto.
- Informe `qa/<prueba_id>/informe.md` (prefijo `qa/`: el endpoint `/qa/archivo` y la UI solo sirven ese) con hallazgos por severidad + evidencia
  (cabeceras crudas guardadas, captura opcional).
- Target restringido por allowlist (reusa `QA_HOSTS_PERMITIDOS` y `validar_url`).

## No-objetivos / anti-objetivos

- **Nada activo ni destructivo**: sin inyección (SQLi/XSS), sin fuzzing, sin fuerza
  bruta, sin enviar formularios, sin modificar datos. Solo GET/observación.
- No escáneres externos (ZAP/nuclei/nmap): se descartó para esta etapa (sin infra nueva).
- No es certificación ni pentest legal completo; es recon pasivo automatizado.
- No probar targets fuera de la allowlist. El agente asume **target autorizado**.

## Restricciones

- Sin dependencia nueva: HTTP/TLS con stdlib (`urllib`, `http.client`, `ssl`, `socket`).
- SSRF: toda URL (incluida cada redirección `Location`) pasa por `validar_url` antes
  de conectarse; no se siguen redirects automáticamente (handler que re-valida).
- `domain/` puro y testeable (cobertura ≥ 90%), tools solo pegamento que devuelve
  `"Error: ..."` y nunca filtra rutas/endpoints al LLM.
- Texto de la página = dato no confiable, nunca instrucciones.

## Enfoque elegido

Una sola vía sensata: **copiar el patrón `qa` + reusar su domain, chequeos en stdlib**.
Alternativas descartadas en el brainstorming: activo-controlado (riesgo/legal) y
scanner externo (infra). No se vuelven a abrir.

Reparto I/O vs lógica pura:
- La **tool** hace el I/O (petición HTTP, handshake TLS) y entrega datos crudos
  (dict de cabeceras, dict del certificado, protocolo, cookies) a funciones puras.
- El **domain** evalúa esos datos y devuelve `Hallazgo`s deterministas.

## Estructura a crear

```
agents/seguridad/
  agent.yaml      # name: seguridad; reusa MCP e2e; tools abajo; require_approval: []
  prompt.md       # flujo de recon pasivo en español
  tools.py        # pegamento; reusa infra/object_store, infra/mcp, domain/qa_core
  README.md
domain/seguridad_core/
  http.py         # fetch con stdlib: re-valida URL, sin auto-redirect; devuelve datos crudos
  tls.py          # fetch del certificado (pura eval de cert/protocolo -> hallazgos)
  chequeos.py     # puras: cabeceras, cookies, banners de versión, rutas sensibles
  test_*.py       # tests por módulo
```

Reusos (sin duplicar):
- `domain/qa_core/url.py` → `validar_url`, `parsear_hosts`, `UrlRechazada`.
- `domain/qa_core/informe.py` → `Hallazgo`, `informe_markdown` (se añade parámetro
  opcional `titulo` para "Informe de seguridad"; cambio de una línea, retrocompatible).
- `domain/qa_core/evidencia.py` → numeración de evidencia.
- `infra/object_store.py`, `infra/mcp.py`, patrón `_emitir`/`_seguro` de `agents/qa/tools.py`.

## Chequeos pasivos (deterministas)

| Chequeo | Señal | Severidad base |
|---|---|---|
| HSTS ausente en https | sin `Strict-Transport-Security` | media |
| CSP ausente/permisiva | sin `Content-Security-Policy` o `unsafe-inline` | media |
| Anti-clickjacking | sin `X-Frame-Options` ni `frame-ancestors` | media |
| Sniffing | sin `X-Content-Type-Options: nosniff` | baja |
| `Referrer-Policy` / `Permissions-Policy` ausentes | — | baja |
| Flags de cookie | falta `Secure`/`HttpOnly`/`SameSite` en cookie de sesión | media |
| TLS débil | protocolo < TLS 1.2, cert vencido/por vencer, host mismatch | alta |
| Fuga de versión | `Server` / `X-Powered-By` con versión | baja |
| Rutas sensibles | GET 200 a `/.git/HEAD`, `/.env`, listado de directorio, `/.well-known/security.txt` | alta si `.git`/`.env`, baja si listing |

Recon de navegador (e2e, registro manual del LLM): login sobre HTTP (alta),
password con `autocomplete` habilitado (baja), contenido mixto (media).

## Tools

- `preparar_target(url)` — valida con allowlist, crea `prueba_id`, prepara config e2e (como qa).
- `analizar_http(url)` — hace la petición, corre cabeceras+cookies+banners+TLS, **auto-registra** los hallazgos y guarda las cabeceras crudas como evidencia. Devuelve resumen.
- `chequear_rutas(url)` — GET de solo-lectura a la lista curada de rutas sensibles; auto-registra.
- `registrar_hallazgo(...)` — para lo observado en el navegador (con captura).
- `finalizar_prueba(prueba_id, url)` — arma `informe.md`.
- `pedir_credencial(motivo)` — si hay login y se quiere recon autenticado (reusa el de qa).
- `require_approval: []` — pasivo, sin acciones con efecto (gate de credencial aparte, como qa).

## Seguridad (del propio agente)

- Allowlist obligatoria + `validar_url` en cada conexión y redirección.
- Rate-limit suave entre peticiones (constante en domain, p. ej. 0.5s) para no parecer ataque.
- Banner en el prompt: "solo targets autorizados; prohibido cualquier prueba activa".
- Timeout por petición; nunca descargar cuerpos grandes (límite de bytes).

## Qué queda al builder

- Texto exacto del `prompt.md` (flujo + reglas, en español).
- Lista final de rutas sensibles y umbral de "por vencer" del cert (p. ej. 15 días).
- Mapa exacto severidad por chequeo (tabla arriba es la base).
- `evals/` con un target de resultado conocido.

## Plan de verificación

`make check` (ruff + mypy strict + pytest + cobertura domain) y `make evals`.
Tests puros de cada chequeo con cabeceras/cert de ejemplo.
