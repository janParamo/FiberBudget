"""Paso 2 de la mejora visual: las herramientas del mapa en una columna a la derecha (maqueta «C»), con «Dibujar» y «Más» como menús, los chips
«Comandos» y estado en la esquina, y sin la franja de abajo ni el polígono. Página real (Edge sin ventana, arnes_pagina.py)."""
import asyncio

import pytest

from arnes_pagina import hay_edge, pagina_edge, se_cruzan

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

LISTO = "window.visor && window.visor.mapa && window.BarraHerramientas && document.querySelector('#barra-herramientas [data-bh]')"
VISIBLES = "[...document.querySelectorAll('%s')].filter(b => b.offsetParent !== null).map(b => b.dataset.bh)"


def test_the_tools_are_a_column_on_the_right_and_the_bottom_strip_is_gone():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar(LISTO, 20)
            assert await p.evaluar("[...document.querySelectorAll('#barra-herramientas > [data-bh]')].map(b => b.dataset.bh)") == \
                ["mano", "medir", "dibujar", "red", "cable", "ruta-mano", "mas"]
            assert await p.evaluar("document.getElementById('barra')") is None
            cajas = await p.cajas(col="#herramientas", mapa="#mapa")
            assert cajas["mapa"]["x"] + cajas["mapa"]["w"] - (cajas["col"]["x"] + cajas["col"]["w"]) < 24 and cajas["col"]["w"] <= 56
            assert await p.evaluar("!!document.querySelector('#esquina-mapa #abrir-paleta') && !!document.querySelector('#esquina-mapa #estado-modo')")
            assert await p.evaluar("document.querySelector('[data-bh=poligono]')") is None
            assert await p.errores() == []

    asyncio.run(recorrido())


def test_nothing_of_the_old_strip_is_lost():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar(LISTO, 20)
            await p.clic_en("#barra-herramientas > [data-bh=mas]")
            await p.esperar("document.querySelector('#bh-menu-mas:not([hidden])')", 5)
            assert await p.evaluar(VISIBLES % "#bh-menu-mas [data-bh]") == ["importar", "masivas", "recientes", "captura", "borrar-medidas", "limpiar", "postes"]
            await p.clic_en("#barra-herramientas > [data-bh=dibujar]")
            await p.esperar("document.querySelector('#bh-menu-dibujar:not([hidden])') && document.querySelector('#bh-menu-mas[hidden]')", 5)
            assert await p.evaluar(VISIBLES % "#bh-menu-dibujar [data-bh]") == ["marca", "ruta"]
            await p.evaluar("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); true")
            await p.esperar("document.querySelector('#bh-menu-dibujar[hidden]')", 5)
            # the command palette (Ctrl+K) still finds every tool by its name; the polygon is gone
            buscar = ("(() => { const c = document.getElementById('paleta-campo'); c.value = '%s'; c.dispatchEvent(new Event('input')); "
                      "return document.getElementById('paleta-lista').innerText; })()")
            await p.evaluar("Paleta.abrir(); true")
            assert "Nada con" in await p.evaluar(buscar % "polígono")
            assert "Medir" in await p.evaluar(buscar % "medir")
            for texto in ("Captura", "Importar", "Coordenadas masivas", "Ruta a mano", "Mufa", "Cable"):
                assert "Nada con" not in await p.evaluar(buscar % texto), texto
            assert await p.errores() == []

    asyncio.run(recorrido())


def test_guest_keeps_what_it_had_and_not_the_drawing_tools():
    """Today a guest had Ruta a mano, Captura, Recientes, Borrar medidas and Quitar ruta (in the strip) but none of the drawing tools, Medir included."""
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar(LISTO, 20)
            await p.evaluar("document.body.classList.add('es-guest'); true")
            assert await p.evaluar(VISIBLES % "#barra-herramientas > [data-bh]") == ["mano", "ruta-mano", "mas"]
            await p.clic_en("#barra-herramientas > [data-bh=mas]")
            await p.esperar("document.querySelector('#bh-menu-mas:not([hidden])')", 5)
            assert await p.evaluar(VISIBLES % "#bh-menu-mas [data-bh]") == ["recientes", "captura", "borrar-medidas", "limpiar"]

    asyncio.run(recorrido())


def test_capture_mode_hides_the_column_corner_and_panel():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar(LISTO, 20)
            await p.evaluar("document.body.classList.add('modo-captura'); true")
            for sel in ("#herramientas", "#esquina-mapa", "#panel-herramienta"):
                assert await p.evaluar(f"getComputedStyle(document.querySelector('{sel}')).display") == "none", sel

    asyncio.run(recorrido())


def test_at_1280_px_column_zoom_corner_and_search_do_not_overlap():
    async def recorrido():
        async with pagina_edge(1280, 720) as p:
            await p.esperar(LISTO, 20)
            cajas = await p.cajas(col="#herramientas", zoom=".leaflet-control-zoom", esquina="#esquina-mapa", buscador="#buscador")
            nombres = list(cajas)
            for i, a in enumerate(nombres):
                for b in nombres[i + 1:]:
                    assert not se_cruzan(cajas[a], cajas[b]), (a, b, cajas[a], cajas[b])

    asyncio.run(recorrido())
