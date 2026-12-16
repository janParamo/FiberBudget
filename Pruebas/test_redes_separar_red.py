"""Separar una red base en dos (visor_rutas/redes/separar_red.py): «Red existente – Boaco y Chontales» queda como «Red existente – Boaco» y lo de la
carpeta «Red Juigalpa» del Visio pasa a «Red existente – Juigalpa», con sus cables, clientes, notas, posiciones del esquema y permisos. La simulación no escribe nada
y una segunda corrida no hace nada."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import db, lienzo, proyectos, red, separar_red, usuarios
from visor_rutas.redes import migrar_visio

ORIGEN, QUEDA, NUEVA = "Red existente – Boaco y Chontales", "Red existente – Boaco", "Red existente – Juigalpa"
REGLAS = {"migracion_visio": {"troncales_a_region_km": 5, "proyectos_base": {"defecto": "Red existente – Managua", "zonas": {
    QUEDA: ["Red Boaco"], NUEVA: ["Red Juigalpa"]}}}}


def _v(lat, lon):
    return {"lat": lat, "lon": lon}


@pytest.fixture
def red_junta(con_redes):
    """Boaco (B1, B2 and a client) and Juigalpa (J1, J2, a client, the trunk mufa DOS PINOS of another folder) in ONE base project."""
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": ORIGEN, "codigo": "RED-BOACO-Y-CHONTALES"})["proyecto"]
    con.execute("UPDATE redes.proyectos SET es_red_base = true, zona = 'Boaco y Chontales' WHERE id = %s", (p["id"],))
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={
        "elementos": [{"id": "b1", "tipo": "mufa", "subtipo": "empalme", "nombre": "MF Nodo Boaco", "lat": 12.4731, "lon": -85.6594},
                      {"id": "b2", "tipo": "mufa", "subtipo": "empalme", "nombre": "MF INETER", "lat": 12.4742, "lon": -85.6519},
                      {"id": "cb", "tipo": "cliente", "nombre": "Cliente Boaco", "codigo": "C11111", "lat": 12.4735, "lon": -85.6580},
                      {"id": "j1", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA NODO", "lat": 12.1079, "lon": -85.3737},
                      {"id": "j2", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA BAC", "lat": 12.1076, "lon": -85.3666},
                      {"id": "dp", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA DOS PINOS", "lat": 12.1100, "lon": -85.3750},
                      {"id": "cj", "tipo": "cliente", "nombre": "Cliente Juigalpa", "codigo": "C22222", "lat": 12.1077, "lon": -85.3670}],
        "cables": [{"id": "kb", "nombre": "MF Nodo Boaco – MF INETER", "hilos": 24, "origen_id": "b1", "destino_id": "b2",
                    "vertices": [_v(12.4731, -85.6594), _v(12.4742, -85.6519)]},
                   {"id": "kj", "nombre": "MUFA NODO – MUFA BAC", "hilos": 12, "origen_id": "j1", "destino_id": "j2",
                    "vertices": [_v(12.1079, -85.3737), _v(12.1076, -85.3666)]}]})
    ids = r["ids"]
    for clave, zona in (("b1", "Red Boaco"), ("b2", "Red Boaco"), ("j1", "Red Juigalpa"), ("j2", "Red Juigalpa"), ("dp", "Mufa Sumagro hacia Nodo Oriental")):
        con.execute("UPDATE redes.elementos SET ref_visio = jsonb_build_object('clave', %s::text, 'zona', %s::text) WHERE id = %s", (clave, zona, ids[clave]))
    lz = lienzo.lienzo(con, admin, proyecto_id=p["id"])
    lienzo.guardar_lienzo(con, admin, proyecto_id=p["id"], version=lz["lienzo"]["version"],
                          colocados=[{"elemento_id": ids["b1"], "x": 10, "y": 10}, {"elemento_id": ids["j1"], "x": 500, "y": 20}])
    con.execute("INSERT INTO redes.notas (proyecto_id, contexto, mufa_id, x, y, html) VALUES (%s, 'mufa', %s, 1, 1, 'nota J1')", (p["id"], ids["j1"]))
    otro = usuarios.identificar(con, usuario_windows="otro_tecnico")
    con.execute("INSERT INTO redes.proyecto_usuarios (proyecto_id, usuario_id) VALUES (%s, %s)", (p["id"], otro["id"]))
    return con, admin, p, ids


def _proyecto(con, nombre):
    return con.execute("SELECT * FROM redes.proyectos WHERE nombre = %s AND borrado_en IS NULL", (nombre,)).fetchone()


def _donde(con, ids, clave, tabla="elementos"):
    return con.execute(f"SELECT p.nombre FROM redes.{tabla} x JOIN redes.proyectos p ON p.id = x.proyecto_id WHERE x.id = %s", (ids[clave],)).fetchone()["nombre"]


def test_simulation_says_what_moves_and_writes_nothing(red_junta):
    con, admin, p, ids = red_junta
    antes = con.execute("SELECT count(*) AS n FROM redes.historial").fetchone()["n"]
    r = separar_red.separar(con, origen=ORIGEN, queda=QUEDA, nueva=NUEVA, reglas_=REGLAS, simular=True)
    assert r["simulacion"] is True
    assert sorted(r["pasan"]["mufas"]) == ["MUFA BAC", "MUFA DOS PINOS", "MUFA NODO"]
    assert sorted(r["quedan"]["mufas"]) == ["MF INETER", "MF Nodo Boaco"]
    assert r["pasan"]["clientes"] == 1 and r["quedan"]["clientes"] == 1
    assert r["pasan"]["cables"] == 1 and r["quedan"]["cables"] == 1 and r["cables_entre_redes"] == []
    assert _proyecto(con, ORIGEN) is not None and _proyecto(con, NUEVA) is None
    assert con.execute("SELECT count(*) AS n FROM redes.historial").fetchone()["n"] == antes


def test_split_renames_the_project_and_moves_juigalpa_with_everything_that_hangs_from_it(red_junta):
    con, admin, p, ids = red_junta
    r = separar_red.separar(con, origen=ORIGEN, queda=QUEDA, nueva=NUEVA, reglas_=REGLAS, simular=False, usuario_id=admin["id"])
    assert r["simulacion"] is False
    boaco, juigalpa = _proyecto(con, QUEDA), _proyecto(con, NUEVA)
    assert _proyecto(con, ORIGEN) is None
    assert boaco["id"] == p["id"] and (boaco["codigo"], boaco["zona"], boaco["es_red_base"]) == ("RED-BOACO", "Boaco", True)
    assert (juigalpa["codigo"], juigalpa["zona"], juigalpa["es_red_base"]) == ("RED-JUIGALPA", "Juigalpa", True)
    for clave in ("j1", "j2", "dp", "cj"):
        assert _donde(con, ids, clave) == NUEVA, clave
    for clave in ("b1", "b2", "cb"):
        assert _donde(con, ids, clave) == QUEDA, clave
    assert _donde(con, ids, "kj", "cables") == NUEVA and _donde(con, ids, "kb", "cables") == QUEDA
    assert con.execute("SELECT proyecto_id FROM redes.notas WHERE html = 'nota J1'").fetchone()["proyecto_id"] == juigalpa["id"]
    # the schema positions follow the mufas: J1 is placed in Juigalpa's canvas, B1 stays in Boaco's
    lz_j = lienzo.lienzo(con, admin, proyecto_id=juigalpa["id"])
    lz_b = lienzo.lienzo(con, admin, proyecto_id=boaco["id"])
    assert [(c["elemento_id"], c["x"], c["y"]) for c in lz_j["colocados"]] == [(ids["j1"], 500.0, 20.0)]
    assert [c["elemento_id"] for c in lz_b["colocados"]] == [ids["b1"]]
    assert {c["nombre"] for c in lz_j["cables"]} == {"MUFA NODO – MUFA BAC"}
    # who could work on the joined network can work on both
    otro = usuarios.identificar(con, usuario_windows="otro_tecnico")
    asignados = {f["proyecto_id"] for f in con.execute("SELECT proyecto_id FROM redes.proyecto_usuarios WHERE usuario_id = %s", (otro["id"],)).fetchall()}
    assert asignados == {boaco["id"], juigalpa["id"]}
    assert con.execute("SELECT count(*) AS n FROM redes.historial WHERE proyecto_id = %s AND entidad = 'proyecto' AND accion = 'editar' "
                       "AND cambio ? 'nombre'", (boaco["id"],)).fetchone()["n"] == 1


def test_a_second_run_does_nothing_and_missing_rules_are_refused(red_junta):
    con, admin, p, ids = red_junta
    separar_red.separar(con, origen=ORIGEN, queda=QUEDA, nueva=NUEVA, reglas_=REGLAS, simular=False)
    otra = separar_red.separar(con, origen=ORIGEN, queda=QUEDA, nueva=NUEVA, reglas_=REGLAS, simular=False)
    assert otra["ya_separada"] is True
    sin_regla = {"migracion_visio": {"proyectos_base": {"defecto": "Red existente – Managua", "zonas": {ORIGEN: ["Red Boaco", "Red Juigalpa"]}}}}
    with pytest.raises(db.DatosInvalidos):
        separar_red.separar(con, origen=QUEDA, queda=QUEDA, nueva="Red existente – Otra", reglas_=sin_regla, simular=True)


def test_the_real_rules_already_split_boaco_and_juigalpa():
    r = migrar_visio.reglas(None)
    assert migrar_visio.region_de_carpeta("Red Boaco", r) == QUEDA
    assert migrar_visio.region_de_carpeta("Red Juigalpa", r) == NUEVA
    assert ORIGEN not in r["proyectos_base"]["zonas"]
