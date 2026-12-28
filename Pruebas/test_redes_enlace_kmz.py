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
