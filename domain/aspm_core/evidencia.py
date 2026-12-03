"""Helpers puros para evidencia: captura de pantalla y numeracion de objetos."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any

_NUM = re.compile(r"/(\d+)\.json$")


def extraer_imagen(bloques: Any) -> tuple[bytes, str] | None:
    """Primer bloque {"type":"image","base64":...,"mime_type":...} (formato de
    langchain-mcp-adapters) como (bytes, mime). None si no hay o no decodifica."""
    if not isinstance(bloques, list):
        return None
    for b in bloques:
        if isinstance(b, dict) and b.get("type") == "image" and b.get("base64"):
            try:
                return base64.b64decode(b["base64"], validate=True), str(
                    b.get("mime_type", "image/png")
                )
            except (binascii.Error, ValueError):
                return None
    return None


def siguiente_numero(keys: list[str]) -> int:
    """Siguiente numero libre segun keys `.../<n>.json` (max + 1, no cuenta)."""
    nums = [int(m.group(1)) for k in keys if (m := _NUM.search(k))]
    return max(nums, default=0) + 1
