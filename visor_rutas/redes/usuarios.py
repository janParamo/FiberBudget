"""Usuarios del módulo de redes: identificación, roles y su administración.

Identificación al abrir el visor (nadie escribe su nombre):
  - modo local (la PC del servidor): el usuario de Windows. Si todavía no hay ningún
    administrador activo, queda como administrador; si ya hay, como lector.
  - modo remoto (VisorRutas.exe): la persona de su X-Visor-Key (VISOR_API_KEYS). Si no está en la
    tabla se crea como lector; un administrador le asigna el rol.
Roles: super_administrador (todo, y es el único que gestiona a los administradores), administrador (todo, incluidos los usuarios que no son administradores),
editor (edita los proyectos donde está asignado), lector (solo ve los proyectos donde está asignado), tecnico (app de campo: solo crea y edita sus propios puntos pendientes),
guest (mapa, rutas y presupuestos: nada más) y prueba (solo lectura en todo, para probar los endpoints).
Desactivar un usuario es borrado lógico (borrado_en): se puede reactivar.
"""
import re
import secrets
import string
from datetime import datetime, timezone
from typing import Any

from visor_rutas.redes import repositorio
from visor_rutas.redes.db import DatosInvalidos, NoEncontrado, SinPermiso

ROLES = ("super_administrador", "administrador", "editor", "lector", "tecnico", "guest", "prueba")
ROLES_ADMIN = ("super_administrador", "administrador")
PREFIJO_SESION = "#id:"           # «#id:12» = the user 12 of a web session (visor_api uses it where it names the person by the viewer key)
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_IDENTIFICADOR = re.compile(r"^[\w.@-]{1,64}$")
ROLES_CON_LIMITE = ("administrador", "editor", "lector", "guest", "prueba")        # the roles that have the hourly limit of Google queries (the super administrator has none; a technician does not use them)
PUBLICOS = ("limite_consultas_hora", "id", "usuario", "nombre", "correo", "rol", "persona_visor", "usuario_windows", "ultimo_acceso", "bloqueado_hasta", "cambiar_password", "version",
            "creado_en", "actualizado_en", "borrado_en")


def publico(fila: dict[str, Any]) -> dict[str, Any]:
    datos = {k: fila.get(k) for k in PUBLICOS}
    datos["activo"] = fila.get("borrado_en") is None
    bloqueo = fila.get("bloqueado_hasta")
    datos["bloqueado"] = bool(bloqueo is not None and bloqueo > datetime.now(timezone.utc))        # too many wrong passwords: locked for a few minutes
    datos["tiene_password"] = bool(fila.get("password_hash"))
    return datos


def es_admin(actor: dict[str, Any]) -> bool:
    """Administrator or super administrator: everything, including the users."""
    return actor.get("rol") in ROLES_ADMIN and actor.get("borrado_en") is None


def es_super(actor: dict[str, Any]) -> bool:
    return actor.get("rol") == "super_administrador" and actor.get("borrado_en") is None


def puede_subir(actor: dict[str, Any]) -> bool:
    """Who may upload the files that update the network (Visio, the rings Excel, the KMZ): administrators and verifiers (role «editor»)."""
    return actor.get("rol") in (*ROLES_ADMIN, "editor") and actor.get("borrado_en") is None


def exigir_subir(actor: dict[str, Any]) -> None:
    if not puede_subir(actor):
        raise SinPermiso("Solo un administrador o un verificador puede subir archivos de actualización")


def puede_editar(actor: dict[str, Any]) -> bool:
    return actor.get("rol") in (*ROLES_ADMIN, "editor") and actor.get("borrado_en") is None


def exigir_admin(actor: dict[str, Any]) -> None:
    if not es_admin(actor):
        raise SinPermiso("Solo un administrador puede hacer esto")


# --------------------------------------------------------------------------- identificación

def identificar(con: Any, *, persona_visor: str | None = None, usuario_windows: str | None = None, rol_inicial: str | None = None,
                usuario_id: int | None = None) -> dict[str, Any]:
    """The user making the call (created the first time). SinPermiso if deactivated.
    `usuario_id`: the person of a web session (login): it is read as it is, never created.
    `rol_inicial`: the role of a NEW remote person (a technician's own key creates «tecnico»); never changes an existing user and never
    makes a remote person an administrator."""
    if usuario_id is None and persona_visor and str(persona_visor).startswith(PREFIJO_SESION):
        try:
            usuario_id = int(str(persona_visor)[len(PREFIJO_SESION):])      # the person of a web session, as visor_api names them
        except ValueError:
            raise SinPermiso("No se pudo identificar al usuario") from None
    if usuario_id is not None:
        fila = con.execute("SELECT * FROM redes.usuarios WHERE id = %s", (usuario_id,)).fetchone()
        if fila is None:
            raise SinPermiso("No se pudo identificar al usuario")
        if fila["borrado_en"] is not None:
            raise SinPermiso(f"El usuario {fila['nombre']} está desactivado. Pida a un administrador que lo reactive.")
        return fila
    if persona_visor:
        campo, valor, origen = "persona_visor", str(persona_visor).strip(), "visor"
    elif usuario_windows:
        campo, valor, origen = "usuario_windows", str(usuario_windows).strip(), "windows"
    else:
        raise SinPermiso("No se pudo identificar al usuario")
    consulta = f"SELECT * FROM redes.usuarios WHERE lower({campo}) = lower(%s)"
    fila = con.execute(consulta, (valor,)).fetchone()
    if fila is None:
        with con.transaction():
            con.execute("LOCK TABLE redes.usuarios IN SHARE ROW EXCLUSIVE MODE")
            fila = con.execute(consulta, (valor,)).fetchone()        # another request may have created it
            if fila is None:
                # Only this PC (Windows user) can become the first administrator, never a remote key
                # (even if the remote person came first, the server PC still gets the admin).
                rol = "administrador" if (origen == "windows" and not _admins_activos(con)) else "lector"
                if origen == "visor" and rol_inicial == "tecnico":
                    rol = "tecnico"
                fila = repositorio.insertar(con, "usuarios", {"nombre": valor, campo: valor, "rol": rol}, None)
                repositorio.registrar(con, fila["id"], "usuario", fila["id"], "identificar",
                                      {"origen": origen, "rol": rol, campo: valor})
    if fila["borrado_en"] is not None:
        raise SinPermiso(f"El usuario {fila['nombre']} está desactivado. Pida a un administrador que lo reactive.")
    return fila


# --------------------------------------------------------------------------- administración

def listar(con: Any, actor: dict[str, Any], *, incluir_inactivos: bool = True) -> dict[str, Any]:
    filas = con.execute("SELECT * FROM redes.usuarios WHERE eliminado_en IS NULL" + ("" if incluir_inactivos else " AND borrado_en IS NULL")
                        + " ORDER BY borrado_en IS NOT NULL, lower(nombre)").fetchall()
    from visor_rutas import mfa
    estados = mfa.estados_de(con, filas)                                  # «activo», «pendiente», «no aplica», «requiere reenrolar» or «apagado»
    import visor_api                                                       # the general limit is that of VISOR_RATE_LIMIT_PER_HOUR
    return {"usuarios": [{**publico(f), "mfa": estados[f["id"]]} for f in filas], "puede_administrar": es_admin(actor), "es_super": es_super(actor),
            "limite_defecto": visor_api.limite_por_hora(), "roles_con_limite": list(ROLES_CON_LIMITE)}


def _limpio(valor: Any) -> str | None:
    texto = " ".join(str(valor or "").split())
    return texto or None


def _validar(datos: dict[str, Any]) -> dict[str, Any]:
    errores: dict[str, str] = {}
    valores = {"nombre": _limpio(datos.get("nombre")), "correo": _limpio(datos.get("correo")),
               "rol": _limpio(datos.get("rol")) or "lector",
               "persona_visor": _limpio(datos.get("persona_visor")),
               "usuario_windows": _limpio(datos.get("usuario_windows")),
               "usuario": _limpio(datos.get("usuario"))}
    if not valores["nombre"]:
        errores["nombre"] = "Campo obligatorio"
    elif len(valores["nombre"]) > 120:
        errores["nombre"] = "Máximo 120 caracteres"
    if valores["correo"] and not _CORREO.match(valores["correo"]):
        errores["correo"] = "Correo no válido"
    if valores["rol"] not in ROLES:
        errores["rol"] = "Elija un rol de la lista"
    valores["limite_consultas_hora"] = None
    crudo = datos.get("limite_consultas_hora")
    if crudo not in (None, "") and valores["rol"] in ROLES_CON_LIMITE:                # a role without limit keeps none (changing someone's role clears it)
        try:
            limite = int(str(crudo).strip())
            if not 1 <= limite <= 100000:
                raise ValueError
            valores["limite_consultas_hora"] = limite
        except ValueError:
            errores["limite_consultas_hora"] = "Escriba un número entero entre 1 y 100000 (vacío = el límite general)"
    for campo in ("persona_visor", "usuario_windows", "usuario"):
        if valores[campo] and not _IDENTIFICADOR.match(valores[campo]):
            errores[campo] = "Solo letras, números, punto, guion y @ (sin espacios)"
    if errores:
        raise DatosInvalidos(errores)
    return valores


def _duplicados(con: Any, valores: dict[str, Any], id_: int | None) -> None:
    errores = {}
    for campo, texto in (("correo", "Ya hay un usuario con ese correo"),
                         ("persona_visor", "Esa persona del visor ya está asignada a otro usuario"),
                         ("usuario_windows", "Ese usuario de Windows ya está asignado a otro usuario"),
                         ("usuario", "Ya hay una persona con ese usuario")):
        if valores[campo] and con.execute(
                f"SELECT 1 FROM redes.usuarios WHERE lower({campo}) = lower(%s) AND id IS DISTINCT FROM %s",
                (valores[campo], id_)).fetchone():
            errores[campo] = texto
    if errores:
        raise DatosInvalidos(errores)


def _admins_activos(con: Any, excepto: int | None = None) -> int:
    """Active administrators and super administrators (apart from `excepto`)."""
    return con.execute("SELECT count(*) AS n FROM redes.usuarios WHERE rol IN ('administrador', 'super_administrador') AND borrado_en IS NULL "
                       "AND id IS DISTINCT FROM %s", (excepto,)).fetchone()["n"]


def _supers_activos(con: Any, excepto: int | None = None) -> int:
    return con.execute("SELECT count(*) AS n FROM redes.usuarios WHERE rol = 'super_administrador' AND borrado_en IS NULL "
                       "AND id IS DISTINCT FROM %s", (excepto,)).fetchone()["n"]


def _exigir_gestion(con: Any, actor: dict[str, Any], rol_actual: str | None, rol_nuevo: str | None) -> None:
    """Only the super administrator creates, changes or deactivates administrators (and the super administrator). While there is no active super administrator
    (a fresh installation) the administrators keep that power, so nobody is left locked out."""
    if es_super(actor) or not _supers_activos(con):
        return
    if rol_actual in ROLES_ADMIN or rol_nuevo in ROLES_ADMIN:
        raise SinPermiso("Solo el super administrador gestiona a los administradores")


def _proteger_ultimos(con: Any, actual: dict[str, Any], rol_nuevo: str | None) -> None:
    """There must always be one active administrator, and one super administrator once there is one."""
    if actual["rol"] in ROLES_ADMIN and rol_nuevo not in ROLES_ADMIN and not _admins_activos(con, actual["id"]):
        raise DatosInvalidos({"rol": "Debe quedar al menos un administrador activo"})
    if actual["rol"] == "super_administrador" and rol_nuevo != "super_administrador" and not _supers_activos(con, actual["id"]):
        raise DatosInvalidos({"rol": "Debe quedar al menos un super administrador activo"})


def guardar(con: Any, actor: dict[str, Any], *, datos: dict[str, Any]) -> dict[str, Any]:
    """Creates (no id) or edits (id + version) a user. Administrators only. On creation `password` (optional) is the first password: the person must change it
    when they sign in. To change the password of someone who exists use `resetear_password`."""
    from visor_rutas import auth
    exigir_admin(actor)
    datos = dict(datos or {})
    valores = _validar(datos)
    id_ = datos.get("id")
    password = datos.get("password")
    if id_ and password:
        raise DatosInvalidos({"password": "Para cambiar la contraseña de alguien use «Resetear contraseña»"})
    if password and not valores["usuario"]:
        raise DatosInvalidos({"usuario": "Escriba el usuario con el que entrará (es obligatorio si le pone contraseña)"})
    if password:
        auth.validar_password(str(password), valores["usuario"] or "")
    with con.transaction():
        _duplicados(con, valores, int(id_) if id_ else None)
        if not id_:
            _exigir_gestion(con, actor, None, valores["rol"])
            fila = repositorio.insertar(con, "usuarios", valores, actor["id"])
            repositorio.registrar(con, actor["id"], "usuario", fila["id"], "crear", repositorio.diferencias(None, fila))
            if password:
                auth.poner_password(con, fila["id"], str(password), cambiar_al_entrar=True, actor=actor)
                fila = repositorio.obtener(con, "usuarios", fila["id"])
            auth.registrar(con, "usuario_creado", actor, {"usuario_id": fila["id"], "usuario": fila.get("usuario"), "rol": fila["rol"]})
        else:
            actual = repositorio.obtener(con, "usuarios", int(id_), bloquear=True)
            _exigir_gestion(con, actor, actual["rol"], valores["rol"])
            _proteger_ultimos(con, actual, valores["rol"])
            antes, fila = repositorio.actualizar(con, "usuarios", int(id_), int(datos.get("version") or 0), valores, actor["id"])
            repositorio.registrar(con, actor["id"], "usuario", fila["id"], "editar", repositorio.diferencias(antes, fila))
            if antes["rol"] != fila["rol"]:
                auth.registrar(con, "rol_cambiado", actor, {"usuario_id": fila["id"], "de": antes["rol"], "a": fila["rol"]})
    return {"usuario": publico(fila)}


def cambiar_estado(con: Any, actor: dict[str, Any], *, id: int, version: int, activo: bool) -> dict[str, Any]:
    """Deactivates (logical delete) or reactivates a user. Administrators only."""
    exigir_admin(actor)
    with con.transaction():
        actual = repositorio.obtener(con, "usuarios", int(id), bloquear=True)
        _exigir_gestion(con, actor, actual["rol"], actual["rol"])
        if not activo:
            if actual["id"] == actor["id"]:
                raise DatosInvalidos({"usuario": "No puede desactivarse a sí mismo"})
            if actual["rol"] in ROLES_ADMIN and not _admins_activos(con, actual["id"]):
                raise DatosInvalidos({"usuario": "Debe quedar al menos un administrador activo"})
            if actual["rol"] == "super_administrador" and not _supers_activos(con, actual["id"]):
                raise DatosInvalidos({"usuario": "Debe quedar al menos un super administrador activo"})
        valor = None if activo else con.execute("SELECT now() AS n").fetchone()["n"]
        if (actual["borrado_en"] is None) == bool(activo):
            return {"usuario": publico(actual)}                     # already in that state
        antes, fila = repositorio.actualizar(con, "usuarios", int(id), int(version), {"borrado_en": valor}, actor["id"])
        repositorio.registrar(con, actor["id"], "usuario", fila["id"], "restaurar" if activo else "eliminar",
                              repositorio.diferencias(antes, fila))
        if not activo:
            con.execute("DELETE FROM redes.sesiones WHERE usuario_id = %s", (fila["id"],))          # whoever was inside is out right now
        from visor_rutas import auth
        auth.registrar(con, "usuario_reactivado" if activo else "usuario_desactivado", actor, {"usuario_id": fila["id"], "usuario": fila.get("usuario") or fila["nombre"]})
    return {"usuario": publico(fila)}


def historial(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    exigir_admin(actor)
    if con.execute("SELECT 1 FROM redes.usuarios WHERE id = %s", (int(id),)).fetchone() is None:
        raise NoEncontrado("El usuario no existe")
    filas = con.execute(
        "SELECT h.fecha, h.accion, h.cambio, u.nombre AS usuario FROM redes.historial h "
        "LEFT JOIN redes.usuarios u ON u.id = h.usuario_id WHERE h.entidad = 'usuario' AND h.entidad_id = %s "
        "ORDER BY h.fecha DESC, h.id DESC LIMIT 200", (int(id),)).fetchall()
    return {"historial": [{**f, "fecha": f["fecha"].isoformat()} for f in filas]}


def _clave_temporal() -> str:
    """A 12-character password without look-alike characters, with letters and digits (it passes the policy)."""
    alfabeto = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lIo")
    while True:
        clave = "".join(secrets.choice(alfabeto) for _ in range(12))
        if re.search(r"[A-Za-z]", clave) and re.search(r"\d", clave):
            return clave


def resetear_password(con: Any, actor: dict[str, Any], *, id: int, password: str | None = None) -> dict[str, Any]:
    """The administrator gives someone a new password (the one given, or a temporary one that is returned ONCE): the person must choose their own when they sign in, their
    sessions end and the lock is lifted. Only the super administrator does it to administrators."""
    from visor_rutas import auth
    exigir_admin(actor)
    with con.transaction():
        actual = repositorio.obtener(con, "usuarios", int(id), bloquear=True)
        _exigir_gestion(con, actor, actual["rol"], actual["rol"])
        if not actual.get("usuario"):
            raise DatosInvalidos({"usuario": "Esta persona no tiene un usuario para entrar: edítela y escríbale uno"})
        if actual["borrado_en"] is not None:
            raise DatosInvalidos({"usuario": "Está desactivada: reactívela primero"})
        generada = not password
        clave = password or _clave_temporal()
        auth.poner_password(con, actual["id"], str(clave), cambiar_al_entrar=True, actor=actor)
        fila = repositorio.obtener(con, "usuarios", actual["id"])
    return {"usuario": publico(fila), **({"password_temporal": clave} if generada else {})}


def desbloquear(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    """Lifts the lock of a user blocked by too many wrong passwords."""
    from visor_rutas import auth
    exigir_admin(actor)
    with con.transaction():
        actual = repositorio.obtener(con, "usuarios", int(id), bloquear=True)
        _exigir_gestion(con, actor, actual["rol"], actual["rol"])
        con.execute("UPDATE redes.usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL WHERE id = %s", (actual["id"],))
        auth.registrar(con, "usuario_desbloqueado", actor, {"usuario_id": actual["id"], "usuario": actual.get("usuario") or actual["nombre"]})
        fila = repositorio.obtener(con, "usuarios", actual["id"])
    return {"usuario": publico(fila)}


def eliminar(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    """Removes a user that is ALREADY deactivated (the screen's «Eliminar»). Administrators only; the super administrator for administrators; never yourself.
    - Someone with nothing of their own (a name that was only seen, an account never used) is deleted for good.
    - Someone who made things (projects, edits, field points, planning...) keeps those records WITH THEIR NAME: the account goes (user, password, e-mail, viewer / Windows
      names, sessions, MFA, crew and project memberships) and the row stays, marked `eliminado_en`, only so the history can still say who did it. It leaves the list and
      cannot sign in. The user name is free again.
    Audited. Returns {eliminado, conserva_registros}."""
    import psycopg
    from visor_rutas import auth
    exigir_admin(actor)
    with con.transaction():
        actual = repositorio.obtener(con, "usuarios", int(id), bloquear=True)
        _exigir_gestion(con, actor, actual["rol"], actual["rol"])
        if actual["id"] == actor["id"]:
            raise DatosInvalidos({"usuario": "No puede eliminarse a sí mismo"})
        if actual["borrado_en"] is None:
            raise DatosInvalidos({"usuario": "Primero desactívelo: solo se elimina a quien ya está desactivado"})
        if actual.get("eliminado_en") is not None:
            return {"eliminado": actual["id"], "conserva_registros": True}
    with con.transaction():                                                                             # what ties the person to things that are still going on goes in both cases
        for tabla in ("sesiones", "usuarios_mfa", "mfa_codigos_recuperacion", "preferencias_usuario", "plan_cuadrilla_miembros", "proyecto_usuarios", "lugares_compartidas", "campo_ubicaciones"):
            con.execute(f"DELETE FROM redes.{tabla} WHERE usuario_id = %s", (actual["id"],))
    conserva = False
    try:
        with con.transaction():
            con.execute("DELETE FROM redes.historial WHERE usuario_id = %s AND entidad = 'usuario' AND entidad_id = %s AND accion = 'identificar'", (actual["id"], actual["id"]))
            con.execute("DELETE FROM redes.usuarios WHERE id = %s", (actual["id"],))
    except psycopg.errors.ForeignKeyViolation:
        conserva = True
        with con.transaction():
            con.execute("UPDATE redes.usuarios SET usuario = NULL, password_hash = NULL, correo = NULL, persona_visor = NULL, usuario_windows = NULL, intentos_fallidos = 0, "
                        "bloqueado_hasta = NULL, cambiar_password = false, eliminado_en = now(), actualizado_en = now(), version = version + 1 WHERE id = %s", (actual["id"],))
    auth.registrar(con, "usuario_eliminado", actor, {"usuario_id": actual["id"], "usuario": actual.get("usuario") or actual["nombre"], "rol": actual["rol"], "conserva_registros": conserva})
    return {"eliminado": actual["id"], "conserva_registros": conserva}


def resetear_mfa(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    """The administrator deletes the secret and the recovery codes of someone (lost phone, changed key): their sessions end and, if their role requires MFA,
    they enrol again at the next login. Only the super administrator does it to administrators. Audited (who reset whom)."""
    from visor_rutas import mfa
    exigir_admin(actor)
    with con.transaction():
        actual = repositorio.obtener(con, "usuarios", int(id), bloquear=True)
        _exigir_gestion(con, actor, actual["rol"], actual["rol"])
        mfa.resetear(con, actual["id"], actor=actor, origen="web")
        fila = repositorio.obtener(con, "usuarios", actual["id"])
    return {"usuario": {**publico(fila), "mfa": mfa.estado_de(con, fila)}}


def auditoria(con: Any, actor: dict[str, Any], *, limite: int = 200, usuario_id: int | None = None, accion: str | None = None) -> dict[str, Any]:
    """Who did what and when: entries, failed attempts, budgets, uploads, user changes. Administrators only."""
    exigir_admin(actor)
    condiciones, parametros = [], []
    if usuario_id:
        condiciones.append("usuario_id = %s")
        parametros.append(int(usuario_id))
    if accion:
        condiciones.append("accion = %s")
        parametros.append(str(accion)[:60])
    limite = max(1, min(int(limite or 200), 1000))
    filas = con.execute("SELECT id, creado_en, usuario_id, usuario, accion, detalle, ip FROM redes.auditoria"
                        + (" WHERE " + " AND ".join(condiciones) if condiciones else "") + " ORDER BY id DESC LIMIT %s", (*parametros, limite)).fetchall()
    acciones = [f["accion"] for f in con.execute("SELECT DISTINCT accion FROM redes.auditoria ORDER BY accion").fetchall()]
    return {"auditoria": [{**f, "creado_en": f["creado_en"].isoformat()} for f in filas], "acciones": acciones}
