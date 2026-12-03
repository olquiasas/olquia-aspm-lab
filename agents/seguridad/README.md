# seguridad

Subagente de auditoría de seguridad **pasiva y no destructiva** de una web por URL, con
lista de controles basada en OWASP WSTG (`domain/seguridad_core/catalogo.py`). Chequeos
deterministas en `domain/seguridad_core/` (TLS, HTTPS, cabeceras, cookies, versiones, CORS,
rutas sensibles, errores, HTML: CSRF, login por HTTP, contenido mixto, SRI) y
reconocimiento del navegador con `e2e mcp` (CDP hacia `aspm-browser`) para detectar qué tiene
la app (login, formularios, api, pagos, subida de archivos). El informe trae resumen,
cobertura por control (pasó / falló / no probado), hallazgos con cómo corregirlos y casos.
Los controles activos de validación de entrada (XSS/SQLi reflejado) se prueban solo si el
proyecto habilita las **pruebas activas** (checkbox al crear el proyecto, apagado por
defecto) y tras aprobación humana por prueba, con un marcador inerte por GET
(`probar_validacion_entrada`). IDOR y roles quedan "no probado: requiere una segunda
cuenta"; enumeración de usuarios, límite de login y sesión quedan pendientes por requerir
envío del formulario de login (ver la spec de fase 2).
Guarda casos, hallazgos, evidencia e informe en Garage bajo `aspm/<prueba_id>/`
(prefijo `aspm/` y eventos `caso`/`hallazgo`/`informe`: los usa la UI de proyectos).

- Tools: `tools.py` (pegamento; la logica vive en `domain/seguridad_core` y `domain/aspm_core`).
- Env: `ASPM_BUCKET`, `ASPM_PRUEBAS_DIR`, `ASPM_HOSTS_PERMITIDOS` (hosts internos permitidos, separados por coma).
- Skills: la skill `e2e` del paquete npm `e2e` (`/opt/e2e/node_modules/e2e/skills`), solo lectura.

## Uso

`make aspm-up` levanta Garage, navegador, proxy, VNC, servidor y frontend (solo localhost):

- Frontend: http://127.0.0.1:5173 (crear proyecto con la URL y pulsar **Auditar**)
- API (langgraph dev): http://127.0.0.1:2024
- Navegador en vivo (noVNC): http://127.0.0.1:6080/vnc_lite.html (`ASPM_VNC_PORT` si el 6080 esta ocupado)

## Limites

- Solo pasivo: GET y observacion. Sin inyeccion, fuzzing, fuerza bruta ni envio de formularios (lo impone el prompt y las tools solo hacen GET).
- Asume objetivo autorizado; las URLs pasan por `validar_url` y la allowlist (tambien cada redirect).
- Una prueba a la vez (`open_session` usa siempre `pruebas/actual/e2e.config.ts`).
- Sin auth: solo para uso en localhost. Si una sesion MCP muere, reiniciar `aspm-server`.
- `docker/aspm-buggy-app/` sirve de objetivo local de prueba (`ASPM_HOSTS_PERMITIDOS=aspm-buggy-app.localhost`).
