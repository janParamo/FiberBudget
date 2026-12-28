"""Pestaña «Enlace con el KMZ» de «Ubicar corte» (redes/enlace_kmz.js) y los cables enlazados dibujados sobre la calle en el editor del mapa
(página real, Edge sin ventana, base desechable; el KMZ es falso: ninguna prueba toca la base real)."""
import asyncio
import json

import pytest

from arnes_pagina import hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_enlace_kmz import LINEA_DISTRIBUCION, KmzFalso, _cable
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import enlace_kmz, lienzo

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

STUBS = """
window.__pedidos = [];
window.__respuestas = {};
window.__stubs.redes = (metodo, args) => {
  window.__pedidos.push({metodo, args});
  if (window.__respuestas[metodo]) return window.__respuestas[metodo](args);
  return fetch('/_api/redes', {method: 'POST', body: JSON.stringify([metodo, args])}).then(r => r.json());
};
true
"""
PENDIENTE = {"cable_id": 77, "nombre": "Troncal Norte", "proyecto_id": 1, "proyecto": "Jalapa", "estado": "revisar", "motivo": "el trazo del KMZ es 1,9 veces el hecho a mano",
             "version": 4, "usar_a_mano": False, "longitud_m": 410.0, "a_mano": [[12.1, -86.3], [12.102, -86.3]],
             "kmz": [[12.1, -86.3], [12.1005, -86.2995], [12.101, -86.2992], [12.102, -86.3]]}


@pytest.fixture
def enlazado(mundo, monkeypatch):
    con, admin, p, ids = mundo
    monkeypatch.setattr(lienzo, "conexion_kmz", lambda: None)
    enlace_kmz.enlazar(con, admin, proyecto_id=p["id"], kmz=KmzFalso([LINEA_DISTRIBUCION]))
    return mundo


async def _pestana(p, stubs=True):
    await p.esperar("window.Redes && window.Redes.iniciado && window.Redes.rol && window.EnlaceKmz", 30)
    if stubs:
        await p.evaluar(STUBS)
    await p.evaluar("document.querySelector('.menu-item[data-vista=\"problemas\"]').click(); true")
    await p.esperar("!document.getElementById('vista-problemas').hidden", 10)
    await p.evaluar("document.querySelector('[data-uc-pestana=\"enlace\"]').click(); true")
    await p.esperar("!document.getElementById('uc-panel-enlace').hidden && document.getElementById('ek-conteo') && document.getElementById('ek-conteo').textContent", 10)


def test_the_link_tab_shows_counts_and_the_cables_to_review(enlazado):
    con = enlazado[0]

    async def caso():
        async with pagina_edge(1366, 768, con=con) as p:
            await _pestana(p, stubs=False)
            conteo = await p.evaluar("document.getElementById('ek-conteo').textContent")
            assert "Enlazados: 1" in conteo and "Sin trazo: 1" in conteo, conteo
            filas = await p.evaluar("[...document.querySelectorAll('[data-ek-cable]')].map(b => b.textContent)")
            assert len(filas) == 1 and "Otro" in filas[0] and "Sin trazo" in filas[0], filas
            assert await p.errores() == []
    asyncio.run(caso())


def test_opening_a_cable_shows_hand_and_kmz_traces_on_the_map(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, con=con_redes) as p:
            await p.esperar("window.Redes && window.Redes.iniciado && window.EnlaceKmz", 30)
            await p.evaluar(STUBS)
            await p.evaluar("window.__respuestas.estado_enlace_kmz = () => ({ok: true, conteo: {revisar: 1}, pendientes: [%s]}); true" % json.dumps(PENDIENTE))
            await _pestana(p, stubs=False)
            await p.evaluar("document.querySelector('[data-ek-cable=\"77\"]').click(); true")
            await p.esperar("window.EnlaceKmz._lineas().length === 2", 10)
            lineas = await p.evaluar("window.EnlaceKmz._lineas()")
            mano = next(l for l in lineas if l["tipo"] == "a_mano")
            kmz = next(l for l in lineas if l["tipo"] == "kmz")
            assert mano["puntos"] == 2 and mano["dash"] and mano["color"] == "#9aa3ad"
            assert kmz["puntos"] == 4 and not kmz["dash"] and kmz["color"] == "#1a1aff"
            assert "1,9 veces" in await p.evaluar("document.getElementById('ek-detalle').textContent")
    asyncio.run(caso())


def test_accept_and_hand_trace_call_the_server_with_the_version(con_redes):
    async def caso():
        async with pagina_edge(1366, 768, con=con_redes) as p:
            await p.esperar("window.Redes && window.Redes.iniciado && window.EnlaceKmz", 30)
            await p.evaluar(STUBS)
            await p.evaluar("window.__respuestas.estado_enlace_kmz = () => ({ok: true, conteo: {revisar: 1}, pendientes: [%s]});"
                            "window.__respuestas.corregir_enlace_kmz = (a) => ({ok: true, enlace: {cable_id: 77, estado: 'manual', usar_a_mano: a.accion === 'a_mano', version: 5}}); true"
                            % json.dumps(PENDIENTE))
            await _pestana(p, stubs=False)
            await p.evaluar("document.querySelector('[data-ek-cable=\"77\"]').click(); true")
            await p.esperar("!document.getElementById('ek-acciones').hidden", 10)
            await p.evaluar("document.querySelector('[data-ek-accion=\"aceptar\"]').click(); true")
            await p.esperar("window.__pedidos.some(x => x.metodo === 'corregir_enlace_kmz')", 10)
            pedidos = await p.evaluar("window.__pedidos.filter(x => x.metodo === 'corregir_enlace_kmz').map(x => x.args)")
            assert pedidos == [{"cable_id": 77, "accion": "aceptar", "version": 4}]
            await p.evaluar("document.querySelector('[data-ek-cable=\"77\"]').click(); true")
            await p.esperar("!document.getElementById('ek-acciones').hidden", 10)
            await p.evaluar("document.querySelector('[data-ek-accion=\"a_mano\"]').click(); true")
            await p.esperar("window.__pedidos.filter(x => x.metodo === 'corregir_enlace_kmz').length === 2", 10)
            ultimo = await p.evaluar("window.__pedidos.filter(x => x.metodo === 'corregir_enlace_kmz')[1].args")
            assert ultimo["accion"] == "a_mano" and ultimo["cable_id"] == 77 and isinstance(ultimo["version"], int)
    asyncio.run(caso())


def test_link_all_is_only_for_administrators(enlazado):
    con = enlazado[0]
    con.execute("INSERT INTO redes.usuarios (nombre, rol, usuario_windows) VALUES ('luis', 'editor', 'luis')")

    async def caso(usuario, visible):
        async with pagina_edge(1366, 768, con=con, usuario=usuario) as p:
            await _pestana(p, stubs=False)
            assert await p.evaluar("!document.getElementById('ek-enlazar').hidden") is visible
    asyncio.run(caso("jgutierrez", True))
    asyncio.run(caso("luis", False))


def test_the_map_editor_draws_a_linked_cable_by_its_kmz_trace(enlazado):
    con, admin, p_, ids = enlazado
    d, o = _cable(con, "Distribución"), _cable(con, "Otro")

    async def caso():
        async with pagina_edge(1366, 768, con=con) as p:
            await p.esperar("window.Redes && window.Redes.iniciado && window.EditorRed", 30)
            await p.evaluar("window.EditorRed.abrir(%d); true" % p_["id"])
            await p.esperar("window.EditorRed.activo && window.EditorRed._ed.lineas.size === 2", 15)
            pts = await p.evaluar("window.EditorRed._ed.lineas.get(%d)[1].getLatLngs().map(x => [x.lat, x.lng])" % d["id"])
            assert [tuple(round(v, 5) for v in x) for x in pts] == [tuple(round(v, 5) for v in x) for x in LINEA_DISTRIBUCION]
            assert len(await p.evaluar("window.EditorRed._ed.lineas.get(%d)[1].getLatLngs()" % o["id"])) == 2          # not linked: by hand
    asyncio.run(caso())
