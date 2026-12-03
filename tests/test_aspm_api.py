"""API de proyectos del agente de seguridad contra el Postgres de compose (se salta si no hay)."""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from starlette.testclient import TestClient

from app.api import _bucket, app
from domain.aspm_core import config as e2e_config
from infra import aspm_db
from infra.object_store import get_object_store


def _hay_db() -> bool:
    try:
        psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=2).close()
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _hay_db(), reason="sin Postgres (DATABASE_URL)")


@pytest.fixture
def nombre() -> Iterator[str]:
    n = f"test-{uuid.uuid4().hex[:8]}"
    yield n
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute("DELETE FROM aspm_evento WHERE thread_id LIKE %s", (f"{n}%",))
        conn.execute("DELETE FROM aspm_proyecto WHERE nombre = %s", (n,))


def test_proyecto_conversacion_y_eventos(nombre: str) -> None:
    c = TestClient(app)
    p = c.post("/aspm/proyectos", json={"nombre": nombre, "url": "https://e.com"}).json()
    assert c.post("/aspm/proyectos", json={"nombre": nombre}).status_code == 409

    thread = f"{nombre}-t1"
    r = c.post(f"/aspm/proyectos/{p['id']}/conversaciones", json={"thread_id": thread})
    assert r.status_code == 201
    aspm_db.guardar_evento(thread, "a" * 12, "hallazgo", {"titulo": "x"})

    detalle = c.get(f"/aspm/proyectos/{p['id']}").json()
    assert detalle["conversaciones"][0]["thread_id"] == thread
    assert detalle["conversaciones"][0]["hallazgos"] == 1
    assert c.get(f"/aspm/conversaciones/{thread}/eventos").json() == [
        {"aspm_evento": "hallazgo", "prueba_id": "a" * 12, "datos": {"titulo": "x"}}
    ]


def test_editar_y_borrar_proyecto(nombre: str) -> None:
    c = TestClient(app)
    p = c.post("/aspm/proyectos", json={"nombre": f"{nombre}-viejo"}).json()
    r = c.patch(f"/aspm/proyectos/{p['id']}", json={"nombre": nombre, "contexto": "solo lectura"})
    assert r.json()["nombre"] == nombre and r.json()["contexto"] == "solo lectura"
    assert c.patch(f"/aspm/proyectos/{p['id']}", json={"nombre": ""}).status_code == 400

    thread = f"{nombre}-t1"
    c.post(f"/aspm/proyectos/{p['id']}/conversaciones", json={"thread_id": thread})
    prueba = uuid.uuid4().hex[:12]
    aspm_db.guardar_evento(thread, prueba, "hallazgo", {"titulo": "x"})
    key = f"aspm/{prueba}/hallazgos/1.json"
    get_object_store().put_object(Bucket=_bucket(), Key=key, Body=b"{}")
    assert c.get("/aspm/archivo", params={"key": key}).status_code == 200
    assert c.delete(f"/aspm/proyectos/{p['id']}").status_code == 200
    assert c.get(f"/aspm/proyectos/{p['id']}").status_code == 404
    assert c.get(f"/aspm/conversaciones/{thread}/eventos").json() == []
    assert c.get("/aspm/archivo", params={"key": key}).status_code == 404
    assert c.delete(f"/aspm/proyectos/{p['id']}").status_code == 404


def test_archivo_rechaza_keys_fuera_de_una_prueba() -> None:
    c = TestClient(app)
    for key in ["../.env", "aspm/../x", "otra/cosa.png", "aspm/zz/hallazgos/1.png"]:
        assert c.get("/aspm/archivo", params={"key": key}).status_code == 400


def test_acceso_nunca_devuelve_la_clave(
    nombre: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archivo = tmp_path / "acceso.json"
    monkeypatch.setattr(e2e_config, "ARCHIVO_ACCESO", archivo)
    c = TestClient(app)
    p = c.post("/aspm/proyectos", json={"nombre": nombre}).json()
    base = f"/aspm/proyectos/{p['id']}"
    assert c.put(f"{base}/acceso", json={"usuario": "user", "clave": "corta"}).status_code == 400
    assert c.put(f"{base}/acceso", json={"usuario": "user", "clave": "secreto1"}).status_code == 200
    assert json.loads(archivo.read_text())["clave"] == "secreto1"

    respuestas = [c.get(base).text, c.get("/aspm/proyectos").text, c.post(f"{base}/activar").text]
    assert all("secreto1" not in r for r in respuestas)
    assert c.get(base).json()["acceso"] is True
    assert c.get(base).json()["acceso_usuario"] == "user"

    archivo.unlink()
    assert c.post(f"{base}/activar").json() == {"acceso": True, "pruebas_activas": False}
    assert archivo.exists()
    assert c.delete(f"{base}/acceso").status_code == 200
    assert not archivo.exists()
    assert c.post(f"{base}/activar").json() == {"acceso": False, "pruebas_activas": False}
    assert c.get(base).json()["acceso"] is False
