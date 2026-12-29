"""Vista «Ubicar corte» (redes/ubicar_corte.js), que reemplaza a «Problemas»: formulario, segunda traza, resultado con la captura y registros viejos solo para ver."""
import asyncio
import json

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

PUNTAS = ["Desde el cliente (hacia el nodo)", "Desde el splitter del cliente, hacia el cliente",
          "Desde el splitter del cliente, hacia la alimentación", "Desde el nodo (hacia el cliente)"]
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
RESULTADO = {
    "ok": True, "cliente": {"codigo": "C12345", "nombre": "Casa Pérez", "lugar": "MF Cli · Distribución H3",
                                     "eleccion": "Elegido por la zona y la mufa más cercana: MF Cli a 10 m"},
    "tramos": [{"tipo": "cable", "cable": {"id": 1, "nombre": "Distribución"}, "hilo": 3, "desde": "MF Cli", "hasta": "MF Spl", "fuente": "kmz", "longitud_m": 108.9, "puntos": []},
               {"tipo": "cable", "cable": {"id": 2, "nombre": "Alimentación"}, "hilo": 1, "desde": "MF Spl", "hasta": "Nodo Jalapa", "fuente": "a_mano", "longitud_m": 108.9, "puntos": []}],
    "splitters": [{"mufa": "MF Spl", "nombre": "SPL 1/8", "salida": 3, "despues_de_tramo": 1}], "splitter_indice": 1, "fin": "nodo",
    "puntos": [{"traza": 1, "desde": "cliente", "metros": 150, "lat": 12.1, "lon": -86.29938, "tipo": "cable", "cable": "Alimentación", "hilo": 1, "fuente": "a_mano",
                "desde_mufa": "MF Spl", "a_m": 41.1, "pasado_m": 0}],
    "corte": {"lat": 12.1, "lon": -86.29938, "texto": "12.10000, -86.29938", "cuadros": []}, "coinciden": None, "suma_vs_recorrido": None,
    "poste_cercano": {"nombre": "Poste 14", "distancia_m": 12.0}, "avisos": ["Sin trazo del KMZ (se usó el hecho a mano): Alimentación"],
    "imagen": PNG, "recorrido": [],
    "ruta_fusion": {"fin": "splitter", "avisos": [], "lineas": ["En MF Cli 12.100000°, -86.298000° ingresar la acometida del cliente. H1 del cliente fusionarlo con H3 hacia MF Spl",
                                                              "En MF Spl 12.100000°, -86.299000° H3 hacia MF Cli fusionarlo con H3 del SPL 1/8 de MF Spl"]},
    "mufas": [{"nombre": "MF Cli", "lat": 12.1, "lon": -86.298}, {"nombre": "MF Spl", "lat": 12.1, "lon": -86.299}, {"nombre": "Nodo Jalapa", "lat": 12.1, "lon": -86.3}],
    "ruta_mapa": {"sin_servicio": [[[12.1, -86.298], [12.1, -86.299], [12.1, -86.29938]]], "con_servicio": [[[12.1, -86.29938], [12.1, -86.3]]]}}

STUBS = """
window.__pedidos = [];
window.__stubs.redes = (metodo, args) => {
  window.__pedidos.push({metodo, args});
  if (window.__respuestas[metodo]) return window.__respuestas[metodo](args);
  return fetch('/_api/redes', {method: 'POST', body: JSON.stringify([metodo, args])}).then(r => r.json());
};
window.__respuestas = {};
true
"""


async def _abrir(p):
    await p.esperar("window.Redes && window.Redes.disponible && window.UbicarCorte", 30)
    await p.evaluar(STUBS)
    await p.evaluar("document.querySelector('.menu-item[data-vista=\"problemas\"]').click(); true")
    await p.esperar("!document.getElementById('vista-problemas').hidden", 10)


def _api(con):
    return crear_api_prueba(con)


def test_the_menu_item_opens_cut_finder_with_its_four_starting_points(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await p.esperar("window.Redes && window.Redes.disponible", 30)
            assert (await p.evaluar("document.querySelector('.menu-item[data-vista=\"problemas\"]').textContent.trim()")) == "Ubicar corte"
            await _abrir(p)
            assert await p.evaluar("document.querySelector('#vista-problemas h1').textContent") == "Ubicar corte"
            assert await p.evaluar("[...document.querySelectorAll('#uc-desde1 option')].map(o => o.textContent)") == PUNTAS
            assert await p.errores() == []
    asyncio.run(caso())


def test_the_second_trace_only_offers_the_opposite_ends(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            assert await p.evaluar("document.getElementById('uc-traza2').hidden") is True
            await p.evaluar("document.getElementById('uc-agregar').click(); true")
            await p.esperar("!document.getElementById('uc-traza2').hidden", 5)
            assert await p.evaluar("[...document.querySelectorAll('#uc-desde2 option')].map(o => o.value)") == ["splitter_cliente", "nodo"]
            await p.evaluar("(() => { const s = document.getElementById('uc-desde1'); s.value = 'splitter_nodo'; s.dispatchEvent(new Event('change')); return true; })()")
            assert await p.evaluar("[...document.querySelectorAll('#uc-desde2 option')].map(o => o.value)") == ["nodo"]
    asyncio.run(caso())


def test_the_result_shows_the_picture_the_coordinate_and_the_detail(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            await p.evaluar("window.__respuestas.ubicar_corte = () => (%s); true" % json.dumps(RESULTADO))
            await p.evaluar("document.getElementById('uc-cliente').value = 'C12345'; document.getElementById('uc-metros1').value = '150';"
                            "document.getElementById('uc-form').requestSubmit(); true")
            await p.esperar("!document.getElementById('uc-resultado').hidden", 10)
            pedido = await p.evaluar("window.__pedidos.find(x => x.metodo === 'ubicar_corte').args")
            assert pedido == {"coordenada": "C12345", "trazas": [{"desde": "cliente", "metros": "150"}]}
            assert await p.evaluar("document.getElementById('uc-imagen').src") == PNG
            assert (await p.evaluar("document.getElementById('uc-descargar').getAttribute('download')")).startswith("corte_C12345")
            assert await p.evaluar("document.getElementById('uc-coordenada').textContent") == "12.10000, -86.29938"
            assert await p.evaluar("!!document.getElementById('uc-copiar') && !!document.getElementById('uc-copiar-imagen')")
            detalle = await p.evaluar("document.getElementById('uc-detalle').textContent")
            for texto in ("Distribución H3", "Alimentación H1", "SPL 1/8 salida 3", "41,1 m de MF Spl", "Poste 14", "Ruta de fusión",
                          "ingresar la acometida del cliente. H1 del cliente fusionarlo con H3 hacia MF Spl"):
                assert texto in detalle, texto
            assert "Elegido por la zona y la mufa más cercana: MF Cli a 10 m" in await p.evaluar("document.getElementById('uc-eleccion').textContent")
            assert "Recorrido" not in detalle                                       # the fusion route, as in the zone schema, instead of the list of tramos
            assert "Sin trazo del KMZ" in await p.evaluar("document.getElementById('uc-avisos').textContent")
            assert await p.errores() == []
    asyncio.run(caso())


def test_several_places_ask_which_one(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            opciones = {"ok": True, "cliente": {"codigo": "C12345"}, "opciones": [{"id": 1, "tipo": "hilo", "texto": "MF Cli · Distribución H3"},
                                                                                {"id": 2, "tipo": "puerto", "texto": "MF Spl · SPL 1/8 salida 5"}]}
            await p.evaluar("window.__respuestas.ubicar_corte = (a) => a.ubicacion ? (%s) : (%s); true" % (json.dumps(RESULTADO), json.dumps(opciones)))
            await p.evaluar("document.getElementById('uc-cliente').value = 'C12345'; document.getElementById('uc-metros1').value = '150';"
                            "document.getElementById('uc-form').requestSubmit(); true")
            await p.esperar("document.querySelectorAll('#uc-opciones [data-uc-ubicacion]').length === 2", 10)
            assert "No se pudo decidir solo" in await p.evaluar("document.getElementById('uc-estado').textContent")
            await p.evaluar("document.querySelector('#uc-opciones [data-uc-ubicacion=\"2\"]').click(); true")
            await p.esperar("!document.getElementById('uc-resultado').hidden", 10)
            assert await p.evaluar("window.__pedidos.filter(x => x.metodo === 'ubicar_corte').map(x => x.args.ubicacion || null)") == [None, 2]
    asyncio.run(caso())


def test_old_problems_are_read_only(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            problema = {"id": 7, "proyecto_id": 1, "proyecto": "Jalapa", "titulo": "Mufa abierta", "severidad": "alta", "estado": "abierto", "vinculo": "MF Uno (mufa)",
                        "descripcion": "", "creado_por": "Ana", "creado_en": "2026-12-01T10:00:00", "n_fotos": 0, "miniatura": None, "puede_editar": True,
                        "version": 1, "elemento_id": 3, "cable_id": None, "lat": 12.1, "lon": -86.3}
            await p.evaluar("window.__respuestas.problemas = () => ({ok: true, problemas: [%s]}); window.__respuestas.problema = () => ({ok: true, problema: %s, fotos: []});"
                            "window.__respuestas.referencias_proyecto = () => ({ok: true, elementos: [], cables: []}); true" % (json.dumps(problema), json.dumps(problema)))
            await p.evaluar("document.querySelector('[data-uc-pestana=\"registros\"]').click(); true")
            await p.esperar("document.querySelectorAll('#pb-filas [data-pb]').length === 1", 10)
            assert await p.evaluar("document.getElementById('pb-nuevo') === null")
            await p.evaluar("document.querySelector('#pb-filas [data-pb]').click(); true")
            await p.esperar("!document.getElementById('modal-problema').hidden", 10)
            assert await p.evaluar("document.getElementById('pb-eliminar') === null && document.getElementById('pb-guardar') === null")
            assert await p.evaluar("document.getElementById('pb-titulo').disabled && document.getElementById('pb-descripcion').disabled")
            assert await p.errores() == []
    asyncio.run(caso())


def test_the_map_editor_has_no_problem_icons(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await p.esperar("window.Redes && window.EditorRed", 30)
            assert await p.evaluar("document.getElementById('er-problemas') === null")
            assert await p.errores() == []
    asyncio.run(caso())


def test_the_cut_is_drawn_on_the_map_glowing_red_and_green(con_redes):
    # Jan: the route on the visor map, lit like the zone schema: pulsing green where there should be service, pulsing red where there is not
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            await p.evaluar("window.__respuestas.ubicar_corte = () => (%s); true" % json.dumps(RESULTADO))
            await p.evaluar("document.getElementById('uc-cliente').value = 'C12345'; document.getElementById('uc-metros1').value = '150';"
                            "document.getElementById('uc-form').requestSubmit(); true")
            await p.esperar("!document.getElementById('uc-resultado').hidden", 10)
            await p.evaluar("document.getElementById('uc-ver-mapa').click(); true")
            await p.esperar("document.getElementById('vista-problemas').hidden && document.querySelectorAll('path.uc-luz-sin').length > 0", 10)
            assert await p.evaluar("document.querySelectorAll('path.uc-luz-con').length") > 0
            assert await p.evaluar("getComputedStyle(document.querySelector('path.uc-luz-sin')).animationName") != "none"     # it pulses
            assert await p.evaluar("document.querySelectorAll('.uc-marca-corte').length") == 1
            assert await p.evaluar("document.querySelectorAll('.uc-marca-mufa').length") == 3
            await p.evaluar("document.querySelector('.uc-mapa-quitar').click(); true")
            await p.esperar("document.querySelectorAll('path.uc-luz-sin, path.uc-luz-con, .uc-marca-corte').length === 0", 5)
            assert await p.errores() == []
    asyncio.run(caso())


def test_the_saved_cuts_tab_lists_them_and_opens_one_again(con_redes):
    guardados = {"ok": True, "cortes": [
        {"id": 7, "proyecto_id": 1, "proyecto": "Jinotega", "codigo_cliente": "C30697", "nombre_cliente": "Optica Central S.A", "trazas": [{"desde": "cliente", "metros": 443}],
         "coordenada": "13.09231, -86.00102", "lat": 13.09231, "lon": -86.00102, "creado_en": "2026-12-28T15:20:00-06:00", "usuario": "jparamo"}]}
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            await p.evaluar("window.__respuestas.cortes_guardados = () => (%s);"
                            "window.__respuestas.corte_guardado = (a) => ({...%s, guardado: {id: a.id, creado_en: '2026-12-28T15:20:00-06:00', usuario: 'jparamo'}}); true"
                            % (json.dumps(guardados), json.dumps(RESULTADO)))
            await p.evaluar("document.querySelector('[data-uc-pestana=\"guardados\"]').click(); true")
            await p.esperar("document.querySelectorAll('#uc-guardados-filas [data-uc-guardado]').length === 1", 10)
            fila = await p.evaluar("document.querySelector('#uc-guardados-filas tr').textContent")
            for texto in ("C30697", "Optica Central", "443 m", "desde el cliente", "13.09231, -86.00102", "jparamo", "Jinotega"):
                assert texto in fila, texto
            await p.evaluar("document.getElementById('uc-guardados-buscar').value = 'c306'; document.getElementById('uc-guardados-buscar').dispatchEvent(new Event('input')); true")
            await p.esperar("window.__pedidos.some(x => x.metodo === 'cortes_guardados' && x.args.texto === 'c306')", 5)
            await p.evaluar("document.querySelector('[data-uc-guardado=\"7\"]').click(); true")
            await p.esperar("!document.getElementById('uc-resultado').hidden && !document.getElementById('uc-panel-corte').hidden", 10)
            assert await p.evaluar("window.__pedidos.find(x => x.metodo === 'corte_guardado').args") == {"id": 7}
            assert await p.evaluar("document.getElementById('uc-coordenada').textContent") == "12.10000, -86.29938"
            assert "Guardado el" in await p.evaluar("document.getElementById('uc-guardado-nota').textContent")
            assert await p.errores() == []
    asyncio.run(caso())


CAIDA = {"ok": True, "resumen": "2 de 3 ubicados", "caida_id": 4,
         "sospechosos": [{"tipo": "splitter", "mufa": "MF Prin", "lat": 12.1, "lon": -86.299, "coordenada": "12.10000, -86.29900", "splitter": "SPL principal",
                          "cable": None, "clientes": ["C10001", "C10003"], "texto": "MF Prin · SPL principal"}],
         "clientes": [{"codigo": "C10001", "nombre": "Uno", "puerto": "0/2/3", "lugar": "MF A · SPL A salida 1", "casa": [12.101, -86.298], "sospecha": 0,
                       "ruta_mapa": {"sin_servicio": [[[12.101, -86.298], [12.1, -86.299]]], "con_servicio": []}},
                      {"codigo": "C10003", "nombre": "Tres", "puerto": "0/2/3", "lugar": "MF B · SPL B salida 1", "casa": [12.099, -86.298], "sospecha": 0,
                       "ruta_mapa": {"sin_servicio": [[[12.099, -86.298], [12.1, -86.299]]], "con_servicio": []}}],
         "no_ubicados": [{"codigo": "C99999", "nombre": "Nadie", "puerto": "0/2/1", "motivo": "no está en el esquema de ninguna zona que usted vea"}]}


def test_mass_outage_tab_triangulates_and_shows_the_suspects(con_redes):
    # Jan: the list of down clients as the NOC sends it -> the mufa (and splitter) where they converge, with its coordinate, and on the map the down clients
    # pulsing red and the suspect mufa marked
    lista = "| MGA-ENT-OLT-001 | 0/2/3 | 34 | C10001 Uno |\n| MGA-ENT-OLT-001 | 0/2/3 | 35 | C10003 Tres |\n| MGA-ENT-OLT-001 | 0/2/1 | 8 | C99999 Nadie |"
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await _abrir(p)
            await p.evaluar("window.__respuestas.triangular_caidas = () => (%s); window.__respuestas.caidas_guardadas = () => ({ok: true, caidas: []}); true"
                            % json.dumps(CAIDA))
            await p.evaluar("document.querySelector('[data-uc-pestana=\"caidas\"]').click(); true")
            await p.esperar("!document.getElementById('uc-panel-caidas').hidden", 5)
            await p.evaluar("document.getElementById('uc-caidas-lista').value = %s; document.getElementById('uc-triangular').click(); true" % json.dumps(lista))
            await p.esperar("!document.getElementById('uc-caidas-resultado').hidden", 10)
            assert await p.evaluar("window.__pedidos.find(x => x.metodo === 'triangular_caidas').args") == {"lista": lista}
            texto = await p.evaluar("document.getElementById('uc-caidas-resultado').textContent")
            for t in ("MF Prin", "SPL principal", "12.10000, -86.29900", "C10001", "C10003", "2 de 3 ubicados", "C99999", "no está en el esquema"):
                assert t in texto, t
            await p.evaluar("document.getElementById('uc-caidas-mapa').click(); true")
            await p.esperar("document.getElementById('vista-problemas').hidden && document.querySelectorAll('.uc-pin-caido').length === 2", 10)
            assert await p.evaluar("document.querySelectorAll('.uc-marca-sospecha').length") == 1
            assert await p.evaluar("document.querySelectorAll('path.uc-luz-sin').length") == 2
            assert await p.evaluar("getComputedStyle(document.querySelector('.uc-pin-caido i')).animationName") != "none"     # it blinks
            await p.evaluar("document.querySelector('.uc-mapa-quitar').click(); true")
            await p.esperar("document.querySelectorAll('.uc-pin-caido, .uc-marca-sospecha').length === 0", 5)
            assert await p.errores() == []
    asyncio.run(caso())


VIVO = {"ok": True, "activo": True, "actualizado_en": "2026-12-29T10:02:00+00:00", "ultima_consulta_ok": "2026-12-29T10:03:00+00:00", "error": None,
        "resumen": "3 de 4 ubicados", "antiguos": 2, "max_dias": 7,
        "sospechosos": [{"tipo": "splitter", "nivel": "rojo", "mufa": "MF A", "lat": 12.101, "lon": -86.298, "coordenada": "12.10100, -86.29800",
                         "splitter": "SPL A", "cable": None, "clientes": ["C10001", "C10002"], "texto": "MF A · SPL A"},
                        {"tipo": "splitter", "nivel": "confirmado", "mufa": "MF Otra", "lat": 12.1, "lon": -86.301, "coordenada": "12.10000, -86.30100",
                         "splitter": "SPL Q", "cable": None, "clientes": ["C10004"], "texto": "MF Otra · SPL Q", "tickets": [{"ticket": "FTD-207-93940", "asunto": "C10004 Cuatro - Caida de servicio", "carpeta": "Cortes de fibra", "estado": "Abierto", "por": "código"}]}],
        "clientes": [{"codigo": "C10001", "nombre": "Uno", "host": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00", "lugar": "MF A · SPL A salida 1",
                      "casa": [12.1012, -86.2978], "sospecha": 0, "nivel": "rojo", "ruta_mapa": {"sin_servicio": [[[12.1012, -86.2978], [12.101, -86.298]]], "con_servicio": []}},
                     {"codigo": "C10002", "nombre": "Dos", "host": "C10002 Dos", "desde": "2026-12-29T10:01:00+00:00", "lugar": "MF A · SPL A salida 2",
                      "casa": [12.1008, -86.2978], "sospecha": 0, "nivel": "rojo", "ruta_mapa": {"sin_servicio": [[[12.1008, -86.2978], [12.101, -86.298]]], "con_servicio": []}},
                     {"codigo": "C10004", "nombre": "Cuatro", "host": "C10004 Cuatro", "desde": "2026-12-29T09:00:00+00:00", "lugar": "MF Otra · SPL Q salida 1",
                      "casa": [12.1003, -86.3013], "sospecha": 1, "nivel": "confirmado", "tickets": [{"ticket": "FTD-207-93940", "asunto": "C10004 Cuatro - Caida de servicio", "carpeta": "Cortes de fibra", "estado": "Abierto", "por": "código"}], "ruta_mapa": {"sin_servicio": [[[12.1003, -86.3013], [12.1, -86.301]]], "con_servicio": []}}],
        "no_ubicados": [{"codigo": "C99999", "nombre": "Nadie", "host": "C99999 Nadie", "motivo": "no está en el esquema de ninguna zona que usted vea"},
                        {"codigo": "C99998", "nombre": "Sin zona", "host": "C99998 Sin zona", "desde": "2026-12-29T09:30:00+00:00",
                         "motivo": "no está en el esquema de ninguna zona que usted vea", "casa": [12.105, -86.29]}]}


def test_live_outages_are_drawn_on_the_map_without_opening_a_tab(con_redes):
    # Jan: what Zabbix reports shows on the map by itself: red where 2+ converge (probable cut), orange alone (not confirmed: power or equipment)
    async def caso():
        async with pagina_edge(1366, 768, api=_api(con_redes)) as p:
            await p.esperar("window.Redes && window.Redes.disponible && window.UbicarCorte && window.visor && window.visor.mapa", 30)
            await p.evaluar(STUBS)
            await p.evaluar("window.__respuestas.caidas_en_vivo = () => (%s); window.UbicarCorte.vivo(); true" % json.dumps(VIVO))
            await p.esperar("document.querySelectorAll('.uc-pin-caido').length === 3", 10)
            assert await p.evaluar("document.getElementById('vista-problemas').hidden")                    # no tab was opened
            assert await p.evaluar("document.querySelectorAll('.uc-marca-sospecha').length") == 2             # where 2+ converge, and where a ticket confirms
            assert await p.evaluar("document.querySelectorAll('path.uc-luz-sin').length") == 2
            # Jan: a not closed cut ticket of Kayako that names the down client confirms the cut (magenta), even with a single client
            assert await p.evaluar("document.querySelectorAll('path.uc-luz-confirmado').length") == 1
            assert await p.evaluar("document.querySelectorAll('.uc-pin-confirmado').length") == 1
            assert await p.evaluar("document.querySelectorAll('.uc-pin-naranja').length") == 0
            assert (await p.evaluar("document.querySelector('.uc-vivo-contador').textContent")).strip().startswith("5 caídos · 1 corte probable · 1 confirmado")
            # Jan: the unplaced with a sure saved house, as a grey pin (no route, no suspect), and they can be hidden; the choice is remembered
            assert await p.evaluar("document.querySelectorAll('.uc-pin-gris').length") == 1
            assert (await p.evaluar("document.querySelector('.uc-vivo-grises').textContent")).strip() == "Ocultar 1 no ubicado"
            await p.evaluar("document.querySelector('.uc-vivo-grises').click(); true")
            await p.esperar("document.querySelectorAll('.uc-pin-gris').length === 0", 5)
            assert (await p.evaluar("document.querySelector('.uc-vivo-grises').textContent")).strip() == "Mostrar 1 no ubicado"
            assert await p.evaluar("localStorage.getItem('uc.vivo.grises')") == "0"
            await p.evaluar("window.UbicarCorte.vivo(); true")
            await p.esperar("document.querySelectorAll('.uc-pin-caido').length === 3", 10)
            assert await p.evaluar("document.querySelectorAll('.uc-pin-gris').length") == 0                # still hidden after a refresh
            await p.evaluar("document.querySelector('.uc-vivo-grises').click(); true")
            await p.esperar("document.querySelectorAll('.uc-pin-gris').length === 1", 5)
            await p.evaluar("document.querySelector('.uc-vivo-contador').click(); true")
            await p.esperar("!document.getElementById('uc-panel-vivo').hidden", 10)
            texto = await p.evaluar("document.getElementById('uc-panel-vivo').textContent")
            for t in ("MF A", "SPL A", "Corte probable", "12.10100, -86.29800", "C10001", "C10004", "Corte confirmado", "FTD-207-93940", "Cortes de fibra", "C99999",
                      "2 caídos desde hace más de 7 días no se muestran"):
                assert t in texto, t
            await p.evaluar("window.Tickets.abrir = (n) => { window.__abierto = n; }; document.querySelector('[data-uc-ticket]').click(); true")
            assert await p.evaluar("window.__abierto") == "FTD-207-93940"                       # the button opens the ticket in the Tickets view
            await p.evaluar("window.__respuestas.caidas_en_vivo = () => ({ok: true, activo: true, actualizado_en: '2026-12-29T10:09:00+00:00', "
                            "ultima_consulta_ok: '2026-12-29T10:09:00+00:00', error: null, resumen: '', sospechosos: [], clientes: [], no_ubicados: []});"
                            "window.UbicarCorte.vivo(); true")
            await p.esperar("document.querySelectorAll('.uc-pin-caido, .uc-marca-sospecha, .uc-pin-gris').length === 0", 10)
            assert await p.evaluar("document.querySelector('.uc-vivo-grises').hidden")     # they came back: the red goes away
            assert await p.errores() == []
    asyncio.run(caso())
