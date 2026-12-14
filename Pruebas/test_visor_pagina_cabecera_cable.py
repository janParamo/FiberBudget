"""Editor de mufa: la tarjeta de cada cable se nombra «mufa abierta – mufa del otro extremo», lleva una banda de cabecera con el signo de la mufa y una línea
divisoria sobre los buffers; el lienzo sigue el tema claro / oscuro. En la página real."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

TEXTOS = "window.EditorMufa._st.capa.find('Text').filter((t) => t.name() === 'cabecera').map((t) => t.text())"


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.cables.length >= 2", 15)
        nombres = await p.evaluar(TEXTOS)
        assert any(t.startswith("MF Dos – ") and "|" not in t for t in nombres), nombres        # short names: this mufa – the other end
        assert not any("|" in t and "MF Dos" in t for t in nombres)                            # no more «cable | origin | destination | hilos»
        assert await p.evaluar("window.EditorMufa._st.capa.find('Path').length") >= 2          # the sign of the mufa on each head
        fondo = lambda: p.evaluar("getComputedStyle(document.getElementById('mu-lienzo')).backgroundColor")
        for tema, esperado in (("claro", "rgb(255, 255, 255)"), ("oscuro", "rgb(0, 43, 54)")):
            await p.evaluar("(() => { document.body.classList.toggle('tema-oscuro', %s); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()" % ("true" if tema == "oscuro" else "false"))
            assert await fondo() == esperado
            marco = await p.evaluar("window.EditorMufa._st.capa.find('.marco')[0].fill()")
            assert marco == ("#073642" if tema == "oscuro" else "#ffffff")
            if os.environ.get("CAPTURAS"):
                await p.captura(os.path.join(tempfile.gettempdir(), f"cabecera_{tema}.png"))
        assert await p.errores() == []


def test_the_cable_card_has_a_short_name_a_head_band_and_follows_the_theme(mundo):
    asyncio.run(_recorrido(mundo))


async def _gemelos(mundo_):
    """Several cables between the same two mufas: different sizes → the size goes in the name; the same size → another colour each."""
    con, admin, proy, ids = mundo_
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.cables.length >= 2", 15)
        # the pair logic on its own
        r = await p.evaluar("""(() => { const g = window.Redes.gemelos([{id: 1, hilos: 12, a: 1, b: 2}, {id: 2, hilos: 12, a: 2, b: 1}, {id: 3, hilos: 24, a: 1, b: 2}, {id: 4, hilos: 12, a: 1, b: 3}], (c) => [c.a, c.b]);
          return [[1, 2, 3, 4].map((i) => g.get(i).indice), g.get(1).juntos, g.get(1).tamanos, g.get(4).juntos, g.get(4).tamanos]; })()""")
        assert r == [[0, 1, 0, 0], 3, True, 1, False]
        c12 = {"hilos": 12, "color": "#1f6feb"}
        colores = await p.evaluar("[0, 1, 2].map((i) => window.Redes.colorCable(%s, i))" % json_(c12))
        assert len(set(colores)) == 3 and colores[0] == "#00acc1"                              # the first keeps the colour of its size, the others differ from it and from each other
        # in the editor: a second cable of the same two mufas, bigger → both names carry the size; the same size → no suffix, different band colour
        await p.evaluar("""(() => { const st = window.EditorMufa._st, c = st.cables.find((x) => x.clase !== 'acometida');
          st.cables.push({ ...JSON.parse(JSON.stringify(c)), id: c.id + 1000, hilos: (c.hilos || 12) + 12, nombre: 'Otro', x: null, y: null });
          document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()""")                    # the redraw
        nombres = await p.evaluar(TEXTOS)
        assert sum(1 for t in nombres if t.startswith("MF Dos – MF Uno") or " h" in t) >= 2 and all(" h" in t for t in nombres if t.startswith("MF Dos – MF Uno · ")), nombres
        base = await p.evaluar("window.EditorMufa._st.cables.find((x) => x.clase !== 'acometida').otro.nombre")
        con_tamano = [t for t in nombres if t.startswith("MF Dos – %s · " % base)]
        assert len(con_tamano) == 2 and len({t.split(" · ")[1] for t in con_tamano}) == 2, nombres                 # the two sizes are in the names
        await p.evaluar("""(() => { const st = window.EditorMufa._st, c = st.cables.find((x) => x.clase !== 'acometida');
          st.cables.push({ ...JSON.parse(JSON.stringify(c)), id: c.id + 2000, nombre: 'Gemelo', x: null, y: null });
          document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()""")
        bandas = await p.evaluar("window.EditorMufa._st.capa.find('Rect').filter((r) => r.name() === 'cabecera' && r.height() === 46).map((r) => r.fill())")
        assert len(bandas) >= 3 and len(set(bandas)) >= 3, bandas                                              # the cables with the same size get different colours
        assert await p.errores() == []


def json_(x):
    import json
    return json.dumps(x)


def test_cables_between_the_same_two_mufas_are_told_apart(mundo):
    asyncio.run(_gemelos(mundo))
