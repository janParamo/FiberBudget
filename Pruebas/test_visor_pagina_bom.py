"""Pestaña «Formato BOM» del resultado del presupuesto (web/bom.js), en la página real: se abre desde el historial, se corrige a mano (un dato, una cantidad, una línea
nueva y una quitada), los totales se mueven mientras se escribe, «Guardar cambios» manda lo corregido y el PDF avisa si hay cambios sin guardar.
El servidor se simula; el BOM de verdad está en test_bom.py."""
import json

import pytest

import main  # noqa: F401  (before the fixtures: visor_api reads the environment on import)
from arnes_pagina import hay_edge, pagina_edge

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

BOM = {"archivo": "T-1_Casa.xlsx", "numero": "PRES-2026-001", "editado": False, "editado_por": None, "modificado": "2026-12-06T10:00:00", "tiene_mapa": True, "persistido": True,
       "regenerado": False, "reemplazo_ediciones": False, "avisos": [], "totales": {},
       "datos": {"version": 1, "simbolo": "C$", "imprevistos_pct": 10, "notas": "Sujeto a verificación en sitio.",
                 "cabecera": {"fecha": "2026-12-06", "depto": "Managua", "moneda": "Córdobas (C$ NIO)", "empresa": "IDEAY", "tarifario": "PRECIARIO PAGO FIJO", "codigo_cliente": "C26786",
                              "ticket": "GWN-693-46893", "ejecutivo": "Faviola Garcia", "cliente": "Multitrans Casa Gerencia", "proyecto": "Instalacion de UM a cliente final",
                              "direccion": "Las colinas, Managua"},
                 "capitulos": [{"titulo": "MATERIALES / MATERIA PRIMA", "lineas": [{"codigo": "PC04628", "descripcion": "FIBRA OPTICA 24 Hilos ADSS", "unidad": "mts", "cantidad": 650, "precio": 14.46}]},
                               {"titulo": "MANO DE OBRA E INSTALACIÓN", "lineas": [{"codigo": "PC306", "descripcion": "Empalme de fibra optica", "unidad": "und", "cantidad": 5, "precio": 258.2}]},
                               {"titulo": "LOGÍSTICA Y DESPLAZAMIENTOS", "lineas": []}],
                 "anexo": {"origen_mf": "MF AHORRA MAS", "origen_nodo": "OTL - LAS COLINAS", "punto_conexion": "12.09, -86.23", "coordenada_cliente": "12.09, -86.23",
                           "elaborado_por": "Javier Gomez", "contacto": "Carla Perez", "telefono": "88764532"},
                 "aprobacion": {"equipos_nombre": "Ing. Otto Shaffer Díaz", "equipos_cargo": "Gerente General", "cliente_nombre": "C26786 Multitrans", "cliente_cargo": "Cliente"}}}
RESULTADO = {"archivo": "T-1_Casa.xlsx", "nombre": "T-1_Casa.xlsx", "carpeta": "x", "calculado": True, "version": "v1", "avisos": [], "pendientes": {"campos": [], "items": [], "postes": 0},
             "resumen": {"calculado": True, "secciones": [], "totales": [{"clave": "total", "etiqueta": "TOTAL", "valor": 100}]}, "guardado": True, "coordenada": None}
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
STUBS = """(() => {
  window.__bom = %s; window.__guardado = null; window.__abiertos = 0; window.__rehechos = 0; window.__pdfs = 0;
  window.__stubs.historial_presupuestos = () => ({ok: true, presupuestos: [{archivo: 'T-1_Casa.xlsx', nombre: 'T-1_Casa.xlsx', cliente: 'Casa', fecha: '2026-12-06T10:00:00', coordenada: null, estimacion: false, tiene_pdf: false}]});
  window.__stubs.abrir_presupuesto_guardado = () => ({ok: true, resultado: %s});
  window.__stubs.hoja_excel = () => ({ok: true, html: '<div class="hoja-excel">hoja</div>'});
  window.__stubs.bom_abrir = (archivo, forzar) => { window.__abiertos++; if (forzar) window.__rehechos++; return {ok: true, bom: window.__bom}; };
  window.__stubs.bom_mapa = () => ({ok: true, base64: '%s'});
  window.__stubs.bom_guardar = (archivo, datos) => { window.__guardado = datos; window.__bom = {...window.__bom, datos, editado: true, editado_por: '3'}; return {ok: true, bom: window.__bom}; };
  window.__stubs.bom_pdf = () => { window.__pdfs++; return {ok: false, error: 'sin LibreOffice en la prueba'}; };
  return true; })()""" % (json.dumps(BOM), json.dumps(RESULTADO), PNG)


async def _escribir(p, selector, valor):
    await p.evaluar("""((s, v) => { const e = document.querySelector(s); e.focus(); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); return true; })(%s, %s)""" % (json.dumps(selector), json.dumps(valor)))


async def _recorrido():
    async with pagina_edge(1366, 900) as p:
        await p.esperar("window.visor && window.Bom", 20)
        await p.evaluar(STUBS)
        await p.evaluar("document.querySelector('.menu-item[data-vista=presupuesto]').click(); true")
        await p.evaluar("document.querySelector('.vp-tab[data-vp-tab=historial]').click(); true")
        await p.esperar("document.querySelector('#vp-hist-lista [data-hist]')", 10)
        await p.evaluar("document.querySelector('#vp-hist-lista [data-hist]').click(); true")
        await p.esperar("!document.getElementById('vp-contenido').hidden", 10)
        # the format is in a tab of its own, next to the Excel sheets and the PDF
        assert await p.evaluar("[...document.querySelectorAll('.vp-pestana')].map((b) => b.innerText.trim()).join('|')") == "Presupuesto|Ruta proyectada|PDF|Formato BOM|PDF BOM"
        await p.evaluar("document.getElementById('vp-pestana-bom').click(); true")
        await p.esperar("document.querySelector('#vp-hoja .bom [data-s=cabecera][data-k=cliente]')", 10)
        assert await p.evaluar("document.querySelector('[data-s=cabecera][data-k=cliente]').value") == "Multitrans Casa Gerencia"
        assert await p.evaluar("document.querySelector('[data-s=cabecera][data-k=empresa]').value") == "IDEAY"
        texto = await p.evaluar("document.querySelector('.bom').innerText")
        assert "PRES-2026-001" in texto and "Hecho desde el Excel" in texto and "CAPÍTULO 3: LOGÍSTICA Y DESPLAZAMIENTOS" in texto
        assert "C$ 9,399.00" in texto and "C$ 1,291.00" in texto and "C$ 10,690.00" in texto and "C$ 1,069.00" in texto and "C$ 11,759.00" in texto      # lines, direct subtotal, 10 %, total
        assert await p.evaluar("document.querySelector('[data-bom=guardar]').disabled") is True                  # nothing changed yet
        await p.esperar("document.querySelector('.bom-mapa img')", 10)                                           # the route map of the annex
        # a wrong data and a quantity: the totals follow while typing, the cursor stays in the field
        await _escribir(p, "[data-s=cabecera][data-k=direccion]", "Altamira, Managua")
        await _escribir(p, "tr[data-c='0'][data-l='0'] [data-k=cantidad]", "700")
        assert await p.evaluar("document.activeElement.dataset.k") == "cantidad"
        texto = await p.evaluar("document.querySelector('.bom').innerText")
        assert "C$ 10,122.00" in texto and "C$ 11,413.00" in texto and "C$ 12,554.30" in texto                  # 700 x 14.46; 10,122 + 1,291; + 10 %
        assert await p.evaluar("document.querySelector('[data-bom=guardar]').disabled") is False
        # another material (a new line, in the chapter that was asked) and a wrong line taken out
        await p.evaluar("document.querySelector('[data-agregar=\"0\"]').click(); true")
        assert await p.evaluar("document.querySelectorAll('tr[data-c=\"0\"]').length") == 2
        await _escribir(p, "tr[data-c='0'][data-l='1'] [data-k=descripcion]", "Caja de empalme")
        await _escribir(p, "tr[data-c='0'][data-l='1'] [data-k=cantidad]", "2")
        await _escribir(p, "tr[data-c='0'][data-l='1'] [data-k=precio]", "1,000.50")
        assert "C$ 2,001.00" in await p.evaluar("document.querySelector('.bom').innerText")
        await p.evaluar("document.querySelector('tr[data-c=\"1\"][data-l=\"0\"] [data-quitar]').click(); true")
        assert await p.evaluar("document.querySelectorAll('tr[data-c=\"1\"][data-l]').length") == 0
        # the tabs of the Excel and back: what was typed is still there; the PDF says the changes are not saved
        await p.evaluar("document.querySelector('.vp-pestana[data-hoja=\"Presupuesto\"]').click(); true")
        await p.esperar("document.querySelector('#vp-hoja .hoja-excel')", 10)
        await p.evaluar("document.getElementById('vp-pestana-bom').click(); true")
        await p.esperar("document.querySelector('#vp-hoja .bom')", 10)
        assert await p.evaluar("document.querySelector('[data-s=cabecera][data-k=direccion]').value") == "Altamira, Managua" and await p.evaluar("window.__abiertos") == 1
        await p.evaluar("document.getElementById('vp-pestana-bom-pdf').click(); true")
        await p.esperar("document.getElementById('vp-pdf').srcdoc.includes('sin guardar')", 10)
        assert await p.evaluar("window.__pdfs") == 0
        await p.evaluar("document.getElementById('vp-pestana-bom').click(); true")
        await p.esperar("document.querySelector('#vp-hoja .bom')", 10)
        # save: the server gets the corrected data; then the label says it was corrected by hand and nothing is pending
        await p.evaluar("document.querySelector('[data-bom=guardar]').click(); true")
        await p.esperar("window.__guardado !== null && document.querySelector('.bom-etiqueta.editado')", 10)
        g = await p.evaluar("window.__guardado")
        assert g["cabecera"]["direccion"] == "Altamira, Managua" and [len(c["lineas"]) for c in g["capitulos"]] == [2, 0, 0]
        assert g["capitulos"][0]["lineas"][1]["descripcion"] == "Caja de empalme" and g["capitulos"][0]["lineas"][0]["cantidad"] == "700"
        assert await p.evaluar("document.querySelector('[data-bom=guardar]').disabled") is True and "Corregido a mano" in await p.evaluar("document.querySelector('.bom').innerText")
        # the PDF now is asked (it is made from what is saved)
        await p.evaluar("document.getElementById('vp-pestana-bom-pdf').click(); true")
        await p.esperar("window.__pdfs === 1", 10)
        # "Rehacer desde el Excel" asks first (it throws the corrections away) and then asks the server to make it again
        await p.evaluar("document.getElementById('vp-pestana-bom').click(); window.confirm = () => true; true")
        await p.esperar("document.querySelector('[data-bom=rehacer]')", 10)
        await p.evaluar("document.querySelector('[data-bom=rehacer]').click(); true")
        await p.esperar("window.__rehechos === 1", 10)
        assert await p.errores() == []


def test_bom_tab_edits_saves_and_warns_about_unsaved_changes():
    import asyncio
    asyncio.run(_recorrido())
