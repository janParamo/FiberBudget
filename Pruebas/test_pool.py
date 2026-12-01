"""Pool de conexiones del módulo de redes (varios usuarios a la vez) y su tamaño respecto a max_connections."""
import threading
import time

import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import db
from visor_rutas.redes.api import ServicioRedes


def test_the_pool_size_comes_from_the_env_and_never_passes_what_postgresql_allows(monkeypatch):
    assert db.tamano_pool() == (2, 10)
    monkeypatch.setenv("REDES_POOL_MIN", "3")
    monkeypatch.setenv("REDES_POOL_MAX", "20")
    assert db.tamano_pool() == (3, 20)
    assert db.tamano_pool(100) == (3, 20)
    assert db.tamano_pool(25, reservadas=3) == (3, 12)                  # 25 - 3 reserved - 10 of margin
    assert db.tamano_pool(14, reservadas=3) == (1, 1)                   # a tiny server: one connection, never zero
    monkeypatch.setenv("REDES_POOL_MAX", "no-es-un-numero")
    assert db.tamano_pool()[1] == 10


def test_calls_of_different_people_run_at_the_same_time_each_with_its_own_connection(base_redes, con_redes, monkeypatch):
    monkeypatch.setenv("REDES_POOL_MIN", "2")
    monkeypatch.setenv("REDES_POOL_MAX", "6")
    _, params = base_redes
    servicio = ServicioRedes(params=params)
    pids, errores = [], []

    def trabajo():
        try:
            pids.append(servicio.con_conexion(lambda con: con.execute("SELECT pg_backend_pid() AS pid, pg_sleep(0.6)").fetchone()["pid"]))
        except Exception as exc:                                            # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=trabajo) for _ in range(4)]
    inicio = time.monotonic()
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    duracion = time.monotonic() - inicio
    try:
        assert not errores and len(set(pids)) >= 2                          # more than one connection worked
        assert duracion < 4 * 0.6 - 0.3                                     # four calls of 0.6 s did not queue one behind another
        assert servicio.estado_pool()["pool_max"] == 6
    finally:
        servicio.cerrar()


def test_a_broken_connection_does_not_poison_the_pool(base_redes, con_redes):
    _, params = base_redes
    servicio = ServicioRedes(params=params)
    try:
        with pytest.raises(Exception):
            servicio.con_conexion(lambda con: con.execute("SELECT * FROM tabla_que_no_existe"))
        assert servicio.con_conexion(lambda con: con.execute("SELECT 1 AS uno").fetchone()["uno"]) == 1
    finally:
        servicio.cerrar()


def test_the_shared_service_is_one_for_the_whole_process():
    assert ServicioRedes.compartido() is ServicioRedes.compartido()
