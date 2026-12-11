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
            assert await p.errores() == []
    asyncio.run(ir())
