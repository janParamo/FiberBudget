"""Login de la versión web: contraseñas, bloqueo por intentos, sesiones y auditoría. Todo recibe la conexión (`con`) de redes; no abre conexiones.

- Contraseñas: argon2id (argon2-cffi). Nunca se guardan ni se escriben en el log.
- Bloqueo: MAX_INTENTOS (5) contraseñas malas seguidas bloquean el usuario BLOQUEO_MINUTOS (15). Entrar bien pone el contador en 0.
- Sesión: un token al azar (32 bytes) en una cookie httpOnly; en la base solo está su SHA-256. Dura SESION_HORAS (8) desde que se entra.
- Mensaje de error de entrada siempre igual («Usuario o contraseña incorrectos»): no dice si el usuario existe.
- Dos pasos (MFA, ver mfa.py): con la contraseña bien, si la persona tiene MFA activo la sesión es «pendiente_mfa»; si su rol lo exige y aún no lo activó,
  «pendiente_enrolamiento». Ambas duran PENDIENTE_MINUTOS (5), solo abren las pantallas de MFA y NO las ve `usuario_de_sesion` (así no abren /api/*, el SSE,
  las descargas ni el visor). Al pasar el código se borra la pendiente y se emite un token NUEVO (no se cambia la fila). Hasta entonces la contraseña buena
  NO pone en 0 el contador de fallos (si no, quien la conozca probaría códigos sin límite); 5 códigos malos cierran la sesión y cuentan un fallo.
"""
import hashlib
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from psycopg.types.json import Jsonb

from visor_rutas.redes.db import DatosInvalidos, SinPermiso

log = logging.getLogger("auth")

MAX_INTENTOS = 5
BLOQUEO_MINUTOS = 15
SESION_HORAS = 8
PENDIENTE_MINUTOS = 5
MAX_INTENTOS_CODIGO = 5
COMPLETA, PENDIENTE_MFA, PENDIENTE_ENROLAMIENTO = "completa", "pendiente_mfa", "pendiente_enrolamiento"
LARGO_MINIMO = 10
LARGO_MAXIMO = 200
COOKIE = "fb_sesion"
ERROR_ENTRADA = "Usuario o contraseña incorrectos"
_USUARIO = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")

_hasher = PasswordHasher()
_HASH_FALSO = _hasher.hash("contraseña-que-nadie-usa")          # para tardar lo mismo cuando el usuario no existe


class EntradaRechazada(SinPermiso):
    """Usuario o contraseña incorrectos, usuario bloqueado o desactivado (el mensaje se muestra tal cual)."""


class EntradaReiniciar(EntradaRechazada):
    """The pending session is gone (expired, or too many wrong codes): the screen must go back to the login."""


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- contraseñas
def validar_password(password: str, usuario: str = "") -> None:
    """DatosInvalidos si no cumple: largo entre LARGO_MINIMO y LARGO_MAXIMO, no igual al usuario, con letras y con números."""
    if not isinstance(password, str) or len(password) < LARGO_MINIMO:
        raise DatosInvalidos({"password": f"Use al menos {LARGO_MINIMO} caracteres"})
    if len(password) > LARGO_MAXIMO:
        raise DatosInvalidos({"password": f"Use como máximo {LARGO_MAXIMO} caracteres"})
    if usuario and password.lower() == usuario.lower():
        raise DatosInvalidos({"password": "La contraseña no puede ser igual al usuario"})
    if not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        raise DatosInvalidos({"password": "Use letras y números"})


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verificar_password(guardado: str | None, password: str) -> bool:
    """True si coincide. Con un hash vacío (usuario sin contraseña) o dañado, False (gastando el mismo tiempo)."""
    try:
        if not guardado:
            _hasher.verify(_HASH_FALSO, "x")                    # always a mismatch: only to take the same time
            return False
        return _hasher.verify(guardado, password)
    except (VerificationError, InvalidHashError):
        return False


# --------------------------------------------------------------------------- auditoría
def registrar(con: Any, accion: str, usuario: dict[str, Any] | None = None, detalle: dict[str, Any] | None = None, ip: str | None = None) -> None:
    """Una fila en redes.auditoria. Nunca falla hacia afuera: la auditoría no debe tumbar lo que se estaba haciendo."""
    try:
        con.execute("INSERT INTO redes.auditoria (usuario_id, usuario, accion, detalle, ip) VALUES (%s, %s, %s, %s, %s)",
                    ((usuario or {}).get("id"), (usuario or {}).get("usuario") or (usuario or {}).get("nombre"), accion,
                     Jsonb(detalle) if detalle is not None else None, ip))
    except Exception as exc:                                    # noqa: BLE001
        log.warning("Audit: «%s» was not written (%s)", accion, type(exc).__name__)


def auditoria_reciente(con: Any, limite: int = 200, usuario_id: int | None = None) -> list[dict[str, Any]]:
    limite = max(1, min(int(limite), 1000))
    if usuario_id:
        return con.execute("SELECT * FROM redes.auditoria WHERE usuario_id = %s ORDER BY id DESC LIMIT %s", (usuario_id, limite)).fetchall()
    return con.execute("SELECT * FROM redes.auditoria ORDER BY id DESC LIMIT %s", (limite,)).fetchall()


# --------------------------------------------------------------------------- usuarios con contraseña
def _por_usuario(con: Any, usuario: str, bloquear: bool = False) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM redes.usuarios WHERE lower(usuario) = lower(%s)" + (" FOR UPDATE" if bloquear else ""), (usuario,)).fetchone()


def por_id(con: Any, id_: int) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM redes.usuarios WHERE id = %s", (id_,)).fetchone()


def poner_password(con: Any, id_: int, password: str, *, cambiar_al_entrar: bool = False, ip: str | None = None, actor: dict[str, Any] | None = None) -> None:
    """Guarda la contraseña nueva (validada), desbloquea al usuario y cierra todas sus sesiones. `cambiar_al_entrar`: la persona deberá elegir otra al entrar (reseteo)."""
    fila = por_id(con, id_)
    if fila is None:
        raise DatosInvalidos({"usuario": "El usuario no existe"})
    validar_password(password, fila.get("usuario") or "")
    with con.transaction():
        con.execute("UPDATE redes.usuarios SET password_hash = %s, intentos_fallidos = 0, bloqueado_hasta = NULL, cambiar_password = %s, "
                    "actualizado_en = now(), version = version + 1 WHERE id = %s", (hash_password(password), cambiar_al_entrar, id_))
        con.execute("DELETE FROM redes.sesiones WHERE usuario_id = %s", (id_,))
    registrar(con, "password_reseteada" if cambiar_al_entrar else "password_cambiada", actor or fila, {"usuario_id": id_}, ip)


def crear_o_actualizar(con: Any, *, usuario: str, password: str, nombre: str | None = None, correo: str | None = None, rol: str = "administrador") -> dict[str, Any]:
    """Crea el usuario con contraseña, o (si ya existe ese `usuario`, o una persona con ese nombre de Windows / visor) le pone usuario y contraseña
    y el rol. Es lo que usa el script `crear_admin`."""
    from visor_rutas.redes.usuarios import ROLES
    usuario = (usuario or "").strip()
    if not _USUARIO.match(usuario):
        raise DatosInvalidos({"usuario": "Use letras, números y . _ @ - (hasta 64)"})
    if rol not in ROLES:
        raise DatosInvalidos({"rol": "Rol no válido"})
    validar_password(password, usuario)
    with con.transaction():
        fila = _por_usuario(con, usuario, bloquear=True) or con.execute(
            "SELECT * FROM redes.usuarios WHERE lower(usuario_windows) = lower(%s) OR lower(persona_visor) = lower(%s) ORDER BY id LIMIT 1", (usuario, usuario)).fetchone()
        if fila is None:
            fila = con.execute("INSERT INTO redes.usuarios (nombre, correo, rol, usuario, password_hash) VALUES (%s, %s, %s, %s, %s) RETURNING *",
                               ((nombre or usuario).strip(), correo or None, rol, usuario, hash_password(password))).fetchone()
        else:
            fila = con.execute("UPDATE redes.usuarios SET usuario = %s, password_hash = %s, rol = %s, nombre = COALESCE(%s, nombre), correo = COALESCE(%s, correo), "
                               "borrado_en = NULL, intentos_fallidos = 0, bloqueado_hasta = NULL, cambiar_password = false, actualizado_en = now(), "
                               "version = version + 1 WHERE id = %s RETURNING *", (usuario, hash_password(password), rol, nombre, correo, fila["id"])).fetchone()
    registrar(con, "usuario_creado_por_script", fila, {"rol": rol})
    return fila


# --------------------------------------------------------------------------- entrar / salir
def entrar(con: Any, usuario: str, password: str, *, ip: str | None = None, agente: str | None = None) -> tuple[str, dict[str, Any]]:
    """(token de la sesión, usuario). EntradaRechazada con el mensaje para la pantalla si no se puede entrar. Los intentos fallidos se guardan
    aunque se rechace (el rechazo se lanza después de cerrar la transacción)."""
    usuario = (usuario or "").strip()[:64]
    password = password if isinstance(password, str) else ""
    if not usuario or not password or len(password) > LARGO_MAXIMO:
        raise EntradaRechazada(ERROR_ENTRADA)
    rechazo: str | None = None
    token = ""
    with con.transaction():
        fila = _por_usuario(con, usuario, bloquear=True)
        if fila is None or fila["borrado_en"] is not None or not fila["password_hash"]:
            verificar_password(None, password)                               # same time as a real check
            registrar(con, "entrada_rechazada", None, {"usuario": usuario, "motivo": "desconocido, desactivado o sin contraseña"}, ip)
            rechazo = ERROR_ENTRADA
        elif fila["bloqueado_hasta"] is not None and fila["bloqueado_hasta"] > _ahora():
            minutos = max(1, int((fila["bloqueado_hasta"] - _ahora()).total_seconds() // 60) + 1)
            registrar(con, "entrada_bloqueada", fila, None, ip)
            rechazo = f"Demasiados intentos fallidos. Espere {minutos} minuto(s) o pida a un administrador que desbloquee el usuario"
        elif not verificar_password(fila["password_hash"], password):
            intentos = fila["intentos_fallidos"] + 1
            hasta = _ahora() + timedelta(minutes=BLOQUEO_MINUTOS) if intentos >= MAX_INTENTOS else None
            con.execute("UPDATE redes.usuarios SET intentos_fallidos = %s, bloqueado_hasta = %s WHERE id = %s", (0 if hasta else intentos, hasta, fila["id"]))
            registrar(con, "entrada_rechazada", fila, {"intentos": intentos, "bloqueado": bool(hasta)}, ip)
            rechazo = ERROR_ENTRADA
        else:
            if _hasher.check_needs_rehash(fila["password_hash"]):
                con.execute("UPDATE redes.usuarios SET password_hash = %s WHERE id = %s", (hash_password(password), fila["id"]))
            estado = _estado_tras_password(con, fila)
            token = secrets.token_urlsafe(32)
            if estado == COMPLETA:
                fila = con.execute("UPDATE redes.usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = now() WHERE id = %s RETURNING *", (fila["id"],)).fetchone()
                _abrir_sesion(con, token, fila["id"], COMPLETA, ip, agente)
                registrar(con, "entrada", fila, None, ip)
            else:                                                  # the counter of failures is NOT reset yet: only the second step does it
                _abrir_sesion(con, token, fila["id"], estado, ip, agente)
                registrar(con, "entrada_paso_1", fila, {"estado": estado}, ip)
            con.execute("DELETE FROM redes.sesiones WHERE expira_en < now()")      # housekeeping: the expired ones (and the pending ones nobody finished)
            fila = {**fila, "estado_sesion": estado}
    if rechazo:
        raise EntradaRechazada(rechazo)
    return token, fila


def _estado_tras_password(con: Any, fila: dict[str, Any]) -> str:
    from visor_rutas import mfa                                          # not at the top: mfa imports this module
    if not mfa.habilitado():
        return COMPLETA
    if mfa.esta_activo(con, fila["id"]):
        return PENDIENTE_MFA
    return PENDIENTE_ENROLAMIENTO if mfa.es_obligatorio(fila.get("rol")) else COMPLETA


def _abrir_sesion(con: Any, token: str, usuario_id: int, estado: str, ip: str | None, agente: str | None = None) -> None:
    dura = timedelta(hours=SESION_HORAS) if estado == COMPLETA else timedelta(minutes=PENDIENTE_MINUTOS)
    con.execute("INSERT INTO redes.sesiones (token_hash, usuario_id, expira_en, ip, agente, estado) VALUES (%s, %s, %s, %s, %s, %s)",
                (_huella(token), usuario_id, _ahora() + dura, ip, (agente or "")[:300], estado))


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def usuario_de_sesion(con: Any, token: str | None) -> dict[str, Any] | None:
    """El usuario de la sesión COMPLETA vigente de ese token, o None (no existe, venció, está pendiente de MFA o el usuario está desactivado)."""
    if not token or len(token) > 200:
        return None
    return con.execute("SELECT u.* FROM redes.sesiones s JOIN redes.usuarios u ON u.id = s.usuario_id "
                       "WHERE s.token_hash = %s AND s.estado = 'completa' AND s.expira_en > now() AND u.borrado_en IS NULL", (_huella(token),)).fetchone()


def salir(con: Any, token: str | None, ip: str | None = None) -> None:
    if not token:
        return
    fila = con.execute("DELETE FROM redes.sesiones WHERE token_hash = %s RETURNING usuario_id", (_huella(token),)).fetchone()
    if fila:
        registrar(con, "salida", por_id(con, fila["usuario_id"]), None, ip)


# --------------------------------------------------------------------------- sesiones pendientes (segundo paso)
def sesion_para_mfa(con: Any, token: str | None, estados: tuple[str, ...] = (COMPLETA, PENDIENTE_MFA, PENDIENTE_ENROLAMIENTO)) -> tuple[dict[str, Any], str] | None:
    """(usuario, estado) of the live session of that token in one of those states (the MFA routes read both the full and the pending ones), or None."""
    if not token or len(token) > 200:
        return None
    fila = con.execute("SELECT u.*, s.estado AS estado_sesion FROM redes.sesiones s JOIN redes.usuarios u ON u.id = s.usuario_id "
                       "WHERE s.token_hash = %s AND s.estado = ANY(%s) AND s.expira_en > now() AND u.borrado_en IS NULL", (_huella(token), list(estados))).fetchone()
    if fila is None:
        return None
    estado = fila.pop("estado_sesion")
    return fila, estado


def _completar(con: Any, token_pendiente: str, usuario: dict[str, Any], metodo: str, ip: str | None, agente: str | None) -> tuple[str, dict[str, Any]]:
    """Closes the pending session and opens a NEW full one with a new token (the old token is dead: it cannot be reused or fixed by someone else)."""
    with con.transaction():
        con.execute("DELETE FROM redes.sesiones WHERE token_hash = %s", (_huella(token_pendiente),))
        fila = con.execute("UPDATE redes.usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = now() WHERE id = %s RETURNING *", (usuario["id"],)).fetchone()
        token = secrets.token_urlsafe(32)
        _abrir_sesion(con, token, fila["id"], COMPLETA, ip, agente)
        registrar(con, "entrada", fila, {"mfa": metodo}, ip)
    return token, fila


def _fallo_de_codigo(con: Any, token: str, usuario: dict[str, Any], ip: str | None, contexto: str) -> None:
    """A wrong code in a pending session. It counts; at MAX_INTENTOS_CODIGO the session is closed and it counts as ONE failed attempt of the user
    (5 of those lock the user as with a wrong password). Raises CodigoIncorrecto (with what is left) or EntradaReiniciar (session closed)."""
    from visor_rutas import mfa
    cerrada = False
    with con.transaction():
        n = con.execute("UPDATE redes.sesiones SET intentos_mfa = intentos_mfa + 1 WHERE token_hash = %s RETURNING intentos_mfa", (_huella(token),)).fetchone()["intentos_mfa"]
        if n >= MAX_INTENTOS_CODIGO:
            con.execute("DELETE FROM redes.sesiones WHERE token_hash = %s", (_huella(token),))
            intentos = con.execute("SELECT intentos_fallidos FROM redes.usuarios WHERE id = %s FOR UPDATE", (usuario["id"],)).fetchone()["intentos_fallidos"] + 1
            hasta = _ahora() + timedelta(minutes=BLOQUEO_MINUTOS) if intentos >= MAX_INTENTOS else None
            con.execute("UPDATE redes.usuarios SET intentos_fallidos = %s, bloqueado_hasta = %s WHERE id = %s", (0 if hasta else intentos, hasta, usuario["id"]))
            cerrada = True
    registrar(con, "mfa_intentos_agotados" if cerrada else "mfa_codigo_incorrecto", usuario, {"contexto": contexto, "intento": n}, ip)
    if cerrada:
        raise EntradaReiniciar(f"Demasiados códigos incorrectos: inicie sesión de nuevo{' (el usuario quedó bloqueado unos minutos)' if hasta else ''}")
    raise mfa.CodigoIncorrecto(f"El código no es correcto. Le quedan {MAX_INTENTOS_CODIGO - n} intento(s)")


def verificar_segundo_paso(con: Any, token: str | None, codigo: Any, *, ip: str | None = None, agente: str | None = None) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Step 2 of the login: the TOTP code of a «pendiente_mfa» session. Returns (NEW token of the full session, user, {metodo, restantes}).
    CodigoIncorrecto / EntradaReiniciar / mfa.SecretoIlegible with the message for the screen."""
    from visor_rutas import mfa
    encontrada = sesion_para_mfa(con, token, (PENDIENTE_MFA,))
    if encontrada is None:
        raise EntradaReiniciar("La verificación venció: inicie sesión de nuevo")
    usuario = encontrada[0]
    if usuario["bloqueado_hasta"] is not None and usuario["bloqueado_hasta"] > _ahora():
        con.execute("DELETE FROM redes.sesiones WHERE token_hash = %s", (_huella(token),))
        raise EntradaReiniciar("El usuario está bloqueado por intentos fallidos: espere unos minutos o pida a un administrador que lo desbloquee")
    with con.transaction():
        resultado = mfa.verificar_codigo(con, usuario["id"], codigo)                       # only the code of the application: the recovery codes are for the forgotten PASSWORD
    if resultado == "ilegible":
        mfa.reportar_ilegible(con, usuario, "login", ip)
    if resultado is None:
        _fallo_de_codigo(con, token, usuario, ip, "login")
    nuevo, fila = _completar(con, token, usuario, resultado, ip, agente)
    return nuevo, fila, {"metodo": resultado, "restantes": mfa.codigos_restantes(con, fila["id"])}


ERROR_RECUPERACION = "Usuario o código de recuperación incorrectos"


def recuperar_password(con: Any, usuario: str, codigo: Any, nueva: Any = None, *, ip: str | None = None) -> dict[str, Any]:
    """«Olvidé mi contraseña»: the person writes their user and ONE of their recovery codes (the ones given when MFA was activated); with the new password too, it is
    changed. Without `nueva` it only checks the code (so the screen can say so before asking for the password) and does not spend it. The code is spent when the password
    is changed; every session of the person ends. A wrong code counts as a failed attempt (5 lock the user as with a wrong password). The same message for an unknown user,
    one without MFA (no recovery codes) and a wrong code. The password does not skip MFA: the login still asks for the code of the application.
    Returns {restantes: recovery codes left}. EntradaRechazada / DatosInvalidos with the message for the screen."""
    from visor_rutas import mfa
    usuario = (usuario or "").strip()[:64]
    if not mfa.habilitado():
        raise EntradaRechazada("La recuperación de contraseña no está disponible: pida a un administrador que la restablezca")
    if not usuario or not isinstance(codigo, str) or len(codigo) > 40:
        raise EntradaRechazada(ERROR_RECUPERACION)
    if nueva is not None:
        validar_password(nueva if isinstance(nueva, str) else "", usuario)               # a weak password is told before the code is spent
    rechazo: str | None = None
    fila: dict[str, Any] | None = None
    with con.transaction():
        fila = _por_usuario(con, usuario, bloquear=True)
        if fila is None or fila["borrado_en"] is not None or not mfa.esta_activo(con, fila["id"]):
            verificar_password(None, "x")                                              # the same time as a real check
            registrar(con, "recuperacion_rechazada", None, {"usuario": usuario, "motivo": "desconocido, desactivado o sin MFA"}, ip)
            rechazo, fila = ERROR_RECUPERACION, None
        elif fila["bloqueado_hasta"] is not None and fila["bloqueado_hasta"] > _ahora():
            registrar(con, "recuperacion_bloqueada", fila, None, ip)
            rechazo = "Demasiados intentos fallidos. Espere unos minutos o pida a un administrador que desbloquee el usuario"
        elif not mfa.codigo_de_recuperacion_valido(con, fila["id"], codigo, gastar=nueva is not None):
            intentos = fila["intentos_fallidos"] + 1
            hasta = _ahora() + timedelta(minutes=BLOQUEO_MINUTOS) if intentos >= MAX_INTENTOS else None
            con.execute("UPDATE redes.usuarios SET intentos_fallidos = %s, bloqueado_hasta = %s WHERE id = %s", (0 if hasta else intentos, hasta, fila["id"]))
            registrar(con, "recuperacion_rechazada", fila, {"intentos": intentos, "bloqueado": bool(hasta)}, ip)
            rechazo = ERROR_RECUPERACION
    if rechazo or fila is None:
        raise EntradaRechazada(rechazo or ERROR_RECUPERACION)
    if nueva is not None:
        poner_password(con, fila["id"], nueva, cambiar_al_entrar=False, ip=ip, actor=fila)      # also ends their sessions and lifts the lock
        registrar(con, "password_recuperada", fila, {"restantes": mfa.codigos_restantes(con, fila["id"])}, ip)
    return {"restantes": mfa.codigos_restantes(con, fila["id"])}


def continuar_tras_enrolar(con: Any, token: str | None, *, ip: str | None = None, agente: str | None = None) -> tuple[str, dict[str, Any]]:
    """The person confirmed MFA from a «pendiente_enrolamiento» session and saved the codes: the full session (new token) is opened. Not before MFA is active."""
    from visor_rutas import mfa
    encontrada = sesion_para_mfa(con, token, (PENDIENTE_ENROLAMIENTO,))
    if encontrada is None:
        raise EntradaReiniciar("La activación venció: inicie sesión de nuevo")
    if not mfa.esta_activo(con, encontrada[0]["id"]):
        raise DatosInvalidos({"codigo": "Primero active la verificación en dos pasos"})
    return _completar(con, token, encontrada[0], "enrolamiento", ip, agente)


def fallo_de_codigo_pendiente(con: Any, token: str | None, usuario: dict[str, Any], ip: str | None, contexto: str) -> None:
    """For the routes: a wrong code typed while enrolling from a pending session counts like in the login (5 and the session is closed)."""
    _fallo_de_codigo(con, token or "", usuario, ip, contexto)


def cambiar_password(con: Any, usuario: dict[str, Any], actual: str, nueva: str, *, ip: str | None = None) -> str:
    """El propio usuario cambia su contraseña (pide la actual). Se cierran todas sus sesiones y se abre una nueva: devuelve su token."""
    fila = por_id(con, usuario["id"])
    if fila is None or not verificar_password(fila["password_hash"], actual if isinstance(actual, str) else ""):
        registrar(con, "cambio_password_rechazado", usuario, None, ip)
        raise DatosInvalidos({"actual": "La contraseña actual no es correcta"})
    if nueva == actual:
        raise DatosInvalidos({"password": "La contraseña nueva debe ser distinta de la actual"})
    poner_password(con, fila["id"], nueva, ip=ip, actor=fila)
    token = secrets.token_urlsafe(32)
    _abrir_sesion(con, token, fila["id"], COMPLETA, ip)
    return token


def publico(fila: dict[str, Any]) -> dict[str, Any]:
    """Lo que se le muestra a la propia persona (nunca el hash)."""
    return {"id": fila["id"], "usuario": fila.get("usuario"), "nombre": fila["nombre"], "correo": fila.get("correo"), "rol": fila["rol"],
            "cambiar_password": bool(fila.get("cambiar_password")),
            "ultimo_acceso": fila["ultimo_acceso"].isoformat() if fila.get("ultimo_acceso") else None}
