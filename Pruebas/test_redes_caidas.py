"""Caídas masivas (visor_rutas/redes/caidas.py): the list of down clients, each placed in the scheme, and where they converge."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import caidas, mufa, proyectos, red, usuarios
from visor_rutas.redes.db import DatosInvalidos


class KmzVacio:
    def execute(self, sql, params=None):
        return self

    def fetchall(self):
        return []

    def close(self):
        pass


VACIO = KmzVacio()


class KmzLineas:
    """The KMZ database with only the given lines of red_lineas: [(nombre, descripcion, [(lat, lon)])]."""

    def __init__(self, lineas):
        self.lineas, self._filas = lineas, []

    def execute(self, sql, params=None):
        import json
        self._filas = ([{"id": i + 1, "nombre": n, "descripcion": d, "geo": json.dumps({"type": "LineString", "coordinates": [[lon, lat] for lat, lon in l]})}
                        for i, (n, d, l) in enumerate(self.lineas)] if "red_lineas" in sql else [])
        return self

    def fetchall(self):
        return self._filas

    def close(self):
        pass


def _v(lat, lon):
    return {"lat": lat, "lon": lon}


def _hilo(con, admin, mufa_id, cable, numero):
    vista = mufa.leer(con, admin, mufa_id=mufa_id)
    return next(f for c in vista["cables"] if c["nombre"] == cable for f in c["fibras"] if f["numero"] == numero)


def _salida(con, splitter_id, numero):
    return con.execute("SELECT id FROM redes.puertos WHERE splitter_id = %s AND lado = 'salida' AND numero = %s", (splitter_id, numero)).fetchone()["id"]


@pytest.fixture
def zona(con_redes):
    """Nodo -F1 H1-> MF Prin (SPL principal: out 1 -> CA H1 -> MF A, out 2 -> CB H1 -> MF B); Nodo -F2 H1-> MF Otra (SPL Q).
    MF A: SPL A, C10001 on out 1, C10002 on out 2. MF B: SPL B, C10003 on out 1. MF Otra: SPL Q, C10004 on out 1 (ID250970)."""
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": "Managua", "codigo": "MGA"})["proyecto"]
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={
        "elementos": [{"id": "n", "tipo": "nodo", "nombre": "Nodo MGA", "lat": 12.1000, "lon": -86.3000},
                      {"id": "p", "tipo": "mufa", "nombre": "MF Prin", "lat": 12.1000, "lon": -86.2990},
                      {"id": "a", "tipo": "mufa", "nombre": "MF A", "lat": 12.1010, "lon": -86.2980},
                      {"id": "b", "tipo": "mufa", "nombre": "MF B", "lat": 12.0990, "lon": -86.2980},
                      {"id": "o", "tipo": "mufa", "nombre": "MF Otra", "lat": 12.1000, "lon": -86.3010}],
        "cables": [{"id": "f1", "nombre": "F1", "hilos": 12, "origen_id": "n", "destino_id": "p", "vertices": [_v(12.1, -86.3), _v(12.1, -86.299)]},
                   {"id": "ca", "nombre": "CA", "hilos": 12, "origen_id": "p", "destino_id": "a", "vertices": [_v(12.1, -86.299), _v(12.101, -86.298)]},
                   {"id": "cb", "nombre": "CB", "hilos": 12, "origen_id": "p", "destino_id": "b", "vertices": [_v(12.1, -86.299), _v(12.099, -86.298)]},
                   {"id": "f2", "nombre": "F2", "hilos": 12, "origen_id": "n", "destino_id": "o", "vertices": [_v(12.1, -86.3), _v(12.1, -86.301)]}]})
    ids = r["ids"]

    def splitter(mufa_id, nombre, entrada, salidas=()):
        sid = mufa.guardar(con, admin, mufa_id=mufa_id, cambios={"splitters": [{"id": "x", "nombre": nombre, "salidas": 8}]})["ids"]["x"]
        conexiones = [{"id": "e", "a": {"hilo": entrada}, "b": {"splitter": sid, "lado": "entrada"}}]
        conexiones += [{"id": f"s{n}", "a": {"splitter": sid, "lado": "salida", "numero": n}, "b": {"hilo": h}} for n, h in salidas]
        mufa.guardar(con, admin, mufa_id=mufa_id, cambios={"conexiones": conexiones})
        return sid

    principal = splitter(ids["p"], "SPL principal", _hilo(con, admin, ids["p"], "F1", 1)["id"],
                         [(1, _hilo(con, admin, ids["p"], "CA", 1)["id"]), (2, _hilo(con, admin, ids["p"], "CB", 1)["id"])])
    spl_a = splitter(ids["a"], "SPL A", _hilo(con, admin, ids["a"], "CA", 1)["id"])
    spl_b = splitter(ids["b"], "SPL B", _hilo(con, admin, ids["b"], "CB", 1)["id"])
    spl_q = splitter(ids["o"], "SPL Q", _hilo(con, admin, ids["o"], "F2", 1)["id"])
    for sid, n, codigo, nombre, id_servicio in ((spl_a, 1, "C10001", "Uno", None), (spl_a, 2, "C10002", "Dos", None),
                                                (spl_b, 1, "C10003", "Tres", None), (spl_q, 1, "C10004", "Cuatro", "ID250970")):
        con.execute("INSERT INTO redes.puerto_servicios (puerto_id, codigo_cliente, nombre, id_servicio) VALUES (%s, %s, %s, %s)",
                    (_salida(con, sid, n), codigo, nombre, id_servicio))
    return con, admin, p, {**ids, "principal": principal, "spl_a": spl_a, "spl_q": spl_q}


def _lista(*codigos):
    return "\n".join(f"| MGA-ENT-OLT-001 | 0/2/3 | {i} | {c} Cliente {i} |" for i, c in enumerate(codigos, 1))


def test_the_list_is_read_as_the_noc_sends_it():
    texto = """| MGA-ENT-OLT-001 | 0/2/3 | 34 | C30112 Cairo Orlando Casanova Sequeira - ID250970 |
| MGA-ENT-OLT-001 | 0/2/3 | 62 | C33969 Nelson Boudier Orozco |
| MGA-ENT-OLT-001 | 0/2/3 | 79 | C26360 Water Technologies de Honduras, S.A./ID394410 |

| MGA-ENT-OLT-001 | 0/2/1 | 79 | C36195 Aida Garcia Reyes/ID525130/ |
C24580 Tropigas de Nicaragua S.A. El Raizon ID002712"""
    filas = caidas.leer_lista(texto)
    assert [f["codigo"] for f in filas] == ["C30112", "C33969", "C26360", "C36195", "C24580"]
    assert [f["id_servicio"] for f in filas] == ["ID250970", None, "ID394410", "ID525130", "ID002712"]
    assert filas[0]["nombre"] == "Cairo Orlando Casanova Sequeira" and filas[2]["nombre"] == "Water Technologies de Honduras, S.A."
    assert (filas[0]["olt"], filas[0]["puerto"], filas[0]["onu"]) == ("MGA-ENT-OLT-001", "0/2/3", "34")
    assert filas[3]["puerto"] == "0/2/1" and filas[4]["olt"] is None


def test_the_list_can_come_in_any_order_with_code_name_and_id():
    # Jan: it will not always come in the NOC's format: what matters is the code, the name and the ID
    texto = """Código\tNombre\tID
C30112\tCairo Orlando Casanova Sequeira\tID250970
C25347, Dorys Anaeli Ordoez Prado, ID002840
C28357 Wilfredo Palma Cerrato ID331990
C33969 - Nelson Boudier Orozco
ID394410 Water Technologies de Honduras, S.A.
| C36056 | MARIA JOSE AYERDIS ZAMORA | ID506200 | 0/2/3 |
C24179 YASER HERNANDEZ; C25236 Clifford Jose Ramirez Barreto
C36195\tAida Garcia Reyes\t525130"""
    filas = caidas.leer_lista(texto)
    assert [(f["codigo"], f["id_servicio"], f["nombre"]) for f in filas] == [
        ("C30112", "ID250970", "Cairo Orlando Casanova Sequeira"),
        ("C25347", "ID002840", "Dorys Anaeli Ordoez Prado"),
        ("C28357", "ID331990", "Wilfredo Palma Cerrato"),
        ("C33969", None, "Nelson Boudier Orozco"),
        (None, "ID394410", "Water Technologies de Honduras, S.A."),
        ("C36056", "ID506200", "MARIA JOSE AYERDIS ZAMORA"),
        ("C24179", None, "YASER HERNANDEZ"),
        ("C25236", None, "Clifford Jose Ramirez Barreto"),
        ("C36195", "ID525130", "Aida Garcia Reyes")]                  # an ID column with the number alone
    assert filas[5]["puerto"] == "0/2/3" and filas[5]["olt"] is None


def test_two_clients_of_the_same_secondary_splitter_converge_there(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10002"), kmz=VACIO)
    assert len(r["sospechosos"]) == 1
    s = r["sospechosos"][0]
    assert (s["tipo"], s["mufa"], s["splitter"]) == ("splitter", "MF A", "SPL A")
    assert s["coordenada"] == "12.10100, -86.29800" and sorted(s["clientes"]) == ["C10001", "C10002"]
    assert r["resumen"] == "2 de 2 ubicados"


def test_clients_of_different_secondaries_converge_at_the_primary(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10003"), kmz=VACIO)
    assert [(s["mufa"], s["splitter"]) for s in r["sospechosos"]] == [("MF Prin", "SPL principal")]


def test_without_a_common_point_each_group_gets_its_suspect(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10003", "C10004"), kmz=VACIO)
    grupos = sorted((s["mufa"], s["splitter"], tuple(sorted(s["clientes"]))) for s in r["sospechosos"])
    assert grupos == [("MF Otra", "SPL Q", ("C10004",)), ("MF Prin", "SPL principal", ("C10001", "C10003"))]


def test_a_client_not_in_the_scheme_is_listed_apart(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10002", "C99999"), kmz=VACIO)
    assert r["resumen"] == "2 de 3 ubicados"
    assert [(n["codigo"], n["motivo"]) for n in r["no_ubicados"]] == [("C99999", "no está en el esquema de ninguna zona que usted vea")]


def test_an_unplaced_client_carries_its_saved_house_only_when_it_is_sure(zona):
    con, admin, p, ids = zona
    import json
    from visor_rutas.redes import lugares
    carpeta = lugares.guardar_carpeta(con, admin, nombre="COORDENADA CLIENTES")["id"]
    for codigo, lon, lat in (("C99998", -86.2975, 12.1003), ("C99997", -86.30, 12.10), ("C99997", -86.40, 12.20)):
        con.execute("INSERT INTO redes.lugares_elementos (carpeta_id, tipo, nombre, geom, propiedades, creado_por) VALUES "
                    "(%s, 'marca', %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326), %s, %s)",
                    (carpeta, codigo, lon, lat, json.dumps({"origen": "coordenadas_clientes", "codigo": codigo}), admin["id"]))
    r = caidas.analizar(con, admin, caidas.leer_lista("C99998 Uno\nC99997 Dos\nC99999 Tres"), VACIO)
    casas = {n["codigo"]: n.get("casa") for n in r["no_ubicados"]}
    assert casas["C99998"] == pytest.approx([12.1003, -86.2975])
    assert casas["C99997"] is None and casas["C99999"] is None          # two saved houses: not sure which; none saved: nothing


def test_a_repeated_client_counts_once(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10001", "C10002"), kmz=VACIO)
    assert r["resumen"] == "2 de 2 ubicados" and len(r["clientes"]) == 2


def test_the_id_places_the_client(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista="| X | 0/1/1 | 3 | ID250970 sin código |", kmz=VACIO)
    assert [c["codigo"] for c in r["clientes"]] == ["C10004"]


def test_an_empty_list_is_refused(zona):
    con, admin, p, ids = zona
    with pytest.raises(DatosInvalidos):
        caidas.triangular(con, admin, lista="  \n | nada | aquí |", kmz=VACIO)


def test_each_client_brings_its_place_and_its_red_path_for_the_map(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10003"), kmz=VACIO)
    c1 = next(c for c in r["clientes"] if c["codigo"] == "C10001")
    assert c1["lugar"] == "MF A · SPL A salida 1" and c1["sospecha"] == 0
    assert c1["casa"] == [12.101, -86.298]                               # no saved house: the client's mufa
    assert c1["ruta_mapa"]["sin_servicio"] and all(len(pieza) >= 2 for pieza in c1["ruta_mapa"]["sin_servicio"])


def test_a_triangulation_is_saved_and_opened_again(zona):
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10002"), kmz=VACIO)
    lista = caidas.caidas_guardadas(con, admin)["caidas"]
    assert lista[0]["id"] == r["caida_id"] and lista[0]["resumen"] == "2 de 2 ubicados" and lista[0]["sospechosos"] == ["MF A · SPL A"]
    otra = caidas.caida_guardada(con, admin, id=r["caida_id"])
    assert otra["sospechosos"][0]["mufa"] == "MF A" and "C10001" in otra["lista"]


CASA_1 = (12.1012, -86.2978)
CASA_2 = (12.1006, -86.2985)


def test_the_drops_of_the_down_clients_are_red_too(zona):
    # Jan: the clients' drops (house -> network) are also painted red on the map
    con, admin, p, ids = zona
    kmz = KmzLineas([("C10001 Uno", "CLIENTE ORO", [CASA_1, (12.1010, -86.2980)])])
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10003"), kmz=kmz)
    c1 = next(c for c in r["clientes"] if c["codigo"] == "C10001")
    assert c1["casa"] == list(CASA_1)
    assert any(list(CASA_1) in pieza for pieza in c1["ruta_mapa"]["sin_servicio"])


def test_with_several_drops_the_one_with_the_id_of_the_list_wins(zona):
    con, admin, p, ids = zona
    kmz = KmzLineas([("C10001 Uno", "CLIENTE ORO", [CASA_1, (12.1010, -86.2980)]),
                     ("C10001 Uno Sede 2", "CLIENTE RUBI<br>ID777777", [CASA_2, (12.1010, -86.2980)])])
    r = caidas.triangular(con, admin, lista="C10001 Uno Sede 2 ID777777\nC10003 Tres", kmz=kmz)
    c1 = next(c for c in r["clientes"] if c["codigo"] == "C10001")
    assert c1["casa"] == list(CASA_2)



def test_levels_red_when_two_converge_orange_alone(zona):
    # phase 1 with ICMP only: two or more converging on a splitter or fibre is a probable cut (red); one alone may be power or equipment (orange)
    con, admin, p, ids = zona
    r = caidas.triangular(con, admin, lista=_lista("C10001", "C10002", "C10004"), kmz=VACIO)
    niveles = sorted((s["texto"], s["nivel"]) for s in r["sospechosos"])
    assert niveles == [("MF A · SPL A", "rojo"), ("MF Otra · SPL Q", "naranja")]


def test_red_only_when_they_went_down_together(zona):
    # Jan: a cut takes them all down at once; two on the same splitter down 8 months apart are two separate problems (orange)
    con, admin, p, ids = zona
    filas = caidas.leer_lista("C10001 Uno\nC10002 Dos")
    juntos = [{**filas[0], "desde": "2026-12-29T10:00:00+00:00"}, {**filas[1], "desde": "2026-12-29T10:20:00+00:00"}]
    assert [s["nivel"] for s in caidas.analizar(con, admin, juntos, VACIO)["sospechosos"]] == ["rojo"]
    separados = [{**filas[0], "desde": "2025-03-10T18:15:00+00:00"}, {**filas[1], "desde": "2025-11-15T08:42:00+00:00"}]
    assert [s["nivel"] for s in caidas.analizar(con, admin, separados, VACIO)["sospechosos"]] == ["naranja"]


def test_a_site_name_picks_the_place_of_a_client_with_several(zona):
    # a client with several sites and no ID: the rest of its name («LEON») is matched with the names of its KMZ lines
    con, admin, p, ids = zona
    con.execute("INSERT INTO redes.puerto_servicios (puerto_id, codigo_cliente, nombre) VALUES (%s, 'C10001', 'Uno Leon')", (_salida(con, ids["spl_q"], 2),))
    kmz = KmzLineas([("C10001 Uno Chinandega", None, [(12.1013, -86.2977), (12.1010, -86.2980)]),
                     ("C10001 Uno Leon", None, [(12.1003, -86.3013), (12.1000, -86.3010)])])
    r = caidas.analizar(con, admin, caidas.leer_lista("C10001 Uno - LEON"), kmz)
    assert [c["lugar"] for c in r["clientes"]] == ["MF Otra · SPL Q salida 2"]
    r = caidas.analizar(con, admin, caidas.leer_lista("C10001 Uno Chinandega"), kmz)
    assert [c["lugar"] for c in r["clientes"]] == ["MF A · SPL A salida 1"]


def test_two_hosts_of_the_same_client_are_both_kept_by_their_key(zona):
    con, admin, p, ids = zona
    filas = [{**f, "clave": k} for f, k in zip(caidas.leer_lista("C10001 Uno\nC10002 Dos\nC10002 Dos"), ("h1", "h2", "h3"))]
    r = caidas.analizar(con, admin, filas, VACIO)
    assert sorted(c["clave"] for c in r["clientes"]) == ["h1", "h2", "h3"]
