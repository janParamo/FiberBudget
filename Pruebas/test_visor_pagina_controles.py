"""Controles comunes del paso 2 (página real, Edge sin ventana): en medir, ruta a mano y editar ruta, clic pone un punto, Ctrl+clic nunca lo pone
(tampoco pegado a un poste) y Enter termina; ruta a mano muestra en el panel de abajo el total y el total con reserva; las demás herramientas
dicen en el panel, en una línea, qué hacer."""
import asyncio
import json

import pytest

from arnes_pagina import hay_edge, pagina_edge
from test_visor_pagina_fase1 import DATOS
from test_visor_pagina_fase3 import _esperar_carga, _plegar_secciones, mundo  # noqa: F401  (fixture)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

CTRL = 2
TECLA = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true})); true"
STUBS = """
window.__datos = %s; window.__ediciones = [];
window.__stubs.calcular = () => ({ok: true, datos: window.__datos, coordenada: '12.153000, -86.263000'});
window.__stubs.calcular_con_ruta = (lat, lon, pts, extra) => {
  window.__ediciones.push(pts.length);
  const d = JSON.parse(JSON.stringify(window.__datos));
  d.cliente = lat === null ? {lat: pts[pts.length - 1][0], lon: pts[pts.length - 1][1]} : {lat, lon};
  d.ruta.puntos = pts; d.ruta.manual = true; d.ruta.distancia_m = 410.5; d.ruta.metraje_final_m = 520.25;
  return {ok: true, datos: d, coordenada: d.cliente.lat.toFixed(6) + ', ' + d.cliente.lon.toFixed(6)};
};
window.__stubs.estimar_presupuesto = () => ({ok: false, error: 'sin presupuesto en esta prueba'});
window.__stubs.medir_ruta = () => ({ok: true, medicion: {metraje_final_m: 520.25}});
true""" % json.dumps(DATOS)


async def _pixel(p, lat, lon):
    return await p.evaluar("(() => { const m = window.visor.mapa, q = m.latLngToContainerPoint([%s, %s]), r = m.getContainer().getBoundingClientRect(); return [r.left + q.x, r.top + q.y]; })()" % (lat, lon))


async def _pagina_con_ruta(p):
    await p.esperar("window.EditarRuta && window.visor && window.visor.mapa && document.querySelector('#barra-herramientas')", 20)
    await p.evaluar(STUBS)
    await p.evaluar("document.getElementById('coord').value = '12.153, -86.263'; document.getElementById('generar').click(); true")
    await p.esperar("window.visor.datos", 15)
    await asyncio.sleep(0.5)


def test_ctrl_click_never_puts_a_point_when_measuring():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar("window.visor && window.visor.mapa && document.querySelector('#barra-herramientas')", 20)
            await p.evaluar(STUBS)
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            await p.clic(800, 380)
            await asyncio.sleep(0.5)
            await p.clic(1000, 380, modificadores=CTRL)
            await asyncio.sleep(0.5)
            await p.clic(1010, 385, modificadores=CTRL)
            await asyncio.sleep(0.5)
            assert await p.evaluar("window.visor.puntosMedicion()") == 1
            await p.evaluar(TECLA % "Enter")
            assert await p.evaluar("window.visor.medidas") == 0
            assert "cancelada" in await p.evaluar("document.getElementById('mensaje-texto').textContent")
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            await p.clic(800, 380)
            await asyncio.sleep(0.5)
            await p.clic(1000, 380)
            await asyncio.sleep(0.5)
            await p.evaluar(TECLA % "Enter")
            assert await p.evaluar("window.visor.medidas") == 1
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_ctrl_click_never_snaps_a_point_to_a_pole():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await _pagina_con_ruta(p)
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            x, y = await _pixel(p, *DATOS["postes_existentes"][0][1:])                     # a pole of the route: the magnet's place
            await p.clic(x + 3, y + 2, modificadores=CTRL)
            await asyncio.sleep(0.5)
            assert await p.evaluar("window.visor.puntosMedicion()") == 0
            await p.clic(x + 3, y + 2)                                                       # without Ctrl it does snap
            await asyncio.sleep(0.5)
            assert await p.evaluar("window.visor.puntosMedicion()") == 1
            await p.evaluar(TECLA % "Escape")
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_hand_route_uses_the_same_controls_and_the_panel():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await _pagina_con_ruta(p)
            await p.evaluar("window.visor.mapa.setView([12.20, -86.30], 16, {animate: false}); true")
            await asyncio.sleep(0.4)
            await p.herramienta("ruta-mano")
            await p.esperar("window.EditarRuta.modo === 'dibujar'", 5)
            await p.esperar("!document.getElementById('panel-herramienta').hidden", 5)
            assert await p.evaluar("document.getElementById('ph-total').textContent") == "—"
            await p.clic(600, 380)
            await asyncio.sleep(0.6)
            await p.clic(800, 380, modificadores=CTRL)                                    # Ctrl: no point
            await asyncio.sleep(0.6)
            assert await p.evaluar("window.__ediciones.length") == 0
            await p.clic(800, 420)
            await asyncio.sleep(0.6)
            await p.esperar("window.__ediciones.length >= 1", 5)
            assert await p.evaluar("window.__ediciones[window.__ediciones.length - 1]") == 2
            await p.esperar("document.getElementById('ph-total').textContent.includes('410')", 5)
            assert "520" in await p.evaluar("document.getElementById('ph-final').textContent")
            texto = await p.evaluar("document.getElementById('panel-herramienta').innerText")
            assert "Enter" not in texto and "Retroceso" not in texto, texto
            # the right click ends it (and the route stays, in editing mode)
            await p.clic(900, 420)
            await asyncio.sleep(0.6)
            await p.clic(950, 450, boton="right")
            await p.esperar("window.EditarRuta.modo === 'editar'", 5)
            # Enter ends the editing too
            await p.evaluar(TECLA % "Enter")
            await p.esperar("window.EditarRuta.modo === null", 5)
            await p.esperar("document.getElementById('panel-herramienta').hidden", 5)
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_enter_ends_editing_a_generated_route():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await _pagina_con_ruta(p)
            await p.evaluar("document.querySelector('[data-er=editar]').click(); true")
            await p.esperar("window.EditarRuta.modo === 'editar'", 5)
            assert await p.evaluar("!document.getElementById('panel-herramienta').hidden && document.getElementById('ph-total').textContent") == "—"
            await p.evaluar(TECLA % "Enter")
            await p.esperar("window.EditarRuta.modo === null && !window.EditarRuta._capa", 5)
            assert await p.evaluar("document.getElementById('panel-herramienta').hidden") is True
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_other_tools_show_a_one_line_help_in_the_panel(mundo):
    async def recorrido():
        con = mundo[0]
        async with pagina_edge(1366, 768, con=con) as p:
            await p.esperar("window.MisLugares && window.MisLugares.estado.listo && document.querySelector('#barra-herramientas')", 20)
            await _plegar_secciones(p)
            # (the cable's line is checked in test_visor_pagina_fase4.py: it needs two elements of the network first)
            for herramienta, palabra in (("marca", "clic en el mapa"), ("ruta", "cada punto")):
                await p.herramienta(herramienta)
                await p.esperar("document.getElementById('ph-ayuda')", 5)
                ayuda = await p.evaluar("document.getElementById('ph-ayuda').textContent")
                assert "·" not in ayuda and len(ayuda) <= 80 and palabra in ayuda and "Enter" not in ayuda and "Esc" not in ayuda, ayuda
                assert await p.evaluar("!document.getElementById('ph-total')") is True
                # Esc leaves a place; a route also opens its window at once, and its «Cancelar» ends the drawing
                await p.evaluar("(() => { const c = document.querySelector('#ml-dialogo:not([hidden]) #ml-d-cancelar'); if (c) c.click(); return true; })()")
                await p.evaluar(TECLA % "Escape")
                await p.esperar("document.getElementById('panel-herramienta').hidden", 5)
            # «Agregar a la red»: the five chips; Mufa and a click on the map open the mufa's window, as always
            await p.clic_en('#barra-herramientas > [data-bh="red"]')
            assert await p.evaluar("[...document.querySelectorAll('#panel-herramienta [data-chip]')].map(c => c.dataset.chip)") == ["nodo", "mufa", "poste", "cliente", "odf", "importar"]
            await p.clic_en('#panel-herramienta [data-chip="mufa"]')
            assert await p.evaluar("document.querySelectorAll('#panel-herramienta [data-chip]').length") == 6     # the chips stay
            await p.clic(700, 400)
            await p.esperar("document.getElementById('ml-dialogo') && !document.getElementById('ml-dialogo').hidden", 10)
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_a_route_of_my_places_uses_the_same_controls(mundo):
    """Mis lugares › Ruta: Ctrl+click puts no point, the right click ends it (and opens no menu)."""
    async def recorrido():
        async with pagina_edge(1366, 768, con=mundo[0]) as p:
            await p.esperar("window.MisLugares && window.MisLugares.estado.listo && document.querySelector('#barra-herramientas')", 20)
            await _plegar_secciones(p)
            await p.herramienta("ruta")
            await p.esperar("document.getElementById('ml-dialogo') && !document.getElementById('ml-dialogo').hidden", 10)
            linea = "(window.visor.mapa.pm.Draw.Line._layer ? window.visor.mapa.pm.Draw.Line._layer.getLatLngs().length : 0)"
            await p.clic(640, 300)
            await asyncio.sleep(0.5)
            await p.clic(760, 380, modificadores=CTRL)
            await asyncio.sleep(0.5)
            assert await p.evaluar(linea) == 1
            await p.clic(760, 380)
            await asyncio.sleep(0.5)
            assert await p.evaluar(linea) == 2
            await p.clic(800, 420, boton="right")
            await p.esperar("!!window.MisLugares._ml.trabajo.capa", 5)                       # the shape is done
            assert await p.evaluar("window.MisLugares._ml.trabajo.capa.getLatLngs().length") == 2
            assert await p.evaluar("document.getElementById('menu').hidden") is True
            assert await p.evaluar("window.MisLugares.trazando") is False
            assert await p.errores() == []
    asyncio.run(recorrido())
