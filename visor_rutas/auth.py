"""Login de la versión web: contraseñas, bloqueo por intentos, sesiones y auditoría. Todo recibe la conexión (`con`) de redes; no abre conexiones.

- Contraseñas: argon2id (argon2-cffi). Nunca se guardan ni se escriben en el log.
- Bloqueo: MAX_INTENTOS (5) contraseñas malas seguidas bloquean el usuario BLOQUEO_MINUTOS (15). Entrar bien pone el contador en 0.
- Sesión: un token al azar (32 bytes) en una cookie httpOnly; en la base solo está su SHA-256. Dura SESION_HORAS (8) desde que se entra.
- Mensaje de error de entrada siempre igual («Usuario o contraseña incorrectos»): no dice si el usuario existe.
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
LARGO_MINIMO = 10
LARGO_MAXIMO = 200
COOKIE = "fb_sesion"
ERROR_ENTRADA = "Usuario o contraseña incorrectos"
_USUARIO = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")

_hasher = PasswordHasher()
_HASH_FALSO = _hasher.hash("contraseña-que-nadie-usa")          # para tardar lo mismo cuando el usuario no existe


class EntradaRechazada(SinPermiso):
    """Usuario o contraseña incorrectos, usuario bloqueado o desactivado (el mensaje se muestra tal cual)."""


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
            fila = con.execute("UPDATE redes.usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL, ultimo_acceso = now() WHERE id = %s RETURNING *", (fila["id"],)).fetchone()
            token = secrets.token_urlsafe(32)
            con.execute("INSERT INTO redes.sesiones (token_hash, usuario_id, expira_en, ip, agente) VALUES (%s, %s, %s, %s, %s)",
                        (_huella(token), fila["id"], _ahora() + timedelta(hours=SESION_HORAS), ip, (agente or "")[:300]))
            con.execute("DELETE FROM redes.sesiones WHERE expira_en < now()")      # housekeeping: the expired ones
            registrar(con, "entrada", fila, None, ip)
    if rechazo:
        raise EntradaRechazada(rechazo)
    return token, fila


def _huella(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def usuario_de_sesion(con: Any, token: str | None) -> dict[str, Any] | None:
    """El usuario de la sesión vigente de ese token, o None (no existe, venció o el usuario está desactivado)."""
    if not token or len(token) > 200:
        return None
    return con.execute("SELECT u.* FROM redes.sesiones s JOIN redes.usuarios u ON u.id = s.usuario_id "
                       "WHERE s.token_hash = %s AND s.expira_en > now() AND u.borrado_en IS NULL", (_huella(token),)).fetchone()


def salir(con: Any, token: str | None, ip: str | None = None) -> None:
    if not token:
        return
    fila = con.execute("DELETE FROM redes.sesiones WHERE token_hash = %s RETURNING usuario_id", (_huella(token),)).fetchone()
    if fila:
        registrar(con, "salida", por_id(con, fila["usuario_id"]), None, ip)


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
    con.execute("INSERT INTO redes.sesiones (token_hash, usuario_id, expira_en, ip) VALUES (%s, %s, %s, %s)",
                (_huella(token), fila["id"], _ahora() + timedelta(hours=SESION_HORAS), ip))
    return token


def publico(fila: dict[str, Any]) -> dict[str, Any]:
    """Lo que se le muestra a la propia persona (nunca el hash)."""
    return {"id": fila["id"], "usuario": fila.get("usuario"), "nombre": fila["nombre"], "correo": fila.get("correo"), "rol": fila["rol"],
            "cambiar_password": bool(fila.get("cambiar_password")),
            "ultimo_acceso": fila["ultimo_acceso"].isoformat() if fila.get("ultimo_acceso") else None}
