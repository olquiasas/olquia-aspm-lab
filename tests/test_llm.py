from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from infra import llm


def test_modelo_es_minimax(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MINIMAX_API_KEY", "k")
    m = llm.modelo()
    assert m.model == "MiniMax-M3"
    assert m.anthropic_api_url == "https://api.minimax.io/anthropic"


def test_respaldo_solo_con_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert llm.respaldo() == []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "k")
    assert len(llm.respaldo()) == 1


def test_podar_capturas_deja_solo_las_ultimas() -> None:
    img = {"type": "image", "base64": "AAAA", "mime_type": "image/png"}
    msgs = [AIMessage("hola", id="a")] + [
        ToolMessage([{"type": "text", "text": f"obs {i}"}, img], tool_call_id=str(i), id=f"t{i}")
        for i in range(4)
    ]
    cambio = llm.PodarCapturas(conservar=2).before_model({"messages": msgs}, None)
    assert cambio is not None
    podadas = cambio["messages"]
    assert [m.id for m in podadas] == ["t0", "t1"]
    assert podadas[0].content == [
        {"type": "text", "text": "obs 0"},
        {"type": "text", "text": "[captura anterior omitida]"},
    ]
    assert llm.PodarCapturas(conservar=4).before_model({"messages": msgs}, None) is None
