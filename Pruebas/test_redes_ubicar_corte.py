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

    def __init__(self, lineas=(), puntos=(), descripciones=None):
        self.lineas, self.puntos, self._filas = list(lineas), list(puntos), []
        self.descripciones = descripciones or {}

    def execute(self, sql, params=None):
        if "red_lineas" in sql:
            self._filas = [{"id": i + 1, "nombre": n, "descripcion": self.descripciones.get(n), "geo": json.dumps({"type": "LineString", "coordinates": [[lon, lat] for lat, lon in l]})}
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


@pytest.fixture(autouse=True)
def _sin_teselas(monkeypatch):
    """No test here downloads satellite tiles: the picture is tested in test_mapa_corte.py."""
    import mapa_corte
    monkeypatch.setattr(mapa_corte, "generar", lambda *a, **k: None)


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


def test_each_cable_follows_the_kmz_lines_now_else_the_hand_one(red_corte):
    # Jan (2026-12-28): nothing is linked beforehand; the KMZ path of each cable is looked for at the moment of measuring
    con, admin, p, ids = red_corte
    kmz = KmzFalso([("FIBRA", [(12.1000, -86.2990), (12.1002, -86.2985), (12.1000, -86.2980)])])     # only Distribución has a KMZ line
    r = _recorrido(con, admin, kmz=kmz)
    assert [t["fuente"] for t in r["tramos"]] == ["kmz", "a_mano"]
    puntos = r["tramos"][0]["puntos"]
    assert puntos[0] == pytest.approx((12.1000, -86.2980)) and puntos[-1] == pytest.approx((12.1000, -86.2990))   # oriented from the client
    assert any(q == pytest.approx((12.1002, -86.2985)) for q in puntos)
    assert any("Alimentación" in a and "trazo a mano" in a for a in r["avisos"])


def test_a_kmz_path_much_longer_than_the_hand_trace_is_not_used_and_said(red_corte):
    con, admin, p, ids = red_corte
    rodeo = [(12.1000, -86.2990), (12.1020, -86.2990), (12.1020, -86.2980), (12.1000, -86.2980)]              # about 550 m for a 109 m cable
    r = _recorrido(con, admin, kmz=KmzFalso([("FIBRA", rodeo)]))
    assert r["tramos"][0]["fuente"] == "a_mano"
    assert any("Distribución" in a and "mide" in a for a in r["avisos"])


def test_the_house_is_the_saved_client_coordinate(red_corte):
    # the «COORDENADA CLIENTES» marks of Mis lugares (coordenadas_clientes_lugares): without a KMZ client line the drop goes straight from there
    con, admin, p, ids = red_corte
    from visor_rutas.redes import lugares
    carpeta = lugares.guardar_carpeta(con, admin, nombre="COORDENADA CLIENTES")["id"]
    con.execute("INSERT INTO redes.lugares_elementos (carpeta_id, tipo, nombre, geom, propiedades, creado_por) VALUES "
                "(%s, 'marca', 'C12345 Casa Pérez', ST_GeomFromText('POINT(-86.2975 12.1003)', 4326), %s, %s)",
                (carpeta, json.dumps({"origen": "coordenadas_clientes", "codigo": "C12345"}), admin["id"]))
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 5}], kmz=CERO)
    assert r["tramos"][0]["tipo"] == "acometida" and r["tramos"][0]["puntos"][0] == pytest.approx((12.1003, -86.2975))
    # with the KMZ client line, it is oriented so that it starts at the saved house
    linea = [(12.1003, -86.2975), (12.1000, -86.2980)]
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 5}], kmz=KmzFalso([("C12345 Casa Pérez", list(reversed(linea)))]))
    assert r["tramos"][0]["fuente"] == "kmz" and r["tramos"][0]["puntos"][0] == pytest.approx((12.1003, -86.2975))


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


# --------------------------------------------------------------------------- walking the metres (Task 4)
from visor_rutas.redes import lienzo  # noqa: E402
from visor_rutas.redes.db import DatosInvalidos  # noqa: E402

MF_SPL, MF_CLI, NODO = (12.1000, -86.2990), (12.1000, -86.2980), (12.1000, -86.3000)
CERO = KmzFalso()                                    # the KMZ database answers, with nothing near


def _lon_a_m(lon_a, lon_b):
    return abs(lon_a - lon_b) * 111320 * 0.97778        # metres along the parallel 12.1


def test_walking_a_polyline_tramo_by_tramo():
    r = ubicar_corte.caminar([[(12.1, -86.3), (12.1, -86.299)], [(12.1, -86.299), (12.1, -86.298)]], 150)
    assert r["indice_tramo"] == 1 and 40 < r["a_m"] < 42 and r["pasado_m"] == 0
    assert r["punto"][0] == pytest.approx(12.1) and _lon_a_m(r["punto"][1], -86.299) == pytest.approx(41.1, abs=1)


def test_from_the_client_the_point_is_that_many_metres_along_the_fibre(red_corte):
    con, admin, p, ids = red_corte
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 150}], kmz=CERO)
    pt = r["puntos"][0]
    assert pt["cable"] == "Alimentación" and pt["hilo"] == 1 and pt["desde_mufa"] == "MF Spl" and 39 < pt["a_m"] < 43
    assert r["corte"]["lat"] == pytest.approx(12.1) and 39 < _lon_a_m(r["corte"]["lon"], MF_SPL[1]) < 43
    assert len(r["corte"]["cuadros"]) == 1 and r["coinciden"] is None


def test_from_the_splitter_towards_the_node(red_corte):
    con, admin, p, ids = red_corte
    pt = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "splitter_nodo", "metros": 50}], kmz=CERO)["puntos"][0]
    assert pt["cable"] == "Alimentación" and pt["desde_mufa"] == "MF Spl" and 49 < pt["a_m"] < 51


def test_from_the_splitter_towards_the_client(red_corte):
    con, admin, p, ids = red_corte
    pt = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "splitter_cliente", "metros": 30}], kmz=CERO)["puntos"][0]
    assert pt["cable"] == "Distribución" and pt["desde_mufa"] == "MF Spl" and 29 < pt["a_m"] < 31


def test_from_the_node_crosses_the_splitter_towards_the_client(red_corte):
    con, admin, p, ids = red_corte
    pt = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "nodo", "metros": 150}], kmz=CERO)["puntos"][0]
    assert pt["cable"] == "Distribución" and pt["hilo"] == 3 and 39 < pt["a_m"] < 43


def test_a_trace_longer_than_the_path_warns_and_stays_at_the_end(red_corte):
    con, admin, p, ids = red_corte
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 500}], kmz=CERO)
    assert any("pasa del final del recorrido por" in a for a in r["avisos"])
    assert _lon_a_m(r["corte"]["lon"], NODO[1]) < 1


def test_two_traces_that_meet_give_one_box_at_the_midpoint(red_corte):
    con, admin, p, ids = red_corte
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 100}, {"desde": "nodo", "metros": 120}], kmz=CERO)
    assert r["coinciden"] is True and len(r["corte"]["cuadros"]) == 1
    a, b = r["puntos"][0], r["puntos"][1]
    assert r["corte"]["lon"] == pytest.approx((a["lon"] + b["lon"]) / 2)
    assert 215 < r["suma_vs_recorrido"]["recorrido_m"] < 220 and r["suma_vs_recorrido"]["suma_m"] == 220


def test_two_traces_that_do_not_meet_give_two_boxes_and_a_warning(red_corte):
    con, admin, p, ids = red_corte
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 40}, {"desde": "nodo", "metros": 60}], kmz=CERO)
    assert r["coinciden"] is False and len(r["corte"]["cuadros"]) == 2
    assert any("no coinciden por" in a for a in r["avisos"])


def test_an_invalid_pair_of_traces_is_refused(red_corte):
    con, admin, p, ids = red_corte
    with pytest.raises(DatosInvalidos):
        ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 10}, {"desde": "splitter_nodo", "metros": 10}], kmz=CERO)


def test_metres_accept_decimal_comma_and_refuse_zero():
    assert ubicar_corte.metraje("1234") == 1234 and ubicar_corte.metraje("1234,5") == 1234.5
    assert ubicar_corte.metraje("1.234,5") == 1234.5 and ubicar_corte.metraje("1,234.5") == 1234.5 and ubicar_corte.metraje(" 87 m ") == 87
    for malo in ("0", "-5", "", None, "abc"):
        with pytest.raises(DatosInvalidos):
            ubicar_corte.metraje(malo)


def test_several_places_return_the_options_until_one_is_chosen(red_corte):
    con, admin, p, ids = red_corte
    puerto = con.execute("SELECT id FROM redes.puertos WHERE splitter_id = %s AND lado = 'salida' AND numero = 5", (ids["splitter"],)).fetchone()["id"]
    con.execute("INSERT INTO redes.puerto_servicios (puerto_id, codigo_cliente, nombre) VALUES (%s, 'C12345', 'Casa Pérez (2)')", (puerto,))
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 10}], kmz=CERO)
    assert len(r["opciones"]) == 2 and "puntos" not in r
    elegido = next(o["id"] for o in r["opciones"] if o["tipo"] == "puerto")
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", ubicacion=elegido, trazas=[{"desde": "cliente", "metros": 10}], kmz=CERO)
    assert r["puntos"][0]["cable"] == "Alimentación"


def test_by_coordinate_the_drop_of_the_kmz_is_measured_first(red_corte):
    con, admin, p, ids = red_corte
    kmz = KmzFalso([("C12345 Casa Pérez", [(12.1000, -86.2980), (12.1000, -86.2975)])])          # 54 m of drop to the east of MF Cli
    r = ubicar_corte.ubicar(con, admin, coordenada="12.10001, -86.29751", trazas=[{"desde": "cliente", "metros": 60}], kmz=kmz)
    assert r["cliente"]["codigo"] == "C12345" and r["tramos"][0]["tipo"] == "acometida"
    pt = r["puntos"][0]
    assert pt["cable"] == "Distribución" and pt["desde_mufa"] == "MF Cli" and 4 < pt["a_m"] < 8          # «desde_mufa»: the end the walk came in by


def test_a_coordinate_with_no_client_near_says_who_is_nearest(red_corte):
    con, admin, p, ids = red_corte
    kmz = KmzFalso([("C12345 Casa Pérez", [(12.1000, -86.2980), (12.1000, -86.2975)])])
    with pytest.raises(DatosInvalidos, match="C12345"):
        ubicar_corte.ubicar(con, admin, coordenada="12.1010, -86.2975", trazas=[{"desde": "cliente", "metros": 60}], kmz=kmz)


def test_without_the_kmz_database_it_uses_saved_traces_and_says_so(red_corte, monkeypatch):
    con, admin, p, ids = red_corte
    monkeypatch.setattr(lienzo, "conexion_kmz", lambda: None)
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 150}])
    assert r["puntos"][0]["cable"] == "Alimentación" and any("sin la base del KMZ" in a for a in r["avisos"])


def test_each_calculation_is_written_to_the_audit_log(red_corte):
    con, admin, p, ids = red_corte
    ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 150}], kmz=CERO)
    f = con.execute("SELECT detalle FROM redes.auditoria WHERE accion = 'ubicar_corte' ORDER BY id DESC LIMIT 1").fetchone()
    assert f["detalle"]["cliente"] == "C12345" and f["detalle"]["trazas"] == [{"desde": "cliente", "metros": 150.0}]


# --------------------------------------------------------------------------- the picture (Task 5)
import mapa_corte  # noqa: E402


def test_the_result_carries_the_picture_as_a_data_url(red_corte, monkeypatch):
    con, admin, p, ids = red_corte
    pedido = {}

    def falso(**kw):
        pedido.update(kw)
        return b"\x89PNG-falso"
    monkeypatch.setattr(mapa_corte, "generar", falso)
    kmz = KmzFalso([("TRONCAL OTRA", [(12.1010, -86.3000), (12.1010, -86.2980)])], [{"nombre": "Poste 9", "categoria": "Poste", "lat": 12.1005, "lon": -86.2985}])
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 50}], kmz=kmz)
    assert r["imagen"].startswith("data:image/png;base64,")
    assert pedido["cuadros"][0]["texto"] == "Corte: " + r["corte"]["texto"]                     # the coordinate of the end of the measurement
    corte = (r["corte"]["lat"], r["corte"]["lon"])
    # down (red) from the client to the cut, still working (green) from the cut to the node
    assert pedido["sin_servicio"][0] == pytest.approx((12.1000, -86.2980)) and pedido["sin_servicio"][-1] == pytest.approx(corte)
    assert pedido["con_servicio"][0] == pytest.approx(corte) and pedido["con_servicio"][-1] == pytest.approx((12.1000, -86.3000))
    # the whole network of the frame, as it is: every KMZ line and every point
    assert [(12.1010, -86.3000), (12.1010, -86.2980)] in [[tuple(q) for q in l] for l in pedido["red"]]
    assert (12.1005, -86.2985) in pedido["puntos"]


def test_without_tiles_the_result_says_there_is_no_picture(red_corte, monkeypatch):
    con, admin, p, ids = red_corte
    monkeypatch.setattr(mapa_corte, "generar", lambda *a, **k: None)
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 150}], kmz=CERO)
    assert r["imagen"] is None and any("no se pudo bajar la imagen satelital" in a for a in r["avisos"])


def test_a_dot_before_groups_of_three_digits_is_thousands():
    # the technicians write 1.234 for one thousand two hundred thirty-four metres (Jan, 2026-12-28)
    assert ubicar_corte.metraje("1.234") == 1234 and ubicar_corte.metraje("12.500") == 12500 and ubicar_corte.metraje("1.234.567") == 1234567
    assert ubicar_corte.metraje("150.5") == 150.5 and ubicar_corte.metraje("87.25") == 87.25 and ubicar_corte.metraje("0.5") == 0.5


def test_the_result_brings_the_route_mufas_and_the_route_for_the_map(red_corte, monkeypatch):
    # Jan: the mufas the client's fibre goes through are shown (not as white dots, which are the poles), and the route is drawn on the visor map
    con, admin, p, ids = red_corte
    pedido = {}
    monkeypatch.setattr(mapa_corte, "generar", lambda **kw: pedido.update(kw) or b"\x89PNG")
    calles = [("FIBRA 1", [(12.1000, -86.2980), (12.1000, -86.2990)]), ("FIBRA 2", [(12.1000, -86.2990), (12.1000, -86.3000)])]
    puntos = [{"id": 1, "nombre": "MF Spl", "categoria": "Mufa", "lat": 12.10002, "lon": -86.29900},
              {"id": 2, "nombre": "Poste 3", "categoria": "Poste", "lat": 12.1001, "lon": -86.2985}]
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 50}], kmz=KmzFalso(calles, puntos))
    assert [m["nombre"] for m in r["mufas"]] == ["MF Cli", "MF Spl", "Nodo Jalapa"]
    assert (r["mufas"][1]["lat"], r["mufas"][1]["lon"]) == pytest.approx((12.10002, -86.29900))     # where the KMZ has it
    corte = (r["corte"]["lat"], r["corte"]["lon"])
    sin, con_ = r["ruta_mapa"]["sin_servicio"], r["ruta_mapa"]["con_servicio"]
    assert sin[0][0] == pytest.approx((12.1000, -86.2980)) and sin[-1][-1] == pytest.approx(corte)
    assert con_[0][0] == pytest.approx(corte) and con_[-1][-1] == pytest.approx((12.1000, -86.3000))
    # the picture: white dots only for the poles; the mufas of the route as pins with their name
    assert pedido["puntos"] == [(12.1001, -86.2985)]
    assert [m["nombre"] for m in pedido["mufas"]] == ["MF Cli", "MF Spl", "Nodo Jalapa"]


def test_the_result_brings_the_fusion_route_as_in_the_zone_schema(red_corte):
    # Jan: instead of the «Recorrido» list, the fusion route of the client, the same texts as «Ruta de fusión» of the mufa editor
    con, admin, p, ids = red_corte
    from visor_rutas.redes import ruta_hilos
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 50}], kmz=CERO)
    esperado = ruta_hilos.ruta_cliente(con, admin, mufa_id=ids["c"], hilo_id=ids["d3"])
    assert r["ruta_fusion"]["lineas"] == esperado["plan"]["lineas"] and r["ruta_fusion"]["fin"] == esperado["fin"]
    assert "MF Cli" in r["ruta_fusion"]["lineas"][0] and "acometida" in r["ruta_fusion"]["lineas"][0]


# --------------------------------------------------------------------------- saved cuts (Jan: to look at them again)
def test_each_located_cut_is_saved_and_can_be_opened_again(red_corte, monkeypatch):
    con, admin, p, ids = red_corte
    monkeypatch.setattr(mapa_corte, "generar", lambda **kw: b"\x89PNG-guardado")
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": "150"}], kmz=CERO)
    assert isinstance(r["corte_id"], int)
    lista = ubicar_corte.cortes_guardados(con, admin)["cortes"]
    assert [c["id"] for c in lista] == [r["corte_id"]]
    c = lista[0]
    assert c["codigo_cliente"] == "C12345" and c["coordenada"] == r["corte"]["texto"] and c["usuario"] == admin["nombre"]
    assert c["trazas"] == [{"desde": "cliente", "metros": 150.0}] and c["proyecto"] == "Jalapa" and c["creado_en"]
    otra = ubicar_corte.corte_guardado(con, admin, id=r["corte_id"])
    assert otra["corte"]["texto"] == r["corte"]["texto"] and otra["ruta_fusion"] == r["ruta_fusion"] and otra["imagen"] == r["imagen"]
    assert otra["guardado"]["id"] == r["corte_id"]


def test_the_saved_cuts_are_searched_by_client_and_newest_first(red_corte):
    con, admin, p, ids = red_corte
    a = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 50}], kmz=CERO)["corte_id"]
    b = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "nodo", "metros": 60}], kmz=CERO)["corte_id"]
    assert [c["id"] for c in ubicar_corte.cortes_guardados(con, admin)["cortes"]] == [b, a]
    assert [c["id"] for c in ubicar_corte.cortes_guardados(con, admin, texto="c123")["cortes"]] == [b, a]
    assert ubicar_corte.cortes_guardados(con, admin, texto="C99999")["cortes"] == []


def test_a_saved_cut_is_only_seen_by_who_sees_its_project(red_corte, monkeypatch):
    con, admin, p, ids = red_corte
    from visor_rutas.redes.db import NoEncontrado as NoHay
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=[{"desde": "cliente", "metros": 50}], kmz=CERO)
    con.execute("INSERT INTO redes.usuarios (nombre, rol, usuario_windows) VALUES ('ana', 'lector', 'ana')")
    ana = usuarios.identificar(con, usuario_windows="ana")
    original = proyectos.puede_ver
    monkeypatch.setattr(proyectos, "puede_ver", lambda con_, actor, pid: actor["id"] != ana["id"] and original(con_, actor, pid))
    assert ubicar_corte.cortes_guardados(con, ana)["cortes"] == []
    with pytest.raises(NoHay):
        ubicar_corte.corte_guardado(con, ana, id=r["corte_id"])


# --------------------------------------------------------------------------- the program picks the client's place on its own
TRAZA = [{"desde": "cliente", "metros": 10}]
ESTE_10M = 10 / 108.9 * 0.001                          # about 10 m of longitude at 12.1


def _otro_puerto(con, ids, nombre="Otro"):
    puerto = con.execute("SELECT id FROM redes.puertos WHERE splitter_id = %s AND lado = 'salida' AND numero = 5", (ids["splitter"],)).fetchone()["id"]
    con.execute("INSERT INTO redes.puerto_servicios (puerto_id, codigo_cliente, nombre) VALUES (%s, 'C12345', %s)", (puerto, nombre))


def _linea_cliente(nombre="C12345 Casa Pérez", lon_casa=-86.2980 + ESTE_10M):
    return (nombre, [(12.1000, lon_casa), (12.1000, -86.2980)])


def test_the_id_picks_the_place_without_asking(red_corte):
    con, admin, p, ids = red_corte
    _otro_puerto(con, ids)
    con.execute("UPDATE redes.hilo_servicios SET id_servicio = 'ID496240' WHERE hilo_id = %s", (ids["d3"],))
    r = ubicar_corte.ubicar(con, admin, codigo="id 496240", trazas=TRAZA, kmz=CERO)
    assert "puntos" in r, r
    assert r["cliente"]["eleccion"] == "Elegido por ID496240" and "Distribución H3" in r["cliente"]["lugar"]


def test_a_coordinate_near_one_mufa_picks_it(red_corte):
    con, admin, p, ids = red_corte
    _otro_puerto(con, ids)
    kmz = KmzFalso([_linea_cliente()])
    r = ubicar_corte.ubicar(con, admin, coordenada=f"12.1000, {-86.2980 + ESTE_10M:.7f}", trazas=TRAZA, kmz=kmz)
    assert "puntos" in r, r
    assert r["cliente"]["eleccion"].startswith("Elegido por la zona y la mufa más cercana: MF Cli a ")


def test_two_places_at_the_same_mufa_are_told_apart_by_the_kmz_name(red_corte):
    con, admin, p, ids = red_corte
    d4 = _hilo(con, admin, ids["c"], "Distribución", 4)["id"]
    con.execute("INSERT INTO redes.hilo_servicios (hilo_id, codigo_cliente, nombre) VALUES (%s, 'C12345', 'Otro')", (d4,))
    kmz = KmzFalso([_linea_cliente()])
    r = ubicar_corte.ubicar(con, admin, coordenada=f"12.1000, {-86.2980 + ESTE_10M:.7f}", trazas=TRAZA, kmz=kmz)
    assert "puntos" in r, r
    assert r["cliente"]["eleccion"].startswith("Elegido por el KMZ") and "Distribución H3" in r["cliente"]["lugar"]


def test_the_kmz_id_breaks_a_tie_at_the_same_mufa(red_corte):
    con, admin, p, ids = red_corte
    d4 = _hilo(con, admin, ids["c"], "Distribución", 4)["id"]
    con.execute("INSERT INTO redes.hilo_servicios (hilo_id, codigo_cliente, nombre, id_servicio) VALUES (%s, 'C12345', 'Casa Pérez', 'ID111111')", (d4,))
    con.execute("UPDATE redes.hilo_servicios SET id_servicio = 'ID222222' WHERE hilo_id = %s", (ids["d3"],))
    kmz = KmzFalso([_linea_cliente()], descripciones={"C12345 Casa Pérez": "CLIENTE ORO<br>ID 111111<br>x"})
    r = ubicar_corte.ubicar(con, admin, coordenada=f"12.1000, {-86.2980 + ESTE_10M:.7f}", trazas=TRAZA, kmz=kmz)
    assert r["cliente"]["eleccion"].startswith("Elegido por ID111111 y la mufa más cercana: MF Cli") and "Distribución H4" in r["cliente"]["lugar"]


def test_a_zone_far_from_the_coordinate_is_not_offered(red_corte):
    con, admin, p, ids = red_corte
    otro = proyectos.guardar(con, admin, datos={"nombre": "Lejos", "codigo": "LEJ"})["proyecto"]
    r2 = red.guardar(con, admin, proyecto_id=otro["id"], cambios={
        "elementos": [{"id": "m", "tipo": "mufa", "nombre": "MF Lejos", "lat": 13.0, "lon": -86.0},
                      {"id": "k", "tipo": "mufa", "nombre": "MF Lejos 2", "lat": 13.0, "lon": -86.001}],
        "cables": [{"id": "c", "nombre": "Lejano", "hilos": 12, "origen_id": "m", "destino_id": "k", "vertices": [_v(13.0, -86.0), _v(13.0, -86.001)]}]})
    h = _hilo(con, admin, r2["ids"]["m"], "Lejano", 1)["id"]
    con.execute("INSERT INTO redes.hilo_servicios (hilo_id, codigo_cliente, nombre) VALUES (%s, 'C12345', 'Casa Pérez')", (h,))
    kmz = KmzFalso([_linea_cliente()])
    r = ubicar_corte.ubicar(con, admin, coordenada=f"12.1000, {-86.2980 + ESTE_10M:.7f}", trazas=TRAZA, kmz=kmz)
    assert "puntos" in r, r
    assert "MF Cli" in r["cliente"]["lugar"]


def test_the_id_of_the_kmz_line_description_is_used():
    kmz = KmzFalso([_linea_cliente()], descripciones={"C12345 Casa Pérez": "CLIENTE ORO<br>FO 08H<br>ID496240<br>TELENIC G5"})
    r = ubicar_corte.cliente_por_coordenada(kmz, 12.1000, -86.2980 + ESTE_10M, 30)
    assert r["cliente"]["id_servicio"] == "ID496240"


def test_a_choice_from_the_options_says_so(red_corte):
    con, admin, p, ids = red_corte
    _otro_puerto(con, ids)
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", trazas=TRAZA, kmz=CERO)
    elegido = next(o["id"] for o in r["opciones"] if o["tipo"] == "puerto")
    r = ubicar_corte.ubicar(con, admin, codigo="C12345", ubicacion=elegido, trazas=TRAZA, kmz=CERO)
    assert r["cliente"]["eleccion"] == "Elegido por usted entre 2 lugares"


def test_the_drop_of_a_code_is_found_in_a_real_kmz_table(con_redes):
    # the fakes did not run the SQL: in PostgreSQL «\b» is not a word boundary, so no drop was ever found by its code (Jan: the drops stayed blue)
    con = con_redes
    con.execute("CREATE TEMP TABLE red_lineas (id serial PRIMARY KEY, nombre text, descripcion text, geom geometry)")
    con.execute("INSERT INTO red_lineas (nombre, descripcion, geom) VALUES "
                "('C34650 Silvia Constanza Palacios', 'CLIENTE ORO', ST_SetSRID(ST_GeomFromText('LINESTRING(-86.0990 11.9890, -86.0986 11.9888)'), 4326)),"
                "('C346501 Otro', NULL, ST_SetSRID(ST_GeomFromText('LINESTRING(-86.0986 11.9888, -86.0980 11.9880)'), 4326))")
    linea = ubicar_corte._linea_del_codigo(con, "C34650", (11.9888, -86.0986))
    assert linea is not None and linea["nombre"] == "Silvia Constanza Palacios"
    assert linea["casa"] == (11.989, -86.099)
