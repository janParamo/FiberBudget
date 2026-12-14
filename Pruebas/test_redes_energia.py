"""Luz de la red (visor_rutas/redes/energia.py): la luz de un nodo llega por las fusiones hasta cada hilo / conexión / cable; una fibra oscura la corta."""
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import continuidad, lienzo, mufa


def _luz(con, admin, mid):
    vista = mufa.leer(con, admin, mufa_id=mid)
    numero = {f["id"]: f["numero"] for c in vista["cables"] for f in c["fibras"]}
    return {numero[x["a"]["hilo"]]: x["luz"] for x in vista["conexiones"]}


def test_light_reaches_the_connections_and_cables_and_a_dark_fibre_cuts_it(zona):
    """Nodo -(Troncal 48)-> MF Uno -(Distribución 24)-> MF Dos: fibres 1-2 are spliced through MF Uno."""
    con, admin, p, ids = zona
    cables = {c["nombre"]: c["id"] for c in mufa.leer(con, admin, mufa_id=ids["m1"])["cables"]}
    antes = {c["nombre"]: c["luz"] for c in lienzo.lienzo(con, admin, proyecto_id=p["id"])["cables"]}
    assert antes == {"Troncal": True, "Distribución": None}                       # leaves a node / nothing known yet about its fibres
    continuidad.aplicar(con, admin, mufa_id=ids["m1"], cable_a=cables["Troncal"], cable_b=cables["Distribución"], hilos="1-2")
    assert _luz(con, admin, ids["m1"]) == {1: True, 2: True}
    assert {c["nombre"]: c["luz"] for c in lienzo.lienzo(con, admin, proyecto_id=p["id"])["cables"]} == {"Troncal": True, "Distribución": True}
    # the fibre 1 of the trunk goes dark: that splice has no light; the other one keeps it
    con.execute("UPDATE redes.hilos SET estado = 'oscura' WHERE cable_id = %s AND numero = 1", (cables["Troncal"],))
    assert _luz(con, admin, ids["m1"]) == {1: False, 2: True}
    con.execute("UPDATE redes.hilos SET estado = 'oscura' WHERE cable_id = %s AND numero = 2", (cables["Troncal"],))
    assert _luz(con, admin, ids["m1"]) == {1: False, 2: False}
    assert {c["nombre"]: c["luz"] for c in lienzo.lienzo(con, admin, proyecto_id=p["id"])["cables"]}["Distribución"] is False       # spliced, but no light gets in
