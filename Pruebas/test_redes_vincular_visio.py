"""Vincular mufas con el Visio: re-enlazar por la clave estable (una importación renumera los nodos) y encontrar el nodo de una mufa del KMZ
cuyo nombre no es letra por letra el del Visio (MF / MUFA, palabras de más, comentario «aparece en diagrama», texto escrito en el diagrama)."""
import pytest
from psycopg.types.json import Jsonb

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import proyectos, usuarios, vincular_visio
from visor_rutas.redes.migrar_visio import clave_nodo


@pytest.fixture
def visio(con_redes):
    con = con_redes
    con.execute("DROP SCHEMA IF EXISTS red_fibra CASCADE")
    con.execute("CREATE SCHEMA red_fibra")
    con.execute("""CREATE TABLE red_fibra.nodos (id int PRIMARY KEY, nombre text, nombre_normalizado text, tipo text, lat float8, lon float8, zona text, fuente_coord text, notas text)""")
    con.execute("CREATE TABLE red_fibra.archivos (id int PRIMARY KEY, estado text, formato text)")
    con.execute("CREATE TABLE red_fibra.nodo_apariciones (nodo_id int, archivo_id int)")
    con.execute("CREATE TABLE red_fibra.textos_crudos (id serial PRIMARY KEY, archivo_id int, texto text)")
    # ids como quedan DESPUÉS de una importación: 10, 11, 12…
    nodos = [(10, "MUFA FOSC Inversiones BEL, S.A/ San Nicolas", 12.0741, -86.1968), (11, "MUFA PLAZA MAYOR 2 IDEAY", None, None),
             (12, "MUFA CORTE PLANA", 12.0742, -86.1969), (13, "MUFA EL BALCON", 12.2000, -86.2000)]
    for i, nombre, lat, lon in nodos:
        con.execute("INSERT INTO red_fibra.nodos VALUES (%s, %s, %s, 'MUFA', %s, %s, 'Z', NULL, NULL)", (i, nombre, nombre.upper(), lat, lon))
        con.execute("INSERT INTO red_fibra.nodo_apariciones VALUES (%s, %s)", (i, 1 if i != 13 else 2))
    con.execute("INSERT INTO red_fibra.archivos VALUES (1, 'ok', 'vsdx'), (2, 'ok', 'vsdx')")
    con.execute("INSERT INTO red_fibra.textos_crudos (archivo_id, texto) VALUES (2, 'MF DANIEL PEREZ')")
    return con


@pytest.fixture
def admin(visio):
    return usuarios.identificar(visio, usuario_windows="jgutierrez")


def _elemento(con, admin, nombre, ref):
    p = con.execute("SELECT id FROM redes.proyectos LIMIT 1").fetchone() or proyectos.guardar(con, admin, datos={"nombre": "Base", "codigo": "B"})["proyecto"]
    return con.execute("INSERT INTO redes.elementos (proyecto_id, tipo, nombre, ref_visio, ubicacion_fuente) VALUES (%s, 'mufa', %s, %s, 'sin_ubicar') RETURNING id",
                       (p["id"], nombre, Jsonb(ref))).fetchone()["id"]


def _nodo_de(con, id_):
    return con.execute("SELECT ref_visio ->> 'nodo_id' AS n FROM redes.elementos WHERE id = %s", (id_,)).fetchone()["n"]


def test_relink_by_stable_key(visio, admin):
    con = visio
    clave = clave_nodo({"nombre": "MUFA EL BALCON", "nombre_normalizado": "MUFA EL BALCON", "lat": 12.2, "lon": -86.2, "zona": "Z"})
    viejo = _elemento(con, admin, "MUFA EL BALCON", {"clave": clave, "nodo_id": 3, "nombre_visio": "MUFA EL BALCON"})        # before the import it was node 3
    bien = _elemento(con, admin, "MUFA PLAZA", {"clave": clave_nodo({"nombre": "MUFA PLAZA MAYOR 2 IDEAY", "nombre_normalizado": "MUFA PLAZA MAYOR 2 IDEAY", "lat": None, "lon": None, "zona": "Z"}),
                                                "nodo_id": 11, "nombre_visio": "MUFA PLAZA MAYOR 2 IDEAY"})
    a_mano = _elemento(con, admin, "X", {"clave": clave_nodo({"nombre": "MUFA CORTE PLANA", "nombre_normalizado": "MUFA CORTE PLANA", "lat": 12.0742, "lon": -86.1969, "zona": "Z"}),
                                         "nodo_id": 10, "nombre_visio": "MUFA FOSC Inversiones BEL, S.A/ San Nicolas"})                # a person chose another node
    antes = vincular_visio.reenlazar(con, admin, aplicar=False)
    assert (antes["corregidas"], antes["ya_bien"], antes["a_mano"]) == (1, 1, 1) and _nodo_de(con, viejo) == "3"           # dry run writes nothing
    hecho = vincular_visio.reenlazar(con, admin)
    assert hecho["corregidas"] == 1 and hecho["aplicado"]
    assert (_nodo_de(con, viejo), _nodo_de(con, bien), _nodo_de(con, a_mano)) == ("13", "11", "10")
    assert vincular_visio.reenlazar(con, admin)["corregidas"] == 0                                                            # idempotent


def test_relink_needs_permission(visio):
    con = visio
    lector = usuarios.guardar(con, usuarios.identificar(con, usuario_windows="jgutierrez"), datos={"nombre": "Ana", "rol": "lector", "persona_visor": "ana"})["usuario"]
    with pytest.raises(Exception):
        vincular_visio.reenlazar(con, lector)


def test_kmz_mufa_to_visio_node(visio, admin):
    con = visio
    buscar = lambda **k: (vincular_visio.mufa_visio_kmz(con, admin, **k)["nodo"] or {})
    # «MF X» of the KMZ is «MUFA FOSC X, S.A / …» in the Visio: its words are inside the node's and it is 8 m away
    n = buscar(nombre="MF INVERSIONES BEL", lat=12.07412, lon=-86.19677)
    assert (n["id"], n["metodo"]) == (10, "palabras")
    assert not buscar(nombre="MF INVERSIONES BEL", lat=12.5, lon=-86.5)                             # same words but far away: another mufa
    assert not buscar(nombre="MF CORTE", lat=12.0742, lon=-86.1969)                                  # «corte» alone does not tell one mufa from another
    # the comment says in which diagram it appears
    n = buscar(nombre="MF EMBAJADA MEXICO", descripcion="FO 12H<br>MF APARECE EN DIAGRAMA MUFA PLAZA MAYOR 2 IDEAY<br>MF EMBAJADA 12.1, -86.2", lat=12.1, lon=-86.2)
    assert (n["id"], n["metodo"]) == (11, "comentario")
    # not a node, but its name is written inside a diagram: the nearest node of that diagram
    n = buscar(nombre="MF DANIEL PEREZ", lat=12.2001, lon=-86.2001)
    assert (n["id"], n["metodo"]) == (13, "texto_diagrama")
    assert not buscar(nombre="MF NO EXISTE", lat=12.2, lon=-86.2)


def test_relink_by_name_when_the_key_changed(visio, admin):
    con = visio
    # the update moved the node 4 decimals away: the saved key no longer exists, the saved Visio name does
    e = _elemento(con, admin, "MUFA EL BALCON", {"clave": "MUFA EL BALCON|12.1000,-86.1000", "nodo_id": 3, "nombre_visio": "MUFA EL BALCON"})
    antes = vincular_visio.reenlazar(con, admin, aplicar=False)
    assert antes["por_nombre"] == 1 and _nodo_de(con, e) == "3"
    vincular_visio.reenlazar(con, admin)
    assert _nodo_de(con, e) == "13"
    f = _elemento(con, admin, "OTRA", {"clave": "OTRA|1,1", "nodo_id": 99, "nombre_visio": "MUFA QUE YA NO EXISTE"})
    assert vincular_visio.reenlazar(con, admin)["sin_nodo"] == 1 and _nodo_de(con, f) == "99"
