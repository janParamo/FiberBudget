"""Coordenadas de clientes en «Mis lugares» (redes/coordenadas_clientes_lugares.py): carpeta por ciudad, idempotente, automática al subir el KMZ."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_coordenadas_clientes import _arbol
from visor_rutas import coordenadas_clientes as cc, kmz_capas
from visor_rutas.redes import coordenadas_clientes_lugares as cl, usuarios
from visor_rutas.redes.api import METODOS


@pytest.fixture
def admin(con_redes, monkeypatch):
    arbol, capa = _arbol()
    monkeypatch.setattr(kmz_capas, "asegurar", lambda *a, **k: arbol)
    monkeypatch.setattr(cc, "cargar_capa", capa)
    return usuarios.identificar(con_redes, usuario_windows="jgutierrez")


def _marcas(con):
    return con.execute("SELECT c.nombre AS ciudad, e.nombre, e.propiedades, ST_Y(e.geom) AS lat FROM redes.lugares_elementos e "
                       "JOIN redes.lugares_carpetas c ON c.id = e.carpeta_id WHERE e.borrado_en IS NULL AND e.propiedades->>'origen' = 'coordenadas_clientes' "
                       "ORDER BY c.nombre, e.nombre").fetchall()


def test_crea_carpeta_por_ciudad(con_redes, admin):
    r = cl.sincronizar(con_redes, admin)
    filas = _marcas(con_redes)
    assert {f["ciudad"] for f in filas} == {"TIPITAPA", "MASAYA"} and len(filas) == r["resumen"]["puntos"] == 4
    raiz = con_redes.execute("SELECT nombre FROM redes.lugares_carpetas WHERE id = %s", (r["carpeta_id"],)).fetchone()
    assert raiz["nombre"] == "COORDENADA CLIENTES"


def test_repetir_no_duplica(con_redes, admin):
    cl.sincronizar(con_redes, admin)
    r = cl.sincronizar(con_redes, admin)
    assert len(_marcas(con_redes)) == 4 and r["reemplazados"] == 4


def test_solo_quien_sube(con_redes, admin):
    lector = usuarios.identificar(con_redes, persona_visor="ana")
    with pytest.raises(Exception):
        cl.sincronizar(con_redes, lector)
    assert METODOS["sincronizar_coordenadas_clientes"] is cl.sincronizar
