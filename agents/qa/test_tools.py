"""Tests de las tools del agente qa, con fakes de Garage y del MCP de e2e."""

from __future__ import annotations

import io
import json
import socket
from pathlib import Path
from typing import Any

import pytest
import yaml

from agents.qa import tools

AGENT_DIR = Path(__file__).parent
PID = "0123456789ab"


class FakeStore:
    def __init__(self) -> None:
        self.objs: dict[str, bytes] = {}

    @property
    def keys(self) -> list[str]:
        return sorted(self.objs)

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kw: Any) -> None:  # noqa: N803
        self.objs[Key] = Body

    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        return {"Body": io.BytesIO(self.objs[Key])}

    def list_objects_v2(self, Bucket: str, Prefix: str = "", **kw: Any) -> dict[str, Any]:  # noqa: N803
        return {"Contents": [{"Key": k} for k in self.keys if k.startswith(Prefix)]}

    def get(self, key: str) -> str:
        return self.objs[key].decode()


class FakeCall:
    """Imita `.func` de la tool `call`: (contenido, artifact), con el bloque de
    imagen que arma langchain-mcp-adapters (tools.py: create_image_block)."""

    def __init__(self, bloques: list[dict[str, Any]]) -> None:
        self.bloques = bloques

    def func(self, **kw: Any) -> tuple[list[dict[str, Any]], None]:
        assert kw == {"tool": "screenshot"}
        return self.bloques, None


@pytest.fixture
def fake_store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    s = FakeStore()
    monkeypatch.setattr(tools, "get_object_store", lambda: s)
    return s


@pytest.fixture
def fake_mcp(monkeypatch: pytest.MonkeyPatch) -> FakeCall:
    import base64

    f = FakeCall(
        [
            {"type": "text", "text": "ok"},
            {
                "type": "image",
                "base64": base64.b64encode(b"PNG").decode(),
                "mime_type": "image/png",
            },
        ]
    )
    monkeypatch.setattr(tools, "get_mcp_tool", lambda server, name: f)
    return f


def test_preparar_target_rechaza_privada() -> None:
    assert tools.preparar_target("http://10.0.0.1").startswith("URL rechazada:")


def test_preparar_target_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("QA_PRUEBAS_DIR", str(tmp_path))
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))]
    )
    r = tools.preparar_target("https://example.com")
    assert "prueba_id=" in r and "e2e.config.ts" in r
    pid = r.split("prueba_id=")[1].split()[0]
    assert (tmp_path / "actual" / "e2e.config.ts").exists()
    assert (tmp_path / pid / "e2e.config.ts").exists()


def test_preparar_target_hosts_permitidos(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("QA_PRUEBAS_DIR", str(tmp_path))
    monkeypatch.setenv("QA_HOSTS_PERMITIDOS", "qa-buggy-app")
    assert "prueba_id=" in tools.preparar_target("http://qa-buggy-app/")


def test_registrar_hallazgo_sube_captura_y_json(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    r = tools.registrar_hallazgo(PID, "t", "alta", ["a"], "e", "r", "https://e.com")
    assert f"qa/{PID}/hallazgos/1.png" in fake_store.keys
    assert f"qa/{PID}/hallazgos/1.json" in fake_store.keys
    assert fake_store.objs[f"qa/{PID}/hallazgos/1.png"] == b"PNG"
    assert not r.startswith("Error:")


def test_registrar_hallazgo_sin_captura(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    fake_mcp.bloques = [{"type": "text", "text": "sin imagen"}]
    tools.registrar_hallazgo(PID, "t", "baja", ["a"], "e", "r", "https://e.com")
    assert json.loads(fake_store.get(f"qa/{PID}/hallazgos/1.json"))["captura"] is None
    assert f"qa/{PID}/hallazgos/1.png" not in fake_store.keys


def test_registrar_hallazgo_sin_mcp(fake_store: FakeStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(*a: object) -> None:
        raise KeyError("e2e/call")

    monkeypatch.setattr(tools, "get_mcp_tool", falla)
    r = tools.registrar_hallazgo(PID, "t", "baja", ["a"], "e", "r", "https://e.com")
    assert not r.startswith("Error:")
    assert f"qa/{PID}/hallazgos/1.json" in fake_store.keys


def test_registrar_hallazgo_severidad_invalida(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    assert tools.registrar_hallazgo(PID, "t", "x", ["a"], "e", "r", "u").startswith("Error:")


def test_prueba_id_invalido(fake_store: FakeStore) -> None:
    assert tools.registrar_caso("../x", "t", ["a"], "paso").startswith("Error:")
    assert tools.guardar_test("p1", "ok", "code").startswith("Error:")
    assert tools.finalizar_prueba("p1", "https://e.com").startswith("Error:")
    assert not fake_store.keys


def test_registrar_caso_fallido_sin_hallazgo_devuelve_error(fake_store: FakeStore) -> None:
    assert tools.registrar_caso(PID, "t", ["a"], "fallo").startswith("Error:")
    assert not fake_store.keys


def test_registrar_caso_ok(fake_store: FakeStore) -> None:
    assert not tools.registrar_caso(PID, "t", ["a"], "paso").startswith("Error:")
    assert f"qa/{PID}/casos/1.json" in fake_store.keys


def test_guardar_test_rechaza_slug(fake_store: FakeStore) -> None:
    assert tools.guardar_test(PID, "../x", "code").startswith("Error:")
    assert not fake_store.keys


def test_guardar_test_ok(fake_store: FakeStore) -> None:
    tools.guardar_test(PID, "login-ok", "code")
    assert fake_store.get(f"qa/{PID}/tests/login-ok.e2e.ts") == "code"


def test_finalizar_prueba_escribe_informe(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    tools.registrar_hallazgo(PID, "t", "alta", ["a"], "e", "r", "https://e.com")
    tools.registrar_caso(PID, "c", ["a"], "fallo", "t")
    r = tools.finalizar_prueba(PID, "https://e.com")
    assert r == f"qa/{PID}/informe.md"
    assert fake_store.get(r).startswith("# Informe QA")


def test_eventos_fuera_de_run_no_fallan(fake_store: FakeStore) -> None:
    tools._emitir("caso", PID, {})


def test_pedir_aprobacion() -> None:
    assert tools.pedir_aprobacion("enviar form") == "aprobado"
    cfg = yaml.safe_load((AGENT_DIR / "agent.yaml").read_text())
    assert cfg["require_approval"] == ["pedir_aprobacion", "pedir_credencial"]


def test_pedir_credencial(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from domain.qa_core import config

    monkeypatch.setattr(config, "ARCHIVO_ACCESO", tmp_path / "acceso.json")
    assert "no cargo" in tools.pedir_credencial("login")
    config.escribir_acceso("qa@e.com", "secreto-1")
    r = tools.pedir_credencial("login")
    assert "qa@e.com" in r and "type_secret" in r and "secreto-1" not in r


def test_errores_inesperados_no_filtran_detalle(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla() -> None:
        raise RuntimeError("http://garage:3900 bucket secreto")

    monkeypatch.setattr(tools, "get_object_store", falla)
    assert tools.guardar_test(PID, "ok", "c") == "Error: RuntimeError"


def test_registrar_en_paralelo_no_pisa(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: tools.registrar_caso(PID, f"c{i}", ["a"], "paso"), range(20)))
    assert len([k for k in fake_store.keys if "/casos/" in k]) == 20
