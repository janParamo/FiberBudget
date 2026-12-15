"""Editor de mufa: la clase del splitter (primario dorado / secundario morado) se elige en su ventana, da el color de su tarjeta y, sola, el de las conexiones
que lo tocan: salida de primario y entrada de cualquiera (la alimenta un primario) doradas, salida de secundario morada, sin importar desde qué lado se dibujó.
Un secundario alimentado por otro secundario da un aviso. En la página real."""
import asyncio
import os
import tempfile

import pytest

from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_hilo_clientes import mundo  # noqa: F401  (fixture)
from visor_rutas.redes import mufa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")

DORADO, MORADO = "#d4a017", "#8e24aa"
BANDAS = "window.EditorMufa._st.capaLineas.find('.banda').map((b) => b.stroke()).sort()"


async def _clase(p, nombre, clase):
    """Opens the window of the splitter called `nombre`, picks its class and accepts."""
    await p.evaluar("""(() => { const st = window.EditorMufa._st, s = [...st.splitters.values()].find((x) => x.nombre === %r);
      window.EditorMufa._abrirObjeto('splitter', s); document.getElementById('mu-ob-clase').value = %r;
      document.getElementById('mu-ob-form').requestSubmit(); return true; })()""" % (nombre, clase))


async def _recorrido(mundo_):
    con, admin, proy, ids = mundo_
    mid = ids["b"]
    mufa.guardar(con, admin, mufa_id=mid, cambios={"splitters": [
        {"id": "a", "nombre": "SPL 1x16 OLT P", "salidas": 16, "x": 500, "y": 40},
        {"id": "b", "nombre": "Splitter dos", "salidas": 8, "x": 700, "y": 40},
        {"id": "c", "nombre": "Splitter tres", "salidas": 8, "clase": "secundario", "x": 900, "y": 40}]})
    hilos = [f["id"] for c in mufa.leer(con, admin, mufa_id=mid)["cables"] for f in c["fibras"]][:3]
    async with pagina_edge(1366, 768, api=crear_api_prueba(con)) as p:
        await p.esperar("window.EditorMufa && window.Redes && window.Redes.disponible", 30)
        await p.evaluar("window.EditorMufa.abrir(%d, 'MF Dos'); true" % mid)
        await p.esperar("window.EditorMufa._st.datos && window.EditorMufa._st.splitters.size === 3", 15)
        assert await p.evaluar("[...document.getElementById('mu-ob-clase').options].map((o) => o.value)") == ["", "primario", "secundario"]
        await _clase(p, "SPL 1x16 OLT P", "primario")
        await _clase(p, "Splitter dos", "secundario")
        colores = await p.evaluar("""(() => { const st = window.EditorMufa._st;
          return st.capa.find('.splitter').map((g) => g.findOne('.cuerpo').stroke()); })()""")
        assert sorted(colores) == sorted(["#c99a06", "#8e24aa", "#8e24aa"]), colores
        ids_ = await p.evaluar("Object.fromEntries([...window.EditorMufa._st.splitters.values()].map((s) => [s.nombre, s.id]))")
        A, B, C = (ids_[n] for n in ("SPL 1x16 OLT P", "Splitter dos", "Splitter tres"))
        h1, h2, h3 = hilos
        pares = [(f"h:{h1}", f"s:{A}:entrada:1"),                 # feed of the primary, drawn from the fibre
                 (f"s:{B}:entrada:1", f"s:{A}:salida:1"),         # primary → secondary, drawn from the secondary
                 (f"s:{B}:salida:1", f"h:{h2}"),                  # out of the secondary, drawn from the splitter
                 (f"h:{h3}", f"s:{A}:salida:2")]                  # out of the primary, drawn from the fibre
        for desde, hasta in pares:
            assert await p.evaluar("window.EditorMufa._conectar(%r, %r)" % (desde, hasta)) is True
        assert await p.evaluar(BANDAS) == sorted([DORADO, DORADO, MORADO, DORADO])
        # a saved kind does not win over the splitter
        await p.evaluar("(() => { window.EditorMufa._st.conexiones.forEach((x) => { x.tipo = 'continuidad'; }); document.dispatchEvent(new CustomEvent('tema-cambiado')); return true; })()")
        assert await p.evaluar(BANDAS) == sorted([DORADO, DORADO, MORADO, DORADO])
        await p.evaluar("(() => { window.EditorMufa._st.conexiones.forEach((x) => { x.tipo = null; }); return true; })()")
        # «Tipo de conexión»: nothing to choose for them
        await p.evaluar("window.EditorMufa._seleccionar({tipo: 'conexion', id: [...window.EditorMufa._st.conexiones.keys()][0]}); true")
        assert await p.evaluar("document.getElementById('mu-tipo-conexion').disabled") is True
        assert await p.evaluar("document.getElementById('mu-tipo-conexion').options[0].textContent") == "Automático (splitter)"
        # a secondary fed by another secondary: allowed, with a warning
        assert await p.evaluar("window.EditorMufa._conectar(%r, %r)" % (f"s:{C}:entrada:1", f"s:{B}:salida:2")) is True
        assert "secundario debe alimentarse de un primario" in await p.evaluar("document.getElementById('mensaje-texto').textContent")
        assert await p.evaluar("document.getElementById('mensaje').classList.contains('aviso')") is True
        assert (await p.evaluar(BANDAS)).count(MORADO) == 2
        await p.evaluar("document.getElementById('mu-aplicar').click(); true")
        await p.esperar("document.getElementById('mu-cambios').textContent === 'Guardado'", 10)
        clases = {s["nombre"]: s["clase"] for s in mufa.leer(con, admin, mufa_id=mid)["splitters"]}
        assert clases == {"SPL 1x16 OLT P": "primario", "Splitter dos": "secundario", "Splitter tres": "secundario"}
        if os.environ.get("CAPTURAS"):
            await p.captura(os.path.join(tempfile.gettempdir(), "clase_splitter.png"))
        assert await p.errores() == []


def test_splitter_class_colours_its_card_and_its_connections(mundo):
    asyncio.run(_recorrido(mundo))
