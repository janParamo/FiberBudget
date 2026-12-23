"""Login de la versión web (fase 2): contraseñas argon2, bloqueo a los 5 intentos, sesiones de 8 horas, cambio de contraseña, auditoría,
y el filtro que exige sesión en todo menos en las rutas con su propia clave (/visor/*, /presupuesto*, /health). Base desechable (redes_base)."""
import pytest
from fastapi.testclient import TestClient

import main  # noqa: F401  (before the fixtures: it reads the environment on import)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas import auth, web_auth
from visor_rutas.redes import db
from visor_rutas.redes.api import ServicioRedes
from visor_rutas.redes.db import DatosInvalidos

CLAVE = "Clave-segura-1"


def _usuario(con, usuario="ana", rol="editor", password=CLAVE, nombre="Ana Pérez"):
    return auth.crear_o_actualizar(con, usuario=usuario, password=password, nombre=nombre, rol=rol)


# --------------------------------------------------------------------------- contraseñas
@pytest.mark.parametrize("mala", ["corta1", "sólo-letras-largas", "1234567890123", "x" * 201, ""])
def test_a_weak_password_is_refused(mala):
    with pytest.raises(DatosInvalidos):
        auth.validar_password(mala, "ana")


def test_the_password_is_never_stored_in_clear(con_redes):
    fila = _usuario(con_redes)
    assert fila["password_hash"].startswith("$argon2id$") and CLAVE not in fila["password_hash"]
    assert auth.verificar_password(fila["password_hash"], CLAVE) and not auth.verificar_password(fila["password_hash"], "otra-clave-1")
    assert not auth.verificar_password(None, CLAVE)


def test_the_user_name_cannot_be_the_password():
    with pytest.raises(DatosInvalidos):
        auth.validar_password("usuario12345", "Usuario12345")


# --------------------------------------------------------------------------- entrar, sesión, bloqueo
def test_login_opens_a_session_that_ends_with_logout_and_everything_is_audited(con_redes):
    fila = _usuario(con_redes)
    token, usuario = auth.entrar(con_redes, "ANA", CLAVE, ip="10.0.0.5")                       # the user name ignores the case
    assert usuario["id"] == fila["id"] and usuario["ultimo_acceso"] is not None
    assert auth.usuario_de_sesion(con_redes, token)["id"] == fila["id"]
    assert con_redes.execute("SELECT token_hash FROM redes.sesiones").fetchone()["token_hash"] != token      # only the hash is kept
    auth.salir(con_redes, token, "10.0.0.5")
    assert auth.usuario_de_sesion(con_redes, token) is None
    acciones = [f["accion"] for f in auth.auditoria_reciente(con_redes)]
    assert "entrada" in acciones and "salida" in acciones


def test_a_wrong_password_and_an_unknown_user_get_the_same_message(con_redes):
    _usuario(con_redes)
    for usuario, clave in (("ana", "otra-Clave-9"), ("nadie", CLAVE), ("", ""), ("ana", "")):
        with pytest.raises(auth.EntradaRechazada) as exc:
            auth.entrar(con_redes, usuario, clave)
        assert str(exc.value) == auth.ERROR_ENTRADA


def test_five_failed_attempts_lock_the_user_even_for_the_right_password(con_redes):
    fila = _usuario(con_redes)
    for _ in range(auth.MAX_INTENTOS):
        with pytest.raises(auth.EntradaRechazada):
            auth.entrar(con_redes, "ana", "otra-Clave-9")
    with pytest.raises(auth.EntradaRechazada, match="Demasiados intentos"):
        auth.entrar(con_redes, "ana", CLAVE)
    assert auth.por_id(con_redes, fila["id"])["bloqueado_hasta"] is not None
    con_redes.execute("UPDATE redes.usuarios SET bloqueado_hasta = now() - interval '1 minute' WHERE id = %s", (fila["id"],))      # the time passes
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    assert token and auth.por_id(con_redes, fila["id"])["intentos_fallidos"] == 0


def test_a_good_login_resets_the_failed_attempts(con_redes):
    fila = _usuario(con_redes)
    for _ in range(auth.MAX_INTENTOS - 1):
        with pytest.raises(auth.EntradaRechazada):
            auth.entrar(con_redes, "ana", "otra-Clave-9")
    assert auth.por_id(con_redes, fila["id"])["intentos_fallidos"] == auth.MAX_INTENTOS - 1
    auth.entrar(con_redes, "ana", CLAVE)
    assert auth.por_id(con_redes, fila["id"])["intentos_fallidos"] == 0


def test_expired_sessions_and_deactivated_users_do_not_pass(con_redes):
    fila = _usuario(con_redes)
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    con_redes.execute("UPDATE redes.sesiones SET expira_en = now() - interval '1 second'")
    assert auth.usuario_de_sesion(con_redes, token) is None
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    assert auth.usuario_de_sesion(con_redes, token) is not None
    con_redes.execute("UPDATE redes.usuarios SET borrado_en = now() WHERE id = %s", (fila["id"],))
    assert auth.usuario_de_sesion(con_redes, token) is None
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con_redes, "ana", CLAVE)
    assert auth.usuario_de_sesion(con_redes, "") is None and auth.usuario_de_sesion(con_redes, None) is None


def test_the_session_lasts_eight_hours(con_redes):
    _usuario(con_redes)
    auth.entrar(con_redes, "ana", CLAVE)
    horas = con_redes.execute("SELECT extract(epoch FROM expira_en - creado_en) / 3600 AS h FROM redes.sesiones").fetchone()["h"]
    assert 7.99 < float(horas) < 8.01


def test_changing_the_password_asks_for_the_current_one_and_closes_the_other_sessions(con_redes):
    fila = _usuario(con_redes)
    viejo, usuario = auth.entrar(con_redes, "ana", CLAVE)
    with pytest.raises(DatosInvalidos) as exc:
        auth.cambiar_password(con_redes, usuario, "no-es-Clave-1", "Nueva-clave-22")
    assert "actual" in exc.value.errores
    with pytest.raises(DatosInvalidos):
        auth.cambiar_password(con_redes, usuario, CLAVE, "corta")
    nuevo = auth.cambiar_password(con_redes, usuario, CLAVE, "Nueva-clave-22")
    assert auth.usuario_de_sesion(con_redes, viejo) is None and auth.usuario_de_sesion(con_redes, nuevo)["id"] == fila["id"]
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con_redes, "ana", CLAVE)
    assert auth.entrar(con_redes, "ana", "Nueva-clave-22")[0]


def test_an_existing_person_of_the_viewer_keys_becomes_a_user_with_password(con_redes):
    antes = con_redes.execute("INSERT INTO redes.usuarios (nombre, rol, persona_visor) VALUES ('jan', 'lector', 'jan') RETURNING id").fetchone()["id"]
    fila = auth.crear_o_actualizar(con_redes, usuario="jan", password=CLAVE, nombre="Jan Paramo", rol="super_administrador")
    assert fila["id"] == antes and fila["rol"] == "super_administrador" and fila["persona_visor"] == "jan" and fila["nombre"] == "Jan Paramo"
    assert con_redes.execute("SELECT count(*) AS n FROM redes.usuarios").fetchone()["n"] == 1


def test_the_command_line_script_creates_the_first_admin(con_redes, base_redes, monkeypatch):
    from visor_rutas import crear_admin
    monkeypatch.setattr(db, "conectar", lambda *a, **k: con_redes)
    monkeypatch.setenv("FIBER_PASSWORD", CLAVE)
    assert crear_admin.main(["--usuario", "jan", "--nombre", "Jan Paramo", "--rol", "super_administrador"]) == 0
    assert auth.entrar(con_redes, "jan", CLAVE)[1]["rol"] == "super_administrador"
    assert crear_admin.main(["--usuario", "otro", "--rol", "inventado"]) == 2


# --------------------------------------------------------------------------- HTTP
@pytest.fixture
def web(con_redes, base_redes, monkeypatch):
    _, params = base_redes
    servicio = ServicioRedes(conectar=lambda: db.conectar(params=params))
    monkeypatch.setattr(web_auth, "servicio", lambda: servicio)
    _usuario(con_redes)
    yield TestClient(main.app, follow_redirects=False)
    servicio.cerrar()


def _entrar(cliente, clave=CLAVE, usuario="ana"):
    return cliente.post("/auth/login", json={"usuario": usuario, "password": clave})


def test_without_a_session_the_pages_go_to_the_login_and_the_calls_get_401(web):
    r = web.get("/", headers={"Accept": "text/html"})
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/"
    assert web.get("/auth/yo").status_code == 401
    assert web.get("/api/cualquiera").status_code == 401
    assert web.get("/docs", headers={"Accept": "text/html"}).status_code == 303          # not even the documentation is open
    assert web.get("/login").status_code == 200 and "Iniciar sesión" in web.get("/login").text


def test_the_routes_with_their_own_key_do_not_need_a_session(web, monkeypatch):
    monkeypatch.setattr(main.db, "check_connection", lambda: None)
    assert web.get("/health").status_code == 200
    assert web.get("/visor/estado").status_code in (401, 404)                            # the key of the viewer decides, not the session
    r = web.post("/presupuesto", json={})
    assert r.status_code in (401, 404, 422) and "Inicie sesión" not in r.text            # the X-API-Key of n8n decides


def test_login_sets_an_httponly_cookie_and_the_session_opens_the_pages(web):
    r = _entrar(web)
    assert r.status_code == 200 and r.json()["ok"] and "password_hash" not in r.text and "argon2" not in r.text and CLAVE not in r.text
    galleta = r.headers["set-cookie"].lower()
    assert "fb_sesion=" in galleta and "httponly" in galleta and "samesite=lax" in galleta and "max-age=28800" in galleta
    assert web.get("/auth/yo").json()["usuario"]["usuario"] == "ana"
    assert web.get("/", headers={"Accept": "text/html"}).status_code == 200


def test_the_viewer_tab_shows_the_fiber_budget_icon(web):
    _entrar(web)
    assert '<link rel="icon" href="/auth/logo.svg" type="image/svg+xml">' in web.get("/", headers={"Accept": "text/html"}).text


def test_a_wrong_password_is_401_and_a_form_post_is_not_accepted(web):
    r = _entrar(web, "mala-Clave-9")
    assert r.status_code == 401 and r.json()["error"] == auth.ERROR_ENTRADA and "set-cookie" not in r.headers
    assert web.post("/auth/login", data={"usuario": "ana", "password": CLAVE}).status_code == 415      # a form of another site cannot send JSON


def test_logout_ends_the_session(web):
    _entrar(web)
    assert web.post("/auth/logout", json={}).status_code == 200
    assert web.get("/auth/yo").status_code == 401


def test_the_cookie_gets_secure_only_when_asked(web, monkeypatch):
    assert "secure" not in _entrar(web).headers["set-cookie"].lower()
    monkeypatch.setenv("COOKIE_SEGURA", "1")
    assert "secure" in _entrar(web).headers["set-cookie"].lower()


def test_change_password_over_http_and_a_forced_change_blocks_everything_else(web, con_redes):
    _entrar(web)
    r = web.post("/auth/cambiar_password", json={"actual": "no-es-Clave-1", "nueva": "Nueva-clave-22"})
    assert r.status_code == 422 and "actual" in r.json()["errores"]
    assert web.post("/auth/cambiar_password", json={"actual": CLAVE, "nueva": "Nueva-clave-22"}).json()["ok"]
    assert web.get("/auth/yo").status_code == 200                                        # the new session came with the answer
    # a reset forces the person to choose another one
    fila = con_redes.execute("SELECT id FROM redes.usuarios WHERE usuario = 'ana'").fetchone()
    auth.poner_password(con_redes, fila["id"], "Reseteada-123", cambiar_al_entrar=True)
    otro = TestClient(main.app, follow_redirects=False)
    r = _entrar(otro, "Reseteada-123")
    assert r.json()["usuario"]["cambiar_password"] is True
    assert otro.get("/api/algo").status_code == 403 and otro.get("/api/algo").json()["error"] == "cambiar_password"
    assert otro.get("/", headers={"Accept": "text/html"}).headers["location"] == "/cuenta"
    assert otro.get("/cuenta").status_code == 200
    assert otro.post("/auth/cambiar_password", json={"actual": "Reseteada-123", "nueva": "Definitiva-456"}).json()["ok"]
    assert otro.get("/", headers={"Accept": "text/html"}).status_code == 200


def test_the_next_address_is_only_a_path_of_this_site(web):
    assert web_auth._siguiente("/proyectos?x=1") == "/proyectos?x=1"
    assert web_auth._siguiente("//otro.sitio") == "/" and web_auth._siguiente("https://otro.sitio") == "/" and web_auth._siguiente(None) == "/"
