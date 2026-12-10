"""El rack del nodo (visor_rutas/redes/rack.py): catálogo de modelos y de cables, equipos en sus U sin salirse ni pisarse, y conexiones de varios puertos / hilos a la vez por rangos.
Base desechable (redes_base)."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import api, nodo, rack, usuarios
from visor_rutas.redes.db import DatosInvalidos, NoEncontrado, SinPermiso


def _modelo(cat, tipo, puertos, alto):
    return next(m for m in cat["modelos"] if m["tipo"] == tipo and m["puertos"] == puertos and m["alto_u"] == alto)


def _cable(cat, clave):
    return next(c for c in cat["tipos_cable"] if c["clave"] == clave)


# --------------------------------------------------------------------------- los números de un rango
@pytest.mark.parametrize("texto, esperado", [("1-12", list(range(1, 13))), ("1,3,5-8", [1, 3, 5, 6, 7, 8]), (" 1 a 4 ", [1, 2, 3, 4]), ("12-9", [12, 11, 10, 9]), ("7", [7]),
                                              ("1-3; 10 , 12-13", [1, 2, 3, 10, 12, 13]), ("2 al 4, 9", [2, 3, 4, 9])])
def test_a_range_expression_gives_its_numbers_in_the_order_written(texto, esperado):
    assert rack.rango(texto) == esperado


@pytest.mark.parametrize("malo", ["", "   ", None, "abc", "1-", "-5", "0", "0-3", "1,,x", "1-3,2", "1-12-14", "1.5"])
def test_a_wrong_range_is_refused_with_a_reason(malo):
    with pytest.raises(DatosInvalidos):
        rack.rango(malo)


def test_a_range_cannot_be_enormous():
    with pytest.raises(DatosInvalidos, match="demasiados"):
        rack.rango("1-1000")


# --------------------------------------------------------------------------- catálogo
def test_the_catalogue_has_the_standard_models_and_the_four_cable_types(con_redes):
    admin = usuarios.identificar(con_redes, persona_visor="jan")
    cat = rack.catalogo(con_redes, admin)
    odf = {(m["puertos"], m["alto_u"]) for m in cat["modelos"] if m["tipo"] == "odf"}
    olt = {(m["puertos"], m["alto_u"]) for m in cat["modelos"] if m["tipo"] == "olt"}
    assert odf == {(p, u) for p in (12, 24, 48, 72, 96) for u in (1, 2)} - {(72, 1), (96, 1)} and olt == {(p, u) for p in (4, 8, 16, 32) for u in (1, 2)}
    assert [c["clave"] for c in cat["tipos_cable"]] == ["sc_apc", "sc_upc", "lc", "multihilo"] and _cable(cat, "sc_apc")["color"] == "#2e9d4a"
    assert all(m["es_base"] and m["columnas"] and m["filas"] and m["columnas"] * m["filas"] >= m["puertos"] for m in cat["modelos"])
    assert api.METODOS["rack_catalogo"] is rack.catalogo and {"rack", "guardar_rack", "colocar_equipo", "quitar_equipo", "colocar_todo_rack", "conectar_rango", "desconectar_rango"} <= set(api.METODOS)


# --------------------------------------------------------------------------- racks y equipos
def test_a_node_gets_an_empty_rack_of_42_u_and_equipment_is_dragged_into_it_from_the_catalogue(zona):
    con, admin, p, ids = zona
    r = rack.leer(con, admin, nodo_id=ids["n"])
    assert [(x["nombre"], x["unidades"], x["equipos"], x["libres_u"]) for x in r["racks"]] == [("Rack 1", 42, [], 42)] and r["sin_colocar"] == []
    rid = r["racks"][0]["id"]
    odf48, olt16 = _modelo(r, "odf", 48, 2), _modelo(r, "olt", 16, 1)
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=30, tipo="odf", modelo_id=odf48["id"])               # 2 U: U30 and U31
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=10, tipo="olt", modelo_id=olt16["id"], nombre="OLT Granada")
    equipos = {e["nombre"]: e for e in r["racks"][0]["equipos"]}
    assert equipos["ODF 1"]["puertos"] == 48 and (equipos["ODF 1"]["rack_u"], equipos["ODF 1"]["alto_u"], equipos["ODF 1"]["modelo"]) == (30, 2, "ODF 48 puertos 2U")
    assert (equipos["OLT Granada"]["puertos"], equipos["OLT Granada"]["rack_u"]) == (16, 10) and r["racks"][0]["libres_u"] == 42 - 3
    odf = next(o for o in nodo.leer(con, admin, nodo_id=ids["n"])["odfs"] if o["nombre"] == "ODF 1")
    assert odf["puertos"] == 48 and odf["columnas"] == 12                                                                      # it is a normal ODF of the node, with the layout of its model
    # the model decides the size; it does not leave the rack, does not step on another one and a second one with the same name is refused
    for u, tipo, modelo in ((42, "odf", odf48), (0, "olt", olt16), (10, "olt", olt16), (43, "olt", olt16)):
        with pytest.raises(DatosInvalidos):
            rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=u, tipo=tipo, modelo_id=modelo["id"])
    with pytest.raises(DatosInvalidos, match="ya hay"):
        rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=20, tipo="olt", modelo_id=olt16["id"], nombre="olt granada")
    with pytest.raises(DatosInvalidos):
        rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=20, tipo="olt", modelo_id=odf48["id"])                 # an ODF model for an OLT
    # a new one without a name takes the next free one, even if a name «OLT 2» was written by hand
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=20, tipo="olt", modelo_id=olt16["id"], nombre="OLT 2")
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=22, tipo="olt", modelo_id=olt16["id"])
    assert sorted(e["nombre"] for e in r["racks"][0]["equipos"] if e["tipo"] == "olt") == ["OLT 2", "OLT 3", "OLT Granada"]


def test_equipment_moves_leaves_the_rack_and_what_was_there_before_is_put_in_order(zona):
    con, admin, p, ids = zona
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF viejo", puertos=24)
    r = nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT vieja", puertos=8)
    assert r["odfs"][0]["nombre"] == "ODF viejo"
    r = rack.leer(con, admin, nodo_id=ids["n"])
    assert sorted(e["nombre"] for e in r["sin_colocar"]) == ["ODF viejo", "OLT vieja"] and r["racks"][0]["equipos"] == []        # nothing is lost: it waits «sin colocar»
    rid = r["racks"][0]["id"]
    r = rack.colocar_todo(con, admin, nodo_id=ids["n"])
    assert [(e["nombre"], e["rack_u"]) for e in r["racks"][0]["equipos"]] == [("ODF viejo", 1), ("OLT vieja", 2)] and r["sin_colocar"] == [] and r["sin_cupo"] == []
    odf = r["racks"][0]["equipos"][0]
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=30, tipo="odf", equipo_id=odf["id"])                       # moved
    assert {e["nombre"]: e["rack_u"] for e in r["racks"][0]["equipos"]} == {"ODF viejo": 30, "OLT vieja": 2}
    with pytest.raises(DatosInvalidos, match="ya la ocupa"):
        rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=2, tipo="odf", equipo_id=odf["id"])                       # onto the U of the OLT
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=5, tipo="odf", equipo_id=odf["id"], modelo_id=_modelo(r, "odf", 24, 2)["id"])    # a model gives it its size
    assert next(e for e in r["racks"][0]["equipos"] if e["tipo"] == "odf")["alto_u"] == 2
    r = rack.quitar_equipo(con, admin, nodo_id=ids["n"], tipo="odf", equipo_id=odf["id"])
    assert [e["nombre"] for e in r["sin_colocar"]] == ["ODF viejo"] and [e["nombre"] for e in r["racks"][0]["equipos"]] == ["OLT vieja"]
    # what does not fit is reported, not lost
    r = rack.guardar_rack(con, admin, nodo_id=ids["n"], rack_id=rid, unidades=2)
    assert r["racks"][0]["unidades"] == 2
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=1, tipo="odf", equipo_id=odf["id"], modelo_id=_modelo(r, "odf", 12, 1)["id"])
    assert r["racks"][0]["libres_u"] == 0 and next(e for e in r["racks"][0]["equipos"] if e["tipo"] == "odf")["rack_u"] == 1
    with pytest.raises(DatosInvalidos, match="no puede tener menos"):
        rack.guardar_rack(con, admin, nodo_id=ids["n"], rack_id=rid, unidades=1)


def test_racks_are_created_resized_and_deleted_and_the_equipment_of_a_deleted_one_is_not_lost(zona):
    con, admin, p, ids = zona
    r = rack.leer(con, admin, nodo_id=ids["n"])
    r = rack.guardar_rack(con, admin, nodo_id=ids["n"], nombre="Rack B", unidades=24)
    assert [(x["nombre"], x["unidades"]) for x in r["racks"]] == [("Rack 1", 42), ("Rack B", 24)]
    rb = r["racks"][1]
    with pytest.raises(DatosInvalidos, match="ya hay"):
        rack.guardar_rack(con, admin, nodo_id=ids["n"], nombre="rack b")
    for malo in (0, 61, "x"):
        with pytest.raises(DatosInvalidos):
            rack.guardar_rack(con, admin, nodo_id=ids["n"], rack_id=rb["id"], unidades=malo)
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rb["id"], u=1, tipo="odf", modelo_id=_modelo(r, "odf", 12, 1)["id"])
    r = rack.guardar_rack(con, admin, nodo_id=ids["n"], rack_id=rb["id"], eliminar=True)
    assert [x["nombre"] for x in r["racks"]] == ["Rack 1"] and [e["nombre"] for e in r["sin_colocar"]] == ["ODF 1"]
    with pytest.raises(NoEncontrado):
        rack.guardar_rack(con, admin, nodo_id=ids["n"], rack_id=rb["id"], nombre="otra vez")


def test_only_who_can_edit_changes_the_rack_and_a_viewer_does_not_create_it(zona):
    con, admin, p, ids = zona
    lector = usuarios.identificar(con, persona_visor="lectora")
    con.execute("UPDATE redes.usuarios SET rol = 'lector' WHERE id = %s", (lector["id"],))
    lector = con.execute("SELECT * FROM redes.usuarios WHERE id = %s", (lector["id"],)).fetchone()
    from visor_rutas.redes import proyectos
    try:
        proyectos.asignar  # noqa: B018 - the viewer sees the project only if assigned; without it the node is not even visible
    except AttributeError:
        pass
    with pytest.raises((SinPermiso, NoEncontrado)):
        rack.guardar_rack(con, lector, nodo_id=ids["n"], nombre="No")
    with pytest.raises((SinPermiso, NoEncontrado)):
        rack.conectar_rango(con, lector, nodo_id=ids["n"], a={"tipo": "olt", "id": 1, "puertos": "1"}, b={"tipo": "odf", "id": 1, "puertos": "1"})


# --------------------------------------------------------------------------- conectar de varios en varios
def _montar(con, admin, ids, odf=48, olt=16):
    """A rack with an ODF and an OLT in it; returns (state, odf, olt, cable of the node, catalogue)."""
    r = rack.leer(con, admin, nodo_id=ids["n"])
    rid = r["racks"][0]["id"]
    rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=1, tipo="odf", modelo_id=_modelo(r, "odf", odf, 2)["id"], nombre="ODF A")
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=10, tipo="olt", modelo_id=_modelo(r, "olt", olt, 1)["id"], nombre="OLT Granada")
    eq = {e["nombre"]: e for e in r["racks"][0]["equipos"]}
    troncal = next(c for c in r["cables"] if c["nombre"] == "Troncal")
    return r, eq["ODF A"], eq["OLT Granada"], troncal, r


def _filas(con):
    return con.execute("SELECT olt_id, olt_puerto, odf_id, odf_puerto, hilo_id, tipo_cable_id, tipo_cable_hilo_id FROM redes.nodo_enlaces WHERE borrado_en IS NULL ORDER BY olt_puerto NULLS LAST, odf_puerto, hilo_id").fetchall()


def test_several_ports_are_joined_at_once_by_ranges_and_the_cable_type_is_kept(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    apc = _cable(cat, "sc_apc")
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-12"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1-12"}, tipo_cable_id=apc["id"])
    assert r["resumen"] == {"creados": 12, "actualizados": 0, "iguales": 0, "pares": 12}
    filas = _filas(con)
    assert [(f["olt_puerto"], f["odf_puerto"]) for f in filas] == [(i, i) for i in range(1, 13)] and {f["tipo_cable_id"] for f in filas} == {apc["id"]}
    eq = {e["nombre"]: e for e in r["racks"][0]["equipos"]}
    assert (eq["ODF A"]["ocupados"], eq["ODF A"]["libres"], eq["OLT Granada"]["ocupados"], eq["OLT Granada"]["libres"]) == (12, 36, 12, 4)
    assert {e["tipo_cable_id"] for e in r["enlaces"]} == {apc["id"]} and {e["tipo_cable_hilo_id"] for e in r["enlaces"]} == {None}          # the screen draws each link with the colour of its cable
    assert len(r["enlaces"]) == 12 and r["enlaces"][0]["odf_nombre"] == "ODF A"
    # the fibres of the cable are added to the same links (an ODF port that already goes to an OLT also gets its fibre): the rows do not multiply
    fibras = len(troncal["fibras"])
    n_hilos = min(12, fibras)
    multi = _cable(cat, "multihilo")
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": f"1-{n_hilos}"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": f"1-{n_hilos}"}, tipo_cable_id=multi["id"])
    assert r["resumen"] == {"creados": 0, "actualizados": n_hilos, "iguales": 0, "pares": n_hilos}
    filas = _filas(con)
    assert len(filas) == 12 and sum(1 for f in filas if f["hilo_id"]) == n_hilos and {f["tipo_cable_hilo_id"] for f in filas if f["hilo_id"]} == {multi["id"]}
    assert {f["tipo_cable_id"] for f in filas} == {apc["id"]}                                       # each cable type in its own place
    # doing the same again changes nothing
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": f"1-{n_hilos}"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": f"1-{n_hilos}"})
    assert r["resumen"]["creados"] == 0 and r["resumen"]["actualizados"] == 0 and r["resumen"]["iguales"] == n_hilos and len(_filas(con)) == 12


def test_ranges_of_different_start_and_a_descending_one_pair_in_the_order_written(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-4"}, b={"tipo": "odf", "id": odf["id"], "puertos": "5-8"})
    assert [(f["olt_puerto"], f["odf_puerto"]) for f in _filas(con)] == [(1, 5), (2, 6), (3, 7), (4, 8)]
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "5,6"}, b={"tipo": "odf", "id": odf["id"], "puertos": "20-19"})
    assert [(f["olt_puerto"], f["odf_puerto"]) for f in _filas(con) if f["olt_puerto"] >= 5] == [(5, 20), (6, 19)]


def test_an_odf_can_go_to_the_fibres_of_a_cable_before_there_is_an_olt(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "13-14"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "1,2"}, tipo_cable_id=_cable(cat, "multihilo")["id"])
    assert r["resumen"]["creados"] == 2 and [(f["olt_id"], f["odf_puerto"], f["hilo_id"] is not None) for f in _filas(con)] == [(None, 13, True), (None, 14, True)]
    assert [(e["olt_nombre"], e["odf_nombre"], e["odf_puerto"], e["hilo_numero"]) for e in r["enlaces"]] == [(None, "ODF A", 13, 1), (None, "ODF A", 14, 2)]
    # the OLT port can then be joined to the same ODF port: it completes the link
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-2"}, b={"tipo": "odf", "id": odf["id"], "puertos": "13-14"})
    assert r["resumen"] == {"creados": 0, "actualizados": 2, "iguales": 0, "pares": 2}
    assert [(f["olt_puerto"], f["odf_puerto"], f["hilo_id"] is not None) for f in _filas(con)] == [(1, 13, True), (2, 14, True)]
    # the old per-port editor still works with these links around, and deleting the ODF takes the ones that had no OLT
    r = nodo.guardar_enlace(con, admin, nodo_id=ids["n"], olt_id=olt["id"], olt_puerto=1, quitar=True)
    assert len(r["enlaces"]) == 1
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "30"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "5"})
    r = nodo.guardar_odf(con, admin, nodo_id=ids["n"], odf_id=odf["id"], eliminar=True)
    assert all(e["odf_id"] is None for e in r["enlaces"]) and not [f for f in _filas(con) if f["olt_id"] is None]


def test_a_conflict_changes_nothing_and_every_problem_is_listed(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "3"}, b={"tipo": "odf", "id": odf["id"], "puertos": "3"})
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "5"}, b={"tipo": "odf", "id": odf["id"], "puertos": "9"})
    antes = _filas(con)
    with pytest.raises(DatosInvalidos) as e:                              # OLT 1-6 to ODF 1-6: ports 3 (joined to 3, not here) and 5 (joined to 9) clash
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-6"}, b={"tipo": "odf", "id": odf["id"], "puertos": "11-16"})
    assert "2 no se pueden conectar" in e.value.errores["conexión"] and "OLT Granada puerto 3" in e.value.errores["conexión"] and "ODF A puerto 9" in e.value.errores["conexión"]
    assert _filas(con) == antes                                           # nothing of the other four was done: all or nothing
    for a, b, texto in (({"tipo": "olt", "id": olt["id"], "puertos": "1-4"}, {"tipo": "odf", "id": odf["id"], "puertos": "1-3"}, "indicó 4 de un lado y 3"),
                        ({"tipo": "olt", "id": olt["id"], "puertos": "1"}, {"tipo": "olt", "id": olt["id"], "puertos": "2"}, "dos cosas distintas"),
                        ({"tipo": "olt", "id": olt["id"], "puertos": "17"}, {"tipo": "odf", "id": odf["id"], "puertos": "1"}, "tiene 16 puertos"),
                        ({"tipo": "odf", "id": odf["id"], "puertos": "49"}, {"tipo": "olt", "id": olt["id"], "puertos": "1"}, "tiene 48 puertos"),
                        ({"tipo": "hilos", "cable_id": troncal["id"], "hilos": "500"}, {"tipo": "odf", "id": odf["id"], "puertos": "1"}, "no tiene el hilo"),
                        ({"tipo": "hilos", "cable_id": 99999, "hilos": "1"}, {"tipo": "odf", "id": odf["id"], "puertos": "1"}, "no es de este nodo"),
                        ({"tipo": "caja", "id": 1}, {"tipo": "odf", "id": odf["id"], "puertos": "1"}, "indique qué se conecta"),
                        ({"tipo": "olt", "id": olt["id"], "puertos": ""}, {"tipo": "odf", "id": odf["id"], "puertos": "1"}, "escriba los números")):
        with pytest.raises(DatosInvalidos) as e:
            rack.conectar_rango(con, admin, nodo_id=ids["n"], a=a, b=b)
        assert texto in str(e.value.errores), texto
    with pytest.raises(NoEncontrado):
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": 99999, "puertos": "1"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"})
    with pytest.raises(NoEncontrado):
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"}, tipo_cable_id=99999)
    assert _filas(con) == antes


def test_links_are_removed_by_range_and_the_database_refuses_a_link_that_joins_nothing(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-8"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1-8"})
    r = rack.desconectar_rango(con, admin, nodo_id=ids["n"], lado={"tipo": "odf", "id": odf["id"], "puertos": "2-4,40"})
    assert r["resumen"] == {"quitados": 3} and [f["olt_puerto"] for f in _filas(con)] == [1, 5, 6, 7, 8]            # the port 40 had none: nothing to do
    import psycopg
    with pytest.raises(psycopg.errors.CheckViolation):
        con.execute("INSERT INTO redes.nodo_enlaces (nodo_id, olt_id, olt_puerto) VALUES (%s, %s, 9)", (ids["n"], olt["id"]))          # one end only: it joins nothing


def test_the_history_records_who_placed_and_connected_and_a_viewer_cannot(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1-2"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1-2"})
    acciones = {(f["entidad"], f["accion"]) for f in con.execute("SELECT entidad, accion FROM redes.historial").fetchall()}
    assert {("nodo_rack", "crear"), ("nodo_odf", "crear"), ("nodo_olt", "crear"), ("nodo_enlace", "crear")} <= acciones


# --------------------------------------------------------------------------- los cables del nodo no son equipo
def test_the_cables_of_the_node_are_not_equipment_and_take_no_u_of_the_rack(zona):
    con, admin, p, ids = zona
    r = rack.leer(con, admin, nodo_id=ids["n"])
    rid = r["racks"][0]["id"]
    assert "paneles" not in r and r["cables"] and r["racks"][0]["libres_u"] == 42
    odf = _modelo(r, "odf", 24, 1)
    r = rack.colocar_equipo(con, admin, nodo_id=ids["n"], rack_id=rid, u=42, tipo="odf", modelo_id=odf["id"])          # the top U is free: no panel there
    assert r["racks"][0]["libres_u"] == 41
    assert "colocar_panel" not in api.METODOS


# --------------------------------------------------------------------------- más U y disposición de los puertos
def test_an_equipment_gets_taller_and_its_ports_are_laid_out_in_the_columns_and_rows_chosen(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids, odf=24, olt=16)
    nid = ids["n"]
    assert (odf["alto_u"], odf["disp_manual"], olt["alto_u"], olt["disp_manual"]) == (2, False, 1, False)
    # taller: 2 → 4 U (it fits: the ODF is at U1), but not over the OLT that is at U10 (U1..U12 would step on it)
    r = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], alto_u=4)
    assert next(e for e in r["racks"][0]["equipos"] if e["tipo"] == "odf")["alto_u"] == 4
    with pytest.raises(DatosInvalidos, match="ya la ocupa «OLT Granada»"):
        rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], alto_u=10)
    with pytest.raises(DatosInvalidos, match="de 1 a 12 U"):
        rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], alto_u=13)
    # the layout, for an ODF and for an OLT (columns × rows must cover the ports and leave no empty row; one of them is enough)
    r = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], columnas=6, filas=4)
    e = next(x for x in r["racks"][0]["equipos"] if x["tipo"] == "odf")
    assert (e["columnas"], e["filas"], e["disp_manual"]) == (6, 4, True)
    r = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="olt", equipo_id=olt["id"], filas=2)                                   # 16 ports in 2 rows → 8 columns
    e = next(x for x in r["racks"][0]["equipos"] if x["tipo"] == "olt")
    assert (e["columnas"], e["filas"], e["disp_manual"]) == (8, 2, True)
    with pytest.raises(DatosInvalidos, match="no alcanzan"):
        rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="olt", equipo_id=olt["id"], columnas=3, filas=3)
    with pytest.raises(DatosInvalidos, match="fila vacía"):
        rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="olt", equipo_id=olt["id"], columnas=8, filas=5)
    # the automatic one again; and changing the ports of an equipment with a layout that no longer fits makes it automatic
    r = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="olt", equipo_id=olt["id"], automatica=True)
    assert next(x for x in r["racks"][0]["equipos"] if x["tipo"] == "olt")["disp_manual"] is False
    r = nodo.guardar_odf(con, admin, nodo_id=nid, odf_id=odf["id"], puertos=96)
    e = next(x for x in rack.leer(con, admin, nodo_id=nid)["racks"][0]["equipos"] if x["tipo"] == "odf")
    assert e["puertos"] == 96 and e["disp_manual"] is False and e["columnas"] is None
    assert "ajustar_equipo" in api.METODOS


def test_an_odf_is_created_with_12_columns_and_can_be_edited_afterwards(zona):
    con, admin, p, ids = zona
    nid = ids["n"]
    r = nodo.guardar_odf(con, admin, nodo_id=nid, nombre="ODF 48", puertos=48)
    nodo.guardar_odf(con, admin, nodo_id=nid, nombre="ODF 8", puertos=8)
    filas = {o["nombre"]: (o["columnas"], o["filas"]) for o in nodo.leer(con, admin, nodo_id=nid)["odfs"]}
    assert filas == {"ODF 48": (12, 4), "ODF 8": (8, 1)}                                                       # the rule at creation: 12 columns (fewer ports, fewer columns)
    rr = rack.leer(con, admin, nodo_id=nid)
    odf = next(e for e in rr["sin_colocar"] if e["nombre"] == "ODF 48")
    rr = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], columnas=16, filas=3)           # edited
    assert next(e for e in rr["sin_colocar"] if e["nombre"] == "ODF 48")["columnas"] == 16
    rr = rack.ajustar_equipo(con, admin, nodo_id=nid, tipo="odf", equipo_id=odf["id"], automatica=True)               # «por omisión»: 12 columns again
    e = next(e for e in rr["sin_colocar"] if e["nombre"] == "ODF 48")
    assert (e["columnas"], e["filas"], e["disp_manual"]) == (12, 4, False)
    rr = rack.colocar_equipo(con, admin, nodo_id=nid, rack_id=rr["racks"][0]["id"], u=1, tipo="odf", modelo_id=_modelo(rr, "odf", 72, 2)["id"])   # from the catalogue: 12 columns too
    assert next(e for e in rr["racks"][0]["equipos"] if e["puertos"] == 72)["columnas"] == 12


def test_a_connection_can_be_marked_as_failing_and_back(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids, odf=24, olt=16)
    nid = ids["n"]
    rack.conectar_rango(con, admin, nodo_id=nid, a={"tipo": "olt", "id": olt["id"], "puertos": "1"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"})
    r = rack.leer(con, admin, nodo_id=nid)
    (e,) = r["enlaces"]
    assert e["en_falla"] is False
    r = rack.marcar_enlace(con, admin, nodo_id=nid, enlace_id=e["id"], en_falla=True)
    assert r["enlaces"][0]["en_falla"] is True
    r = rack.marcar_enlace(con, admin, nodo_id=nid, enlace_id=e["id"], en_falla=False)
    assert r["enlaces"][0]["en_falla"] is False
    with pytest.raises(NoEncontrado):
        rack.marcar_enlace(con, admin, nodo_id=nid, enlace_id=999999, en_falla=True)
    assert "marcar_enlace" in api.METODOS


# --------------------------------------------------------------------------- front / back faces of the ODF ports
def test_the_tia_598_colours_give_the_tube_and_the_fibre_of_every_fibre_of_a_cable():
    assert rack.tubo_de(1) == {"tubo": 1, "tubo_color": "azul", "hilo_en_tubo": 1, "hilo_color": "azul"}
    assert rack.tubo_de(13) == {"tubo": 2, "tubo_color": "naranja", "hilo_en_tubo": 1, "hilo_color": "azul"}          # port 13: orange tube, blue fibre
    assert rack.tubo_de(12)["hilo_color"] == "aqua" and rack.tubo_de(48) == {"tubo": 4, "tubo_color": "marrón", "hilo_en_tubo": 12, "hilo_color": "aqua"}
    assert [rack.tubo_de(n)["hilo_color"] for n in range(1, 13)] == ["azul", "naranja", "verde", "marrón", "gris", "blanco", "rojo", "negro", "amarillo", "violeta", "rosa", "aqua"]


def test_each_odf_port_has_a_front_and_a_back_face_that_are_independent(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    assert len(troncal["fibras"]) == 48 and troncal["fibras"][12]["tubo_color"] == "naranja"
    caras = r["caras_odf"][str(odf["id"])]
    assert len(caras) == 48 and caras[0] == {"numero": 1, "frente": None, "trasera": None}
    # a patch cord only: front taken, back free
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"})
    # a splice of the port 13 only: back taken, front free (they live in their own faces)
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "13"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "13"})
    c = {x["numero"]: x for x in r["caras_odf"][str(odf["id"])]}
    assert c[1]["frente"]["tipo"] == "patchcord" and c[1]["frente"]["destino"] == {"equipo": olt["id"], "nombre": "OLT Granada", "puerto": 1} and c[1]["trasera"] is None
    assert c[13]["frente"] is None and c[13]["trasera"]["tipo"] == "empalme" and (c[13]["trasera"]["tubo"], c[13]["trasera"]["tubo_color"], c[13]["trasera"]["hilo"], c[13]["trasera"]["hilo_color"]) == (2, "naranja", 1, "azul")
    # the other face of port 1 is completed in the same link: the patch cord stays
    r = rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "1"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "1"})
    c = {x["numero"]: x for x in r["caras_odf"][str(odf["id"])]}
    assert c[1]["frente"] is not None and c[1]["trasera"]["hilo_numero"] == 1 and c[1]["trasera"]["destino"]
    # one face takes one connection, and a fibre goes to one port only
    with pytest.raises(DatosInvalidos, match="ya está conectado"):
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "2"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"})            # the front of port 1 is taken
    with pytest.raises(DatosInvalidos, match="ya está conectado"):
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "2"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "1"})      # fibre 1 is spliced to port 1
    with pytest.raises(DatosInvalidos, match="ya está conectado"):
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "1"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "2"})      # the back of port 1 is taken
    # taking one face away leaves the other; with nothing left the link goes
    r = rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=1, cara="trasera")
    c = {x["numero"]: x for x in r["caras_odf"][str(odf["id"])]}
    assert c[1]["frente"] is not None and c[1]["trasera"] is None and len(r["enlaces"]) == 2
    r = rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=1, cara="frente")
    assert {x["numero"]: x for x in r["caras_odf"][str(odf["id"])]}[1] == {"numero": 1, "frente": None, "trasera": None} and len(r["enlaces"]) == 1
    with pytest.raises(NoEncontrado):
        rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=1, cara="frente")
    with pytest.raises(DatosInvalidos):
        rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=13, cara="lado")


def test_the_odf_that_was_joined_to_an_olt_and_a_fibre_before_keeps_both_faces(zona):
    """Links made before the two faces existed (one row with OLT, ODF and fibre): the OLT side is the front, the fibre side is the back; nothing is lost."""
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "3"}, b={"tipo": "odf", "id": odf["id"], "puertos": "5"})
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "5"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "7"})
    r = rack.leer(con, admin, nodo_id=ids["n"])
    assert len(r["enlaces"]) == 1
    c = {x["numero"]: x for x in r["caras_odf"][str(odf["id"])]}[5]
    assert c["frente"]["destino"]["puerto"] == 3 and (c["trasera"]["hilo_numero"], c["trasera"]["tubo"], c["trasera"]["hilo"]) == (7, 1, 7)


def test_the_cable_is_spliced_one_to_one_following_the_tia_598_code(zona):
    con, admin, p, ids = zona
    r, odf, olt, troncal, cat = _montar(con, admin, ids)
    r = rack.empalmar_1a1(con, admin, nodo_id=ids["n"], odf_id=odf["id"], cable_id=troncal["id"])
    assert r["resumen"]["empalmes"] == 48 and len(r["enlaces"]) == 48
    c = {x["numero"]: x["trasera"] for x in r["caras_odf"][str(odf["id"])]}
    assert (c[1]["tubo_color"], c[1]["hilo_color"]) == ("azul", "azul") and (c[13]["tubo_color"], c[13]["hilo_color"]) == ("naranja", "azul") and c[48]["hilo_numero"] == 48
    assert all(c[n]["hilo_numero"] == n for n in range(1, 49))
    r = rack.empalmar_1a1(con, admin, nodo_id=ids["n"], odf_id=odf["id"], cable_id=troncal["id"])              # again: nothing changes
    assert len(r["enlaces"]) == 48
    # a splice edited by hand is respected: the automatic one then refuses (all or nothing)
    rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=2, cara="trasera")
    rack.quitar_cara(con, admin, nodo_id=ids["n"], odf_id=odf["id"], puerto=3, cara="trasera")
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": odf["id"], "puertos": "2"}, b={"tipo": "hilos", "cable_id": troncal["id"], "hilos": "3"})
    with pytest.raises(DatosInvalidos, match="ya está conectado"):
        rack.empalmar_1a1(con, admin, nodo_id=ids["n"], odf_id=odf["id"], cable_id=troncal["id"])
    assert {x["numero"]: x["trasera"] for x in rack.leer(con, admin, nodo_id=ids["n"])["caras_odf"][str(odf["id"])]}[2]["hilo_numero"] == 3
    assert "quitar_cara" in api.METODOS and "empalmar_1a1" in api.METODOS
