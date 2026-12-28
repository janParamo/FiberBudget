"""Paso 2 de la mejora visual: el tema oscuro del visor con los colores de las pantallas de entrada (paginas/tema.css) y el ícono D arriba del menú;
el tema claro conserva los suyos. Página real (Edge sin ventana, arnes_pagina.py)."""
import asyncio

import pytest

from arnes_pagina import hay_edge, pagina_edge

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def test_dark_theme_uses_the_login_colours_and_the_menu_shows_the_icon():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar("window.Tema && document.getElementById('menu-lateral')", 20)
            await p.evaluar("Tema.elegir('oscuro'); true")
            var = "getComputedStyle(document.body).getPropertyValue('%s').trim()"
            assert await p.evaluar(var % "--primario") == "#2f80ff"
            assert await p.evaluar(var % "--fb-celeste") == "#19b5ff"
            assert await p.evaluar(var % "--texto") == "#eaf1ff"
            assert await p.evaluar("document.querySelector('#menu-lateral svg.menu-logo').getAttribute('aria-label')") == "Fiber Budget"
            assert await p.evaluar("document.querySelector('#menu-lateral svg.menu-logo').getBoundingClientRect().width") == 28
            await p.evaluar("Tema.elegir('claro'); true")
            assert await p.evaluar(var % "--primario") == "#2563eb"          # the light theme keeps its colours
            assert await p.errores() == []

    asyncio.run(recorrido())
