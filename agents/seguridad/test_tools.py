"""Tests de las tools del agente seguridad, con fakes de Garage y del MCP de e2e."""

from __future__ import annotations

import io
import json
import socket
from pathlib import Path
from typing import Any

import pytest
import yaml

from agents.seguridad import tools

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
    monkeypatch.setenv("ASPM_PRUEBAS_DIR", str(tmp_path))
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))]
    )
    r = tools.preparar_target("https://example.com")
    assert "prueba_id=" in r and "e2e.config.ts" in r
    pid = r.split("prueba_id=")[1].split()[0]
    assert (tmp_path / "actual" / "e2e.config.ts").exists()
    assert (tmp_path / pid / "e2e.config.ts").exists()


def test_preparar_target_hosts_permitidos(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ASPM_PRUEBAS_DIR", str(tmp_path))
    monkeypatch.setenv("ASPM_HOSTS_PERMITIDOS", "aspm-buggy-app")
    assert "prueba_id=" in tools.preparar_target("http://aspm-buggy-app/")


def test_registrar_hallazgo_sube_captura_y_json(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    r = tools.registrar_hallazgo(PID, "t", "alta", ["a"], "e", "r", "https://e.com")
    assert f"aspm/{PID}/hallazgos/1.png" in fake_store.keys
    assert f"aspm/{PID}/hallazgos/1.json" in fake_store.keys
    assert fake_store.objs[f"aspm/{PID}/hallazgos/1.png"] == b"PNG"
    assert not r.startswith("Error:")


def test_registrar_hallazgo_sin_captura(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    fake_mcp.bloques = [{"type": "text", "text": "sin imagen"}]
    tools.registrar_hallazgo(PID, "t", "baja", ["a"], "e", "r", "https://e.com")
    assert json.loads(fake_store.get(f"aspm/{PID}/hallazgos/1.json"))["captura"] is None
    assert f"aspm/{PID}/hallazgos/1.png" not in fake_store.keys


def test_registrar_hallazgo_sin_mcp(fake_store: FakeStore, monkeypatch: pytest.MonkeyPatch) -> None:
    def falla(*a: object) -> None:
        raise KeyError("e2e/call")

    monkeypatch.setattr(tools, "get_mcp_tool", falla)
    r = tools.registrar_hallazgo(PID, "t", "baja", ["a"], "e", "r", "https://e.com")
    assert not r.startswith("Error:")
    assert f"aspm/{PID}/hallazgos/1.json" in fake_store.keys


def test_registrar_hallazgo_severidad_invalida(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    assert tools.registrar_hallazgo(PID, "t", "x", ["a"], "e", "r", "u").startswith("Error:")


def test_prueba_id_invalido(fake_store: FakeStore) -> None:
    assert tools.registrar_caso("../x", "t", ["a"], "paso").startswith("Error:")
    assert tools.analizar_http("p1", "https://e.com").startswith("Error:")
    assert tools.chequear_rutas("p1", "https://e.com").startswith("Error:")
    assert tools.finalizar_prueba("p1", "https://e.com").startswith("Error:")
    assert not fake_store.keys


def test_registrar_caso_fallido_sin_hallazgo_devuelve_error(fake_store: FakeStore) -> None:
    assert tools.registrar_caso(PID, "t", ["a"], "fallo").startswith("Error:")
    assert not fake_store.keys


def test_registrar_caso_ok(fake_store: FakeStore) -> None:
    assert not tools.registrar_caso(PID, "t", ["a"], "paso").startswith("Error:")
    assert f"aspm/{PID}/casos/1.json" in fake_store.keys


def test_finalizar_prueba_escribe_informe(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    tools.registrar_hallazgo(PID, "t", "alta", ["a"], "e", "r", "https://e.com")
    tools.registrar_caso(PID, "c", ["a"], "fallo", "t")
    r = tools.finalizar_prueba(PID, "https://e.com")
    assert r == f"aspm/{PID}/informe.md"
    assert fake_store.get(r).startswith("# Informe de seguridad: https://e.com")


def test_eventos_fuera_de_run_no_fallan(fake_store: FakeStore) -> None:
    tools._emitir("caso", PID, {})


def test_pedir_credencial(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from domain.aspm_core import config

    monkeypatch.setattr(config, "ARCHIVO_ACCESO", tmp_path / "acceso.json")
    assert "no cargo" in tools.pedir_credencial("login")
    config.escribir_acceso("user@e.com", "secreto-1")
    r = tools.pedir_credencial("login")
    assert "user@e.com" in r and "type_secret" in r and "secreto-1" not in r


def test_errores_inesperados_no_filtran_detalle(monkeypatch: pytest.MonkeyPatch) -> None:
    def falla() -> None:
        raise RuntimeError("http://garage:3900 bucket secreto")

    monkeypatch.setattr(tools, "get_object_store", falla)
    assert tools.registrar_caso(PID, "ok", ["a"], "paso") == "Error: RuntimeError"


def test_registrar_en_paralelo_no_pisa(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: tools.registrar_caso(PID, f"c{i}", ["a"], "paso"), range(20)))
    assert len([k for k in fake_store.keys if "/casos/" in k]) == 20


# --- analizar_http / chequear_rutas ---

from domain.seguridad_core.chequeos import RUTAS_SENSIBLES  # noqa: E402
from domain.seguridad_core.http import PAUSA_S, ErrorRed, Respuesta  # noqa: E402
from domain.seguridad_core.tls import InfoTls  # noqa: E402


def _resp(
    url: str, cab: dict[str, str] | None = None, cookies: list[str] | None = None
) -> Respuesta:
    return Respuesta(url, 200, cab or {}, cookies or [], b"", None)


@pytest.fixture
def red(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    estado: dict[str, Any] = {"tls": [], "sleeps": [], "resp": None, "rutas": {}}
    monkeypatch.setenv("ASPM_HOSTS_PERMITIDOS", "e.com")

    def siguiendo(url: str, hosts: Any, *a: Any, **k: Any) -> Respuesta:
        if isinstance(estado["resp"], Exception):
            raise estado["resp"]
        r: Respuesta = estado["resp"]
        return r

    def tls(host: str, *a: Any, **k: Any) -> InfoTls:
        estado["tls"].append(host)
        return InfoTls("TLSv1.3", {"notAfter": "Jan  1 00:00:00 2099 GMT"}, None)

    def obtener(url: str, hosts: Any, *a: Any, **k: Any) -> Respuesta:
        estado.setdefault("extra", []).append(k.get("extra"))
        if url.startswith("http://e.com") and "http" not in estado["rutas"]:
            return Respuesta(url, 301, {}, [], b"", "https://e.com/")
        if k.get("extra") and "cors" in estado["rutas"]:
            return estado["rutas"]["cors"]  # type: ignore[no-any-return]
        ruta = "/" + url.split("e.com/", 1)[1]
        if ruta.endswith("-no-existe") and "error" in estado["rutas"]:
            return estado["rutas"]["error"]  # type: ignore[no-any-return]
        return estado["rutas"].get(ruta) or Respuesta(
            url, 200, {"content-type": "text/html"}, [], b"<html>app</html>", None
        )

    monkeypatch.setattr(tools, "obtener_siguiendo", siguiendo)
    monkeypatch.setattr(tools, "leer_tls", tls)
    monkeypatch.setattr(tools, "obtener", obtener)
    monkeypatch.setattr("time.sleep", lambda s: estado["sleeps"].append(s))
    return estado


def test_analizar_http_registra_hallazgos_casos_y_evidencia(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    red["resp"] = _resp("https://e.com/", {"server": "nginx/1.18.0"}, ["sid=SECRETO; Path=/"])
    r = tools.analizar_http(PID, "https://e.com")
    assert not r.startswith("Error") and "hallazgos" in r and red["tls"] == ["e.com"]
    claves = fake_store.keys
    assert any(k.startswith(f"aspm/{PID}/hallazgos/") and k.endswith(".json") for k in claves)
    assert any(k.startswith(f"aspm/{PID}/casos/") for k in claves)
    crudas = [k for k in claves if k.startswith(f"aspm/{PID}/evidencia/cabeceras-")]
    assert len(crudas) == 1 and "nginx/1.18.0" in fake_store.get(crudas[0])
    assert all("SECRETO" not in fake_store.get(k) for k in claves)


def test_analizar_http_sitio_http_sin_tls_ni_cookies(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    red["resp"] = _resp("http://e.com/")
    assert not tools.analizar_http(PID, "http://e.com").startswith("Error")
    assert red["tls"] == []


def test_analizar_http_cabeceras_mixtas_ya_normalizadas_sin_hallazgos(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    seguras = {
        "strict-transport-security": "max-age=1",
        "content-security-policy": "default-src 'self'; frame-ancestors 'none'",
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
        "permissions-policy": "geolocation=()",
    }
    red["resp"] = _resp("https://e.com/", seguras)
    assert "0 hallazgos" in tools.analizar_http(PID, "https://e.com")


def test_analizar_http_url_rechazada(fake_store: FakeStore, red: dict[str, Any]) -> None:
    assert tools.analizar_http(PID, "http://127.0.0.1/").startswith("Error")


def test_analizar_http_target_caido_conserva_tls(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    red["resp"] = ErrorRed("No se pudo conectar a e.com")
    assert tools.analizar_http(PID, "https://e.com") == "Error: No se pudo conectar a e.com"
    assert any("/casos/" in k for k in fake_store.keys)  # el caso TLS quedo registrado


def test_chequear_rutas_spa_sin_hallazgos_y_con_pausa(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    red["rutas"]["/.well-known/security.txt"] = Respuesta(
        "u", 200, {"content-type": "text/plain"}, [], b"Contact: x", None
    )
    r = tools.chequear_rutas(PID, "https://e.com")
    assert "0 hallazgos" in r
    assert red["sleeps"] == [PAUSA_S] * len(RUTAS_SENSIBLES)  # entre rutas + ruta de error


def test_chequear_rutas_git_expuesto(fake_store: FakeStore, red: dict[str, Any]) -> None:
    red["rutas"]["/.git/HEAD"] = Respuesta(
        "u", 200, {"content-type": "text/plain"}, [], b"ref: refs/heads/main", None
    )
    assert "alta=1" in tools.chequear_rutas(PID, "https://e.com")


def test_agente_seguridad_yaml_y_carga() -> None:
    from app.loader import load_subagents

    cfg = yaml.safe_load((AGENT_DIR / "agent.yaml").read_text())
    for ref in cfg["tools"]:
        assert callable(getattr(tools, ref.split(":")[1]))
    assert cfg["require_approval"] == ["pedir_credencial", "pedir_aprobacion"]
    assert "seguridad" in [a["name"] for a in load_subagents()]
    assert "qa" not in [a["name"] for a in load_subagents()]


def _casos(store: FakeStore) -> list[dict[str, Any]]:
    return [json.loads(store.get(k)) for k in store.keys if "/casos/" in k]


def test_analizar_http_casos_llevan_control_y_detecta_login(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    html = b'<form method="post" action="/login"><input type="password" name="p"></form>'
    red["resp"] = Respuesta("https://e.com/", 200, {"content-type": "text/html"}, [], html, None)
    r = tools.analizar_http(PID, "https://e.com")
    assert r.endswith("detectado: formularios, login")
    controles = {c["control"] for c in _casos(fake_store)}
    assert {"CONF-TLS", "CONF-HTTPS", "CONF-CABECERAS", "SESS-COOKIES", "CONF-CORS"} <= controles
    assert {"SESS-CSRF", "ATHN-CANAL", "CLNT-SRI"} <= controles
    hallazgos = [json.loads(fake_store.get(k)) for k in fake_store.keys if "/hallazgos/" in k]
    assert all(h["control"] for h in hallazgos)
    assert {"Origin": "https://auditoria-seguridad.invalid"} in red["extra"]


def test_analizar_http_sin_redireccion_y_cors_reflejado(
    fake_store: FakeStore, red: dict[str, Any]
) -> None:
    red["resp"] = _resp("https://e.com/")
    red["rutas"]["http"] = Respuesta("http://e.com/", 200, {}, [], b"", None)
    red["rutas"]["cors"] = _resp(
        "https://e.com/",
        {
            "access-control-allow-origin": "https://auditoria-seguridad.invalid",
            "access-control-allow-credentials": "true",
        },
    )
    tools.analizar_http(PID, "https://e.com")
    titulos = {
        json.loads(fake_store.get(k))["titulo"] for k in fake_store.keys if "/hallazgos/" in k
    }
    assert {"HTTP no redirige a HTTPS", "CORS refleja cualquier origen con credenciales"} <= titulos


def test_chequear_rutas_error_con_traza(fake_store: FakeStore, red: dict[str, Any]) -> None:
    red["rutas"]["error"] = Respuesta(
        "u", 500, {"content-type": "text/html"}, [], b"Traceback (most recent call last):", None
    )
    assert "media=1" in tools.chequear_rutas(PID, "https://e.com")
    assert any(c["control"] == "CONF-ERRORES" for c in _casos(fake_store))


def test_planificar_y_finalizar_con_cobertura(fake_store: FakeStore, red: dict[str, Any]) -> None:
    plan = tools.planificar(PID, ["login"])
    assert "ATHZ-IDOR [activo]" in plan and "CONF-TLS [pasivo]" in plan
    red["resp"] = _resp("https://e.com/")
    tools.analizar_http(PID, "https://e.com")
    md = fake_store.get(tools.finalizar_prueba(PID, "https://e.com"))
    assert "Características: login." in md and "## Cobertura" in md
    assert "desactivada en este proyecto" in md and "**Cómo corregir:**" in md


def test_planificar_rechaza_caracteristica_desconocida(fake_store: FakeStore) -> None:
    assert tools.planificar(PID, ["magia"]).startswith("Error: Características desconocidas")
    assert not fake_store.keys


def test_registrar_con_control(fake_store: FakeStore, fake_mcp: FakeCall) -> None:
    assert tools.registrar_caso(PID, "t", ["a"], "paso", control="NO-EXISTE").startswith("Error:")
    tools.registrar_caso(PID, "Login", ["a"], "paso", control="ATHN-CANAL")
    tools.registrar_hallazgo(PID, "t", "baja", ["a"], "e", "r", "u", control="CONF-MIXTO")
    assert _casos(fake_store)[0]["control"] == "ATHN-CANAL"
    assert json.loads(fake_store.get(f"aspm/{PID}/hallazgos/1.json"))["control"] == "CONF-MIXTO"


# --- Fase 2: pruebas activas ---


@pytest.fixture
def modo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    from domain.aspm_core import config

    monkeypatch.setattr(config, "ARCHIVO_MODO", tmp_path / "modo.json")
    return config


def test_pruebas_activas_desactivadas_no_tocan_red(
    fake_store: FakeStore, modo: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    modo.escribir_modo_activo(False)

    def no_red(*a: Any, **k: Any) -> Any:
        raise AssertionError("no debe tocar la red con el gate apagado")

    monkeypatch.setattr(tools, "obtener", no_red)
    monkeypatch.setenv("ASPM_HOSTS_PERMITIDOS", "e.com")
    r = tools.probar_validacion_entrada(PID, "https://e.com/b")
    assert r == "Pruebas activas desactivadas para este proyecto"
    assert not fake_store.keys


def test_pruebas_activas_xss_reflejado(
    fake_store: FakeStore, modo: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    modo.escribir_modo_activo(True)
    monkeypatch.setenv("ASPM_HOSTS_PERMITIDOS", "e.com")
    from urllib.parse import unquote

    from domain.seguridad_core.activa import SONDA_REFLEJO

    def obtener(url: str, hosts: Any, *a: Any, **k: Any) -> Respuesta:
        crudo = unquote(url)
        cuerpo = f"eco {SONDA_REFLEJO}".encode() if SONDA_REFLEJO in crudo else b"nada"
        return Respuesta(url, 200, {"content-type": "text/html"}, [], cuerpo, None)

    monkeypatch.setattr(tools, "obtener", obtener)
    r = tools.probar_validacion_entrada(PID, "https://e.com/b", parametro="q")
    assert "alta=1" in r  # un hallazgo de severidad alta
    hs = [k for k in fake_store.keys if "/hallazgos/" in k]
    titulos = {json.loads(fake_store.get(k))["titulo"] for k in hs}
    assert any(x.startswith("Posible XSS reflejado") for x in titulos)
    controles = {c["control"] for c in _casos(fake_store)}
    assert {"INPV-XSS", "INPV-SQLI"} <= controles


def test_pedir_aprobacion() -> None:
    assert tools.pedir_aprobacion("probar XSS en /buscar") == "aprobado"
