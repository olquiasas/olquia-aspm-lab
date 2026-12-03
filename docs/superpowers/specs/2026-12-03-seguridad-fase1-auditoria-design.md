# Diseño: agente `seguridad`, fase 1 (auditoría con lista de chequeo)

Fecha: 2026-12-03 · Estado: aprobado por el usuario ("dale") · Sigue siendo **solo pasivo**.

## Intención

Que el agente trabaje como un auditor: arma la lista de controles que revisaría una
persona de ciberseguridad (basada en OWASP WSTG), marca cada control como **pasó**,
**falló** o **no probado (con motivo)** y entrega un informe con cobertura y cómo
corregir cada hallazgo. Hoy el informe solo lista hallazgos sueltos.

## No-objetivos

- Nada activo (fase 2): sin payloads, sin fuerza bruta, sin pruebas de permisos con
  cuentas, sin envío de formularios. Esos controles aparecen en el plan como
  "no probado: requiere prueba activa (fase 2)". La fase 2 necesita antes que el usuario
  confirme autorización por escrito y un entorno de staging.
- Sin cambios de UI: la cobertura se ve en la pestaña Informe (markdown).

## Diseño

- `domain/seguridad_core/catalogo.py`: catálogo fijo de controles
  (`id`, categoría, título, modo `pasivo|activo`, característica requerida, referencia
  WSTG, remediación). `CARACTERISTICAS = login, formularios, api, pagos, subida_archivos`.
  `plan(caracteristicas)` = controles base + los que requieren esas características.
- `Hallazgo` y `Caso` (`domain/qa_core/informe.py`) ganan `control: str | None = None`
  (al final, con default: los JSON viejos siguen cargando).
- Chequeos pasivos nuevos (deterministas, en domain):
  - `html.py`: parsea la página principal (stdlib `html.parser`): formularios POST sin
    token anti-CSRF visible, login servido o enviado por HTTP, contenido mixto, scripts y
    hojas de estilo de terceros sin SRI. También detecta características (`login`,
    `formularios`).
  - `chequeos.py`: redirección HTTP→HTTPS, CORS (GET con cabecera `Origin` ficticia),
    página de error con detalle técnico (GET a una ruta inexistente aleatoria).
- `informe.py` (seguridad): `cobertura()` e `informe_seguridad()` con resumen,
  tabla de cobertura, hallazgos ordenados por severidad con "Cómo corregir" y casos.
- Tools: cada chequeo registra su caso/hallazgos con su `control`; nueva tool
  `planificar(prueba_id, caracteristicas)` guarda `qa/<id>/plan.json`;
  `registrar_caso`/`registrar_hallazgo` aceptan `control` opcional;
  `finalizar_prueba` usa `informe_seguridad`.
- Descartado: chequeo de autocompletado de contraseña (los gestores de contraseñas son
  buena práctica; marcarlo como hallazgo da un consejo equivocado).

## Verificación

Tests puros por chequeo y por informe; tests de tools con fakes; `make check`.
