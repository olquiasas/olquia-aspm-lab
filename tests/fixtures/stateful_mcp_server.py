"""Servidor MCP con estado para probar que la sesion persiste entre llamadas."""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("stateful")
_valor = ""


@mcp.tool()
def guardar(valor: str) -> str:
    """Guarda un valor en memoria del proceso."""
    global _valor
    _valor = valor
    return "ok"


@mcp.tool()
def leer() -> str:
    """Devuelve el valor guardado y el pid del proceso."""
    return f"{_valor}|{os.getpid()}"


@mcp.tool()
def fallar() -> str:
    """Siempre falla (para probar que el error vuelve como mensaje)."""
    raise ValueError("NO_SESSION: boom")


if __name__ == "__main__":
    mcp.run()
