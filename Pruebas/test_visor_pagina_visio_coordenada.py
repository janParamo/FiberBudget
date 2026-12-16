"""«Asignar Visio» del editor de mufa: las mufas del Visio con el mismo nombre se distinguen por su coordenada (columna «Coordenada»)."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

VISIO = """window.__stubs.buscar_mufa = (t) => ({ok: true, resultados: [
  {id: 901, nombre: 'MF DE CORTE', zona: 'Red Juigalpa', diagramas: 1, lat: 12.107556, lon: -85.366589},
  {id: 902, nombre: 'MF DE CORTE', zona: 'Red Juigalpa', diagramas: 2, lat: 12.103532, lon: -85.366925},
  {id: 903, nombre: 'MF DE CORTE', zona: 'Red Rivas', diagramas: 1, lat: null, lon: null}]});
window.__stubs.buscar_mufa_cerca = () => ({ok: true, resultados: []}); true"""


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar(VISIO)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos", 15)
        await p.evaluar("document.getElementById('mu-asignar-visio').click(); true")
        await p.esperar("!document.getElementById('modal-mu-visio').hidden", 5)
        await p.evaluar("(() => { const i = document.getElementById('mu-visio-buscar'); i.value = 'mf de corte'; i.dispatchEvent(new Event('input')); return true; })()")
        await p.esperar("document.querySelectorAll('#mu-visio-lista tr').length === 3", 10)
        assert (await p.evaluar("[...document.querySelectorAll('#modal-mu-visio thead th')].map(th => th.textContent)"))[2] == "Coordenada"
        coords = sorted(await p.evaluar("[...document.querySelectorAll('#mu-visio-lista tr')].map(tr => tr.children[2].textContent)"))
        assert coords == ["12.103532, -85.366925", "12.107556, -85.366589", "sin coordenada"]
        assert await p.errores() == []


def test_assign_visio_shows_the_coordinate_of_each_same_name_mufa(mundo):
    asyncio.run(_recorrido(mundo))
