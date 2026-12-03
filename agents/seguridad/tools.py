"""Tools del agente `seguridad`. Pegamento: validan y formatean con domain/ y guardan en
Garage (infra/object_store). Nunca lanzan al LLM: devuelven "Error: ...".
Prefijo `qa/` en Garage y eventos `caso`/`hallazgo`/`informe`: los consume la UI de proyectos.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from domain.qa_core.config import generar_config, usuario_acceso
from domain.qa_core.evidencia import extraer_imagen, siguiente_numero
from domain.qa_core.informe import Caso, Hallazgo, informe_markdown
from domain.qa_core.url import UrlRechazada, parsear_hosts, validar_url
from domain.seguridad_core.chequeos import (
    RUTAS_SENSIBLES,
    chequear_banner,
    chequear_cabeceras,
    chequear_cookies,
    chequear_ruta,
)
from domain.seguridad_core.http import PAUSA_S, ErrorRed, Respuesta, obtener, obtener_siguiendo
from domain.seguridad_core.tls import evaluar_tls, leer_tls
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
    md = informe_markdown(url, hallazgos, casos, "Informe de seguridad")
    _poner(key, md.encode())
    _emitir("informe", prueba_id, {"key": key, "markdown": md})
    return key


def _hosts() -> frozenset[str]:
    return parsear_hosts(os.environ.get("QA_HOSTS_PERMITIDOS", ""))


Chequeo = tuple[str, list[str], list[Hallazgo]]  # (nombre, pasos, hallazgos; vacio = paso)


def _correr(prueba_id: str, chequeos: list[Chequeo]) -> str:
    """Registra un caso por chequeo y un hallazgo por cada Hallazgo (JSON + evento)."""
    eventos: list[tuple[str, dict[str, Any]]] = []
    with _lock:
        for nombre, pasos, hallazgos in chequeos:
            for h in hallazgos:
                n = _siguiente(prueba_id, "hallazgos")
                _poner(f"qa/{prueba_id}/hallazgos/{n}.json", json.dumps(h.__dict__).encode())
                eventos.append(("hallazgo", h.__dict__))
            fallo = hallazgos[0].titulo if hallazgos else None
            caso = Caso(nombre, pasos, "fallo" if fallo else "paso", fallo)
            n = _siguiente(prueba_id, "casos")
            _poner(f"qa/{prueba_id}/casos/{n}.json", json.dumps(caso.__dict__).encode())
            eventos.append(("caso", caso.__dict__))
    for tipo, datos in eventos:
        _emitir(tipo, prueba_id, datos)
    todos = [h for _, _, hs in chequeos for h in hs]
    sev = Counter(h.severidad for h in todos)
    return (
        f"{len(chequeos)} chequeos, {len(todos)} hallazgos "
        f"(alta={sev['alta']}, media={sev['media']}, baja={sev['baja']})"
    )


def _cabeceras_crudas(r: Respuesta) -> str:
    """Evidencia en texto: cabeceras tal cual, pero cookies solo con su nombre (sin valor)."""
    lineas = [f"GET {r.url}", f"status: {r.status}"]
    lineas += [f"{k}: {v}" for k, v in r.cabeceras.items()]
    lineas += [f"set-cookie: {c.split('=', 1)[0]}=<oculto>" for c in r.set_cookies]
    return "\n".join(lineas) + "\n"


def _tls(url: str) -> Chequeo:
    info = leer_tls(urlsplit(url).hostname or "")
    return (
        "TLS y certificado",
        [f"Conectar a {url} por TLS"],
        evaluar_tls(url, info, datetime.now(UTC)),
    )


@_seguro
def analizar_http(prueba_id: str, url: str) -> str:
    """Analiza pasivamente una URL: TLS/certificado, cabeceras de seguridad, cookies y
    versiones expuestas. Registra solos los casos y hallazgos y guarda las cabeceras."""
    _validar_id(prueba_id)
    hosts = _hosts()
    validar_url(url, hosts)
    chequeos: list[Chequeo] = [_tls(url)] if url.startswith("https://") else []
    try:
        r = obtener_siguiendo(url, hosts)
    except ErrorRed:
        if chequeos:  # lo ya visto (p. ej. certificado invalido) se conserva
            _correr(prueba_id, chequeos)
        raise
    if not chequeos and r.url.startswith("https://"):
        chequeos.append(_tls(r.url))
    pasos = [f"GET {r.url}"]
    chequeos += [
        ("Cabeceras de seguridad", pasos, chequear_cabeceras(r.url, r.cabeceras)),
        ("Flags de cookies", pasos, chequear_cookies(r.url, r.set_cookies)),
        ("Versiones expuestas en cabeceras", pasos, chequear_banner(r.url, r.cabeceras)),
    ]
    with _lock:
        n = len(_listar(f"qa/{prueba_id}/evidencia/")) + 1
        _poner(f"qa/{prueba_id}/evidencia/cabeceras-{n}.txt", _cabeceras_crudas(r).encode())
    return _correr(prueba_id, chequeos)


@_seguro
def chequear_rutas(prueba_id: str, url: str) -> str:
    """GET de solo lectura a rutas sensibles conocidas (.git, .env, listados, security.txt)
    del sitio de `url`. Registra solos los casos y hallazgos."""
    _validar_id(prueba_id)
    hosts = _hosts()
    validar_url(url, hosts)
    chequeos: list[Chequeo] = []
    errores = 0
    for i, ruta in enumerate(RUTAS_SENSIBLES):
        if i:
            time.sleep(PAUSA_S)
        destino = urljoin(url, ruta)
        try:
            r = obtener(destino, hosts)
        except ErrorRed:
            errores += 1
            continue
        h = chequear_ruta(url, ruta, r)
        chequeos.append((f"Ruta {ruta}", [f"GET {destino}"], [h] if h else []))
    return _correr(prueba_id, chequeos) + (f"; {errores} rutas sin respuesta" if errores else "")
