"""Tipo de cada conexión de la mufa (empalme normal, continuidad, en punta, primario, secundario y sangría) y «Empalmar varios» con tipo."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import continuidad, mufa
from visor_rutas.redes.db import DatosInvalidos


def _cables(con, admin, mid):
    return {c["nombre"]: c["id"] for c in mufa.leer(con, admin, mufa_id=mid)["cables"]}


def _tipos(con, admin, mid):
    return sorted(x["tipo"] or "empalme" for x in mufa.leer(con, admin, mufa_id=mid)["conexiones"])


def test_empalmar_varios_gives_the_chosen_type_and_the_type_can_be_changed(mundo):
    con, admin, p, ids = mundo
    c = _cables(con, admin, ids["b"])
    r = continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="1-2")
    assert _tipos(con, admin, ids["b"]) == ["continuidad", "continuidad"]                          # the default of the tool
    r = continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="3-4", tipo="primario")
    r = continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="5", tipo="empalme")
    r = continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="6", tipo="sangria")
    assert _tipos(con, admin, ids["b"]) == ["continuidad"] * 2 + ["empalme", "primario", "primario", "sangria"]
    with pytest.raises(DatosInvalidos):
        continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="7", tipo="inventado")
    # change the type of several connections at once (what the editor sends): to «en punta», a tap back to plain, and a plain one to a tap
    vista = mufa.leer(con, admin, mufa_id=ids["b"])
    por = {x["tipo"] or "empalme": x for x in vista["conexiones"]}
    cambios = [{"id": x["id"], "version": x["version"], "tipo": "punta"} for x in vista["conexiones"] if x["tipo"] == "continuidad"]
    cambios.append({"id": por["sangria"]["id"], "version": por["sangria"]["version"], "tipo": None})
    cambios.append({"id": por["empalme"]["id"], "version": por["empalme"]["version"], "tipo": "sangria"})
    r = mufa.guardar(con, admin, mufa_id=ids["b"], cambios={"conexiones": cambios})
    assert _tipos(con, admin, ids["b"]) == ["empalme", "primario", "primario", "punta", "punta", "sangria"]
    sangre = [x for x in mufa.leer(con, admin, mufa_id=ids["b"])["conexiones"] if x["tipo"] == "sangria"]
    assert len(sangre) == 1 and sangre[0]["sangria"] is True                                    # the tap keeps its own flag (what the old screens read)
    with pytest.raises(DatosInvalidos):
        mufa.guardar(con, admin, mufa_id=ids["b"], cambios={"conexiones": [{"id": sangre[0]["id"], "version": sangre[0]["version"] + 1, "tipo": "raro"}]})
