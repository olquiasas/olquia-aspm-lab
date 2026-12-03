"""Rutas propias montadas en el server de LangGraph (langgraph.json -> http.app):
proyectos del agente de seguridad, sus conversaciones, los resultados guardados y los archivos de
Garage (capturas, informe, tests). Las conversaciones en si las sirve LangGraph (/threads).
Sin auth: el server se publica solo en 127.0.0.1 (ver spec del agente de seguridad).
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
from typing import Any

import psycopg
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from domain.aspm_core import config as e2e_config
from infra import aspm_db
from infra.object_store import get_object_store


def _activas(cuerpo: dict[str, Any]) -> bool:
    return bool(cuerpo.get("pruebas_activas"))


# Solo artefactos de una prueba: aspm/<prueba_id>/<carpeta>/<archivo>, sin "..".
_KEY = re.compile(r"^aspm/[0-9a-f]{12}/[a-z]+/[A-Za-z0-9._-]+$|^aspm/[0-9a-f]{12}/informe\.md$")


def _json(datos: Any, status: int = 200) -> Response:
    cuerpo = json.dumps(datos, default=str, ensure_ascii=False)
    return Response(cuerpo, status, media_type="application/json")


def _texto(cuerpo: dict[str, Any], campo: str) -> str:
    v = cuerpo.get(campo, "")
    return v.strip() if isinstance(v, str) else ""


def proyectos(request: Request) -> Response:
    return _json(aspm_db.listar_proyectos())


async def crear_proyecto(request: Request) -> Response:
    cuerpo = await request.json()
    nombre = _texto(cuerpo, "nombre")
    if not nombre:
        return _json({"error": "El proyecto necesita un nombre"}, 400)
    try:
        p = await run_in_threadpool(
            aspm_db.crear_proyecto,
            nombre,
            _texto(cuerpo, "url"),
            _texto(cuerpo, "contexto"),
            _activas(cuerpo),
        )
    except psycopg.errors.UniqueViolation:
        return _json({"error": f"Ya existe un proyecto llamado {nombre!r}"}, 409)
    return _json(p, 201)


def proyecto(request: Request) -> Response:
    p = aspm_db.proyecto(request.path_params["id"])
    return _json(p) if p else _json({"error": "Proyecto no encontrado"}, 404)


async def editar_proyecto(request: Request) -> Response:
    cuerpo = await request.json()
    nombre = _texto(cuerpo, "nombre")
    if not nombre:
        return _json({"error": "El proyecto necesita un nombre"}, 400)
    try:
        p = await run_in_threadpool(
            aspm_db.editar_proyecto,
            request.path_params["id"],
            nombre,
            _texto(cuerpo, "url"),
            _texto(cuerpo, "contexto"),
            _activas(cuerpo),
        )
    except psycopg.errors.UniqueViolation:
        return _json({"error": f"Ya existe un proyecto llamado {nombre!r}"}, 409)
    return _json(p) if p else _json({"error": "Proyecto no encontrado"}, 404)


def _bucket() -> str:
    return os.environ.get("ASPM_BUCKET") or os.environ.get("S3_DEFAULT_BUCKET", "default")


def borrar_proyecto(request: Request) -> Response:
    """Los hilos de LangGraph los borra el frontend (DELETE /threads/{id})."""
    pruebas = aspm_db.borrar_proyecto(request.path_params["id"])
    if pruebas is None:
        return _json({"error": "Proyecto no encontrado"}, 404)
    s3 = get_object_store()
    for prueba_id in pruebas:
        paginas = s3.get_paginator("list_objects_v2").paginate(
            Bucket=_bucket(), Prefix=f"aspm/{prueba_id}/"
        )
        keys = [{"Key": o["Key"]} for pag in paginas for o in pag.get("Contents", [])]
        if keys:
            s3.delete_objects(Bucket=_bucket(), Delete={"Objects": keys})
    return _json({"ok": True})


async def agregar_conversacion(request: Request) -> Response:
    cuerpo = await request.json()
    thread_id, titulo = _texto(cuerpo, "thread_id"), _texto(cuerpo, "titulo")
    if not thread_id:
        return _json({"error": "Falta thread_id"}, 400)
    try:
        await run_in_threadpool(
            aspm_db.agregar_conversacion, request.path_params["id"], thread_id, titulo or "Prueba"
        )
    except psycopg.errors.ForeignKeyViolation:
        return _json({"error": "Proyecto no encontrado"}, 404)
    return _json({"ok": True}, 201)


async def guardar_acceso(request: Request) -> Response:
    """La clave entra aqui y sale solo al archivo de e2e: ninguna respuesta la devuelve."""
    cuerpo = await request.json()
    usuario, clave = _texto(cuerpo, "usuario"), cuerpo.get("clave")
    if not usuario or not isinstance(clave, str) or len(clave) < 6:
        return _json({"error": "Falta el usuario o la contraseña (mínimo 6 caracteres)"}, 400)
    try:
        await run_in_threadpool(aspm_db.guardar_acceso, request.path_params["id"], usuario, clave)
    except psycopg.errors.ForeignKeyViolation:
        return _json({"error": "Proyecto no encontrado"}, 404)
    await run_in_threadpool(e2e_config.escribir_acceso, usuario, clave)
    return _json({"ok": True})


def borrar_acceso(request: Request) -> Response:
    aspm_db.borrar_acceso(request.path_params["id"])
    e2e_config.borrar_acceso()
    return _json({"ok": True})


def activar(request: Request) -> Response:
    """Antes de cada mensaje: deja para el server la credencial y el flag de pruebas activas
    de este proyecto (o ninguna). ponytail: un archivo por server (una prueba a la vez)."""
    pid = request.path_params["id"]
    p = aspm_db.proyecto(pid)
    if p is None:
        return _json({"error": "Proyecto no encontrado"}, 404)
    a = aspm_db.acceso(pid)
    if a:
        e2e_config.escribir_acceso(a["usuario"], a["clave"])
    else:
        e2e_config.borrar_acceso()
    e2e_config.escribir_modo_activo(bool(p["pruebas_activas"]))
    return _json({"acceso": a is not None, "pruebas_activas": bool(p["pruebas_activas"])})


def eventos(request: Request) -> Response:
    return _json(aspm_db.eventos(request.path_params["thread_id"]))


def archivo(request: Request) -> Response:
    key = request.query_params.get("key", "")
    if not _KEY.fullmatch(key):
        return _json({"error": "key invalida"}, 400)
    try:
        cuerpo = get_object_store().get_object(Bucket=_bucket(), Key=key)["Body"].read()
    except Exception:
        return _json({"error": "No encontrado"}, 404)
    tipo = mimetypes.guess_type(key)[0] or "text/plain; charset=utf-8"
    return Response(cuerpo, media_type=tipo)


app = Starlette(
    routes=[
        Route("/aspm/proyectos", proyectos, methods=["GET"]),
        Route("/aspm/proyectos", crear_proyecto, methods=["POST"]),
        Route("/aspm/proyectos/{id:int}", proyecto, methods=["GET"]),
        Route("/aspm/proyectos/{id:int}", editar_proyecto, methods=["PATCH"]),
        Route("/aspm/proyectos/{id:int}", borrar_proyecto, methods=["DELETE"]),
        Route("/aspm/proyectos/{id:int}/conversaciones", agregar_conversacion, methods=["POST"]),
        Route("/aspm/proyectos/{id:int}/acceso", guardar_acceso, methods=["PUT"]),
        Route("/aspm/proyectos/{id:int}/acceso", borrar_acceso, methods=["DELETE"]),
        Route("/aspm/proyectos/{id:int}/activar", activar, methods=["POST"]),
        Route("/aspm/conversaciones/{thread_id}/eventos", eventos, methods=["GET"]),
        Route("/aspm/archivo", archivo, methods=["GET"]),
    ]
)
