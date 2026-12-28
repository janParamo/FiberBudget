"""Enlace de los cables de la red hecha a mano con su trazo en el KMZ (visor_rutas/redes/enlace_kmz.py)."""
from visor_rutas.redes import enlace_kmz

CFG = enlace_kmz.configuracion(None)


def test_a_cable_follows_the_kmz_line_between_its_ends():
    # KMZ: an L-shaped line; the hand trace is the straight diagonal between the two mufas
    r = enlace_kmz.trazo_cable((12.1000, -86.3000), (12.1010, -86.2990), [(12.1000, -86.3000), (12.1010, -86.2990)],
                               [[(12.1000, -86.3000), (12.1000, -86.2990), (12.1010, -86.2990)]], CFG)
    assert r["estado"] == "enlazado" and r["motivo"] is None
    assert 215 < r["longitud_m"] < 222
    assert r["puntos"][0] == (12.1000, -86.3000) and r["puntos"][-1] == (12.1010, -86.2990) and len(r["puntos"]) >= 3


def test_a_kmz_path_much_longer_than_the_hand_trace_is_to_review():
    # the only KMZ line between the two mufas goes 600 m away and back: about 12 times the 109 m hand trace
    rodeo = [(12.1000, -86.3000), (12.1054, -86.3000), (12.1054, -86.2990), (12.1000, -86.2990)]
    r = enlace_kmz.trazo_cable((12.1000, -86.3000), (12.1000, -86.2990), [(12.1000, -86.3000), (12.1000, -86.2990)], [rodeo], CFG)
    assert r["estado"] == "revisar" and "mide" in r["motivo"]
    assert r["longitud_m"] > 1000 and r["puntos"]


def test_an_end_far_from_any_kmz_line_has_no_trace():
    # the line passes 200 m north of both ends (more than the 60 m allowed)
    r = enlace_kmz.trazo_cable((12.1000, -86.3000), (12.1000, -86.2990), [(12.1000, -86.3000), (12.1000, -86.2990)],
                               [[(12.1018, -86.3010), (12.1018, -86.2980)]], CFG)
    assert r["estado"] == "sin_trazo" and r["puntos"] == [] and r["motivo"]


def test_the_rules_come_from_business_rules_with_defaults():
    cfg = enlace_kmz.configuracion({"ubicar_corte": {"radio_cliente_m": 25}})
    assert cfg["radio_cliente_m"] == 25 and cfg["coinciden_m"] == 30 and cfg["enlace_max_ratio"] == 1.6
    assert cfg["enlace_min_ratio"] == 0.8 and cfg["enlace_punta_m"] == 60 and cfg["margen_caja_m"] == 150


def test_the_length_of_a_polyline_is_in_metres():
    assert 108 < enlace_kmz.largo_m([(12.1, -86.3), (12.1, -86.299)]) < 110
    assert enlace_kmz.largo_m([(12.1, -86.3)]) == 0


# --------------------------------------------------------------------------- saved link (with the test network of test_redes_hilo_clientes)
import json  # noqa: E402

import pytest  # noqa: E402

from redes_base import base_redes, con_redes  # noqa: E402,F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: E402,F401  (fixture)
from visor_rutas.redes import lienzo, red, usuarios  # noqa: E402
from visor_rutas.redes.db import ConflictoVersion, ErrorRedes, SinPermiso  # noqa: E402


class KmzFalso:
    """Stands for the KMZ database: no points (each mufa keeps its own coordinate) and the given lines of red_lineas."""

    def __init__(self, lineas):
        self.lineas, self._filas = lineas, []

    def execute(self, sql, params=None):
        if "red_lineas" in sql:
            self._filas = [{"id": i + 1, "geo": json.dumps({"type": "LineString", "coordinates": [[lon, lat] for lat, lon in l]})}
                           for i, l in enumerate(self.lineas)]
        else:
            self._filas = []
        return self

    def fetchall(self):
        return self._filas

    def close(self):
        pass


# MF Uno 12.1000 -> MF Dos 12.1010 (Distribución) -> MF Otra 12.1020 (Otro), all at -86.3000; the KMZ only has the line of Distribución, a bit to the east
LINEA_DISTRIBUCION = [(12.1000, -86.3000), (12.1005, -86.29995), (12.1010, -86.3000)]


def _cable(con, nombre):
    return con.execute("SELECT * FROM redes.cables WHERE nombre = %s AND borrado_en IS NULL", (nombre,)).fetchone()


def test_linking_saves_each_cable_with_its_kmz_trace_and_counts_by_state(mundo):
    con, admin, p, ids = mundo
    r = enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    assert r["conteo"] == {"enlazado": 1, "sin_trazo": 1}
    d, o = _cable(con, "Distribución"), _cable(con, "Otro")
    trazos = enlace_kmz.trazos_de(con, [d["id"], o["id"]])
    assert list(trazos) == [d["id"]] and trazos[d["id"]]["estado"] == "enlazado" and len(trazos[d["id"]]["puntos"]) >= 3
    e = enlace_kmz.estado_enlace(con, admin, proyecto_id=p["id"])
    assert e["conteo"] == {"enlazado": 1, "sin_trazo": 1}
    assert [x["nombre"] for x in e["pendientes"]] == ["Otro"] and e["pendientes"][0]["a_mano"] and e["pendientes"][0]["kmz"] == []


def test_only_an_administrator_links(mundo):
    con, admin, p, ids = mundo
    editor = usuarios.guardar(con, admin, datos={"nombre": "Luis", "rol": "editor", "persona_visor": "luis"})["usuario"]
    with pytest.raises(SinPermiso):
        enlace_kmz.enlazar(con, editor, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))


def test_a_manual_correction_is_not_overwritten_by_a_new_link(mundo):
    con, admin, p, ids = mundo
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    d = _cable(con, "Distribución")
    v = enlace_kmz.estado_enlace(con, admin, proyecto_id=p["id"], todos=True)
    fila = next(x for x in v["pendientes"] if x["cable_id"] == d["id"])
    enlace_kmz.corregir_enlace(con, admin, cable_id=d["id"], accion="a_mano", version=fila["version"])
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    assert enlace_kmz.trazos_de(con, [d["id"]]) == {}                                          # «use the hand trace» stays
    assert con.execute("SELECT estado, usar_a_mano FROM redes.cable_trazos_kmz WHERE cable_id = %s", (d["id"],)).fetchone() == {"estado": "manual", "usar_a_mano": True}


def test_redrawing_a_cable_drops_its_link(mundo):
    con, admin, p, ids = mundo
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    d = _cable(con, "Distribución")
    vertices = [{"lat": 12.1000, "lon": -86.3000}, {"lat": 12.1005, "lon": -86.2990}, {"lat": 12.1010, "lon": -86.3000}]
    red.guardar(con, admin, proyecto_id=p["id"], cambios={"cables": [{"id": d["id"], "version": d["version"], "nombre": "Distribución", "hilos": 24,
                                                                       "origen_id": ids["a"], "destino_id": ids["b"], "vertices": vertices}]})
    assert enlace_kmz.trazos_de(con, [d["id"]]) == {}


def test_without_the_kmz_database_linking_says_so(mundo, monkeypatch):
    con, admin, p, ids = mundo
    monkeypatch.setattr(lienzo, "conexion_kmz", lambda: None)
    with pytest.raises(ErrorRedes, match="KMZ"):
        enlace_kmz.enlazar(con, admin, proyecto_id=p["id"])


def test_accept_and_use_hand_trace_need_the_current_version(mundo):
    con, admin, p, ids = mundo
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    o = _cable(con, "Otro")
    fila = enlace_kmz.estado_enlace(con, admin, proyecto_id=p["id"])["pendientes"][0]
    with pytest.raises(ConflictoVersion):
        enlace_kmz.corregir_enlace(con, admin, cable_id=o["id"], accion="a_mano", version=fila["version"] + 5)
    r = enlace_kmz.corregir_enlace(con, admin, cable_id=o["id"], accion="a_mano", version=fila["version"])
    assert r["enlace"]["estado"] == "manual" and r["enlace"]["version"] == fila["version"] + 1


def test_choosing_another_path_follows_the_clicked_kmz_lines(mundo):
    con, admin, p, ids = mundo
    oeste = [(12.1010, -86.3000), (12.1015, -86.3004), (12.1020, -86.3000)]
    este = [(12.1010, -86.3000), (12.1015, -86.2996), (12.1020, -86.3000)]
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([oeste, este]))
    o = _cable(con, "Otro")
    fila = enlace_kmz.estado_enlace(con, admin, proyecto_id=p["id"], todos=True)
    v = next(x for x in fila["pendientes"] if x["cable_id"] == o["id"])["version"]
    r = enlace_kmz.corregir_enlace(con, admin, cable_id=o["id"], accion="camino", puntos=[(12.1015, -86.2996)], version=v, kmz=KmzFalso([oeste, este]))
    puntos = enlace_kmz.trazos_de(con, [o["id"]])[o["id"]]["puntos"]
    assert r["enlace"]["estado"] == "manual" and any(abs(lon + 86.2996) < 0.00002 for _, lon in puntos)


def test_the_network_of_a_project_brings_the_kmz_trace_of_linked_cables(mundo, monkeypatch):
    con, admin, p, ids = mundo
    monkeypatch.setattr(lienzo, "conexion_kmz", lambda: None)                         # the schema does not ask the real KMZ database
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    d, o = _cable(con, "Distribución"), _cable(con, "Otro")
    en_red = {c["id"]: c for c in red.red(con, admin, proyecto_id=p["id"])["cables"]}
    assert en_red[d["id"]]["trazo_kmz"] == enlace_kmz.trazos_de(con, [d["id"]])[d["id"]]["puntos"]
    assert en_red[o["id"]]["trazo_kmz"] is None                                       # no trace: drawn by hand
    en_lienzo = {c["id"]: c for c in lienzo.lienzo(con, admin, proyecto_id=p["id"])["cables"]}
    assert en_lienzo[d["id"]]["trazo_kmz"] == en_red[d["id"]]["trazo_kmz"] and en_lienzo[o["id"]]["trazo_kmz"] is None
