"""Persistencia de los proyectos del agente `seguridad` en Postgres (tablas `qa_*` por
historia): proyectos, sus conversaciones y los resultados (hallazgos, casos, informe) de
cada una. Los archivos (capturas, evidencia, informe.md) siguen en Garage;
la conversacion en si la guarda el server de LangGraph.
"""

from __future__ import annotations

import os
from functools import cache
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS qa_proyecto (
    id BIGSERIAL PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE,
    url TEXT NOT NULL DEFAULT '',
    contexto TEXT NOT NULL DEFAULT '',
    pruebas_activas BOOLEAN NOT NULL DEFAULT false,
    creado TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- Migracion para bases creadas antes de la fase 2.
ALTER TABLE qa_proyecto ADD COLUMN IF NOT EXISTS pruebas_activas BOOLEAN NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS qa_conversacion (
    thread_id TEXT PRIMARY KEY,
    proyecto_id BIGINT NOT NULL REFERENCES qa_proyecto(id) ON DELETE CASCADE,
    titulo TEXT NOT NULL,
    creada TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS qa_evento (
    id BIGSERIAL PRIMARY KEY,
    thread_id TEXT NOT NULL,
    prueba_id TEXT NOT NULL,
    tipo TEXT NOT NULL,
    datos JSONB NOT NULL,
    creado TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS qa_evento_thread ON qa_evento (thread_id, id);
-- Tabla aparte: los SELECT p.* de qa_proyecto nunca arrastran la clave.
-- ponytail: clave en texto plano (cuentas QA de staging). Cifrar con una clave de .env
-- antes de guardar cuentas reales.
CREATE TABLE IF NOT EXISTS qa_acceso (
    proyecto_id BIGINT PRIMARY KEY REFERENCES qa_proyecto(id) ON DELETE CASCADE,
    usuario TEXT NOT NULL,
    clave TEXT NOT NULL
);
"""


def _conectar() -> psycopg.Connection[dict[str, Any]]:
    _crear_esquema()
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)


@cache
def _crear_esquema() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        conn.execute(_ESQUEMA)


def crear_proyecto(
    nombre: str, url: str = "", contexto: str = "", pruebas_activas: bool = False
) -> dict[str, Any]:
    with _conectar() as conn:
        fila = conn.execute(
            "INSERT INTO qa_proyecto (nombre, url, contexto, pruebas_activas)"
            " VALUES (%s, %s, %s, %s) RETURNING *",
            (nombre, url, contexto, pruebas_activas),
        ).fetchone()
    assert fila is not None
    return fila


def listar_proyectos() -> list[dict[str, Any]]:
    with _conectar() as conn:
        return conn.execute(
            """SELECT p.*, count(c.thread_id) AS conversaciones,
                      a.usuario IS NOT NULL AS acceso, coalesce(a.usuario, '') AS acceso_usuario
               FROM qa_proyecto p LEFT JOIN qa_conversacion c ON c.proyecto_id = p.id
               LEFT JOIN qa_acceso a ON a.proyecto_id = p.id
               GROUP BY p.id, a.usuario ORDER BY p.creado DESC"""
        ).fetchall()


def proyecto(proyecto_id: int) -> dict[str, Any] | None:
    with _conectar() as conn:
        p = conn.execute("SELECT * FROM qa_proyecto WHERE id = %s", (proyecto_id,)).fetchone()
        if p is None:
            return None
        a = conn.execute(
            "SELECT usuario FROM qa_acceso WHERE proyecto_id = %s", (proyecto_id,)
        ).fetchone()
        p["acceso"] = a is not None
        p["acceso_usuario"] = a["usuario"] if a else ""
        p["conversaciones"] = conn.execute(
            """SELECT c.*, count(e.id) FILTER (WHERE e.tipo = 'hallazgo') AS hallazgos
               FROM qa_conversacion c LEFT JOIN qa_evento e ON e.thread_id = c.thread_id
               WHERE c.proyecto_id = %s GROUP BY c.thread_id ORDER BY c.creada DESC""",
            (proyecto_id,),
        ).fetchall()
    return p


def editar_proyecto(
    proyecto_id: int, nombre: str, url: str, contexto: str, pruebas_activas: bool
) -> dict[str, Any] | None:
    with _conectar() as conn:
        return conn.execute(
            "UPDATE qa_proyecto SET nombre = %s, url = %s, contexto = %s, pruebas_activas = %s"
            " WHERE id = %s RETURNING *",
            (nombre, url, contexto, pruebas_activas, proyecto_id),
        ).fetchone()


def borrar_proyecto(proyecto_id: int) -> list[str] | None:
    """Borra el proyecto, sus conversaciones (cascade) y sus resultados.
    Devuelve los prueba_id cuyos archivos hay que borrar de Garage, o None si no existia."""
    with _conectar() as conn:
        filas = conn.execute(
            "DELETE FROM qa_evento WHERE thread_id IN"
            " (SELECT thread_id FROM qa_conversacion WHERE proyecto_id = %s)"
            " RETURNING prueba_id",
            (proyecto_id,),
        ).fetchall()
        if not conn.execute("DELETE FROM qa_proyecto WHERE id = %s", (proyecto_id,)).rowcount:
            return None
    return sorted({f["prueba_id"] for f in filas})


def guardar_acceso(proyecto_id: int, usuario: str, clave: str) -> None:
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO qa_acceso (proyecto_id, usuario, clave) VALUES (%s, %s, %s)"
            " ON CONFLICT (proyecto_id) DO UPDATE SET usuario = EXCLUDED.usuario,"
            " clave = EXCLUDED.clave",
            (proyecto_id, usuario, clave),
        )


def borrar_acceso(proyecto_id: int) -> None:
    with _conectar() as conn:
        conn.execute("DELETE FROM qa_acceso WHERE proyecto_id = %s", (proyecto_id,))


def acceso(proyecto_id: int) -> dict[str, Any] | None:
    """Usuario y clave del proyecto. Solo para escribir el archivo de e2e, nunca a la API."""
    with _conectar() as conn:
        return conn.execute(
            "SELECT usuario, clave FROM qa_acceso WHERE proyecto_id = %s", (proyecto_id,)
        ).fetchone()


def agregar_conversacion(proyecto_id: int, thread_id: str, titulo: str) -> None:
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO qa_conversacion (thread_id, proyecto_id, titulo) VALUES (%s, %s, %s)"
            " ON CONFLICT (thread_id) DO NOTHING",
            (thread_id, proyecto_id, titulo),
        )


def guardar_evento(thread_id: str, prueba_id: str, tipo: str, datos: dict[str, Any]) -> None:
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO qa_evento (thread_id, prueba_id, tipo, datos) VALUES (%s, %s, %s, %s)",
            (thread_id, prueba_id, tipo, Jsonb(datos)),
        )


def eventos(thread_id: str) -> list[dict[str, Any]]:
    """Mismo formato que el evento custom del stream: {qa_evento, prueba_id, datos}."""
    with _conectar() as conn:
        return conn.execute(
            "SELECT tipo AS qa_evento, prueba_id, datos FROM qa_evento"
            " WHERE thread_id = %s ORDER BY id",
            (thread_id,),
        ).fetchall()
