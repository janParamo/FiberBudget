"""Autenticación de dos factores (TOTP) de la versión web: secretos cifrados, códigos de 6 dígitos, códigos de recuperación y límite de peticiones.

Todo recibe la conexión (`con`) de redes, como `auth`; no abre conexiones. El orden del login (contraseña → código → sesión completa) y las sesiones
pendientes están en `auth.py`; las pantallas y rutas, en `web_auth.py`.

- El secreto TOTP se guarda cifrado con Fernet (MFA_ENCRYPTION_KEY, del .env: no va en la base, ni en sus respaldos, ni en el repositorio).
- Un código TOTP vale una sola vez: se guarda el número del intervalo de 30 s del último aceptado y solo se aceptan intervalos posteriores.
  Ventana de ±1 intervalo (reloj algo desfasado).
- Códigos de recuperación: 10 por persona, formato XXXX-XXXX, de un solo uso, solo se guarda su hash argon2.
- Comparaciones de códigos en tiempo constante (hmac.compare_digest). Ni el secreto, ni los códigos, ni la clave van al log ni a la auditoría.
- MFA_HABILITADO=0 apaga todo (emergencia); MFA_OBLIGATORIO_ROLES dice qué roles deben tenerlo.
"""
import hmac
import logging
import os
import secrets
import threading
import time
from collections import deque
from typing import Any

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken

from visor_rutas.auth import _hasher, registrar
from visor_rutas.redes.db import DatosInvalidos, SinPermiso

log = logging.getLogger("mfa")

EMISOR = "FiberBudget IDEAY"
INTERVALO_S = 30
VENTANA = 1                           # intervals before and after the current one that are still accepted (MFA_VENTANA in .env raises it: 2 = about ±60 s of clock drift)
DIGITOS = 6
CODIGOS_RECUPERACION = 10
ROLES_OBLIGADOS_POR_DEFECTO = "super_administrador,administrador,editor"
ALIAS_ROLES = {"verificador": "editor"}                 # the role «editor» is called «verificador» in the screens and in the docs
_ALFABETO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"          # without 0/O/1/I: the codes are copied by hand
_CODIGO_RECUPERACION = 8
MENSAJE_REENROLAR = "Tu MFA debe configurarse de nuevo. Contacta al administrador."
REENROLAR = "requiere reenrolar"              # status shown to the administrator


class ConfiguracionMfa(RuntimeError):
    """MFA is on but MFA_ENCRYPTION_KEY is missing or not valid: the app must not start."""


class CodigoIncorrecto(SinPermiso):
    """The code (TOTP or recovery) is not valid: the message is shown as it is."""


class SecretoIlegible(SinPermiso):
    """The stored secret cannot be decrypted (MFA_ENCRYPTION_KEY was changed or lost): the person must be reset by an administrator and enrol again."""

    def __init__(self) -> None:
        super().__init__(MENSAJE_REENROLAR)


class DemasiadasPeticiones(SinPermiso):
    """Rate limit of the MFA endpoints (HTTP 429)."""


# --------------------------------------------------------------------------- configuración (.env)
def habilitado() -> bool:
    """MFA_HABILITADO (1/0, default 1). Read on every call: the emergency switch and the tests change it."""
    return os.getenv("MFA_HABILITADO", "1").strip().lower() not in ("0", "false", "no", "off", "")


def ventana() -> int:
    """Intervals of 30 s accepted before and after the current one: MFA_VENTANA (0 to 4), default VENTANA. A temporary help while a server clock is out of sync."""
    try:
        return max(0, min(4, int(os.getenv("MFA_VENTANA", VENTANA))))
    except ValueError:
        return VENTANA


def roles_obligados() -> set[str]:
    crudo = os.getenv("MFA_OBLIGATORIO_ROLES")
    crudo = ROLES_OBLIGADOS_POR_DEFECTO if crudo is None else crudo
    roles = {r.strip().lower() for r in crudo.split(",") if r.strip()}
    return {ALIAS_ROLES.get(r, r) for r in roles}


def es_obligatorio(rol: str | None) -> bool:
    return habilitado() and (rol or "").strip().lower() in roles_obligados()


def _fernet() -> Fernet:
    clave = os.getenv("MFA_ENCRYPTION_KEY", "").strip()
    if not clave:
        raise ConfiguracionMfa("Falta MFA_ENCRYPTION_KEY en el .env (genérela con: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\")")
    try:
        return Fernet(clave.encode("ascii"))
    except (ValueError, TypeError, UnicodeEncodeError) as exc:
        raise ConfiguracionMfa("MFA_ENCRYPTION_KEY no es una clave Fernet válida (32 bytes en base64 url-safe, 44 caracteres)") from exc


def validar_configuracion() -> None:
    """Called when the app starts: with MFA on, a missing or wrong key stops it (and says so in the log). With MFA off it asks for nothing."""
    if not habilitado():
        return
    try:
        _fernet()
    except ConfiguracionMfa as exc:
        log.error("MFA is ON (MFA_HABILITADO=1) but the encryption key is not usable: %s", exc)
        raise


def comprobar_al_arrancar(con_conexion: Any) -> None:
    """Called once when the app starts (`con_conexion`: the function of the service that runs something with a connection).
    MFA on: the key must be usable or the app does not start (ConfiguracionMfa, already in the log). MFA off (MFA_HABILITADO=0): a clear warning in the log and
    an entry in redes.auditoria, so nobody leaves the emergency switch on without anyone noticing."""
    validar_configuracion()
    if habilitado():
        return
    log.warning("*** MFA_HABILITADO=0: la verificación en dos pasos está APAGADA; el login pide solo la contraseña. Es solo para emergencias: vuelva a MFA_HABILITADO=1 ***")
    try:
        con_conexion(lambda con: registrar(con, "mfa_apagado_al_arrancar", {"nombre": "servidor"}, {"origen": "arranque", "motivo": "MFA_HABILITADO=0"}))
    except Exception as exc:                                       # noqa: BLE001 - without the database the warning in the log is what is left
        log.warning("MFA is off and it could not be written to the audit table (%s)", type(exc).__name__)


def _cifrar(secreto: str) -> str:
    return _fernet().encrypt(secreto.encode("ascii")).decode("ascii")


def _descifrar(cifrado: str) -> str | None:
    """The secret, or None if it cannot be read (the key was changed or lost: the person must enrol again)."""
    try:
        return _fernet().decrypt(cifrado.encode("ascii")).decode("ascii")
    except (InvalidToken, ConfiguracionMfa):
        return None


# --------------------------------------------------------------------------- límite de peticiones (en memoria, por clave)
class Limite:
    """Sliding window: at most `maximo` calls per `ventana_s` seconds for each key (a user, an IP, a session)."""

    def __init__(self) -> None:
        self._llamadas: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def registrar(self, clave: str, maximo: int, ventana_s: int = 60, ahora: float | None = None) -> None:
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            cola = self._llamadas.setdefault(clave, deque())
            while cola and ahora - cola[0] >= ventana_s:
                cola.popleft()
            if len(cola) >= maximo:
                raise DemasiadasPeticiones(f"Demasiados intentos seguidos: espere {max(1, round(ventana_s - (ahora - cola[0])))} segundos")
            cola.append(ahora)
            if len(self._llamadas) > 5000:                                 # housekeeping: forget the keys with nothing recent
                for k in [k for k, c in self._llamadas.items() if not c or ahora - c[-1] >= ventana_s]:
                    del self._llamadas[k]

    def reiniciar(self) -> None:
        with self._lock:
            self._llamadas.clear()


limite = Limite()
MAX_POR_USUARIO = 10          # per minute: verify code, enrol, regenerate, disable
MAX_POR_IP = 30


def limitar(usuario_id: int | str | None, ip: str | None, accion: str) -> None:
    """429 (DemasiadasPeticiones) if this user or this IP sent too many MFA calls in the last minute."""
    limite.registrar(f"ip:{accion}:{ip or '?'}", MAX_POR_IP)
    if usuario_id is not None:
        limite.registrar(f"u:{accion}:{usuario_id}", MAX_POR_USUARIO)


# --------------------------------------------------------------------------- estado
def _fila(con: Any, usuario_id: int, bloquear: bool = False) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM redes.usuarios_mfa WHERE usuario_id = %s" + (" FOR UPDATE" if bloquear else ""), (usuario_id,)).fetchone()


def esta_activo(con: Any, usuario_id: int) -> bool:
    fila = _fila(con, usuario_id)
    return bool(fila and fila["mfa_activo"])


def codigos_restantes(con: Any, usuario_id: int) -> int:
    return int(con.execute("SELECT count(*) AS n FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s AND usado_en IS NULL", (usuario_id,)).fetchone()["n"])


def estado_de(con: Any, usuario: dict[str, Any]) -> str:
    """For the administration screen: «activo», «pendiente» (its role requires it and it is not active yet), «no aplica» (optional and not active),
    «requiere reenrolar» (active but its secret cannot be read: the key changed) or, with MFA off for the whole app, «apagado»."""
    return estados_de(con, [usuario])[usuario["id"]]


def estados_de(con: Any, usuarios: list[dict[str, Any]]) -> dict[int, str]:
    """`estado_de` for many users with one query (the users list)."""
    if not habilitado():
        return {u["id"]: "apagado" for u in usuarios}
    activos = {f["usuario_id"]: f["secreto_cifrado"] for f in con.execute("SELECT usuario_id, secreto_cifrado FROM redes.usuarios_mfa WHERE mfa_activo").fetchall()}

    def estado(u: dict[str, Any]) -> str:
        if u["id"] in activos:
            return "activo" if _descifrar(activos[u["id"]]) is not None else REENROLAR
        return "pendiente" if es_obligatorio(u.get("rol")) else "no aplica"
    return {u["id"]: estado(u) for u in usuarios}


# --------------------------------------------------------------------------- códigos TOTP
def _paso_actual(ahora: float | None = None) -> int:
    return int((time.time() if ahora is None else ahora) // INTERVALO_S)


def _normalizar_totp(codigo: Any) -> str | None:
    texto = "".join(str(codigo or "").split())
    return texto if len(texto) == DIGITOS and texto.isdigit() else None


def _paso_valido(secreto: str, codigo: str, ultimo: int | None, ahora: float | None = None) -> int | None:
    """The interval the code belongs to (±VENTANA), if it is the right code and that interval was not used yet; else None.
    Every candidate is compared (no early exit) so the time does not tell which one matched."""
    totp = pyotp.TOTP(secreto, digits=DIGITOS, interval=INTERVALO_S)
    actual = _paso_actual(ahora)
    encontrado: int | None = None
    for paso in range(actual - ventana(), actual + ventana() + 1):
        if hmac.compare_digest(totp.at(paso * INTERVALO_S), codigo) and (ultimo is None or paso > ultimo):
            encontrado = paso if encontrado is None else max(encontrado, paso)
    return encontrado


def _aceptar_totp(con: Any, fila: dict[str, Any], codigo: Any, ahora: float | None = None) -> bool:
    """Checks a TOTP code against the stored secret and, if valid, records its interval. `fila` must have been read FOR UPDATE (two requests with the
    same code at the same time: only one gets in)."""
    limpio = _normalizar_totp(codigo)
    secreto = _descifrar(fila["secreto_cifrado"])
    if limpio is None or secreto is None:
        return False
    paso = _paso_valido(secreto, limpio, fila["ultimo_paso_totp_usado"], ahora)
    if paso is None:
        return False
    con.execute("UPDATE redes.usuarios_mfa SET ultimo_paso_totp_usado = %s WHERE usuario_id = %s", (paso, fila["usuario_id"]))
    return True


# --------------------------------------------------------------------------- códigos de recuperación
def _nuevo_codigo() -> str:
    letras = "".join(secrets.choice(_ALFABETO) for _ in range(_CODIGO_RECUPERACION))
    return f"{letras[:4]}-{letras[4:]}"


def _normalizar_recuperacion(codigo: Any) -> str | None:
    texto = "".join(str(codigo or "").split()).upper().replace("-", "")
    return f"{texto[:4]}-{texto[4:]}" if len(texto) == _CODIGO_RECUPERACION and all(c in _ALFABETO for c in texto) else None


def es_formato_recuperacion(texto: str) -> bool:
    """True if `texto` looks like a recovery code (XXXX-XXXX, the alphabet of the codes): the download of the codes only accepts those lines."""
    return _normalizar_recuperacion(texto) == texto


def _generar_codigos(con: Any, usuario_id: int) -> list[str]:
    """Replaces the person's recovery codes by 10 new ones; returns them in clear (the only time they exist as text)."""
    codigos = [_nuevo_codigo() for _ in range(CODIGOS_RECUPERACION)]
    con.execute("DELETE FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s", (usuario_id,))
    for codigo in codigos:
        con.execute("INSERT INTO redes.mfa_codigos_recuperacion (usuario_id, codigo_hash) VALUES (%s, %s)", (usuario_id, _hasher.hash(codigo)))
    return codigos


def _gastar_recuperacion(con: Any, usuario_id: int, codigo: str) -> bool:
    """Marks as used the person's recovery code that matches (each hash is checked: none is skipped, so the time is the same)."""
    acierto: int | None = None
    for fila in con.execute("SELECT id, codigo_hash FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s AND usado_en IS NULL ORDER BY id FOR UPDATE", (usuario_id,)).fetchall():
        try:
            if _hasher.verify(fila["codigo_hash"], codigo) and acierto is None:
                acierto = fila["id"]
        except Exception:                                                  # noqa: BLE001 - argon2 raises when it does not match
            continue
    if acierto is None:
        return False
    con.execute("UPDATE redes.mfa_codigos_recuperacion SET usado_en = now() WHERE id = %s", (acierto,))
    return True


def codigo_de_recuperacion_valido(con: Any, usuario_id: int, codigo: Any, *, gastar: bool) -> bool:
    """True if `codigo` is one of the person's unused recovery codes; with `gastar` it is also marked as used (it works once). Recovery codes are only for forgetting the
    PASSWORD (auth.recuperar_password): they do not open the second step of the login. Call it inside a transaction."""
    formato = _normalizar_recuperacion(codigo)
    if formato is None:
        return False
    for fila in con.execute("SELECT id, codigo_hash FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s AND usado_en IS NULL ORDER BY id FOR UPDATE", (usuario_id,)).fetchall():
        try:
            acierto = _hasher.verify(fila["codigo_hash"], formato)
        except Exception:                                                  # noqa: BLE001 - argon2 raises when it does not match
            continue
        if acierto:
            if gastar:
                con.execute("UPDATE redes.mfa_codigos_recuperacion SET usado_en = now() WHERE id = %s", (fila["id"],))
            return True
    return False


# --------------------------------------------------------------------------- verificar (segundo paso del login y confirmaciones del perfil)
def verificar_codigo(con: Any, usuario_id: int, codigo: Any, *, permitir_recuperacion: bool = False, ahora: float | None = None) -> str | None:
    """«totp» or «recuperacion» if the code is valid (and it is consumed: it does not work again); None if not; «ilegible» if the person's secret cannot be
    decrypted (key changed or lost: not the same as a wrong code, the caller reports it with `reportar_ilegible`). Call it inside a transaction."""
    fila = _fila(con, usuario_id, bloquear=True)
    if fila is None or not fila["mfa_activo"]:
        return None
    if _descifrar(fila["secreto_cifrado"]) is None:
        return "ilegible"
    if _aceptar_totp(con, fila, codigo, ahora):
        return "totp"
    if permitir_recuperacion:
        formato = _normalizar_recuperacion(codigo)
        if formato and _gastar_recuperacion(con, usuario_id, formato):
            return "recuperacion"
    return None


def exigir_codigo(con: Any, usuario: dict[str, Any], codigo: Any, accion: str, ip: str | None = None) -> None:
    """For the actions of the profile (regenerate codes, turn MFA off): a valid TOTP code is required, or CodigoIncorrecto (and the failure is audited)."""
    with con.transaction():
        resultado = verificar_codigo(con, usuario["id"], codigo)
    if resultado == "ilegible":
        reportar_ilegible(con, usuario, accion, ip)
    if resultado is None:
        registrar(con, "mfa_codigo_incorrecto", usuario, {"contexto": accion}, ip)
        raise CodigoIncorrecto("El código no es correcto")


def reportar_ilegible(con: Any, usuario: dict[str, Any], contexto: str, ip: str | None = None) -> None:
    """The secret of this person cannot be decrypted: a warning in the log (who and why, never the secret), an event in the audit table, and SecretoIlegible
    (the screen says «Tu MFA debe configurarse de nuevo. Contacta al administrador.»). Call it OUTSIDE the transaction of the check (that one is rolled back)."""
    log.warning("MFA: the secret of user id=%s cannot be decrypted (MFA_ENCRYPTION_KEY changed or lost); an administrator must reset their MFA", usuario.get("id"))
    registrar(con, "mfa_secreto_ilegible", usuario, {"contexto": contexto, "motivo": "clave de cifrado cambiada o perdida"}, ip)
    raise SecretoIlegible()


# --------------------------------------------------------------------------- activar (enrolamiento)
def _agrupar(secreto: str) -> str:
    return " ".join(secreto[i:i + 4] for i in range(0, len(secreto), 4))


def iniciar_enrolamiento(con: Any, usuario: dict[str, Any]) -> dict[str, Any]:
    """The data of the activation screen: otpauth URI, QR (SVG as a data: URI, made here), and the secret in text in groups of 4.
    If a secret was started and not confirmed, the same one is shown again (the QR already scanned keeps working); a new one is made otherwise.
    SinPermiso if MFA is already active for the person (to change phone: turn it off or ask the administrator for a reset)."""
    if not habilitado():
        raise SinPermiso("La verificación en dos pasos está apagada en este servidor")
    with con.transaction():
        fila = _fila(con, usuario["id"], bloquear=True)
        if fila and fila["mfa_activo"]:
            raise SinPermiso("La verificación en dos pasos ya está activa")
        secreto = _descifrar(fila["secreto_cifrado"]) if fila else None
        if secreto is None:
            secreto = pyotp.random_base32()
            con.execute("INSERT INTO redes.usuarios_mfa (usuario_id, secreto_cifrado) VALUES (%s, %s) "
                        "ON CONFLICT (usuario_id) DO UPDATE SET secreto_cifrado = EXCLUDED.secreto_cifrado, mfa_activo = false, mfa_confirmado_en = NULL, "
                        "ultimo_paso_totp_usado = NULL, creado_en = now()", (usuario["id"], _cifrar(secreto)))
    cuenta = usuario.get("usuario") or usuario.get("nombre") or str(usuario["id"])
    uri = pyotp.TOTP(secreto, digits=DIGITOS, interval=INTERVALO_S).provisioning_uri(name=cuenta, issuer_name=EMISOR)
    return {"uri": uri, "qr": segno.make(uri, error="m").svg_data_uri(scale=5, border=2), "secreto": _agrupar(secreto), "emisor": EMISOR, "cuenta": cuenta}


def confirmar_enrolamiento(con: Any, usuario: dict[str, Any], codigo: Any, ip: str | None = None) -> list[str]:
    """The person types a valid code: MFA becomes active and the 10 recovery codes are made and returned (the only time they are shown)."""
    with con.transaction():
        fila = _fila(con, usuario["id"], bloquear=True)
        if fila is None or _descifrar(fila["secreto_cifrado"]) is None:
            raise DatosInvalidos({"codigo": "Primero escanee el código QR"})
        if fila["mfa_activo"]:
            raise SinPermiso("La verificación en dos pasos ya está activa")
        correcto = _aceptar_totp(con, fila, codigo)
        if correcto:
            con.execute("UPDATE redes.usuarios_mfa SET mfa_activo = true, mfa_confirmado_en = now() WHERE usuario_id = %s", (usuario["id"],))
            codigos = _generar_codigos(con, usuario["id"])
    if not correcto:
        registrar(con, "mfa_codigo_incorrecto", usuario, {"contexto": "activacion"}, ip)
        raise CodigoIncorrecto("El código no es correcto: revise que la hora del teléfono sea automática y escriba el código actual")
    registrar(con, "mfa_activado", usuario, None, ip)
    return codigos


def regenerar_codigos(con: Any, usuario: dict[str, Any], codigo: Any, ip: str | None = None) -> list[str]:
    """Asks for a valid TOTP code first; then the old recovery codes stop working and 10 new ones are returned."""
    exigir_codigo(con, usuario, codigo, "regenerar_codigos", ip)
    with con.transaction():
        codigos = _generar_codigos(con, usuario["id"])
    registrar(con, "mfa_codigos_regenerados", usuario, None, ip)
    return codigos


def desactivar(con: Any, usuario: dict[str, Any], password: Any, codigo: Any, ip: str | None = None) -> None:
    """The person turns MFA off: only if their role does not require it, and asking for the password and a valid TOTP code."""
    from visor_rutas import auth
    if es_obligatorio(usuario.get("rol")):
        raise SinPermiso("Su rol exige la verificación en dos pasos: no se puede desactivar")
    fila = auth.por_id(con, usuario["id"])
    if fila is None or not auth.verificar_password(fila["password_hash"], password if isinstance(password, str) else ""):
        registrar(con, "mfa_desactivacion_rechazada", usuario, {"motivo": "contraseña"}, ip)
        raise DatosInvalidos({"password": "La contraseña no es correcta"})
    exigir_codigo(con, usuario, codigo, "desactivar", ip)
    with con.transaction():
        con.execute("DELETE FROM redes.usuarios_mfa WHERE usuario_id = %s", (usuario["id"],))
        con.execute("DELETE FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s", (usuario["id"],))
    registrar(con, "mfa_desactivado", usuario, None, ip)


def resetear(con: Any, usuario_id: int, *, actor: dict[str, Any] | None = None, origen: str = "web", ip: str | None = None) -> bool:
    """Deletes the secret and the recovery codes of the person (an administrator, or `crear_admin --reset-mfa` with origin «cli»): at the next login they enrol
    again if their role requires it. Their open sessions are closed. True if there was something to delete. Audited: who reset whom, and from where."""
    objetivo = con.execute("SELECT id, usuario, nombre, rol FROM redes.usuarios WHERE id = %s", (usuario_id,)).fetchone()
    if objetivo is None:
        raise DatosInvalidos({"usuario": "El usuario no existe"})
    with con.transaction():
        habia = con.execute("DELETE FROM redes.usuarios_mfa WHERE usuario_id = %s RETURNING usuario_id", (usuario_id,)).fetchone() is not None
        con.execute("DELETE FROM redes.mfa_codigos_recuperacion WHERE usuario_id = %s", (usuario_id,))
        con.execute("DELETE FROM redes.sesiones WHERE usuario_id = %s", (usuario_id,))
    registrar(con, "mfa_reseteado", actor or objetivo, {"usuario_id": usuario_id, "usuario": objetivo.get("usuario"), "origen": origen, "tenia_mfa": habia}, ip)
    return habia
