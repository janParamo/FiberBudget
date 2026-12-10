"""El nodo como lugar físico (web/redes/nodo.js): la ventana muestra solo el rack; el ODF se edita desde él, «Traer del Visio» y el dibujo del nodo en el editor de la mufa. En la página real (Edge sin ventana)."""
import asyncio

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_lienzo import zona  # noqa: F401  (fixture)
from visor_rutas.redes import nodo, usuarios

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


def _filas(con, sql, *a):
    return [dict(f) for f in con.execute(sql, a).fetchall()]


async def _recorrido(zona_):
    con, admin, proy, ids = zona_
    nodo.guardar_odf(con, admin, nodo_id=ids["n"], nombre="ODF A", puertos=24)
    nodo.guardar_olt(con, admin, nodo_id=ids["n"], nombre="OLT Granada", puertos=8)
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        # a mufa has no button for the node; the node has it
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Uno'); true" % ids["m1"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.datos.mufa.id === %d" % ids["m1"], 15)
        assert await p.evaluar("document.getElementById('mu-grupo-nodo').hidden") is True
        await p.evaluar("window.EditorMufa.abrir(%d, 'Nodo Jalapa'); true" % ids["n"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.datos.mufa.id === %d" % ids["n"], 15)
        assert await p.evaluar("document.getElementById('mu-grupo-nodo').hidden") is False
        await p.evaluar("document.getElementById('mu-nodo').click(); true")
        await p.esperar("!document.getElementById('modal-nodo').hidden && !document.getElementById('nd-nivel-rack').hidden && window.Rack._st.datos", 10)
        # the rack is the only view: the lists of ODF / OLT are gone, what the node had is «sin colocar» and can be edited from the rack
        assert await p.evaluar("document.getElementById('nd-vista-listas')") is None and await p.evaluar("document.getElementById('nd-odfs')") is None
        assert "2 ODF" not in await p.evaluar("document.getElementById('nd-resumen').textContent") and "1 ODF · 1 OLT" in await p.evaluar("document.getElementById('nd-resumen').textContent")
        await p.evaluar("window.Rack._elegir('odf', window.Rack._st.datos.sin_colocar.find((e) => e.tipo === 'odf').id); true")
        await p.evaluar("document.querySelector('[data-rk-accion=\"editar\"]').click(); true")
        await p.esperar("!document.getElementById('modal-nd-elem').hidden", 5)
        await p.evaluar("(() => { const f = document.getElementById('nd-elem-form'); f.elements.nombre.value = 'ODF Principal'; f.elements.columnas.value = '4'; f.elements.columnas.dispatchEvent(new Event('input')); return true; })()")
        assert await p.evaluar("document.getElementById('nd-elem-form').elements.filas.value") == "6" and await p.evaluar("document.getElementById('nd-elem-foto-grupo').hidden") is True
        await p.evaluar("document.getElementById('nd-elem-form').requestSubmit(); true")
        await p.esperar("document.getElementById('modal-nd-elem').hidden", 10)
        await p.esperar("window.Rack._st.datos.sin_colocar.some((e) => e.nombre === 'ODF Principal' && e.columnas === 4)", 10)
        assert _filas(con, "SELECT nombre, columnas, filas FROM redes.nodo_odfs WHERE borrado_en IS NULL") == [{"nombre": "ODF Principal", "columnas": 4, "filas": 6}]
        # a photo that was already there is not shown any more but can be taken off (no photos are uploaded now)
        odf_id = con.execute("SELECT id FROM redes.nodo_odfs WHERE borrado_en IS NULL").fetchone()["id"]
        nodo.guardar_odf(con, admin, nodo_id=ids["n"], odf_id=odf_id, imagen="data:image/png;base64," + PNG_PEQUENO)
        await p.evaluar("window.Rack._cargar(); true")
        await p.esperar("window.Rack._st.datos.sin_colocar.find((e) => e.tipo === 'odf').nombre === 'ODF Principal'", 10)
        await p.evaluar("window.Nodo.recargar().then(() => { window.Nodo.editarElemento('odf', %d); return true; })" % odf_id)
        await p.esperar("!document.getElementById('nd-elem-foto-vista').hidden", 10)
        await p.evaluar("document.getElementById('nd-elem-foto-quitar').click(); document.getElementById('nd-elem-form').requestSubmit(); true")
        await p.esperar("document.getElementById('modal-nd-elem').hidden", 10)
        assert _filas(con, "SELECT imagen IS NOT NULL AS hay FROM redes.nodo_odfs WHERE borrado_en IS NULL") == [{"hay": False}]
        assert await p.errores() == []


def test_the_node_window_shows_only_the_rack_and_the_odf_is_edited_from_it(zona):
    asyncio.run(_recorrido(zona))


async def _traer_del_visio(con_, admin, proy, ids):
    """«Traer del Visio» (administrators): the ODFs of the Visio near the node are brought in, after a question that says how many."""
    from visor_rutas.redes import red
    red.guardar(con_, admin, proyecto_id=proy["id"], cambios={"elementos": [{"id": "o", "tipo": "odf", "nombre": "ODF 24H RACK", "lat": 12.10001, "lon": -86.3000}]})
    async with pagina_edge(1366, 768, api=crear_api_prueba(con_)) as p:
        await p.esperar("window.Nodo && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.Nodo.abrir(%d); true" % ids["n"])
        await p.esperar("!document.getElementById('modal-nodo').hidden && window.Rack._st.datos", 10)
        assert await p.evaluar("document.getElementById('nd-visio-nodo').hidden") is False and await p.evaluar("document.getElementById('nd-visio-todos').hidden") is False
        assert await p.evaluar("window.Rack._st.datos.sin_colocar.length") == 0
        await p.evaluar("document.getElementById('nd-visio-nodo').click(); true")
        await p.esperar("!document.getElementById('modal-confirmar').hidden", 10)
        assert "Se traerían 1 ODF" in await p.evaluar("document.getElementById('conf-texto').textContent")
        await p.evaluar("document.getElementById('conf-si').click(); true")
        await p.esperar("document.getElementById('nd-resumen').textContent.startsWith('1 ODF')", 10)
        assert _filas(con_, "SELECT puertos, fuente FROM redes.nodo_odfs WHERE borrado_en IS NULL") == [{"puertos": 24, "fuente": "visio"}]       # 24 ports read from its name: not an estimate
        # again: nothing new
        await p.evaluar("document.getElementById('nd-visio-nodo').click(); true")
        await p.esperar("document.getElementById('nd-estado').textContent.startsWith('Nada nuevo')", 10)
        assert await p.errores() == []


def test_the_odfs_of_the_visio_are_brought_into_the_node_by_an_administrator(zona):
    con, admin, proy, ids = zona
    asyncio.run(_traer_del_visio(con, admin, proy, ids))


PNG_PEQUENO = ("iVBORw0KGgoAAAANSUhEUgAAAB4AAAAUCAIAAAAVyRqTAAAALUlEQVR4nGM8YWPDQBvARCNzGUaNxgCjYY0GRgMEDYwGCBoYDRA0MBogDKgAAHbfAWgX5lU2AAAAAElFTkSuQmCC")


async def _lienzo_del_nodo(con_, admin, ids):
    """Entering the node: its ODF and OLT are drawn (the OLT with its free fibres) and the nearest mufa, dashed, with the button that connects it; once connected the links are lines."""
    odf = nodo.guardar_odf(con_, admin, nodo_id=ids["n"], nombre="ODF GRANADA", puertos=24)["odfs"][0]
    olt = nodo.guardar_olt(con_, admin, nodo_id=ids["n"], nombre="OLT GRANADA", puertos=8)["olts"][0]
    async with pagina_edge(1366, 768, api=crear_api_prueba(con_)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'NODO GRANADA'); true" % ids["n"])
        await p.esperar("window.EditorMufa._st.nodo && window.EditorMufa._st.capa.find('.nodo-odf').length === 1", 15)
        st = "window.EditorMufa._st"
        assert await p.evaluar(st + ".capa.find('.nodo-olt').length") == 1 and await p.evaluar(st + ".capa.find('.nodo-mufa').length") == 1
        # the OLT with its 8 fibres all free (light-blue ring), the ODF with its 24 tiles, and no line yet
        assert await p.evaluar(st + ".capa.find('.nodo-olt')[0].find('Circle').filter((c) => c.stroke() === '#29b6f6').length") == 8
        assert await p.evaluar(st + ".capa.find('.nodo-odf')[0].find('Rect').length") == 25                          # the frame and 24 tiles
        assert await p.evaluar(st + ".capaLineas.find('.enlace-nodo').length") == 0
        # connect the node to the nearest mufa with a 24-fibre cable
        await p.evaluar("(() => { const b = " + st + ".capa.find('.nodo-mufa')[0].getChildren((n) => n.getClassName() === 'Group')[0]; b.fire('click', {evt: new MouseEvent('click')}); return true; })()")
        await p.esperar("!document.getElementById('modal-mu-nodo-cable').hidden", 5)
        await p.evaluar("document.getElementById('mu-nc-form').requestSubmit(); true")
        await p.esperar(st + ".cables.length === 1 && " + st + ".capa.find('.nodo-mufa').length === 0", 15)
        cable = await p.evaluar(st + ".cables[0].nombre")
        assert cable.startswith("NODO GRANADA") and await p.evaluar(st + ".cables[0].fibras.length") == 24
        # a link made (OLT fibre 3 → ODF port 5 → fibre 7 of the cable): it is a line from the OLT to the ODF and from the ODF to the fibre
        h = await p.evaluar(st + ".cables[0].fibras.find((f) => f.numero === 7).id")
        nodo.guardar_enlace(con_, admin, nodo_id=ids["n"], olt_id=olt["id"], olt_puerto=3, odf_id=odf["id"], odf_puerto=5, hilo_id=h)
        await p.evaluar("window.Nodo.abrir(%d); true" % ids["n"])                      # (the node window reads it again and tells the drawing)
        await p.esperar("window.Nodo && !document.getElementById('modal-nodo').hidden", 10)
        await p.esperar(st + ".capaLineas.find('.enlace-nodo').length === 2", 10)
        assert await p.evaluar(st + ".vistaHilos") == "sueltos" and await p.evaluar(st + ".capaLineas.find('.enlace-nodo').every((l) => l.bezier() && l.points().length === 8)") is True        # waves, not right angles
        await p.evaluar("(() => { const s = document.getElementById('mu-hilos-vista'); s.value = 'rectos'; s.dispatchEvent(new Event('change')); return true; })()")
        assert await p.evaluar(st + ".capaLineas.find('.enlace-nodo').every((l) => !l.bezier() && l.points().length === 8)") is True
        await p.evaluar("(() => { const s = document.getElementById('mu-hilos-vista'); s.value = 'sueltos'; s.dispatchEvent(new Event('change')); return true; })()")
        assert await p.evaluar(st + ".capa.find('.nodo-olt')[0].find('Circle').filter((c) => c.stroke() === '#29b6f6').length") == 7        # one fibre less is free
        # three more links in the same buffer: OLT↔ODF is ONE line (a bundle); the fibres are one line each while the buffer is open and ONE line when it is closed
        for i, num in enumerate((1, 2, 3)):
            hh = await p.evaluar(st + ".cables[0].fibras.find((f) => f.numero === %d).id" % num)
            nodo.guardar_enlace(con_, admin, nodo_id=ids["n"], olt_id=olt["id"], olt_puerto=4 + i, odf_id=odf["id"], odf_puerto=6 + i, hilo_id=hh)
        await p.evaluar("window.Nodo.abrir(%d); true" % ids["n"])
        await p.esperar(st + ".capaLineas.find('.enlace-nodo').length === 5", 10)                  # 1 bundle OLT↔ODF + 4 fibres
        await p.evaluar("document.getElementById('mu-plegar').click(); true")
        await p.esperar(st + ".capaLineas.find('.enlace-nodo').length === 2", 10)                  # 1 bundle OLT↔ODF + 1 bundle ODF↔closed buffer
        await p.evaluar("document.getElementById('mu-desplegar').click(); true")
        await p.esperar(st + ".capaLineas.find('.enlace-nodo').length === 5", 10)
        assert await p.errores() == []


def test_the_node_draws_its_odf_and_olt_and_the_nearest_mufa_and_connects_to_it(con_redes):
    from visor_rutas.redes import proyectos, red
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": "Red existente – Granada", "codigo": "BASE-GRA"})["proyecto"]
    ids = red.guardar(con, admin, proyecto_id=p["id"], cambios={"elementos": [
        {"id": "n", "tipo": "nodo", "subtipo": "nodo", "nombre": "NODO GRANADA", "lat": 11.9300, "lon": -85.9560},
        {"id": "m1", "tipo": "mufa", "subtipo": "empalme", "nombre": "MF CERCANA", "lat": 11.9310, "lon": -85.9560}]})["ids"]
    asyncio.run(_lienzo_del_nodo(con, admin, ids))
