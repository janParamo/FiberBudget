"""Aplicar lo de Mis lugares a la red de IDEAY (redes/lugares_a_red.py): pasa al archivo del KMZ, en la carpeta elegida, y sale de Mis lugares."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_incorporar_kmz import _nombres, _nunca_el_presupuesto_real, mundo  # noqa: F401  (fixtures)
from visor_rutas.redes import actualizar_red as ar, db, importar_kmz, lugares, lugares_a_red as lr
from visor_rutas.redes.api import METODOS


def _punto(lon, lat):
    return {"type": "Point", "coordinates": [lon, lat]}


def _datos(con, admin):
    raiz = lugares.guardar_carpeta(con, admin, nombre="Mis cosas")["id"]
    sub = lugares.guardar_carpeta(con, admin, nombre="Nuevas", padre_id=raiz)["id"]
    lugares.guardar_lugar(con, admin, carpeta_id=raiz, tipo="marca", nombre="PUNTO A", geom=_punto(-86.5, 12.5))
    lugares.guardar_lugar(con, admin, carpeta_id=sub, tipo="ruta", nombre="RUTA B", geom={"type": "LineString", "coordinates": [[-86.5, 12.5], [-86.51, 12.51]]})
    return raiz


def _vivos(con):
    return [f["nombre"] for f in con.execute("SELECT nombre FROM redes.lugares_elementos WHERE borrado_en IS NULL ORDER BY nombre").fetchall()]


def test_el_presupuesto_se_pone_al_dia_al_terminar(mundo, monkeypatch):
    con, admin, editor, carpeta = mundo
    raiz = _datos(con, admin)
    llamadas = []
    monkeypatch.setattr(ar, "sincronizar", lambda c, a, **k: llamadas.append(k) or {"insertados": {"puntos": 1, "lineas": 1}})
    assert lr.aplicar(con, admin, destino="RED/MUFAS", carpeta_id=raiz)["presupuesto"] == {"ok": True, "puntos": 1, "lineas": 1} and llamadas == [{}]


def test_si_el_presupuesto_falla_la_red_queda_aplicada(mundo):
    con, admin, editor, carpeta = mundo           # (this base has no budget connection: the fixture forbids it)
    raiz = _datos(con, admin)
    r = lr.aplicar(con, admin, destino="RED/MUFAS", carpeta_id=raiz)
    assert r["presupuesto"]["ok"] is False and _vivos(con) == [] and "PUNTO A" in _nombres((carpeta / "RED.kmz").read_bytes(), "RED/MUFAS")


def test_una_carpeta_pasa_a_la_red_con_sus_subcarpetas(mundo):
    con, admin, editor, carpeta = mundo
    raiz = _datos(con, admin)
    assert "RED/MUFAS" in lr.destinos(con, admin)["destinos"]
    r = lr.aplicar(con, admin, destino="RED/MUFAS", carpeta_id=raiz)
    assert r["aplicados"] == 2 and _vivos(con) == []
    nuevo = (carpeta / "RED.kmz").read_bytes()
    assert "PUNTO A" in _nombres(nuevo, "RED/MUFAS") and _nombres(nuevo, "RED/MUFAS/Nuevas") == ["RUTA B"]
    assert list((carpeta / "anteriores").glob("*RED.kmz"))


def test_elementos_sueltos_y_solo_administradores(mundo):
    con, admin, editor, carpeta = mundo
    raiz = _datos(con, admin)
    ids = [e["id"] for e in lugares.arbol(con, admin)["elementos"] if e["nombre"] == "PUNTO A"]
    with pytest.raises(db.SinPermiso):
        lr.aplicar(con, editor, destino="RED/MUFAS", elemento_ids=ids)
    lr.aplicar(con, admin, destino="RED/MUFAS", elemento_ids=ids)
    assert _vivos(con) == ["RUTA B"] and "PUNTO A" in _nombres((carpeta / "RED.kmz").read_bytes(), "RED/MUFAS")
    with pytest.raises(db.DatosInvalidos):
        lr.aplicar(con, admin, destino="MUFAS", elemento_ids=ids)           # a destination of a single level is not a folder of the network
    assert METODOS["aplicar_lugares_a_red"] is lr.aplicar
