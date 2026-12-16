"""Esquema de zona: mufas con el mismo nombre se distinguen por su coordenada en la lista, y el buscador encuentra una mufa por su coordenada
(latitud y longitud: las que están a menos de 200 m, la más cercana primero; un solo número: las que lo tienen en su coordenada)."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas.redes import proyectos, red, usuarios

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")


@pytest.fixture
def zona(con_redes):
    con = con_redes
    admin = usuarios.identificar(con, usuario_windows="jgutierrez")
    p = proyectos.guardar(con, admin, datos={"nombre": "Red existente – Juigalpa", "codigo": "RED-JUI", "zona": "Juigalpa"})["proyecto"]
    r = red.guardar(con, admin, proyecto_id=p["id"], cambios={"elementos": [
        {"id": "c1", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA DE CORTE", "lat": 12.107556, "lon": -85.366589},
        {"id": "c2", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA DE CORTE", "lat": 12.103532, "lon": -85.366925},
        {"id": "c3", "tipo": "mufa", "subtipo": "empalme", "nombre": "Mufa de Corte", "lat": 12.1096, "lon": -85.37161},
        {"id": "b", "tipo": "mufa", "subtipo": "empalme", "nombre": "MUFA BAC", "lat": 12.107600, "lon": -85.366700}]})
    con.execute("UPDATE redes.elementos SET ref_visio = jsonb_build_object('nodo_id', '777', 'nombre_visio', 'MF DE CORTE') WHERE id = %s", (r["ids"]["c1"],))
    return con, p, r["ids"]


async def _recorrido(zona):
    con, p, ids = zona
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p_:
        await p_.esperar("window.Esquema && window.Redes && window.Redes.disponible", 30)
        await p_.evaluar("window.Esquema.abrir(%d); true" % p["id"])
        await p_.esperar("document.querySelectorAll('#lz-lista .lz-item').length === 4", 15)
        tipos = await p_.evaluar("Object.fromEntries([...document.querySelectorAll('#lz-lista .lz-item')].map(li => [li.dataset.lzItem, li.querySelector('.lz-tipo').textContent]))")
        # the three «MUFA DE CORTE» (case and accents do not matter) show their coordinate; MUFA BAC, unique, does not
        assert "12.107556, -85.366589" in tipos[str(ids["c1"])]
        assert "12.103532, -85.366925" in tipos[str(ids["c2"])]
        assert "12.109600, -85.371610" in tipos[str(ids["c3"])]
        assert "12." not in tipos[str(ids["b"])]
        if os.environ.get("CAPTURAS"):
            await p_.captura(os.path.join(tempfile.gettempdir(), "esquema_coordenadas.png"))
        buscar = "(t) => { const i = document.getElementById('lz-buscar'); i.value = t; i.dispatchEvent(new Event('input')); return [...document.querySelectorAll('#lz-lista .lz-item')].map(li => Number(li.dataset.lzItem)); }"
        # latitude and longitude (as Google Maps copies it): the ones within 200 m, nearest first, each with its distance
        assert await p_.evaluar("(%s)('12.10756, -85.36660')" % buscar) == [ids["c1"], ids["b"]]
        assert await p_.evaluar("(%s)('12.10756 -85.36660')" % buscar) == [ids["c1"], ids["b"]]
        if os.environ.get("CAPTURAS"):
            await p_.captura(os.path.join(tempfile.gettempdir(), "esquema_busqueda_coordenada.png"))
        assert " m" in await p_.evaluar("document.querySelector('#lz-lista .lz-item .lz-tipo').textContent")
        assert "12.107600, -85.366700" in await p_.evaluar("document.querySelectorAll('#lz-lista .lz-item .lz-tipo')[1].textContent")   # shown in a coordinate search
        # one number: the ones that have it in their coordinate
        assert await p_.evaluar("(%s)('-85.3669')" % buscar) == [ids["c2"]]
        # far from everything: nothing, and the message says why
        assert await p_.evaluar("(%s)('12.5, -85.6')" % buscar) == []
        assert "200 m" in await p_.evaluar("document.querySelector('#lz-lista .lz-vacio').textContent")
        # the name search still works
        assert sorted(await p_.evaluar("(%s)('corte')" % buscar)) == sorted([ids["c1"], ids["c2"], ids["c3"]])
        # once it is in the schema it is still found by its coordinate (without «Mostrar también las que ya están»), marked as placed
        await p_.evaluar("(%s)('')" % buscar)
        await p_.evaluar("document.querySelector('#lz-lista [data-lz-item=\"%d\"]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true})); true" % ids["c1"])
        await p_.esperar("window.Esquema._st.cajas.size === 1", 15)
        assert await p_.evaluar("document.getElementById('lz-ver-colocados').checked") is False
        assert await p_.evaluar("(%s)('12.107556')" % buscar) == [ids["c1"]]
        assert await p_.evaluar("(%s)('12.10756, -85.36660')" % buscar) == [ids["c1"], ids["b"]]
        assert await p_.evaluar("document.querySelector('#lz-lista [data-lz-item=\"%d\"]').classList.contains('colocado')" % ids["c1"]) is True
        # a click on it selects the box: the bar says its coordinate and its Visio mufa
        await p_.evaluar("document.querySelector('#lz-lista [data-lz-item=\"%d\"]').click(); true" % ids["c1"])
        barra = await p_.evaluar("document.getElementById('lz-info').textContent")
        assert "12.107556, -85.366589" in barra and "MF DE CORTE" in barra
        if os.environ.get("CAPTURAS"):
            await p_.captura(os.path.join(tempfile.gettempdir(), "esquema_colocada.png"))
        # «Nueva mufa»: the Visio mufa that a mufa of this zone already uses says which one and whether it is in the schema, before choosing it
        await p_.evaluar("""window.__stubs.buscar_mufa = () => ({ok: true, resultados: [
          {id: 777, nombre: 'MF DE CORTE', zona: 'Red Juigalpa', diagramas: 1, lat: 12.107556, lon: -85.366589},
          {id: 778, nombre: 'MF DE CORTE', zona: 'Red Juigalpa', diagramas: 1, lat: 12.099916, lon: -85.366598}]});
          window.__stubs.buscar_mufa_cerca = () => ({ok: true, resultados: []}); true""")
        await p_.evaluar("document.getElementById('lz-mufa-nueva').click(); true")
        await p_.esperar("!document.getElementById('modal-lz-mufa').hidden", 5)
        await p_.evaluar("(() => { const f = document.getElementById('lz-mufa-form'); f.elements.coordenada.value = '12.1076, -85.3666'; f.elements.buscar.value = 'mf de corte'; f.elements.buscar.dispatchEvent(new Event('input')); return true; })()")
        await p_.esperar("document.querySelectorAll('#lz-mufa-lista tr').length === 2", 10)
        filas = await p_.evaluar("[...document.querySelectorAll('#lz-mufa-lista tr')].map(tr => tr.textContent)")
        usada = next(f for f in filas if "12.107556" in f)
        libre = next(f for f in filas if "12.099916" in f)
        if os.environ.get("CAPTURAS"):
            await p_.captura(os.path.join(tempfile.gettempdir(), "esquema_visio_usada.png"))
        assert "ya es «MUFA DE CORTE» de esta zona" in usada and "en el esquema" in usada and "ya es" not in libre
        assert await p_.errores() == []


def test_same_name_mufas_show_their_coordinate_and_can_be_found_by_it(zona):
    asyncio.run(_recorrido(zona))
