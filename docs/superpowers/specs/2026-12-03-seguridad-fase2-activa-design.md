# Diseño: agente `seguridad`, fase 2 (pruebas activas, opt-in por proyecto)

Fecha: 2026-12-03 · Estado: propuesto (pendiente de aprobación).

## Contexto y autorización

El usuario audita **webs propias** (no de terceros). Entorno: **producción** (no hay
staging). Una sola cuenta de usuario. La auditoría debe servir con y sin login.

Las pruebas activas envían peticiones de verificación a la app. Por ser producción, el
diseño es conservador: opt-in explícito por proyecto, aprobación humana antes de cada
prueba activa, y nada que cree, modifique o borre datos de forma persistente.

## Intención

Habilitar los controles del catálogo marcados `activo` que hoy quedan "no probado",
cuando el proyecto lo permita. Cada control activo confirma una debilidad **observando
la respuesta** de la app a una entrada de verificación controlada, no explotándola.

## Interruptor por proyecto (lo pedido)

- Columna nueva `qa_proyecto.pruebas_activas BOOLEAN NOT NULL DEFAULT false`.
- Campo en el formulario de crear/editar proyecto (checkbox), **apagado por defecto**,
  con aviso: "Solo en webs propias o con permiso. Envía peticiones de prueba al sitio."
- La API lo acepta en crear y editar; `listar`/`proyecto` lo devuelven.
- `activar` (se llama antes de cada mensaje) deja el flag del proyecto para el backend,
  igual que ya hace con la credencial.

## Puerta de seguridad del agente

1. **Gate de proyecto:** las tools activas leen el flag del proyecto activo (archivo que
   deja `activar`, como la credencial). Si está apagado → devuelven
   `"Pruebas activas desactivadas para este proyecto"` y no tocan la red.
2. **Allowlist:** toda URL pasa por `validar_url` + `QA_HOSTS_PERMITIDOS` (ya existe).
3. **Aprobación humana por prueba:** `require_approval` incluye las tools activas; la
   consola muestra qué control y qué endpoint antes de ejecutar (igual que `pedir_aprobacion`
   de antes, que se reintroduce para esto).
4. **No persistente:** las tools activas hacen solo GET o peticiones idempotentes de
   verificación; nunca envían formularios de alta/baja/compra ni borran datos. Un control
   que solo se podría verificar enviando datos persistentes queda "no probado: requiere
   entorno de staging".

## Alcance con una sola cuenta

Cubre (con y sin login, según aplique):
- `INPV-XSS`, `INPV-SQLI`: validación de entrada en parámetros GET y búsquedas públicas,
  observando si la app refleja sin codificar o devuelve un error de base de datos.
- `CONF-ERRORES` activo: entradas mal formadas que disparan trazas (complementa el pasivo).
- `IDNT-ENUMERACION`, `ATHN-BLOQUEO`: en el formulario de login, con la cuenta del proyecto
  y un usuario inexistente; mismo-mensaje/mismo-tiempo y límite de intentos (tope bajo).
- `SESS-FIJACION`, `SESS-LOGOUT`: la sesión se renueva al entrar y se invalida al salir.

No cubre con una sola cuenta (quedan "no probado: requiere una segunda cuenta"):
- `ATHZ-IDOR` (datos de otro usuario), `ATHZ-ROLES` (escalada entre roles).

## Diseño

- `catalogo.Control` gana `verificable_sin_segunda_cuenta: bool` (default true); IDOR y
  roles lo tienen en false.
- `cobertura()` distingue el motivo del "no probado": prueba activa desactivada, requiere
  segunda cuenta, o requiere staging.
- `domain/seguridad_core/activa.py`: funciones **puras** que, dada la respuesta de la app a
  una entrada de verificación, deciden si hay hallazgo (p. ej. "la respuesta refleja el
  marcador sin codificar" → XSS; "la respuesta y el tiempo difieren entre usuario válido e
  inválido" → enumeración). Las entradas de verificación son marcadores inertes, no cargas
  dañinas; su catálogo vive aquí para poder testearlo.
- Tools nuevas (una por familia, todas con gate + aprobación): `probar_validacion_entrada`,
  `probar_login` (enumeración + límite), `probar_sesion`. Reutilizan `obtener`/navegador.
- UI: tarjeta de aprobación ya existe (se reusa); el checkbox del proyecto en `Proyectos.tsx`.

## No-objetivos

- Sin explotación real, sin exfiltración, sin denegación de servicio, sin fuerza bruta de
  contraseñas (solo un puñado de intentos para ver si hay límite).
- Sin segunda cuenta: no se simulan ataques entre usuarios.

## Verificación

Tests puros de cada decisión de `activa.py` con respuestas de ejemplo; tests de tools con
fakes para el gate (apagado → no toca red) y la aprobación; app local de prueba para un
humo manual. `make check`.

## Alcance implementado vs diferido

Implementado en esta fase: interruptor por proyecto (apagado por defecto), gate +
aprobación por prueba, y `probar_validacion_entrada` (INPV-XSS, INPV-SQLI) por GET con
marcador inerte.

Diferido (quedan "no probado" con su motivo en el informe):
- `IDNT-ENUMERACION`, `ATHN-BLOQUEO`, `SESS-FIJACION`, `SESS-LOGOUT`: la lógica pura está
  en `activa.py` y testeada, pero ejecutarlas exige **enviar** el formulario de login
  (varios intentos, comparar sesiones), que choca con la regla "solo GET, sin enviar
  formularios" en producción. Se activarán cuando haya un entorno de staging o una regla
  explícita que permita el envío controlado del login.
- `ATHZ-IDOR`, `ATHZ-ROLES`: requieren una segunda cuenta de usuario.
