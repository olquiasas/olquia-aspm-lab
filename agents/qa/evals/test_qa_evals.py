"""Eval de punta a punta: el agente QA prueba qa-buggy-app (docker/qa-buggy-app) y debe
reportar el bug sembrado (registro sin validar el email). Usa LLM: no es determinista.
Correr con `make qa-evals` (dentro de qa-server, que tiene las redes y el env)."""

from __future__ import annotations

import json
import os
import socket
import uuid
from typing import Any

import pytest
from langgraph.types import Command

MAX_REANUDACIONES = 20


def _cdp_alcanzable() -> bool:
    try:
        socket.create_connection(("qa-cdp", 9223), timeout=3).close()
    except OSError:
        return False
    return True


def _prefijos_qa() -> set[str]:
    from agents.qa.tools import _bucket
    from infra.object_store import get_object_store

    r = get_object_store().list_objects_v2(Bucket=_bucket(), Prefix="qa/", Delimiter="/")
    return {p["Prefix"] for p in r.get("CommonPrefixes", [])}


def _agente_con_checkpointer() -> Any:
    """Mismo grafo que app.main pero con checkpointer en memoria: sin el, interrupt()/resume
    no funcionan en invoke directo (langgraph dev pone el suyo, por eso app.main no lo lleva)."""
    from deepagents import create_deep_agent
    from langgraph.checkpoint.memory import InMemorySaver

    from app.loader import SKILLS_SOLO_LECTURA, load_subagents, skills_backend
    from app.main import ORCHESTRATOR_PROMPT
    from infra import llm

    return create_deep_agent(
        model=llm.modelo(),
        middleware=llm.respaldo(),
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=load_subagents(),
        backend=skills_backend(),
        permissions=SKILLS_SOLO_LECTURA,
        checkpointer=InMemorySaver(),
    )


def _hallazgos(prueba_id: str) -> list[dict[str, Any]]:
    from agents.qa.tools import _leer_json, _listar

    claves = _listar(f"qa/{prueba_id}/hallazgos/")
    return [_leer_json(k) for k in claves if k.endswith(".json")]


@pytest.mark.eval
def test_qa_encuentra_bug_sembrado(monkeypatch: pytest.MonkeyPatch) -> None:
    motivos = []
    if not os.environ.get("MINIMAX_API_KEY"):
        motivos.append("eval usa LLM (falta MINIMAX_API_KEY)")
    if not _cdp_alcanzable():
        motivos.append("qa-cdp:9223 (CDP) no alcanzable; correr make qa-up")
    if motivos:
        pytest.skip("; ".join(motivos))
    monkeypatch.setenv("QA_HOSTS_PERMITIDOS", "qa-buggy-app.localhost")
    agente = _agente_con_checkpointer()

    antes = _prefijos_qa()
    config = {"configurable": {"thread_id": uuid.uuid4().hex}}
    entrada: Any = {
        "messages": [
            {"role": "user", "content": "Probá http://qa-buggy-app.localhost/ . Foco: registro"}
        ]
    }
    for _ in range(MAX_REANUDACIONES + 1):
        res = agente.invoke(entrada, config)
        interrupciones = res.get("__interrupt__")
        if not interrupciones:
            break
        # aprueba toda solicitud HITL pendiente (deepagents: action_requests)
        decisiones = [
            {"type": "approve"} for i in interrupciones for _ in i.value["action_requests"]
        ]
        entrada = Command(resume={"decisions": decisiones})
    else:
        pytest.fail("el agente siguio pidiendo aprobaciones tras el tope de reanudaciones")

    nuevos = _prefijos_qa() - antes
    assert nuevos, "el agente no guardo ninguna prueba en Garage"
    hallazgos = [h for p in nuevos for h in _hallazgos(p.split("/")[1])]
    assert hallazgos, "el agente no registro hallazgos"
    textos = [(h["titulo"] + h["real"]).lower() for h in hallazgos]
    assert any(w in t for t in textos for w in ("email", "correo")), json.dumps(
        hallazgos, ensure_ascii=False
    )
