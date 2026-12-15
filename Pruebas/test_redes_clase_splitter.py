"""Clase de un splitter (primario / secundario / automática por el nombre): se guarda al crearlo, se cambia, se vacía y se valida."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import mufa
from visor_rutas.redes.db import DatosInvalidos


def _splitter(con, admin, mid):
    return mufa.leer(con, admin, mufa_id=mid)["splitters"][0]


def test_splitter_class_is_saved_read_and_validated(mundo):
    con, admin, p, ids = mundo
    mid = ids["b"]
    mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [{"id": "n1", "nombre": "SPL 1x8", "salidas": 8, "clase": "secundario", "x": 300, "y": 40}]})
    s = _splitter(con, admin, mid)
    assert s["clase"] == "secundario"
    mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [{**{k: s[k] for k in ("id", "version", "nombre", "salidas", "x", "y")}, "clase": "primario"}]})
    s = _splitter(con, admin, mid)
    assert s["clase"] == "primario"
    # a save that does not mention the class (an old screen, a move) keeps it
    mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [{**{k: s[k] for k in ("id", "version", "nombre", "salidas", "y")}, "x": 320}]})
    s = _splitter(con, admin, mid)
    assert s["clase"] == "primario" and s["x"] == 320
    mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [{**{k: s[k] for k in ("id", "version", "nombre", "salidas", "x", "y")}, "clase": ""}]})
    s = _splitter(con, admin, mid)
    assert s["clase"] is None                                                                  # automatic: by its name
    with pytest.raises(DatosInvalidos):
        mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [{**{k: s[k] for k in ("id", "version", "nombre", "salidas", "x", "y")}, "clase": "otro"}]})
