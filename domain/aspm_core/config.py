"""Generacion del e2e.config.ts que carga la herramienta Node `e2e`."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

# Credencial del proyecto activo para `type_secret("app")`. Fuera de /opt/e2e (la raiz de e2e)
# para que `upload` no pueda mandarla a la pagina; el agente no tiene acceso a disco.
ARCHIVO_ACCESO = Path(os.environ.get("ASPM_ACCESO_ARCHIVO", "/tmp/qa-acceso.json"))  # noqa: S108
# Flag del proyecto activo: habilita las pruebas activas del agente `seguridad`.
ARCHIVO_MODO = Path(os.environ.get("ASPM_MODO_ARCHIVO", "/tmp/qa-modo.json"))  # noqa: S108

# Chrome rechaza CDP con Host que no sea IP: el config resuelve el nombre a IP.
_PLANTILLA = """import { lookup } from 'node:dns/promises';
import { readFileSync } from 'node:fs';
import type { E2EConfig } from 'e2e';
import { web } from '@e2e-dev/web';

export default {
  targets: [{
    engine: web({ viewport: null, connect: { cdpEndpoint: async () =>
      `http://${(await lookup(%(host)s)).address}:%(puerto)d` } }),
    app: { url: %(url)s },
  }],
  // La clave se lee al llenar el campo: el modelo solo conoce el nombre "app".
  credentials: { app: { username: 'app', password: () => {
    try { return JSON.parse(readFileSync(%(acceso)s, 'utf8')).clave; } catch { return ''; }
  } } },
} satisfies E2EConfig;
"""


def slug_test(nombre: str) -> str:
    if not _SLUG.fullmatch(nombre):
        raise ValueError(f"Nombre de test invalido: {nombre!r}")
    return nombre


def generar_config(url: str, dir_prueba: Path, cdp_host: str, cdp_port: int) -> Path:
    # json.dumps da comillas dobles y escapa; el host debe verse como lookup('host')
    host = "'" + cdp_host.replace("\\", "\\\\").replace("'", "\\'") + "'"
    ruta = dir_prueba / "e2e.config.ts"
    ruta.write_text(
        _PLANTILLA
        % {
            "host": host,
            "puerto": cdp_port,
            "url": json.dumps(url),
            "acceso": json.dumps(str(ARCHIVO_ACCESO)),
        },
        encoding="utf-8",
    )
    return ruta


def escribir_acceso(usuario: str, clave: str) -> None:
    """Deja la credencial para e2e (solo el usuario del proceso puede leerla)."""
    ARCHIVO_ACCESO.unlink(missing_ok=True)
    fd = os.open(ARCHIVO_ACCESO, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"usuario": usuario, "clave": clave}, f)


def borrar_acceso() -> None:
    ARCHIVO_ACCESO.unlink(missing_ok=True)


def usuario_acceso() -> str | None:
    """Usuario de la credencial activa (no es secreto); None si no hay."""
    try:
        return str(json.loads(ARCHIVO_ACCESO.read_text(encoding="utf-8"))["usuario"])
    except (OSError, ValueError, KeyError):
        return None


def escribir_modo_activo(activo: bool) -> None:
    """Deja el flag de pruebas activas del proyecto en curso (lo lee el agente)."""
    ARCHIVO_MODO.write_text(json.dumps({"pruebas_activas": bool(activo)}), encoding="utf-8")


def pruebas_activas() -> bool:
    """True solo si el proyecto activo habilito las pruebas activas. Ante la duda, False."""
    try:
        return bool(json.loads(ARCHIVO_MODO.read_text(encoding="utf-8"))["pruebas_activas"])
    except (OSError, ValueError, KeyError):
        return False
