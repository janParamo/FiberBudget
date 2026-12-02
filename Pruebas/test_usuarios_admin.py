"""Administración de usuarios de la versión web (fase 4): alta con usuario y contraseña inicial, resetear la contraseña, desbloquear, desactivar (cierra las sesiones),
la auditoría de todo eso, los avisos de conflicto cuando dos personas editan lo mismo, y la pantalla en un navegador real. Base desechable (redes_base)."""
import asyncio

import pytest

import main  # noqa: F401  (first: it loads the application in the order it needs)
from arnes_pagina import hay_edge, pagina_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas import auth
from visor_rutas.redes import proyectos, usuarios
from visor_rutas.redes.api import ServicioRedes
from visor_rutas.redes.db import ConflictoVersion, DatosInvalidos, SinPermiso

CLAVE = "Clave-segura-1"


@pytest.fixture
def equipo(con_redes):
    """A super administrator, an administrator, a verifier (editor) and a consulta (lector), all with a web login."""
    gente = {}
    for usuario, rol in (("jan", "super_administrador"), ("marlon", "administrador"), ("vera", "editor"), ("lucia", "lector")):
        gente[usuario] = auth.crear_o_actualizar(con_redes, usuario=usuario, password=CLAVE, nombre=usuario.capitalize(), rol=rol)
    return con_redes, gente


def _datos(**extra):
    return {"nombre": "Pedro Gómez", "usuario": "pedro", "rol": "editor", "password": "Inicial-12345", **extra}


def _acciones(con, **filtro):
    return [f["accion"] for f in usuarios.auditoria(con, filtro.pop("actor"), **filtro)["auditoria"]]


# --------------------------------------------------------------------------- alta
def test_an_administrator_creates_a_user_with_a_first_password_that_must_be_changed(equipo):
    con, g = equipo
    nuevo = usuarios.guardar(con, g["marlon"], datos=_datos())["usuario"]
    assert nuevo["usuario"] == "pedro" and nuevo["rol"] == "editor" and nuevo["cambiar_password"] is True and nuevo["tiene_password"] is True
    assert "password_hash" not in nuevo and "password" not in nuevo
    token, fila = auth.entrar(con, "pedro", "Inicial-12345")
    assert fila["cambiar_password"] is True                                                        # the page sends him to «Mi cuenta» first
    token = auth.cambiar_password(con, fila, "Inicial-12345", "Mi-clave-propia-7")
    assert auth.usuario_de_sesion(con, token)["cambiar_password"] is False


def test_the_creation_is_checked_and_nobody_without_the_role_can_do_it(equipo):
    con, g = equipo
    for datos, campo in ((_datos(password="corta1"), "password"), (_datos(usuario=""), "usuario"), (_datos(usuario="con espacio"), "usuario"), (_datos(rol="inventado"), "rol")):
        with pytest.raises(DatosInvalidos) as exc:
            usuarios.guardar(con, g["marlon"], datos=datos)
        assert campo in exc.value.errores, datos
    usuarios.guardar(con, g["marlon"], datos=_datos())
    with pytest.raises(DatosInvalidos) as exc:
        usuarios.guardar(con, g["marlon"], datos=_datos(nombre="Otro Pedro", correo="otro@x.com"))
    assert "usuario" in exc.value.errores                                                          # the user name is unique
    for quien in ("vera", "lucia"):
        with pytest.raises(SinPermiso):
            usuarios.guardar(con, g[quien], datos=_datos(usuario="x" + quien))
        with pytest.raises(SinPermiso):
            usuarios.resetear_password(con, g[quien], id=g["lucia"]["id"])
        with pytest.raises(SinPermiso):
            usuarios.auditoria(con, g[quien])
    # an administrator does not make administrators: only the super administrator does
    with pytest.raises(SinPermiso):
        usuarios.guardar(con, g["marlon"], datos=_datos(usuario="otro", rol="administrador"))
    assert usuarios.guardar(con, g["jan"], datos=_datos(usuario="otro", rol="administrador"))["usuario"]["rol"] == "administrador"


def test_a_password_cannot_be_changed_by_editing_the_user(equipo):
    con, g = equipo
    ana = usuarios.guardar(con, g["marlon"], datos=_datos())["usuario"]
    with pytest.raises(DatosInvalidos, match="Resetear"):
        usuarios.guardar(con, g["marlon"], datos={**_datos(), "id": ana["id"], "version": ana["version"], "password": "Otra-clave-99"})


# --------------------------------------------------------------------------- resetear, desbloquear, desactivar
def test_reset_gives_a_temporary_password_once_ends_the_sessions_and_forces_a_new_one(equipo):
    con, g = equipo
    token, _ = auth.entrar(con, "vera", CLAVE)
    r = usuarios.resetear_password(con, g["marlon"], id=g["vera"]["id"])
    temporal = r["password_temporal"]
    assert len(temporal) == 12 and r["usuario"]["cambiar_password"] is True and "password_hash" not in r["usuario"]
    assert auth.usuario_de_sesion(con, token) is None                                              # she was inside: she is out now
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con, "vera", CLAVE)                                                             # the old one is dead
    _, fila = auth.entrar(con, "vera", temporal)
    assert fila["cambiar_password"] is True
    # an administrator chooses the password himself
    assert "password_temporal" not in usuarios.resetear_password(con, g["marlon"], id=g["vera"]["id"], password="Elegida-por-admin-1")
    assert auth.entrar(con, "vera", "Elegida-por-admin-1")[1]["usuario"] == "vera"
    with pytest.raises(DatosInvalidos):
        usuarios.resetear_password(con, g["marlon"], id=g["vera"]["id"], password="mala")          # the policy applies
    # an administrator cannot reset another administrator: only the super administrator
    with pytest.raises(SinPermiso):
        usuarios.resetear_password(con, g["marlon"], id=g["jan"]["id"])
    assert usuarios.resetear_password(con, g["jan"], id=g["marlon"]["id"])["password_temporal"]


def test_a_person_without_web_access_cannot_be_reset_until_she_has_a_user(equipo):
    con, g = equipo
    antigua = con.execute("INSERT INTO redes.usuarios (nombre, rol, usuario_windows) VALUES ('Vieja', 'lector', 'vieja') RETURNING *").fetchone()
    with pytest.raises(DatosInvalidos, match="usuario"):
        usuarios.resetear_password(con, g["marlon"], id=antigua["id"])
    editada = usuarios.guardar(con, g["marlon"], datos={"id": antigua["id"], "version": antigua["version"], "nombre": "Vieja", "rol": "lector", "usuario": "vieja"})["usuario"]
    assert usuarios.resetear_password(con, g["marlon"], id=editada["id"])["password_temporal"]


def test_unlock_lifts_the_lock_of_five_wrong_passwords(equipo):
    con, g = equipo
    for _ in range(auth.MAX_INTENTOS):
        with pytest.raises(auth.EntradaRechazada):
            auth.entrar(con, "lucia", "mala-Clave-9")
    bloqueada = [u for u in usuarios.listar(con, g["marlon"])["usuarios"] if u["usuario"] == "lucia"][0]
    assert bloqueada["bloqueado"] is True
    with pytest.raises(auth.EntradaRechazada, match="Demasiados"):
        auth.entrar(con, "lucia", CLAVE)
    assert usuarios.desbloquear(con, g["marlon"], id=g["lucia"]["id"])["usuario"]["bloqueado"] is False
    assert auth.entrar(con, "lucia", CLAVE)[0]


def test_deactivating_ends_the_sessions_and_reactivating_lets_her_in_again(equipo):
    con, g = equipo
    token, _ = auth.entrar(con, "vera", CLAVE)
    vera = usuarios.listar(con, g["marlon"])["usuarios"]
    vera = [u for u in vera if u["usuario"] == "vera"][0]
    usuarios.cambiar_estado(con, g["marlon"], id=vera["id"], version=vera["version"], activo=False)
    assert auth.usuario_de_sesion(con, token) is None
    assert con.execute("SELECT count(*) AS n FROM redes.sesiones WHERE usuario_id = %s", (vera["id"],)).fetchone()["n"] == 0
    with pytest.raises(auth.EntradaRechazada):
        auth.entrar(con, "vera", CLAVE)
    vera = [u for u in usuarios.listar(con, g["marlon"])["usuarios"] if u["usuario"] == "vera"][0]
    usuarios.cambiar_estado(con, g["marlon"], id=vera["id"], version=vera["version"], activo=True)
    assert auth.entrar(con, "vera", CLAVE)[0]


# --------------------------------------------------------------------------- auditoría
def test_the_audit_says_who_did_what(equipo):
    con, g = equipo
    nuevo = usuarios.guardar(con, g["marlon"], datos=_datos())["usuario"]
    usuarios.guardar(con, g["jan"], datos={**{k: nuevo[k] for k in ("nombre", "usuario", "correo")}, "rol": "lector", "id": nuevo["id"], "version": nuevo["version"]})
    usuarios.resetear_password(con, g["marlon"], id=nuevo["id"])
    for _ in range(auth.MAX_INTENTOS):
        with pytest.raises(auth.EntradaRechazada):
            auth.entrar(con, "pedro", "mala-Clave-9")
    usuarios.desbloquear(con, g["marlon"], id=nuevo["id"])
    version = con.execute("SELECT version FROM redes.usuarios WHERE id = %s", (nuevo["id"],)).fetchone()["version"]
    usuarios.cambiar_estado(con, g["marlon"], id=nuevo["id"], version=version, activo=False)
    todo = usuarios.auditoria(con, g["marlon"])
    acciones = [f["accion"] for f in todo["auditoria"]]
    for esperada in ("usuario_creado", "rol_cambiado", "password_reseteada", "entrada_rechazada", "usuario_desbloqueado", "usuario_desactivado"):
        assert esperada in acciones, esperada
    assert set(acciones) <= set(todo["acciones"])
    creado = [f for f in todo["auditoria"] if f["accion"] == "usuario_creado"][0]
    assert creado["usuario"] == "marlon" and creado["detalle"]["usuario"] == "pedro"               # who did it, and to whom
    cambio = [f for f in todo["auditoria"] if f["accion"] == "rol_cambiado"][0]
    assert cambio["usuario"] == "jan" and cambio["detalle"] == {"usuario_id": nuevo["id"], "de": "editor", "a": "lector"}
    assert all("Inicial-12345" not in str(f["detalle"]) and "$argon2" not in str(f["detalle"]) for f in todo["auditoria"])      # never a password
    solo = usuarios.auditoria(con, g["marlon"], accion="usuario_creado")["auditoria"]
    assert solo and {f["accion"] for f in solo} == {"usuario_creado"}
    assert {f["usuario_id"] for f in usuarios.auditoria(con, g["marlon"], usuario_id=g["jan"]["id"])["auditoria"]} == {g["jan"]["id"]}
    assert len(usuarios.auditoria(con, g["marlon"], limite=2)["auditoria"]) == 2


# --------------------------------------------------------------------------- dos personas a la vez
def test_two_people_editing_the_same_record_get_a_conflict_notice_instead_of_overwriting(equipo, base_redes):
    con, g = equipo
    _, params = base_redes
    servicio = ServicioRedes(params=params)
    try:
        vera = [u for u in usuarios.listar(con, g["marlon"])["usuarios"] if u["usuario"] == "lucia"][0]
        mia = {"nombre": "Lucía Uno", "usuario": "lucia", "rol": "lector", "id": vera["id"], "version": vera["version"]}
        suya = {**mia, "nombre": "Lucía Dos"}
        assert servicio.llamar("guardar_usuario", {"datos": mia}, usuario_id=g["marlon"]["id"])["ok"] is True            # the first to save wins
        segundo = servicio.llamar("guardar_usuario", {"datos": suya}, usuario_id=g["jan"]["id"])                          # the other one still had the old version
        assert segundo["ok"] is False and segundo["conflicto"] is True and "Recargue" in segundo["error"]
        assert con.execute("SELECT nombre FROM redes.usuarios WHERE id = %s", (vera["id"],)).fetchone()["nombre"] == "Lucía Uno"       # nothing was overwritten
        # the same for a project
        p = proyectos.guardar(con, g["marlon"], datos={"codigo": "P1", "nombre": "Proyecto uno"})["proyecto"]
        proyectos.guardar(con, g["marlon"], datos={"id": p["id"], "version": p["version"], "codigo": "P1", "nombre": "Cambiado por Marlon"})
        with pytest.raises(ConflictoVersion):
            proyectos.guardar(con, g["jan"], datos={"id": p["id"], "version": p["version"], "codigo": "P1", "nombre": "Cambiado por Jan"})
    finally:
        servicio.cerrar()


# --------------------------------------------------------------------------- la pantalla
pytestmark_pantalla = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y websockets")


async def _pantalla(con):
    async with pagina_edge(1366, 768, con=con, usuario="marlon") as p:
        await p.esperar("window.Redes && window.Redes.iniciado && window.Redes.rol", 20)
        await p.evaluar("document.querySelector('[data-vista=usuarios]').click(); true")
        await p.esperar("document.querySelectorAll('#us-filas tr').length >= 2", 10)
        assert await p.evaluar("[...document.querySelectorAll('#vista-usuarios thead th')].map((t) => t.textContent).slice(0, 3)") == ["Nombre", "Usuario", "Rol"]
        assert await p.evaluar("document.getElementById('us-auditoria').hidden") is False                                     # an administrator sees the audit button
        # a new user with a user name and a first password
        await p.evaluar("document.getElementById('us-nuevo').click(); true")
        assert await p.evaluar("document.getElementById('us-campo-password').hidden") is False
        await p.evaluar("""(() => { const v = (id, x) => { document.getElementById(id).value = x; };
            v('us-nombre', 'Pedro Gómez'); v('us-usuario', 'pedro'); v('us-password', 'Inicial-12345'); v('us-rol', 'editor');
            document.getElementById('us-rol').dispatchEvent(new Event('change')); return true; })()""")
        # the queries-per-hour field is there only for the roles that have a limit
        assert await p.evaluar("document.getElementById('us-campo-limite').hidden") is False
        await p.evaluar("(document.getElementById('us-rol').value = 'super_administrador', document.getElementById('us-rol').dispatchEvent(new Event('change')), true)")
        assert await p.evaluar("document.getElementById('us-campo-limite').hidden") is True
        await p.evaluar("(document.getElementById('us-rol').value = 'tecnico', document.getElementById('us-rol').dispatchEvent(new Event('change')), true)")
        assert await p.evaluar("document.getElementById('us-campo-limite').hidden") is True
        await p.evaluar("""(() => { document.getElementById('us-rol').value = 'editor'; document.getElementById('us-rol').dispatchEvent(new Event('change'));
            document.getElementById('us-limite_consultas_hora').value = '5'; document.getElementById('us-form').requestSubmit(); return true; })()""")
        await p.esperar("[...document.querySelectorAll('#us-filas tr')].some((f) => f.textContent.includes('pedro') && f.textContent.includes('Editor') && f.textContent.includes('cambiar contraseña'))", 10)
        assert con.execute("SELECT limite_consultas_hora FROM redes.usuarios WHERE usuario = 'pedro'").fetchone()["limite_consultas_hora"] == 5
        assert await p.evaluar("[...document.querySelectorAll('#us-filas tr')].find((f) => f.textContent.includes('pedro')).textContent.includes('5')")
        # reset: the temporary password is shown once
        await p.evaluar("window.__prompt = null; window.prompt = (t, v) => { window.__prompt = v; return null; }; true")
        await p.evaluar("[...document.querySelectorAll('#us-filas tr')].find((f) => f.textContent.includes('pedro')).querySelector('[data-us-reset]').click(); true")
        await p.esperar("!document.getElementById('modal-confirmar').hidden", 5)
        await p.evaluar("document.querySelector('#modal-confirmar .btn-primario').click(); true")
        await p.esperar("window.__prompt && window.__prompt.length === 12", 10)
        # a deactivated person with nothing of their own is deleted with the «Eliminar» button (the button asks first and the row goes away)
        assert await p.evaluar("[...document.querySelectorAll('#us-filas tr')].find((f) => f.textContent.includes('pedro')).querySelector('[data-us-eliminar]')") is None     # active: no button
        con.execute("UPDATE redes.usuarios SET borrado_en = now() WHERE usuario = 'pedro'")
        await p.evaluar("document.getElementById('us-recargar').click(); true")
        await p.esperar("[...document.querySelectorAll('#us-filas tr')].some((f) => f.textContent.includes('pedro') && f.querySelector('[data-us-eliminar]'))", 10)
        await p.evaluar("[...document.querySelectorAll('#us-filas tr')].find((f) => f.textContent.includes('pedro')).querySelector('[data-us-eliminar]').click(); true")
        await p.esperar("!document.getElementById('modal-confirmar').hidden", 5)
        await p.evaluar("document.querySelector('#modal-confirmar .btn-primario').click(); true")
        await p.esperar("![...document.querySelectorAll('#us-filas tr')].some((f) => f.textContent.includes('pedro'))", 10)
        assert con.execute("SELECT count(*) AS n FROM redes.usuarios WHERE usuario = 'pedro'").fetchone()["n"] == 0
        # the audit window lists what happened
        await p.evaluar("document.getElementById('us-auditoria').click(); true")
        await p.esperar("document.querySelectorAll('#aud-filas tr').length >= 2 && !document.getElementById('modal-auditoria').hidden", 10)
        textos = await p.evaluar("document.getElementById('aud-filas').textContent")
        assert "usuario creado" in textos and "password reseteada" in textos
        assert await p.errores() == []


@pytestmark_pantalla
def test_the_users_screen_creates_resets_and_shows_the_audit(con_redes):
    for n, r in (("marlon", "administrador"), ("ana", "editor")):
        con_redes.execute("INSERT INTO redes.usuarios (nombre, rol, usuario_windows) VALUES (%s, %s, %s)", (n, r, n))
    asyncio.run(_pantalla(con_redes))
