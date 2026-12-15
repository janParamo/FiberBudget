"""Editor de mufa: una conexión entre dos tarjetas de cable puestas una encima de otra (los dos puertos miran al mismo lado) rodea por fuera de las tarjetas,
en la vista de curvas y en la de ángulos rectos, a la derecha o a la izquierda según miren los puertos. En la página real."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import continuidad, mufa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

# the cards stacked: same x, one under the other; `izq` true: both on the left column (their ports face right), false: on the right (they face left)
APILAR = """(() => { const st = window.EditorMufa._st;
  document.getElementById('mu-plegar').click();                                          // closed buffers, as in the real mufa
  let y = 40; st.cables.forEach((c) => { c.x = 260; c.y = y; c.espejo = (c.lado === 'entrada') !== %s; });
  document.getElementById('mu-hilos-vista').value = %r; document.getElementById('mu-hilos-vista').dispatchEvent(new Event('change'));
  st.cables.forEach((c) => { c.y = y; const g = st.capa.find('.cable').find((x) => x.getAttr('obj').id === c.id); y += g.getClientRect({ relativeTo: st.capa }).height + 60; });
  document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()"""
# the drawn connection and the edges of the cards as they are drawn (header and its button included)
MEDIR = """(() => { const st = window.EditorMufa._st, l = st.capaLineas.children.find((x) => !['banda', 'luz'].includes(x.name()) && x.points().length >= 8);
  const r = st.capa.find('.cable').map((g) => g.getClientRect({ relativeTo: st.capa }));
  return { puntos: l.points(), bezier: !!l.bezier(), derecha: Math.max(...r.map((x) => x.x + x.width)), izquierda: Math.min(...r.map((x) => x.x)) }; })()"""


def _medio_bezier(p):
    """x of the cubic Bézier at t = 0.5 (where it goes furthest out)."""
    return 0.125 * p[0] + 0.375 * p[2] + 0.375 * p[4] + 0.125 * p[6]


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    c = {x["nombre"]: x["id"] for x in mufa.leer(con, admin, mufa_id=ids["b"])["cables"]}
    continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="1")
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.conexiones.size === 1", 15)
        for izq in (True, False):
            for vista in ("sueltos", "rectos"):
                await p.evaluar(APILAR % ("true" if izq else "false", vista))
                r = await p.evaluar(MEDIR)
                pts = r["puntos"]
                if vista == "sueltos":
                    assert r["bezier"] and len(pts) == 8
                    fuera = [pts[2], pts[4], _medio_bezier(pts)]
                else:
                    fuera = [pts[4], pts[6]]                                                   # the vertical segment
                if izq:                                                                        # clear of the cards, not brushing their edge
                    assert min(fuera) > r["derecha"] + 20, (vista, pts, r["derecha"])
                else:
                    assert max(fuera) < r["izquierda"] - 20, (vista, pts, r["izquierda"])
                if os.environ.get("CAPTURAS"):
                    await p.captura(os.path.join(tempfile.gettempdir(), f"apiladas_{'izq' if izq else 'der'}_{vista}.png"))
        assert await p.errores() == []


def test_a_connection_between_stacked_cards_goes_round_them(mundo):
    asyncio.run(_recorrido(mundo))
