"""Solo se ven (esquema de zona y editor de mufa) los cables hechos a mano y los que el mapa de Visio determina con sus hilos; los migrados con hilos estimados o
desconocidos quedan ocultos (no borrados) hasta que el usuario los configura."""
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import lienzo, mufa, mufas_existentes


def _migrado(con, nombre, fuente, hilos, estado="automatica"):
    con.execute("UPDATE redes.cables SET fuente = %s::redes.fuente_dato, estado_migracion = %s::redes.estado_migracion WHERE nombre = %s", (fuente, estado, nombre))
    if hilos is None:
        con.execute("UPDATE redes.cables SET hilos = NULL WHERE nombre = %s", (nombre,))


def test_estimated_or_unknown_migrated_cables_are_hidden_until_configured(zona):
    con, admin, p, ids = zona
    visibles = lambda: {c["nombre"] for c in lienzo.lienzo(con, admin, proyecto_id=p["id"])["cables"]}
    assert visibles() == {"Troncal", "Distribución"}                          # made by hand
    _migrado(con, "Troncal", "texto_diagrama", 48)                            # the Visio says it, with its fibres
    _migrado(con, "Distribución", "estimado", 24)                             # an estimate: hidden
    assert visibles() == {"Troncal"}
    vista = mufa.leer(con, admin, mufa_id=ids["m1"])
    assert [c["nombre"] for c in vista["cables"]] == ["Troncal"]
    assert [c["nombre"] for c in mufas_existentes.red_de_mufas(con, admin, mufa_id=ids["m1"])["cables"]] == ["Troncal"]
    _migrado(con, "Distribución", "estimado", 24, estado="editada")           # the user configured it: it shows
    assert visibles() == {"Troncal", "Distribución"}
    _migrado(con, "Distribución", "texto_diagrama", None)                     # unknown fibre count: hidden
    assert visibles() == {"Troncal"}
