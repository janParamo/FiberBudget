"""Fase 1 de la nueva vista de la mufa: buffers que se cierran (queda solo su pastilla, sin tubo ni ancla: las fusiones, en ola, llegan al borde de la pastilla; se recuerda por mufa), hilos
«sueltos» (en forma de ola, lo normal) o «rectos», y el hilo bajo el mouse se ilumina junto con su conexión y los hilos a los que va."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import mufa

CERRADAS = "window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸'))"          # the pills of the closed buffers

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def _dos_fusiones(con, admin, ids):
    vista = mufa.leer(con, admin, mufa_id=ids["b"])
    h = lambda cable, n: next(f for c in vista["cables"] if c["nombre"] == cable for f in c["fibras"] if f["numero"] == n)["id"]
    mufa.guardar(con, admin, mufa_id=ids["b"], cambios={"conexiones": [{"id": "n1", "a": {"hilo": h("Distribución", 11)}, "b": {"hilo": h("Otro", 11)}},
                                                                      {"id": "n2", "a": {"hilo": h("Distribución", 3)}, "b": {"hilo": h("Otro", 3)}}]})
    return h("Distribución", 11), h("Otro", 11), h("Distribución", 3)


async def _abrir(p, ids):
    await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
    await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
    await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.conexiones.size === 2", 15)


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    h11, h11_otro, h3 = _dos_fusiones(con, admin, ids)
    async with pagina_edge(1500, 900, api=crear_api_prueba(con)) as p:
        await p.evaluar("try { localStorage.clear(); } catch (e) {} true")
        await _abrir(p, ids)
        cuenta = "window.EditorMufa._st.capa.find('.fibra').length"
        libres = await p.evaluar(cuenta)
        assert libres > 10 and await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == 0
        # ---- a buffer closes with a click on its bar: one row and an anchor; its fibres keep their connections (the lines end at the anchor)
        antes = await p.evaluar("window.EditorMufa._st.cables.map((c) => c.hilos_por_buffer)")
        await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer')[0].fire('click', {evt: new MouseEvent('click')}); true")
        assert await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == 1
        assert await p.evaluar(cuenta) == libres - antes[0] or await p.evaluar(cuenta) < libres                     # its fibres are not drawn
        assert await p.evaluar("window.EditorMufa._st.puertos.has('h:%d')" % h11) is True                           # but they still have a place for the lines
        assert await p.evaluar("window.EditorMufa._st.capaLineas.children.filter((l) => l.getClassName() === 'Line' && l.points().length >= 4).length") >= 2
        assert "Buffer 1" in await p.evaluar("window.EditorMufa._st.capa.find('Text').map((t) => t.text()).join('|')")
        # a closed buffer is only its pill: no tube (pillar), no anchor circle and no ribbon; the connections end at the edge of the pill
        assert await p.evaluar("window.EditorMufa._st.capa.find('.ancla-buffer').length") == 0
        todos = "window.EditorMufa._st.cables.reduce((n, c) => n + (c.clase === 'acometida' ? 0 : Math.ceil((c.hilos || 0) / c.hilos_por_buffer)), 0)"
        assert await p.evaluar("window.EditorMufa._st.capa.find('.barra').length") == 0                                  # no vertical tube, open or closed
        # an open buffer: one horizontal bar per fibre, «Hilo N» with its own number; a closed one has none
        textos = await p.evaluar("window.EditorMufa._st.capa.find('.destino-hilo').map((g) => g.findOne('Text').text())")
        assert len(textos) == await p.evaluar(cuenta) and all(t.startswith("Hilo ") for t in textos)
        numeros = await p.evaluar("window.EditorMufa._st.capa.find('.fibra').map((l) => l.getAttr('hilo'))")
        assert len(numeros) == len(textos)
        borde = await p.evaluar("(() => { const g = %s[0], pl = g.getClientRect({relativeTo: g.getParent()}); const q = window.EditorMufa._st.puertos.get('h:%d'); "
                                "return {px: pl.x, ancho: pl.width, py: pl.y, alto: pl.height, x: q.dx, y: q.dy}; })()" % (CERRADAS, h11))
        assert abs(borde["x"] - borde["px"]) < 3 or abs(borde["x"] - (borde["px"] + borde["ancho"])) < 3                 # on the left or the right edge of the pill
        assert borde["py"] - 1 <= borde["y"] <= borde["py"] + borde["alto"] + 1
        # ---- «Cerrar buffers» / «Abrir buffers»
        await p.evaluar("document.getElementById('mu-plegar').click(); true")
        totalBuffers = await p.evaluar("window.EditorMufa._st.cables.reduce((n, c) => n + (c.clase === 'acometida' ? 0 : Math.ceil((c.hilos || 0) / c.hilos_por_buffer)), 0)")
        assert await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == totalBuffers and await p.evaluar(cuenta) == 0
        await p.evaluar("document.getElementById('mu-desplegar').click(); true")
        assert await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == 0 and await p.evaluar(cuenta) == libres
        # ---- it is remembered for this mufa
        await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer')[0].fire('click', {evt: new MouseEvent('click')}); true")
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.conexiones.size === 2", 15)
        assert await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == 1
        # ---- choosing a fibre of a closed buffer from somewhere else opens it
        await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸'))[0].fire('click', {evt: new MouseEvent('click')}); true")             # open it again to look for a fibre
        await p.evaluar("document.getElementById('mu-plegar').click(); true")
        await p.evaluar("window.EditorMufa._seleccionar({tipo: 'hilo', id: %d}); true" % h3)
        assert await p.evaluar("window.EditorMufa._st.capa.find('.cabecera-buffer').filter((g) => g.findOne('Text').text().startsWith('▸')).length") == totalBuffers - 1
        await p.evaluar("document.getElementById('mu-desplegar').click(); true")
        # ---- «sueltos»: the CONNECTIONS flow as waves (Bézier curves) instead of right-angled lines; the stems and the cards do not change
        ancho = await p.evaluar("window.EditorMufa._st.capa.find('.marco')[0].width()")
        trazos = "window.EditorMufa._st.capaLineas.children.filter((l) => l.getClassName() === 'Line' && l.points().length >= 4 && l.listening())"
        assert await p.evaluar("window.EditorMufa._st.vistaHilos") == "sueltos"                                                          # waves are the default
        assert await p.evaluar(trazos + ".length") >= 2 and await p.evaluar(trazos + ".every((l) => l.bezier() && l.points().length === 8)") is True
        await p.evaluar("(() => { const s = document.getElementById('mu-hilos-vista'); s.value = 'rectos'; s.dispatchEvent(new Event('change')); return true; })()")
        assert await p.evaluar(trazos + ".every((l) => !l.bezier())") is True and await p.evaluar(trazos + ".some((l) => l.points().length === 12)") is True       # right-angled paths
        await p.evaluar("(() => { const s = document.getElementById('mu-hilos-vista'); s.value = 'sueltos'; s.dispatchEvent(new Event('change')); return true; })()")
        assert await p.evaluar(trazos + ".length") >= 2 and await p.evaluar(trazos + ".every((l) => l.bezier() && l.points().length === 8)") is True            # waves
        assert await p.evaluar("window.EditorMufa._st.capa.find('.fibra').every((l) => !l.bezier())") is True and await p.evaluar("window.EditorMufa._st.capa.find('.marco')[0].width()") == ancho
        # a wave leaves each port in the direction it faces and ends on the other one
        punta = await p.evaluar("(() => { const l = %s[0], q = l.points(); return {x0: q[0], x1: q[2], x2: q[4], x3: q[6]}; })()" % trazos)
        assert punta["x1"] != punta["x0"] and punta["x2"] != punta["x3"]
        await p.evaluar("window.EditorMufa._st.seleccion = []; true")                                                    # the fibre chosen above is not part of this check
        # ---- the fibre under the mouse lights up with its connection and the fibre it goes to; the other connections fade
        await p.evaluar("window.EditorMufa._st.capa.find('.fibra').find((l) => l.getAttr('hilo') === %d).fire('mouseenter'); true" % h11)
        await p.esperar("window.EditorMufa._st.hoverHilo === %d && window.EditorMufa._st.capaLineas.children.some((l) => l.shadowColor() === '#ffe14d')" % h11, 5)
        assert await p.evaluar("window.EditorMufa._st.capa.find('.fibra').filter((l) => l.shadowOpacity() === 1).map((l) => l.getAttr('hilo')).sort((a, b) => a - b).join()") == ",".join(map(str, sorted([h11, h11_otro])))
        assert await p.evaluar("window.EditorMufa._st.capaLineas.children.filter((l) => l.opacity() === 0.25 && l.listening()).length") == 1       # the other connection fades
        await p.evaluar("window.EditorMufa._st.capa.find('.fibra').find((l) => l.getAttr('hilo') === %d).fire('mouseleave'); true" % h11)
        await p.esperar("window.EditorMufa._st.hoverHilo === null && !window.EditorMufa._st.capaLineas.children.some((l) => l.shadowColor() === '#ffe14d')", 5)
        assert await p.evaluar("window.EditorMufa._st.capaLineas.children.filter((l) => l.opacity() === 0.25 && l.listening()).length") == 0
        # the choice of view is remembered
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.conexiones.size === 2", 15)
        assert await p.evaluar("window.EditorMufa._st.vistaHilos") == "sueltos" and await p.evaluar("document.getElementById('mu-hilos-vista').value") == "sueltos"
        assert await p.errores() == []


def test_the_mufa_closes_its_buffers_draws_loose_cables_and_lights_up_where_a_fibre_goes(mundo):
    asyncio.run(_recorrido(mundo))
