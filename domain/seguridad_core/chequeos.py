"""Chequeos pasivos y deterministas. Reciben datos ya obtenidos; lista vacia = paso.

Nunca copian valores de cookies ni cuerpos de archivos expuestos a los hallazgos.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from domain.aspm_core.informe import Hallazgo
from domain.seguridad_core.http import Respuesta

RUTAS_SENSIBLES: tuple[str, ...] = (
    "/.git/HEAD",
    "/.env",
    "/backup/",
    "/uploads/",
    "/.well-known/security.txt",
)
_VERSION = re.compile(r"\d+\.\d+")
_ENV = re.compile(rb"^[A-Z][A-Z0-9_]*=", re.M)


def _h(url: str, titulo: str, sev: str, esperado: str, real: str, accion: str) -> Hallazgo:
    return Hallazgo(titulo, sev, [f"GET {url}", accion], esperado, real, url, None)  # type: ignore[arg-type]


def chequear_cabeceras(url: str, cabeceras: dict[str, str]) -> list[Hallazgo]:
    def falta(titulo: str, sev: str, cab: str, esperado: str) -> Hallazgo:
        return _h(url, titulo, sev, esperado, f"La respuesta no incluye {cab}", "Revisar cabeceras")

    out: list[Hallazgo] = []
    csp = cabeceras.get("content-security-policy")
    if url.startswith("https://") and "strict-transport-security" not in cabeceras:
        out.append(
            falta("Falta HSTS", "media", "Strict-Transport-Security", "HSTS con max-age alto")
        )
    if csp is None:
        out.append(
            falta(
                "Falta Content-Security-Policy",
                "media",
                "Content-Security-Policy",
                "CSP restrictiva",
            )
        )
    elif "unsafe-inline" in csp:
        out.append(
            _h(
                url,
                "CSP permisiva (unsafe-inline)",
                "media",
                "CSP sin 'unsafe-inline'",
                "La CSP permite 'unsafe-inline'",
                "Revisar Content-Security-Policy",
            )
        )
    if "x-frame-options" not in cabeceras and "frame-ancestors" not in (csp or ""):
        out.append(
            falta(
                "Sin protección anti-clickjacking",
                "media",
                "X-Frame-Options ni frame-ancestors",
                "X-Frame-Options o frame-ancestors",
            )
        )
    if cabeceras.get("x-content-type-options", "").lower() != "nosniff":
        out.append(
            falta(
                "Falta X-Content-Type-Options: nosniff",
                "baja",
                "X-Content-Type-Options: nosniff",
                "nosniff",
            )
        )
    if "referrer-policy" not in cabeceras:
        out.append(
            falta("Falta Referrer-Policy", "baja", "Referrer-Policy", "Referrer-Policy restrictiva")
        )
    if "permissions-policy" not in cabeceras:
        out.append(
            falta(
                "Falta Permissions-Policy",
                "baja",
                "Permissions-Policy",
                "Permissions-Policy definida",
            )
        )
    return out


def chequear_cookies(url: str, set_cookies: list[str]) -> list[Hallazgo]:
    out: list[Hallazgo] = []
    for c in set_cookies:
        nombre, *attrs = (p.strip() for p in c.split(";"))
        nombre = nombre.split("=", 1)[0]
        bajos = {a.split("=", 1)[0].lower() for a in attrs}
        faltan = [f for f in ("Secure", "HttpOnly", "SameSite") if f.lower() not in bajos]
        if faltan:
            sev = "media" if {"Secure", "HttpOnly"} & set(faltan) else "baja"
            out.append(
                _h(
                    url,
                    f"Cookie {nombre} con flags de seguridad faltantes",
                    sev,
                    "Secure, HttpOnly y SameSite",
                    f"Falta: {', '.join(faltan)}",
                    "Revisar Set-Cookie",
                )
            )
    return out


def chequear_banner(url: str, cabeceras: dict[str, str]) -> list[Hallazgo]:
    return [
        _h(
            url,
            f"Versión expuesta en cabecera {nombre}",
            "baja",
            "Sin número de versión",
            f"{nombre} revela una versión",
            "Revisar cabeceras",
        )
        for clave, nombre in (("server", "Server"), ("x-powered-by", "X-Powered-By"))
        if _VERSION.search(cabeceras.get(clave, ""))
    ]


def chequear_ruta(base_url: str, ruta: str, r: Respuesta) -> Hallazgo | None:
    url = urljoin(base_url, ruta)
    ok = r.status == 200
    html = "text/html" in r.cabeceras.get("content-type", "")

    def hit(titulo: str, sev: str, esperado: str, real: str) -> Hallazgo:
        return _h(url, titulo, sev, esperado, real, "Revisar si responde con contenido real")

    if ruta == "/.git/HEAD" and ok and r.cuerpo.startswith(b"ref:"):
        return hit("Repositorio .git expuesto", "alta", "404 en /.git/", "/.git/HEAD es accesible")
    if ruta == "/.env" and ok and not html and _ENV.search(r.cuerpo):
        return hit("Archivo .env expuesto", "alta", "404 en /.env", "/.env es accesible")
    if ruta in ("/backup/", "/uploads/") and ok and b"Index of /" in r.cuerpo:
        return hit(
            f"Listado de directorio habilitado en {ruta}",
            "baja",
            "Sin listado de directorio",
            "El servidor lista el directorio",
        )
    if ruta == "/.well-known/security.txt" and not ok:
        return hit(
            "Falta security.txt",
            "baja",
            "security.txt con contacto",
            "No existe /.well-known/security.txt",
        )
    return None


ORIGEN_PRUEBA = "https://auditoria-seguridad.invalid"


def chequear_https(url_http: str, r: Respuesta | None) -> list[Hallazgo]:
    """`r`: GET sin seguir a la version http:// del sitio; None si el puerto 80 no responde."""
    if r is None or (r.ubicacion or "").startswith("https://"):
        return []
    return [
        _h(
            url_http,
            "HTTP no redirige a HTTPS",
            "media",
            "Redirección 301 a HTTPS",
            f"La versión HTTP responde {r.status} sin redirigir a HTTPS",
            "Revisar la redirección",
        )
    ]


def chequear_sin_https(url_final: str) -> list[Hallazgo]:
    if url_final.startswith("https://"):
        return []
    return [
        _h(
            url_final,
            "El sitio no usa HTTPS",
            "alta",
            "Sitio servido por HTTPS",
            "La página final se sirve por HTTP sin cifrar",
            "Revisar la URL final",
        )
    ]


def chequear_cors(url: str, cabeceras: dict[str, str]) -> list[Hallazgo]:
    """`cabeceras`: respuesta a un GET con `Origin: ORIGEN_PRUEBA`."""
    acao = cabeceras.get("access-control-allow-origin", "")
    cred = cabeceras.get("access-control-allow-credentials", "").lower() == "true"

    def h(titulo: str, sev: str) -> Hallazgo:
        return _h(
            url,
            titulo,
            sev,
            "CORS limitado a orígenes de confianza",
            f"Access-Control-Allow-Origin: {acao}; credenciales: {cred}",
            f"Repetir el GET con Origin: {ORIGEN_PRUEBA}",
        )

    if acao == ORIGEN_PRUEBA:
        return (
            [h("CORS refleja cualquier origen con credenciales", "alta")]
            if cred
            else [h("CORS refleja cualquier origen", "baja")]
        )
    if acao == "*" and cred:
        return [h("CORS comodín combinado con credenciales", "baja")]
    return []


_FIRMAS: dict[str, re.Pattern[bytes]] = {
    "traza de Python": re.compile(rb"Traceback \(most recent call last\)"),
    "traza de Java": re.compile(rb"at [A-Za-z_$][\w$]*(?:\.[\w$]+)+\(\w+\.java:\d+\)"),
    "error de PHP": re.compile(rb"(?:Fatal error|Parse error|Warning)(?:</b>)?:.{0,300}? on line"),
    "error de base de datos": re.compile(
        rb"SQLSTATE\[|ORA-\d{5}|You have an error in your SQL syntax|PG::\w+Error"
    ),
    "modo debug de Django": re.compile(rb"DEBUG = True"),
    "modo debug de Laravel/Symfony": re.compile(rb"Whoops! There was an error|Symfony\\Component"),
    "página de error de Spring": re.compile(rb"Whitelabel Error Page"),
    "traza de ASP.NET": re.compile(rb"Server Error in '/' Application"),
    "traza de Node.js": re.compile(rb"at [\w.<>]+ \(/[^)]+\.js:\d+:\d+\)"),
}


def chequear_errores(url: str, r: Respuesta) -> list[Hallazgo]:
    """`r`: respuesta a una ruta inexistente. Solo reporta el tipo de firma, nunca el cuerpo."""
    vistas = [n for n, rx in _FIRMAS.items() if rx.search(r.cuerpo)]
    if not vistas:
        return []
    return [
        _h(
            url,
            "Error con detalle técnico expuesto",
            "media",
            "Página de error genérica",
            f"La respuesta {r.status} muestra: {', '.join(vistas)}",
            "Pedir una ruta inexistente",
        )
    ]
