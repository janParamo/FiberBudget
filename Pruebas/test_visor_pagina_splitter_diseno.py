"""Editor de mufa: el splitter es una tarjeta (banda con su nombre, triángulo con degradado, salidas numeradas en círculos) y sigue el tema claro / oscuro;
los puertos siguen donde estaban (entrada en x 0, salidas en x 106). En la página real."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import mufa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    mufa.guardar(con, admin, mufa_id=ids["b"], cambios={"splitters": [{"id": "a", "nombre": "spl 1:16", "salidas": 16}, {"id": "b", "nombre": "SPL SECUNDARIO 1/8", "salidas": 8}]})
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.splitters.size === 2", 15)
        info = await p.evaluar("""(() => { const st = window.EditorMufa._st, s = [...st.splitters.values()][0];
          const e = st.puertos.get('s:' + s.id + ':entrada:1'), o = st.puertos.get('s:' + s.id + ':salida:16');
          return [e.dx, o.dx, st.capa.find('Circle').filter((c) => c.getAttr('puerto') && c.getAttr('puerto').includes(':salida:')).length]; })()""")
        assert info[0] == 0 and info[1] == 106 and info[2] == 24                                 # ports where they were; 16 + 8 outputs, each a numbered circle
        assert await p.evaluar("window.EditorMufa._st.capa.find('Line').some((l) => l.closed() && l.fillLinearGradientColorStops())") is True
        await p.evaluar("(() => { const st = window.EditorMufa._st; [...st.splitters.values()].forEach((x, i) => { x.x = 700 + i * 150; x.y = 80; }); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()")
        for tema in ("claro", "oscuro"):
            await p.evaluar("(() => { document.body.classList.toggle('tema-oscuro', %s); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()" % ("true" if tema == "oscuro" else "false"))
            if os.environ.get("CAPTURAS"):
                await p.captura(os.path.join(tempfile.gettempdir(), f"splitter_{tema}.png"))
        assert await p.errores() == []


def test_the_splitter_is_a_card_with_a_band_and_numbered_outputs(mundo):
    asyncio.run(_recorrido(mundo))
