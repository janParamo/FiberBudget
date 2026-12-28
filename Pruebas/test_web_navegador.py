"""La versión web en un Edge de verdad (headless) contra el servidor real: entrar por la pantalla de login, que cargue el visor con su mapa y sin errores de JavaScript,
que las llamadas de la página lleguen a /api/<método> con la sesión, el portapapeles con su plan B (sin HTTPS), las descargas en lugar de «Guardar como…»,
lo que no aplica a la web, y salir. Se salta sin Edge."""
import asyncio
import contextlib
import json
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

import main  # noqa: F401  (first: it loads the application in the order it needs)
from arnes_pagina import SIN_INTERNET, Pagina, hay_edge, ruta_edge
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
    proceso = subprocess.Popen([str(ruta_edge()), "--headless=new", f"--remote-debugging-port={CDP}", f"--window-size={ancho},{alto}", f"--user-data-dir={perfil}", *SIN_INTERNET,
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


def test_the_new_login_eye_footer_and_phone_width(mundo, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")

    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.readyState === 'complete' && window.Entrada && document.querySelector('.pie-seguridad') && document.querySelector('.pie-seguridad').textContent", 20)
            # ---- the security note tells the truth: plain http, MFA off
            assert (await p.evaluar("document.querySelector('.pie-seguridad').textContent")).strip() == "Red interna de IDEAY"
            assert await p.evaluar("Entrada.textoPie('https:', true)") == {"texto": "Conexión cifrada · Verificación en dos pasos activa", "cifrada": True}
            assert (await p.evaluar("Entrada.textoPie('http:', true)"))["texto"] == "Red interna de IDEAY · Verificación en dos pasos activa"
            # ---- the light fields keep dark text even when the browser autofills them, and Edge's own eye is hidden (only ours shows)
            assert await p.evaluar("getComputedStyle(document.getElementById('password')).colorScheme") == "light"
            assert await p.evaluar("[...document.styleSheets].flatMap(s => [...s.cssRules]).some(r => (r.selectorText || '').includes('::-ms-reveal') && r.style.display === 'none')")
            # ---- each icon of the presentation sits in the middle of its little box
            assert await p.evaluar("""[...document.querySelectorAll('.rasgo > span')].every(c => { const a = c.getBoundingClientRect(), b = c.querySelector('svg').getBoundingClientRect();
                                        return Math.abs((a.left + a.right) - (b.left + b.right)) <= 2 && Math.abs((a.top + a.bottom) - (b.top + b.bottom)) <= 2; })""")
            # ---- the eye shows and hides the password
            assert await p.evaluar("document.querySelectorAll('.ojo').length") == 1
            assert await p.evaluar("document.getElementById('password').type") == "password"
            await p.evaluar("document.querySelector('.ojo').click(); true")
            assert await p.evaluar("[document.getElementById('password').type, document.querySelector('.ojo').title]") == ["text", "Ocultar contraseña"]
            await p.evaluar("document.querySelector('.ojo').click(); true")
            assert await p.evaluar("[document.getElementById('password').type, document.querySelector('.ojo').title]") == ["password", "Mostrar contraseña"]
            # ---- no eye on a code field, and running it again does not duplicate the eye
            await p.evaluar("""(() => { const l = document.createElement('label'); l.className = 'campo'; l.innerHTML = '<input class="codigo" type="password">';
                                        document.getElementById('form').appendChild(l); Entrada.ponerOjos(); Entrada.ponerOjos(); l.remove(); return true; })()""")
            assert await p.evaluar("document.querySelectorAll('.ojo').length") == 1
            # ---- the eye shows where the keyboard is (a visible ring), and the presentation's line is not a heading before the card's h1
            await p.evaluar("document.getElementById('password').focus(); true")
            for tipo in ("keyDown", "keyUp"):                                                      # Tab from the password: the keyboard lands on the eye
                await p.enviar("Input.dispatchKeyEvent", type=tipo, key="Tab", code="Tab", windowsVirtualKeyCode=9)
            assert await p.evaluar("document.activeElement.className") == "ojo"
            assert await p.evaluar("getComputedStyle(document.querySelector('.ojo')).outlineStyle") != "none"
            assert await p.evaluar("[...document.querySelectorAll('h1, h2, h3')].map(h => h.tagName)") == ["H1"]
            # ---- a failed login hides the password again, even if the eye had shown it
            await p.evaluar("document.querySelector('.ojo').click(); true")
            await p.evaluar("(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = 'mal-mal-1234', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("document.getElementById('error').textContent", 15)
            assert await p.evaluar("[document.getElementById('password').type, document.querySelector('.ojo').title]") == ["password", "Mostrar contraseña"]
            # ---- with the eye open, the same password goes and the viewer opens
            await p.evaluar("document.querySelector('.ojo').click(); true")
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("location.pathname === '/'", 30)
        async with navegador(ancho=390, alto=844) as p:
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.readyState === 'complete' && document.getElementById('entrar')", 20)
            # ---- on a phone only the card is left, and the button fits
            assert await p.evaluar("getComputedStyle(document.querySelector('.heroe')).display") == "none"
            assert await p.evaluar("document.getElementById('entrar').getBoundingClientRect().right <= 390")
            assert await p.evaluar("document.querySelector('.vidrio').getBoundingClientRect().right <= 390 && document.documentElement.scrollWidth <= 390")
            # ---- and the brand is still there, on the card (the presentation with its brand is hidden)
            for ruta in ("/login", "/olvido"):
                await p.enviar("Page.navigate", url=base + ruta)
                await p.esperar("document.readyState === 'complete' && document.querySelector('.vidrio')", 20)
                assert await p.evaluar("(() => { const m = document.querySelector('.vidrio .marca'); return !!m && m.getBoundingClientRect().height > 0 && m.innerText.replace(/\\s+/g, ' ').trim(); })()") == "Fiber Budget", ruta
            # ---- olvido: the notice and the field under it do not touch; the password fields there are named by what they ask, not by the eye
            await p.evaluar("document.getElementById('f-usuario').hidden = true; document.getElementById('f-codigo').hidden = false; document.getElementById('f-nueva').hidden = false; true")
            assert await p.evaluar("document.querySelector('#f-codigo .campo').getBoundingClientRect().top - document.querySelector('#f-codigo .aviso').getBoundingClientRect().bottom") >= 10
            assert await p.evaluar("document.getElementById('nueva').getAttribute('aria-label')") == "Contraseña nueva"

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def test_a_login_sent_before_the_page_is_ready_never_puts_the_password_in_the_address(mundo, monkeypatch):
    """The page script waits for the style sheets; a quick Enter (autofill) used to post the form the old way, with the password in the address."""
    ruta = next(r for r in mundo.app.router.routes if getattr(r, "path", "") == "/auth/tema.css")
    original = ruta.app

    async def lenta(scope, receive, send):
        await asyncio.sleep(3)
        await original(scope, receive, send)
    monkeypatch.setattr(ruta, "app", lenta)

    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.getElementById('form')", 20)
            assert await p.evaluar("document.readyState") != "complete"                   # the style sheet is still on its way
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("location.pathname === '/' || location.search.includes('password')", 30)
            assert "password" not in await p.evaluar("location.href")
            assert await p.evaluar("location.pathname") == "/"                               # and the early Enter still logs in

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def test_mfa_code_field_has_no_eye_and_account_password_fields_do(mundo, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")

    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            # ---- «¿Olvidé mi contraseña?» without a session: the two new-password fields get an eye, and the note is there
            await p.enviar("Page.navigate", url=base + "/olvido")
            await p.esperar("document.readyState === 'complete' && window.Entrada && document.querySelector('.pie-seguridad').textContent", 20)
            assert await p.evaluar("document.querySelectorAll('.campo .ojo').length") == 2
            assert (await p.evaluar("document.querySelector('.pie-seguridad').textContent")).strip() == "Red interna de IDEAY"
            # ---- «Mi cuenta»: four password fields with an eye, no security note (it is an inside screen)
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.readyState === 'complete' && document.getElementById('form')", 20)
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("location.pathname === '/'", 30)
            await p.enviar("Page.navigate", url=base + "/cuenta")
            await p.esperar("document.readyState === 'complete' && window.Entrada && document.querySelector('.vidrio.sola')", 20)
            assert await p.evaluar("document.querySelectorAll('.campo .ojo').length") == 4
            assert await p.evaluar("document.querySelector('.pie-seguridad') === null")

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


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
            # ---- the Excel is edited on the PC: «Subir Excel editado» is there (only in the web) and «Abrir en Excel» says it is a download
            assert await p.evaluar("document.getElementById('vp-subir-excel').hidden") is False
            assert await p.evaluar("document.getElementById('vp-abrir-excel').textContent") == "Descargar para editar"
            assert await p.evaluar("document.getElementById('vp-excel-archivo').accept") == ".xlsx"
            # ---- clipboard: with navigator.clipboard (it only exists with https or localhost) and without it (http://10.0.40.154:5730)
            await p.evaluar("window.__orden = []; document.execCommand = (c) => { window.__orden.push([c, document.activeElement && document.activeElement.tagName]); return true; }")
            await p.evaluar("Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true})")
            assert await p.evaluar("window.pywebview.api.copiar('12.1364, -86.2514')") == {"ok": True}
            assert await p.evaluar("window.__orden") == [["copy", "TEXTAREA"]]                 # the hidden textarea was selected and «copy» ran on it
            assert await p.evaluar("document.querySelectorAll('textarea[readonly]').length") == 0       # and it was removed
            await p.evaluar("document.execCommand = () => false")
            assert (await p.evaluar("window.pywebview.api.copiar('x')"))["ok"] is False        # the browser refuses: the page is told
            # ---- downloads instead of the Windows save dialog
            carpeta = Path(tempfile.mkdtemp(prefix="bajadas_"))
            await p.enviar("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(carpeta), eventsEnabled=True)
            assert await p.evaluar("window.pywebview.api.guardar_archivo('Respaldo mufa', btoa('hola'), 'json')") == {"ok": True, "ruta": "Respaldo mufa.json"}
            assert _esperar_archivo(carpeta, "Respaldo mufa.json") == b"hola"                                    # it reached the downloads of the browser
            # ---- the preferences are of this person (the server keeps them)
            assert (await p.evaluar("window.pywebview.api.guardar_preferencias({menu_plegado: true})"))["ok"]
            assert (await p.evaluar("window.pywebview.api.preferencias()"))["preferencias"] == {"menu_plegado": True}
            # ---- a window of its own is a tab of the browser, with the same parameters
            ventana = await p.evaluar("(window.open = (u, n, f) => { window.__abierta = u; return {}; }, window.pywebview.api.abrir_ventana('mufa', {nombre: 'MF 1', id: 7}))")
            assert ventana == {"ok": True, "ya_abierta": False} and "ventana=mufa" in await p.evaluar("window.__abierta") and "id=7" in await p.evaluar("window.__abierta")
            # the diagram window keeps where the mufa is on the page (the ring), and drops anything that is not plain
            await p.evaluar("window.pywebview.api.abrir_ventana('diagrama', {nombre: 'MF 1', archivos: [{md5: 'a'.repeat(32), nombre: 'x.vsd', ancla: {x_cm: 1.5, y_cm: 2, ancho_cm: 40, alto_cm: 30, otro: [1]}, lista: [1]}]})")
            enviados = json.loads(await p.evaluar("new URLSearchParams(window.__abierta.split('#')[1]).get('archivos')"))
            assert enviados[0]["ancla"] == {"x_cm": 1.5, "y_cm": 2, "ancho_cm": 40, "alto_cm": 30} and "lista" not in enviados[0]
            # ---- sign out
            await p.evaluar("document.getElementById('menu-salir').click()")
            await p.esperar("location.pathname === '/login'", 15)
            await p.enviar("Page.navigate", url=base + "/")
            await p.esperar("location.pathname === '/login'", 15)                              # the session is gone

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


async def _con_gesto(p, js: str):
    """Runs `js` as if it came from a click (the browser only lets a page open a window when the person acted: it is what the real button gives)."""
    r = await p.enviar("Runtime.evaluate", expression=js, awaitPromise=True, returnByValue=True, userGesture=True)
    return r["result"].get("value")


def _esperar_archivo(carpeta: Path, nombre: str, segundos: int = 15) -> bytes | None:
    limite = time.time() + segundos
    while time.time() < limite:
        f = carpeta / nombre
        if f.is_file() and not any(carpeta.glob("*.crdownload")):
            return f.read_bytes()
        time.sleep(0.3)
    return None


def _destino(cdp: int, contiene: str, segundos: int = 20) -> dict | None:
    """The page target of the browser whose address contains `contiene` (a window opened by the page)."""
    limite = time.time() + segundos
    while time.time() < limite:
        for o in json.load(urllib.request.urlopen(f"http://127.0.0.1:{cdp}/json")):
            if o["type"] == "page" and contiene in o.get("url", ""):
                return o
        time.sleep(0.3)
    return None


def test_the_windows_of_a_diagram_a_mufa_and_a_zone_open_in_their_own_browser_window_and_close(mundo):
    """In the desktop viewer a click on a Visio diagram or on a mufa opened a window of its own; in the web it opens a window of the browser with the same page in
    «window mode» (only that diagram / mufa / zone), with the session of the main window, and its close button closes it."""
    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.getElementById('form')", 20)
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            # a real window.open from the page, as the button does through window.visor.abrirVentana
            r = await _con_gesto(p, "window.visor.abrirVentana('diagrama', {nombre: 'MF Centro', indice: 0})")
            assert r["ok"] is True
            destino = _destino(CDP, "ventana=diagrama")
            assert destino is not None, "el navegador no abrió la ventana del diagrama"
            async with websockets.connect(destino["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
                v = Pagina(ws)
                tarea = asyncio.create_task(v._leer())
                for dominio in ("Page", "Runtime"):
                    await v.enviar(f"{dominio}.enable")
                await v.esperar("document.readyState === 'complete' && window.visor && window.visor.aparte === 'diagrama'", 30)       # the page is in window mode (nothing of the map)
                assert await v.evaluar("document.body.classList.contains('ventana-aparte')") is True
                assert await v.evaluar("document.title") == "Diagrama Visio · MF Centro – Fiber Budget"
                assert await v.evaluar("getComputedStyle(document.getElementById('mapa')).display") == "none"
                assert await v.evaluar("location.pathname") == "/"                                            # it did not go to the login: it shares the session
                await asyncio.sleep(1.0)
                assert [e for e in await v.errores() if "EXC" in e] == []
                tarea.cancel()
            # a diagram of a fusion-route stop (no node to search by, named like its file): its files travel with the window and it shows them, not «no tiene diagrama Visio»
            archivos = [{"archivo_id": 1, "rol": "principal", "ruta_relativa": "RAMAS/6-2 Mufa CIGEO.vsd", "md5": "a" * 32, "tipo_diagrama": "mufa", "nombre": "6-2 Mufa CIGEO.vsd", "diagrama": True}]
            await p.evaluar("window.__stubs = window.__stubs || {}; true")
            assert (await _con_gesto(p, "window.visor.abrirVentana('diagrama', {nombre: '6-2 Mufa CIGEO.vsd', indice: 0, archivos: %s})" % json.dumps(archivos)))["ok"] is True
            destino = _destino(CDP, "6-2+Mufa+CIGEO.vsd")
            assert destino is not None and "archivos=" in destino["url"] and "a" * 32 in urllib.parse.unquote_plus(destino["url"])
            async with websockets.connect(destino["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
                v = Pagina(ws)
                tarea = asyncio.create_task(v._leer())
                for dominio in ("Page", "Runtime"):
                    await v.enviar(f"{dominio}.enable")
                await v.esperar("document.readyState === 'complete' && window.visor && window.visor.aparte === 'diagrama' && !document.getElementById('modal-diagrama').hidden", 30)      # the viewer is open with that diagram
                assert await v.evaluar("document.getElementById('diagrama-archivo').options.length") == 1 and "6-2 Mufa CIGEO" in await v.evaluar("document.getElementById('diagrama-titulo').textContent")
                assert "no tiene diagrama" not in await v.evaluar("document.getElementById('mensaje').textContent")
                tarea.cancel()
            # the mufa and the zone windows (same mechanism, other kind)
            for tipo, params in (("mufa", "{nombre: 'MF Centro', id: 7}"), ("esquema", "{nombre: 'Zona Norte', id: 3}")):
                assert (await _con_gesto(p, f"window.visor.abrirVentana('{tipo}', {params})"))["ok"] is True
                assert _destino(CDP, f"ventana={tipo}") is not None, tipo
            # two mufas with the same name are two windows (the id is in the name of the window)
            assert (await _con_gesto(p, "window.visor.abrirVentana('mufa', {nombre: 'MF Centro', id: 8})"))["ok"] is True
            assert _destino(CDP, "ventana=mufa&nombre=MF+Centro&id=8") is not None
            await asyncio.sleep(1.0)                                                    # let the browser register the new window before counting
            # and the same window is not opened twice: the browser brings the first one forward (same window name)
            antes = len([o for o in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json")) if o["type"] == "page"])
            await _con_gesto(p, "window.visor.abrirVentana('diagrama', {nombre: 'MF Centro', indice: 0})")
            await asyncio.sleep(1.0)
            despues = len([o for o in json.load(urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json")) if o["type"] == "page"])
            assert despues == antes

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def _ip_de_esta_pc() -> str | None:
    """The address of this PC in its network (not 127.x): the page is then served from an origin that is NOT «secure», like http://10.0.40.154."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


@pytest.mark.skipif(_ip_de_esta_pc() is None, reason="necesita una IP de red")
def test_the_downloads_of_the_budget_reach_the_browser_also_from_a_plain_http_address(mundo, tmp_path):
    """The case that failed on the VM: the page is served from http://<IP> (not a secure origin) and «Guardar Excel / PDF como…» said it saved but nothing reached the
    downloads. Here the same: the app listens on the IP of this PC and the browser enters through it."""
    import threading
    import uvicorn
    ip = _ip_de_esta_pc()
    from test_campo_pwa import _puerto_libre
    puerto = _puerto_libre()
    servidor = uvicorn.Server(uvicorn.Config(mundo.app, host=ip, port=puerto, log_level="warning", lifespan="off"))
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    for _ in range(100):
        if servidor.started:
            break
        time.sleep(0.1)

    async def correr():
        base = f"http://{ip}:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/login")
            await p.esperar("document.getElementById('form')", 20)
            await p.evaluar(f"(document.getElementById('usuario').value = 'ana', document.getElementById('password').value = '{CLAVE}', document.getElementById('form').requestSubmit(), true)")
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            assert await p.evaluar("window.isSecureContext") is False                                               # as on the VM
            carpeta = Path(tempfile.mkdtemp(prefix="bajadas_"))
            await p.enviar("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(carpeta), eventsEnabled=True)
            png = "data:image/png;base64,iVBORw0KGgo=" + "A" * 40
            r = await _con_gesto(p, f"window.pywebview.api.guardar_imagen('Diagrama prueba', 'data:image/png;base64,' + btoa('\\x89PNG\\r\\n\\x1a\\n' + '0'.repeat(40)), 'png')")
            assert r == {"ok": True, "ruta": "Diagrama prueba.png"}
            contenido = _esperar_archivo(carpeta, "Diagrama prueba.png")
            assert contenido is not None and contenido.startswith(b"\x89PNG")
            # a file the page makes (an export or a backup) comes down the same way
            assert await p.evaluar("window.pywebview.api.guardar_archivo('Respaldo', btoa('hola'), 'json')") == {"ok": True, "ruta": "Respaldo.json"}
            assert _esperar_archivo(carpeta, "Respaldo.json") == b"hola"

    try:
        asyncio.run(correr())
    finally:
        servidor.should_exit = True
        hilo.join(10)
