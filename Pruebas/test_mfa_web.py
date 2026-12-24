"""MFA (fase 4b), parte 3: el login en dos pasos por HTTP (cookies, rutas /auth/mfa/*, páginas y lo que una sesión pendiente NO puede abrir).
Base desechable (redes_base)."""
import re
import time

import pyotp
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import main  # noqa: F401  (first: it loads the application in the order it needs)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_api_web import web  # noqa: F401  (fixture)
from test_visor_api import entorno  # noqa: F401  (fixture)
from visor_rutas import auth, mfa

CLAVE = "Clave-segura-1"
HTML = {"Accept": "text/html"}


@pytest.fixture(autouse=True)
def _entorno_mfa(monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "1")
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("MFA_OBLIGATORIO_ROLES", raising=False)
    mfa.limite.reiniciar()


def _cliente(web, con_redes, usuario, rol):
    cliente, _, _ = web
    auth.crear_o_actualizar(con_redes, usuario=usuario, password=CLAVE, nombre=usuario.capitalize(), rol=rol)
    c = TestClient(main.app, follow_redirects=False)
    r = c.post("/auth/login", json={"usuario": usuario, "password": CLAVE})
    return c, r


def _activar(c):
    """Enrols the person of the client (pending or full session); returns (TOTP, codes)."""
    secreto = c.post("/auth/mfa/enrolar", json={}).json()["secreto"].replace(" ", "")
    totp = pyotp.TOTP(secreto)
    r = c.post("/auth/mfa/confirmar", json={"codigo": totp.now()})
    assert r.status_code == 200, r.text
    return totp, r.json()["codigos"]


def _codigo_nuevo(totp, paso=1):
    return totp.at(time.time() + 30 * paso)


# --------------------------------------------------------------------------- paso 1
def test_an_optional_role_without_mfa_gets_a_full_session(web, con_redes):
    c, r = _cliente(web, con_redes, "ana", "lector")
    assert r.json()["estado"] == "completa" and c.post("/api/estado", json={"args": []}).status_code == 200


def test_a_pending_session_opens_nothing_but_the_mfa_screens(web, con_redes, entorno):
    c, r = _cliente(web, con_redes, "root", "administrador")
    assert r.status_code == 200 and r.json()["estado"] == "pendiente_enrolamiento" and "rol" not in r.json()["usuario"]
    assert "Max-Age=300" in r.headers["set-cookie"] and "httponly" in r.headers["set-cookie"].lower()
    assert c.post("/api/estado", json={"args": []}).status_code == 401
    assert c.post("/api/estado", json={"args": []}).json()["error"] == "mfa_pendiente"
    assert c.get("/auth/yo").status_code == 401 and c.get("/descargas/lo-que-sea").status_code == 401
    assert c.get("/docs").status_code in (401, 303)
    pagina = c.get("/", headers=HTML)
    assert pagina.status_code == 303 and pagina.headers["location"] == "/mfa"                 # the page of the viewer goes to the activation
    assert c.get("/mfa").status_code == 200 and c.get("/auth/mfa/estado").json()["estado"] == "pendiente_enrolamiento"
    with c.stream("GET", "/visor/campo/eventos") as sse:                                      # the live events (SSE) accept the cookie: not this one
        assert sse.status_code in (401, 403, 404)


def test_a_pending_code_session_is_also_closed_to_the_api_and_the_enrolment_routes(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    _activar(c)
    c.post("/auth/logout", json={})
    c, r = _cliente(web, con_redes, "root", "administrador")
    assert r.json()["estado"] == "pendiente_mfa"
    assert c.post("/api/estado", json={"args": []}).status_code == 401
    assert c.post("/auth/mfa/enrolar", json={}).status_code == 401                            # nothing to enrol: only the code
    assert c.post("/auth/mfa/regenerar", json={"codigo": "123456"}).status_code == 401
    assert c.get("/", headers=HTML).headers["location"] == "/mfa"


# --------------------------------------------------------------------------- activar y entrar
def test_the_whole_flow_enrol_save_codes_logout_and_login_with_the_code(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "super_administrador")
    datos = c.post("/auth/mfa/enrolar", json={}).json()
    assert datos["qr"].startswith("data:image/svg+xml") and re.fullmatch(r"([A-Z2-7]{4} ){7}[A-Z2-7]{4}", datos["secreto"])
    assert c.post("/auth/mfa/confirmar", json={"codigo": "000000"}).status_code == 401        # a wrong code does not activate
    totp = pyotp.TOTP(datos["secreto"].replace(" ", ""))
    r = c.post("/auth/mfa/confirmar", json={"codigo": totp.now()})
    codigos = r.json()["codigos"]
    assert len(codigos) == 10 and r.headers["cache-control"] == "no-store"
    assert c.post("/api/estado", json={"args": []}).status_code == 401                        # saving the codes is still pending
    d = c.post("/auth/mfa/descargar", content="codigos=" + "%0A".join(codigos), headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"] and all(x in d.text for x in codigos)
    viejo = c.cookies.get(auth.COOKIE)
    r = c.post("/auth/mfa/continuar", json={})
    assert r.status_code == 200 and c.cookies.get(auth.COOKIE) != viejo                       # a new token
    assert c.post("/api/estado", json={"args": []}).status_code == 200
    c.post("/auth/logout", json={})
    c2, r = _cliente(web, con_redes, "root", "super_administrador")
    assert r.json()["estado"] == "pendiente_mfa"
    codigo = _codigo_nuevo(totp)
    assert c2.post("/auth/mfa/verificar", json={"codigo": "000000"}).status_code == 401
    pendiente = c2.cookies.get(auth.COOKIE)
    r = c2.post("/auth/mfa/verificar", json={"codigo": codigo})
    assert r.status_code == 200 and r.json()["usuario"]["usuario"] == "root" and r.json()["aviso"] is None
    assert c2.cookies.get(auth.COOKIE) != pendiente and c2.post("/api/estado", json={"args": []}).status_code == 200
    c3, _ = _cliente(web, con_redes, "root", "super_administrador")                           # the same code again, in another login
    assert c3.post("/auth/mfa/verificar", json={"codigo": codigo}).status_code == 401


def test_a_recovery_code_resets_the_password_through_http_and_does_not_open_the_login(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    _, codigos = _activar(c)
    c.post("/auth/mfa/continuar", json={})
    c.post("/auth/logout", json={})
    c2, r = _cliente(web, con_redes, "root", "administrador")
    assert r.json()["estado"] == "pendiente_mfa"
    assert c2.post("/auth/mfa/verificar", json={"codigo": codigos[0]}).status_code == 401      # a recovery code is not the code of the application
    anonimo = TestClient(main.app, follow_redirects=False)                                     # «olvidé mi contraseña» needs no session
    assert anonimo.get("/olvido").status_code == 200
    r = anonimo.post("/auth/recuperar", json={"usuario": "root", "codigo": codigos[0]})
    assert r.status_code == 200 and r.json() == {"ok": True, "cambiada": False, "restantes": 10}      # the check does not spend it
    r = anonimo.post("/auth/recuperar", json={"usuario": "root", "codigo": "ZZZZ-9999", "nueva": "Otra-clave-Nueva-77"})
    assert r.status_code == 401 and r.json()["error"] == "Usuario o código de recuperación incorrectos"
    assert anonimo.post("/auth/recuperar", json={"usuario": "root", "codigo": codigos[0], "nueva": "corta"}).status_code == 422
    r = anonimo.post("/auth/recuperar", json={"usuario": "root", "codigo": codigos[0], "nueva": "Otra-clave-Nueva-77"})
    assert r.status_code == 200 and r.json() == {"ok": True, "cambiada": True, "restantes": 9}
    assert anonimo.post("/auth/recuperar", json={"usuario": "root", "codigo": codigos[0], "nueva": "Tercera-clave-88"}).status_code == 401     # once
    assert anonimo.post("/auth/login", json={"usuario": "root", "password": CLAVE}).status_code == 401
    assert anonimo.post("/auth/login", json={"usuario": "root", "password": "Otra-clave-Nueva-77"}).json()["estado"] == "pendiente_mfa"
    assert anonimo.post("/auth/recuperar", data="usuario=root").status_code == 415            # only JSON (a form of another site cannot send it)


def test_the_recovery_endpoint_has_a_rate_limit(web, con_redes):
    anonimo = TestClient(main.app, follow_redirects=False)
    estados = [anonimo.post("/auth/recuperar", json={"usuario": "nadie", "codigo": "ABCD-2345"}).status_code for _ in range(mfa.MAX_POR_USUARIO + 3)]
    assert 401 in estados[:mfa.MAX_POR_USUARIO] and estados[-1] == 429


def test_the_style_logo_and_picture_of_the_entry_screens_are_public_and_the_other_auth_routes_still_work(web, con_redes):
    anonimo = TestClient(main.app, follow_redirects=False)
    for ruta, tipo in (("/auth/estilo.css", "text/css"), ("/auth/logo.svg", "image/svg+xml"), ("/auth/red.svg", "image/svg+xml"),
                       ("/auth/tema.css", "text/css"), ("/auth/entrada.js", "text/javascript")):
        r = anonimo.get(ruta)
        assert r.status_code == 200 and r.headers["content-type"].startswith(tipo) and len(r.content) > 200, ruta
    tema = anonimo.get("/auth/tema.css").text
    assert "--fb-celeste: #19b5ff" in tema and "--fb-azul: #2f80ff" in tema and ".fb-ico" in tema
    logo = anonimo.get("/auth/logo.svg").text
    assert 'aria-label="Fiber Budget"' in logo and logo.count("<circle") >= 8          # the cable cut: sheath, six fibres, centre
    assert anonimo.get("/auth/otra.css").status_code in (401, 404)
    assert anonimo.get("/auth/yo").status_code == 401 and anonimo.get("/auth/consultas").status_code == 401           # they are still behind the session
    for pagina in ("/login", "/olvido", "/mfa"):
        cuerpo = anonimo.get(pagina).text
        assert "/auth/estilo.css" in cuerpo and "Fiber" in cuerpo and "Budget" in cuerpo and "/auth/red.svg" in cuerpo, pagina
        assert pagina != "/login" or "Bienvenido de vuelta" in cuerpo
        assert "/auth/tema.css" in cuerpo and "/auth/entrada.js" in cuerpo and 'class="heroe"' in cuerpo and 'class="pie-seguridad"' in cuerpo, pagina
    assert 'class="codigo" type="password"' in anonimo.get("/mfa").text          # the 6-digit code stays hidden and, by its class, gets no eye


def test_the_entry_screens_say_whether_mfa_is_on(web, con_redes, monkeypatch):
    anonimo = TestClient(main.app, follow_redirects=False)
    for pagina in ("/login", "/olvido", "/mfa"):
        assert 'data-mfa="1"' in anonimo.get(pagina).text, pagina
    monkeypatch.setenv("MFA_HABILITADO", "0")                        # read on every request: no restart
    for pagina in ("/login", "/olvido", "/mfa"):
        cuerpo = anonimo.get(pagina).text
        assert 'data-mfa="0"' in cuerpo and 'data-mfa="?"' not in cuerpo, pagina


def test_five_wrong_codes_close_the_session_and_the_cookie_is_gone(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    _activar(c)
    c.post("/auth/mfa/continuar", json={})
    c.post("/auth/logout", json={})
    c, _ = _cliente(web, con_redes, "root", "administrador")
    for restan in (4, 3, 2, 1):
        r = c.post("/auth/mfa/verificar", json={"codigo": "000000"})
        assert r.status_code == 401 and f"Le quedan {restan}" in r.json()["error"] and not r.json().get("reiniciar")
    r = c.post("/auth/mfa/verificar", json={"codigo": "000000"})
    assert r.status_code == 401 and r.json()["reiniciar"] is True
    assert c.post("/auth/mfa/verificar", json={"codigo": "000000"}).json()["reiniciar"] is True       # the session does not exist any more


def test_wrong_codes_while_enrolling_also_end_the_pending_session(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    c.post("/auth/mfa/enrolar", json={})
    for _ in range(4):
        assert c.post("/auth/mfa/confirmar", json={"codigo": "000000"}).status_code == 401
    assert c.post("/auth/mfa/confirmar", json={"codigo": "000000"}).json()["reiniciar"] is True


def test_the_mfa_routes_have_a_rate_limit(web, con_redes):
    c, _ = _cliente(web, con_redes, "ana", "lector")
    estados = [c.post("/auth/mfa/enrolar", json={}).status_code for _ in range(mfa.MAX_POR_USUARIO + 3)]
    assert estados[:mfa.MAX_POR_USUARIO] == [200] * mfa.MAX_POR_USUARIO and estados[-1] == 429


def test_a_lost_key_says_to_set_up_again_and_the_administrator_reset_solves_it(web, con_redes, monkeypatch):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    totp, _ = _activar(c)
    c.post("/auth/mfa/continuar", json={})
    c.post("/auth/logout", json={})
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())                  # the key changed
    c, _ = _cliente(web, con_redes, "root", "administrador")
    r = c.post("/auth/mfa/verificar", json={"codigo": _codigo_nuevo(totp)})
    assert r.status_code == 409 and r.json()["reenrolar"] is True and r.json()["error"] == "Tu MFA debe configurarse de nuevo. Contacta al administrador."
    root = con_redes.execute("SELECT id FROM redes.usuarios WHERE usuario = 'root'").fetchone()
    mfa.resetear(con_redes, root["id"], origen="web")
    c, r = _cliente(web, con_redes, "root", "administrador")
    assert r.json()["estado"] == "pendiente_enrolamiento"                                    # it enrols again with the new key


# --------------------------------------------------------------------------- perfil: regenerar y desactivar
def test_the_profile_regenerates_codes_and_turns_mfa_off_for_an_optional_role(web, con_redes, monkeypatch):
    c, _ = _cliente(web, con_redes, "ana", "lector")
    totp, viejos = _activar(c)
    st = c.get("/auth/mfa/estado").json()
    assert st["estado"] == "completa" and st["activo"] and not st["obligatorio"] and st["restantes"] == 10
    assert c.post("/auth/mfa/regenerar", json={"codigo": "000000"}).status_code == 401
    nuevos = c.post("/auth/mfa/regenerar", json={"codigo": _codigo_nuevo(totp)}).json()["codigos"]
    assert len(nuevos) == 10 and not set(nuevos) & set(viejos)
    assert c.post("/auth/mfa/desactivar", json={"password": "mala-Clave-9", "codigo": _codigo_nuevo(totp, 1)}).status_code == 422
    monkeypatch.setattr(mfa, "_paso_actual", lambda ahora=None: int(time.time() // mfa.INTERVALO_S) + 2)       # a minute later: each code works once
    assert c.post("/auth/mfa/desactivar", json={"password": CLAVE, "codigo": _codigo_nuevo(totp, 2)}).status_code == 200
    assert c.get("/auth/mfa/estado").json()["activo"] is False


def test_a_mandatory_role_cannot_turn_mfa_off_from_the_profile(web, con_redes):
    c, _ = _cliente(web, con_redes, "root", "administrador")
    totp, _ = _activar(c)
    c.post("/auth/mfa/continuar", json={})
    r = c.post("/auth/mfa/desactivar", json={"password": CLAVE, "codigo": _codigo_nuevo(totp)})
    assert r.status_code == 403 and c.get("/auth/mfa/estado").json()["activo"] is True


# --------------------------------------------------------------------------- apagado y exclusiones
def test_with_mfa_switched_off_the_password_is_enough_even_for_an_administrator(web, con_redes, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")
    c, r = _cliente(web, con_redes, "root", "administrador")
    assert r.json()["estado"] == "completa" and c.post("/api/estado", json={"args": []}).status_code == 200
    assert c.post("/auth/mfa/enrolar", json={}).status_code == 403


def test_n8n_and_the_viewer_keys_do_not_use_mfa(web, con_redes, entorno):
    c, _ = _cliente(web, con_redes, "root", "administrador")                                   # even with a pending session in the cookie jar
    assert c.get("/health").status_code == 200
    r = c.get("/origen", headers={"X-API-Key": "secret"})
    assert r.json().get("error") not in ("unauthorized", "mfa_pendiente") and "Inicie sesión" not in r.text
    r = TestClient(main.app).get("/visor/campo/jornadas", headers={"X-Visor-Key": "clave-jan"})
    assert r.json().get("error") not in ("unauthorized", "mfa_pendiente") and "Inicie sesión" not in r.text


# --------------------------------------------------------------------------- administración de usuarios
def _admin_dentro(web, con_redes, monkeypatch, usuario="root", rol="super_administrador"):
    """A client of an administrator with a FULL session (it enters with MFA off, then MFA is turned on for the rest of the test)."""
    monkeypatch.setenv("MFA_HABILITADO", "0")
    c, r = _cliente(web, con_redes, usuario, rol)
    assert r.json()["estado"] == "completa"
    monkeypatch.setenv("MFA_HABILITADO", "1")
    return c


def _redes(c, metodo, datos=None):
    return c.post("/api/redes", json={"args": [metodo, datos or {}]})


def test_the_users_list_shows_the_mfa_state_and_the_administrator_resets_it(web, con_redes, monkeypatch):
    root = _admin_dentro(web, con_redes, monkeypatch)
    ana = auth.crear_o_actualizar(con_redes, usuario="ana", password=CLAVE, nombre="Ana", rol="lector")
    eli = auth.crear_o_actualizar(con_redes, usuario="eli", password=CLAVE, nombre="Eli", rol="editor")
    secreto = mfa.iniciar_enrolamiento(con_redes, ana)["secreto"].replace(" ", "")
    mfa.confirmar_enrolamiento(con_redes, ana, pyotp.TOTP(secreto).now())
    auth.entrar(con_redes, "ana", CLAVE)                                                       # a pending session of ana
    estados = {u["usuario"]: u["mfa"] for u in _redes(root, "usuarios").json()["usuarios"]}
    assert estados == {"root": "pendiente", "ana": "activo", "eli": "pendiente"}
    r = _redes(root, "resetear_mfa_usuario", {"id": ana["id"]})
    assert r.status_code == 200 and r.json()["usuario"]["mfa"] == "no aplica"
    assert not mfa.esta_activo(con_redes, ana["id"]) and con_redes.execute("SELECT count(*) AS n FROM redes.sesiones WHERE usuario_id = %s", (ana["id"],)).fetchone()["n"] == 0
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_reseteado"][0]
    assert evento["usuario"] == "root" and evento["detalle"]["usuario"] == "ana" and evento["detalle"]["origen"] == "web"
    assert eli["id"]


def test_only_an_administrator_resets_mfa_and_only_the_super_administrator_does_it_to_administrators(web, con_redes, monkeypatch):
    cliente, _, _ = web
    _admin_dentro(web, con_redes, monkeypatch)                                                 # the super administrator exists
    adm = _admin_dentro(web, con_redes, monkeypatch, "adm", "administrador")
    otro = auth.crear_o_actualizar(con_redes, usuario="otro", password=CLAVE, nombre="Otro", rol="administrador")
    simple = auth.crear_o_actualizar(con_redes, usuario="simple", password=CLAVE, nombre="Simple", rol="lector")
    r = _redes(adm, "resetear_mfa_usuario", {"id": otro["id"]}).json()                         # the module answers 200 with ok=false and the reason
    assert r["ok"] is False and "super administrador" in r["error"]                            # an administrator cannot touch another administrator
    assert _redes(adm, "resetear_mfa_usuario", {"id": simple["id"]}).json()["ok"] is True
    ed = _admin_dentro(web, con_redes, monkeypatch, "ed", "editor")
    r = _redes(ed, "resetear_mfa_usuario", {"id": simple["id"]}).json()
    assert r["ok"] is False and "administrador" in r["error"]                                  # an editor cannot


# --------------------------------------------------------------------------- eliminar usuarios desactivados
def _eliminar(c, id_):
    return _redes(c, "eliminar_usuario", {"id": id_}).json()


def _desactivar(con_redes, id_):
    con_redes.execute("UPDATE redes.usuarios SET borrado_en = now() WHERE id = %s", (id_,))


def test_a_deactivated_user_without_records_is_deleted_for_good_and_it_is_audited(web, con_redes, monkeypatch):
    root = _admin_dentro(web, con_redes, monkeypatch)
    ana = auth.crear_o_actualizar(con_redes, usuario="ana", password=CLAVE, nombre="Ana", rol="lector")
    r = _eliminar(root, ana["id"])                                                             # active: not yet
    assert r["ok"] is False and "desactívelo" in r["error"].lower()
    _desactivar(con_redes, ana["id"])
    assert _eliminar(root, ana["id"]) == {"ok": True, "eliminado": ana["id"], "conserva_registros": False}      # nothing of her own: deleted for good
    assert con_redes.execute("SELECT count(*) AS n FROM redes.usuarios WHERE id = %s", (ana["id"],)).fetchone()["n"] == 0
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "usuario_eliminado"][0]
    assert evento["usuario"] == "root" and evento["detalle"]["usuario"] == "ana"


def test_a_person_who_was_only_seen_by_the_viewer_keys_is_deleted_with_their_identification_entries(web, con_redes, monkeypatch):
    from visor_rutas.redes import usuarios
    root = _admin_dentro(web, con_redes, monkeypatch)
    visto = usuarios.identificar(con_redes, persona_visor="marlon")                              # created the first time the key was seen: it leaves an «identificar» entry
    assert con_redes.execute("SELECT count(*) AS n FROM redes.historial WHERE usuario_id = %s", (visto["id"],)).fetchone()["n"] == 1
    _desactivar(con_redes, visto["id"])
    assert _eliminar(root, visto["id"])["ok"] is True


def test_a_user_with_records_of_their_own_leaves_the_list_and_cannot_sign_in_but_the_records_keep_the_name(web, con_redes, monkeypatch):
    root = _admin_dentro(web, con_redes, monkeypatch)
    eli = auth.crear_o_actualizar(con_redes, usuario="eli", password=CLAVE, nombre="Eli Rivas", rol="editor", correo="eli@empresa.com")
    con_redes.execute("INSERT INTO redes.historial (usuario_id, entidad, entidad_id, accion) VALUES (%s, 'proyecto', 1, 'crear')", (eli["id"],))      # something she did
    secreto = mfa.iniciar_enrolamiento(con_redes, eli)["secreto"].replace(" ", "")
    mfa.confirmar_enrolamiento(con_redes, eli, pyotp.TOTP(secreto).now())
    auth.entrar(con_redes, "eli", CLAVE)
    _desactivar(con_redes, eli["id"])
    r = _eliminar(root, eli["id"])
    assert r == {"ok": True, "eliminado": eli["id"], "conserva_registros": True}
    assert "eli" not in {u["usuario"] for u in _redes(root, "usuarios").json()["usuarios"]}                  # it is not in the list any more
    fila = con_redes.execute("SELECT * FROM redes.usuarios WHERE id = %s", (eli["id"],)).fetchone()
    assert fila["nombre"] == "Eli Rivas" and fila["eliminado_en"] is not None                                # the history still says who she was
    assert fila["usuario"] is None and fila["password_hash"] is None and fila["correo"] is None            # but nothing to sign in or to identify her
    assert not mfa.esta_activo(con_redes, eli["id"]) and con_redes.execute("SELECT count(*) AS n FROM redes.sesiones WHERE usuario_id = %s", (eli["id"],)).fetchone()["n"] == 0
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con_redes, "eli", CLAVE)
    nuevo = auth.crear_o_actualizar(con_redes, usuario="eli", password=CLAVE, nombre="Elisa Otra", rol="lector")      # the user name is free again, for another person
    assert nuevo["id"] != eli["id"]
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "usuario_eliminado"][0]
    assert evento["detalle"]["conserva_registros"] is True
    assert _eliminar(root, eli["id"])["ok"] is True                                                           # doing it twice is harmless


def test_nobody_deletes_themselves_and_only_the_super_administrator_deletes_administrators(web, con_redes, monkeypatch):
    root = _admin_dentro(web, con_redes, monkeypatch)
    adm = _admin_dentro(web, con_redes, monkeypatch, "adm", "administrador")
    otro = auth.crear_o_actualizar(con_redes, usuario="otro", password=CLAVE, nombre="Otro", rol="administrador")
    _desactivar(con_redes, otro["id"])
    assert "super administrador" in _eliminar(adm, otro["id"])["error"]                         # an administrator cannot delete an administrator
    yo = con_redes.execute("SELECT id FROM redes.usuarios WHERE usuario = 'root'").fetchone()["id"]
    assert "sí mismo" in _eliminar(root, yo)["error"]
    assert _eliminar(root, otro["id"])["ok"] is True                                            # the super administrator does
    ed = _admin_dentro(web, con_redes, monkeypatch, "ed", "editor")
    simple = auth.crear_o_actualizar(con_redes, usuario="simple", password=CLAVE, nombre="Simple", rol="lector")
    _desactivar(con_redes, simple["id"])
    assert _eliminar(ed, simple["id"])["ok"] is False                                           # an editor cannot


# --------------------------------------------------------------------------- el técnico de campo entra con usuario y contraseña
def test_a_field_technician_created_in_the_users_screen_signs_in_and_lands_in_the_field_app(web, con_redes, monkeypatch):
    root = _admin_dentro(web, con_redes, monkeypatch)
    r = _redes(root, "guardar_usuario", {"datos": {"nombre": "Pedro Técnico", "rol": "tecnico", "usuario": "pedro", "password": "Temporal-clave-7"}}).json()
    assert r["ok"] is True, r
    pedro = TestClient(main.app, follow_redirects=False)
    assert pedro.post("/auth/login", json={"usuario": "pedro", "password": "Temporal-clave-7"}).json()["estado"] == "completa"      # MFA is not mandatory for him
    assert pedro.post("/api/cambiar_password_falso", json={"args": []}).status_code in (403, 404)
    # the first thing is to choose his own password (as for everyone created by an administrator): then he goes where his role goes
    assert pedro.post("/auth/cambiar_password", json={"actual": "Temporal-clave-7", "nueva": "Mi-clave-nueva-8"}).status_code == 200
    casa = pedro.get("/", headers=HTML)
    assert casa.status_code == 303 and casa.headers["location"] == "/campo/"                  # not the map: his own section
    assert pedro.post("/api/estado", json={"args": []}).status_code == 403                    # and the viewer's API is not for him
    assert pedro.get("/visor/campo/config").status_code == 200                                # the field app works with the session, no key
    assert pedro.post("/visor/campo/jornadas", json={"accion": "abrir"}).status_code == 200
    assert pedro.get("/visor/planificacion/mia").status_code in (200, 403)                    # the crew app answers (403 only if he is in no crew yet: not 401)


def test_the_viewer_page_is_still_the_home_of_the_other_roles(web, con_redes, monkeypatch):
    c = _admin_dentro(web, con_redes, monkeypatch, "ana", "editor")
    assert c.get("/", headers=HTML).status_code == 200
    assert TestClient(main.app, follow_redirects=False).get("/visor/campo/config").status_code in (401, 404)         # no session and no key: closed


def test_the_entry_screens_ask_for_their_shared_files_with_a_version_so_an_old_cached_copy_is_not_mixed_in(web, con_redes):
    """estilo.css keeps its name and is cached an hour: after an update, a browser with the old copy would mix it with the new page."""
    anonimo = TestClient(main.app, follow_redirects=False)
    for pagina in ("/login", "/olvido", "/mfa"):
        cuerpo = anonimo.get(pagina).text
        for archivo in ("/auth/tema.css?v=", "/auth/estilo.css?v=", "/auth/entrada.js?v="):
            assert archivo in cuerpo, (pagina, archivo)
    r = anonimo.get("/auth/estilo.css?v=2")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")         # still public with the version on it
