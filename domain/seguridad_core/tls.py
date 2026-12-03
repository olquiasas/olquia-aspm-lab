"""TLS y certificado: `leer_tls` hace el handshake; `evaluar_tls` es pura."""

from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from domain.aspm_core.informe import Hallazgo

DIAS_AVISO = 15
_OBSOLETOS = {"SSLv3", "TLSv1", "TLSv1.1"}


@dataclass(frozen=True)
class InfoTls:
    version: str | None
    cert: dict[str, Any] | None
    error: str | None


def leer_tls(host: str, puerto: int = 443, timeout: float = 10.0) -> InfoTls:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, puerto), timeout=timeout) as s:
            with ctx.wrap_socket(s, server_hostname=host) as ss:  # pragma: no cover
                return InfoTls(ss.version(), ss.getpeercert(), None)
    except (ssl.SSLError, OSError) as e:
        return InfoTls(None, None, str(e) or type(e).__name__)


def _h(url: str, titulo: str, sev: str, esperado: str, real: str) -> Hallazgo:
    return Hallazgo(titulo, sev, [f"Conectar a {url} por TLS"], esperado, real, url, None)  # type: ignore[arg-type]


def evaluar_tls(url: str, info: InfoTls, ahora: datetime) -> list[Hallazgo]:
    if info.error:
        return [
            _h(
                url,
                "Certificado o conexión TLS inválidos",
                "alta",
                "Certificado válido y confiable",
                info.error,
            )
        ]
    out: list[Hallazgo] = []
    if info.version in _OBSOLETOS:
        out.append(
            _h(
                url,
                "Protocolo TLS obsoleto",
                "alta",
                "TLS 1.2 o superior",
                f"El servidor negocia {info.version}",
            )
        )
    if info.cert and "notAfter" in info.cert:
        vence = datetime.fromtimestamp(ssl.cert_time_to_seconds(info.cert["notAfter"]), UTC)
        dias = (vence - ahora).days
        if vence < ahora:
            out.append(
                _h(
                    url,
                    "Certificado TLS vencido",
                    "alta",
                    "Certificado vigente",
                    f"Venció el {vence:%Y-%m-%d}",
                )
            )
        elif dias < DIAS_AVISO:
            out.append(
                _h(
                    url,
                    "Certificado TLS por vencer",
                    "media",
                    f"Más de {DIAS_AVISO} días de vigencia",
                    f"Vence en {dias} días",
                )
            )
    return out
