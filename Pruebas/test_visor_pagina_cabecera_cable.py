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
