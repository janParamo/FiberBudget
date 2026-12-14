"""Al arrastrar un hilo para conectarlo, el aviso (tooltip) de los hilos no se pone encima del destino. En la página real."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.capa.find('.puerto').length > 2", 15)
        sobre = "(() => { const c = window.EditorMufa._st.capa.find('.puerto').find((x) => String(x.getAttr('puerto')).startsWith('h:')); c.fire('mouseenter', {evt: new MouseEvent('mouseenter')}); return document.getElementById('mu-tooltip').hidden; })()"
        assert await p.evaluar(sobre) is False                       # normally: the tooltip of the fibre
        await p.evaluar("window.EditorMufa._st.arrastre = {desde: 'x', linea: {destroy() {}}}; true")
        assert await p.evaluar(sobre) is True                        # dragging a connection: no tooltip
        await p.evaluar("window.EditorMufa._st.arrastre = null; true")
        assert await p.errores() == []


def test_no_tooltip_while_dragging_a_connection(mundo):
    asyncio.run(_recorrido(mundo))
