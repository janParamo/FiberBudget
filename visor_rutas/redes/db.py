"""Conexión a la base del módulo de redes (esquema `redes` en VISIO_DB_*) y errores para el usuario.

Conexión de lectura y escritura propia del módulo (la de red_fibra_pg es de solo lectura y no se
toca). autocommit=True: cada escritura va dentro de `with con.transaction():`.
"""
import os
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row


class ErrorRedes(Exception):
    """Mensaje claro para el usuario (se muestra tal cual en el visor)."""


class RedesNoDisponible(ErrorRedes):
    """Base de redes no configurada o sin conexión."""


class SinPermiso(ErrorRedes):
    """El usuario no tiene permiso para esa operación."""


class NoEncontrado(ErrorRedes):
    """El registro no existe (o fue borrado)."""


class ConflictoVersion(ErrorRedes):
    """Otro usuario guardó cambios antes (bloqueo optimista)."""

    def __init__(self, mensaje: str = "Otro usuario guardó cambios en este registro mientras usted lo editaba. "
                                      "Recargue para ver la versión actual."):
        super().__init__(mensaje)


class DatosInvalidos(ErrorRedes):
    """Campos no válidos: {campo: mensaje}."""

    def __init__(self, errores: dict[str, str]):
        super().__init__("Revise los datos marcados: " + "; ".join(f"{k}: {v}" for k, v in errores.items()))
        self.errores = errores


def parametros() -> dict[str, Any]:
    """VISIO_DB_* de la configuración (el mismo servidor y base que la red Visio)."""
    from config import get_settings
    s = get_settings()
    return {"host": s.visio_db_host, "port": s.visio_db_port, "dbname": s.visio_db_name,
            "user": s.visio_db_user, "password": s.visio_db_password}


def parametros_env(archivo: Path | None = None) -> dict[str, Any]:
    """VISIO_DB_* leídos directo del .env (pruebas: no dependen de get_settings())."""
    from dotenv import dotenv_values
    valores = {**dotenv_values(archivo or Path(__file__).resolve().parents[2] / ".env"), **{
        k: v for k, v in os.environ.items() if k.startswith("VISIO_DB_") and v}}
    return {"host": valores.get("VISIO_DB_HOST") or "localhost", "port": int(valores.get("VISIO_DB_PORT") or 5432),
            "dbname": valores.get("VISIO_DB_NAME") or "", "user": valores.get("VISIO_DB_USER") or "",
            "password": valores.get("VISIO_DB_PASSWORD") or ""}


def conectar(dbname: str | None = None, params: dict[str, Any] | None = None) -> psycopg.Connection:
    """Conexión con filas como dict, search_path=redes,public (PostGIS está en public)."""
    p = dict(params or parametros())
    if dbname:
        p["dbname"] = dbname
    if not p.get("dbname"):
        raise RedesNoDisponible("El módulo de redes necesita la base Presupuesto_visio (VISIO_DB_NAME vacío en el .env)")
    try:
        con = psycopg.connect(**p, connect_timeout=5, row_factory=dict_row,
                              options="-c statement_timeout=30000 -c search_path=redes,public")
    except psycopg.Error as exc:
        raise RedesNoDisponible(f"No se pudo conectar con la base de redes ({p['dbname']}): "
                                f"{str(exc).strip().splitlines()[0][:160]}") from None
    con.autocommit = True
    return con


# --------------------------------------------------------------------------- pool de conexiones (el servidor web: varios usuarios a la vez)
POOL_MIN_POR_DEFECTO = 2
POOL_MAX_POR_DEFECTO = 10
MARGEN_CONEXIONES = 10        # lo que se deja libre de max_connections para el visor Visio/KMZ, los respaldos, pgAdmin y el administrador


def _entero_env(nombre: str, defecto: int) -> int:
    try:
        return max(1, int(os.getenv(nombre, "").strip() or defecto))
    except ValueError:
        return defecto


def tamano_pool(max_conexiones_servidor: int | None = None, reservadas: int = 3) -> tuple[int, int]:
    """(mínimo, máximo) del pool: REDES_POOL_MIN / REDES_POOL_MAX del .env (2 y 10), sin pasar de lo que PostgreSQL permite
    (max_connections − reservadas del superusuario − MARGEN_CONEXIONES). Nunca menos de 1."""
    minimo = _entero_env("REDES_POOL_MIN", POOL_MIN_POR_DEFECTO)
    maximo = max(minimo, _entero_env("REDES_POOL_MAX", POOL_MAX_POR_DEFECTO))
    if max_conexiones_servidor:
        tope = max(1, max_conexiones_servidor - reservadas - MARGEN_CONEXIONES)
        if maximo > tope:
            import logging
            logging.getLogger(__name__).warning("Redes: REDES_POOL_MAX=%s exceeds what PostgreSQL allows (max_connections=%s); using %s", maximo, max_conexiones_servidor, tope)
            maximo = tope
        minimo = min(minimo, maximo)
    return minimo, maximo


def crear_pool(params: dict[str, Any] | None = None) -> Any:
    """ConnectionPool (psycopg_pool) con las mismas opciones que `conectar`: filas dict, autocommit, search_path y statement_timeout.
    RedesNoDisponible si no hay base o no se puede conectar."""
    from psycopg_pool import ConnectionPool
    p = dict(params or parametros())
    if not p.get("dbname"):
        raise RedesNoDisponible("El módulo de redes necesita la base Presupuesto_visio (VISIO_DB_NAME vacío en el .env)")
    try:
        with psycopg.connect(**p, connect_timeout=5) as sonda:           # how many connections the server allows
            maximo_servidor = int(sonda.execute("SHOW max_connections").fetchone()[0])
            reservadas = int(sonda.execute("SHOW superuser_reserved_connections").fetchone()[0])
    except psycopg.Error as exc:
        raise RedesNoDisponible(f"No se pudo conectar con la base de redes ({p['dbname']}): {str(exc).strip().splitlines()[0][:160]}") from None
    minimo, maximo = tamano_pool(maximo_servidor, reservadas)

    def _preparar(con: psycopg.Connection) -> None:
        con.autocommit = True

    pool = ConnectionPool(kwargs={**p, "connect_timeout": 5, "row_factory": dict_row, "options": "-c statement_timeout=30000 -c search_path=redes,public"},
                          min_size=minimo, max_size=maximo, configure=_preparar, timeout=15, name="redes", open=False)
    try:
        pool.open(wait=True, timeout=10)
    except Exception as exc:                                             # noqa: BLE001
        pool.close()
        raise RedesNoDisponible(f"No se pudo abrir el pool de conexiones ({p['dbname']}): {str(exc).strip().splitlines()[0][:160]}") from None
    return pool
