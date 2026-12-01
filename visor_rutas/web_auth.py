"""Sesión de la versión web: pantalla de entrada, /auth/*, la cuenta de cada persona y el filtro que exige sesión en todo lo demás.

Rutas con su propia seguridad (no pasan por la sesión): /health, /visor/* (X-Visor-Key: el visor .exe y la app de campo), /presupuesto*, /origen
(X-API-Key de n8n), las páginas /campo, /cuadrilla y /planificacion (sus datos van por /visor/* con clave), la propia pantalla de entrada y /auth/login.
Todo lo demás (la página del visor, /api/*, la documentación) pide sesión: sin ella, las páginas mandan a /login y las llamadas responden 401.

Cookie de sesión: httpOnly, SameSite=Lax, 8 horas. `Secure` solo con COOKIE_SEGURA=1 (cuando haya HTTPS). Las escrituras (POST) piden JSON, que un formulario
de otro sitio no puede enviar: con SameSite eso evita el CSRF.
"""
import json
import logging
import os
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import quote

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from visor_rutas import auth
from visor_rutas.redes.db import DatosInvalidos, ErrorRedes, RedesNoDisponible

log = logging.getLogger("web_auth")

PAGINAS = Path(__file__).resolve().parent / "paginas"
EXENTOS_EXACTOS = {"/health", "/login", "/auth/login", "/favicon.ico", "/origen", "/campo", "/cuadrilla", "/planificacion"}
# Las páginas de la app de campo, de cuadrillas y de planificación son solo la «carcasa» (sus datos van por /visor/* con X-Visor-Key): quedan como estaban.
EXENTOS_PREFIJO = ("/visor/", "/presupuesto", "/campo/", "/cuadrilla/", "/planificacion/")
PERMITIDOS_CON_CAMBIO_PENDIENTE = ("/cuenta", "/auth/")             # lo que se puede usar mientras hay que elegir contraseña nueva
router = APIRouter(tags=["sesión"])
_servicio: Any = None


def servicio() -> Any:
    """The network module's service (visor_api keeps the shared one); tests replace this function."""
    import visor_api
    return visor_api.servicio_redes()


def _cookie_segura() -> bool:
    return os.getenv("COOKIE_SEGURA", "").strip().lower() in ("1", "true", "si", "sí", "yes")


def _poner_cookie(respuesta: Response, token: str) -> None:
    respuesta.set_cookie(auth.COOKIE, token, max_age=auth.SESION_HORAS * 3600, httponly=True, samesite="lax", secure=_cookie_segura(), path="/")


def _quitar_cookie(respuesta: Response) -> None:
    respuesta.delete_cookie(auth.COOKIE, path="/", httponly=True, samesite="lax", secure=_cookie_segura())


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def es_exenta(ruta: str) -> bool:
    return ruta in EXENTOS_EXACTOS or ruta.startswith(EXENTOS_PREFIJO)


def usuario_actual(request: Request) -> dict[str, Any] | None:
    """The user the filter found (None in the exempt routes)."""
    return getattr(request.state, "usuario", None)


def _siguiente(valor: str | None) -> str:
    """Where to go after entering: only a path of this same site."""
    valor = (valor or "").strip()
    return valor if valor.startswith("/") and not valor.startswith("//") and "\\" not in valor else "/"


class SesionWeb:
    """ASGI filter: every route that is not exempt needs a valid session; it leaves the user in `request.state.usuario`."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or es_exenta(scope["path"]):
            await self.app(scope, receive, send)
            return
        token = self._token(scope)
        try:
            usuario = await anyio.to_thread.run_sync(lambda: servicio().con_conexion(lambda con: auth.usuario_de_sesion(con, token)))
        except (ErrorRedes, Exception) as exc:                     # noqa: BLE001 - without the database nobody can be identified
            log.error("Session check failed (%s)", type(exc).__name__)
            await self._responder(scope, receive, send, JSONResponse({"ok": False, "error": "unavailable", "detail": "El servidor no pudo verificar la sesión"}, status_code=503))
            return
        ruta = scope["path"]
        if usuario is None:
            await self._responder(scope, receive, send, self._sin_sesion(scope))
            return
        if usuario.get("cambiar_password") and not ruta.startswith(PERMITIDOS_CON_CAMBIO_PENDIENTE):
            if self._pide_pagina(scope):
                respuesta: Response = RedirectResponse("/cuenta", status_code=303)
            else:
                respuesta = JSONResponse({"ok": False, "error": "cambiar_password", "detail": "Debe elegir una contraseña nueva"}, status_code=403)
            await self._responder(scope, receive, send, respuesta)
            return
        scope.setdefault("state", {})["usuario"] = usuario
        await self.app(scope, receive, send)

    @staticmethod
    def _token(scope: dict) -> str | None:
        for nombre, valor in scope.get("headers", []):
            if nombre == b"cookie":
                try:
                    galleta = SimpleCookie(valor.decode("latin-1"))
                except Exception:                                  # noqa: BLE001
                    return None
                return galleta[auth.COOKIE].value if auth.COOKIE in galleta else None
        return None

    @staticmethod
    def _pide_pagina(scope: dict) -> bool:
        if scope["method"] != "GET":
            return False
        aceptar = next((v.decode("latin-1") for n, v in scope.get("headers", []) if n == b"accept"), "")
        return "text/html" in aceptar

    def _sin_sesion(self, scope: dict) -> Response:
        if self._pide_pagina(scope):
            return RedirectResponse(f"/login?next={quote(scope['path'])}", status_code=303)
        return JSONResponse({"ok": False, "error": "unauthorized", "detail": "Inicie sesión"}, status_code=401)

    @staticmethod
    async def _responder(scope: dict, receive: Any, send: Any, respuesta: Response) -> None:
        await respuesta(scope, receive, send)


# --------------------------------------------------------------------------- pantallas
def _pagina(nombre: str) -> HTMLResponse:
    return HTMLResponse((PAGINAS / nombre).read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@router.get("/login", include_in_schema=False)
async def pantalla_entrada(request: Request) -> Response:
    token = request.cookies.get(auth.COOKIE)
    if token:
        try:
            if await anyio.to_thread.run_sync(lambda: servicio().con_conexion(lambda con: auth.usuario_de_sesion(con, token))):
                return RedirectResponse(_siguiente(request.query_params.get("next")), status_code=303)
        except Exception:                                          # noqa: BLE001
            pass
    return _pagina("login.html")


@router.get("/cuenta", include_in_schema=False)
async def pantalla_cuenta() -> Response:
    return _pagina("cuenta.html")


# --------------------------------------------------------------------------- /auth/*
async def _json(request: Request) -> dict[str, Any] | None:
    """The JSON body (an object), or None. Only application/json is accepted: a form of another site cannot send that."""
    if "application/json" not in request.headers.get("content-type", ""):
        return None
    try:
        cuerpo = json.loads((await request.body()) or b"{}")
    except ValueError:
        return None
    return cuerpo if isinstance(cuerpo, dict) else None


def _error(mensaje: str, estado: int, **extra: Any) -> JSONResponse:
    return JSONResponse({"ok": False, "error": mensaje, **extra}, status_code=estado)


@router.post("/auth/login", include_in_schema=False)
async def entrar(request: Request) -> Response:
    datos = await _json(request)
    if datos is None:
        return _error("Solicitud no válida", 415)
    try:
        token, fila = await anyio.to_thread.run_sync(lambda: servicio().con_conexion(
            lambda con: auth.entrar(con, str(datos.get("usuario") or ""), datos.get("password"), ip=_ip(request), agente=request.headers.get("user-agent"))))
    except auth.EntradaRechazada as exc:
        return _error(str(exc), 401)
    except RedesNoDisponible as exc:
        return _error(str(exc), 503)
    respuesta = JSONResponse({"ok": True, "usuario": auth.publico(fila)})
    _poner_cookie(respuesta, token)
    return respuesta


@router.post("/auth/logout", include_in_schema=False)
async def salir(request: Request) -> Response:
    token = request.cookies.get(auth.COOKIE)
    try:
        await anyio.to_thread.run_sync(lambda: servicio().con_conexion(lambda con: auth.salir(con, token, _ip(request))))
    except Exception as exc:                                       # noqa: BLE001 - the cookie goes anyway
        log.warning("Logout: the session was not removed from the database (%s)", type(exc).__name__)
    respuesta = JSONResponse({"ok": True})
    _quitar_cookie(respuesta)
    return respuesta


@router.get("/auth/yo", include_in_schema=False)
async def quien_soy(request: Request) -> Response:
    return JSONResponse({"ok": True, "usuario": auth.publico(usuario_actual(request) or {})} if usuario_actual(request) else {"ok": False}, status_code=200 if usuario_actual(request) else 401)


@router.post("/auth/cambiar_password", include_in_schema=False)
async def cambiar_password(request: Request) -> Response:
    usuario = usuario_actual(request)
    datos = await _json(request)
    if usuario is None:
        return _error("Inicie sesión", 401)
    if datos is None:
        return _error("Solicitud no válida", 415)
    try:
        token = await anyio.to_thread.run_sync(lambda: servicio().con_conexion(
            lambda con: auth.cambiar_password(con, usuario, datos.get("actual"), datos.get("nueva"), ip=_ip(request))))
    except DatosInvalidos as exc:
        return _error("Revise los datos marcados", 422, errores=exc.errores)
    respuesta = JSONResponse({"ok": True})
    _poner_cookie(respuesta, token)
    return respuesta
