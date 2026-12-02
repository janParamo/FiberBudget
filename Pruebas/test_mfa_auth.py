"""MFA (fase 4b), parte 2: el login en dos pasos en `auth` (sesiones pendientes, token nuevo, 5 intentos de código). Base desechable (redes_base)."""
import time

import pyotp
import pytest
from cryptography.fernet import Fernet

import main  # noqa: F401  (before the fixtures: it reads the environment on import)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas import auth, mfa
from visor_rutas.redes.db import DatosInvalidos

CLAVE = "Clave-segura-1"


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "1")
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("MFA_OBLIGATORIO_ROLES", raising=False)
    mfa.limite.reiniciar()


def _usuario(con, usuario="ana", rol="lector"):
    return auth.crear_o_actualizar(con, usuario=usuario, password=CLAVE, nombre="Ana Pérez", rol=rol)


def _con_mfa(con, usuario="ana", rol="lector"):
    fila = _usuario(con, usuario, rol)
    totp = pyotp.TOTP(mfa.iniciar_enrolamiento(con, fila)["secreto"].replace(" ", ""))
    codigos = mfa.confirmar_enrolamiento(con, fila, totp.now())
    return fila, totp, codigos


def _codigo_nuevo(totp, paso=1):
    """A valid code for an interval later than the one the confirmation used (each code works once)."""
    return totp.at(time.time() + 30 * paso)


def _fila_sesion(con, token):
    return con.execute("SELECT * FROM redes.sesiones WHERE token_hash = %s", (auth._huella(token),)).fetchone()


# --------------------------------------------------------------------------- paso 1
def test_without_mfa_and_an_optional_role_the_login_is_complete_as_before(con_redes):
    _usuario(con_redes)
    token, fila = auth.entrar(con_redes, "ana", CLAVE)
    assert fila["estado_sesion"] == "completa" and auth.usuario_de_sesion(con_redes, token)["usuario"] == "ana"


@pytest.mark.parametrize("rol", ["administrador", "super_administrador", "editor"])
def test_a_mandatory_role_without_mfa_gets_a_pending_enrolment_session(con_redes, rol):
    _usuario(con_redes, "root", rol)
    token, fila = auth.entrar(con_redes, "root", CLAVE)
    assert fila["estado_sesion"] == "pendiente_enrolamiento"
    assert auth.usuario_de_sesion(con_redes, token) is None                                 # it opens nothing but the activation screen
    assert auth.sesion_para_mfa(con_redes, token)[1] == "pendiente_enrolamiento"
    minutos = (_fila_sesion(con_redes, token)["expira_en"] - _fila_sesion(con_redes, token)["creado_en"]).total_seconds() / 60
    assert 4.9 < minutos < 5.1


def test_with_mfa_active_the_login_waits_for_the_code_and_does_not_reset_the_failures(con_redes):
    _con_mfa(con_redes)
    con_redes.execute("UPDATE redes.usuarios SET intentos_fallidos = 3, ultimo_acceso = NULL WHERE usuario = 'ana'")
    token, fila = auth.entrar(con_redes, "ana", CLAVE)
    assert fila["estado_sesion"] == "pendiente_mfa" and auth.usuario_de_sesion(con_redes, token) is None
    ana = con_redes.execute("SELECT * FROM redes.usuarios WHERE usuario = 'ana'").fetchone()
    assert ana["intentos_fallidos"] == 3 and ana["ultimo_acceso"] is None                    # the password alone proves nothing yet
    assert "entrada_paso_1" in [f["accion"] for f in auth.auditoria_reciente(con_redes)]


def test_with_mfa_switched_off_even_an_administrator_gets_a_full_session(con_redes, monkeypatch):
    _usuario(con_redes, "root", "administrador")
    monkeypatch.setenv("MFA_HABILITADO", "0")
    assert auth.entrar(con_redes, "root", CLAVE)[1]["estado_sesion"] == "completa"


# --------------------------------------------------------------------------- paso 2
def test_the_right_code_opens_a_full_session_with_a_new_token_and_kills_the_pending_one(con_redes):
    _, totp, _ = _con_mfa(con_redes)
    pendiente, _ = auth.entrar(con_redes, "ana", CLAVE)
    nuevo, fila, info = auth.verificar_segundo_paso(con_redes, pendiente, _codigo_nuevo(totp), ip="10.0.0.5")
    assert nuevo != pendiente and info == {"metodo": "totp", "restantes": 10}
    assert _fila_sesion(con_redes, pendiente) is None and _fila_sesion(con_redes, nuevo)["estado"] == "completa"     # another row, not the same one changed
    assert auth.usuario_de_sesion(con_redes, nuevo)["id"] == fila["id"] and auth.usuario_de_sesion(con_redes, pendiente) is None
    horas = (_fila_sesion(con_redes, nuevo)["expira_en"] - _fila_sesion(con_redes, nuevo)["creado_en"]).total_seconds() / 3600
    assert 7.9 < horas < 8.1
    assert fila["ultimo_acceso"] is not None and fila["intentos_fallidos"] == 0
    assert [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "entrada"][0]["detalle"] == {"mfa": "totp"}
    with pytest.raises(auth.EntradaReiniciar):                                               # the pending token cannot be used again
        auth.verificar_segundo_paso(con_redes, pendiente, _codigo_nuevo(totp, 2))


def test_the_same_code_twice_is_refused_in_the_login(con_redes):
    _, totp, _ = _con_mfa(con_redes)
    codigo = _codigo_nuevo(totp)
    auth.verificar_segundo_paso(con_redes, auth.entrar(con_redes, "ana", CLAVE)[0], codigo)
    with pytest.raises(mfa.CodigoIncorrecto):
        auth.verificar_segundo_paso(con_redes, auth.entrar(con_redes, "ana", CLAVE)[0], codigo)


def test_a_wrong_code_is_refused_and_says_how_many_attempts_are_left(con_redes):
    _con_mfa(con_redes)
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    with pytest.raises(mfa.CodigoIncorrecto, match="Le quedan 4"):
        auth.verificar_segundo_paso(con_redes, token, "000000")
    assert auth.sesion_para_mfa(con_redes, token)[1] == "pendiente_mfa"


def test_five_wrong_codes_close_the_session_and_count_as_one_failed_attempt(con_redes):
    _, totp, _ = _con_mfa(con_redes)
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    for _ in range(4):
        with pytest.raises(mfa.CodigoIncorrecto):
            auth.verificar_segundo_paso(con_redes, token, "000000")
    with pytest.raises(auth.EntradaReiniciar):
        auth.verificar_segundo_paso(con_redes, token, "000000")
    assert _fila_sesion(con_redes, token) is None
    assert con_redes.execute("SELECT intentos_fallidos FROM redes.usuarios WHERE usuario = 'ana'").fetchone()["intentos_fallidos"] == 1
    with pytest.raises(auth.EntradaReiniciar):                                               # not even the right code works on the dead session
        auth.verificar_segundo_paso(con_redes, token, _codigo_nuevo(totp))
    assert "mfa_intentos_agotados" in [f["accion"] for f in auth.auditoria_reciente(con_redes)]


def test_the_failed_codes_add_up_to_the_lock_of_the_user(con_redes):
    _con_mfa(con_redes)
    for _ in range(auth.MAX_INTENTOS):                                                       # five sessions burnt with five wrong codes each
        token, _ = auth.entrar(con_redes, "ana", CLAVE)
        for _ in range(auth.MAX_INTENTOS_CODIGO):
            with pytest.raises((mfa.CodigoIncorrecto, auth.EntradaReiniciar)):
                auth.verificar_segundo_paso(con_redes, token, "000000")
    with pytest.raises(auth.EntradaRechazada, match="Demasiados intentos"):
        auth.entrar(con_redes, "ana", CLAVE)


def test_an_expired_pending_session_does_not_work_and_is_cleaned_with_the_expired_ones(con_redes):
    _, totp, _ = _con_mfa(con_redes)
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    con_redes.execute("UPDATE redes.sesiones SET expira_en = now() - interval '1 second' WHERE token_hash = %s", (auth._huella(token),))
    assert auth.sesion_para_mfa(con_redes, token) is None
    with pytest.raises(auth.EntradaReiniciar):
        auth.verificar_segundo_paso(con_redes, token, _codigo_nuevo(totp))
    auth.entrar(con_redes, "ana", CLAVE)                                                     # any new login cleans the expired ones
    assert _fila_sesion(con_redes, token) is None


def test_a_recovery_code_does_not_open_the_second_step_of_the_login(con_redes):
    """The recovery codes are for forgetting the PASSWORD; the second step of the login only takes the code of the application."""
    _, _, codigos = _con_mfa(con_redes)
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    with pytest.raises(mfa.CodigoIncorrecto):
        auth.verificar_segundo_paso(con_redes, token, codigos[0])
    assert mfa.codigos_restantes(con_redes, con_redes.execute("SELECT id FROM redes.usuarios WHERE usuario = 'ana'").fetchone()["id"]) == 10      # and it was not spent


# --------------------------------------------------------------------------- «olvidé mi contraseña»: usuario + código de recuperación
NUEVA = "Otra-clave-Nueva-77"


def test_a_recovery_code_resets_the_forgotten_password_once_and_ends_every_session(con_redes):
    fila, totp, codigos = _con_mfa(con_redes)
    sesion, _ = auth.entrar(con_redes, "ana", CLAVE)                                          # a pending session that must die with the reset
    assert auth.recuperar_password(con_redes, "ANA", codigos[0]) == {"restantes": 10}          # only checks: it is not spent
    assert auth.recuperar_password(con_redes, "ana", codigos[0].lower().replace("-", ""), NUEVA) == {"restantes": 9}      # case and dash do not matter; now it is spent
    with pytest.raises(auth.EntradaRechazada, match="incorrectos"):
        auth.recuperar_password(con_redes, "ana", codigos[0], "Tercera-clave-88")              # the same code again: no
    assert auth.sesion_para_mfa(con_redes, sesion) is None                                     # every session ended
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con_redes, "ana", CLAVE)                                                   # the old password is gone
    token, nueva = auth.entrar(con_redes, "ana", NUEVA)                                        # the new one works, but MFA still asks for the code of the application
    assert nueva["estado_sesion"] == "pendiente_mfa" and auth.usuario_de_sesion(con_redes, token) is None
    acciones = [f["accion"] for f in auth.auditoria_reciente(con_redes)]
    assert "password_recuperada" in acciones and all(NUEVA not in str(f["detalle"]) and codigos[0] not in str(f["detalle"]) for f in auth.auditoria_reciente(con_redes))
    assert con_redes.execute("SELECT cambiar_password FROM redes.usuarios WHERE usuario = 'ana'").fetchone()["cambiar_password"] is False


def test_a_weak_new_password_is_told_before_the_code_is_spent(con_redes):
    fila, _, codigos = _con_mfa(con_redes)
    with pytest.raises(DatosInvalidos) as exc:
        auth.recuperar_password(con_redes, "ana", codigos[0], "corta1")
    assert "password" in exc.value.errores and mfa.codigos_restantes(con_redes, fila["id"]) == 10
    assert auth.recuperar_password(con_redes, "ana", codigos[0], NUEVA)["restantes"] == 9


def test_the_recovery_gives_the_same_answer_for_an_unknown_user_a_user_without_mfa_and_a_wrong_code(con_redes):
    _con_mfa(con_redes)
    _usuario(con_redes, "sin", "lector")                                                       # no MFA: no recovery codes
    for usuario, codigo in (("nadie", "ABCD-2345"), ("sin", "ABCD-2345"), ("ana", "ABCD-2345"), ("ana", ""), ("", "ABCD-2345"), ("ana", None)):
        with pytest.raises(auth.EntradaRechazada) as exc:
            auth.recuperar_password(con_redes, usuario, codigo, NUEVA)
        assert str(exc.value) == auth.ERROR_RECUPERACION, (usuario, codigo)


def test_wrong_recovery_codes_count_towards_the_lock_of_the_user(con_redes):
    _con_mfa(con_redes)
    for _ in range(auth.MAX_INTENTOS):
        with pytest.raises(auth.EntradaRechazada):
            auth.recuperar_password(con_redes, "ana", "ZZZZ-9999")
    with pytest.raises(auth.EntradaRechazada, match="Demasiados intentos"):
        auth.recuperar_password(con_redes, "ana", "ZZZZ-9999")
    with pytest.raises(auth.EntradaRechazada, match="Demasiados intentos"):
        auth.entrar(con_redes, "ana", CLAVE)                                                   # the same lock as with a wrong password


def test_with_mfa_switched_off_the_recovery_is_not_offered(con_redes, monkeypatch):
    _, _, codigos = _con_mfa(con_redes)
    monkeypatch.setenv("MFA_HABILITADO", "0")
    with pytest.raises(auth.EntradaRechazada, match="administrador"):
        auth.recuperar_password(con_redes, "ana", codigos[0], NUEVA)


def test_an_unreadable_secret_says_so_instead_of_wrong_code(con_redes, monkeypatch):
    _, totp, _ = _con_mfa(con_redes)
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    token, _ = auth.entrar(con_redes, "ana", CLAVE)
    with pytest.raises(mfa.SecretoIlegible, match="debe configurarse de nuevo"):
        auth.verificar_segundo_paso(con_redes, token, _codigo_nuevo(totp))
    assert con_redes.execute("SELECT intentos_mfa FROM redes.sesiones WHERE token_hash = %s", (auth._huella(token),)).fetchone()["intentos_mfa"] == 0
    assert "mfa_secreto_ilegible" in [f["accion"] for f in auth.auditoria_reciente(con_redes)]


# --------------------------------------------------------------------------- enrolamiento desde la sesión pendiente
def test_the_enrolment_session_becomes_full_only_after_mfa_is_active(con_redes):
    _usuario(con_redes, "root", "administrador")
    pendiente, _ = auth.entrar(con_redes, "root", CLAVE)
    root = auth.sesion_para_mfa(con_redes, pendiente)[0]
    with pytest.raises(DatosInvalidos):
        auth.continuar_tras_enrolar(con_redes, pendiente)
    totp = pyotp.TOTP(mfa.iniciar_enrolamiento(con_redes, root)["secreto"].replace(" ", ""))
    mfa.confirmar_enrolamiento(con_redes, root, totp.now())
    nuevo, fila = auth.continuar_tras_enrolar(con_redes, pendiente)
    assert nuevo != pendiente and auth.usuario_de_sesion(con_redes, nuevo)["id"] == fila["id"] and auth.usuario_de_sesion(con_redes, pendiente) is None


def test_wrong_codes_while_enrolling_also_close_the_pending_session_at_five(con_redes):
    _usuario(con_redes, "root", "administrador")
    token, _ = auth.entrar(con_redes, "root", CLAVE)
    root = auth.sesion_para_mfa(con_redes, token)[0]
    for _ in range(4):
        with pytest.raises(mfa.CodigoIncorrecto):
            auth.fallo_de_codigo_pendiente(con_redes, token, root, None, "activacion")
    with pytest.raises(auth.EntradaReiniciar):
        auth.fallo_de_codigo_pendiente(con_redes, token, root, None, "activacion")
    assert auth.sesion_para_mfa(con_redes, token) is None


def test_a_password_change_still_closes_every_session_pending_ones_included(con_redes):
    fila, _, _ = _con_mfa(con_redes)
    pendiente, _ = auth.entrar(con_redes, "ana", CLAVE)
    auth.poner_password(con_redes, fila["id"], "Otra-clave-99")
    assert auth.sesion_para_mfa(con_redes, pendiente) is None


# --------------------------------------------------------------------------- arranque y línea de comandos
def test_at_startup_a_missing_key_stops_the_app_and_mfa_off_leaves_a_warning_and_an_audit_entry(con_redes, monkeypatch, caplog):
    llamar = lambda f: f(con_redes)                                                          # the service's con_conexion
    mfa.comprobar_al_arrancar(llamar)                                                        # on and with a key: nothing to say
    assert "mfa_apagado_al_arrancar" not in [f["accion"] for f in auth.auditoria_reciente(con_redes)]
    monkeypatch.delenv("MFA_ENCRYPTION_KEY")
    with pytest.raises(mfa.ConfiguracionMfa):
        mfa.comprobar_al_arrancar(llamar)
    monkeypatch.setenv("MFA_HABILITADO", "0")                                                # off: it starts without the key, but not in silence
    with caplog.at_level("WARNING", logger="mfa"):
        mfa.comprobar_al_arrancar(llamar)
    assert "MFA_HABILITADO=0" in caplog.text and "APAGADA" in caplog.text
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_apagado_al_arrancar"][0]
    assert evento["detalle"]["origen"] == "arranque"


def test_startup_does_not_fail_if_the_audit_cannot_be_written(monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")
    def sin_base(_f):
        raise RuntimeError("sin base")
    mfa.comprobar_al_arrancar(sin_base)


def test_reset_mfa_from_the_command_line_asks_confirmation_and_is_audited_as_cli(con_redes, monkeypatch, capsys):
    from visor_rutas import crear_admin
    from visor_rutas.redes import db
    monkeypatch.setattr(db, "conectar", lambda *a, **k: con_redes)
    fila, _, _ = _con_mfa(con_redes, "root", "administrador")
    monkeypatch.setattr("builtins.input", lambda _p="": "no")                                # wrong answer: nothing is deleted
    assert crear_admin.main(["--reset-mfa", "root"]) == 1 and mfa.esta_activo(con_redes, fila["id"])
    monkeypatch.setattr("builtins.input", lambda _p="": "ROOT")                              # the name, whatever the case
    assert crear_admin.main(["--reset-mfa", "root"]) == 0 and not mfa.esta_activo(con_redes, fila["id"])
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_reseteado"][0]
    assert evento["detalle"]["origen"] == "cli" and evento["detalle"]["usuario"] == "root" and evento["usuario"].startswith("cli:")
    assert crear_admin.main(["--reset-mfa", "nadie", "--yes"]) == 2                          # unknown user
    _con_mfa(con_redes, "eli", "editor")
    assert crear_admin.main(["--reset-mfa", "eli", "--yes"]) == 0                            # scripts skip the question
    monkeypatch.delenv("MFA_ENCRYPTION_KEY")                                                 # and it needs no key: it deletes, it does not decrypt
    assert crear_admin.main(["--reset-mfa", "eli", "--yes"]) == 0


def test_reset_mfa_without_a_terminal_refuses_instead_of_deleting(con_redes, monkeypatch):
    from visor_rutas import crear_admin
    from visor_rutas.redes import db
    monkeypatch.setattr(db, "conectar", lambda *a, **k: con_redes)
    fila, _, _ = _con_mfa(con_redes, "root", "administrador")
    def sin_terminal(_p=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", sin_terminal)
    assert crear_admin.main(["--reset-mfa", "root"]) == 2 and mfa.esta_activo(con_redes, fila["id"])


def test_creating_a_user_still_needs_the_user_name(con_redes, monkeypatch):
    from visor_rutas import crear_admin
    with pytest.raises(SystemExit):
        crear_admin.main([])
