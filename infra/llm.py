"""Modelos del toolkit: MiniMax principal, DeepSeek de respaldo.

Los dos exponen una API compatible con el formato de mensajes de Anthropic (con
imagenes), asi que se usan via el cliente `ChatAnthropic` apuntado a su base_url,
sin dependencias extra. Nada sale hacia Anthropic.
"""

from __future__ import annotations

import os
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelFallbackMiddleware
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import ToolMessage


def _chat(proveedor: str, base_url: str, modelo: str) -> ChatAnthropic:
    return ChatAnthropic(  # type: ignore[call-arg]
        model=os.environ.get(f"{proveedor}_MODEL", modelo),
        base_url=os.environ.get(f"{proveedor}_BASE_URL", base_url),
        api_key=os.environ.get(f"{proveedor}_API_KEY", ""),  # type: ignore[arg-type]
    )


def modelo() -> ChatAnthropic:
    return _chat("MINIMAX", "https://api.minimax.io/anthropic", "MiniMax-M3")


def respaldo() -> list[AgentMiddleware]:
    """DeepSeek si MiniMax falla (error, rate limit, caida). Vacio sin DEEPSEEK_API_KEY."""
    if not os.environ.get("DEEPSEEK_API_KEY"):
        return []
    return [
        ModelFallbackMiddleware(
            _chat("DEEPSEEK", "https://api.deepseek.com/anthropic", "deepseek-flash")
        )
    ]


def _es_imagen(bloque: Any) -> bool:
    return isinstance(bloque, dict) and bloque.get("type") in ("image", "image_url")


class PodarCapturas(AgentMiddleware):
    """Deja la imagen solo en las ultimas `conservar` respuestas de tools que traen captura.

    Cada `observe`/`call` de e2e adjunta una captura en base64: sin podar, el modelo recibe
    todas las anteriores en cada llamada (costo) y cada checkpoint las vuelve a guardar
    (el store de `langgraph dev` llego a 1,3 GB y el server murio por OOM). El texto del
    resultado se conserva; solo la imagen se cambia por un aviso.
    """

    def __init__(self, conservar: int = 2) -> None:
        super().__init__()
        self.conservar = conservar

    def before_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        con_imagen = [
            m
            for m in state["messages"]
            if isinstance(m, ToolMessage)
            and isinstance(m.content, list)
            and any(_es_imagen(b) for b in m.content)
        ]
        viejas = con_imagen[: max(len(con_imagen) - self.conservar, 0)]
        if not viejas:
            return None
        aviso = {"type": "text", "text": "[captura anterior omitida]"}
        # mismo id: el reducer de mensajes reemplaza en lugar de agregar
        return {
            "messages": [
                m.model_copy(
                    update={
                        "content": [aviso if _es_imagen(b) else b for b in m.content],
                        "artifact": None,
                    }
                )
                for m in viejas
            ]
        }
