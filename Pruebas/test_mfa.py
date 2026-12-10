"""MFA (fase 4b), parte 1: el módulo `mfa` solo (secreto cifrado, TOTP, códigos de recuperación, límite). Base desechable (redes_base).
El login en dos pasos, las rutas y las pantallas se prueban en test_mfa_login.py."""
import re

import pyotp
import pytest
from cryptography.fernet import Fernet

import main  # noqa: F401  (before the fixtures: it reads the environment on import)
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas import auth, mfa
from visor_rutas.redes.db import DatosInvalidos, SinPermiso

CLAVE = "Clave-segura-1"
FORMATO = re.compile(r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")


@pytest.fixture(autouse=True)
def _entorno(monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "1")
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("MFA_OBLIGATORIO_ROLES", raising=False)
    mfa.limite.reiniciar()


def _usuario(con, usuario="ana", rol="lector"):
    return auth.crear_o_actualizar(con, usuario=usuario, password=CLAVE, nombre="Ana Pérez", rol=rol)


def _activar(con, usuario):
    """Enrols the user; returns (TOTP object, recovery codes)."""
    datos = mfa.iniciar_enrolamiento(con, usuario)
    secreto = datos["secreto"].replace(" ", "")
    totp = pyotp.TOTP(secreto)
    return totp, mfa.confirmar_enrolamiento(con, usuario, totp.now())


# --------------------------------------------------------------------------- configuración
def test_with_mfa_on_a_missing_or_wrong_key_stops_the_app(monkeypatch):
    monkeypatch.delenv("MFA_ENCRYPTION_KEY")
    with pytest.raises(mfa.ConfiguracionMfa, match="MFA_ENCRYPTION_KEY"):
        mfa.validar_configuracion()
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", "no-es-una-clave")
    with pytest.raises(mfa.ConfiguracionMfa, match="no es una clave Fernet"):
        mfa.validar_configuracion()


def test_with_mfa_off_the_key_is_not_needed(monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")
    monkeypatch.delenv("MFA_ENCRYPTION_KEY")
    mfa.validar_configuracion()
    assert not mfa.habilitado() and not mfa.es_obligatorio("administrador")


def test_the_mandatory_roles_have_a_default_and_accept_the_alias(monkeypatch):
    assert mfa.roles_obligados() == {"super_administrador", "administrador", "editor"}
    monkeypatch.setenv("MFA_OBLIGATORIO_ROLES", "administrador, Verificador")
    assert mfa.roles_obligados() == {"administrador", "editor"}
    monkeypatch.setenv("MFA_OBLIGATORIO_ROLES", "")
    assert not mfa.es_obligatorio("administrador")


# --------------------------------------------------------------------------- activar
def test_enrolment_gives_the_qr_the_grouped_secret_and_stores_it_encrypted(con_redes):
    ana = _usuario(con_redes)
    datos = mfa.iniciar_enrolamiento(con_redes, ana)
    secreto = datos["secreto"].replace(" ", "")
    assert re.fullmatch(r"([A-Z2-7]{4} ){7}[A-Z2-7]{4}", datos["secreto"])
    assert datos["uri"].startswith("otpauth://totp/") and "issuer=FiberBudget+IDEAY" in datos["uri"].replace("%20", "+") and "ana" in datos["uri"]
    assert datos["qr"].startswith("data:image/svg+xml")
    guardado = con_redes.execute("SELECT * FROM redes.usuarios_mfa WHERE usuario_id = %s", (ana["id"],)).fetchone()
    assert secreto not in guardado["secreto_cifrado"] and not guardado["mfa_activo"]       # not in clear, and not active until confirmed
    assert mfa.iniciar_enrolamiento(con_redes, ana)["secreto"] == datos["secreto"]          # the QR already scanned keeps working


def test_a_wrong_code_does_not_activate_and_a_right_one_does_with_ten_recovery_codes(con_redes):
    ana = _usuario(con_redes)
    mfa.iniciar_enrolamiento(con_redes, ana)
    with pytest.raises(mfa.CodigoIncorrecto):
        mfa.confirmar_enrolamiento(con_redes, ana, "000000")
    assert not mfa.esta_activo(con_redes, ana["id"])
    totp, codigos = _activar(con_redes, ana)
    assert mfa.esta_activo(con_redes, ana["id"])
    assert len(codigos) == 10 and len(set(codigos)) == 10 and all(FORMATO.match(c) for c in codigos)
    filas = con_redes.execute("SELECT codigo_hash FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s", (ana["id"],)).fetchall()
    assert len(filas) == 10 and all(f["codigo_hash"].startswith("$argon2") for f in filas) and not any(c in f["codigo_hash"] for f in filas for c in codigos)
    assert mfa.codigos_restantes(con_redes, ana["id"]) == 10
    with pytest.raises(SinPermiso):                                                          # already active
        mfa.iniciar_enrolamiento(con_redes, ana)


def test_confirming_without_scanning_first_is_refused(con_redes):
    with pytest.raises(DatosInvalidos):
        mfa.confirmar_enrolamiento(con_redes, _usuario(con_redes), "123456")


def test_with_mfa_off_nobody_can_start_the_enrolment(con_redes, monkeypatch):
    ana = _usuario(con_redes)
    monkeypatch.setenv("MFA_HABILITADO", "0")
    with pytest.raises(SinPermiso):
        mfa.iniciar_enrolamiento(con_redes, ana)


# --------------------------------------------------------------------------- códigos TOTP
def test_a_totp_code_works_once_and_older_or_same_intervals_are_refused(con_redes):
    ana = _usuario(con_redes)
    totp, _ = _activar(con_redes, ana)                                                       # the confirmation consumed the current interval
    ahora = __import__("time").time()
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.now()) is None                    # the same code (same interval) again: refused
    siguiente = totp.at(ahora + 30)
    assert mfa.verificar_codigo(con_redes, ana["id"], siguiente, ahora=ahora + 30) == "totp"
    assert mfa.verificar_codigo(con_redes, ana["id"], siguiente, ahora=ahora + 30) is None   # and not twice
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.at(ahora), ahora=ahora + 30) is None   # an older interval than the last one used


def test_the_window_is_one_interval_either_side(con_redes):
    ana = _usuario(con_redes)
    totp, _ = _activar(con_redes, ana)
    base = __import__("time").time() + 600                                                   # far from the interval used to confirm
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.at(base - 30), ahora=base) == "totp"      # one interval late
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.at(base + 60), ahora=base) is None        # two intervals ahead: out
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.at(base + 30), ahora=base) == "totp"      # one interval ahead


@pytest.mark.parametrize("malo", ["", None, "12345", "1234567", "abcdef", "12 34", "000000"])
def test_malformed_or_wrong_codes_are_refused(con_redes, malo):
    ana = _usuario(con_redes)
    _activar(con_redes, ana)
    assert mfa.verificar_codigo(con_redes, ana["id"], malo, permitir_recuperacion=True) is None


def test_a_code_with_spaces_is_accepted_as_the_authenticator_shows_it(con_redes):
    ana = _usuario(con_redes)
    totp, _ = _activar(con_redes, ana)
    ahora = __import__("time").time() + 30
    c = totp.at(ahora)
    assert mfa.verificar_codigo(con_redes, ana["id"], f"{c[:3]} {c[3:]}", ahora=ahora) == "totp"


def test_a_user_without_active_mfa_never_verifies(con_redes):
    ana = _usuario(con_redes)
    mfa.iniciar_enrolamiento(con_redes, ana)                                                 # started, not confirmed
    assert mfa.verificar_codigo(con_redes, ana["id"], "123456") is None


# --------------------------------------------------------------------------- recuperación
def test_a_recovery_code_works_only_once_and_the_count_goes_down(con_redes):
    ana = _usuario(con_redes)
    _, codigos = _activar(con_redes, ana)
    assert mfa.verificar_codigo(con_redes, ana["id"], codigos[0].lower(), permitir_recuperacion=True) == "recuperacion"      # case does not matter
    assert mfa.codigos_restantes(con_redes, ana["id"]) == 9
    assert mfa.verificar_codigo(con_redes, ana["id"], codigos[0], permitir_recuperacion=True) is None                        # not again
    assert mfa.verificar_codigo(con_redes, ana["id"], codigos[1].replace("-", ""), permitir_recuperacion=True) == "recuperacion"   # the dash is optional
    assert mfa.verificar_codigo(con_redes, ana["id"], codigos[2]) is None                                                    # recovery not allowed there


def test_regenerating_asks_for_a_totp_code_and_kills_the_old_ones(con_redes):
    ana = _usuario(con_redes)
    totp, viejos = _activar(con_redes, ana)
    with pytest.raises(mfa.CodigoIncorrecto):
        mfa.regenerar_codigos(con_redes, ana, "000000")
    with pytest.raises(mfa.CodigoIncorrecto):
        mfa.regenerar_codigos(con_redes, ana, viejos[0])                                     # a recovery code is not enough
    nuevos = mfa.regenerar_codigos(con_redes, ana, totp.at(__import__("time").time() + 30))
    assert len(nuevos) == 10 and not set(nuevos) & set(viejos) and mfa.codigos_restantes(con_redes, ana["id"]) == 10
    assert mfa.verificar_codigo(con_redes, ana["id"], viejos[3], permitir_recuperacion=True) is None


# --------------------------------------------------------------------------- desactivar y resetear
def test_a_mandatory_role_cannot_turn_mfa_off(con_redes):
    admin = _usuario(con_redes, "root", rol="administrador")
    totp, _ = _activar(con_redes, admin)
    with pytest.raises(SinPermiso):
        mfa.desactivar(con_redes, admin, CLAVE, totp.at(__import__("time").time() + 30))
    assert mfa.esta_activo(con_redes, admin["id"])


def test_an_optional_role_turns_it_off_with_password_and_code(con_redes):
    ana = _usuario(con_redes)
    totp, _ = _activar(con_redes, ana)
    with pytest.raises(DatosInvalidos):
        mfa.desactivar(con_redes, ana, "otra-Clave-9", totp.at(__import__("time").time() + 30))
    with pytest.raises(mfa.CodigoIncorrecto):
        mfa.desactivar(con_redes, ana, CLAVE, "000000")
    assert mfa.esta_activo(con_redes, ana["id"])
    mfa.desactivar(con_redes, ana, CLAVE, totp.at(__import__("time").time() + 30))
    assert not mfa.esta_activo(con_redes, ana["id"]) and mfa.codigos_restantes(con_redes, ana["id"]) == 0


def test_the_reset_deletes_everything_closes_sessions_and_is_audited_with_its_origin(con_redes):
    ana = _usuario(con_redes)
    root = _usuario(con_redes, "root", rol="super_administrador")
    _activar(con_redes, ana)
    auth.entrar(con_redes, "ana", CLAVE)
    assert mfa.resetear(con_redes, ana["id"], actor=root, origen="web", ip="10.0.0.9") is True
    assert not mfa.esta_activo(con_redes, ana["id"]) and mfa.codigos_restantes(con_redes, ana["id"]) == 0
    assert con_redes.execute("SELECT count(*) AS n FROM redes.sesiones WHERE usuario_id = %s", (ana["id"],)).fetchone()["n"] == 0
    fila = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_reseteado"][0]
    assert fila["usuario"] == "root" and fila["detalle"]["usuario"] == "ana" and fila["detalle"]["origen"] == "web"
    assert mfa.resetear(con_redes, ana["id"], origen="cli") is False                         # nothing left to delete
    with pytest.raises(DatosInvalidos):
        mfa.resetear(con_redes, 999999)


def test_the_status_shown_to_the_administrator(con_redes, monkeypatch):
    ana, root, eli = _usuario(con_redes), _usuario(con_redes, "root", "administrador"), _usuario(con_redes, "eli", "administrador")
    _activar(con_redes, eli)
    filas = [con_redes.execute("SELECT * FROM redes.usuarios WHERE id = %s", (u["id"],)).fetchone() for u in (ana, root, eli)]
    assert mfa.estados_de(con_redes, filas) == {ana["id"]: "no aplica", root["id"]: "pendiente", eli["id"]: "activo"}
    assert mfa.estado_de(con_redes, filas[1]) == "pendiente"
    monkeypatch.setenv("MFA_HABILITADO", "0")
    assert set(mfa.estados_de(con_redes, filas).values()) == {"apagado"}


def test_nothing_secret_reaches_the_audit_table(con_redes):
    ana = _usuario(con_redes)
    totp, codigos = _activar(con_redes, ana)
    with pytest.raises(mfa.CodigoIncorrecto):
        mfa.exigir_codigo(con_redes, ana, "000000", "prueba")
    texto = str([dict(f) for f in auth.auditoria_reciente(con_redes)])
    secreto = con_redes.execute("SELECT secreto_cifrado FROM redes.usuarios_mfa").fetchone()["secreto_cifrado"]
    assert "mfa_activado" in texto and "mfa_codigo_incorrecto" in texto
    assert not any(c in texto for c in codigos) and totp.secret not in texto and secreto not in texto


def test_if_the_key_changes_it_is_not_a_wrong_code_it_is_reported_and_audited(con_redes, monkeypatch, caplog):
    ana = _usuario(con_redes)
    totp, _ = _activar(con_redes, ana)
    secreto = totp.secret
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    assert mfa.verificar_codigo(con_redes, ana["id"], totp.now()) == "ilegible"             # not None: it is not «incorrect code»
    with caplog.at_level("WARNING", logger="mfa"), pytest.raises(mfa.SecretoIlegible) as exc:
        mfa.exigir_codigo(con_redes, ana, totp.now(), "desactivar", "10.0.0.7")
    assert str(exc.value) == "Tu MFA debe configurarse de nuevo. Contacta al administrador."
    assert f"id={ana['id']}" in caplog.text and secreto not in caplog.text                  # who and why, never the secret
    evento = [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_secreto_ilegible"][0]
    assert evento["usuario"] == "ana" and secreto not in str(evento["detalle"])
    assert not [f for f in auth.auditoria_reciente(con_redes) if f["accion"] == "mfa_codigo_incorrecto" and f["detalle"].get("contexto") == "desactivar"]
    fila = con_redes.execute("SELECT * FROM redes.usuarios WHERE id = %s", (ana["id"],)).fetchone()
    assert mfa.estado_de(con_redes, fila) == "requiere reenrolar" and mfa.estados_de(con_redes, [fila]) == {ana["id"]: "requiere reenrolar"}
    mfa.resetear(con_redes, ana["id"], origen="web")                                          # the administrator's button solves it
    assert mfa.estado_de(con_redes, fila) == "no aplica"


# --------------------------------------------------------------------------- límite de peticiones
def test_the_rate_limit_stops_too_many_calls_and_forgets_after_the_window():
    lim = mfa.Limite()
    for _ in range(10):
        lim.registrar("u:1", 10, 60, ahora=100.0)
    with pytest.raises(mfa.DemasiadasPeticiones):
        lim.registrar("u:1", 10, 60, ahora=101.0)
    lim.registrar("u:2", 10, 60, ahora=101.0)                                                # another key is not affected
    lim.registrar("u:1", 10, 60, ahora=161.0)                                                # a minute later it works again


def test_limitar_applies_per_user_and_per_ip():
    for _ in range(mfa.MAX_POR_USUARIO):
        mfa.limitar(7, "10.0.0.1", "verificar")
    with pytest.raises(mfa.DemasiadasPeticiones):
        mfa.limitar(7, "10.0.0.2", "verificar")                                              # same user from another IP: still limited
    mfa.limitar(8, "10.0.0.2", "verificar")


def test_the_clock_tolerance_is_one_interval_and_can_be_widened_with_mfa_ventana(monkeypatch):
    import pyotp
    secreto = pyotp.random_base32()
    ahora = 1_800_000_000.0
    codigo_de_hace_un_minuto = pyotp.TOTP(secreto).at(ahora - 60)
    monkeypatch.delenv("MFA_VENTANA", raising=False)
    assert mfa.ventana() == 1 and mfa._paso_valido(secreto, codigo_de_hace_un_minuto, None, ahora) is None        # a minute behind: refused
    monkeypatch.setenv("MFA_VENTANA", "2")
    assert mfa.ventana() == 2 and mfa._paso_valido(secreto, codigo_de_hace_un_minuto, None, ahora) is not None     # ±60 s: accepted
    monkeypatch.setenv("MFA_VENTANA", "99")
    assert mfa.ventana() == 4
    monkeypatch.setenv("MFA_VENTANA", "x")
    assert mfa.ventana() == 1
