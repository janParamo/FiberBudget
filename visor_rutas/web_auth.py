"""Sesión de la versión web: pantalla de entrada, /auth/*, la cuenta de cada persona y el filtro que exige sesión en todo lo demás.

Rutas con su propia seguridad (no pasan por la sesión): /health, /visor/* (X-Visor-Key: el visor .exe y la app de campo), /presupuesto*, /origen
(X-API-Key de n8n), las páginas /campo, /cuadrilla y /planificacion (sus datos van por /visor/* con clave), la propia pantalla de entrada y /auth/login.
Todo lo demás (la página del visor, /api/*, la documentación) pide sesión: sin ella, las páginas mandan a /login y las llamadas responden 401.

Dos pasos (MFA, mfa.py y auth.py): la contraseña buena puede dar una sesión PENDIENTE de 5 minutos (solo abre /mfa y /auth/mfa/*); el filtro la trata como
«sin sesión» (las páginas van a /mfa, las llamadas reciben 401), así que no abre /api/*, el SSE, las descargas ni el visor.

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

from visor_rutas import auth, mfa
from visor_rutas.redes.db import DatosInvalidos, ErrorRedes, RedesNoDisponible, SinPermiso

log = logging.getLogger("web_auth")

PAGINAS = Path(__file__).resolve().parent / "paginas"
EXENTOS_EXACTOS = {"/health", "/login", "/auth/login", "/auth/recuperar", "/olvido", "/mfa", "/auth/estilo.css", "/auth/tema.css", "/auth/entrada.js", "/auth/logo.svg", "/auth/red.svg", "/favicon.ico", "/origen", "/campo", "/cuadrilla", "/planificacion"}
# Las páginas de la app de campo, de cuadrillas y de planificación son solo la «carcasa» (sus datos van por /visor/* con X-Visor-Key): quedan como estaban.
EXENTOS_PREFIJO = ("/visor/", "/presupuesto", "/campo/", "/cuadrilla/", "/planificacion/", "/auth/mfa/")      # /auth/mfa/*: each route checks its own session (full or pending)
PERMITIDOS_CON_CAMBIO_PENDIENTE = ("/cuenta", "/auth/")             # lo que se puede usar mientras hay que elegir contraseña nueva
router = APIRouter(tags=["sesión"])
_servicio: Any = None


def servicio() -> Any:
    """The network module's service (visor_api keeps the shared one); tests replace this function."""
    import visor_api
    return visor_api.servicio_redes()


def _cookie_segura() -> bool:
    return os.getenv("COOKIE_SEGURA", "").strip().lower() in ("1", "true", "si", "sí", "yes")


def _poner_cookie(respuesta: Response, token: str, estado: str = auth.COMPLETA) -> None:
    segundos = auth.SESION_HORAS * 3600 if estado == auth.COMPLETA else auth.PENDIENTE_MINUTOS * 60
    respuesta.set_cookie(auth.COOKIE, token, max_age=segundos, httponly=True, samesite="lax", secure=_cookie_segura(), path="/")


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
            usuario, pendiente = await anyio.to_thread.run_sync(lambda: servicio().con_conexion(lambda con: self._quien(con, token)))
        except (ErrorRedes, Exception) as exc:                     # noqa: BLE001 - without the database nobody can be identified
            log.error("Session check failed (%s)", type(exc).__name__)
            await self._responder(scope, receive, send, JSONResponse({"ok": False, "error": "unavailable", "detail": "El servidor no pudo verificar la sesión"}, status_code=503))
            return
        ruta = scope["path"]
        if usuario is None:
            await self._responder(scope, receive, send, self._sin_sesion(scope, pendiente))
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
    def _quien(con: Any, token: str | None) -> tuple[dict[str, Any] | None, bool]:
        """(user of the FULL session, whether the token belongs to a pending MFA session). A pending session is not a session here."""
        usuario = auth.usuario_de_sesion(con, token)
        if usuario is not None:
            return usuario, False
        return None, auth.sesion_para_mfa(con, token, (auth.PENDIENTE_MFA, auth.PENDIENTE_ENROLAMIENTO)) is not None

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

    def _sin_sesion(self, scope: dict, pendiente: bool = False) -> Response:
        if self._pide_pagina(scope):
            return RedirectResponse("/mfa" if pendiente else f"/login?next={quote(scope['path'])}", status_code=303)
        if pendiente:
            return JSONResponse({"ok": False, "error": "mfa_pendiente", "detail": "Falta completar la verificación en dos pasos"}, status_code=401)
        return JSONResponse({"ok": False, "error": "unauthorized", "detail": "Inicie sesión"}, status_code=401)

    @staticmethod
    async def _responder(scope: dict, receive: Any, send: Any, respuesta: Response) -> None:
        await respuesta(scope, receive, send)


# --------------------------------------------------------------------------- pantallas
def _pagina(nombre: str) -> HTMLResponse:
    """An entry screen; its data-mfa="?" says whether MFA is on (read on every request: the emergency switch needs no restart), for the security note of entrada.js."""
    html = (PAGINAS / nombre).read_text(encoding="utf-8").replace('data-mfa="?"', f'data-mfa="{1 if mfa.habilitado() else 0}"', 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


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


@router.get("/olvido", include_in_schema=False)
async def pantalla_olvido() -> Response:
    return _pagina("olvido.html")


def _servir_estatico(archivo: str, tipo: str) -> None:
    """Registers /auth/<archivo>: the style, the logo and the picture shared by the login, recovery, MFA and account screens (public: they are shown before there is a session)."""
    async def servir() -> Response:
        return Response((PAGINAS / archivo).read_bytes(), media_type=tipo, headers={"Cache-Control": "public, max-age=3600"})
    router.add_api_route(f"/auth/{archivo}", servir, methods=["GET"], include_in_schema=False)


for _archivo, _tipo in (("estilo.css", "text/css; charset=utf-8"), ("tema.css", "text/css; charset=utf-8"), ("entrada.js", "text/javascript; charset=utf-8"),
                        ("logo.svg", "image/svg+xml"), ("red.svg", "image/svg+xml")):
    _servir_estatico(_archivo, _tipo)


@router.get("/mfa", include_in_schema=False)
async def pantalla_mfa() -> Response:
    return _pagina("mfa.html")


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
    estado = fila.get("estado_sesion", auth.COMPLETA)
    respuesta = JSONResponse({"ok": True, "estado": estado, "usuario": auth.publico(fila) if estado == auth.COMPLETA else {"nombre": fila["nombre"], "usuario": fila.get("usuario")}})
    _poner_cookie(respuesta, token, estado)
    return respuesta


@router.post("/auth/recuperar", include_in_schema=False)
async def recuperar(request: Request) -> Response:
    """«Olvidé mi contraseña»: {usuario, codigo} checks a recovery code; {usuario, codigo, nueva} also sets the new password (the code is spent). Rate limited."""
    datos = await _json(request)
    if datos is None:
        return _error("Solicitud no válida", 415)
    usuario = str(datos.get("usuario") or "").strip().lower()[:64]
    try:
        mfa.limitar(usuario or "?", _ip(request), "recuperar")
        resultado = await anyio.to_thread.run_sync(lambda: servicio().con_conexion(
            lambda con: auth.recuperar_password(con, str(datos.get("usuario") or ""), datos.get("codigo"), datos.get("nueva"), ip=_ip(request))))
    except mfa.DemasiadasPeticiones as exc:
        return _error(str(exc), 429)
    except auth.EntradaRechazada as exc:
        return _error(str(exc), 401)
    except DatosInvalidos as exc:
        return _error("Revise los datos marcados", 422, errores=exc.errores)
    except RedesNoDisponible as exc:
        return _error(str(exc), 503)
    return JSONResponse({"ok": True, "cambiada": datos.get("nueva") is not None, **resultado})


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


@router.get("/auth/consultas", include_in_schema=False)
async def consultas(request: Request) -> Response:
    """The hourly queries to Google that this person has used and has left (the bar of «Mi cuenta» and of the menu)."""
    usuario = usuario_actual(request)
    if usuario is None:
        return _error("Inicie sesión", 401)
    import visor_api
    return JSONResponse({"ok": True, **visor_api.consumo_google(usuario)}, headers={"Cache-Control": "no-store"})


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


# --------------------------------------------------------------------------- /auth/mfa/*  (verificación en dos pasos)
def _mfa_error(exc: Exception) -> JSONResponse:
    """The JSON error of an MFA route. «reiniciar»: the pending session is gone, the screen goes back to the login (the dead cookie is removed)."""
    if isinstance(exc, auth.EntradaReiniciar):
        r = _error(str(exc), 401, reiniciar=True)
        _quitar_cookie(r)
        return r
    if isinstance(exc, mfa.SecretoIlegible):
        return _error(str(exc), 409, reenrolar=True)
    if isinstance(exc, mfa.CodigoIncorrecto):
        return _error(str(exc), 401)
    if isinstance(exc, mfa.DemasiadasPeticiones):
        return _error(str(exc), 429)
    if isinstance(exc, DatosInvalidos):
        return _error("Revise los datos marcados", 422, errores=exc.errores)
    if isinstance(exc, SinPermiso):
        return _error(str(exc), 403)
    if isinstance(exc, RedesNoDisponible):
        return _error(str(exc), 503)
    raise exc


async def _con(funcion: Any) -> Any:
    return await anyio.to_thread.run_sync(lambda: servicio().con_conexion(funcion))


async def _sesion_mfa(request: Request, estados: tuple[str, ...], accion: str) -> tuple[dict[str, Any], str, str] | JSONResponse:
    """(user, state, token) of the session of the cookie if it is in one of those states, with the rate limit of the MFA calls applied (per user and per IP);
    or the JSON error to answer."""
    token = request.cookies.get(auth.COOKIE)
    try:
        encontrada = await _con(lambda con: auth.sesion_para_mfa(con, token, estados))
        mfa.limitar(encontrada[0]["id"] if encontrada else None, _ip(request), accion)
    except Exception as exc:                                       # noqa: BLE001 - the answer for each kind is in _mfa_error
        return _mfa_error(exc)
    if encontrada is None:
        return _error("Inicie sesión", 401, reiniciar=True)
    return encontrada[0], encontrada[1], token or ""


@router.get("/auth/mfa/estado", include_in_schema=False)
async def mfa_estado(request: Request) -> Response:
    """What the MFA screen and the profile need: the state of the session (full / pending), whether MFA is active and mandatory and how many recovery codes remain."""
    token = request.cookies.get(auth.COOKIE)
    try:
        encontrada = await _con(lambda con: auth.sesion_para_mfa(con, token))
        if encontrada is None:
            return _error("Inicie sesión", 401, reiniciar=True)
        usuario, estado = encontrada
        activo = await _con(lambda con: mfa.esta_activo(con, usuario["id"]))
        restantes = await _con(lambda con: mfa.codigos_restantes(con, usuario["id"])) if activo else 0
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    return JSONResponse({"ok": True, "estado": estado, "habilitado": mfa.habilitado(), "activo": activo, "obligatorio": mfa.es_obligatorio(usuario["rol"]),
                         "restantes": restantes, "emisor": mfa.EMISOR,
                         "usuario": {"nombre": usuario["nombre"], "usuario": usuario.get("usuario"), "rol": usuario["rol"]}})


@router.post("/auth/mfa/verificar", include_in_schema=False)
async def mfa_verificar(request: Request) -> Response:
    """Step 2 of the login: the code of a «pendiente_mfa» session (TOTP of 6 digits or a recovery code). The answer carries a NEW cookie."""
    datos = await _json(request)
    sesion = await _sesion_mfa(request, (auth.PENDIENTE_MFA,), "verificar")
    if isinstance(sesion, JSONResponse):
        return sesion
    if datos is None:
        return _error("Solicitud no válida", 415)
    try:
        token, fila, info = await _con(lambda con: auth.verificar_segundo_paso(con, sesion[2], datos.get("codigo"), ip=_ip(request), agente=request.headers.get("user-agent")))
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    aviso = f"Te quedan {info['restantes']} códigos de recuperación" if info["metodo"] == "recuperacion" else None
    respuesta = JSONResponse({"ok": True, "usuario": auth.publico(fila), "metodo": info["metodo"], "restantes": info["restantes"], "aviso": aviso})
    _poner_cookie(respuesta, token)
    return respuesta


@router.post("/auth/mfa/enrolar", include_in_schema=False)
async def mfa_enrolar(request: Request) -> Response:
    """The QR, the secret in text and the otpauth URI to activate MFA (from the pending enrolment session or from the profile)."""
    sesion = await _sesion_mfa(request, (auth.COMPLETA, auth.PENDIENTE_ENROLAMIENTO), "enrolar")
    if isinstance(sesion, JSONResponse):
        return sesion
    try:
        datos = await _con(lambda con: mfa.iniciar_enrolamiento(con, sesion[0]))
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    return JSONResponse({"ok": True, **datos}, headers={"Cache-Control": "no-store"})


@router.post("/auth/mfa/confirmar", include_in_schema=False)
async def mfa_confirmar(request: Request) -> Response:
    """The person types a valid code: MFA is active and the 10 recovery codes come back (the only time). In a pending session 5 wrong codes close it."""
    datos = await _json(request)
    sesion = await _sesion_mfa(request, (auth.COMPLETA, auth.PENDIENTE_ENROLAMIENTO), "confirmar")
    if isinstance(sesion, JSONResponse):
        return sesion
    if datos is None:
        return _error("Solicitud no válida", 415)
    usuario, estado, token = sesion

    def hacer(con: Any) -> list[str]:
        try:
            return mfa.confirmar_enrolamiento(con, usuario, datos.get("codigo"), _ip(request))
        except mfa.CodigoIncorrecto:
            if estado == auth.PENDIENTE_ENROLAMIENTO:
                auth.fallo_de_codigo_pendiente(con, token, usuario, _ip(request), "activacion")        # counts, and raises with what is left
            raise
    try:
        codigos = await _con(hacer)
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    return JSONResponse({"ok": True, "codigos": codigos}, headers={"Cache-Control": "no-store"})


@router.post("/auth/mfa/continuar", include_in_schema=False)
async def mfa_continuar(request: Request) -> Response:
    """The person saved the codes (pending enrolment session): the full session is opened with a new cookie."""
    sesion = await _sesion_mfa(request, (auth.PENDIENTE_ENROLAMIENTO,), "continuar")
    if isinstance(sesion, JSONResponse):
        return sesion
    try:
        token, fila = await _con(lambda con: auth.continuar_tras_enrolar(con, sesion[2], ip=_ip(request), agente=request.headers.get("user-agent")))
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    respuesta = JSONResponse({"ok": True, "usuario": auth.publico(fila)})
    _poner_cookie(respuesta, token)
    return respuesta


@router.post("/auth/mfa/regenerar", include_in_schema=False)
async def mfa_regenerar(request: Request) -> Response:
    """New recovery codes (the old ones stop working). Asks for a valid TOTP code."""
    datos = await _json(request)
    sesion = await _sesion_mfa(request, (auth.COMPLETA,), "regenerar")
    if isinstance(sesion, JSONResponse):
        return sesion
    if datos is None:
        return _error("Solicitud no válida", 415)
    try:
        codigos = await _con(lambda con: mfa.regenerar_codigos(con, sesion[0], datos.get("codigo"), _ip(request)))
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    return JSONResponse({"ok": True, "codigos": codigos}, headers={"Cache-Control": "no-store"})


@router.post("/auth/mfa/desactivar", include_in_schema=False)
async def mfa_desactivar(request: Request) -> Response:
    """Turns MFA off (only roles that do not require it): asks for the password and a valid TOTP code."""
    datos = await _json(request)
    sesion = await _sesion_mfa(request, (auth.COMPLETA,), "desactivar")
    if isinstance(sesion, JSONResponse):
        return sesion
    if datos is None:
        return _error("Solicitud no válida", 415)
    try:
        await _con(lambda con: mfa.desactivar(con, sesion[0], datos.get("password"), datos.get("codigo"), _ip(request)))
    except Exception as exc:                                       # noqa: BLE001
        return _mfa_error(exc)
    return JSONResponse({"ok": True})


@router.post("/auth/mfa/descargar", include_in_schema=False)
async def mfa_descargar(request: Request) -> Response:
    """The recovery codes as a real file download (a form post of the screen, so the browser lists it in its downloads even over plain http).
    The server stores nothing: it gives back, as an attachment, the codes it receives (only lines in the XXXX-XXXX format, at most 10)."""
    from urllib.parse import parse_qs
    sesion = await _sesion_mfa(request, (auth.COMPLETA, auth.PENDIENTE_ENROLAMIENTO), "descargar")
    if isinstance(sesion, JSONResponse):
        return sesion
    campos = parse_qs((await request.body())[:4000].decode("utf-8", "ignore"))
    lineas = [l.strip() for l in (campos.get("codigos") or [""])[0].splitlines() if l.strip()]
    if not 1 <= len(lineas) <= mfa.CODIGOS_RECUPERACION or not all(mfa.es_formato_recuperacion(l) for l in lineas):
        return _error("Solicitud no válida", 422)
    cuerpo = ("Fiber Budget - codigos de recuperacion de " + str(sesion[0].get("usuario") or sesion[0]["nombre"]) + "\r\n"
              "Cada codigo sirve UNA sola vez. Guardelos en un lugar seguro (no en este equipo).\r\n\r\n" + "\r\n".join(lineas) + "\r\n")
    return Response(cuerpo, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="codigos-recuperacion-fiberbudget.txt"', "Cache-Control": "no-store"})
