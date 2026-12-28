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


def test_each_cable_gets_its_kmz_path_at_the_moment(mundo):
    # nothing is saved (Jan, 2026-12-28): Distribución has a KMZ line, Otro does not
    con, admin, p, ids = mundo
    d, o = _cable(con, "Distribución"), _cable(con, "Otro")
    vivos = enlace_kmz.trazos_en_vivo(con, [d["id"], o["id"]], KmzFalso([LINEA_DISTRIBUCION]))
    assert vivos[d["id"]]["estado"] == "enlazado" and len(vivos[d["id"]]["puntos"]) >= 3
    assert vivos[d["id"]]["puntos"][0] == pytest.approx((12.1000, -86.3000))                      # from the cable's origin (MF Uno)
    assert vivos[o["id"]]["estado"] == "sin_trazo" and vivos[o["id"]]["a_mano"]


def test_without_the_kmz_database_every_cable_goes_by_hand(mundo):
    con, admin, p, ids = mundo
    d = _cable(con, "Distribución")
    assert enlace_kmz.trazos_en_vivo(con, [d["id"]], None)[d["id"]]["estado"] == "sin_trazo"


def test_a_long_cable_finds_its_kmz_path_far_from_the_straight_line(mundo):
    # a long cable drawn straight: the street can run a few hundred metres away from it, the KMZ lines are looked for further out
    con, admin, p, ids = mundo
    d = _cable(con, "Distribución")
    con.execute("UPDATE redes.cables SET geom = ST_GeomFromText('LINESTRING(-86.3000 12.1000, -86.3000 12.1100)', 4326) WHERE id = %s", (d["id"],))
    con.execute("UPDATE redes.elementos SET ubicacion = ST_SetSRID(ST_MakePoint(-86.3000, 12.1100), 4326) WHERE id = %s", (ids["b"],))
    calle = [[(12.1000, -86.3000), (12.1000, -86.2982)], [(12.1000, -86.2982), (12.1100, -86.2982)],      # the middle line runs 200 m to the east
             [(12.1100, -86.2982), (12.1100, -86.3000)]]
    vivos = enlace_kmz.trazos_en_vivo(con, [d["id"]], KmzFalsoEnCaja(calle))
    assert vivos[d["id"]]["estado"] == "enlazado", vivos[d["id"]]["motivo"]


class KmzFalsoEnCaja(KmzFalso):
    """Like KmzFalso, but red_lineas only answers the lines that touch the asked box (as the real query does)."""

    def execute(self, sql, params=None):
        super().execute(sql, params)
        if "red_lineas" in sql and params:
            o, s, e, n = params
            self._filas = [f for f, l in zip(self._filas, self.lineas) if any(o <= lon <= e and s <= lat <= n for lat, lon in l)]
        return self
