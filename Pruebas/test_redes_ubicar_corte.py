"""Ubicar un corte con la traza OTDR (visor_rutas/redes/ubicar_corte.py): el cliente, el recorrido de su fibra hasta el nodo y el metraje caminado sobre él."""
import json

import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import mufa, proyectos, red, ubicar_corte, usuarios


def _v(lat, lon):
    return {"lat": lat, "lon": lon}


def _hilo(con, admin, mufa_id, cable, numero):
    vista = mufa.leer(con, admin, mufa_id=mufa_id)
    return next(f for c in vista["cables"] if c["nombre"] == cable for f in c["fibras"] if f["numero"] == numero)


class KmzFalso:
    """Stands for the KMZ database: the given lines of red_lineas ([(nombre, [(lat, lon)])]) and the given points of red_puntos."""

    def __init__(self, lineas=(), puntos=()):
        self.lineas, self.puntos, self._filas = list(lineas), list(puntos), []

    def execute(self, sql, params=None):
        if "red_lineas" in sql:
            self._filas = [{"id": i + 1, "nombre": n, "geo": json.dumps({"type": "LineString", "coordinates": [[lon, lat] for lat, lon in l]})}
                           for i, (n, l) in enumerate(self.lineas)]
        elif "red_puntos" in sql:
            self._filas = [dict(p) for p in self.puntos]
        else:
            self._filas = []
        return self

    def fetchall(self):
        return self._filas

    def close(self):
        pass


@pytest.fixture
def red_corte(con_redes):
    """Nodo N (-86.3000) -(Alimentación)-> MF Spl (-86.2990) -(Distribución)-> MF Cli (-86.2980), all at 12.1000 (about 108.9 m apart).
    In MF Spl a 1x8 splitter: its input on Alimentación H1, its output 3 on Distribución H3. Client C12345 on Distribución H3 at MF Cli."""
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": "Jalapa", "codigo": "JAL"})["proyecto"]
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={
        "elementos": [{"id": "n", "tipo": "nodo", "nombre": "Nodo Jalapa", "lat": 12.1000, "lon": -86.3000},
                      {"id": "s", "tipo": "mufa", "nombre": "MF Spl", "lat": 12.1000, "lon": -86.2990},
                      {"id": "c", "tipo": "mufa", "nombre": "MF Cli", "lat": 12.1000, "lon": -86.2980}],
        "cables": [{"id": "a", "nombre": "Alimentación", "hilos": 12, "origen_id": "n", "destino_id": "s", "vertices": [_v(12.1000, -86.3000), _v(12.1000, -86.2990)]},
                   {"id": "d", "nombre": "Distribución", "hilos": 12, "origen_id": "s", "destino_id": "c", "vertices": [_v(12.1000, -86.2990), _v(12.1000, -86.2980)]}]})
    ids = r["ids"]
    a1, d3 = _hilo(con, admin, ids["s"], "Alimentación", 1), _hilo(con, admin, ids["s"], "Distribución", 3)
    sid = mufa.guardar(con, admin, mufa_id=ids["s"], cambios={"splitters": [{"id": "x", "nombre": "SPL 1/8", "salidas": 8}]})["ids"]["x"]
    mufa.guardar(con, admin, mufa_id=ids["s"], cambios={"conexiones": [{"id": "e", "a": {"hilo": a1["id"]}, "b": {"splitter": sid, "lado": "entrada"}},
                                                                       {"id": "f", "a": {"splitter": sid, "lado": "salida", "numero": 3}, "b": {"hilo": d3["id"]}}]})
    mufa.guardar(con, admin, mufa_id=ids["c"], cambios={"hilo_clientes": [{"hilo_id": d3["id"], "codigo_cliente": "C12345", "nombre": "Casa Pérez"}]})
    return con, admin, p, {**ids, "splitter": sid, "a1": a1["id"], "d3": d3["id"]}


def _recorrido(con, admin, codigo="C12345", **kw):
    ub = ubicar_corte.ubicaciones(con, admin, codigo)
    assert len(ub) == 1, ub
    return ubicar_corte.recorrido(con, admin, ub[0], **{"casa": None, "acometida": None, **kw})


def test_the_path_goes_from_the_client_through_its_splitter_to_the_node(red_corte):
    con, admin, p, ids = red_corte
    r = _recorrido(con, admin)
    assert [(t["cable"]["nombre"], t["hilo"]) for t in r["tramos"]] == [("Distribución", 3), ("Alimentación", 1)]
    assert [(t["desde"], t["hasta"]) for t in r["tramos"]] == [("MF Cli", "MF Spl"), ("MF Spl", "Nodo Jalapa")]
    assert r["splitter_indice"] == 1 and r["fin"] == "nodo" and r["avisos"] == []
    assert all(t["fuente"] == "a_mano" and 107.9 < t["longitud_m"] < 109.9 for t in r["tramos"])
    assert r["tramos"][0]["puntos"][0] == pytest.approx((12.1000, -86.2980))                    # oriented from the client towards the node
    assert r["splitters"] == [{"mufa": "MF Spl", "nombre": "SPL 1/8", "salida": 3, "despues_de_tramo": 1}]


def test_the_drop_is_the_client_line_of_the_kmz(red_corte):
    con, admin, p, ids = red_corte
    linea = [(12.1003, -86.2975), (12.1000, -86.2980)]
    r = _recorrido(con, admin, casa=(12.1003, -86.2975), acometida=linea)
    assert r["tramos"][0]["tipo"] == "acometida" and r["tramos"][0]["fuente"] == "kmz" and r["tramos"][0]["puntos"] == linea
    assert r["splitter_indice"] == 2 and r["tramos"][1]["cable"]["nombre"] == "Distribución"


def test_a_linked_cable_uses_its_kmz_trace_else_the_hand_one(red_corte):
    con, admin, p, ids = red_corte
    con.execute("INSERT INTO redes.cable_trazos_kmz (cable_id, geom, longitud_m, estado) VALUES (%s, ST_GeomFromText(%s, 4326), 120, 'enlazado')",
                (ids["d"], "LINESTRING(-86.2990 12.1000, -86.2985 12.1002, -86.2980 12.1000)"))
    r = _recorrido(con, admin)
    assert [t["fuente"] for t in r["tramos"]] == ["kmz", "a_mano"]
    assert r["tramos"][0]["puntos"] == [pytest.approx((12.1000, -86.2980)), pytest.approx((12.1002, -86.2985)), pytest.approx((12.1000, -86.2990))]


def test_a_client_in_two_places_returns_both_options(red_corte):
    con, admin, p, ids = red_corte
    puerto = con.execute("SELECT id FROM redes.puertos WHERE splitter_id = %s AND lado = 'salida' AND numero = 5", (ids["splitter"],)).fetchone()["id"]
    con.execute("INSERT INTO redes.puerto_servicios (puerto_id, codigo_cliente, nombre) VALUES (%s, 'C12345', 'Casa Pérez (2)')", (puerto,))
    ub = ubicar_corte.ubicaciones(con, admin, "c12345")
    assert sorted(u["tipo"] for u in ub) == ["hilo", "puerto"]
    assert any("salida 5" in u["texto"] for u in ub) and any("Distribución H3" in u["texto"] for u in ub)
    desde_puerto = ubicar_corte.recorrido(con, admin, next(u for u in ub if u["tipo"] == "puerto"), casa=None, acometida=None)
    assert [t["cable"]["nombre"] for t in desde_puerto["tramos"]] == ["Alimentación"] and desde_puerto["splitter_indice"] == 0


def test_a_tap_on_the_way_takes_the_path_that_reaches_the_node(red_corte):
    con, admin, p, ids = red_corte
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={
        "elementos": [{"id": "x", "tipo": "mufa", "nombre": "MF Ramal", "lat": 12.1010, "lon": -86.2990}],
        "cables": [{"id": "r", "nombre": "Ramal", "hilos": 12, "origen_id": ids["s"], "destino_id": "x", "vertices": [_v(12.1000, -86.2990), _v(12.1010, -86.2990)]}]})
    r1 = _hilo(con, admin, ids["s"], "Ramal", 1)
    mufa.guardar(con, admin, mufa_id=ids["s"], cambios={"conexiones": [{"id": "g", "a": {"hilo": ids["d3"]}, "b": {"hilo": r1["id"]}}]})
    rec = _recorrido(con, admin)
    assert [t["cable"]["nombre"] for t in rec["tramos"]] == ["Distribución", "Alimentación"] and rec["fin"] == "nodo"
    assert any("sangría" in a for a in rec["avisos"])


def test_a_coordinate_finds_the_nearest_client_line_within_30_m():
    kmz = KmzFalso([("C12345 Casa Pérez", [(12.1000, -86.2980), (12.1003, -86.2975)]), ("TRONCAL NORTE", [(12.1003, -86.2976), (12.1100, -86.2976)])])
    r = ubicar_corte.cliente_por_coordenada(kmz, 12.10031, -86.29752, 30)
    c = r["cliente"]
    assert c["codigo"] == "C12345" and c["nombre"] == "Casa Pérez" and c["casa"] == (12.1003, -86.2975) and c["distancia_m"] < 5
    assert c["acometida"] == [(12.1003, -86.2975), (12.1000, -86.2980)]                                   # from the house towards the network


def test_a_coordinate_farther_than_30_m_says_who_is_nearest():
    kmz = KmzFalso([("C12345 Casa Pérez", [(12.1000, -86.2980), (12.1003, -86.2975)])])
    r = ubicar_corte.cliente_por_coordenada(kmz, 12.1012, -86.2975, 30)
    assert r["cliente"] is None and r["mas_cercano"]["codigo"] == "C12345" and 95 < r["mas_cercano"]["distancia_m"] < 105


def test_a_client_without_fibre_in_the_scheme_says_so(red_corte):
    con, admin, p, ids = red_corte
    con.execute("INSERT INTO redes.mufa_clientes (mufa_id, codigo_cliente, nombre) VALUES (%s, 'C99999', 'Sin hilo')", (ids["c"],))
    assert ubicar_corte.ubicaciones(con, admin, "C99999") == []
    assert ubicar_corte.listado_sin_hilo(con, admin, "C99999") == "MF Cli"
    assert ubicar_corte.listado_sin_hilo(con, admin, "C00001") is None
