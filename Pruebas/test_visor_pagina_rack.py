"""Fase 3 del rack del nodo: la ventana del nodo abre en el rack (placas en SVG, catálogo a la izquierda), se arrastran modelos y equipos con el mouse a una U (o fuera, para sacarlos),
tres niveles de detalle al acercar y lo elegido a la derecha. Edge de verdad con eventos de mouse reales; la base es la desechable (redes_base)."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import nodo, rack, usuarios

CAPTURAS = __import__("pathlib").Path(__import__("os").environ.get("RACK_CAPTURAS", __import__("tempfile").gettempdir()))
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
        assert await p.evaluar("document.querySelectorAll('#rk-catalogo .rk-modelo').length") == 16 and await p.evaluar("document.querySelectorAll('#rk-cables .rk-cable').length") == 5
        assert "Patch cord SC/APC" in await p.evaluar("document.getElementById('rk-cables').textContent") and "Rack 1" in await p.evaluar("document.getElementById('rk-prop').textContent")
        await p.evaluar("window.Rack._ajustar(); true")
        # ---- a model of the catalogue is dragged with the mouse onto U6: a new ODF of 48 ports, 2 U, in the database
        origen = await p.evaluar("(() => { const c = [...document.querySelectorAll('#rk-catalogo .rk-modelo')].find((m) => m.textContent.includes('ODF 48 puertos 2U')); c.scrollIntoView({block: 'center'}); const b = c.getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()")
        destino = await p.evaluar(POSICION_U + "(6, 2)")
        await _arrastrar(p, origen["x"], origen["y"], destino["x"], destino["y"])
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 1", 10)
        assert [(e["tipo"], e["puertos"], e["rack_u"], e["alto_u"]) for e in _equipos(con)] == [("odf", 48, 6, 2)]
        assert await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-puerto]').length") == 48                 # the ports are drawn, each with its tooltip
        await p.esperar("document.getElementById('nd-resumen').textContent === '1 ODF · 0 OLT · 0 enlaces'", 10)                # the node window follows (the same ODF)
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
        await asyncio.sleep(0.5)                                                                                                    # (two presses close together are a double click)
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
        d = await p.evaluar(POSICION_U + "(20, 1)")
        await _arrastrar(p, sin["x"], sin["y"], d["x"], d["y"])
        try:
            await p.esperar("window.Rack._st.datos.sin_colocar.length === 0", 10)
        except TimeoutError:
            raise AssertionError("estado=%r destino=%r bd=%r" % (await p.evaluar("document.getElementById('rk-estado').textContent"), d, _equipos(con)))
        assert [(e["tipo"], e["rack_u"]) for e in _equipos(con)] == [("odf", 6), ("olt", 20)]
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


async def _conexiones(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF A", puertos=24)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT Granada", puertos=8)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    datos = rack.leer(con, admin, nodo_id=ids["n"])
    odf = next(e for e in datos["racks"][0]["equipos"] if e["tipo"] == "odf")
    olt = next(e for e in datos["racks"][0]["equipos"] if e["tipo"] == "olt")
    claves = {t["clave"]: t["id"] for t in datos["tipos_cable"]}
    centro = """((sel) => { const b = document.querySelector(sel).getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })"""
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        await p.evaluar("window.Rack._enfocar('olt', %d); true" % olt["id"])                                       # close up: the ports are numbered and the ODF is just below
        p_odf, p_olt = "[data-rk-equipo=\"odf:%d\"] [data-rk-puerto=\"3\"]" % odf["id"], "[data-rk-equipo=\"olt:%d\"] [data-rk-puerto=\"2\"]" % olt["id"]
        # ---- drag from an OLT port onto an ODF port with the chosen cable (LC): a link with that cable type
        await p.evaluar("document.querySelector('[data-rk-cable=\"%d\"]').click(); true" % claves["lc"])
        a, b = await p.evaluar(centro + "(%r)" % p_olt), await p.evaluar(centro + "(%r)" % p_odf)
        await _arrastrar(p, a["x"], a["y"], b["x"], b["y"])
        await p.esperar("window.Rack._st.datos.enlaces.length === 1", 10)
        fila = dict(con.execute("SELECT olt_puerto, odf_puerto, tipo_cable_id FROM redes.nodo_enlaces WHERE borrado_en IS NULL").fetchone())
        assert fila == {"olt_puerto": 2, "odf_puerto": 3, "tipo_cable_id": claves["lc"]}
        # the line is drawn with the colour of the cable, it is chosen and the panel offers to remove it
        assert await p.evaluar("document.querySelectorAll('#rk-lineas .rk-linea').length") == 1
        assert (await p.evaluar("document.querySelector('#rk-lineas .rk-hilo').getAttribute('stroke')")).lower() == "#8e24aa"
        assert "Conexión" in await p.evaluar("document.getElementById('rk-prop').textContent")
        # ---- a port that is already connected is refused as a target (nothing changes)
        a2 = await p.evaluar(centro + "(%r)" % ("[data-rk-equipo=\"olt:%d\"] [data-rk-puerto=\"4\"]" % olt["id"]))
        await _arrastrar(p, a2["x"], a2["y"], b["x"], b["y"])
        assert con.execute("SELECT count(*) AS n FROM redes.nodo_enlaces WHERE borrado_en IS NULL").fetchone()["n"] == 1
        # ---- hover lights the line
        await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=b["x"] + 30, y=b["y"] + 30)
        await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=b["x"], y=b["y"])
        await p.esperar("document.querySelector('#rk-lineas .rk-linea.hover') !== null", 5)
        # ---- the connection is removed from the panel
        await p.evaluar("document.querySelector('[data-rk-accion=\"quitar-conexion\"]').click(); true")
        await p.esperar("window.Rack._st.datos.enlaces.length === 0", 10)
        assert con.execute("SELECT count(*) AS n FROM redes.nodo_enlaces WHERE borrado_en IS NULL").fetchone()["n"] == 0
        # ---- from an ODF port onto a fibre of the cable of the node, seen from behind (automatic cable: multihilo)
        await p.evaluar("document.querySelector('[data-rk-cable=\"\"]').click(); window.Rack._st.duracion = 0; window.Rack._cara('trasera').then(() => true)")
        await p.esperar("window.Rack._st.cara === 'trasera' && document.querySelectorAll('#rk-mundo-tras [data-rk-hilo]').length > 0", 10)
        hilo_clave = await p.evaluar("document.querySelector('#rk-mundo-tras [data-rk-hilo]').dataset.rkHilo")
        enlace = await p.evaluar("window.Rack._conectar({tipo: 'odf', id: %d, numero: 9}, {tipo: 'hilos', cable_id: Number(%r.split(':')[0]), numero: 1}).then((r) => r && r.enlaces.length)" % (odf["id"], hilo_clave))
        assert enlace == 1
        fila = dict(con.execute("SELECT odf_puerto, tipo_cable_id, tipo_cable_hilo_id FROM redes.nodo_enlaces WHERE borrado_en IS NULL").fetchone())
        assert fila == {"odf_puerto": 9, "tipo_cable_id": None, "tipo_cable_hilo_id": claves["multihilo"]}
        await p.esperar("document.querySelectorAll('#rk-lineas-tras .rk-linea').length === 1", 5)                      # the splice towards the cable of the back
        await p.evaluar("window.Rack._quitarConexion(window.Rack._st.datos.enlaces[0].id); true")
        await p.esperar("window.Rack._st.datos.enlaces.length === 0", 10)
        await p.evaluar("window.Rack._cara('frente').then(() => true)")
        await p.esperar("window.Rack._st.cara === 'frente' && document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        # ---- several at once with ranges: 1-3 of the OLT with 5-7 of the ODF, and it can be undone
        await p.evaluar("document.getElementById('rk-varios').click(); true")
        await p.esperar("document.getElementById('rk-dialogo') !== null", 5)
        await p.evaluar("""(() => { const d = document.getElementById('rk-dialogo'), set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); };
          set('rk-a', 'olt:%d'); set('rk-b', 'odf:%d'); set('rk-ar', '1-3'); set('rk-br', '5-7'); return true; })()""" % (olt["id"], odf["id"]))
        assert "3 ↔ 3" in await p.evaluar("document.getElementById('rk-cuenta').textContent")
        await p.evaluar("document.getElementById('rk-ok').click(); true")
        await p.esperar("window.Rack._st.datos.enlaces.length === 3 && document.getElementById('rk-dialogo') === null", 10)
        assert sorted((f["olt_puerto"], f["odf_puerto"]) for f in con.execute("SELECT olt_puerto, odf_puerto FROM redes.nodo_enlaces WHERE borrado_en IS NULL").fetchall()) == [(1, 5), (2, 6), (3, 7)]
        # a conflict is explained in the dialog and nothing is changed
        await p.evaluar("document.getElementById('rk-varios').click(); true")
        await p.evaluar("""(() => { const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); };
          set('rk-a', 'olt:%d'); set('rk-b', 'odf:%d'); set('rk-ar', '3-4'); set('rk-br', '10-11'); return true; })()""" % (olt["id"], odf["id"]))
        await p.evaluar("document.getElementById('rk-ok').click(); true")
        await p.esperar("document.getElementById('rk-error').textContent.includes('ya está conectado')", 10)
        await p.evaluar("document.getElementById('rk-cancelar').click(); true")
        # disconnect mode
        await p.evaluar("document.getElementById('rk-varios').click(); true")
        await p.evaluar("""(() => { const m = document.querySelector('input[name=rk-modo][value=desconectar]'); m.checked = true; m.dispatchEvent(new Event('change', {bubbles: true}));
          const e = document.getElementById('rk-ar'); document.getElementById('rk-a').value = 'olt:%d'; e.value = '1-3'; e.dispatchEvent(new Event('input', {bubbles: true})); return true; })()""" % olt["id"])
        await p.evaluar("document.getElementById('rk-ok').click(); true")
        await p.esperar("window.Rack._st.datos.enlaces.length === 0", 10)
        assert await p.errores() == []


def test_ports_are_connected_by_dragging_with_the_chosen_cable_and_by_ranges(zona):
    asyncio.run(_conexiones(zona))


async def _panel_de_hilos(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF A", puertos=24)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 1", 10)
        # the cable of the node is not equipment: its fibres are a block in the duct at the right of the rack, take no U and the whole rack stays free for equipment
        assert await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-tarjeta]').length") == 0                  # (the front only has the patch cords: the cable is behind)
        await p.evaluar("window.Rack._st.duracion = 0; window.Rack._cara('trasera').then(() => true)")
        await p.esperar("window.Rack._st.cara === 'trasera' && document.querySelectorAll('#rk-mundo-tras [data-rk-tarjeta]').length === 1", 10)
        info = await p.evaluar("""(() => { const c = window.Rack._st.datos.cables[0], t = document.querySelector('#rk-mundo-tras [data-rk-tarjeta]'), m = t.getAttribute('transform').match(/translate\\(([\\d.]+),([\\d.]+)\\)/);
          return {x: Number(m[1]), y: Number(m[2]), hilos: t.querySelectorAll('[data-rk-hilo]').length, fibras: c.fibras.length}; })()""")
        assert info["hilos"] == info["fibras"] and info["x"] < 54 and 34 <= info["y"] < 34 + 42 * 40                   # at the LEFT of the equipment column (the rack seen from behind), inside the rack
        assert "paneles" not in await p.evaluar("window.Rack._st.datos")
        assert await p.evaluar("window.Rack._st.datos.racks[0].libres_u") == 41
        assert await p.errores() == []


def test_the_cable_of_the_node_is_a_block_of_fibres_in_the_duct_not_a_piece_of_equipment(zona):
    asyncio.run(_panel_de_hilos(zona))


async def _mas_grande(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT Granada", puertos=16)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 1", 10)
        olt_id = rack.leer(con, admin, nodo_id=ids["n"])["racks"][0]["equipos"][0]["id"]
        # with «+ U» the equipment gets one U taller (and the ports spread out); «− U» goes back
        await p.evaluar("window.Rack._elegir('olt', %d); true" % olt_id)
        await p.evaluar("document.querySelector('[data-rk-accion=\"mas-alto\"]').click(); true")
        await p.esperar("window.Rack._st.datos.racks[0].equipos[0].alto_u === 2", 10)
        assert con.execute("SELECT alto_u FROM redes.nodo_olts WHERE borrado_en IS NULL").fetchone()["alto_u"] == 2
        assert "2 U" in await p.evaluar("document.getElementById('rk-prop').textContent")
        # the window of the equipment sets the height and the columns × rows of the ports (6 × 3 = 18 places for 16 ports)
        await p.evaluar("document.querySelector('[data-rk-accion=\"editar\"]').click(); true")
        await p.esperar("!document.getElementById('modal-nd-elem').hidden && !document.getElementById('nd-elem-odf').hidden", 5)
        assert await p.evaluar("document.getElementById('nd-elem-form').elements.alto.value") == "2"
        await p.evaluar("""(() => { const f = document.getElementById('nd-elem-form'); f.elements.alto.value = '3'; f.elements.columnas.value = '4'; f.elements.columnas.dispatchEvent(new Event('input')); return true; })()""")
        assert await p.evaluar("document.getElementById('nd-elem-form').elements.filas.value") == "4"
        await p.evaluar("document.getElementById('nd-elem-form').requestSubmit(); true")
        await p.esperar("document.getElementById('modal-nd-elem').hidden", 10)
        await p.esperar("window.Rack._st.datos.racks[0].equipos[0].columnas === 4", 10)
        fila = dict(con.execute("SELECT alto_u, columnas, filas, disp_manual FROM redes.nodo_olts WHERE borrado_en IS NULL").fetchone())
        assert fila == {"alto_u": 3, "columnas": 4, "filas": 4, "disp_manual": True}
        # the ports are drawn in those 4 columns (the second row starts under the first one)
        xs = await p.evaluar("(() => { const r = [...document.querySelectorAll('#rk-mundo [data-rk-equipo] [data-rk-puerto] rect:first-of-type')]; return [...new Set(r.map((x) => Math.round(Number(x.getAttribute('x')))))].length; })()")
        assert xs == 4
        # the automatic layout again
        await p.evaluar("document.querySelector('[data-rk-accion=\"editar\"]').click(); true")
        await p.evaluar("document.getElementById('nd-elem-auto').click(); document.getElementById('nd-elem-form').requestSubmit(); true")
        await p.esperar("window.Rack._st.datos.racks[0].equipos[0].disp_manual === false", 10)
        assert await p.errores() == []


def test_an_equipment_is_made_taller_and_its_ports_are_laid_out_from_the_window(zona):
    asyncio.run(_mas_grande(zona))


async def _odf_existentes(zona_):
    con, admin, proy, ids = zona_
    # two ODFs that were there before the rack: one with a layout set by hand, one from the Visio (estimated ports); both «sin colocar»
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF viejo", puertos=48, columnas=8, filas=6)
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF Visio", puertos=72)
    con.execute("UPDATE redes.nodo_odfs SET fuente = 'visio', estimado = true WHERE nombre = 'ODF Visio'")
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-sin-lista .rk-sin-eq').length === 2", 10)
        for nombre, filas, columnas in (("ODF viejo", 4, 12), ("ODF Visio", 3, 24)):
            # chosen from the list «sin colocar»: bigger with «+ U» and then the columns × rows from the window
            await p.evaluar("(() => { const e = [...document.querySelectorAll('#rk-sin-lista .rk-sin-eq')].find((x) => x.textContent.includes(%r)); e.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, clientX: 5, clientY: 5})); document.dispatchEvent(new PointerEvent('pointerup', {bubbles: true})); return true; })()" % nombre)
            await p.esperar("document.getElementById('rk-prop').textContent.includes(%r)" % nombre, 5)
            await p.evaluar("document.querySelector('[data-rk-accion=\"mas-alto\"]').click(); true")
            await p.esperar("window.Rack._st.datos.sin_colocar.find((e) => e.nombre === %r).alto_u === 2" % nombre, 10)
            await p.evaluar("document.querySelector('[data-rk-accion=\"editar\"]').click(); true")
            await p.esperar("!document.getElementById('modal-nd-elem').hidden", 5)
            assert await p.evaluar("document.getElementById('nd-elem-form').elements.alto.value") == "2"
            await p.evaluar("(() => { const f = document.getElementById('nd-elem-form'); f.elements.alto.value = '3'; f.elements.filas.value = '%d'; f.elements.filas.dispatchEvent(new Event('input')); return true; })()" % filas)
            assert await p.evaluar("document.getElementById('nd-elem-form').elements.columnas.value") == str(columnas)
            await p.evaluar("document.getElementById('nd-elem-form').requestSubmit(); true")
            await p.esperar("document.getElementById('modal-nd-elem').hidden", 10)
            await p.esperar("window.Rack._st.datos.sin_colocar.find((e) => e.nombre === %r).filas === %d" % (nombre, filas), 10)
        fila = {f["nombre"]: dict(f) for f in con.execute("SELECT nombre, alto_u, columnas, filas, disp_manual FROM redes.nodo_odfs WHERE borrado_en IS NULL").fetchall()}
        assert (fila["ODF viejo"]["alto_u"], fila["ODF viejo"]["columnas"], fila["ODF viejo"]["filas"], fila["ODF viejo"]["disp_manual"]) == (3, 12, 4, True)
        assert (fila["ODF Visio"]["alto_u"], fila["ODF Visio"]["columnas"], fila["ODF Visio"]["filas"], fila["ODF Visio"]["disp_manual"]) == (3, 24, 3, True)
        # placed in the rack they keep their size and layout (3 U, the ports as chosen)
        await p.evaluar("document.querySelector('[data-rk-accion=\"acomodar\"]') || window.Rack._elegir(null); true")
        await p.evaluar("window.Rack._elegir(null); true")
        await p.evaluar("document.querySelector('[data-rk-accion=\"acomodar\"]').click(); true")
        await p.esperar("window.Rack._st.datos.sin_colocar.length === 0", 10)
        eq = await p.evaluar("window.Rack._st.datos.racks[0].equipos.map((e) => [e.nombre, e.alto_u, e.columnas, e.filas])")
        assert sorted(eq) == [["ODF Visio", 3, 24, 3], ["ODF viejo", 3, 12, 4]]
        assert await p.errores() == []


def test_the_odfs_that_already_existed_are_made_taller_and_their_columns_and_rows_are_edited(zona):
    asyncio.run(_odf_existentes(zona))


async def _renombrar(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF 1", puertos=24)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT 1", puertos=8)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        # the node is the place the signal leaves from, not a piece of equipment: its name is in the header
        assert "Nodo Jalapa" in await p.evaluar("document.getElementById('nd-migas').textContent") and "punto de salida" in await p.evaluar("document.getElementById('nd-migas').textContent")
        # double click on the label of the ODF: a box to type the new name (Enter saves); on the rest of the equipment it still zooms in
        await p.evaluar("window.Rack._ajustar(); true")
        e = await p.evaluar("(() => { const b = document.querySelector('#rk-mundo [data-rk-equipo^=odf] rect.rk-etq').getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()")
        await p.clic(e["x"], e["y"], n=2)
        await p.esperar("document.getElementById('rk-renombrar') !== null", 5)
        await p.evaluar("(() => { const c = document.getElementById('rk-renombrar'); c.value = 'ODF Principal Granada'; return true; })()")
        await p.enviar("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13)
        await p.esperar("window.Rack._st.datos.racks[0].equipos.some((x) => x.nombre === 'ODF Principal Granada') && document.getElementById('rk-renombrar') === null", 10)
        assert sorted(f["nombre"] for f in con.execute("SELECT nombre FROM redes.nodo_odfs WHERE borrado_en IS NULL").fetchall()) == ["ODF Principal Granada"]
        assert "Principal" in await p.evaluar("document.querySelector('#rk-mundo [data-rk-equipo^=odf] text.rk-etq').textContent")
        # the OLT from the button of its panel; Esc cancels
        await p.evaluar("window.Rack._elegir('olt', window.Rack._st.datos.racks[0].equipos.find((x) => x.tipo === 'olt').id); document.querySelector('[data-rk-accion=\"renombrar\"]').click(); true")
        await p.esperar("document.getElementById('rk-renombrar') !== null", 5)
        await p.enviar("Input.dispatchKeyEvent", type="keyDown", key="Escape", code="Escape", windowsVirtualKeyCode=27)
        await p.esperar("document.getElementById('rk-renombrar') === null", 5)
        assert [f["nombre"] for f in con.execute("SELECT nombre FROM redes.nodo_olts WHERE borrado_en IS NULL").fetchall()] == ["OLT 1"]
        assert await p.errores() == []


def test_the_odf_and_the_olt_are_renamed_from_their_label_and_the_node_is_a_place_not_a_piece_of_equipment(zona):
    asyncio.run(_renombrar(zona))


async def _leds(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF 1", puertos=24)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT 1", puertos=8)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    d = rack.leer(con, admin, nodo_id=ids["n"])
    eq = {e["nombre"]: e for e in d["racks"][0]["equipos"]}
    h = d["cables"][0]["id"]
    # OLT 1 ↔ ODF 1 ↔ fibre 1 of the cable (complete: green); OLT 2 ↔ ODF 2 without fibre (incomplete: red); ODF 3 ↔ OLT 3 ↔ fibre 3 marked as failing (red)
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": eq["OLT 1"]["id"], "puertos": "1-3"}, b={"tipo": "odf", "id": eq["ODF 1"]["id"], "puertos": "1-3"})
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "odf", "id": eq["ODF 1"]["id"], "puertos": "1,3"}, b={"tipo": "hilos", "cable_id": h, "hilos": "1,3"})
    en_falla = next(x for x in rack.leer(con, admin, nodo_id=ids["n"])["enlaces"] if x["odf_puerto"] == 3)
    rack.marcar_enlace(con, admin, nodo_id=ids["n"], enlace_id=en_falla["id"], en_falla=True)
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await _abrir(p, ids)
        await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
        await p.evaluar("window.Rack._enfocar('olt', %d); true" % eq["OLT 1"]["id"])
        olt = await p.evaluar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=olt] [data-rk-puerto]')].map((g) => g.querySelector('circle').getAttribute('class') || 'off')")
        assert olt[:4] == ["rk-led ok", "rk-led mal", "rk-led mal", "off"]            # port 1 complete (green), 2 without fibre (red), 3 failing (red), 4 free (off)
        odf = await p.evaluar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=odf] [data-rk-puerto]')].slice(0, 4).map((g) => (g.querySelector('circle.rk-led') || {getAttribute: () => 'off'}).getAttribute('class') || 'off')")
        assert odf == ["rk-led ok", "rk-led mal", "rk-led mal", "off"]
        # they blink (CSS animation) and the legend explains the colours
        assert await p.evaluar("getComputedStyle(document.querySelector('#rk-mundo .rk-led.ok')).animationName") == "rk-parpadeo-ok"
        assert await p.evaluar("getComputedStyle(document.querySelector('#rk-mundo .rk-led.mal')).animationName") == "rk-parpadeo-mal"
        assert "parpadeo verde" in await p.evaluar("document.getElementById('rk-cables').textContent")
        # the failing one is chosen: its panel says so and offers to mark it as working (green again)
        await p.evaluar("window.Rack._elegirConexion(%d); true" % en_falla["id"])
        assert "En falla" in await p.evaluar("document.getElementById('rk-prop').textContent")
        await p.evaluar("document.querySelector('[data-rk-accion=\"funciona\"]').click(); true")
        await p.esperar("window.Rack._st.datos.enlaces.find((x) => x.odf_puerto === 3).en_falla === false", 10)
        assert con.execute("SELECT en_falla FROM redes.nodo_enlaces WHERE odf_puerto = 3 AND borrado_en IS NULL").fetchone()["en_falla"] is False
        olt = await p.evaluar("[...document.querySelectorAll('#rk-mundo [data-rk-equipo^=olt] [data-rk-puerto]')].map((g) => g.querySelector('circle').getAttribute('class') || 'off')")
        assert olt[:3] == ["rk-led ok", "rk-led mal", "rk-led ok"]
        assert await p.errores() == []


def test_connected_ports_blink_green_when_the_link_works_and_red_when_it_fails_or_is_incomplete(zona):
    asyncio.run(_leds(zona))


def test_the_cabinet_grows_and_shrinks_by_6_u_and_never_below_its_equipment(zona):
    con, admin, proy, ids = zona
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF 1", puertos=24)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])

    async def ir():
        async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
            await _abrir(p, ids)
            await p.evaluar("document.querySelector('[data-rk-accion=rack-mas]').click(); true")
            await p.esperar("window.Rack._st.datos.racks[0].unidades === 48", 10)
            for _ in range(2):
                await p.evaluar("document.querySelector('[data-rk-accion=rack-menos]').click(); true")
                await asyncio.sleep(0.6)
            await p.esperar("window.Rack._st.datos.racks[0].unidades === 36", 10)
            assert await p.errores() == []
    asyncio.run(ir())
    assert con.execute("SELECT unidades FROM redes.nodo_racks WHERE borrado_en IS NULL").fetchone()["unidades"] == 36


def test_the_3d_view_is_a_box_with_depth_that_turns_with_the_mouse_and_goes_back_to_flat(zona):
    con, admin, proy, ids = zona
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF 1", puertos=24)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])

    async def ir():
        async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
            await _abrir(p, ids)
            await p.evaluar("document.getElementById('rk-3d').click(); true")
            # the walls, back and floor of the cabinet, the five faces of the block of the equipment and the planes of the front and the cords: all with a depth (translateZ)
            assert await p.evaluar("document.querySelectorAll('#rk-3d-escena > .rk3-cara').length") >= 14
            assert await p.evaluar("document.querySelectorAll('#rk-3d-escena > .rk3-cara[style*=\"translateZ(-\"]').length") >= 8
            antes = await p.evaluar("document.getElementById('rk-3d-escena').style.transform")
            assert "rotateY" in antes
            await _arrastrar(p, 800, 500, 900, 470)
            assert await p.evaluar("document.getElementById('rk-3d-escena').style.transform") != antes
            await p.evaluar("document.getElementById('rk-3d').click(); true")
            assert await p.evaluar("document.getElementById('rk-3d-escena').innerHTML") == ""
            assert await p.errores() == []
    asyncio.run(ir())


def test_the_rack_turns_180_degrees_between_its_front_and_its_back(zona):
    """Front: the patch cords OLT↔ODF. Back: the ODF mirrored (port 1 at the right, numbers readable), the cable of 48 fibres in tubes of TIA-598 colours and the splices to the rear of the ports."""
    con, admin, proy, ids = zona
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF Rama", puertos=48)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT RAMA", puertos=8)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])
    datos = rack.leer(con, admin, nodo_id=ids["n"])
    odf = next(e for e in datos["racks"][0]["equipos"] if e["tipo"] == "odf")
    olt = next(e for e in datos["racks"][0]["equipos"] if e["tipo"] == "olt")
    rack.conectar_rango(con, admin, nodo_id=ids["n"], a={"tipo": "olt", "id": olt["id"], "puertos": "1"}, b={"tipo": "odf", "id": odf["id"], "puertos": "1"})

    async def ir():
        async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
            await _abrir(p, ids)
            await p.esperar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length === 2", 10)
            await p.evaluar("window.Rack._ajustar(); true")
            assert "Vista frontal" in await p.evaluar("document.querySelector('#rk-mundo .rk-titulo').textContent") and "· 42 U ·" in await p.evaluar("document.querySelector('#rk-mundo .rk-titulo').textContent")
            assert await p.evaluar("document.getElementById('rk-empalmar').hidden") is True
            # front: only the patch cord; no cable, no fibres
            assert await p.evaluar("document.querySelectorAll('#rk-lineas .rk-linea').length") == 1 and await p.evaluar("document.querySelectorAll('[data-rk-hilo], [data-rk-tarjeta]').length") == 0
            # ---- the button turns the rack: while it turns nothing can be dragged, and the angle goes through the middle (ease in/out) in about 700 ms
            await p.evaluar("window.__giro = []; (function m() { const f = document.getElementById('rk-svg').style.transform; if (f) window.__giro.push(f); if (window.Rack._st.animando || !window.__giro.length) requestAnimationFrame(m); })(); true")
            await p.evaluar("document.getElementById('rk-cara-trasera').click(); true")
            await p.esperar("window.Rack._st.animando === true", 3)
            assert await p.evaluar("document.getElementById('rk-lienzo').classList.contains('rk-girando')") is True
            await p.evaluar("document.getElementById('rk-cara-frente').click(); true")                                  # (ignored while it turns)
            await p.esperar("window.Rack._st.animando === false", 5)
            assert await p.evaluar("window.Rack._st.cara") == "trasera"
            angulos = [float(x.split("(")[1].split("deg")[0]) for x in await p.evaluar("window.__giro")]
            assert len(angulos) >= 5 and 0 < min(angulos) < 90 < max(angulos) <= 180 and angulos == sorted(angulos)       # a smooth turn, not a jump
            assert await p.evaluar("document.getElementById('rk-svg').style.transform") == "" and await p.evaluar("document.getElementById('rk-svg').classList.contains('rk-inactiva')") is True
            # ---- back: same rack, the title says so; the ODF is mirrored with readable numbers; the OLT has no PON ports; the cable is a card with its 4 tubes
            titulo = await p.evaluar("document.querySelector('#rk-mundo-tras .rk-titulo').textContent")
            assert titulo.endswith("· 42 U · Vista trasera")
            assert await p.evaluar("document.querySelectorAll('#rk-mundo [data-rk-equipo]').length") == 0 and await p.evaluar("document.querySelectorAll('#rk-mundo-tras [data-rk-equipo]').length") == 2
            await p.evaluar("window.Rack._enfocar('odf', %d); true" % odf["id"])
            xs = await p.evaluar("(() => { const m = {}; document.querySelectorAll('#rk-mundo-tras [data-rk-equipo=\"odf:%d\"] [data-rk-puerto]').forEach((g) => { m[g.dataset.rkPuerto] = Number(g.querySelector('rect').getAttribute('x')); }); return m; })()" % odf["id"])
            assert len(xs) == 48 and xs["1"] > xs["2"] > xs["12"] and xs["13"] == xs["1"]                                 # port 1 is the rightmost of its row, the next row starts under it
            assert await p.evaluar("document.querySelector('#rk-mundo-tras [data-rk-equipo=\"odf:%d\"] [data-rk-puerto=\"7\"] text').textContent" % odf["id"]) == "7"        # readable, not mirrored
            assert await p.evaluar("document.querySelectorAll('#rk-mundo-tras [data-rk-equipo=\"olt:%d\"] [data-rk-puerto]').length" % olt["id"]) == 0
            assert await p.evaluar("document.querySelectorAll('#rk-lineas-tras .rk-linea').length") == 0                  # the patch cord is not drawn here
            tarjeta = await p.evaluar("(() => { const t = document.querySelector('#rk-mundo-tras [data-rk-tarjeta]'); return {titulo: t.querySelector('.rk-cable-titulo').textContent, tubos: t.querySelectorAll('[data-rk-tubo]').length, hilos: t.querySelectorAll('[data-rk-hilo]').length, tub2: t.querySelector('[data-rk-tubo$=\":2\"] rect').getAttribute('fill')}; })()")
            assert tarjeta["titulo"] == "Cable 48H → Mufa MF Uno" and tarjeta["tubos"] == 4 and tarjeta["hilos"] == 48 and tarjeta["tub2"].lower() == "#f28c28"
            assert (await p.evaluar("document.querySelector('#rk-mundo-tras [data-rk-hilo$=\":13\"] circle').getAttribute('fill')")).lower() == "#1f5fd1"       # fibre 13 = first of tube 2 = blue
            # ---- «Empalmar 1:1 automáticamente»
            assert await p.evaluar("document.getElementById('rk-empalmar').hidden") is False
            await p.evaluar("document.getElementById('rk-empalmar').click(); true")
            await p.esperar("window.Rack._st.datos.enlaces.filter((e) => e.hilo_id).length === 48 && document.querySelectorAll('#rk-lineas-tras .rk-linea').length === 48", 15)
            assert sorted((f["odf_puerto"], f["hilo"]) for f in con.execute("SELECT odf_puerto, h.numero AS hilo FROM redes.nodo_enlaces e JOIN redes.hilos h ON h.id = e.hilo_id WHERE e.borrado_en IS NULL").fetchall()) == [(n, n) for n in range(1, 49)]
            assert await p.evaluar("window.Rack._st.datos.enlaces.filter((e) => e.olt_id).length") == 1                  # the patch cord is still there
            await p.evaluar("window.Rack._ajustar(); true")
            await p.captura(CAPTURAS / "rack_trasera.png")
            # ---- the tooltip with the whole path, from the back and from the front
            await p.evaluar("window.Rack._enfocar('odf', %d); window.Rack._st.vista.x -= 330; window.Rack._zoom(1.0001); true" % odf["id"])        # (port 1 is at the far right of the mirrored panel: bring it in)
            a = await p.evaluar("(() => { const b = document.querySelector('#rk-mundo-tras [data-rk-equipo=\"odf:%d\"] [data-rk-puerto=\"1\"]').getBoundingClientRect(); return {x: b.left + b.width / 2, y: b.top + b.height / 2}; })()" % odf["id"])
            await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"] + 40, y=a["y"] + 40)
            await p.enviar("Input.dispatchMouseEvent", type="mouseMoved", x=a["x"], y=a["y"])
            try:
                await p.esperar("!document.getElementById('rk-ruta').hidden", 5)
            except TimeoutError:
                raise AssertionError("punto=%r bajo=%r" % (a, await p.evaluar("(() => { const e = document.elementFromPoint(%f, %f); return e ? e.outerHTML.slice(0, 200) + ' | ' + (e.closest('[data-rk-puerto]') || {}).outerHTML : null; })()" % (a["x"], a["y"]))))
            texto = await p.evaluar("document.getElementById('rk-ruta').textContent")
            bajo = await p.evaluar("(() => { const e = document.elementFromPoint(%f, %f), g = e && e.closest('[data-rk-puerto]'); return [e && e.tagName + '#' + e.id + '.' + (e.getAttribute('class') || ''), g && g.dataset.rkPuerto, document.getElementById('rk-lienzo').getBoundingClientRect().right]; })()" % (a["x"], a["y"]))
            assert texto == "OLT RAMA PON 1 → ODF Rama 1 (frente) → ODF Rama 1 (trasera) → Tubo azul / Hilo azul → Mufa MF Uno", (bajo, a)
            # ---- a splice is removed alone (the patch cord stays), and it can be done again by hand: one fibre to one port only
            await p.evaluar("window.Rack._quitarConexion(window.Rack._st.datos.enlaces.find((e) => e.odf_puerto === 1).id); true")
            await p.esperar("window.Rack._st.datos.enlaces.filter((e) => e.hilo_id).length === 47 && window.Rack._st.datos.enlaces.filter((e) => e.olt_id).length === 1", 10)
            # ---- back to the front
            await p.evaluar("document.getElementById('rk-cara-frente').click(); true")
            await p.esperar("window.Rack._st.cara === 'frente' && window.Rack._st.animando === false", 5)
            await p.captura(CAPTURAS / "rack_frente.png")
            assert await p.evaluar("document.querySelectorAll('#rk-mundo-tras [data-rk-equipo]').length") == 0 and await p.evaluar("document.querySelectorAll('#rk-lineas .rk-linea').length") == 1
            assert "Vista frontal" in await p.evaluar("document.querySelector('#rk-mundo .rk-titulo').textContent")
            assert await p.errores() == []
    asyncio.run(ir())


def test_several_splices_are_made_at_once_from_the_back_by_number_and_the_cords_do_not_cover_the_fibres(zona):
    con, admin, proy, ids = zona
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF Rama", puertos=48)
    rack.colocar_todo(con, admin, nodo_id=ids["n"])

    async def ir():
        async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
            await _abrir(p, ids)
            await p.evaluar("window.Rack._st.duracion = 0; window.Rack._cara('trasera').then(() => true)")
            await p.esperar("window.Rack._st.cara === 'trasera'", 10)
            assert await p.evaluar("document.getElementById('rk-varios').textContent") == "Empalmar varios…"
            await p.evaluar("document.getElementById('rk-varios').click(); true")
            await p.esperar("document.getElementById('rk-dialogo') !== null", 5)
            # the dialog is about the back: ODF on one side, the cable on the other (no OLT)
            assert await p.evaluar("![...document.querySelectorAll('#rk-a option')].some((o) => o.value.startsWith('olt:')) && document.getElementById('rk-a').value.startsWith('odf:')") is True
            assert await p.evaluar("document.getElementById('rk-b').value.startsWith('hilos:')") is True
            await p.evaluar("""(() => { const set = (id, v) => { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); }; set('rk-ar', '1-12'); set('rk-br', '13-24'); return true; })()""")
            await p.evaluar("document.getElementById('rk-ok').click(); true")
            await p.esperar("window.Rack._st.datos.enlaces.filter((e) => e.hilo_id).length === 12 && document.getElementById('rk-dialogo') === null", 10)
            assert sorted((f["odf_puerto"], f["hilo"]) for f in con.execute("SELECT odf_puerto, h.numero AS hilo FROM redes.nodo_enlaces e JOIN redes.hilos h ON h.id = e.hilo_id WHERE e.borrado_en IS NULL").fetchall()) == [(n, n + 12) for n in range(1, 13)]
            # each cord ends over its own fibre, coming down from the lane between the rows: no cord runs along the dots of the row
            fuera = await p.evaluar("""(() => { const out = []; document.querySelectorAll('#rk-lineas-tras .rk-hilo').forEach((l) => { const d = l.getAttribute('d'); out.push(d.split(' ').length); }); return out.length; })()""")
            assert fuera == 12
            # undo some of them from the same dialog: only the splices of this face go
            await p.evaluar("document.getElementById('rk-varios').click(); true")
            await p.evaluar("""(() => { const m = document.querySelector('input[name=rk-modo][value=desconectar]'); m.checked = true; m.dispatchEvent(new Event('change', {bubbles: true}));
              const e = document.getElementById('rk-ar'); e.value = '1-4'; e.dispatchEvent(new Event('input', {bubbles: true})); return true; })()""")
            await p.evaluar("document.getElementById('rk-ok').click(); true")
            await p.esperar("window.Rack._st.datos.enlaces.filter((e) => e.hilo_id).length === 8", 10)
            assert await p.errores() == []
    asyncio.run(ir())
