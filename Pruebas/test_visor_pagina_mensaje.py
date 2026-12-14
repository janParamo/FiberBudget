"""El aviso flotante del visor: empieza oculto y vacío (sin un «Cargando…» de fábrica) y un aviso «cargando» que nadie reemplaza se quita solo."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


async def _recorrido():
    async with pagina_edge(1366, 768, api=crear_api_prueba()) as p:
        await p.esperar("window.visor && window.visor.mensaje", 45)
        # the first notice of the page goes away by itself; run the page's own clock fast to see it
        await p.evaluar("""(() => { window.__relojes = []; const original = window.setTimeout;
          window.setTimeout = (f, ms, ...a) => { window.__relojes.push([f, ms]); return original(f, ms, ...a); }; return true; })()""")
        await p.evaluar("window.visor.mensaje('Cargando el esquema…', 'cargando'); true")
        assert await p.evaluar("document.getElementById('spinner').hidden") is False
        espera = await p.evaluar("window.__relojes.filter(([f, ms]) => ms >= 30000 && ms <= 60000).length")
        assert espera == 1                                                    # a «cargando» notice has its own limit: it does not stay for ever
        await p.evaluar("window.__relojes.find(([f, ms]) => ms >= 30000)[0](); true")
        assert await p.evaluar("document.getElementById('mensaje').classList.contains('oculto')") is True
        # the next notice shows again
        await p.evaluar("window.visor.mensaje('Listo', 'ok'); true")
        assert await p.evaluar("document.getElementById('mensaje').classList.contains('oculto')") is False
        assert await p.errores() == []


def test_a_loading_notice_nobody_replaces_goes_away():
    asyncio.run(_recorrido())


async def _en_ventana_aparte():
    async with pagina_edge(1100, 760, api=crear_api_prueba(), consulta="#ventana=mufa&nombre=MF&id=1") as p:
        await p.esperar("window.visor && window.visor.mensaje", 45)
        await p.evaluar("""(() => { window.__relojes = []; const original = window.setTimeout;
          window.setTimeout = (f, ms, ...a) => { window.__relojes.push([f, ms]); return original(f, ms, ...a); }; return true; })()""")
        # an «ok» notice (e.g. «En continuidad: hilos 13-48») also goes away in a window of its own
        await p.evaluar("window.visor.mensaje('En continuidad: hilos 13-48', 'ok'); true")
        assert await p.evaluar("window.__relojes.filter(([f, ms]) => ms === 7000).length") == 1
        await p.evaluar("window.__relojes.find(([f, ms]) => ms === 7000)[0](); true")
        assert await p.evaluar("document.getElementById('mensaje').classList.contains('oculto')") is True
        # an error stays there: the diagram window has nothing else to show
        await p.evaluar("window.__relojes = []; window.visor.mensaje('Fallo', 'error'); true")
        assert await p.evaluar("window.__relojes.filter(([f, ms]) => ms === 12000).length") == 0


def test_an_ok_notice_goes_away_in_a_window_of_its_own():
    asyncio.run(_en_ventana_aparte())
