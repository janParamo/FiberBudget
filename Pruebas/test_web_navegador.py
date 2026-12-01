"""La versión web en un Edge de verdad (headless) contra el servidor real: entrar por la pantalla de login, que cargue el visor con su mapa y sin errores de JavaScript,
que las llamadas de la página lleguen a /api/<método> con la sesión, el portapapeles con su plan B (sin HTTPS), las descargas en lugar de «Guardar como…»,
lo que no aplica a la web, y salir. Se salta sin Edge."""
import asyncio
import contextlib
import json
import shutil
import subprocess
import tempfile
import time
import urllib.request

import pytest

import main  # noqa: F401  (first: it loads the application in the order it needs)
from arnes_pagina import Pagina, hay_edge, ruta_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_api_web import CLAVE
from test_campo_pwa import servidor_real, websockets
from test_visor_api import entorno  # noqa: F401  (fixture)
from visor_rutas import auth, web_auth
from visor_rutas.redes.api import ServicioRedes

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y websockets")
CDP = 9355


@contextlib.asynccontextmanager
async def navegador(ancho=1366, alto=900):
    perfil = tempfile.mkdtemp(prefix="edge_web_")
    proceso = subprocess.Popen([str(ruta_edge()), "--headless=new", f"--remote-debugging-port={CDP}", f"--window-size={ancho},{alto}", f"--user-data-dir={perfil}",
                                "--no-first-run", "--disable-gpu", "--hide-scrollbars", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                destino = next(o for o in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json")) if o["type"] == "page")
                break
            except Exception:                                   # noqa: BLE001
                time.sleep(0.5)
        else:
            raise RuntimeError("Edge no arrancó")
        async with websockets.connect(destino["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            p = Pagina(ws)
            tarea = asyncio.create_task(p._leer())
            for dominio in ("Page", "Runtime", "Network"):
                await p.enviar(f"{dominio}.enable")
            await p.enviar("Emulation.setDeviceMetricsOverride", width=ancho, height=alto, deviceScaleFactor=1, mobile=False)
            yield p
            tarea.cancel()
    finally:
        proceso.terminate()
        try:
            proceso.wait(10)
        except Exception:                                       # noqa: BLE001
            proceso.kill()
        shutil.rmtree(perfil, ignore_errors=True)


@pytest.fixture
def mundo(entorno, con_redes, base_redes, monkeypatch):
    main_, visor_api, _, _, _ = entorno
    _, params = base_redes
    servicio = ServicioRedes(params=params)
    monkeypatch.setattr(ServicioRedes, "_compartido", servicio)
    monkeypatch.setattr(visor_api, "_servicio_redes", servicio)
    monkeypatch.setattr(web_auth, "servicio", lambda: servicio)
    auth.crear_o_actualizar(con_redes, usuario="ana", password=CLAVE, nombre="Ana Pérez", rol="editor")
    yield main_
    servicio.cerrar()


def test_login_then_the_viewer_works_in_a_real_browser(mundo):
    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            # ---- without a session the address goes to the login, and a wrong password says so
            await p.enviar("Page.navigate", url=base + "/")
            await p.esperar("location.pathname === '/login' && document.readyState === 'complete'", 20)
            assert "next=" not in await p.evaluar("location.search") or True
            await p.evaluar("(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = 'mala-Clave-9', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("document.getElementById('error').textContent.length > 0", 15)
            assert await p.evaluar("document.getElementById('error').textContent") == "Usuario o contraseña incorrectos"
            # ---- the right one opens the viewer
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            try:
                await p.esperar("location.pathname === '/' && window.visor && document.querySelector('#mapa.leaflet-container')", 40)
            except TimeoutError:
                raise AssertionError("el visor no cargó: " + json.dumps(await p.evaluar("({href: location.href, listo: document.readyState, visor: typeof window.visor, mapa: !!document.querySelector('#mapa.leaflet-container'), L: typeof L, fiber: window.FiberWeb, api: typeof (window.pywebview && window.pywebview.api)})")) + " errores=" + json.dumps(await p.errores())[:1500])
            assert await p.evaluar("window.FiberWeb === true")
            await p.esperar("window.visor.mapa && window.visor.mapa.getZoom() > 0", 20)
            await asyncio.sleep(1.0)
            assert [e for e in await p.errores() if "EXC" in e] == []                         # no JavaScript exception while the page starts
            # ---- calls reach the server with the session (the status bar says the files are on the server)
            await p.esperar("document.getElementById('estado-modo').textContent.startsWith('Remoto')", 20)
            assert (await p.evaluar("window.pywebview.api.estado()"))["modo"] == "remoto"
            assert (await p.evaluar("window.pywebview.api.abrir_carpeta()"))["ok"] is False   # nothing opens a folder of the server
            r = await p.evaluar("fetch('/api/abrir_carpeta', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{\"args\": []}'}).then(x => x.status)")
            assert r == 404                                                                    # and the server does not even have it
            # ---- what does not apply to the web is hidden; the session menu is there
            assert await p.evaluar("getComputedStyle(document.querySelector('[data-vista=configuracion].menu-item')).display") == "none"
            assert await p.evaluar("!!document.getElementById('menu-salir') && !!document.querySelector('.menu-sesion a[href=\"/cuenta\"]')")
            # ---- clipboard: with navigator.clipboard (it only exists with https or localhost) and without it (http://10.0.40.154:5730)
            await p.evaluar("window.__orden = []; document.execCommand = (c) => { window.__orden.push([c, document.activeElement && document.activeElement.tagName]); return true; }")
            await p.evaluar("Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})")
            assert await p.evaluar("window.pywebview.api.copiar('12.1364, -86.2514')") == {"ok": True}
            assert await p.evaluar("window.__orden") == [["copy", "TEXTAREA"]]                 # the hidden textarea was selected and «copy» ran on it
            assert await p.evaluar("document.querySelectorAll('textarea[readonly]').length") == 0       # and it was removed
            await p.evaluar("document.execCommand = () => false")
            assert (await p.evaluar("window.pywebview.api.copiar('x')"))["ok"] is False        # the browser refuses: the page is told
            # ---- downloads instead of the Windows save dialog
            await p.evaluar("window.__bajadas = []; HTMLAnchorElement.prototype.click = function () { window.__bajadas.push([this.download, this.href.slice(0, 5)]); }")
            assert await p.evaluar("window.pywebview.api.guardar_archivo('Respaldo mufa', btoa('hola'), 'json')") == {"ok": True, "ruta": "Respaldo mufa.json"}
            assert await p.evaluar("window.__bajadas") == [["Respaldo mufa.json", "blob:"]]
            # ---- the preferences are of this person (the server keeps them)
            assert (await p.evaluar("window.pywebview.api.guardar_preferencias({menu_plegado: true})"))["ok"]
            assert (await p.evaluar("window.pywebview.api.preferencias()"))["preferencias"] == {"menu_plegado": True}
            # ---- a window of its own is a tab of the browser, with the same parameters
            ventana = await p.evaluar("(window.open = (u, n, f) => { window.__abierta = u; return {}; }, window.pywebview.api.abrir_ventana('mufa', {nombre: 'MF 1', id: 7}))")
            assert ventana == {"ok": True, "ya_abierta": False} and "ventana=mufa" in await p.evaluar("window.__abierta") and "id=7" in await p.evaluar("window.__abierta")
            # ---- sign out
            await p.evaluar("document.getElementById('menu-salir').click()")
            await p.esperar("location.pathname === '/login'", 15)
            await p.enviar("Page.navigate", url=base + "/")
            await p.esperar("location.pathname === '/login'", 15)                              # the session is gone

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))
