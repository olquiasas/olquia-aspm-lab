# ruff: noqa: E501 - catalogo de textos: una remediacion por linea se lee mejor
"""Catalogo de controles de la auditoria (basado en OWASP WSTG v4.2).

`pasivo` = el agente lo prueba hoy. `activo` = requiere enviar pruebas a la app
(fase 2): en el informe queda como "no probado" con ese motivo.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CARACTERISTICAS: tuple[str, ...] = ("login", "formularios", "api", "pagos", "subida_archivos")


@dataclass(frozen=True)
class Control:
    id: str
    categoria: str
    titulo: str
    modo: Literal["pasivo", "activo"]
    requiere: str | None  # caracteristica que hace aplicable el control; None = siempre
    wstg: str
    remediacion: str
    dos_cuentas: bool = False  # el control solo se verifica con una segunda cuenta


def _c(
    id: str,
    cat: str,
    titulo: str,
    modo: str,
    requiere: str | None,
    wstg: str,
    rem: str,
    dos_cuentas: bool = False,
) -> Control:
    return Control(id, cat, titulo, modo, requiere, wstg, rem, dos_cuentas)  # type: ignore[arg-type]


CONTROLES: tuple[Control, ...] = (
    # --- Configuracion y transporte (pasivos, siempre) ---
    _c(
        "CONF-TLS",
        "Configuración",
        "TLS y certificado",
        "pasivo",
        None,
        "WSTG-CRYP-01",
        "Usar TLS 1.2 o superior y un certificado válido de una CA confiable; automatizar la renovación (ACME).",
    ),
    _c(
        "CONF-HTTPS",
        "Configuración",
        "Uso de HTTPS y redirección desde HTTP",
        "pasivo",
        None,
        "WSTG-CRYP-03",
        "Servir todo por HTTPS y redirigir HTTP a HTTPS con 301; activar HSTS.",
    ),
    _c(
        "CONF-CABECERAS",
        "Configuración",
        "Cabeceras de seguridad",
        "pasivo",
        None,
        "WSTG-CONF-07, WSTG-CONF-12, WSTG-CLNT-09",
        "Configurar HSTS, una CSP restrictiva, X-Frame-Options o frame-ancestors, nosniff, Referrer-Policy y Permissions-Policy en el servidor o proxy.",
    ),
    _c(
        "CONF-VERSIONES",
        "Configuración",
        "Versiones de software expuestas",
        "pasivo",
        None,
        "WSTG-INFO-02",
        "Ocultar la versión en Server y X-Powered-By (p. ej. server_tokens off, expose_php Off).",
    ),
    _c(
        "CONF-RUTAS",
        "Configuración",
        "Archivos y rutas sensibles expuestos",
        "pasivo",
        None,
        "WSTG-CONF-04",
        "No desplegar .git, .env ni backups; bloquearlos y desactivar listados de directorio en el servidor web; publicar security.txt.",
    ),
    _c(
        "CONF-ERRORES",
        "Manejo de errores",
        "Errores sin detalle técnico",
        "pasivo",
        None,
        "WSTG-ERRH-01",
        "Desactivar el modo debug en producción y devolver páginas de error genéricas; dejar el detalle solo en los logs.",
    ),
    _c(
        "CONF-CORS",
        "Cliente",
        "Política CORS",
        "pasivo",
        None,
        "WSTG-CLNT-07",
        "No reflejar orígenes arbitrarios: usar una lista explícita de orígenes y permitir credenciales solo para orígenes de confianza.",
    ),
    _c(
        "CONF-MIXTO",
        "Configuración",
        "Contenido mixto",
        "pasivo",
        None,
        "WSTG-CRYP-03",
        "Cargar todos los recursos (scripts, estilos, imágenes, formularios) por HTTPS.",
    ),
    _c(
        "CLNT-SRI",
        "Cliente",
        "Integridad de recursos de terceros (SRI)",
        "pasivo",
        None,
        "-",
        "Agregar integrity y crossorigin a scripts y hojas de estilo de otros dominios, o alojarlos en el propio sitio.",
    ),
    _c(
        "SESS-COOKIES",
        "Sesiones",
        "Atributos de seguridad de cookies",
        "pasivo",
        None,
        "WSTG-SESS-02",
        "Marcar las cookies de sesión con Secure, HttpOnly y SameSite=Lax o Strict.",
    ),
    # --- Pasivos que dependen de caracteristicas ---
    _c(
        "SESS-CSRF",
        "Sesiones",
        "Protección CSRF en formularios",
        "pasivo",
        "formularios",
        "WSTG-SESS-05",
        "Incluir un token anti-CSRF por sesión en todo formulario que cambie estado y validarlo en el servidor; complementar con SameSite.",
    ),
    _c(
        "ATHN-CANAL",
        "Autenticación",
        "Credenciales por canal cifrado",
        "pasivo",
        "login",
        "WSTG-ATHN-01",
        "Servir el formulario de login y enviar las credenciales solo por HTTPS.",
    ),
    # --- Activos (fase 2) ---
    _c(
        "ATHN-BLOQUEO",
        "Autenticación",
        "Límite ante intentos fallidos de login",
        "activo",
        "login",
        "WSTG-ATHN-03",
        "Limitar intentos por cuenta e IP (rate limit, bloqueo temporal o CAPTCHA) y alertar.",
    ),
    _c(
        "IDNT-ENUMERACION",
        "Autenticación",
        "Enumeración de usuarios (login y recuperación)",
        "activo",
        "login",
        "WSTG-IDNT-04",
        "Responder con el mismo mensaje y tiempo exista o no la cuenta.",
    ),
    _c(
        "SESS-FIJACION",
        "Sesiones",
        "Fijación de sesión",
        "activo",
        "login",
        "WSTG-SESS-03",
        "Regenerar el identificador de sesión al iniciar sesión.",
    ),
    _c(
        "SESS-LOGOUT",
        "Sesiones",
        "Cierre de sesión e inactividad",
        "activo",
        "login",
        "WSTG-SESS-06",
        "Invalidar la sesión en el servidor al cerrar sesión y tras un tiempo de inactividad.",
    ),
    _c(
        "ATHZ-IDOR",
        "Autorización",
        "Acceso a datos de otro usuario (IDOR)",
        "activo",
        "login",
        "WSTG-ATHZ-04",
        "Verificar en el servidor que cada objeto pedido pertenece al usuario autenticado.",
        True,
    ),
    _c(
        "ATHZ-ROLES",
        "Autorización",
        "Escalada de privilegios entre roles",
        "activo",
        "login",
        "WSTG-ATHZ-03",
        "Aplicar control de acceso por rol en cada endpoint del servidor, no solo ocultando la interfaz.",
        True,
    ),
    _c(
        "INPV-XSS",
        "Validación de entrada",
        "Cross-site scripting (XSS)",
        "activo",
        "formularios",
        "WSTG-INPV-01, WSTG-INPV-02",
        "Codificar la salida según el contexto, validar entradas y usar una CSP restrictiva.",
    ),
    _c(
        "INPV-SQLI",
        "Validación de entrada",
        "Inyección SQL",
        "activo",
        "formularios",
        "WSTG-INPV-05",
        "Usar consultas parametrizadas u ORM; nunca concatenar entradas en SQL.",
    ),
    _c(
        "BUSL-VALIDACION",
        "Lógica de negocio",
        "Validación de cantidades, precios y pasos",
        "activo",
        "pagos",
        "WSTG-BUSL-01",
        "Validar en el servidor cantidades, precios y el orden de los pasos; no confiar en el cliente.",
    ),
    _c(
        "BUSL-SUBIDA",
        "Lógica de negocio",
        "Subida de archivos",
        "activo",
        "subida_archivos",
        "WSTG-BUSL-08",
        "Validar tipo y tamaño en el servidor, renombrar, guardar fuera de la raíz web y escanear.",
    ),
    _c(
        "API-EXPOSICION",
        "API",
        "Autenticación y exposición de datos en la API",
        "activo",
        "api",
        "-",
        "Exigir autenticación y autorización en cada endpoint y devolver solo los campos necesarios.",
    ),
)

_POR_ID = {c.id: c for c in CONTROLES}


def control(id: str) -> Control | None:
    return _POR_ID.get(id)


def validar_caracteristicas(caracteristicas: list[str]) -> set[str]:
    malas = sorted(set(caracteristicas) - set(CARACTERISTICAS))
    if malas:
        raise ValueError(f"Características desconocidas: {malas}; válidas: {list(CARACTERISTICAS)}")
    return set(caracteristicas)


def plan(
    caracteristicas: set[str], usados: set[str] | frozenset[str] = frozenset()
) -> list[Control]:
    """Controles aplicables, en orden de catalogo. `usados`: ids ya registrados en casos
    (entran aunque su caracteristica no se haya declarado)."""
    return [
        c
        for c in CONTROLES
        if c.requiere is None or c.requiere in caracteristicas or c.id in usados
    ]
