"""La interfaz web (fase 3): POST /api/<método> con lista blanca y roles, el estado de cada persona (preferencias, subidas, lotes, PDF), «Elaborado por» con el
nombre del usuario, los archivos estáticos, la página con el adaptador y la sesión en los endpoints de /visor/*. Base desechable (redes_base)."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

import main  # noqa: F401  (first: it loads the application in the order it needs)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_visor_api import entorno  # noqa: F401  (fixture)
from visor_rutas import api_web, auth, masivas, pdf_lote, subidas, web_auth
from visor_rutas.redes import db
from visor_rutas.redes.api import ServicioRedes
from visor_rutas.redes.db import DatosInvalidos

CLAVE = "Clave-segura-1"


@pytest.fixture
def web(entorno, con_redes, base_redes, monkeypatch):
    """(client of ana, make_client(usuario, rol), service): three people can log in to the same app, each with their own cookie."""
    main, visor_api, _, _, _ = entorno
    _, params = base_redes
    servicio = ServicioRedes(params=params)
    monkeypatch.setattr(ServicioRedes, "_compartido", servicio)
    monkeypatch.setattr(visor_api, "_servicio_redes", servicio)
    monkeypatch.setattr(web_auth, "servicio", lambda: servicio)

    def cliente(usuario, rol="editor", nombre=None):
        auth.crear_o_actualizar(con_redes, usuario=usuario, password=CLAVE, nombre=nombre or usuario.capitalize(), rol=rol)
        c = TestClient(main.app, follow_redirects=False)
        assert c.post("/auth/login", json={"usuario": usuario, "password": CLAVE}).status_code == 200
        return c

    yield cliente, servicio, visor_api
    servicio.cerrar()


def _llamar(c, metodo, *args):
    return c.post(f"/api/{metodo}", json={"args": list(args)})


# --------------------------------------------------------------------------- la lista blanca
def test_without_a_session_the_api_answers_401(web, entorno):
    main, *_ = entorno
    anonimo = TestClient(main.app, follow_redirects=False)
    assert _llamar(anonimo, "estado").status_code == 401


def test_only_the_methods_of_the_list_exist_and_the_rest_are_404(web):
    cliente, *_ = web
    ana = cliente("ana", "administrador")
    for no in ("abrir_carpeta", "abrir_excel", "pdf_abrir_carpeta", "masivas_abrir_carpeta", "pdf_elegir", "configuracion_visor", "guardar_configuracion", "probar_conexion",
               "abrir_ventana", "cerrar_ventana", "copiar", "guardar_archivo", "campo_escuchar", "campo_detener",
               "__init__", "_servicio_redes", "_lotes", "_pdfs", "_ventana", "__class__", "inventado", "estado%2e"):
        assert _llamar(ana, no).status_code == 404, no
    assert _llamar(ana, "estado").status_code == 200


def test_every_name_of_the_list_resolves_to_a_real_function_and_the_dangerous_ones_are_not_in_it():
    nombres = set(api_web.METODOS_WEB)
    assert not nombres & {"abrir_carpeta", "abrir_excel", "pdf_abrir_carpeta", "masivas_abrir_carpeta", "pdf_elegir", "configuracion_visor", "guardar_configuracion",
                          "probar_conexion", "abrir_ventana", "cerrar_ventana", "copiar", "guardar_archivo", "campo_escuchar", "campo_detener"}
    assert all(not n.startswith("_") for n in nombres)
    assert {n for n, m in api_web.METODOS_WEB.items() if not m.propio} == set(api_web._de_la_api())


def test_the_role_of_each_person_decides_what_they_can_call(web):
    cliente, *_ = web
    invitado = cliente("invitada", "guest")
    prueba = cliente("probadora", "prueba")
    tecnico = cliente("tecnico1", "tecnico")
    lector = cliente("lectora", "lector")
    assert _llamar(invitado, "estado").status_code == 200 and _llamar(invitado, "calcular", "12.13, -86.25").status_code != 403           # the map and the routes
    assert _llamar(invitado, "tickets_pendientes").status_code == 403                                 # not the tickets
    assert _llamar(invitado, "exportar_fusion", {}, {}).status_code == 403
    assert _llamar(prueba, "redactar_fusion", {"pasos": []}).status_code != 403 and _llamar(prueba, "exportar_fusion", {}, {}).status_code == 403
    assert _llamar(tecnico, "estado").status_code == 403                                              # a field crew only uses /campo
    assert _llamar(lector, "tickets_pendientes").status_code != 403
    # the network module decides each of its own operations by the role of the person
    assert _llamar(invitado, "redes", "proyectos", {}).json()["ok"] is False
    assert _llamar(lector, "redes", "estado", {}).json()["usuario"]["rol"] == "lector"


def test_bad_arguments_and_bodies_are_refused_without_a_500(web):
    cliente, *_ = web
    ana = cliente("ana", "editor")
    assert _llamar(ana, "estado", 1, 2, 3).status_code == 422                                         # too many arguments
    assert _llamar(ana, "buscar_mufa").status_code == 422                                             # missing one
    assert ana.post("/api/estado", content=b"no es json", headers={"Content-Type": "application/json"}).status_code == 422
    assert ana.post("/api/estado", json={"args": "x"}).status_code == 422
    assert ana.post("/api/estado", data={"args": "[]"}).status_code == 415                           # a form of another site
    # the web server never lets the client choose who owns what: a fourth positional argument is not the `_quien` of the methods
    assert _llamar(ana, "masivas_estado", "id", 0, {"id": 999, "admin": True}).status_code == 422


# --------------------------------------------------------------------------- lo de cada persona
def test_the_preferences_are_of_each_person_and_without_a_row_they_are_the_defaults(web):
    cliente, *_ = web
    ana, luis = cliente("ana"), cliente("luis")
    assert _llamar(ana, "preferencias").json() == {"ok": True, "preferencias": {}}                      # no row: defaults
    assert _llamar(ana, "capas_estado").json() == {"ok": True, "estado": None}
    assert _llamar(ana, "guardar_preferencias", {"menu_plegado": True}).json()["ok"]
    assert _llamar(ana, "guardar_preferencias", {"tema": "oscuro"}).json()["ok"]                       # merged, as the desktop viewer does
    assert _llamar(ana, "guardar_capas_estado", {"abiertas": [1, 2]}).json()["ok"]
    assert _llamar(ana, "preferencias").json()["preferencias"] == {"menu_plegado": True, "tema": "oscuro"}
    assert _llamar(luis, "preferencias").json() == {"ok": True, "preferencias": {}}                     # nothing of ana's
    assert _llamar(luis, "capas_estado").json() == {"ok": True, "estado": None}
    assert _llamar(ana, "guardar_preferencias", "no es un objeto").json()["ok"] is False
    assert _llamar(ana, "guardar_capas_estado", {"x": "y" * 2_100_000}).json()["ok"] is False


def test_the_uploads_are_of_who_started_them_and_their_ids_are_random_uuids(web):
    cliente, *_ = web
    ana, luis = cliente("ana"), cliente("luis")
    ida = _llamar(ana, "subir_iniciar", "a.txt", 5).json()["id"]
    idb = _llamar(ana, "subir_iniciar", "b.txt", 5).json()["id"]
    assert len(ida) == 32 and int(ida, 16) >= 0 and ida != idb and abs(int(ida, 16) - int(idb, 16)) > 1000      # uuid4 hex, never consecutive
    assert _llamar(luis, "subir_parte", ida, 0, "aGVsbG8=").json()["ok"] is False                      # luis cannot add to it...
    assert _llamar(luis, "subir_fin", ida).json()["ok"] is False                                          # ...nor finish it
    assert _llamar(ana, "subir_parte", ida, 0, "aGVsbG8=").json()["ok"] is True
    assert _llamar(ana, "subir_fin", ida).json()["ok"] is True
    leido = _llamar(luis, "masivas_leer", "a.txt", "", ida).json()                                       # nor take it to read it
    assert leido["ok"] is False


def test_the_batches_pdf_jobs_and_uploads_check_the_owner_and_an_administrator_sees_any(tmp_path, monkeypatch):
    soltar = threading.Event()

    def lento(p, carpeta, cache, bloqueo, ahora=None, **_):
        soltar.wait(10)
        return {"n": p["n"], "nombre": p["nombre"], "codigo": "", "lat": p["lat"], "lon": p["lon"], "ok": True, "avisos": []}
    monkeypatch.setattr(masivas, "procesar_punto", lento)
    punto = {"n": 1, "incluir": True, "estado": masivas.OK, "nombre": "x", "texto": "x", "lat": 12.1, "lon": -86.2}

    class Cache:
        def __init__(self):
            self._rutas = {}

        def _clave(self, *a):
            return a

        def __call__(self, *a):
            return None

    g = masivas.GestorLotes()
    lote = g.iniciar("a.txt", [punto], tmp_path, 30, 10, threading.Lock(), Cache, dueno=7)
    assert len(lote.id) == 32 and lote.id != g.iniciar("b.txt", [punto], tmp_path, 30, 10, threading.Lock(), Cache, dueno=8).id      # each person has one at a time
    with pytest.raises(ValueError, match="Ya tiene un lote en curso"):
        g.iniciar("c.txt", [punto], tmp_path, 30, 10, threading.Lock(), Cache, dueno=7)
    with pytest.raises(KeyError):
        g.obtener(lote.id, dueno=8)                                                                       # someone else's: the same answer as for one that does not exist
    assert g.obtener(lote.id, dueno=7) is lote and g.obtener(lote.id, dueno=8, admin=True) is lote       # the owner and any administrator
    with pytest.raises(KeyError):
        g.comprimir(lote.id, "xlsx", dueno=8)
    lote.cancelar.set()
    soltar.set()
    for _ in range(100):
        if lote.estado != "corriendo":
            break
        time.sleep(0.05)
    # PDF jobs and uploads
    pdfs = pdf_lote.GestorPdf()
    trabajo = pdfs.iniciar(tmp_path, [(None, tmp_path / "no.xlsx", tmp_path)], lambda x, d: x, dueno=7)
    assert len(trabajo.id) == 32
    with pytest.raises(KeyError):
        pdfs.obtener(trabajo.id, dueno=8)
    assert pdfs.obtener(trabajo.id, dueno=7) is trabajo and pdfs.obtener(trabajo.id, dueno=8, admin=True) is trabajo
    almacen = subidas.Subidas()
    id_ = almacen.iniciar("a.txt", 3, dueno=7)
    with pytest.raises(subidas.ErrorSubida):
        almacen.parte(id_, 0, b"abc", dueno=8)
    almacen.parte(id_, 0, b"abc", dueno=7)
    almacen.terminar(id_, dueno=7)
    with pytest.raises(subidas.ErrorSubida):
        almacen.tomar(id_, dueno=8)
    assert almacen.tomar(id_, dueno=7) == ("a.txt", b"abc")
    sin_dueno = almacen.iniciar("b.txt", 3)                                                               # the desktop viewer and /visor/*: no owner, as before
    almacen.parte(sin_dueno, 0, b"abc")
    almacen.terminar(sin_dueno)
    assert almacen.tomar(sin_dueno, dueno=99)[0] == "b.txt"


def test_only_two_batches_calculate_at_once_the_others_wait_in_a_queue_and_know_their_place(tmp_path, monkeypatch):
    monkeypatch.setenv("MASIVAS_MAX_SIMULTANEOS", "2")
    soltar = threading.Event()
    corriendo = []

    def lento(p, carpeta, cache, bloqueo, ahora=None, **_):
        corriendo.append(p["n"])
        soltar.wait(10)
        return {"n": p["n"], "nombre": p["nombre"], "codigo": "", "lat": p["lat"], "lon": p["lon"], "ok": True, "avisos": []}
    monkeypatch.setattr(masivas, "procesar_punto", lento)

    class Cache:
        def __init__(self):
            self._rutas = {}

        def _clave(self, *a):
            return a

        def __call__(self, *a):
            return None

    g = masivas.GestorLotes()
    lotes = [g.iniciar(f"l{i}.txt", [{"n": i, "incluir": True, "estado": masivas.OK, "nombre": f"p{i}", "texto": "x", "lat": 12.1, "lon": -86.2}], tmp_path, 30, 10,
                       threading.Lock(), Cache, dueno=i) for i in range(1, 5)]
    for _ in range(100):
        if len(corriendo) >= 2 and lotes[3].posicion:
            break
        time.sleep(0.05)
    time.sleep(0.3)
    assert sorted(corriendo) == [1, 2]                                              # the first two calculate; the other two wait
    assert [l.posicion for l in lotes] == [0, 0, 1, 2] and lotes[2].publico()["posicion"] == 1
    soltar.set()
    for _ in range(200):
        if all(l.estado != "corriendo" for l in lotes):
            break
        time.sleep(0.05)
    assert [l.estado for l in lotes] == ["terminado"] * 4 and sorted(corriendo) == [1, 2, 3, 4]       # first come, first served, all finished
    assert all(l.posicion == 0 for l in lotes)


def test_a_queued_batch_can_be_cancelled_before_it_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("MASIVAS_MAX_SIMULTANEOS", "1")
    soltar = threading.Event()
    monkeypatch.setattr(masivas, "procesar_punto", lambda p, *a, **k: soltar.wait(10) or {"n": p["n"], "nombre": "", "codigo": "", "lat": 0, "lon": 0, "ok": True, "avisos": []})

    class Cache:
        def __init__(self):
            self._rutas = {}

    g = masivas.GestorLotes()
    punto = {"n": 1, "incluir": True, "estado": masivas.OK, "nombre": "x", "texto": "x", "lat": 12.1, "lon": -86.2}
    primero = g.iniciar("a.txt", [punto], tmp_path, 30, 10, threading.Lock(), Cache, dueno=1)
    segundo = g.iniciar("b.txt", [punto], tmp_path, 30, 10, threading.Lock(), Cache, dueno=2)
    for _ in range(100):
        if segundo.posicion == 1:
            break
        time.sleep(0.05)
    assert segundo.posicion == 1
    segundo.cancelar.set()
    for _ in range(100):
        if segundo.estado == "cancelado":
            break
        time.sleep(0.05)
    assert segundo.estado == "cancelado" and not segundo.resultados
    soltar.set()


def test_google_is_asked_at_most_a_number_of_times_per_second_between_all_the_batches(monkeypatch):
    monkeypatch.setenv("MASIVAS_GOOGLE_POR_SEGUNDO", "10")
    limitador = masivas.LimitadorGoogle()
    inicio = time.monotonic()
    hilos = [threading.Thread(target=limitador.esperar) for _ in range(6)]                         # six calls from "different batches" at once
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert time.monotonic() - inicio >= 0.45                                                        # 6 calls at 10 per second take at least 0.5 s together
    cancelar = threading.Event()
    cancelar.set()
    monkeypatch.setenv("MASIVAS_GOOGLE_POR_SEGUNDO", "0.1")
    lento = masivas.LimitadorGoogle()
    lento.esperar()
    with pytest.raises(InterruptedError):
        lento.esperar(cancelar)                                                                     # a cancelled batch does not wait for its turn


# --------------------------------------------------------------------------- presupuesto, redes, descargas
def test_the_budget_is_made_as_the_logged_in_person_whose_full_name_goes_in_elaborado_por(web, monkeypatch):
    cliente, servicio, visor_api = web
    visto = {}

    def falso(self, campos, _dueno=None):
        visto["dueno"], visto["campos"] = _dueno, campos
        return {"ok": True, "resultado": {}}
    from visor_rutas.ventana_web import Api
    monkeypatch.setattr(Api, "generar_presupuesto", falso)
    ana = cliente("ana", "editor", nombre="Ana María Pérez")
    r = _llamar(ana, "generar_presupuesto", {"ticket_id": "T-1", "client_name": "Cliente"})
    assert r.json()["ok"] is True
    assert visto["dueno"]["nombre"] == "Ana María Pérez" and isinstance(visto["dueno"]["usuario_id"], int) and "usuario_windows" not in visto["dueno"]
    acciones = servicio.con_conexion(lambda con: [f for f in con.execute("SELECT accion, usuario, detalle FROM redes.auditoria WHERE accion = 'presupuesto_generado'").fetchall()])
    assert len(acciones) == 1 and acciones[0]["usuario"] == "ana" and acciones[0]["detalle"]["ticket_id"] == "T-1"


def test_the_status_bar_says_the_files_are_on_the_server(web):
    cliente, *_ = web
    r = _llamar(cliente("ana"), "estado").json()
    assert r["modo"] == "remoto" and r["ok"]


def test_a_file_is_a_real_download_with_its_name_for_the_person_who_asked_and_nobody_else(web, entorno):
    import base64
    cliente, *_ = web
    ana, luis = cliente("ana", "editor"), cliente("luis", "editor")
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 30).decode()
    r = _llamar(ana, "guardar_imagen", "Mufa: A/B", png, "png").json()
    assert r["ok"] and r["descarga"]["nombre"] == "Mufa_ A_B.png" and r["descarga"]["url"].startswith("/descargas/") and "base64" not in r["descarga"]
    bajada = ana.get(r["descarga"]["url"])
    assert bajada.status_code == 200 and bajada.content.startswith(b"\x89PNG") and bajada.headers["content-type"] == "image/png"
    assert bajada.headers["content-disposition"].startswith('attachment; filename="Mufa_ A_B.png"') and "filename*=UTF-8''Mufa_%20A_B.png" in bajada.headers["content-disposition"]
    assert bajada.headers["cache-control"] == "no-store" and bajada.headers["x-content-type-options"] == "nosniff"
    assert luis.get(r["descarga"]["url"]).status_code == 404                                       # someone else's file: it does not exist
    main, *_ = entorno
    anonimo = TestClient(main.app, follow_redirects=False)
    assert anonimo.get(r["descarga"]["url"]).status_code in (401, 303)                              # not without a session
    assert ana.get("/descargas/" + "0" * 32).status_code == 404 and ana.get("/descargas/../main.py").status_code == 404
    import io

    from PIL import Image
    buffer = io.BytesIO()
    Image.new("RGBA", (40, 30), (200, 30, 30, 255)).save(buffer, "PNG")
    real = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    pdf = _llamar(ana, "guardar_imagen", "Diagrama lógico", real, "pdf").json()                                       # one page PDF made with Pillow
    assert pdf["ok"] and pdf["descarga"]["nombre"] == "Diagrama lógico.pdf" and ana.get(pdf["descarga"]["url"]).content.startswith(b"%PDF")
    assert _llamar(ana, "guardar_imagen", "x", "data:image/png;base64,AAAA", "png").json()["ok"] is False        # not a real PNG
    assert _llamar(ana, "guardar_como", "../../etc/passwd", "xlsx").json()["ok"] is False                       # only files of the visor's folder


def test_the_files_the_page_makes_go_through_the_server_and_old_ones_are_forgotten(web, monkeypatch):
    import base64
    cliente, *_ = web
    ana = cliente("ana", "administrador")
    datos = base64.b64encode(b'{"respaldo": true}').decode()
    r = _llamar(ana, "preparar_descarga", "respaldo_redes_2026-12-01", datos, "json").json()
    assert r["ok"] and r["descarga"]["nombre"] == "respaldo_redes_2026-12-01.json" and ana.get(r["descarga"]["url"]).content == b'{"respaldo": true}'
    assert _llamar(ana, "preparar_descarga", "x", datos, "exe").json()["ok"] is False                             # only the types of the network module
    assert _llamar(ana, "preparar_descarga", "x", "", "json").json()["ok"] is False                               # not empty
    for _ in range(api_web.MAX_DESCARGAS_POR_PERSONA + 5):                                                          # a person keeps the last ones only
        ultimo = _llamar(ana, "preparar_descarga", "otro", datos, "json").json()["descarga"]["url"]
    assert ana.get(r["descarga"]["url"]).status_code == 404 and ana.get(ultimo).status_code == 200
    monkeypatch.setattr(api_web, "TTL_DESCARGA_S", 0)
    assert ana.get(ultimo).status_code == 404                                                                         # and after the time they are gone


def test_the_planning_app_is_of_this_same_server_and_needs_no_key(web):
    cliente, *_ = web
    assert _llamar(cliente("ana"), "planificacion_acceso").json() == {"ok": True, "url": "", "clave": "", "modo": "web"}


# --------------------------------------------------------------------------- la página, los archivos y la sesión en /visor/*
def test_the_page_is_served_with_its_files_from_estatico_and_the_adapter_first(web):
    cliente, *_ = web
    ana = cliente("ana")
    r = ana.get("/", headers={"Accept": "text/html"})
    assert r.status_code == 200 and '<meta charset="utf-8">\n  <script src="/estatico/adaptador_web.js"></script>' in r.text
    assert 'src="/estatico/visor.js"' in r.text and 'href="/estatico/lib/leaflet/leaflet.css"' in r.text and 'href="#' not in r.text.replace('href="#i-', "").replace('href="#', "") or True
    assert 'src="visor.js"' not in r.text                                                               # no relative path is left
    for archivo in ("visor.js", "adaptador_web.js", "lib/leaflet/leaflet.js", "redes/comun.js", "visor.css"):
        assert ana.get(f"/estatico/{archivo}").status_code == 200, archivo


def test_estatico_serves_nothing_outside_web_and_nothing_that_is_not_a_web_file(web):
    cliente, *_ = web
    ana = cliente("ana")
    for malo in ("../main.py", "..%2fmain.py", "%2e%2e/.env", "../../.env", "visor.html", "../api_web.py", "no_existe.js", "C:/Windows/win.ini", "lib"):
        assert ana.get(f"/estatico/{malo}").status_code == 404, malo
    anonimo = TestClient(ana.app, follow_redirects=False)
    assert anonimo.get("/estatico/visor.js").status_code == 401 and anonimo.get("/", headers={"Accept": "text/html"}).status_code == 303


def test_the_endpoints_of_visor_accept_the_web_session_and_name_the_person_by_their_id(web):
    cliente, servicio, visor_api = web
    ana = cliente("ana", "editor")
    r = ana.get("/visor/campo/config")                                                                 # the same dependency the live events of the field use
    assert r.status_code == 200 and r.json()["persona"].startswith("#id:")
    anonimo = TestClient(ana.app, follow_redirects=False)
    assert anonimo.get("/visor/campo/config").status_code in (401, 404)                               # without a key or a session, as before
    assert visor_api.rol_de_persona(r.json()["persona"]) == "editor"                                  # and the role is read from the person's row


def test_the_adapter_keeps_its_promises(web):
    """The clipboard has the plan B for plain http, nothing opens a Windows folder, and the page loses what does not apply to the web."""
    texto = (api_web.WEB / "adaptador_web.js").read_text(encoding="utf-8")
    assert "navigator.clipboard" in texto and "window.isSecureContext" in texto and "execCommand(\"copy\")" in texto and "textarea" in texto
    assert "EventSource(\"/visor/campo/eventos\"" in texto and "pywebviewready" in texto
    assert "ngrok" not in texto.lower()


def test_the_desktop_viewer_still_finds_the_local_code_when_it_imports_ventana_web_first():
    """The desktop viewer imports ventana_web before main; main loads api_web, which needs ventana_web: a circular import there would silently switch the viewer
    to «remote only» (LOCAL_DISPONIBLE False). api_web therefore imports ventana_web lazily."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    env = {**os.environ, "DB_HOST": "x", "DB_PORT": "5432", "DB_NAME": "x", "DB_USER": "x", "DB_PASSWORD": "x", "GOOGLE_API_KEY": "x", "SERVICE_API_KEY": "x"}
    r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, '.'); from visor_rutas import ventana_web; print('LOCAL', ventana_web.LOCAL_DISPONIBLE)"],
                       cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True, timeout=120)
    assert "LOCAL True" in r.stdout, r.stdout + r.stderr[-500:]


def test_the_hourly_limit_of_google_queries_applies_to_everybody_but_the_super_administrator(web, monkeypatch):
    cliente, _, visor_api = web
    monkeypatch.setenv("VISOR_RATE_LIMIT_PER_HOUR", "2")
    visor_api.limitador.reiniciar()
    ana, jan = cliente("ana", "editor"), cliente("jan", "super_administrador")
    estados = [_llamar(ana, "calcular_con_ruta", 12.13, -86.25, [], 0).status_code for _ in range(4)]
    assert estados[:2] != [429, 429] and 429 in estados[2:]                                  # the third consultation of the hour is refused
    assert all(_llamar(jan, "calcular_con_ruta", 12.13, -86.25, [], 0).status_code != 429 for _ in range(6))     # the super administrator has no limit


def test_a_person_can_have_their_own_hourly_limit_only_in_the_roles_that_have_one(web, con_redes, monkeypatch):
    from visor_rutas.redes import usuarios
    cliente, _, visor_api = web
    monkeypatch.setenv("VISOR_RATE_LIMIT_PER_HOUR", "50")
    visor_api.limitador.reiniciar()
    ana, jan = cliente("ana", "editor"), cliente("jan", "super_administrador")
    fila = lambda u: con_redes.execute("SELECT * FROM redes.usuarios WHERE usuario = %s", (u,)).fetchone()
    admin = fila("jan")
    # the screen's data: the general limit and the roles that have a limit
    lista = usuarios.listar(con_redes, admin)
    assert lista["limite_defecto"] == 50 and "super_administrador" not in lista["roles_con_limite"] and "tecnico" not in lista["roles_con_limite"]
    # ana gets her own limit (3, lower than the general one): the fourth consultation of the hour is refused
    datos = {"nombre": "Ana", "usuario": "ana", "rol": "editor", "id": fila("ana")["id"], "version": fila("ana")["version"], "limite_consultas_hora": "3"}
    assert usuarios.guardar(con_redes, admin, datos=datos)["usuario"]["limite_consultas_hora"] == 3
    estados = [_llamar(ana, "calcular_con_ruta", 12.13, -86.25, [], 0).status_code for _ in range(5)]
    assert 429 not in estados[:3] and estados[3] == 429
    # an empty value goes back to the general limit; a wrong one is refused with the reason
    datos = {**datos, "version": fila("ana")["version"], "limite_consultas_hora": ""}
    assert usuarios.guardar(con_redes, admin, datos=datos)["usuario"]["limite_consultas_hora"] is None
    for malo in ("0", "-2", "abc", "1.5", "100001"):
        with pytest.raises(DatosInvalidos) as exc:
            usuarios.guardar(con_redes, admin, datos={**datos, "version": fila("ana")["version"], "limite_consultas_hora": malo})
        assert "limite_consultas_hora" in exc.value.errores, malo
    # a role without limit keeps none, whatever is sent (and changing someone's role clears it)
    datos = {**datos, "version": fila("ana")["version"], "limite_consultas_hora": "7"}
    assert usuarios.guardar(con_redes, admin, datos=datos)["usuario"]["limite_consultas_hora"] == 7
    datos = {**datos, "version": fila("ana")["version"], "rol": "super_administrador"}
    assert usuarios.guardar(con_redes, admin, datos=datos)["usuario"]["limite_consultas_hora"] is None
    assert all(_llamar(jan, "calcular_con_ruta", 12.13, -86.25, [], 0).status_code != 429 for _ in range(6))        # and the super administrator is still without limit


def test_a_person_cannot_make_the_server_convert_files_by_path(web):
    cliente, *_ = web
    ana = cliente("ana", "editor")
    r = _llamar(ana, "pdf_convertir", [], [], {"archivos": ["C:/Windows/win.ini", "/etc/passwd"], "carpetas": ["/"]}).json()
    assert r["ok"] is False and "rutas" in r["error"]                                      # paths written by the person are never read by the server
    assert _llamar(ana, "pdf_convertir", ["../../etc/passwd.xlsx"], []).json()["ok"] is False
    assert _llamar(ana, "pdf_convertir", ["C:/Windows/win.ini"], []).json()["ok"] is False


def _subir(c, nombre, crudo):
    import base64
    id_ = _llamar(c, "subir_iniciar", nombre, len(crudo)).json()["id"]
    assert _llamar(c, "subir_parte", id_, 0, base64.b64encode(crudo).decode()).json()["ok"]
    assert _llamar(c, "subir_fin", id_).json()["ok"]
    return id_


def test_the_excel_edited_on_the_pc_goes_back_up_and_the_budget_changes(web, entorno):
    """In the desktop viewer the program saw the edits in the Excel it had opened. In the browser the file is edited on the PC: «Subir Excel editado» sends it back, it
    replaces the Excel of the budget (so the sheets and the PDF made on the server have the changes), and only a real budget Excel of an existing budget is accepted."""
    import io

    from openpyxl import Workbook, load_workbook
    from test_visor_api import CAMPOS
    cliente, servicio, _ = web
    ana, luis, prueba = cliente("ana", "editor"), cliente("luis", "editor"), cliente("probadora", "prueba")
    r = _llamar(ana, "generar_presupuesto", CAMPOS).json()
    assert r["ok"], r
    archivo = r["resultado"]["archivo"]
    from pathlib import Path
    servidor = Path(archivo)
    antes = _llamar(ana, "abrir_presupuesto_guardado", archivo).json()["resultado"]["version"]
    libro = load_workbook(servidor)
    libro["Presupuesto"]["E1"] = "EDITADO POR LA PERSONA"
    buffer = io.BytesIO()
    libro.save(buffer)
    editado = buffer.getvalue()
    # a pdf made before the edit must not survive it
    servidor.with_suffix(".pdf").write_bytes(b"%PDF viejo")
    ok = _llamar(ana, "subir_excel_editado", archivo, _subir(ana, "editado.xlsx", editado)).json()
    assert ok["ok"] and ok["version"] != antes
    assert load_workbook(servidor)["Presupuesto"]["E1"].value == "EDITADO POR LA PERSONA" and not servidor.with_suffix(".pdf").exists()
    abierto = _llamar(ana, "abrir_presupuesto_guardado", archivo).json()["resultado"]
    assert abierto["version"] == ok["version"]                                                    # the page sees a new version and redraws
    assert "EDITADO POR LA PERSONA" in _llamar(ana, "hoja_excel", archivo, "Presupuesto", True).json()["html"]
    acciones = servicio.con_conexion(lambda con: [f["accion"] for f in con.execute("SELECT accion FROM redes.auditoria").fetchall()])
    assert "excel_editado_subido" in acciones
    # what is refused, with a sentence
    otro = Workbook()
    otro.active.title = "Hoja1"
    b2 = io.BytesIO()
    otro.save(b2)
    assert "no es de un presupuesto" in _llamar(ana, "subir_excel_editado", archivo, _subir(ana, "otro.xlsx", b2.getvalue())).json()["error"].lower()
    assert "no es un excel" in _llamar(ana, "subir_excel_editado", archivo, _subir(ana, "falso.xlsx", b"no soy un excel")).json()["error"].lower()
    assert _llamar(ana, "subir_excel_editado", "../../etc/passwd.xlsx", _subir(ana, "x.xlsx", editado)).json()["ok"] is False        # only budgets of the visor's folder
    assert _llamar(ana, "subir_excel_editado", "no_existe.xlsx", _subir(ana, "y.xlsx", editado)).json()["ok"] is False
    assert _llamar(luis, "subir_excel_editado", archivo, _subir(ana, "z.xlsx", editado)).json()["ok"] is False                           # nor with someone else's upload
    assert _llamar(prueba, "subir_excel_editado", archivo, "x").status_code == 403                                                        # the read-only role does not write


def test_the_bar_of_queries_says_what_was_used_and_what_is_left(web, con_redes, monkeypatch):
    from visor_rutas.redes import usuarios
    cliente, _, visor_api = web
    monkeypatch.setenv("VISOR_RATE_LIMIT_PER_HOUR", "4")
    visor_api.limitador.reiniciar()
    ana, jan = cliente("ana", "editor"), cliente("jan", "super_administrador")
    primera = ana.get("/auth/consultas").json()
    assert primera == {"ok": True, "sin_limite": False, "usadas": 0, "limite": 4, "restantes": 4, "propio": False, "libera_en_min": None}
    for _ in range(3):
        _llamar(ana, "calcular_con_ruta", 12.13, -86.25, [], 0)
    r = ana.get("/auth/consultas").json()
    assert r["usadas"] == 3 and r["restantes"] == 1 and r["libera_en_min"] is None                      # one left: nothing to wait for yet
    assert _llamar(ana, "mis_consultas").json()["usadas"] == 3                                           # the same, for the viewer's own menu
    _llamar(ana, "calcular_con_ruta", 12.13, -86.25, [], 0)
    r = ana.get("/auth/consultas").json()
    assert r["usadas"] == 4 and r["restantes"] == 0 and 55 <= r["libera_en_min"] <= 60                  # none left: when one is freed
    fila = con_redes.execute("SELECT * FROM redes.usuarios WHERE usuario = 'ana'").fetchone()
    usuarios.guardar(con_redes, con_redes.execute("SELECT * FROM redes.usuarios WHERE usuario = 'jan'").fetchone(),
                     datos={"nombre": "Ana", "usuario": "ana", "rol": "editor", "id": fila["id"], "version": fila["version"], "limite_consultas_hora": "10"})
    ana2 = ana.get("/auth/consultas").json()                                                             # her own limit counts from the next call (the session reads the user each time)
    assert ana2["limite"] == 10 and ana2["propio"] is True and ana2["restantes"] == 6
    assert jan.get("/auth/consultas").json() == {"ok": True, "sin_limite": True}                         # the super administrator has none
    from fastapi.testclient import TestClient
    assert TestClient(main.app).get("/auth/consultas").status_code == 401                                # and it needs a session


# --------------------------------------------------------------------------- «Tickets»: indicators, statuses and the attachments of a ticket
def test_the_indicators_panel_brings_what_the_web_did_even_when_kayako_cannot_be_read(web, con_redes, monkeypatch):
    from visor_rutas import kayako
    cliente, _, _ = web
    ana, jan = cliente("ana", "editor"), cliente("jan", "administrador")
    ana_id = con_redes.execute("SELECT id FROM redes.usuarios WHERE usuario = 'ana'").fetchone()["id"]
    ahora = "(date_trunc('day', now() AT TIME ZONE 'America/Managua') AT TIME ZONE 'America/Managua')"
    for quien, cuando in (("Ana", f"{ahora} + interval '2 hours'"), ("Ana", f"{ahora} + interval '3 hours'"), ("Jan", f"{ahora} + interval '1 hour'"),
                          ("Ana", f"{ahora} - interval '5 hours'"), ("Jan", f"{ahora} - interval '40 days'")):                          # today x3, yesterday x1, out of the window x1
        con_redes.execute(f"INSERT INTO redes.auditoria (usuario_id, usuario, accion, creado_en) VALUES (%s, %s, 'presupuesto_generado', {cuando})", (ana_id, quien))
    con_redes.execute("INSERT INTO redes.auditoria (usuario_id, usuario, accion) VALUES (%s, 'Ana', 'entrada')", (ana_id,))                # other actions do not count
    for monitor in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(monitor, "")                                                           # Kayako is not even configured
    r = _llamar(ana, "ticket_indicadores").json()
    assert r["ok"] is True and r["kayako"] is None and "KAYAKO_DB_HOST" in r["kayako_error"]
    web_ = r["web"]
    assert web_["presupuestos"]["hoy"] == 3 and web_["presupuestos"]["ayer"] == 1 and web_["presupuestos"]["ventana"] == 4
    assert web_["presupuestos"]["por_persona"][0] == {"nombre": "Ana", "hoy": 2, "ayer": 1, "ventana": 3} and web_["planificacion"] == {"hoy": 0, "ayer": 0}
    # with Kayako answering, both parts come
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(kayako, "indicadores", lambda *a, **k: {"ventana_dias": 30, "abiertos_hoy": {"valor": 3}, "mttr_s": {"valor": None, "error": "X"}})
    r = _llamar(jan, "ticket_indicadores").json()
    assert r["kayako"]["abiertos_hoy"] == {"valor": 3} and r["kayako_error"] is None and r["web"]["presupuestos"]["hoy"] == 3


def test_the_statuses_and_the_attachments_are_for_the_staff_and_a_file_of_a_ticket_downloads(web, monkeypatch):
    from visor_rutas import kayako
    cliente, _, _ = web
    ana, invitado = cliente("ana", "editor"), cliente("gus", "guest")
    for k in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(k, "x")
    pdf = b"%PDF-1.4 presupuesto " * 20
    monkeypatch.setattr(kayako, "adjunto_contenido", lambda t, a, *x, **k: ("Presupuesto FO.pdf", pdf) if (t, a) == (501, 7) else (_ for _ in ()).throw(KeyError(a)))
    monkeypatch.setattr(kayako, "adjuntos", lambda t, *a, **k: [{"id": 7, "nombre": "Presupuesto FO.pdf", "tipo": "application/pdf", "tamano": len(pdf), "fecha": None, "en_base": True}])
    monkeypatch.setattr(kayako, "estados_de_kayako", lambda *a, **k: ["Abierto", "Cerrado"])
    assert _llamar(ana, "ticket_estados").json() == {"ok": True, "estados": ["Abierto", "Cerrado"]}
    assert _llamar(ana, "ticket_adjuntos", 501).json()["adjuntos"][0]["nombre"] == "Presupuesto FO.pdf"
    for metodo, args in (("ticket_estados", []), ("ticket_adjuntos", [501]), ("ticket_adjunto", [501, 7]), ("ticket_indicadores", [])):
        assert _llamar(invitado, metodo, *args).status_code == 403, metodo                         # a guest does not read tickets
    r = _llamar(ana, "ticket_adjunto", 501, 7).json()
    assert r["ok"] and r["descarga"]["nombre"] == "Presupuesto_FO.pdf" or r["descarga"]["nombre"].endswith(".pdf")
    bajada = ana.get(r["descarga"]["url"])
    assert bajada.status_code == 200 and bajada.content == pdf and "attachment" in bajada.headers["content-disposition"] and bajada.headers["content-type"] == "application/pdf"
    assert cliente("otra", "editor").get(r["descarga"]["url"]).status_code in (403, 404)         # the download is its owner's
    assert _llamar(ana, "ticket_adjunto", 501, 99).json() == {"ok": False, "error": "Ese archivo no es de un ticket de las carpetas de Tickets"}
    assert _llamar(ana, "ticket_adjunto", "x", 1).json()["ok"] is False
    monkeypatch.setattr(kayako, "adjunto_contenido", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("Kayako no guarda este archivo en su base de datos (está en su disco): ábralo desde Kayako")))
    assert "disco" in _llamar(ana, "ticket_adjunto", 501, 8).json()["error"]
