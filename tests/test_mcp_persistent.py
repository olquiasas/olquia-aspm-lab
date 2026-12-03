"""La sesion MCP debe persistir entre llamadas a tools (servidores con estado)."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path
from typing import Any

from langchain_core.messages import ToolMessage

from infra import mcp as infra_mcp

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "stateful_mcp_server.py"
SERVERS: dict[str, dict[str, Any]] = {
    "s": {"transport": "stdio", "command": sys.executable, "args": [str(FIXTURE)]}
}


def _texto(res: Any) -> str:
    if isinstance(res, list):
        return "".join(b["text"] if isinstance(b, dict) else str(b) for b in res)
    return str(res)


def test_estado_sobrevive_entre_llamadas() -> None:
    tools = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    tools["guardar"].invoke({"valor": "x"})
    assert _texto(tools["leer"].invoke({})).split("|")[0] == "x"


def test_misma_config_reusa_sesion() -> None:
    a = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    b = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    assert _texto(a["leer"].invoke({})).split("|")[1] == _texto(b["leer"].invoke({})).split("|")[1]


def test_funciona_desde_otro_event_loop() -> None:
    async def caso() -> None:
        tools = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
        await tools["guardar"].ainvoke({"valor": "y"})
        assert _texto(await tools["leer"].ainvoke({})).split("|")[0] == "y"

    asyncio.run(caso())


def test_get_mcp_tool() -> None:
    infra_mcp.load_mcp_tools(SERVERS)
    assert infra_mcp.get_mcp_tool("s", "leer").name == "leer"


def test_toolcall_devuelve_toolmessage() -> None:
    tools = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    msg = tools["guardar"].invoke(
        {"type": "tool_call", "name": "guardar", "args": {"valor": "z"}, "id": "1"}
    )
    assert isinstance(msg, ToolMessage)
    assert _texto(msg.content) == "ok"


def test_error_de_tool_vuelve_como_mensaje() -> None:
    tools = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    msg = tools["fallar"].invoke({"type": "tool_call", "name": "fallar", "args": {}, "id": "1"})
    assert isinstance(msg, ToolMessage)
    assert msg.status == "error"
    assert "NO_SESSION: boom" in _texto(msg.content)


def test_cerrar_termina_proceso_hijo() -> None:
    tools = {t.name: t for t in infra_mcp.load_mcp_tools(SERVERS)}
    pid = int(_texto(tools["leer"].invoke({})).split("|")[1])
    infra_mcp._cerrar()
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    raise AssertionError("el proceso hijo sigue vivo")
