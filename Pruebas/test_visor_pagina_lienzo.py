"""Esquema de zona (web/redes/lienzo.js) en la página real (Edge sin ventana, base desechable): la lista de la zona, arrastrar y soltar al lienzo (se guarda solo),
los cables entre lo colocado, «Conectar con cable», eliminar un cable y quitar una caja del esquema."""
import asyncio
import os
import tempfile
import json

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import proyectos, red, usuarios

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def _v(lat, lon):
    return {"lat": lat, "lon": lon}


@pytest.fixture
def zona(con_redes):
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": "Red existente – Jalapa", "codigo": "BASE-JAL", "zona": "Jalapa"})["proyecto"]
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={
        "elementos": [{"id": "n", "tipo": "nodo", "subtipo": "nodo", "nombre": "Nodo Jalapa", "lat": 12.1000, "lon": -86.3000},
                      {"id": "m1", "tipo": "mufa", "subtipo": "empalme", "nombre": "MF Uno", "lat": 12.1010, "lon": -86.3000},
                      {"id": "m2", "tipo": "mufa", "subtipo": "empalme", "nombre": "MF Dos", "lat": 12.1020, "lon": -86.3000}],
        "cables": [{"id": "k0", "nombre": "Troncal", "clase": "troncal", "hilos": 48, "origen_id": "n", "destino_id": "m1", "vertices": [_v(12.1000, -86.3000), _v(12.1010, -86.3000)]},
                   {"id": "k1", "nombre": "Distribución", "hilos": 24, "origen_id": "m1", "destino_id": "m2", "vertices": [_v(12.1010, -86.3000), _v(12.1020, -86.3000)]}]})
    return con, p, r["ids"]


def _consulta(con, sql, *a):
    return [dict(f) for f in con.execute(sql, a).fetchall()]


SOLTAR = """(id, dx, dy) => { const el = document.getElementById('lz-lienzo'), r = el.getBoundingClientRect(), dt = new DataTransfer();
  dt.setData('text/plain', 'lz:' + id);
  el.dispatchEvent(new DragEvent('dragover', {dataTransfer: dt, clientX: r.left + dx, clientY: r.top + dy, bubbles: true, cancelable: true}));
  el.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, clientX: r.left + dx, clientY: r.top + dy, bubbles: true, cancelable: true})); return true; }"""


async def _recorrido(zona):
    con, p, ids = zona
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p_:
        await p_.esperar("window.Esquema && window.Redes && window.Redes.disponible", 30)
        await p_.evaluar("window.Esquema.abrir(%d); true" % p["id"])
        await p_.esperar("document.querySelectorAll('#lz-lista .lz-item').length === 3", 15)
        assert "Jalapa" in await p_.evaluar("document.getElementById('lz-titulo').textContent")
        assert await p_.evaluar("document.getElementById('lz-cuenta').textContent") == "0 de 3 en el esquema"
        assert await p_.evaluar("document.getElementById('lz-vacio').hidden") is False
        # search in the list
        await p_.evaluar("(() => { const i = document.getElementById('lz-buscar'); i.value = 'uno'; i.dispatchEvent(new Event('input')); return true; })()")
        assert await p_.evaluar("[...document.querySelectorAll('#lz-lista .lz-nombre')].map(x => x.textContent)") == ["MF Uno"]
        await p_.evaluar("(() => { const i = document.getElementById('lz-buscar'); i.value = ''; i.dispatchEvent(new Event('input')); return true; })()")
        # drag the node and one mufa to the canvas; the other one with a double click
        await p_.evaluar("(%s)(%d, 120, 120)" % (SOLTAR, ids["n"]))
        await p_.evaluar("(%s)(%d, 420, 120)" % (SOLTAR, ids["m1"]))
        await p_.evaluar("document.querySelector('#lz-lista [data-lz-item=\"%d\"]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true" % ids["m2"])
        await p_.esperar("window.Esquema._st.cajas.size === 3 && window.Esquema._st.lineas.size === 2", 25)       # both cables of the zone are drawn
        await p_.esperar("document.getElementById('lz-estado').textContent.includes('Guardado')", 10)
        # the light: the trunk leaves the node (green dashes that run); the other cable has no splices yet (nothing known: no light)
        assert await p_.evaluar("window.Esquema._st.luces.map((l) => l.ok)") == [True] and await p_.evaluar("window.Esquema._st.animacion !== null") is True
        await p_.evaluar("document.getElementById('lz-luz').click(); true")
        assert await p_.evaluar("window.Esquema._st.luces.length") == 0 and await p_.evaluar("window.Esquema._st.animacion") is None
        await p_.evaluar("document.getElementById('lz-luz').click(); true")
        assert await p_.evaluar("window.Esquema._st.luces.length") == 1
        filas = _consulta(con, "SELECT elemento_id, x, y FROM redes.lienzo_elementos ORDER BY elemento_id")
        assert {f["elemento_id"] for f in filas} == set(ids.values()) and len(filas) == 3
        y = {f["elemento_id"]: f["y"] for f in filas}
        assert y[ids["n"]] > y[ids["m1"]] > y[ids["m2"]] and len({f["x"] for f in filas}) == 1                   # by real coordinates: north up, same longitude
        assert await p_.evaluar("document.getElementById('lz-cuenta').textContent") == "3 de 3 en el esquema"
        assert await p_.evaluar("document.querySelectorAll('#lz-lista .lz-item').length") == 0                     # what is placed leaves the list
        # the canvases follow the theme (bluish in the dark one); its grid follows the pan and the zoom; legend, zoom figure and the label under the pointer
        assert await p_.evaluar("document.body.classList.contains('tema-oscuro') && getComputedStyle(document.getElementById('lz-lienzo')).backgroundColor") == "rgb(0, 43, 54)"
        assert await p_.evaluar("getComputedStyle(document.getElementById('mu-lienzo')).backgroundColor") == "rgb(0, 43, 54)"
        assert "29, 96, 112" in await p_.evaluar("getComputedStyle(document.getElementById('lz-lienzo')).backgroundImage")      # the squared paper is still there in the dark theme
        if os.environ.get("CAPTURAS"):
            await p_.captura(os.path.join(tempfile.gettempdir(), "esquema_oscuro.png"))
        leyenda = await p_.evaluar("document.getElementById('lz-leyenda').innerText")
        assert "Nodo" in leyenda and "Mufa (empalme)" in leyenda and "48 hilos" in leyenda and "24 hilos" in leyenda
        await p_.evaluar("(() => { const s = window.Esquema._st.stage; s.scale({x: 1, y: 1}); s.position({x: 37, y: 53}); return true; })()")
        await p_.esperar("document.getElementById('lz-zoom').textContent === '100 %' && document.getElementById('lz-lienzo').style.getPropertyValue('--lz-x') === '37px'", 5)
        assert await p_.evaluar("(() => { const c = document.getElementById('lz-lienzo').style; return [c.getPropertyValue('--lz-c'), c.getPropertyValue('--lz-x'), c.getPropertyValue('--lz-y')]; })()") == ["24px", "37px", "53px"]
        await p_.evaluar("document.getElementById('lz-alejar').click(); document.getElementById('lz-alejar').click(); document.getElementById('lz-alejar').click(); true")
        await p_.esperar("document.getElementById('lz-zoom').textContent === '51 %'", 5)
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('mouseenter'); true" % ids["m1"])                 # too small to read: the name shows under the pointer
        assert "MF Uno" in await p_.evaluar("document.getElementById('lz-tip').hidden ? '' : document.getElementById('lz-tip').innerText")
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('mouseleave'); true" % ids["m1"])
        assert await p_.evaluar("document.getElementById('lz-tip').hidden") is True
        await p_.evaluar("document.getElementById('lz-ajustar').click(); true")
        # each box is a card with the symbol of its kind and the number of its cables; the overview shows
        assert await p_.evaluar("window.Esquema._st.cajas.get(%d).find('Path').length === 1 && window.Esquema._st.cajas.get(%d).find('Text').some(t => t.text() === '2')" % (ids["m1"], ids["m1"])) is True
        assert await p_.evaluar("document.getElementById('lz-mini').hidden") is False
        # several boxes at once (Ctrl + click), lined up; Ctrl+Z puts them back and Ctrl+Y lines them up again
        antes = await p_.evaluar("[...window.Esquema._st.pos].map(([id, q]) => [id, q.x, q.y])")
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('click'); window.Esquema._st.cajas.get(%d).fire('click', {evt: {ctrlKey: true}}); window.Esquema._st.cajas.get(%d).fire('click', {evt: {ctrlKey: true}}); true" % (ids["n"], ids["m1"], ids["m2"]))
        assert await p_.evaluar("window.Esquema._st.multi.size === 3 && !document.getElementById('lz-alinear').hidden && document.getElementById('lz-info').textContent.includes('3 cajas')") is True
        await p_.evaluar("document.querySelector('[data-lz-al=arr]').click(); true")
        assert await p_.evaluar("new Set([...window.Esquema._st.pos.values()].map(q => q.y)).size") == 1
        await p_.evaluar("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'z', ctrlKey: true, bubbles: true})); true")
        assert await p_.evaluar("[...window.Esquema._st.pos].map(([id, q]) => [id, q.x, q.y])") == antes
        await p_.evaluar("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'y', ctrlKey: true, bubbles: true})); true")
        assert await p_.evaluar("new Set([...window.Esquema._st.pos.values()].map(q => q.y)).size") == 1
        await p_.evaluar("document.getElementById('lz-deshacer').click(); true")
        assert await p_.evaluar("[...window.Esquema._st.pos].map(([id, q]) => [id, q.x, q.y])") == antes
        # cables at right angles (4 points when the boxes are not in line) or straight
        await p_.evaluar("(() => { const g = window.Esquema._st.cajas.get(%d); g.x(g.x() + 300); g.fire('dragmove'); return true; })()" % ids["m2"])
        assert await p_.evaluar("Math.max(...[...window.Esquema._st.lineas.values()].map(l => l.linea.points().length))") == 8
        await p_.evaluar("document.getElementById('lz-cables').click(); true")
        assert await p_.evaluar("Math.max(...[...window.Esquema._st.lineas.values()].map(l => l.linea.points().length))") == 4
        await p_.evaluar("document.getElementById('lz-cables').click(); true")
        # export: the whole schema as a PNG handed to the program
        await p_.evaluar("window.__exp = null; window.__stubs.guardar_imagen = (n, d, t) => { window.__exp = [n, d.slice(0, 22), t]; return {ok: true, ruta: 'C:/x.pdf'}; }; window.Esquema.exportar('pdf'); true")
        await p_.esperar("window.__exp && document.getElementById('lz-estado').textContent.includes('C:/x.pdf')", 10)
        exp = await p_.evaluar("window.__exp")
        assert exp[0].startswith("General - ") and "Jalapa" in exp[0] and exp[1:] == ["data:image/png;base64,", "pdf"]
        await asyncio.sleep(1.5)                                                                     # (what undo / redo left to save is saved)
        # while a single box is dragged it is alone on its own layer (one box redrawn per frame, not the whole schema); it goes back to the boxes when dropped
        await p_.evaluar("window.Esquema._st.multi.clear(); window.Esquema._st.cajas.get(%d).fire('dragstart'); true" % ids["m2"])
        assert await p_.evaluar("window.Esquema._st.cajas.get(%d).getLayer() === window.Esquema._st.capaArrastre" % ids["m2"]) is True
        # moving a box saves its new place
        await p_.evaluar("(() => { const g = window.Esquema._st.cajas.get(%d); g.x(900); g.y(300); g.fire('dragend'); return true; })()" % ids["m2"])
        assert await p_.evaluar("window.Esquema._st.cajas.get(%d).getLayer() === window.Esquema._st.capaCajas" % ids["m2"]) is True
        await p_.esperar("document.getElementById('lz-estado').textContent.includes('Guardado')", 10)
        assert _consulta(con, "SELECT x, y FROM redes.lienzo_elementos WHERE elemento_id = %s", ids["m2"]) == [{"x": 900.0, "y": 300.0}]
        # connect two boxes with a new cable
        await p_.evaluar("document.getElementById('lz-conectar').click(); true")
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('click'); true" % ids["n"])
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('click'); true" % ids["m2"])
        await p_.esperar("!document.getElementById('modal-lz-cable').hidden", 5)
        assert await p_.evaluar("document.getElementById('lz-cable-form').elements.nombre.value") == "Nodo Jalapa – MF Dos"
        await p_.evaluar("(() => { const f = document.getElementById('lz-cable-form'); f.elements.hilos.value = '12'; f.requestSubmit(); return true; })()")
        await p_.esperar("window.Esquema._st.lineas.size === 3", 25)
        nuevo = _consulta(con, "SELECT nombre, hilos, origen_id, destino_id FROM redes.cables WHERE nombre = 'Nodo Jalapa – MF Dos' AND borrado_en IS NULL")
        assert nuevo == [{"nombre": "Nodo Jalapa – MF Dos", "hilos": 12, "origen_id": ids["n"], "destino_id": ids["m2"]}]
        assert "Enlace" not in await p_.evaluar("document.getElementById('lz-info').textContent") and "12 hilos" in await p_.evaluar("document.getElementById('lz-info').textContent")
        # delete that cable (asks first)
        assert await p_.evaluar("document.getElementById('lz-eliminar-cable').disabled") is False
        await p_.evaluar("document.getElementById('lz-eliminar-cable').click(); true")
        await p_.esperar("!document.getElementById('modal-confirmar').hidden", 5)
        await p_.evaluar("document.getElementById('conf-si').click(); true")
        await p_.esperar("window.Esquema._st.lineas.size === 2", 25)
        assert _consulta(con, "SELECT count(*) AS n FROM redes.cables WHERE nombre = 'Nodo Jalapa – MF Dos' AND borrado_en IS NULL")[0]["n"] == 0
        assert await p_.evaluar("document.getElementById('lz-conectar').getAttribute('aria-pressed')") == "true"      # the mode stays on for the next cable; Esc / the button end it
        await p_.evaluar("document.getElementById('lz-conectar').click(); true")
        # take a box with a cable off the schema: it asks, the cable is deleted from the network (fibres too), the mufa stays and goes back to the list
        cable_m2 = _consulta(con, "SELECT id FROM redes.cables WHERE borrado_en IS NULL AND (origen_id = %s OR destino_id = %s)", ids["m2"], ids["m2"])
        assert len(cable_m2) == 1
        await p_.evaluar("window.Esquema._st.cajas.get(%d).fire('click'); document.getElementById('lz-quitar').click(); true" % ids["m2"])
        await p_.esperar("!document.getElementById('modal-confirmar').hidden", 5)
        texto = await p_.evaluar("document.getElementById('modal-confirmar').textContent")
        assert "se eliminan de la red su cable" in texto and "MF Dos" in texto and "no se puede deshacer" in texto, texto
        await p_.captura(os.path.join(tempfile.gettempdir(), "lienzo_quitar_con_cables.png"))
        await p_.evaluar("document.getElementById('conf-si').click(); true")
        await p_.esperar("window.Esquema._st.cajas.size === 2 && document.querySelectorAll('#lz-lista .lz-item').length === 1 && window.Esquema._st.lineas.size === 1", 15)
        await p_.esperar("document.getElementById('lz-estado').textContent.includes('sus cables se eliminaron')", 10)
        assert _consulta(con, "SELECT count(*) AS n FROM redes.lienzo_elementos")[0]["n"] == 2
        assert _consulta(con, "SELECT count(*) AS n FROM redes.elementos WHERE id = %s AND borrado_en IS NULL", ids["m2"])[0]["n"] == 1
        assert _consulta(con, "SELECT count(*) AS n FROM redes.cables WHERE id = %s AND borrado_en IS NULL", cable_m2[0]["id"])[0]["n"] == 0
        assert _consulta(con, "SELECT count(*) AS n FROM redes.hilos WHERE cable_id = %s AND borrado_en IS NULL", cable_m2[0]["id"])[0]["n"] == 0
        # closed and opened again: the schema is where it was left
        await p_.evaluar("window.Esquema.cerrar(); window.Esquema.abrir(%d); true" % p["id"])
        await p_.esperar("window.Esquema._st.cajas.size === 2", 10)
        assert await p_.errores() == []


def test_zone_schema_drag_and_drop_cables_and_persistence(zona):
    asyncio.run(_recorrido(zona))
