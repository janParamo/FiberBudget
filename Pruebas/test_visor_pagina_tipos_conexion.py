"""Editor de mufa: cada conexión lleva una banda de color bajo el hilo según su tipo (continuidad verde, sangría roja, en punta celeste, primario dorado, secundario
morado); el tipo de varias conexiones se cambia de una vez; «Empalmar varios» pide el tipo. En la página real."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import continuidad, mufa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

BANDAS = "window.EditorMufa._st.capaLineas.find('.banda').map((b) => b.stroke()).sort()"


def _tipos(con, mid):
    return sorted(f["tipo"] or ("sangria" if f["sangria"] else "empalme") for f in con.execute("SELECT tipo, sangria FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL", (mid,)).fetchall())


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    c = {x["nombre"]: x["id"] for x in mufa.leer(con, admin, mufa_id=ids["b"])["cables"]}
    for hilos, tipo in (("1-2", "continuidad"), ("3", "primario"), ("4", "secundario"), ("5", "punta"), ("6", "sangria"), ("7", "empalme")):
        continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos=hilos, tipo=tipo)
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.conexiones.size === 7", 15)
        bandas = await p.evaluar(BANDAS)
        assert bandas == sorted(["#2e9e44", "#2e9e44", "#d4a017", "#8e24aa", "#29b6f6", "#e11d1d"]), bandas          # 7th is a plain splice: no band
        # the line keeps the colour of the fibre, not the one of the type
        nucleo = await p.evaluar("window.EditorMufa._st.capaLineas.children.filter((l) => !['banda', 'luz'].includes(l.name())).map((l) => l.stroke())")
        assert len(nucleo) == 7 and not {"#e11d1d", "#d4a017", "#8e24aa"} & set(nucleo)
        # two connections chosen with Ctrl+click: «Tipo de conexión» changes both
        await p.evaluar("""(() => { const L = window.EditorMufa._st.capaLineas.children.filter((l) => !['banda', 'luz'].includes(l.name()));
          L[0].fire('click', {evt: new MouseEvent('click')}); L[6].fire('click', {evt: new MouseEvent('click', {ctrlKey: true})}); return true; })()""")
        assert await p.evaluar("document.getElementById('mu-tipo-conexion').disabled") is False
        assert "2 conexiones" in await p.evaluar("document.getElementById('mu-tipo-conexion').options[0].textContent")
        await p.evaluar("(() => { const s = document.getElementById('mu-tipo-conexion'); s.value = 'secundario'; s.dispatchEvent(new Event('change')); return true; })()")
        assert (await p.evaluar(BANDAS)).count("#8e24aa") == 3
        await p.evaluar("document.getElementById('mu-aplicar').click(); true")
        await p.esperar("document.getElementById('mu-cambios').textContent === 'Guardado'", 10)
        assert _tipos(con, ids["b"]).count("secundario") == 3 and _tipos(con, ids["b"]).count("continuidad") == 1
        # «Empalmar varios» offers the kind
        assert await p.evaluar("document.getElementById('mu-continuidad').textContent") == "Empalmar varios…"
        assert await p.evaluar("[...document.querySelector('#mu-ct-form [name=tipo]').options].map((o) => o.value)") == ["continuidad", "empalme", "sangria", "punta", "primario", "secundario"]
        if os.environ.get("CAPTURAS"):
            await p.captura(os.path.join(tempfile.gettempdir(), "tipos_conexion.png"))
        assert await p.errores() == []


def test_connection_types_are_bands_under_the_fibre_and_change_in_bulk(mundo):
    asyncio.run(_recorrido(mundo))


async def _luz(mundo_):
    """Green running dashes where the light of the node arrives, a red throbbing glow where it does not; the switch turns them off; reduced motion stops them."""
    con, admin, proy, ids = mundo_
    c = {x["nombre"]: x["id"] for x in mufa.leer(con, admin, mufa_id=ids["b"])["cables"]}
    continuidad.aplicar(con, admin, mufa_id=ids["b"], cable_a=c["Distribución"], cable_b=c["Otro"], hilos="1-2")
    # the light has to come from a node: the cable of MF Dos that arrives is cut from it, so nothing arrives; the second one gets a node
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % ids["b"])
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.conexiones.size === 2", 15)
        luces = "window.EditorMufa._st.luces.map((l) => l.ok)"
        datos = await p.evaluar("[...window.EditorMufa._st.conexiones.values()].map((x) => x.luz)")
        assert datos == [False, False]                                                         # no node feeds this small network: both throb in red
        assert await p.evaluar(luces) == [False, False] and await p.evaluar("window.EditorMufa._st.animacion !== null") is True
        o1 = await p.evaluar("window.EditorMufa._st.luces[0].forma.opacity()")
        await asyncio.sleep(0.9)
        assert await p.evaluar("window.EditorMufa._st.luces[0].forma.opacity()") != o1       # it throbs
        # light arrives: green dashes that run
        await p.evaluar("(() => { const st = window.EditorMufa._st; st.conexiones.forEach((x) => { x.luz = true; }); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()")
        assert await p.evaluar(luces) == [True, True]
        d1 = await p.evaluar("window.EditorMufa._st.luces[0].forma.dashOffset()")
        await asyncio.sleep(0.5)
        assert await p.evaluar("window.EditorMufa._st.luces[0].forma.dashOffset()") != d1
        # the switch: no lights, no animation
        await p.evaluar("(() => { const s = document.getElementById('mu-animar'); s.value = '0'; s.dispatchEvent(new Event('change')); return true; })()")
        assert await p.evaluar(luces) == [] and await p.evaluar("window.EditorMufa._st.animacion") is None
        await p.evaluar("(() => { const s = document.getElementById('mu-animar'); s.value = '1'; s.dispatchEvent(new Event('change')); return true; })()")
        assert len(await p.evaluar(luces)) == 2
        assert await p.errores() == []


def test_light_animation_green_runs_red_throbs_and_can_be_turned_off(mundo):
    asyncio.run(_luz(mundo))
