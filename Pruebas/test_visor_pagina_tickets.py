"""La vista «Tickets» del visor (web/tickets.js): la lista de los tickets de Kayako pendientes de presupuesto, lo que el programa leyó de cada uno y «Hacer presupuesto»,
que abre «Nuevo presupuesto» con el formulario llenado. El servidor se simula; la lectura del ticket de verdad está en test_kayako.py."""
import asyncio
import json

import pytest

import main  # noqa: F401  (before the fixtures: visor_api reads the environment on import)
from arnes_pagina import hay_edge, pagina_edge
from test_kayako import LICORERA
from visor_rutas import kayako

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def _tickets():
    uno = kayako.datos_del_ticket(LICORERA)
    otro = kayako.datos_del_ticket({**LICORERA, "id": 901, "ticket": "FMO-311-48543", "asunto": "Presupuesto FO/Redundancia", "primer_comentario": "• Nombre: Ferretería Luna\n• Código: C21232\n"
                                    "• coordenadas: 12.1, -86.2 y 12.2, -86.3", "ejecutivo": "Elba Soto"})
    uno.update(presupuestos=[], pendiente=True, vencido=False, ultima_actividad="2999-01-01T00:00:00")
    otro.update(presupuestos=["FMO-311-48543_Ferreteria_Luna.xlsx"], pendiente=False, vencido=True, prioridad="Prioridad Alta")
    return [uno, otro]


async def _elegir_estado(p, valor):
    """Opens the list of the «Estado» column header and picks a status (the value is the name of the status, or «*» for all)."""
    await p.evaluar("document.getElementById('tk-estado-btn').click(); true")
    await p.esperar("!document.getElementById('tk-estado-menu').hidden", 5)
    await p.evaluar("document.querySelector('#tk-estado-menu [data-estado=%s]').click(); true" % json.dumps(valor))
    await p.esperar("document.getElementById('tk-estado-menu').hidden", 5)


async def _buscar(p, texto, tickets):
    """Types a ticket number in the search box and sends it (the server is simulated: it answers with `tickets`, whatever their status)."""
    await p.evaluar("(() => { window.__busquedas = window.__busquedas || []; window.__stubs.ticket_buscar = (t) => { window.__busquedas.push(t); return {ok: true, texto: t, tickets: %s}; }; return true; })()" % json.dumps(tickets))
    await p.evaluar("(() => { document.getElementById('tk-buscar').value = %s; document.getElementById('tk-buscar-form').requestSubmit(); return true; })()" % json.dumps(texto))


STUBS = """(() => {
  window.__stubs.tickets_pendientes = () => ({ok: true, tickets: %s});
  window.__stubs.presupuesto_config = () => ({ok: true, servicios: ['Residencial', 'Empresarial', 'Corporativo'], medios: ['FO', 'Radio'], estimacion: {bandwidth: '10 Mbps'}, libreoffice: true});
  return true; })()""" % json.dumps(_tickets())


async def _recorrido():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        await p.evaluar("window.Tickets._st.cargando = false; true")                  # the first read of the page started before the stub existed (the test server has no such call)
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1", 10)                  # only the pending one
        assert await p.evaluar("document.getElementById('tickets-contador').textContent") == "1" and await p.evaluar("document.getElementById('tickets-contador').hidden") is False
        assert "Con presupuesto" not in await p.evaluar("document.getElementById('tk-lista').innerText")          # the ones that already have a budget are not listed any more (no checkbox): the search finds them
        assert await p.evaluar("document.getElementById('tk-con-hechos')") is None
        # the list looks like Kayako's: its columns, the green «Nivel», the red high priority, the yellow status and the pink row of what is overdue
        cabecera = await p.evaluar("[...document.querySelectorAll('#tk-lista thead th')].map((e) => e.textContent.trim())")
        assert cabecera == ["Ticket ID", "Prioridad", "Organización", "Estado · Abierto ▾", "Asunto", "Última actividad ▾", "Último en responder", "Respuestas", "Dueño"]
        assert await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"]').classList.contains('vencido')") is False
        assert await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"] td.prioridad').classList.contains('nivel')") is True
        assert await p.evaluar("getComputedStyle(document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"] td.estado')).backgroundColor") == "rgba(242, 217, 139, 0.12)"      # the soft yellow of the dark theme (paso 2: from --aviso-texto #f2d98b), the default one (tema.css: --aviso-fondo)
        await p.evaluar("window.Tema.elegir('claro'); true")                                           # Configuración > Apariencia: the light theme
        assert await p.evaluar("getComputedStyle(document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"] td.estado')).backgroundColor") == "rgb(255, 244, 204)"      # ...and the one of the light theme
        await p.evaluar("window.Tema.elegir('oscuro'); true")
        assert await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"] td.org').textContent") == "Equipos y Sistemas"
        # what was read from the ticket
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"]').click(); true")
        texto = await p.evaluar("document.getElementById('tk-detalle').innerText")
        for esperado in ("Compañia Licorera de Nicaragua", "C22344", "Claudia Miranda", "Carlos Canales", "7877 3419", "ccanales@serlicorera.com", "11.446029, -85.824754", "25 Mbps", "FO"):
            assert esperado in texto, esperado
        # «Hacer presupuesto» opens the form filled
        await p.evaluar("document.querySelector('#tk-detalle [data-tk=hacer]').click(); true")
        await p.esperar("!document.getElementById('vista-presupuesto').hidden && document.getElementById('f-client_code').value === 'C22344'", 10)
        valores = await p.evaluar("Object.fromEntries(['f-ticket_id', 'f-client_name', 'f-client_code', 'f-sales_exec', 'f-contact_name', 'f-contact_phone', 'f-coordenada', 'f-bandwidth', 'f-medium', 'f-raw_comment']"
                                  ".map((id) => [id, document.getElementById(id).value]))")
        assert valores == {"f-ticket_id": "DTF-377-48662", "f-client_name": "Compañia Licorera de Nicaragua, S.A (residencia de colaborador)", "f-client_code": "C22344", "f-sales_exec": "Claudia Miranda",
                           "f-contact_name": "Carlos Canales", "f-contact_phone": "7877 3419", "f-coordenada": "11.446029, -85.824754", "f-bandwidth": "25 Mbps", "f-medium": "FO", "f-raw_comment": ""}
        # a ticket with two coordinates: the one chosen in the list is the one that goes to the form
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        # a ticket with a budget already made is found by its number, whatever its status, and shows how Kayako's list does (overdue row, high priority)
        await _buscar(p, "FMO-311-48543", [_tickets()[1]])
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1 && document.getElementById('tk-titulo').textContent.includes('FMO-311-48543')", 10)
        assert await p.evaluar("window.__busquedas") == ["FMO-311-48543"] and "Con presupuesto" in await p.evaluar("document.getElementById('tk-lista').innerText")
        assert await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"FMO-311-48543\"]').classList.contains('vencido')") is True
        assert await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"FMO-311-48543\"] td.prioridad').classList.contains('alta')") is True
        assert await p.evaluar("document.getElementById('tk-buscar-quitar').hidden") is False
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"FMO-311-48543\"]').click(); true")
        assert await p.evaluar("document.querySelectorAll('#tk-coordenada option').length") == 2
        await p.evaluar("(() => { const s = document.getElementById('tk-coordenada'); s.value = '1'; s.dispatchEvent(new Event('change', {bubbles: true})); document.querySelector('#tk-detalle [data-tk=hacer]').click(); return true; })()")
        await p.esperar("document.getElementById('f-coordenada').value === '12.200000, -86.300000'", 10)
        assert await p.errores() == []


def test_the_tickets_window_lists_what_waits_for_a_budget_and_fills_the_form():
    asyncio.run(_recorrido())


async def _todas():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && window.Masivas && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        await p.evaluar("window.Redes = window.Redes || {}; try { window.Redes.disponible = true; } catch (e) {} window.__stubs.estado = () => ({ok: true, modo: 'local'}); true")      # the window of bulk coordinates needs the redes module
        await p.evaluar("window.Tickets._st.cargando = false; true")
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1", 10)
        # a ticket with one coordinate does not offer it
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"DTF-377-48662\"]').click(); true")
        assert await p.evaluar("document.querySelector('#tk-detalle [data-tk=todas]')") is None
        # the one with two does (found by its number: it already has a budget): the window of «Coordenadas masivas» opens at the preview with both points, the ticket, the client and the code
        await _buscar(p, "FMO-311-48543", [_tickets()[1]])
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1 && document.querySelector('#tk-lista [data-ticket=\"FMO-311-48543\"]')", 10)
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"FMO-311-48543\"]').click(); true")
        assert "2 coordenadas" in await p.evaluar("document.querySelector('#tk-detalle [data-tk=todas]').textContent")
        await p.evaluar("document.querySelector('#tk-detalle [data-tk=todas]').click(); true")
        await p.esperar("document.getElementById('ms-ventana') && !document.getElementById('ms-ventana').hidden && window.Masivas.estado.vista === 'previa'", 10)
        assert await p.evaluar("document.getElementById('vista-tickets').hidden") is True                         # back at the map, where the points are drawn
        puntos = await p.evaluar("window.Masivas._ms.puntos.map(x => [x.n, x.ticket, x.nombre, x.codigo, x.lat, x.lon, x.estado, x.incluir])")
        assert puntos == [[1, "FMO-311-48543", "Ferretería Luna 1", "C21232", 12.1, -86.2, "ok", True], [2, "FMO-311-48543", "Ferretería Luna 2", "C21232", 12.2, -86.3, "ok", True]]
        assert await p.evaluar("window.Masivas._ms.nombre") == "FMO-311-48543_Ferretería Luna.txt"
        assert "2 coordenadas" in await p.evaluar("document.getElementById('ms-ventana').innerText")
        assert await p.errores() == []


def test_a_ticket_with_several_coordinates_goes_to_the_bulk_window():
    asyncio.run(_todas())


def _de_carpeta(prefijo, estados):
    return [{**kayako.datos_del_ticket({**LICORERA, "id": 700 + i, "ticket": f"{prefijo}-{i}", "asunto": f"{prefijo} caso {i}", "tipo": "FO – Caída Total Nodo", "estado": e}),
             "ultima_actividad": "2999-01-01T00:00:00"} for i, e in enumerate(estados, 1)]


HISTORIAL = {"ok": True, "kayako_id": 0, "comentarios": [
    {"id": 1, "fecha": "2026-11-10T08:02:17", "autor": "Andrew Reyes", "origen": "personal", "privado": False, "adjuntos": False, "texto": "Apertura: corte de fibra en el nodo"},
    {"id": 2, "fecha": "2026-11-10T11:30:00", "autor": "Cliente Uno", "origen": "cliente", "privado": False, "adjuntos": True, "texto": "Seguimos sin servicio"}],
    "notas": [{"id": 9, "fecha": "2026-11-10T09:37:43", "autor": "César Muñoz", "editada": False, "color": 1, "texto": "| MGA-ENT-OLT-001 | 0/2/1 | 20 | C29715 ILSE |"}]}


async def _carpetas():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        incidencias, instalaciones = _de_carpeta("INC", ["Abierto", "En Progreso"]), _de_carpeta("INS", ["Planificación", "Agendado", "Abierto"])
        await p.evaluar("""(() => { const d = %s; window.__carpetas = []; window.__stubs.tickets_carpeta = (c) => { window.__carpetas.push(c); return {ok: true, carpeta: c, titulo: c, tickets: d[c]}; }; return true; })()"""
                        % json.dumps({"incidencias_masivas": incidencias, "instalaciones": instalaciones}))
        await p.evaluar("window.__historiales = []; window.__stubs.ticket_historial = (id) => { window.__historiales.push(id); return %s; }; true" % json.dumps(HISTORIAL))
        await p.evaluar("window.Tickets._st.cargando = false; true")
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1", 10)                  # Presupuesto is the folder that opens, as before
        assert await p.evaluar("[...document.querySelectorAll('.tk-carpeta')].map((b) => b.dataset.carpeta)") == ["presupuesto", "incidencias_masivas", "instalaciones", "indicadores"]
        assert await p.evaluar("document.getElementById('tk-buscar-form').hidden") is False and await p.evaluar("window.__carpetas.length") == 0       # the other folders are not read until opened
        # Incidencias masivas: every ticket the server sent (it already left the closed ones out), shown like the budget ones, without the budget buttons
        await p.evaluar("document.querySelector('[data-carpeta=incidencias_masivas]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 2", 10)
        assert await p.evaluar("document.getElementById('tk-titulo').textContent") == "Incidencias masivas" and await p.evaluar("document.getElementById('tk-buscar-form').hidden") is False
        assert await p.evaluar("document.getElementById('tk-n-incidencias_masivas').textContent") == "2"
        assert await p.evaluar("[...document.querySelectorAll('#tk-lista thead th')].length") == 9 and "FO – Caída Total Nodo" in await p.evaluar("document.getElementById('tk-lista').innerText")
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"INC-1\"]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-detalle .tk-msg, #tk-detalle .tk-nota-k').length === 3", 10)
        texto = await p.evaluar("document.getElementById('tk-detalle').innerText")
        assert "INC-1" in texto and "Compañia Licorera de Nicaragua" in texto and "Historial de comentarios y notas" in texto
        assert await p.evaluar("document.querySelectorAll('#tk-detalle [data-tk=hacer], #tk-detalle [data-tk=todas]').length") == 0                  # no «Hacer presupuesto» here
        # the comments and the notes, in the order they were written: comment, note (yellow), comment
        assert await p.evaluar("[...document.querySelectorAll('#tk-detalle .tk-hist-cuerpo > article')].map((a) => a.className.split(' ')[0])") == ["tk-msg", "tk-nota-k", "tk-msg"]
        assert "1 nota" in await p.evaluar("document.querySelector('#tk-detalle .tk-hist-resumen').textContent") and "2 comentarios" in await p.evaluar("document.querySelector('#tk-detalle .tk-hist-resumen').textContent")
        assert "MGA-ENT-OLT-001" in await p.evaluar("document.querySelector('#tk-detalle .tk-nota-k').innerText") and "Cliente" in await p.evaluar("document.querySelector('#tk-detalle .tk-msg.cliente').innerText")
        n_historiales = await p.evaluar("window.__historiales.length")
        await p.evaluar("window.Tickets._st.firmaDetalle = ''; document.querySelector('#tk-lista [data-ticket=\"INC-1\"]').click(); true")
        assert await p.evaluar("window.__historiales.length") == n_historiales                                    # the history is kept for a minute: not read again
        # a ticket in its own tab: only that ticket, with all the room; the main tab keeps the list
        await p.evaluar("document.querySelector('[data-tk=pestana]').click(); true")
        await p.esperar("!document.getElementById('tk-pagina').hidden", 5)
        assert await p.evaluar("document.getElementById('tk-pagina').innerText.includes('INC-1')") and await p.evaluar("document.querySelector('.tk-cuerpo').hidden") is True and await p.evaluar("document.querySelector('.tk-carpetas').hidden") is True
        await p.esperar("document.querySelectorAll('#tk-pagina .tk-msg, #tk-pagina .tk-nota-k').length === 3", 10)
        assert await p.evaluar("[...document.querySelectorAll('#tk-pestanas [data-pestana]')].map((b) => b.dataset.pestana)") == ["lista", "incidencias_masivas:INC-1"]
        # a second ticket (double click on its row) has its own tab too; opening the first one again does not repeat it
        await p.evaluar("document.querySelector('#tk-pestanas [data-pestana=lista]').click(); true")
        await p.esperar("!document.querySelector('.tk-cuerpo').hidden", 5)
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"INC-2\"]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true")
        await p.esperar("document.querySelectorAll('#tk-pestanas [data-pestana]').length === 3 && document.getElementById('tk-pagina').innerText.includes('INC-2')", 5)
        await p.evaluar("document.querySelector('#tk-pestanas [data-pestana=lista]').click(); true")
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"INC-1\"]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true")
        await p.esperar("document.getElementById('tk-pagina').innerText.includes('INC-1') && !document.getElementById('tk-pagina').hidden", 5)
        assert await p.evaluar("document.querySelectorAll('#tk-pestanas [data-pestana]').length") == 3
        # closing a tab leaves the next one open; the last one takes back to the list
        await p.evaluar("document.querySelector('#tk-pestanas [data-cerrar=\"incidencias_masivas:INC-1\"]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-pestanas [data-pestana]').length === 2 && document.getElementById('tk-pagina').innerText.includes('INC-2')", 5)
        await p.evaluar("document.querySelector('#tk-pestanas [data-cerrar=\"incidencias_masivas:INC-2\"]').click(); true")
        await p.esperar("document.getElementById('tk-pagina').hidden && !document.querySelector('.tk-cuerpo').hidden", 5)
        # the height of the list is changed with the bar under it, and a double click puts it back
        antes = await p.evaluar("document.querySelector('.tk-tabla-caja').getBoundingClientRect().height")
        caja = await p.evaluar("(() => { const r = document.getElementById('tk-divisor').getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; })()")
        await p.evaluar("""((c) => { const d = document.getElementById('tk-divisor'); const ev = (t, y) => d.dispatchEvent(new PointerEvent(t, {bubbles: true, pointerId: 1, clientX: c.x, clientY: y}));
          d.setPointerCapture = () => {}; ev('pointerdown', c.y); ev('pointermove', c.y + 120); ev('pointerup', c.y + 120); return true; })(%s)""" % json.dumps(caja))
        despues = await p.evaluar("document.querySelector('.tk-tabla-caja').getBoundingClientRect().height")
        assert despues > antes + 60, (antes, despues)
        await p.evaluar("document.getElementById('tk-divisor').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true")
        assert await p.evaluar("document.querySelector('.tk-cuerpo').style.getPropertyValue('--tk-alto')") == ""
        # Instalaciones
        await p.evaluar("document.querySelector('[data-carpeta=instalaciones]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 3", 10)
        assert await p.evaluar("window.__carpetas") == ["incidencias_masivas", "instalaciones"]
        # back to Presupuesto: the same list as before, with its own checkbox, and the menu badge still counts the budget ones
        await p.evaluar("document.querySelector('[data-carpeta=presupuesto]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1 && document.getElementById('tk-titulo').textContent.includes('presupuesto')", 10)
        assert await p.evaluar("document.getElementById('tickets-contador').textContent") == "1"
        # opening a folder again does not read it again (the list is kept) until «Actualizar»
        await p.evaluar("document.querySelector('[data-carpeta=instalaciones]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 3", 10)
        assert await p.evaluar("window.__carpetas.length") == 2
        await p.evaluar("document.getElementById('tk-recargar').click(); true")
        await p.esperar("window.__carpetas.length === 3", 10)
        assert await p.errores() == []


def test_the_three_folders_of_tickets():
    asyncio.run(_carpetas())


async def _busqueda():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        await p.evaluar("window.__historiales = []; window.__stubs.ticket_historial = (id) => { window.__historiales.push(id); return %s; }; true" % json.dumps(HISTORIAL))
        await p.evaluar("window.Tickets._st.cargando = false; true")
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1", 10)
        assert await p.evaluar("document.getElementById('tk-con-hechos')") is None                            # no checkbox: the search replaces it
        assert await p.evaluar("document.getElementById('tk-buscar-quitar').hidden") is True
        # a closed ticket of another department is found by its number, whatever its status: general detail with its history
        cerrado = {**kayako.datos_del_ticket({**LICORERA, "id": 800, "ticket": "ZZZ-100-00001", "asunto": "Caída resuelta", "departamento": "Incidencias Masivas", "estado": "Cerrado"}),
                   "presupuestos": [], "pendiente": True, "ultima_actividad": "2026-11-10T08:00:00"}
        await _buscar(p, "ZZZ-100", [cerrado])
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1 && document.getElementById('tk-lista').innerText.includes('Cerrado')", 10)
        assert await p.evaluar("document.getElementById('tk-titulo').textContent") == "Resultado de la búsqueda: «ZZZ-100»"
        assert await p.evaluar("window.__busquedas") == ["ZZZ-100"] and "Incidencias Masivas" in await p.evaluar("document.getElementById('tk-lista').innerText")
        await p.esperar("document.querySelectorAll('#tk-detalle .tk-msg, #tk-detalle .tk-nota-k').length === 3", 10)       # the only answer opens by itself, with its history
        assert await p.evaluar("document.querySelector('#tk-detalle [data-tk=hacer]')") is None                # not a budget ticket: no budget button
        # nothing matches: it says so
        await _buscar(p, "NOEXISTE-9", [])
        await p.esperar("document.getElementById('tk-lista').innerText.includes('Ningún ticket coincide')", 10)
        # a server error is shown in the list
        await p.evaluar("window.__stubs.ticket_buscar = () => ({ok: false, error: 'No se pudo leer Kayako (OperationalError 2003): revise la VPN'}); document.getElementById('tk-buscar').value = 'X-1'; document.getElementById('tk-buscar-form').requestSubmit(); true")
        await p.esperar("document.getElementById('tk-lista').innerText.includes('OperationalError 2003')", 10)
        # «Quitar búsqueda» (or an empty search) goes back to the pending ones; so does a folder button
        await p.evaluar("document.getElementById('tk-buscar-quitar').click(); true")
        await p.esperar("document.getElementById('tk-titulo').textContent === 'Tickets pendientes de presupuesto' && document.querySelectorAll('#tk-lista [data-ticket]').length === 1", 10)
        assert await p.evaluar("document.getElementById('tk-buscar').value") == "" and await p.evaluar("document.getElementById('tk-buscar-quitar').hidden") is True
        assert "20 días" in await p.evaluar("document.getElementById('tk-nota').textContent")                   # the list says what it leaves out
        await _buscar(p, "ZZZ-100", [cerrado])
        await p.esperar("document.getElementById('tk-titulo').textContent.includes('búsqueda')", 10)
        await p.evaluar("document.querySelector('[data-carpeta=presupuesto]').click(); true")
        await p.esperar("document.getElementById('tk-titulo').textContent === 'Tickets pendientes de presupuesto'", 10)
        assert await p.errores() == []


def test_a_ticket_is_looked_up_by_its_number_whatever_its_status():
    asyncio.run(_busqueda())


INDICADORES = {"ok": True, "kayako_error": None,
               "kayako": {"ventana_dias": 30, "pendientes": {"valor": 0}, "planificacion_hoy": {"valor": 0}, "abiertos_hoy": {"valor": 3}, "atendidos_hoy": {"valor": 8},
                          "sla_aprobado": {"valor": 18}, "sla_reprobado": {"valor": 2}, "abiertos_ayer": {"valor": 15}, "atendidos_ayer": {"valor": 12}, "mttr_s": {"valor": 44210.0},
                          "por_estado": {"valor": [{"estado": "Abierto", "n": 12}, {"estado": "Cerrado", "n": 40}]},
                          "por_especialista": {"valor": [{"nombre": "Hilario Medina", "n": 2}, {"nombre": "Jan Páramo", "n": 6}]}},
               "web": {"ventana_dias": 30, "presupuestos": {"hoy": 3, "ayer": 1, "ventana": 9, "por_persona": [{"nombre": "Ana", "hoy": 2, "ayer": 1, "ventana": 6}, {"nombre": "Jan", "hoy": 1, "ayer": 0, "ventana": 3}]},
                       "planificacion": {"hoy": 1, "ayer": 0}}}


async def _estado_y_panel():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        incidencias = _de_carpeta("INC", ["Abierto", "En Progreso"])
        cerrados = _de_carpeta("CER", ["Cerrado", "Cerrado", "Cerrado"])
        for t in cerrados:
            t.update(presupuestos=["CER-1_Cliente.xlsx"] if t["ticket"] == "CER-1" else [], pendiente=t["ticket"] != "CER-1", kayako_id=7001)
        await p.evaluar("""(() => { const d = %s, c = %s; window.__pedidos = []; window.__descargas = [];
            window.__stubs.ticket_estados = () => ({ok: true, estados: ['Abierto', 'En Progreso', 'Cerrado']});
            window.__stubs.tickets_carpeta = (clave, estado) => { window.__pedidos.push([clave, estado || '']); return {ok: true, carpeta: clave, estado: estado || null, titulo: clave, tickets: estado === 'Cerrado' ? c : d}; };
            window.__stubs.tickets_pendientes = (estado) => { window.__pedidos.push(['presupuesto', estado || '']); return estado === 'Abierto' ? {ok: true, estado, tickets: %s} : {ok: true, estado, tickets: c}; };
            window.__stubs.ticket_adjuntos = (id) => ({ok: true, adjuntos: [{id: 8, nombre: 'foto.jpg', tipo: 'image/jpeg', tamano: 3000, fecha: null, en_base: false}, {id: 7, nombre: 'Presupuesto FO.pdf', tipo: 'application/pdf', tamano: 120000, fecha: '2026-11-10T08:00:00', en_base: true}]});
            window.__stubs.ticket_adjunto = (t, a) => { window.__descargas.push(['adjunto', t, a]); return {ok: true}; };
            window.__stubs.guardar_como = (clave, tipo) => { window.__descargas.push(['app', clave, tipo]); return {ok: true}; };
            window.__stubs.ticket_historial = () => ({ok: true, kayako_id: 7001, comentarios: [{id: 1, fecha: '2026-11-10T08:02:17', autor: 'Andrew', origen: 'personal', privado: false, adjuntos: true, texto: 'Presupuesto entregado'}], notas: []});
            window.__stubs.ticket_indicadores = () => (%s);
            return true; })()""" % (json.dumps(incidencias), json.dumps(cerrados), json.dumps(_tickets()), json.dumps(INDICADORES)))
        await p.evaluar("window.Tickets._st.cargando = false; true")
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 1 && document.querySelectorAll('#tk-estado-menu [data-estado]').length === 4", 10)
        assert await p.evaluar("[...document.querySelectorAll('#tk-estado-menu [data-estado]')].map((o) => o.textContent)") == ["Todos los estados", "Abierto", "En Progreso", "Cerrado"]      # the statuses Kayako has
        assert await p.evaluar("document.getElementById('tk-filtro-estado')") is None and await p.evaluar("document.getElementById('tk-estado-btn').closest('th').textContent.includes('Estado')")    # the filter is the column header
        assert "Abierto" in await p.evaluar("document.getElementById('tk-estado-btn').textContent") and await p.evaluar("window.__pedidos[0]") == ["presupuesto", "Abierto"]                  # it opens on «Abierto»
        await p.evaluar("document.getElementById('tk-estado-btn').click(); true")                                   # the menu opens under the header, marks the current one and closes with Escape
        await p.esperar("!document.getElementById('tk-estado-menu').hidden", 5)
        assert await p.evaluar("document.querySelector('#tk-estado-menu .sel').dataset.estado") == "Abierto"
        await p.evaluar("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); true")
        await p.esperar("document.getElementById('tk-estado-menu').hidden", 5)
        assert await p.evaluar("document.getElementById('tickets-contador').textContent") == "1"
        # budget folder, status «Cerrado»: those tickets (the ones that already have a budget too), and the menu badge does not change
        await _elegir_estado(p, "Cerrado")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 3", 10)
        assert await p.evaluar("window.__pedidos.slice(-1)[0]") == ["presupuesto", "Cerrado"] and "Con presupuesto" in await p.evaluar("document.getElementById('tk-lista').innerText")
        assert "Cerrado" in await p.evaluar("document.getElementById('tk-nota').textContent") and await p.evaluar("document.getElementById('tickets-contador').textContent") == "1"
        # a closed ticket: its budgets of this program (Excel / PDF), the files in Kayako (the PDF first) and its history
        await p.evaluar("document.querySelector('#tk-lista [data-ticket=\"CER-1\"]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-detalle [data-tk=adjunto]').length === 1 && document.querySelectorAll('#tk-detalle .tk-msg').length === 1", 10)
        assert await p.evaluar("[...document.querySelectorAll('#tk-detalle .tk-adjuntos li > span')].map((s) => s.textContent.trim().slice(0, 12))") == ["PDF Presupue", "foto.jpg 3 K"]
        assert "está en el disco de Kayako" in await p.evaluar("document.querySelector('#tk-detalle .tk-adjuntos').innerText")
        await p.evaluar("document.querySelector('#tk-detalle [data-tk=adjunto]').click(); true")
        await p.evaluar("document.querySelector('#tk-detalle [data-tk=bajar][data-tipo=pdf]').click(); true")
        await p.evaluar("document.querySelector('#tk-detalle [data-tk=bajar][data-tipo=xlsx]').click(); true")
        await p.esperar("window.__descargas.length === 3", 10)
        assert await p.evaluar("window.__descargas") == [["adjunto", 7001, 7], ["app", "CER-1_Cliente.xlsx", "pdf"], ["app", "CER-1_Cliente.xlsx", "xlsx"]]
        # the other folders filter by status too, and «Los habituales» goes back
        await p.evaluar("document.querySelector('[data-carpeta=incidencias_masivas]').click(); true")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 2", 10)
        assert "Abierto" in await p.evaluar("document.getElementById('tk-estado-btn').textContent")           # each folder opens on «Abierto» and keeps its own filter
        await _elegir_estado(p, "Cerrado")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 3", 10)
        assert await p.evaluar("window.__pedidos.slice(-1)[0]") == ["incidencias_masivas", "Cerrado"]
        await _elegir_estado(p, "*")
        await p.esperar("document.getElementById('tk-estado-btn').textContent.includes('Todos')", 10)
        assert await p.evaluar("window.__pedidos.slice(-1)[0]") == ["incidencias_masivas", "*"]
        await _elegir_estado(p, "Abierto")
        await p.esperar("document.querySelectorAll('#tk-lista [data-ticket]').length === 2", 10)
        assert await p.evaluar("window.__pedidos.slice(-1)[0]") == ["incidencias_masivas", "Abierto"]
        # the indicators panel: the tiles of the Grafana dashboard and what the web did
        await p.evaluar("document.querySelector('[data-carpeta=indicadores]').click(); true")
        await p.esperar("!document.getElementById('tk-panel').hidden && document.querySelectorAll('#tk-panel .tk-ficha').length >= 12", 10)
        assert await p.evaluar("document.querySelector('.tk-cuerpo').hidden") is True and await p.evaluar("document.getElementById('tk-estado-btn').disabled") is True
        fichas = await p.evaluar("Object.fromEntries([...document.querySelectorAll('#tk-panel .tk-ficha')].filter((f) => f.querySelector('.num')).map((f) => [f.querySelector('h4').textContent, f.querySelector('.num').textContent]))")
        for titulo, valor in {"Presupuestos pendientes": "0", "Presupuestos abiertos hoy": "3", "Presupuestos atendidos hoy": "8", "SLA aprobado": "18", "SLA reprobado": "2", "Presupuestos abiertos ayer": "15",
                              "Presupuestos atendidos ayer": "12", "MTTR": "12:16:50"}.items():
            assert fichas[titulo] == valor, titulo
        assert await p.evaluar("document.querySelector('#tk-panel .num.mal') !== null")                                  # a failed SLA is shown in red
        texto = await p.evaluar("document.getElementById('tk-panel').innerText")
        for esperado in ("Hilario Medina", "Jan Páramo", "Cerrado", "Hecho con este programa", "Ana", "Últimos 30 días"):
            assert esperado in texto, esperado
        # back to a folder shows its list again
        await p.evaluar("document.querySelector('[data-carpeta=presupuesto]').click(); true")
        await p.esperar("document.getElementById('tk-panel').hidden && !document.querySelector('.tk-cuerpo').hidden", 10)
        assert await p.errores() == []


def test_the_folders_filter_by_status_a_closed_ticket_shows_its_budgets_files_and_history_and_the_panel_has_the_indicators():
    asyncio.run(_estado_y_panel())


async def _panel_sin_kayako():
    async with pagina_edge(1366, 768) as p:
        await p.esperar("window.visor && window.Tickets && document.querySelector('[data-vista=tickets]')", 20)
        await p.evaluar(STUBS)
        malos = {**INDICADORES, "kayako": None, "kayako_error": "No se pudo leer Kayako (OperationalError 2003: timed out)"}
        await p.evaluar("window.__stubs.ticket_indicadores = () => (%s); window.__stubs.ticket_estados = () => ({ok: false}); window.Tickets._st.cargando = false; true" % json.dumps(malos))
        await p.evaluar("document.querySelector('[data-vista=tickets]').click(); true")
        await p.evaluar("document.querySelector('[data-carpeta=indicadores]').click(); true")
        await p.esperar("!document.getElementById('tk-panel').hidden && document.getElementById('tk-panel').innerText.includes('Hecho con este programa')", 10)
        texto = await p.evaluar("document.getElementById('tk-panel').innerText")
        assert "Kayako no se pudo leer" in texto and "OperationalError 2003" in texto and "Ana" in texto                 # the web part is there although Kayako is not
        assert await p.evaluar("[...document.querySelectorAll('#tk-panel .tk-ficha .num')].some((n) => n.textContent === '—')")
        assert await p.errores() == []


def test_the_panel_still_shows_what_the_web_did_when_kayako_cannot_be_read():
    asyncio.run(_panel_sin_kayako())
