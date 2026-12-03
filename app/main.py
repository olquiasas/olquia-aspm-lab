"""Punto de entrada: arma el Deep Agent orquestador con los subagentes de `agents/`.

Agregar un agente nuevo no toca este archivo (ver app/loader.py).
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

from deepagents import create_deep_agent

from app.loader import SKILLS_SOLO_LECTURA, load_subagents, skills_backend
from infra import llm

ORCHESTRATOR_PROMPT = """\
Sos el agente orquestador. No resolves nada vos mismo: delegas cada pedido al
subagente cuyo `description` calce mejor. Si ninguno calza, decilo en vez de
improvisar una respuesta. Responde siempre en español, y pedile al subagente que
tambien lo haga.
"""


@lru_cache(maxsize=1)
def _construir() -> Any:
    # Una vez por proceso: los modulos tools.py (y sus locks) quedan compartidos entre runs.
    return create_deep_agent(
        model=llm.modelo(),
        middleware=llm.respaldo(),
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=load_subagents(),
        backend=skills_backend(),
        permissions=SKILLS_SOLO_LECTURA,
    )


async def build_agent() -> Any:
    # langgraph llama la factory por run dentro del event loop: el I/O sincrono va a un thread.
    return await asyncio.to_thread(_construir)


if __name__ == "__main__":
    agent = _construir()
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "hola, quien sos?"}]}
    )
    print(result["messages"][-1].content)
