"""The diagram image exported by Visio itself, in the real page (Edge without a window):
  - the viewer says where the image comes from (a «Visio» / «LibreOffice» tag on the diagram and a note in the full-screen footer);
  - «Actualizar diagramas Visio» → «Subir imágenes de Visio…» takes the .zip of the exporter and says what it took and what not."""
import asyncio
import base64
import io
import json
import os
import zipfile

import pytest

import main  # noqa: F401  (before the fixtures: visor_api reads the environment on import)
from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_diagramas_visio import odg, svg
from visor_rutas import diagramas_visio as dv
from visor_rutas import fusion

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

MD5_V, MD5_L = "a" * 32, "b" * 32
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="600"><rect width="1200" height="600" fill="#fff"/></svg>'
DATA_URL = "data:image/svg+xml;base64," + base64.b64encode(SVG.encode()).decode()
ANCLA = {"x_cm": 30.0, "y_cm": 15.0, "ancho_cm": 60.0, "alto_cm": 30.0}
MUFA = {"id": 1, "nombre": "MF UNO", "tipo": "MUFA", "zona": "Managua", "diagramas": 2, "lat": 12.1, "lon": -86.2}
DETALLE = {"id": 1, "nombre": "MF UNO", "tipo": "MUFA", "zona": "Managua", "propietario": "IDEAY", "lat": 12.1, "lon": -86.2, "textos": [], "hilos": [],
           "archivos": [{"diagrama": True, "md5": MD5_V, "ruta_relativa": "MANAGUA/MF UNO.vsd", "nombre": "MF UNO.vsd", "rol": "principal", "tipo_diagrama": "mufa", "ancla": ANCLA},
                        {"diagrama": True, "md5": MD5_L, "ruta_relativa": "MANAGUA/RED.vsd", "nombre": "RED.vsd", "rol": "aparece", "tipo_diagrama": "red", "ancla": ANCLA}]}
STUBS = """(() => {
  window.__stubs.buscar_mufa = () => ({ok: true, resultados: [%s]});
  window.__stubs.mufa = () => ({ok: true, mufa: %s});
  window.__stubs.diagrama = (md5) => ({ok: true, data_url: %s, formato: 'svg', origen: md5 === %s ? 'visio' : 'libreoffice'});
  window.__stubs.buscar_en_diagrama = () => ({ok: true, modo: 'texto', total: 0, resultados: []});
  return true; })()""" % (json.dumps(MUFA), json.dumps(DETALLE), json.dumps(DATA_URL), json.dumps(MD5_V))
CAPTURAS = os.environ.get("CAPTURAS")


async def _visor():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.visor.mapa && window.BusquedaDiagrama", 20)
        await p.evaluar(STUBS)
        await p.evaluar("window.visor.abrirDiagramaPorNombre('MF UNO'); true")
        await p.esperar("!document.getElementById('pd-img').hidden && document.getElementById('pd-img').naturalWidth > 0", 15)
        sello = "document.querySelector('#pd-lienzo .diagrama-sello')"
        assert await p.evaluar(f"{sello}.hidden") is False
        assert await p.evaluar(f"{sello}.textContent") == "Visio" and await p.evaluar(f"{sello}.classList.contains('visio')") is True
        if CAPTURAS:
            await p.captura(os.path.join(CAPTURAS, "imagen_visio_panel.png"))
        # the other diagram of the mufa has no Visio image: LibreOffice, with the warning in the tooltip
        await p.evaluar("(() => { const s = document.getElementById('pd-archivo'); s.selectedIndex = 1; s.dispatchEvent(new Event('change')); return true; })()")
        await p.esperar(f"{sello}.textContent === 'LibreOffice' && !{sello}.hidden", 10)
        assert "descolocados" in await p.evaluar(f"{sello}.title")
        # full screen: the tag and the note in the footer
        await p.evaluar("document.getElementById('pd-pantalla').click(); true")
        await p.esperar("!document.getElementById('modal-diagrama').hidden && document.getElementById('diagrama-img').naturalWidth > 0", 10)
        pie = await p.evaluar("document.getElementById('diagrama-ruta').textContent")
        assert "MANAGUA/RED.vsd" in pie and "Imagen: conversión LibreOffice (puede verse descolocada)" in pie
        assert await p.evaluar("document.querySelector('#diagrama-lienzo .diagrama-sello').textContent") == "LibreOffice"
        if CAPTURAS:
            await p.captura(os.path.join(CAPTURAS, "imagen_visio_pantalla.png"))
        assert await p.errores() == []


def test_the_viewer_says_where_the_diagram_image_comes_from():
    asyncio.run(_visor())


def _zip_b64(miembros):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in miembros:
            z.writestr(nombre, datos)
    return base64.b64encode(b.getvalue()).decode()


async def _panel(con):
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.RedesVistas && window.RedesVistas.migracion && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.RedesVistas.migracion.mostrar(); true")
        await p.evaluar("document.getElementById('mg-visio').click(); true")
        await p.esperar("!document.getElementById('modal-mg-visio').hidden && document.getElementById('mg-visio-carpeta').textContent.includes('imagen exportada por Visio')", 10)
        assert "0 diagrama(s) con imagen exportada por Visio" in await p.evaluar("document.getElementById('mg-visio-carpeta').textContent")
        assert await p.evaluar("document.getElementById('mg-visio-subir-svg').hidden") is False
        datos = _zip_b64([(f"{MD5_V}.svg", svg()), (f"{MD5_L}.svg", svg()), ("Mufa.svg", svg())])
        await p.evaluar("""window.__fin = false; (async () => {
          const b = Uint8Array.from(atob(%s), (c) => c.charCodeAt(0));
          await window.MigracionVisio._subirImagenesVisio([new File([b], 'svg_visio_1.zip')]); window.__fin = true; })(); true""" % json.dumps(datos))
        await p.esperar("window.__fin === true", 20)
        resumen = await p.evaluar("document.getElementById('mg-visio-resumen').textContent")
        assert "Imágenes de Visio: 1 nueva(s), 0 reemplazada(s)" in resumen
        assert "Mufa.svg" in resumen and "no mide lo mismo" in resumen
        assert "1 diagrama(s) con imagen exportada por Visio" in await p.evaluar("document.getElementById('mg-visio-carpeta').textContent")
        assert dv.ruta(MD5_V).read_bytes() == svg()
        if CAPTURAS:
            await p.captura(os.path.join(CAPTURAS, "imagen_visio_subida.png"))
        assert await p.errores() == []


def test_upload_the_zip_of_visio_images(con_redes, tmp_path, monkeypatch):
    monkeypatch.setattr(dv, "CACHE_VISIO", tmp_path / "diagramas_visio")
    monkeypatch.setattr(fusion, "CACHE_ODG", tmp_path / "odg")
    monkeypatch.setenv("VISIO_ORIGEN", str(tmp_path / "visio"))
    odg(tmp_path / "odg", MD5_V)
    odg(tmp_path / "odg", MD5_L, 42.0, 29.7)
    from visor_rutas.redes import usuarios
    usuarios.identificar(con_redes, usuario_windows="jgutierrez")
    asyncio.run(_panel(con_redes))
