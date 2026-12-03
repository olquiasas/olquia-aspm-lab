"""Tools del agente `qa`. Pegamento: validan y formatean con domain/qa_core y
guardan en Garage (infra/object_store). Nunca lanzan al LLM: devuelven "Error: ...".
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from domain.qa_core.config import generar_config, slug_test, usuario_acceso
from domain.qa_core.evidencia import extraer_imagen, siguiente_numero
from domain.qa_core.informe import Caso, Hallazgo, informe_markdown
from domain.qa_core.url import UrlRechazada, parsear_hosts, validar_url
from infra import qa_db
from infra.mcp import get_mcp_tool
from infra.object_store import get_object_store

_ID = re.compile(r"^[0-9a-f]{12}$")
# qa-cdp: socat hacia qa-browser (el navegador no tiene ruta a qa-server)
_CDP_HOST, _CDP_PUERTO = "qa-cdp", 9223
# ponytail: lock de proceso unico para numerar+guardar; LangGraph corre tools en paralelo.
# Upgrade: keys con uuid ordenadas al leer.
_lock = threading.Lock()


def _seguro(f: Callable[..., str]) -> Callable[..., str]:
    @functools.wraps(f)
    def envuelta(*a: Any, **k: Any) -> str:
        try:
            return f(*a, **k)
        except (ValueError, UrlRechazada) as e:  # mensajes propios
            return f"Error: {e}"
        except Exception as e:
            # no filtrar endpoints, rutas ni bucket al LLM/UI
            return f"Error: {type(e).__name__}"

    return envuelta


def _bucket() -> str:
    return os.environ.get("QA_BUCKET") or os.environ.get("S3_DEFAULT_BUCKET", "default")


def _validar_id(prueba_id: str) -> None:
    if not _ID.fullmatch(prueba_id):
        raise ValueError("prueba_id invalido (12 hex)")


def _emitir(qa_evento: str, prueba_id: str, datos: dict[str, Any]) -> None:
    """Evento custom para el frontend, y fila en Postgres para que sobreviva a un refresh.
    Fuera de un run de langgraph no hace nada; un fallo de la base no rompe la tool."""
    try:
        from langgraph.config import get_config, get_stream_writer

        get_stream_writer()({"qa_evento": qa_evento, "prueba_id": prueba_id, "datos": datos})
        thread_id = get_config()["configurable"]["thread_id"]
    except Exception:  # noqa: S110 - fuera de un run no hay writer ni thread
        return
    try:
        qa_db.guardar_evento(str(thread_id), prueba_id, qa_evento, datos)
    except Exception:
        logging.getLogger(__name__).exception("no se pudo guardar el evento %s", qa_evento)


def _poner(key: str, cuerpo: bytes) -> None:
    get_object_store().put_object(Bucket=_bucket(), Key=key, Body=cuerpo)


def _listar(prefijo: str) -> list[str]:
    r = get_object_store().list_objects_v2(Bucket=_bucket(), Prefix=prefijo)
    return sorted(o["Key"] for o in r.get("Contents", []))


def _leer_json(key: str) -> dict[str, Any]:
    cuerpo = get_object_store().get_object(Bucket=_bucket(), Key=key)["Body"].read()
    return json.loads(cuerpo)  # type: ignore[no-any-return]


def _siguiente(prueba_id: str, carpeta: str) -> int:
    return siguiente_numero(_listar(f"qa/{prueba_id}/{carpeta}/"))


def _captura() -> tuple[bytes, str] | None:
    """Screenshot via la tool `call` de e2e; None si falla (el hallazgo se registra igual)."""
    try:
        contenido, _ = get_mcp_tool("e2e", "call").func(tool="screenshot")  # type: ignore[attr-defined]
        return extraer_imagen(contenido)
    except Exception:  # noqa: S110
        return None


@_seguro
def preparar_target(url: str) -> str:
    """Valida la URL y prepara el config de e2e. Devuelve prueba_id y ruta del config."""
    hosts = parsear_hosts(os.environ.get("QA_HOSTS_PERMITIDOS", ""))
    try:
        validar_url(url, hosts)
    except UrlRechazada as e:
        return f"URL rechazada: {e}"
    base = Path(os.environ.get("QA_PRUEBAS_DIR", "/opt/e2e/pruebas"))
    prueba_id = uuid.uuid4().hex[:12]
    # ponytail: el servidor `e2e mcp` usa siempre actual/ (open_session sin args), asi que
    # solo se prueba una URL a la vez. Upgrade: pasar el config por sesion cuando infra/mcp.py
    # resuelva el kwarg reservado `config` de LangChain.
    for d in (base / "actual", base / prueba_id):
        d.mkdir(parents=True, exist_ok=True)
        ruta = generar_config(url, d, _CDP_HOST, _CDP_PUERTO)
    return f"prueba_id={prueba_id}\nconfig={base / 'actual' / ruta.name}\n{_acceso()}"


def _acceso() -> str:
    usuario = usuario_acceso()
    if usuario is None:
        return "acceso: sin credencial (si hay login, llama pedir_credencial)"
    return f'acceso: usuario={usuario!r}; la contraseña con type_secret, nombre "app"'


def pedir_credencial(motivo: str) -> str:
    """Pedir al usuario la credencial de la app (deepagents pausa antes). El usuario la
    escribe en la consola y va directo al backend: aqui solo llega si quedo cargada."""
    return _acceso() if usuario_acceso() else "acceso: el usuario no cargo la credencial"


@_seguro
def registrar_caso(
    prueba_id: str, titulo: str, pasos: list[str], resultado: str, hallazgo: str | None = None
) -> str:
    """Registra un caso. resultado: "paso" o "fallo"; un fallo exige `hallazgo` (su titulo)."""
    _validar_id(prueba_id)
    caso = Caso(titulo, pasos, resultado, hallazgo)  # type: ignore[arg-type]
    datos = caso.__dict__
    with _lock:
        n = _siguiente(prueba_id, "casos")
        _poner(f"qa/{prueba_id}/casos/{n}.json", json.dumps(datos).encode())
    _emitir("caso", prueba_id, datos)
    return f"Caso {n} registrado"


@_seguro
def registrar_hallazgo(
    prueba_id: str,
    titulo: str,
    severidad: str,
    pasos: list[str],
    esperado: str,
    real: str,
    url: str,
) -> str:
    """Registra un bug con captura de la pantalla actual (dejar abierta la pantalla del bug).
    severidad: alta, media o baja."""
    _validar_id(prueba_id)
    img = _captura()  # fuera del lock: es lento
    with _lock:
        n = _siguiente(prueba_id, "hallazgos")
        base = f"qa/{prueba_id}/hallazgos/{n}"
        h = Hallazgo(
            titulo,
            severidad,  # type: ignore[arg-type]
            pasos,
            esperado,
            real,
            url,
            f"{base}.png" if img else None,
        )
        if img:
            _poner(f"{base}.png", img[0])
        _poner(f"{base}.json", json.dumps(h.__dict__).encode())
    _emitir("hallazgo", prueba_id, h.__dict__)
    return f"Hallazgo {n} registrado" + ("" if img else " (sin captura)")


@_seguro
def guardar_test(prueba_id: str, nombre: str, code: str) -> str:
    """Guarda un test .e2e.ts (solo se guarda, no se ejecuta). nombre: slug [a-z0-9-].
    code: el codigo TypeScript completo del test."""
    _validar_id(prueba_id)
    key = f"qa/{prueba_id}/tests/{slug_test(nombre)}.e2e.ts"
    _poner(key, code.encode())
    _emitir("test", prueba_id, {"nombre": nombre, "key": key, "codigo": code})
    return key


@_seguro
def finalizar_prueba(prueba_id: str, url: str) -> str:
    """Genera qa/<prueba_id>/informe.md con los casos y hallazgos registrados y devuelve su key."""
    _validar_id(prueba_id)
    hallazgos = [
        Hallazgo(**_leer_json(k))
        for k in _listar(f"qa/{prueba_id}/hallazgos/")
        if k.endswith(".json")
    ]
    casos = [Caso(**_leer_json(k)) for k in _listar(f"qa/{prueba_id}/casos/")]
    key = f"qa/{prueba_id}/informe.md"
    md = informe_markdown(url, hallazgos, casos)
    _poner(key, md.encode())
    _emitir("informe", prueba_id, {"key": key, "markdown": md})
    return key


# ponytail: el gating depende del prompt porque las acciones pasan por la tool generica
# `call` de e2e. Upgrade: un wrapper de `call` que intercepte `tap` sobre nodos tipo submit.
def pedir_aprobacion(accion: str) -> str:
    """Pedir aprobacion humana antes de una accion con efecto (deepagents pausa antes)."""
    return "aprobado"
