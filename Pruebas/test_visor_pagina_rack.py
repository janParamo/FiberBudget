"""Fase 3 del rack del nodo: la ventana del nodo abre en el rack (placas en SVG, catálogo a la izquierda), se arrastran modelos y equipos con el mouse a una U (o fuera, para sacarlos),
tres niveles de detalle al acercar y lo elegido a la derecha. Edge de verdad con eventos de mouse reales; la base es la desechable (redes_base)."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import nodo, rack, usuarios

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def _equipos(con):
    return [dict(f) for f in con.execute(
        "SELECT 'odf' AS tipo, nombre, puertos, rack_u, alto_u FROM redes.nodo_odfs WHERE borrado_en IS NULL UNION ALL "
        "SELECT 'olt', nombre, puertos, rack_u, alto_u FROM redes.nodo_olts WHERE borrado_en IS NULL ORDER BY 2").fetchall()]


async def _abrir(p, ids):
    await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
    await p.evaluar("window.EditorMufa.abrir(%d, 'Nodo Jalapa'); true" % ids["n"])
    await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.datos.mufa.id === %d" % ids["n"], 15)
    await p.evaluar("document.getElementById('mu-nodo').click(); true")
    await p.esperar("!document.getElementById('modal-nodo').hidden && !document.getElementById('nd-nivel-rack').hidden && window.Rack._st.datos && document.querySelectorAll('#rk-mundo .rk-casilla').length === 42", 15)


async def _arrastrar(p, x0, y0, x1, y1):
    """A real drag of the mouse: press at (x0, y0), move in steps and release at (x1, y1)."""
    await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=x0, y=y0)
    await p.enviar("Input.dispatchMouseEvent", type="mousePressed", x=x0, y=y0, button="left", buttons=1, clickCount=1)
    for i in range(1, 9):
        await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=x0 + (x1 - x0) * i / 8, y=y0 + (y1 - y0) * i / 8, button="left", buttons=1)
    await p.enviar("Input.dispatchMouseEvent", type="mouseReleased", x=x1, y=y1, button="left", buttons=0, clickCount=1)


POSICION_U = """((u, alto) => { const rk = window.Rack._st, r = rk.datos.racks[0], caja = document.getElementById('rk-lienzo').getBoundingClientRect(), v = rk.vista;
  const top = 34 + (r.unidades - (u + alto - 1)) * 40, k = v.k;
  return {x: caja.left + v.x + (38 + 16 + 220) * k, y: caja.top + v.y + (top + (alto * 40) / 2) * k}; })"""


async def _recorrido(zona_):
    con, admin, proy, ids = zona_
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        # ---- the rack opens empty with its 42 U, the catalogue is on the left and the cables too
        assert await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length") == 0
        assert await p.evaluar("document.querySelectorAll('#rk-catalogo .rk-modelo').length") == 18 and await p.evaluar("document.querySelectorAll('#rk-cables .rk-cable').length") == 4
        assert "Patch cord SC/APC" in await p.evaluar("document.getElementById('rk-cables').textContent") and "Rack 1" in await p.evaluar("document.getElementById('rk-prop').textContent")
        assert await p.evaluar("document.getElementById('nd-vista-rack').classList.contains('activa')") is True
        await p.evaluar("window.Rack._ajustar(); true")
        # ---- a model of the catalogue is dragged with the mouse onto U6: a new ODF of 48 ports, 2 U, in the database
        origen = await p.evaluar("(() => { const c = [...document.querySelectorAll('#rk-catalogo .rk-modelo')].find((m) => m.textContent.includes('ODF 48 puertos 2U')); c.scrollIntoView({block: 'center'}); const b = c.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()")
        destino = await p.evaluar(POSICION_U + "(6, 2)")
        await _arrastrar(p, origen["x"], origen["y"], destino["x"], destino["y"])
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 1", 10)
        assert [(e["tipo"], e["puertos"], e["rack_u"], e["alto_u"]) for e in _equipos(con)] == [("odf", 48, 6, 2)]
        assert await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-puerto]').length") == 48                 # the ports are drawn, each with its tooltip
        # the node window's lists follow (the same ODF)
        await p.evaluar("document.getElementById('nd-vista-listas').click(); true")
        await p.esperar("document.querySelectorAll('#nd-odfs .nd-odf').length === 1", 10)
        await p.evaluar("document.getElementById('nd-vista-rack').click(); true")
        await p.esperar("!document.getElementById('nd-nivel-rack').hidden && document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 1", 10)
        # ---- an OLT of 16 ports on U20; then it is moved to U30 by dragging the equipment itself
        olt = await p.evaluar("(() => { const c = [...document.querySelectorAll('#rk-catalogo .rk-modelo')].find((m) => m.textContent.includes('OLT 16 puertos PON 1U')); c.scrollIntoView({block: 'center'}); const b = c.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()")
        await p.evaluar("window.Rack._ajustar(); true")
        d20 = await p.evaluar(POSICION_U + "(20, 1)")
        await _arrastrar(p, olt["x"], olt["y"], d20["x"], d20["y"])
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        assert [(e["tipo"], e["puertos"], e["rack_u"]) for e in _equipos(con)] == [("odf", 48, 6), ("olt", 16, 20)]
        await p.evaluar("window.Rack._ajustar(); true")
        desde, hasta = await p.evaluar(POSICION_U + "(20, 1)"), await p.evaluar(POSICION_U + "(30, 1)")
        await _arrastrar(p, desde["x"], desde["y"] + 3, hasta["x"], hasta["y"] + 3)
        await p.esperar("window.Rack._st.datos.racks[0].equipos.find((e) => e.tipo === 'olt').rack_u === 30", 10)
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 6), ("olt", 30)]
        # ---- onto an occupied U it is refused (nothing changes) and the reason is shown
        await p.evaluar("window.Rack._ajustar(); true")
        desde, choca = await p.evaluar(POSICION_U + "(30, 1)"), await p.evaluar(POSICION_U + "(7, 1)")
        await _arrastrar(p, desde["x"], desde["y"] + 3, choca["x"], choca["y"])
        await p.esperar("document.getElementById('rk-estado').textContent.includes('ya la ocupa')", 5)
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 6), ("olt", 30)]
        # ---- a click chooses the equipment: its data on the right; dragging it onto the list of the left takes it out of the rack
        await p.evaluar("window.Rack._ajustar(); true")
        c = await p.evaluar(POSICION_U + "(30, 1)")
        await _arrastrar(p, c["x"], c["y"] + 3, c["x"] + 1, c["y"] + 3)                                                         # not a drag: a click
        await p.esperar("document.getElementById('rk-prop').textContent.includes('OLT 1') && document.getElementById('rk-prop').textContent.includes('U30')", 5)
        lado = await p.evaluar("(() => { const b = document.getElementById('rk-lado').getBoundingClientRect(); return {x: b.left + 100, y: b.top + 300}; })()")
        await p.evaluar("window.Rack._ajustar(); true")
        c = await p.evaluar(POSICION_U + "(30, 1)")
        await _arrastrar(p, c["x"], c["y"] + 3, lado["x"], lado["y"])
        await p.esperar("window.Rack._st.datos.sin_colocar.length === 1", 10)
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 6), ("olt", None)]
        await p.esperar("!document.getElementById('rk-sin').hidden && document.getElementById('rk-sin-lista').textContent.includes('OLT 1')", 5)
        # the one «sin colocar» is dragged back into the rack from the list
        await p.evaluar("document.getElementById('rk-lado').scrollTop = 0; true")                                                    # the list «sin colocar» is the first thing of the left side
        sin = await p.evaluar("(() => { const b = document.querySelector('#rk-sin-lista .rk-sin-eq').getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()")
        await p.evaluar("window.Rack._ajustar(); true")
        d = await p.evaluar(POSICION_U + "(9, 1)")
        await _arrastrar(p, sin["x"], sin["y"], d["x"], d["y"])
        try:
            await p.esperar("window.Rack._st.datos.sin_colocar.length === 0", 10)
        except TimeoutError:
            raise AssertionError("estado=%r destino=%r bd=%r" % (await p.evaluar("document.getElementById('rk-estado').textContent"), d, _equipos(con)))
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 6), ("olt", 9)]
        assert await p.errores() == []


def test_the_rack_is_filled_by_dragging_models_and_equipment_with_the_mouse(zona):
    asyncio.run(_recorrido(zona))


async def _niveles(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF A", puertos=24)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT Granada", puertos=8)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        # what was in the node before is in the rack, from U1 up (nothing was lost)
        assert [(e["nombre"], e["rack_u"]) for e in _equipos(con)] == [("ODF A", 1), ("OLT Granada", 2)]
        texto = lambda: p.evaluar("document.getElementById('rk-mundo').textContent")
        # level 1 (far): blocks, with how many ports are in use; level 2: the ports; level 3 (close): the ports are numbered
        await p.evaluar("window.Rack._zoom(0.2); true")
        assert await p.evaluar("window.Rack._st.vista.k") < 0.5 and "puertos" in await texto() and await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-puerto]').length") == 0
        await p.evaluar("window.Rack._ajustar(); window.Rack._zoom(0.9 / window.Rack._st.vista.k); true")
        assert 0.5 <= await p.evaluar("window.Rack._st.vista.k") < 1.35 and await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-puerto]').length") == 32 and await p.evaluar("document.querySelectorAll('#rk-mundo text[font-size=\"9\"]').length") == 0
        await p.evaluar("window.Rack._enfocar('odf', %d); true" % rack.leer(con, admin, nodo_id=ids["n"])["racks"][0]["equipos"][0]["id"])
        assert await p.evaluar("window.Rack._st.vista.k") >= 1.35
        numeros = await p.evaluar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=odf] [data-rk-puerto] text')].map((t) => t.textContent)")
        assert numeros[:3] == ["1", "2", "3"] and len(numeros) == 24                                                    # numbered ports
        # the wheel zooms around the pointer and «Ver todo» goes back
        await p.evaluar("window.Rack._ajustar(); true")
        k0 = await p.evaluar("window.Rack._st.vista.k")
        await p.enviar("Input.dispatchMouseEvent", type="mouseWheel", x=700, y=450, deltaX=0, deltaY=-240)
        await p.esperar("window.Rack._st.vista.k > %f" % k0, 5)
        await p.evaluar("document.getElementById('rk-ajustar').click(); true")
        assert abs(await p.evaluar("window.Rack._st.vista.k") - k0) < 1e-6
        # the connections of the node are seen in the ports: a used port is blue and says where it goes
        odf = rack.leer(con, admin, nodo_id=ids["n"])
        a, o = odf["racks"][0]["equipos"][0], odf["racks"][0]["equipos"][1]
        rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": o["id"], "puertos": "1-3"}, b={"tipo": "odf", "id": a["id"], "puertos": "5-7"})
        await p.evaluar("window.Rack._cargar(); true")
        await p.esperar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=odf] [data-rk-puerto] title')].some((t) => t.textContent.includes('OLT Granada'))", 10)
        titulos = await p.evaluar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=odf] [data-rk-puerto] title')].map((t) => t.textContent)")
        assert titulos[4] == "Puerto 5 · OLT Granada puerto 1" and titulos[0] == "Puerto 1 · libre" and sum("OLT Granada" in t for t in titulos) == 3
        assert await p.errores() == []


def test_the_rack_has_three_levels_of_detail_and_shows_what_each_port_is_connected_to(zona):
    asyncio.run(_niveles(zona))


async def _lector(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF A", puertos=24)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.evaluar("window.Rack._st.datos.nodo.puede_editar = false; window.Rack._ajustar(); true")                  # a person who can only look
        c = await p.evaluar(POSICION_U + "(1, 1)")
        await _arrastrar(p, c["x"], c["y"] + 3, c["x"] + 40, c["y"] - 200)
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 1)]                                           # it did not move
        assert await p.evaluar("document.querySelector('#rk-prop [data-rk-accion]')") is None                            # and the actions are not offered
        assert await p.errores() == []


def test_a_person_who_can_only_look_sees_the_rack_but_cannot_change_it(zona):
    asyncio.run(_lector(zona))
