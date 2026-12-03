"""Cliente HTTP minimo para el recon pasivo: solo GET, sin seguir redirects solo.

Cada URL (y cada `Location`) pasa por `validar_url` antes de conectar.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

from domain.aspm_core.url import validar_url

PAUSA_S = 0.5
MAX_BYTES = 65536


class ErrorRed(ValueError):
    """No se pudo hablar con el host (mensaje apto para el LLM)."""


@dataclass(frozen=True)
class Respuesta:
    url: str
    status: int
    cabeceras: dict[str, str]  # claves en minusculas; repetidas unidas con ", "
    set_cookies: list[str]
    cuerpo: bytes
    ubicacion: str | None  # Location absoluto


class _SinRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None  # el 3xx llega como HTTPError y lo devolvemos como Respuesta


_OPENER = urllib.request.build_opener(_SinRedirect)


def _armar(url: str, status: int, msg: Any, cuerpo: bytes) -> Respuesta:
    cab: dict[str, str] = {}
    for k in msg.keys():  # noqa: SIM118 - Message.keys() repite claves
        k = k.lower()
        if k != "set-cookie" and k not in cab:
            cab[k] = ", ".join(msg.get_all(k) or [])
    loc = cab.get("location")
    return Respuesta(
        url,
        status,
        cab,
        msg.get_all("Set-Cookie") or [],
        cuerpo,
        urljoin(url, loc) if loc else None,
    )


# ponytail: la resolucion DNS de validar_url y la de urllib son separadas (ventana de DNS
# rebinding). Upgrade: conectar a la IP ya validada. El target ya es autorizado/allowlist.
def obtener(
    url: str,
    hosts_permitidos: frozenset[str] = frozenset(),
    timeout: float = 10.0,
    max_bytes: int = MAX_BYTES,
    extra: dict[str, str] | None = None,
) -> Respuesta:
    validar_url(url, hosts_permitidos)
    cab = {"User-Agent": "seguridad-pasivo/1.0", **(extra or {})}
    req = urllib.request.Request(url, headers=cab)  # noqa: S310
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            return _armar(url, r.status, r.headers, r.read(max_bytes))
    except urllib.error.HTTPError as e:  # 3xx/4xx/5xx
        try:
            return _armar(url, e.code, e.headers, e.read(max_bytes))
        finally:
            e.close()
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ErrorRed(f"No se pudo conectar a {urlsplit(url).hostname}") from e


def obtener_siguiendo(
    url: str,
    hosts_permitidos: frozenset[str] = frozenset(),
    saltos: int = 3,
    timeout: float = 10.0,
) -> Respuesta:
    r = obtener(url, hosts_permitidos, timeout)
    for _ in range(saltos):
        if r.ubicacion is None:
            break
        r = obtener(r.ubicacion, hosts_permitidos, timeout)  # re-valida cada salto
    return r
