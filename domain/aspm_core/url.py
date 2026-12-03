"""Validacion de URLs objetivo del agente de seguridad (defensa SSRF, primera capa).

La segunda capa es el proxy de red; aqui se rechaza lo evidente antes de abrir
una sesion de navegador.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

PUERTOS_PERMITIDOS = {80, 443}


def parsear_hosts(valor: str) -> frozenset[str]:
    """Hosts separados por coma (p. ej. ASPM_HOSTS_PERMITIDOS); ignora vacios."""
    return frozenset(h.strip() for h in valor.split(",") if h.strip())


class UrlRechazada(ValueError):
    """La URL no es segura o valida para probar."""


def _ip_prohibida(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # is_global cubre loopback, privadas, link-local, reservadas y CGNAT
    return not ip.is_global or ip.is_multicast


def validar_url(url: str, hosts_permitidos: frozenset[str] = frozenset()) -> str:
    """Devuelve la URL sin cambios si es valida; si no, lanza UrlRechazada."""
    try:
        partes = urlsplit(url)
        puerto = partes.port
    except ValueError as e:
        raise UrlRechazada(f"URL mal formada: {e}") from e
    if partes.scheme not in ("http", "https"):
        raise UrlRechazada("Solo se permiten esquemas http y https")
    host = (partes.hostname or "").lower()
    if not host:
        raise UrlRechazada("La URL no tiene host")
    if partes.username is not None or partes.password is not None:
        raise UrlRechazada("La URL no puede incluir usuario ni clave")
    if host in {h.lower() for h in hosts_permitidos}:
        return url
    if puerto is not None and puerto not in PUERTOS_PERMITIDOS:
        raise UrlRechazada(f"Puerto {puerto} no permitido (solo 80 y 443)")

    try:
        literal: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if _ip_prohibida(literal):
            raise UrlRechazada(f"IP no publica: {literal}")
        return url

    # Formas numericas raras (0x7f000001, 2130706433) que el SO resolveria como IP
    try:
        socket.inet_aton(host)
    except OSError:
        pass
    else:
        raise UrlRechazada(f"Host con forma numerica ambigua: {host}")

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise UrlRechazada(f"No se pudo resolver {host}") from e
    for info in infos:
        ip = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        if _ip_prohibida(ip):
            raise UrlRechazada(f"{host} resuelve a una IP no publica: {ip}")
    return url
