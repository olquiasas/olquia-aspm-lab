"""Conexion generica a servidores MCP via langchain-mcp-adapters. No decide que
hace un agente con las tools que trae un servidor: solo las conecta. Ver
infra/README.md para el formato de `mcp_servers` en agent.yaml.

La sesion de cada servidor es persistente: `client.get_tools()` abre un proceso
nuevo por llamada y pierde el estado, y servidores con estado (como `e2e mcp`)
lo necesitan entre llamadas. Por eso cada servidor vive en una sesion abierta
dentro de un event loop de fondo, y las tools devueltas delegan en ese loop."""

from __future__ import annotations

import asyncio
import atexit
import concurrent.futures
import json
import threading
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools as _cargar_tools_sesion

_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None
# (evento de cierre, future de la tarea que mantiene la sesion)
_sesiones: list[tuple[asyncio.Event, concurrent.futures.Future[None]]] = []
# clave: json de {nombre: conf}; valor: tools envueltas de ese servidor
_cache: dict[str, list[BaseTool]] = {}


def _loop_de_fondo() -> asyncio.AbstractEventLoop:
    # Se llama con _lock tomado.
    global _loop
    if _loop is None:
        _loop = asyncio.new_event_loop()
        threading.Thread(target=_loop.run_forever, daemon=True).start()
    return _loop


def _envolver(t: BaseTool, loop: asyncio.AbstractEventLoop) -> BaseTool:
    """Tool que ejecuta la original en el loop de fondo, desde cualquier hilo/loop.
    Conserva (contenido, artifact) de la tool del adaptador."""
    original = t.coroutine  # type: ignore[attr-defined]

    def func(**kwargs: Any) -> Any:
        return asyncio.run_coroutine_threadsafe(original(**kwargs), loop).result()

    async def coroutine(**kwargs: Any) -> Any:
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(original(**kwargs), loop))

    return StructuredTool.from_function(
        func=func,
        coroutine=coroutine,
        name=t.name,
        description=t.description,
        args_schema=t.args_schema,
        response_format="content_and_artifact",
        # Error de la tool (p. ej. elemento no encontrado) vuelve al modelo como mensaje,
        # en vez de tumbar el run.
        handle_tool_error=True,
    )


async def _mantener_sesion(
    nombre: str,
    conf: dict[str, Any],
    loop: asyncio.AbstractEventLoop,
    listo: concurrent.futures.Future[list[BaseTool]],
    cierre: asyncio.Event,
) -> None:
    try:
        # `conf` viene de un `agent.yaml` sin tipar; confiamos en que respeta la
        # forma de StdioConnection/SSEConnection/etc en tiempo de ejecucion.
        client = MultiServerMCPClient({nombre: conf})  # type: ignore[dict-item]
        async with client.session(nombre) as session:
            tools = await _cargar_tools_sesion(session)
            listo.set_result([_envolver(t, loop) for t in tools])
            await cierre.wait()
    except Exception as e:
        if listo.done():
            raise
        listo.set_exception(e)


def load_mcp_tools(servers: dict[str, dict[str, Any]]) -> list[BaseTool]:
    """Version sincrona, para usar en el arranque (app/loader.py). La misma config
    de servidor reusa la sesion ya abierta."""
    resultado: list[BaseTool] = []
    for nombre, conf in servers.items():
        clave = json.dumps({nombre: conf}, sort_keys=True)
        with _lock:
            if clave not in _cache:
                loop = _loop_de_fondo()
                cierre = asyncio.Event()
                listo: concurrent.futures.Future[list[BaseTool]] = concurrent.futures.Future()
                tarea = asyncio.run_coroutine_threadsafe(
                    _mantener_sesion(nombre, conf, loop, listo, cierre), loop
                )
                _cache[clave] = listo.result(timeout=60)
                _sesiones.append((cierre, tarea))
            resultado.extend(_cache[clave])
    return resultado


def get_mcp_tool(server: str, name: str) -> BaseTool:
    """Tool ya cargada de ese servidor. KeyError si no existe."""
    with _lock:
        for clave, tools in _cache.items():
            if server in json.loads(clave):
                for t in tools:
                    if t.name == name:
                        return t
    raise KeyError(f"{server}/{name}")


def _cerrar() -> None:
    """Cierra las sesiones (termina los procesos hijo) y detiene el loop."""
    global _loop
    with _lock:
        if _loop is None:
            return
        for cierre, _ in _sesiones:
            _loop.call_soon_threadsafe(cierre.set)
        for _, tarea in _sesiones:
            try:
                tarea.result(timeout=10)
            except Exception:  # noqa: S110 - cierre best-effort
                pass
        _loop.call_soon_threadsafe(_loop.stop)
        _loop = None
        _sesiones.clear()
        _cache.clear()


atexit.register(_cerrar)
