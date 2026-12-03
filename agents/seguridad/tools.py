"""Tools del agente `seguridad`. Pegamento: validan y formatean con domain/ y guardan en
Garage (infra/object_store). Nunca lanzan al LLM: devuelven "Error: ...".
Prefijo `aspm/` en Garage y eventos `caso`/`hallazgo`/`informe`: los consume la UI de proyectos.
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
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from domain.aspm_core.config import generar_config, pruebas_activas, usuario_acceso
from domain.aspm_core.evidencia import extraer_imagen, siguiente_numero
from domain.aspm_core.informe import Caso, Hallazgo
from domain.aspm_core.url import UrlRechazada, parsear_hosts, validar_url
from domain.seguridad_core import activa
from domain.seguridad_core.catalogo import control, plan, validar_caracteristicas
from domain.seguridad_core.chequeos import (
    ORIGEN_PRUEBA,
    RUTAS_SENSIBLES,
    chequear_banner,
    chequear_cabeceras,
    chequear_cookies,
    chequear_cors,
    chequear_errores,
    chequear_https,
    chequear_ruta,
    chequear_sin_https,
)
from domain.seguridad_core.html import analizar_html
from domain.seguridad_core.http import PAUSA_S, ErrorRed, Respuesta, obtener, obtener_siguiendo
from domain.seguridad_core.informe import informe_seguridad
from domain.seguridad_core.tls import evaluar_tls, leer_tls
from infra import aspm_db
from infra.mcp import get_mcp_tool
from infra.object_store import get_object_store

_ID = re.compile(r"^[0-9a-f]{12}$")
# aspm-cdp: socat hacia aspm-browser (el navegador no tiene ruta a aspm-server)
_CDP_HOST, _CDP_PUERTO = "aspm-cdp", 9223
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
    return os.environ.get("ASPM_BUCKET") or os.environ.get("S3_DEFAULT_BUCKET", "default")


def _validar_id(prueba_id: str) -> None:
    if not _ID.fullmatch(prueba_id):
        raise ValueError("prueba_id invalido (12 hex)")


def _emitir(aspm_evento: str, prueba_id: str, datos: dict[str, Any]) -> None:
    """Evento custom para el frontend, y fila en Postgres para que sobreviva a un refresh.
    Fuera de un run de langgraph no hace nada; un fallo de la base no rompe la tool."""
    try:
        from langgraph.config import get_config, get_stream_writer

        get_stream_writer()({"aspm_evento": aspm_evento, "prueba_id": prueba_id, "datos": datos})
        thread_id = get_config()["configurable"]["thread_id"]
    except Exception:  # noqa: S110 - fuera de un run no hay writer ni thread
        return
    try:
        aspm_db.guardar_evento(str(thread_id), prueba_id, aspm_evento, datos)
    except Exception:
        logging.getLogger(__name__).exception("no se pudo guardar el evento %s", aspm_evento)


def _poner(key: str, cuerpo: bytes) -> None:
    get_object_store().put_object(Bucket=_bucket(), Key=key, Body=cuerpo)


def _listar(prefijo: str) -> list[str]:
    r = get_object_store().list_objects_v2(Bucket=_bucket(), Prefix=prefijo)
    return sorted(o["Key"] for o in r.get("Contents", []))


def _leer_json(key: str) -> dict[str, Any]:
    cuerpo = get_object_store().get_object(Bucket=_bucket(), Key=key)["Body"].read()
    return json.loads(cuerpo)  # type: ignore[no-any-return]


def _siguiente(prueba_id: str, carpeta: str) -> int:
    return siguiente_numero(_listar(f"aspm/{prueba_id}/{carpeta}/"))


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
    hosts = parsear_hosts(os.environ.get("ASPM_HOSTS_PERMITIDOS", ""))
    try:
        validar_url(url, hosts)
    except UrlRechazada as e:
        return f"URL rechazada: {e}"
    base = Path(os.environ.get("ASPM_PRUEBAS_DIR", "/opt/e2e/pruebas"))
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
    prueba_id: str,
    titulo: str,
    pasos: list[str],
    resultado: str,
    hallazgo: str | None = None,
    control: str | None = None,
) -> str:
    """Registra un caso. resultado: "paso" o "fallo"; un fallo exige `hallazgo` (su titulo).
    control: id del plan de `planificar` que este caso verifica (p. ej. "ATHN-CANAL")."""
    _validar_id(prueba_id)
    _validar_control(control)
    caso = Caso(titulo, pasos, resultado, hallazgo, control)  # type: ignore[arg-type]
    datos = caso.__dict__
    with _lock:
        n = _siguiente(prueba_id, "casos")
        _poner(f"aspm/{prueba_id}/casos/{n}.json", json.dumps(datos).encode())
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
    control: str | None = None,
) -> str:
    """Registra un hallazgo con captura de la pantalla actual (dejar abierta esa pantalla).
    severidad: alta, media o baja. control: id del plan que incumple, si aplica."""
    _validar_id(prueba_id)
    _validar_control(control)
    img = _captura()  # fuera del lock: es lento
    with _lock:
        n = _siguiente(prueba_id, "hallazgos")
        base = f"aspm/{prueba_id}/hallazgos/{n}"
        h = Hallazgo(
            titulo,
            severidad,  # type: ignore[arg-type]
            pasos,
            esperado,
            real,
            url,
            f"{base}.png" if img else None,
            control,
        )
        if img:
            _poner(f"{base}.png", img[0])
        _poner(f"{base}.json", json.dumps(h.__dict__).encode())
    _emitir("hallazgo", prueba_id, h.__dict__)
    return f"Hallazgo {n} registrado" + ("" if img else " (sin captura)")


@_seguro
def finalizar_prueba(prueba_id: str, url: str) -> str:
    """Genera aspm/<prueba_id>/informe.md (resumen, cobertura del plan, hallazgos con
    remediacion y casos) y devuelve su key."""
    _validar_id(prueba_id)
    hallazgos = [
        Hallazgo(**_leer_json(k))
        for k in _listar(f"aspm/{prueba_id}/hallazgos/")
        if k.endswith(".json")
    ]
    casos = [Caso(**_leer_json(k)) for k in _listar(f"aspm/{prueba_id}/casos/")]
    key = f"aspm/{prueba_id}/informe.md"
    md = informe_seguridad(url, _caracteristicas(prueba_id), hallazgos, casos, pruebas_activas())
    _poner(key, md.encode())
    _emitir("informe", prueba_id, {"key": key, "markdown": md})
    return key


def _hosts() -> frozenset[str]:
    return parsear_hosts(os.environ.get("ASPM_HOSTS_PERMITIDOS", ""))


# (control, nombre, pasos, hallazgos; sin hallazgos = paso)
Chequeo = tuple[str, str, list[str], list[Hallazgo]]


def _validar_control(c: str | None) -> None:
    if c is not None and control(c) is None:
        raise ValueError(f"control desconocido: {c!r} (usa un id del plan de planificar)")


def _caracteristicas(prueba_id: str) -> set[str]:
    try:
        return set(_leer_json(f"aspm/{prueba_id}/plan.json")["caracteristicas"])
    except Exception:  # sin plan: controles base
        return set()


@_seguro
def planificar(prueba_id: str, caracteristicas: list[str]) -> str:
    """Arma el plan de auditoria (lista de controles OWASP) segun lo que tiene la app.
    caracteristicas: subconjunto de login, formularios, api, pagos, subida_archivos.
    Devuelve los controles: los "pasivo" se prueban; los "activo" quedan pendientes."""
    _validar_id(prueba_id)
    car = validar_caracteristicas(caracteristicas)
    _poner(f"aspm/{prueba_id}/plan.json", json.dumps({"caracteristicas": sorted(car)}).encode())
    return "\n".join(f"{c.id} [{c.modo}] {c.titulo}" for c in plan(car))


def _correr(prueba_id: str, chequeos: list[Chequeo]) -> str:
    """Registra un caso por chequeo y un hallazgo por cada Hallazgo (JSON + evento)."""
    eventos: list[tuple[str, dict[str, Any]]] = []
    with _lock:
        for ctrl, nombre, pasos, hallazgos in chequeos:
            for h in hallazgos:
                h = replace(h, control=ctrl)
                n = _siguiente(prueba_id, "hallazgos")
                _poner(f"aspm/{prueba_id}/hallazgos/{n}.json", json.dumps(h.__dict__).encode())
                eventos.append(("hallazgo", h.__dict__))
            fallo = hallazgos[0].titulo if hallazgos else None
            caso = Caso(nombre, pasos, "fallo" if fallo else "paso", fallo, ctrl)
            n = _siguiente(prueba_id, "casos")
            _poner(f"aspm/{prueba_id}/casos/{n}.json", json.dumps(caso.__dict__).encode())
            eventos.append(("caso", caso.__dict__))
    for tipo, datos in eventos:
        _emitir(tipo, prueba_id, datos)
    todos = [h for _, _, _, hs in chequeos for h in hs]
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
        "CONF-TLS",
        "TLS y certificado",
        [f"Conectar a {url} por TLS"],
        evaluar_tls(url, info, datetime.now(UTC)),
    )


def _https(url: str, hosts: frozenset[str]) -> Chequeo:
    """La version http:// del sitio debe redirigir a https (puerto 80 cerrado = paso)."""
    http = "http://" + url.split("://", 1)[1]
    try:
        r: Respuesta | None = obtener(http, hosts)
    except ErrorRed:
        r = None
    return ("CONF-HTTPS", "Redirección de HTTP a HTTPS", [f"GET {http}"], chequear_https(http, r))


@_seguro
def analizar_http(prueba_id: str, url: str) -> str:
    """Analiza pasivamente una URL: TLS, HTTPS, cabeceras, cookies, versiones, CORS y el HTML
    de la pagina (CSRF, login por HTTP, contenido mixto, SRI). Registra solos los casos y
    hallazgos, guarda las cabeceras y devuelve las caracteristicas detectadas."""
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
    pasos = [f"GET {r.url}"]
    if r.url.startswith("https://"):
        if not chequeos:
            chequeos.append(_tls(r.url))
        chequeos.append(_https(r.url, hosts))
    else:
        chequeos.append(("CONF-HTTPS", "Uso de HTTPS", pasos, chequear_sin_https(r.url)))
    chequeos += [
        ("CONF-CABECERAS", "Cabeceras de seguridad", pasos, chequear_cabeceras(r.url, r.cabeceras)),
        ("SESS-COOKIES", "Flags de cookies", pasos, chequear_cookies(r.url, r.set_cookies)),
        ("CONF-VERSIONES", "Versiones expuestas", pasos, chequear_banner(r.url, r.cabeceras)),
    ]
    try:
        time.sleep(PAUSA_S)
        rc = obtener(r.url, hosts, extra={"Origin": ORIGEN_PRUEBA})
        pasos_cors = [f"GET {r.url} con Origin: {ORIGEN_PRUEBA}"]
        chequeos.append(
            ("CONF-CORS", "Política CORS", pasos_cors, chequear_cors(r.url, rc.cabeceras))
        )
    except ErrorRed:
        pass  # sin respuesta: CORS queda "no probado" en la cobertura
    detectado: set[str] = set()
    if "html" in r.cabeceras.get("content-type", "html"):
        res, detectado = analizar_html(r.url, r.cuerpo)
        nombres = {c.id: c.titulo for c in plan({"login", "formularios"})}
        chequeos += [(cid, nombres[cid], pasos, hs) for cid, hs in res.items()]
    with _lock:
        n = len(_listar(f"aspm/{prueba_id}/evidencia/")) + 1
        _poner(f"aspm/{prueba_id}/evidencia/cabeceras-{n}.txt", _cabeceras_crudas(r).encode())
    resumen = _correr(prueba_id, chequeos)
    return f"{resumen}\ndetectado: {', '.join(sorted(detectado)) or 'nada'}"


@_seguro
def chequear_rutas(prueba_id: str, url: str) -> str:
    """GET de solo lectura a rutas sensibles conocidas (.git, .env, listados, security.txt) y
    a una ruta inexistente (detalle tecnico en errores). Registra solos casos y hallazgos."""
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
        chequeos.append(("CONF-RUTAS", f"Ruta {ruta}", [f"GET {destino}"], [h] if h else []))
    time.sleep(PAUSA_S)
    inexistente = urljoin(url, f"/{uuid.uuid4().hex[:12]}-no-existe")
    try:
        r = obtener(inexistente, hosts)
        pasos = [f"GET {inexistente}"]
        chequeos.append(
            ("CONF-ERRORES", "Página de error", pasos, chequear_errores(inexistente, r))
        )
    except ErrorRed:
        errores += 1
    return _correr(prueba_id, chequeos) + (f"; {errores} rutas sin respuesta" if errores else "")


# --- Fase 2: pruebas activas (solo si el proyecto las habilita; aprobacion por prueba) ---

_PARAMS_PRUEBA = ("q", "search", "buscar", "s", "query", "id", "nombre", "name")


def _gate() -> str | None:
    """None si se puede probar activamente; si no, el texto de error que ve el agente."""
    return None if pruebas_activas() else "Pruebas activas desactivadas para este proyecto"


def pedir_aprobacion(accion: str) -> str:
    """Pide aprobacion humana antes de una prueba activa (deepagents pausa antes de correrla).
    Llamar sola, en un mensaje sin otras tool calls, y esperar el resultado."""
    return "aprobado"


def _param(url: str, nombre: str, valor: str) -> str:
    sep = "&" if urlsplit(url).query else "?"
    return f"{url}{sep}{nombre}={quote(valor)}"


@_seguro
def probar_validacion_entrada(prueba_id: str, url: str, parametro: str | None = None) -> str:
    """Prueba activa (requiere aprobacion): envia un marcador inerte en un parametro GET y
    observa si la app lo refleja sin codificar (XSS) o devuelve un error de base de datos
    (SQLi). No envia formularios ni modifica datos. parametro: el nombre a sondear (si no,
    se prueban nombres comunes)."""
    _validar_id(prueba_id)
    if (m := _gate()) is not None:
        return m
    hosts = _hosts()
    validar_url(url, hosts)
    nombres = [parametro] if parametro else list(_PARAMS_PRUEBA)
    chequeos: list[Chequeo] = []
    for nombre in nombres:
        destino = _param(url, nombre, activa.SONDA_REFLEJO)
        try:
            r = obtener(destino, hosts)
        except ErrorRed:
            continue
        ct = r.cabeceras.get("content-type", "")
        hx = activa.evaluar_reflejo(r.url, nombre, r.cuerpo, ct)
        chequeos.append(("INPV-XSS", f"XSS reflejado en {nombre!r}", [f"GET {destino}"], hx))
        time.sleep(PAUSA_S)
        d2 = _param(url, nombre, activa.SONDA_SQL)
        try:
            r2 = obtener(d2, hosts)
        except ErrorRed:
            continue
        hs = activa.evaluar_error_sql(r2.url, nombre, r2.cuerpo)
        chequeos.append(("INPV-SQLI", f"Inyección SQL en {nombre!r}", [f"GET {d2}"], hs))
        time.sleep(PAUSA_S)
        if parametro is None and (hx or hs):
            break  # con un parametro vulnerable alcanza; no barrer el resto
    return _correr(prueba_id, chequeos) if chequeos else "No se pudo probar ningún parámetro"
