"""Medir en el mapa (paso 2): el panel de abajo al centro muestra solo el total y el total con reserva, y los dos siguen al mouse mientras se mide;
sin etiquetas de tramo, sin «Mis medidas» en el Resumen y sin el presupuesto pesado. Página real (Edge sin ventana, arnes_pagina.py) con `medir_ruta`
simulado."""
import asyncio
import json

import pytest

from arnes_pagina import hay_edge, pagina_edge

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

MEDICION = {"distancia_m": 410.5, "metraje_final_m": 520.25, "reserva_m": 109.75, "tipo_cable": "Flat", "umbral_m": 600,
            "postes": {"existentes": 2, "nuevos": 6, "requeridos": 8, "separacion_m": 50, "giros": 1},
            "supuestos": {"servicio": "Residencial", "ancho_de_banda": "10 Mbps", "conexiones_nuevas": 1, "mufas_intervenidas": 0},
            "avisos": []}
STUBS = """
window.__pesadas = 0;
window.__stubs.medir_ruta = (puntos, conTotal) => {
  window.__puntosMedidos = puntos.length;
  if (conTotal) window.__pesadas++;
  return {ok: true, medicion: %s};
};
true""" % json.dumps(MEDICION)
LISTA = "window.MedicionTotal && window.Metraje && window.pywebview && document.querySelector('#barra-herramientas > [data-bh=medir]')"
TECLA = "document.dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true})); true"


async def _metros(p, sel):
    """The number of «1,234.5 m» in the element, or None."""
    texto = await p.evaluar(f"(document.querySelector('{sel}') || {{}}).textContent || ''")
    import re
    m = re.search(r"([\d,]+(?:\.\d+)?)\s*m", texto)
    return float(m.group(1).replace(",", "")) if m else None


async def _empezar(p):
    await p.esperar(LISTA, 20)
    await p.evaluar(STUBS)
    await p.clic_en("#barra-herramientas > [data-bh=medir]")
    await p.esperar("!document.getElementById('panel-herramienta').hidden && document.getElementById('ph-total')", 5)


def test_measuring_shows_only_the_total_and_the_final_length_and_follows_the_mouse():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await _empezar(p)
            assert await _metros(p, "#ph-total") == 0
            await p.clic(800, 380)
            await asyncio.sleep(0.5)                      # two quick clicks would be a double click
            # the mouse moves, no click: the total follows it, and the final length with it
            await p.mover(1000, 380)
            await asyncio.sleep(0.3)
            total = await _metros(p, "#ph-total")
            assert total and total > 0
            final = await p.evaluar("Metraje.final(window.visor.medicionEnCurso())")
            assert final and final > total
            assert await p.evaluar("document.getElementById('ph-final').textContent") == "con reserva " + await p.evaluar("window.visor.metros(%r)" % final)
            texto = await p.evaluar("document.getElementById('panel-herramienta').innerText")
            assert "Tramo" not in texto and "punto" not in texto and "Enter" not in texto, texto
            await p.mover(1100, 380)
            await asyncio.sleep(0.3)
            assert await _metros(p, "#ph-total") > total                                       # further away, more meters
            await p.clic(1000, 380)
            await asyncio.sleep(0.5)
            await p.clic(1000, 300)
            await asyncio.sleep(0.5)
            await p.evaluar(TECLA % "Enter")
            await p.esperar("document.querySelector('.tooltip-medida')", 5)
            assert await p.evaluar("document.getElementById('panel-herramienta').hidden") is True
            assert await p.evaluar("window.__puntosMedidos") == 3
            assert await p.evaluar("document.querySelectorAll('.tooltip-tramo').length") == 0
            await p.esperar("document.querySelector('.tooltip-medida').innerText.includes('final 520 m')", 5)
            assert "Medida 1:" in await p.evaluar("document.querySelector('.tooltip-medida').innerText")
            await asyncio.sleep(2)
            assert await p.evaluar("window.__pesadas") == 0                                    # no heavy budget per measure any more
            assert await p.evaluar("document.querySelector('.medidas') === null")
            assert "Mis medidas" not in await p.evaluar("document.getElementById('tarjetas').innerText")
            assert "Mis medidas" not in await p.evaluar("document.querySelector('.leyenda').innerText")
            # the popup of the line: distance, final length and the buttons; no list of segments
            await p.evaluar("window.visor.abrirMedida(1); true")
            await p.esperar("document.querySelector('.leaflet-popup .popup')", 5)
            popup = await p.evaluar("document.querySelector('.leaflet-popup .popup').innerText")
            assert "Tramo" not in popup and "Copiar medida" in popup and "Borrar" in popup and "520" in popup, popup
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_measure_keys_and_panel_buttons_still_work():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await _empezar(p)
            botones = await p.evaluar("[...document.querySelectorAll('#ph-acciones [data-ph]')].map(b => b.dataset.ph)")
            assert botones == ["deshacer", "nueva-medida", "borrar-medidas"]
            for x in (700, 850, 1000):
                await p.clic(x, 380)
                await asyncio.sleep(0.5)
            # Backspace and the undo button each take a point back
            await p.evaluar(TECLA % "Backspace")
            assert await p.evaluar("window.visor.puntosMedicion()") == 2
            await p.clic_en("#ph-acciones [data-ph=deshacer]")
            assert await p.evaluar("window.visor.puntosMedicion()") == 1
            await p.clic(1000, 380)
            await asyncio.sleep(0.5)
            # N keeps the measure and starts another; so does the button
            await p.evaluar(TECLA % "n")
            assert await p.evaluar("window.visor.medidas") == 1 and await p.evaluar("window.visor.midiendo") is True
            await p.clic(700, 450)
            await asyncio.sleep(0.5)
            await p.clic(900, 450)
            await asyncio.sleep(0.5)
            await p.clic_en("#ph-acciones [data-ph=nueva-medida]")
            assert await p.evaluar("window.visor.medidas") == 2
            # a double click zooms the map and does not end the measure (and leaves no point behind)
            await p.clic(700, 520)
            await asyncio.sleep(0.5)
            zoom = await p.evaluar("window.visor.mapa.getZoom()")
            await p.clic(900, 300, n=2)
            await p.esperar("window.visor.mapa.getZoom() > %s" % zoom, 5)
            await asyncio.sleep(0.6)
            assert await p.evaluar("window.visor.midiendo") is True and await p.evaluar("window.visor.puntosMedicion()") == 1
            # the right click ends it
            await p.clic(1000, 520)
            await asyncio.sleep(0.5)
            await p.clic(1100, 560, boton="right")
            await p.esperar("window.visor.midiendo === false", 5)
            assert await p.evaluar("window.visor.medidas") == 3
            assert await p.evaluar("document.getElementById('panel-herramienta').hidden") is True
            # Esc cancels and hides the panel
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            await p.clic(800, 600)
            await p.evaluar(TECLA % "Escape")
            assert await p.evaluar("window.visor.midiendo") is False and await p.evaluar("window.visor.medidas") == 3
            assert await p.evaluar("document.getElementById('panel-herramienta').hidden") is True
            # the panel's delete button removes the measures, and so does «Más» › Borrar medidas
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            await p.clic_en("#ph-acciones [data-ph=borrar-medidas]")
            assert await p.evaluar("window.visor.medidas") == 0
            await p.evaluar(TECLA % "Escape")
            await p.clic_en("#barra-herramientas > [data-bh=medir]")
            await p.clic(800, 380)
            await asyncio.sleep(0.5)
            await p.clic(1000, 380)
            await asyncio.sleep(0.5)
            await p.evaluar(TECLA % "Enter")
            assert await p.evaluar("window.visor.medidas") == 1
            await p.herramienta("borrar-medidas")
            assert await p.evaluar("window.visor.medidas") == 0
            assert await p.errores() == []
    asyncio.run(recorrido())


def test_without_rules_the_panel_shows_only_the_total():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar(LISTA, 20)
            await p.evaluar("window.__stubs.reglas_metraje = () => ({ok: false, error: 'sin reglas'}); Metraje.cargar(window.pywebview.api)")
            await _empezar(p)
            await p.clic(800, 380)
            await asyncio.sleep(0.5)
            await p.mover(1000, 380)
            await asyncio.sleep(0.3)
            assert (await _metros(p, "#ph-total") or 0) > 0
            assert await p.evaluar("(() => { const f = document.getElementById('ph-final'); return !f || f.hidden || f.textContent === ''; })()") is True
            assert "NaN" not in await p.evaluar("document.getElementById('panel-herramienta').innerText")
            assert await p.errores() == []
    asyncio.run(recorrido())
