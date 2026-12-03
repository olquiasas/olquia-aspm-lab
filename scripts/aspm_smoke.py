"""Humo del runtime e2e por el camino real del agente: carga mcp_servers de
agents/seguridad/agent.yaml, prepara el target, abre sesion SIN config, observa y saca un
screenshot con el mismo helper que usa registrar_hallazgo. Sale != 0 si algo falla."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

from agents.seguridad import tools as seg
from infra.mcp import get_mcp_tool, load_mcp_tools

AGENT_YAML = Path(__file__).resolve().parent.parent / "agents" / "seguridad" / "agent.yaml"


def llamar(nombre: str, args: dict[str, Any]) -> Any:
    # .invoke sin `config` (igual que el agente); devuelve el contenido de la tool
    r = get_mcp_tool("e2e", nombre).invoke(args)
    print(f"--- {nombre}: {str(r)[:300]}")
    return r


def main() -> int:
    servers = yaml.safe_load(AGENT_YAML.read_text())["mcp_servers"]
    print("tools:", sorted(t.name for t in load_mcp_tools(servers)))
    prep = seg.preparar_target("https://example.com")
    print("preparar_target:", prep)
    if not prep.startswith("prueba_id="):
        print("FALLO: preparar_target", file=sys.stderr)
        return 1
    abierta = False
    try:
        llamar("open_session", {})
        abierta = True
        llamar("call", {"tool": "observe"})
        img = seg._captura()
        print("screenshot:", f"{len(img[0])} bytes, {img[1]}" if img else None)
        if not img:
            print("FALLO: sin screenshot", file=sys.stderr)
            return 1
    except Exception as e:
        print(f"FALLO: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        if abierta:
            try:
                llamar("close_session", {})
            except Exception as e:  # no tapar el error original
                print(f"aviso: close_session fallo: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
