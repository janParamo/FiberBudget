"""MFA (fase 4b), parte 4: de extremo a extremo en un Edge de verdad contra el servidor real con MFA_HABILITADO=1: entrar con la contraseña → pantalla de activación (QR y clave) →
código → códigos de recuperación (descarga .txt) → el visor; salir; entrar con el código de la aplicación; salir; entrar con un código de recuperación y su aviso; Mi cuenta."""
import asyncio
import tempfile
import time
from pathlib import Path

import pyotp
import pytest
from cryptography.fernet import Fernet

import main  # noqa: F401  (first: it loads the application in the order it needs)
from arnes_pagina import hay_edge
from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_api_web import CLAVE
from test_campo_pwa import servidor_real
from test_visor_api import entorno  # noqa: F401  (fixture)
from test_web_navegador import _esperar_archivo, mundo, navegador  # noqa: F401  (fixtures and helpers)
from visor_rutas import mfa

pytestmark = pytest.mark.skipif(not hay_edge(), reason="necesita Edge y websockets")


async def _entrar(p, base, usuario="ana", clave=CLAVE):
    await p.enviar("Page.navigate", url=base + "/login")
    await p.esperar("document.getElementById('form') && document.readyState === 'complete'", 20)
    await p.evaluar(f"(document.getElementById('usuario').value = '{usuario}', document.getElementById('password').value = '{clave}', document.getElementById('form').requestSubmit(), true)")


async def _escribir_y_enviar(p, campo, formulario, valor):
    await p.evaluar(f"(document.getElementById('{campo}').value = '{valor}', document.getElementById('{formulario}').requestSubmit(), true)")


def test_mfa_from_the_password_to_the_viewer_in_a_real_browser(mundo, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "1")
    monkeypatch.setenv("MFA_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("MFA_OBLIGATORIO_ROLES", raising=False)
    mfa.limite.reiniciar()

    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        carpeta = Path(tempfile.mkdtemp(prefix="bajadas_mfa_"))
        async with navegador() as p:
            await p.enviar("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(carpeta), eventsEnabled=True)
            # ---- the password of a role that MFA requires leads to the activation screen (never to the viewer)
            await _entrar(p, base)
            await p.esperar("location.pathname === '/mfa' && !document.getElementById('v-activar').hidden && document.getElementById('qr').src.startsWith('data:image/svg')", 30)
            assert await p.evaluar("document.getElementById('secreto').textContent.replace(/ /g, '').length") == 32
            assert await p.evaluar("fetch('/api/estado', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{\"args\": []}'}).then(r => r.status)") == 401
            totp = pyotp.TOTP((await p.evaluar("document.getElementById('secreto').textContent")).replace(" ", ""))
            # ---- a wrong code says so; the right one shows the ten recovery codes ONCE
            await _escribir_y_enviar(p, "codigo2", "f-activar", "000000")
            await p.esperar("document.getElementById('error').textContent.includes('no es correcto')", 15)
            await _escribir_y_enviar(p, "codigo2", "f-activar", totp.now())
            await p.esperar("!document.getElementById('v-codigos').hidden && document.querySelectorAll('#lista-codigos span').length === 10", 20)
            codigos = await p.evaluar("[...document.querySelectorAll('#lista-codigos span')].map(s => s.textContent)")
            assert len(set(codigos)) == 10
            assert await p.evaluar("document.getElementById('b-seguir').disabled") is True      # «Ya los guardé» first
            # ---- the .txt is a real download of the browser
            await p.evaluar("document.getElementById('f-descarga').requestSubmit()")
            archivo = _esperar_archivo(carpeta, "codigos-recuperacion-fiberbudget.txt")
            assert archivo is not None and all(c.encode() in archivo for c in codigos)
            await p.evaluar("(document.getElementById('guardados').click(), true)")
            await p.esperar("document.getElementById('b-seguir').disabled === false", 5)
            await p.evaluar("document.getElementById('b-seguir').click()")
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            # ---- «Mi cuenta» shows it active with ten codes left
            await p.enviar("Page.navigate", url=base + "/cuenta")
            await p.esperar("document.getElementById('mfa-estado') && document.getElementById('mfa-estado').textContent === 'Activa'", 20)
            assert "10 códigos" in await p.evaluar("document.getElementById('mfa-restantes').textContent")
            assert await p.evaluar("document.getElementById('mfa-desactivar').hidden") is True       # the role requires it: it cannot be turned off
            # ---- sign out and in again: password, then the code of the application
            await p.enviar("Page.navigate", url=base + "/")
            await p.esperar("window.visor && window.visor.mapa && document.getElementById('menu-salir')", 40)
            await p.evaluar("document.getElementById('menu-salir').click()")
            await p.esperar("location.pathname === '/login'", 15)
            await _entrar(p, base)
            await p.esperar("location.pathname === '/mfa' && !document.getElementById('v-codigo').hidden", 30)
            await _escribir_y_enviar(p, "codigo", "f-codigo", "123456")
            await p.esperar("document.getElementById('error').textContent.includes('Le quedan 4')", 15)
            await _escribir_y_enviar(p, "codigo", "f-codigo", totp.at(time.time() + 30))
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            assert (await p.evaluar("window.pywebview.api.estado()"))["modo"] == "remoto"           # the session is a full one: the API answers
            # ---- a recovery code gets in too, with its warning, and only once
            await p.evaluar("document.getElementById('menu-salir').click()")
            await p.esperar("location.pathname === '/login'", 15)
            await _entrar(p, base)
            await p.esperar("location.pathname === '/mfa' && !document.getElementById('v-codigo').hidden", 30)
            await _escribir_y_enviar(p, "codigo", "f-codigo", codigos[0])
            await p.esperar("!document.getElementById('v-aviso').hidden", 20)
            assert await p.evaluar("document.getElementById('t-aviso').textContent") == "Te quedan 9 códigos de recuperación"
            await p.evaluar("document.getElementById('seguir-aviso').click()")
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            await p.evaluar("document.getElementById('menu-salir').click()")
            await p.esperar("location.pathname === '/login'", 15)
            await _entrar(p, base)
            await p.esperar("location.pathname === '/mfa' && !document.getElementById('v-codigo').hidden", 30)
            await _escribir_y_enviar(p, "codigo", "f-codigo", codigos[0])                            # the same recovery code again
            await p.esperar("document.getElementById('error').textContent.includes('no es correcto')", 15)

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def test_the_my_account_link_of_the_menu_opens_the_account_page(mundo):
    """The viewer cancels the click of every link (so nothing takes the person out of it): «Mi cuenta» is marked to navigate. It did nothing before."""
    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await _entrar(p, base)
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa && document.querySelector('.menu-sesion a[href=\"/cuenta\"]')", 40)
            await p.evaluar("document.querySelector('.menu-sesion a[href=\"/cuenta\"]').click()")
            await p.esperar("location.pathname === '/cuenta' && document.getElementById('quien')", 20)
            await p.esperar("document.getElementById('quien').textContent.includes('Ana')", 15)

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def test_the_planning_app_opens_with_the_session_and_without_a_key(mundo):
    """In the web version the session is the key: a person with the right role (editor, administrator, super administrator) opens /planificacion/ without typing any key;
    without a session it still asks for the key."""
    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/planificacion/")                          # nobody logged in: the key screen
            await p.esperar("document.readyState === 'complete' && !document.getElementById('pantalla-clave').hidden", 20)
            assert await p.evaluar("document.getElementById('app').hidden") is True
            await _entrar(p, base)
            await p.esperar("location.pathname === '/' && window.visor && window.visor.mapa", 40)
            await p.enviar("Page.navigate", url=base + "/planificacion/")                          # with the session: straight into the app
            await p.esperar("document.readyState === 'complete' && document.getElementById('app').hidden === false", 20)
            assert await p.evaluar("document.getElementById('pantalla-clave').hidden") is True

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))


def test_a_field_technician_signs_in_with_user_and_password_and_works_in_the_field_app_without_a_key(mundo, con_redes):
    """The technician's login sends him to the field app (not the map); it starts with the web session and no key; its menu offers «Cerrar sesión» and the crew app;
    without a session the app still shows the key screen, now with a link to the login."""
    from visor_rutas import auth as auth_
    auth_.crear_o_actualizar(con_redes, usuario="pedro", password=CLAVE, nombre="Pedro Técnico", rol="tecnico")

    async def correr(puerto):
        base = f"http://127.0.0.1:{puerto}"
        async with navegador() as p:
            await p.enviar("Page.navigate", url=base + "/campo/")                                  # nobody logged in: the key screen with the way to the login
            await p.esperar("document.readyState === 'complete' && !document.getElementById('pantalla-clave').hidden", 30)
            assert await p.evaluar("!!document.querySelector('#pantalla-clave a[href^=\"/login\"]')")
            await _entrar(p, base, "pedro")
            await p.esperar("location.pathname === '/campo/' && window.Campo && window.Campo.listo === true", 60)         # «/» sent him to the field app
            assert await p.evaluar("document.getElementById('app').hidden") is False
            assert await p.evaluar("document.getElementById('m-salir').querySelector('b').textContent") == "Cerrar sesión"
            assert await p.evaluar("document.getElementById('m-cuadrilla').hidden") is False
            assert await p.evaluar("localStorage.getItem('campo.clave')") is None                  # no key was ever typed or saved
            # the crew app also opens with the session
            await p.enviar("Page.navigate", url=base + "/cuadrilla/")
            await p.esperar("document.readyState === 'complete' && document.getElementById('app').hidden === false", 30)

    with servidor_real(mundo.app) as puerto:
        asyncio.run(correr(puerto))
