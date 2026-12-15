"""Editor de mufa: la cinta tiene el mismo alto en las cinco pestañas y solo dos tamaños de botón (grande 66×66, pequeño de 22 de alto); la cabecera solo
lleva el nombre de la mufa (más maximizar y cerrar); «N cambios sin guardar» está en el pie; la leyenda se abre flotando sin cambiar el alto; en pantallas
pequeñas los botones pequeños se quedan con el icono. En la página real, tema claro y oscuro."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

PESTANAS = ["inicio", "conexiones", "clientes", "vista", "visio"]
# height of the ribbon, and the size of every visible button in it
MEDIR = """(() => { const c = document.querySelector('#modal-mufa .mu-cinta');
  const b = [...c.querySelectorAll('.rb-panel:not([hidden]) .rb-btn')].filter((x) => x.offsetParent).map((x) => { const r = x.getBoundingClientRect();
    return [x.id || x.dataset.muAlinear, Math.round(r.width), Math.round(r.height), x.classList.contains('rb-p')]; });
  const l = [...c.querySelectorAll('.rb-panel:not([hidden]) select')].filter((x) => x.offsetParent).map((x) => Math.round(x.getBoundingClientRect().height));
  return { alto: Math.round(c.getBoundingClientRect().height), botones: b, listas: l }; })()"""


async def _recorrido(mundo_, ancho):
    con, admin, proy, ids = mundo_
    async with pagina_edge(ancho, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.cables.length > 0", 15)
        # the header: the name of the mufa, maximise and close; nothing else
        cab = await p.evaluar("[...document.querySelector('#modal-mufa .mu-cabecera').children].filter((x) => x.offsetParent).map((x) => x.id)")
        assert cab == ["mu-titulo", "mu-max", "mu-cerrar"]
        assert await p.evaluar("document.getElementById('mu-titulo').textContent") == "MF Dos"
        assert await p.evaluar("!!document.getElementById('mu-cambios').closest('.mu-pie')") is True
        assert await p.evaluar("document.getElementById('mu-vecinas') === null && document.getElementById('mu-migas') === null") is True
        altos = set()
        for k in PESTANAS:
            await p.evaluar("document.querySelector('#modal-mufa [data-rb-pestana=%s]').click(); true" % k)
            m = await p.evaluar(MEDIR)
            altos.add(m["alto"])
            for nombre, w, h, chico in m["botones"]:
                if chico:
                    assert h == 22, (k, nombre, w, h)
                else:
                    assert (w, h) in ((66, 66), (58, 66)), (k, nombre, w, h)              # 58 wide on small screens
            assert all(h == 22 for h in m["listas"]), (k, m["listas"])
            if ancho < 1100:                                                               # small screens: the small buttons keep their icon only
                assert all(w <= 26 for _, w, _, chico in m["botones"] if chico), (k, m["botones"])
        assert len(altos) == 1 and altos.pop() <= 96, altos                                   # one height for every tab, and a small one
        # «Acometida» lives in Clientes only
        assert await p.evaluar("document.getElementById('mu-acometida').closest('[data-rb-panel]').dataset.rbPanel") == "clientes"
        assert await p.evaluar("document.getElementById('mu-aparte').closest('[data-rb-panel]').dataset.rbPanel") == "vista"
        # the legend floats: the ribbon keeps its height; a click elsewhere closes it
        await p.evaluar("document.querySelector('#modal-mufa [data-rb-pestana=vista]').click(); document.getElementById('mu-leyenda').click(); true")
        assert await p.evaluar("document.getElementById('mu-leyenda-panel').hidden") is False
        assert (await p.evaluar(MEDIR))["alto"] == m["alto"]
        assert "Splitter primario" in await p.evaluar("document.getElementById('mu-leyenda-panel').innerText")
        for tema in ("claro", "oscuro"):
            await p.evaluar("(() => { document.body.classList.toggle('tema-oscuro', %s); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()" % ("true" if tema == "oscuro" else "false"))
            if os.environ.get("CAPTURAS"):
                await asyncio.sleep(0.6)                                                       # the theme fades in
                await p.captura(os.path.join(tempfile.gettempdir(), f"cinta_{ancho}_{tema}.png"))
                await p.evaluar("document.getElementById('mu-leyenda').click(); document.querySelector('#modal-mufa [data-rb-pestana=inicio]').click(); true")
                await asyncio.sleep(0.3)
                await p.captura(os.path.join(tempfile.gettempdir(), f"cinta_{ancho}_{tema}_inicio.png"))
                await p.evaluar("document.querySelector('#modal-mufa [data-rb-pestana=vista]').click(); document.getElementById('mu-leyenda').click(); true")
        await p.evaluar("document.getElementById('mu-titulo').click(); true")
        assert await p.evaluar("document.getElementById('mu-leyenda-panel').hidden") is True
        assert await p.errores() == []


@pytest.mark.parametrize("ancho", [1366, 1000])
def test_the_ribbon_of_the_mufa_is_compact_and_uniform(mundo, ancho):
    asyncio.run(_recorrido(mundo, ancho))
