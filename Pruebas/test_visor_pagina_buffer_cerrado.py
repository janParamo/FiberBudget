"""Buffer cerrado en el editor de mufa: lo que sale de él es UN cable hacia cada buffer al que va (no un cilindro de hilos de colores). En la página real (Edge sin ventana)."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import mufa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    vista = mufa.leer(con, admin, mufa_id=ids["b"])
    h = lambda cable, n: next(f for c in vista["cables"] if c["nombre"] == cable for f in c["fibras"] if f["numero"] == n)["id"]
    mufa.guardar(con, admin, mufa_id=ids["b"], cambios={"conexiones": [{"id": f"n{n}", "a": {"hilo": h("Distribución", n)}, "b": {"hilo": h("Otro", n)}} for n in range(1, 5)]})
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.conexiones.size === 4", 15)
        lineas = "window.EditorMufa._st.capaLineas.children.filter((l) => l.getClassName() === 'Line' && l.listening()).length"
        assert await p.evaluar(lineas) == 4                                                  # open buffers: one line per fibre
        await p.evaluar("document.getElementById('mu-plegar').click(); true")                # all the buffers closed
        await p.esperar("window.EditorMufa._st.plegados.size > 0", 10)
        assert await p.evaluar(lineas) == 1                                                   # closed: ONE cable between the two buffers
        colas = "window.EditorMufa._st.capa.find('.cola-ola').length"
        assert await p.evaluar(colas) == 2                                                    # one short stretch at each pill, not one per fibre
        assert await p.errores() == []


def test_a_closed_buffer_is_one_cable_to_each_buffer_it_goes_to(mundo):
    asyncio.run(_recorrido(mundo))
