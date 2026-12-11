"""Botón «📍 Clientes» de Mis lugares: escanea el KMZ y deja COORDENADA CLIENTES (una carpeta por ciudad), en la página real (Edge sin ventana)."""
import asyncio

import pytest

from arnes_pagina import hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_coordenadas_clientes import _arbol
from visor_rutas import coordenadas_clientes as cc, kmz_capas
from visor_rutas.redes import usuarios

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")




def test_boton_genera_carpeta_por_ciudad(con_redes, monkeypatch):
    arbol, capa = _arbol()
    monkeypatch.setattr(kmz_capas, "asegurar", lambda *a, **k: arbol)
    monkeypatch.setattr(cc, "cargar_capa", capa)
    usuarios.identificar(con_redes, usuario_windows="jgutierrez")

    async def ir():
        async with pagina_edge(1366, 768, con=con_redes) as p:
            await p.esperar("window.MisLugares && window.MisLugares.estado", 45)
            await p.esperar("document.querySelector('[data-ml-coord]')", 20)
            await p.evaluar("document.querySelector('[data-ml-coord]').click(); true")
            await p.esperar("window.MisLugares.estado.elementos === 4", 20)
            filas = await p.evaluar("[...document.querySelectorAll('#lg-filas .lg-fila[data-ext]')].map(f => f.innerText.trim().replace(/\\s+/g, ' '))")
            assert any("COORDENADA CLIENTES" in f for f in filas)
            # the map is not saturated: far away nothing, close the points, very close also their names
            cuenta = "[document.querySelectorAll('.leaflet-mlPuntos-pane .leaflet-marker-icon').length, document.querySelectorAll('.ml-etiqueta').length]"
            for zoom, esperado in ((12, [0, 0]), (17, [3, 0]), (18, [3, 3])):
                await p.evaluar(f"window.visor.mapa.setView([12.0015, -86.0015], {zoom}, {{animate: false}}); true")
                await p.esperar(f"JSON.stringify({cuenta}) === '{esperado}'.replace(' ', '')", 10)
            assert await p.errores() == []
    asyncio.run(ir())


def test_menu_aplicar_a_la_red_abre_la_ventana_con_las_carpetas_de_la_red(con_redes, monkeypatch):
    arbol, capa = _arbol()
    monkeypatch.setattr(kmz_capas, "asegurar", lambda *a, **k: arbol)
    monkeypatch.setattr(cc, "cargar_capa", capa)
    admin = usuarios.identificar(con_redes, usuario_windows="jgutierrez")
    from visor_rutas.redes import lugares
    carpeta = lugares.guardar_carpeta(con_redes, admin, nombre="Mis cosas")["id"]

    async def ir():
        async with pagina_edge(1366, 768, con=con_redes) as p:
            await p.esperar("window.MisLugares && window.MisLugares.estado", 45)
            await p.esperar(f"document.querySelector('[data-ml=\"c:{carpeta}\"]')", 20)
            await p.evaluar(f"""(() => {{ const f = document.querySelector('[data-ml="c:{carpeta}"]'); const r = f.getBoundingClientRect();
              f.dispatchEvent(new MouseEvent('contextmenu', {{bubbles: true, cancelable: true, clientX: r.left + 60, clientY: r.top + 8}})); return true; }})()""")
            await p.esperar("document.querySelector('.ml-menu')", 5)
            await p.evaluar("([...document.querySelectorAll('.ml-menu li')].find(li => li.innerText.startsWith('Aplicar a la red de IDEAY'))).click(); true")
            await p.esperar("document.getElementById('ml-red') && !document.getElementById('ml-red').hidden", 10)
            assert await p.evaluar("document.querySelectorAll('#ml-red-lista option').length") == len(arbol["carpetas"])
            assert await p.errores() == []
    asyncio.run(ir())
