"""Decisiones puras de las pruebas activas (fase 2).

Cada funcion recibe la respuesta de la app a una ENTRADA DE VERIFICACION (un marcador
inerte, no una carga danina) y decide si hay hallazgo. El envio y la aprobacion viven en
las tools; aqui solo esta la logica, para poder testearla sin red.
"""

from __future__ import annotations

import re

from domain.aspm_core.informe import Hallazgo

# Marcador inerte: improbable en una pagina normal, sin efecto si la app lo trata como texto.
MARCADOR = "zqSeGuRiDaD7x"
# Para validacion de entrada se envia este literal como valor de un parametro; se observa
# si vuelve reflejado SIN codificar (señal de XSS reflejado) o si dispara un error de BD.
SONDA_REFLEJO = f"<{MARCADOR}>"
SONDA_SQL = f"{MARCADOR}'\""

_ERROR_SQL = re.compile(
    rb"SQL syntax|SQLSTATE\[|ORA-\d{5}|PG::\w+Error|unclosed quotation|"
    rb"sqlite3\.\w+Error|psycopg2?\.\w+Error",
    re.I,
)


def _h(url: str, titulo: str, sev: str, esperado: str, real: str, paso: str) -> Hallazgo:
    return Hallazgo(titulo, sev, [paso, "Observar la respuesta"], esperado, real, url, None)  # type: ignore[arg-type]


def evaluar_reflejo(url: str, param: str, cuerpo: bytes, content_type: str) -> list[Hallazgo]:
    """El marcador vuelve SIN codificar dentro de HTML => posible XSS reflejado."""
    if "html" not in content_type:
        return []  # JSON u otro: reflejar texto no ejecuta script
    if SONDA_REFLEJO.encode() not in cuerpo:
        return []  # codificado (&lt;...&gt;) o no reflejado: la app escapo bien
    return [
        _h(
            url,
            "Posible XSS reflejado (entrada sin codificar)",
            "alta",
            "La entrada vuelve codificada (&lt; &gt;) o no se refleja",
            f"El parámetro {param!r} se refleja sin codificar en el HTML",
            f"Enviar en {param!r} un marcador de prueba",
        )
    ]


def evaluar_error_sql(url: str, param: str, cuerpo: bytes) -> list[Hallazgo]:
    """La sonda con comillas dispara un error de base de datos en la respuesta."""
    if not _ERROR_SQL.search(cuerpo):
        return []
    return [
        _h(
            url,
            "Posible inyección SQL (error de base de datos)",
            "alta",
            "La entrada no altera la consulta ni filtra errores de BD",
            f"El parámetro {param!r} provoca un error de base de datos en la respuesta",
            f"Enviar en {param!r} una comilla de prueba",
        )
    ]


def evaluar_enumeracion(
    url: str, cuerpo_valido: bytes, cuerpo_invalido: bytes, status_valido: int, status_invalido: int
) -> list[Hallazgo]:
    """El login responde distinto para un usuario que existe y uno que no => enumeracion."""
    if cuerpo_valido == cuerpo_invalido and status_valido == status_invalido:
        return []
    return [
        _h(
            url,
            "Enumeración de usuarios en el login",
            "media",
            "Misma respuesta exista o no la cuenta",
            "La respuesta difiere entre un usuario existente y uno inexistente",
            "Comparar la respuesta del login para un usuario válido y uno inexistente",
        )
    ]


def evaluar_bloqueo(url: str, intentos: int, bloqueado: bool) -> list[Hallazgo]:
    """Tras `intentos` fallidos seguidos, la app no limita (ni bloqueo ni captcha)."""
    if bloqueado:
        return []
    return [
        _h(
            url,
            "Sin límite de intentos de login",
            "media",
            "Bloqueo temporal, captcha o límite tras varios fallos",
            f"La app aceptó {intentos} intentos fallidos seguidos sin limitar",
            f"Probar {intentos} inicios de sesión fallidos seguidos",
        )
    ]


def evaluar_sesion(
    url: str, id_antes: str, id_despues: str, invalida_al_salir: bool
) -> list[Hallazgo]:
    """Fijacion: el id de sesion no cambia al iniciar sesion. Logout: no invalida."""
    out = []
    if id_antes and id_antes == id_despues:
        out.append(
            _h(
                url,
                "Posible fijación de sesión",
                "media",
                "El identificador de sesión cambia al iniciar sesión",
                "El identificador de sesión es el mismo antes y después de entrar",
                "Comparar la cookie de sesión antes y después del login",
            )
        )
    if not invalida_al_salir:
        out.append(
            _h(
                url,
                "La sesión no se invalida al cerrar sesión",
                "media",
                "La sesión deja de ser válida tras cerrar sesión",
                "La cookie de sesión sigue sirviendo después del logout",
                "Usar la sesión anterior después de cerrar sesión",
            )
        )
    return out
