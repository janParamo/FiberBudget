"""Arrastre real con el ratón de un hilo a otro: sin tooltip encima y la conexión se crea."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

TT_OCULTO = "document.getElementById('mu-tooltip').hidden"


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.capa.find('.puerto').length > 2", 15)
        pts = await p.evaluar("""(() => { const st = window.EditorMufa._st, r = st.stage.container().getBoundingClientRect();
          return st.capa.find('.puerto').filter((c) => String(c.getAttr('puerto')).startsWith('h:')).slice(0, 40).map((c) => { const a = c.getAbsolutePosition(); return [c.getAttr('puerto'), Math.round(r.left + a.x), Math.round(r.top + a.y)]; }); })()""")
        a = pts[0]
        b = next(x for x in pts if abs(x[1] - a[1]) > 150)
        await p.mover(a[1], a[2])
        assert await p.evaluar(TT_OCULTO) is False                       # hovering: the tooltip of the fibre
        await p.enviar("Input.dispatchMouseEvent", type="mousePressed", x=a[1], y=a[2], button="left", clickCount=1)
        assert await p.evaluar("!!window.EditorMufa._st.arrastre") and await p.evaluar(TT_OCULTO)
        for i in range(1, 11):
            await p.mover(a[1] + (b[1] - a[1]) * i / 10, a[2] + (b[2] - a[2]) * i / 10)
        assert await p.evaluar(TT_OCULTO)                                # over the target: still none
        assert await p.evaluar("!!window.EditorMufa._st.arrastre.linea.getParent()")   # the dashed line is still on the canvas (a redraw did not destroy it)
        await p.enviar("Input.dispatchMouseEvent", type="mouseReleased", x=b[1], y=b[2], button="left", clickCount=1)
        assert await p.evaluar("window.EditorMufa._st.conexiones.size") == 1


def test_real_mouse_drag_between_fibres_has_no_tooltip(mundo):
    asyncio.run(_recorrido(mundo))


async def _suelta_fuera(mundo_):
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.capa.find('.puerto').length > 2", 15)
        a = await p.evaluar("""(() => { const st = window.EditorMufa._st, r = st.stage.container().getBoundingClientRect(), c = st.capa.find('.puerto')[0], q = c.getAbsolutePosition();
          return [Math.round(r.left + q.x), Math.round(r.top + q.y)]; })()""")
        await p.enviar("Input.dispatchMouseEvent", type="mousePressed", x=a[0], y=a[1], button="left", clickCount=1)
        assert await p.evaluar("!!window.EditorMufa._st.arrastre")
        await p.mover(a[0], 5)                                           # out of the canvas, over the page's toolbar
        await p.enviar("Input.dispatchMouseEvent", type="mouseReleased", x=a[0], y=5, button="left", clickCount=1)
        assert await p.evaluar("window.EditorMufa._st.arrastre") is None   # no line left hanging
        await p.enviar("Input.dispatchMouseEvent", type="mousePressed", x=a[0], y=a[1], button="left", clickCount=1)
        assert await p.evaluar("!!window.EditorMufa._st.arrastre")       # and the next drag starts normally
        await p.enviar("Input.dispatchMouseEvent", type="mouseReleased", x=a[0], y=a[1], button="left", clickCount=1)


def test_a_drag_released_outside_the_canvas_does_not_get_stuck(mundo):
    asyncio.run(_suelta_fuera(mundo))
