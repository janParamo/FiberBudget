"""/visor/*: the desktop route viewer used from OTHER computers (remote mode), through the internal network.

The other PC has no databases, Google key or LibreOffice: its viewer (visor_rutas/remoto.py)
calls these endpoints and this PC computes everything with the very same code as the local
viewer. Every endpoint delegates to visor_rutas.ventana_web.Api (local mode), the class the
local viewer's page calls, so results are identical and no logic is duplicated.

Security (independent from n8n's SERVICE_API_KEY, which is never accepted here):
  - header X-Visor-Key; one key per person in .env:  VISOR_API_KEYS="jan:clave1,maria:clave2"
    (.env is re-read when it changes: adding or removing a person needs no restart);
  - VISOR_API_KEYS empty -> every /visor/* endpoint answers 404 (disabled);
  - VISOR_RATE_LIMIT_PER_HOUR (default 60) requests per person and hour on the endpoints that
    can call Google (ruta, estimacion, presupuesto) -> 429 when exceeded. The read-only network
    files (/visor/kmz/*, the "Lugares" panel) and the network design module (/visor/redes/*)
    need the key but do not count for the limit.
Everything they generate goes to output/visor (never budget_index.json). Each request is logged
with person, endpoint, coordinate and duration (never the key).
"""
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from fastapi import APIRouter, Depends, Header, HTTPException, Path as PathParam, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

log = logging.getLogger("visor_api")

VERSION = "1.0"
LIMITE_POR_DEFECTO = 60
PREFIJO_ARCHIVO = "remoto:"
RE_ARCHIVO = re.compile(r"^(?P<id>[^\\/:*?\"<>|\x00-\x1f]{1,200})\.(?P<ext>xlsx|pdf)$")

router = APIRouter(prefix="/visor", tags=["visor de rutas (remoto)"])


# --------------------------------------------------------------------------- claves y límite

_ENV = Path(__file__).resolve().parent / ".env"
# Values the process started with (config.py loaded .env into os.environ at import time).
_AL_INICIO = {nombre: os.environ.get(nombre) for nombre in ("VISOR_API_KEYS", "CAMPO_API_KEYS", "VISOR_RATE_LIMIT_PER_HOUR")}
_cache_env: dict[str, Any] = {"mtime": None, "valores": {}}
_cache_lock = threading.Lock()


def _valor(nombre: str, defecto: str) -> str:
    """Current value of a visor setting. The .env file is re-read when it changes, so adding or
    removing a person needs no restart. A value the process itself changed after start (a
    test, or `set` in the console before starting) wins over the file."""
    actual = os.environ.get(nombre)
    if actual != _AL_INICIO.get(nombre):
        return actual if actual is not None else defecto
    try:
        mtime = _ENV.stat().st_mtime
    except OSError:
        return actual if actual is not None else defecto
    with _cache_lock:
        if _cache_env["mtime"] != mtime:
            from dotenv import dotenv_values
            _cache_env["valores"] = dict(dotenv_values(_ENV))
            _cache_env["mtime"] = mtime
        valores = _cache_env["valores"]
    return valores.get(nombre) or defecto


def _claves(variable: str) -> dict[str, str]:
    """{key: person} from "jan:clave1,maria:clave2" (entries without ':' are ignored)."""
    claves: dict[str, str] = {}
    for entrada in _valor(variable, "").split(","):
        nombre, separador, clave = entrada.strip().partition(":")
        if separador and nombre.strip() and clave.strip():
            claves[clave.strip()] = nombre.strip()
    return claves


def claves_visor() -> dict[str, str]:
    """{key: person} from VISOR_API_KEYS="jan:clave1,maria:clave2": the viewer and every /visor/* endpoint."""
    return _claves("VISOR_API_KEYS")


def claves_campo() -> dict[str, str]:
    """{key: person} from CAMPO_API_KEYS="juan:clave1,pedro:clave2": the technicians' own keys. They open only the field app
    (/campo and /visor/campo/*); everything else of /visor/* (routes with Google, budgets, KMZ, networks) answers 401 to them."""
    return _claves("CAMPO_API_KEYS")


def limite_por_hora() -> int:
    try:
        return max(1, int(_valor("VISOR_RATE_LIMIT_PER_HOUR", str(LIMITE_POR_DEFECTO))))
    except ValueError:
        return LIMITE_POR_DEFECTO


class Limitador:
    """Sliding one-hour window per person (in memory: it restarts with the service)."""

    def __init__(self) -> None:
        self._consultas: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def registrar(self, persona: str, limite: int, ahora: float | None = None) -> None:
        ahora = time.time() if ahora is None else ahora
        with self._lock:
            consultas = self._consultas.setdefault(persona, deque())
            while consultas and ahora - consultas[0] >= 3600:
                consultas.popleft()
            if len(consultas) >= limite:
                espera = max(1, round((3600 - (ahora - consultas[0])) / 60))
                raise HTTPException(status_code=429, detail=(
                    f"Límite de {limite} consultas por hora alcanzado para {persona}; "
                    f"intente de nuevo en {espera} minuto{'s' if espera != 1 else ''}"))
            consultas.append(ahora)

    def reiniciar(self) -> None:
        with self._lock:
            self._consultas.clear()


limitador = Limitador()


def persona_de_sesion(request: Request) -> str | None:
    """«#id:N» for the web session of the cookie (the person logged in to the web version), or None. The same endpoints serve the viewer .exe (X-Visor-Key) and the browser."""
    token = request.cookies.get("fb_sesion")
    if not token:
        return None
    from visor_rutas import auth
    try:
        usuario = servicio_redes().con_conexion(lambda con: auth.usuario_de_sesion(con, token))
    except Exception as exc:                                    # noqa: BLE001 - without the database the session cannot be checked
        log.warning("Visor API: the web session could not be checked (%s)", type(exc).__name__)
        return None
    return f"#id:{usuario['id']}" if usuario else None


def persona_visor(request: Request, x_visor_key: str | None = Header(default=None)) -> str:
    """The person owning the X-Visor-Key, or the one of the web session (cookie) when no key is sent (401 otherwise); 404 when the remote viewer is disabled and there is no session. A deactivated user, and the roles «guest» and «prueba» outside what they
    may use, are refused (403): see `rol_de_persona` and `permitido`."""
    if not x_visor_key and (sesion := persona_de_sesion(request)):
        _revisar_rol(sesion, request.method, request.url.path)
        return sesion
    claves = claves_visor()
    if not claves:
        raise HTTPException(status_code=404, detail="Not Found")
    if x_visor_key:
        for clave, nombre in claves.items():
            if secrets.compare_digest(x_visor_key.encode("utf-8"), clave.encode("utf-8")):
                _revisar_rol(nombre, request.method, request.url.path)
                return nombre
    log.warning("Visor API: rejected request (bad or missing X-Visor-Key)")
    raise HTTPException(status_code=401, detail="X-Visor-Key no válida o ausente")


# --------------------------------------------------------------------------- roles limited on every endpoint: guest and prueba
_VISOR = "/visor"
# guest: the map, the routes and the budgets and nothing else (the methods of the network module have their own list: redes.api.PERMITIDOS_GUEST)
_GUEST = (
    ("GET", r"/(info|mufas|mufas_cerca|mufa/\d+|red/[\w-]+|kmz/(arbol|indice|capa/[^/]+|archivo/.+)|diagramas/buscar|diagrama/[0-9a-fA-F]+/(buscar|\d+)"
            r"|presupuestos(/[^/]+)?|archivo/[^/]+|pdf/carpetas|pdf/[^/]+|masivas/[^/]+|actualizacion(/paquete)?)"),
    ("POST", r"/(ruta|ruta_editada|estimacion|medicion|presupuesto|subidas(/[^/]+(/\d+|/fin))?|masivas/(leer|iniciar)|masivas/[^/]+/(cancelar|pdf|descargar)|pdf/convertir|pdf/[^/]+/descargar|redes/[a-z_]+)"),
    ("PUT", r"/presupuestos/[^/]+/excel"),
)
# prueba: everything that only reads, and calculating routes and budgets; nothing that writes (the writing methods of the network module are refused by redes.api.SOLO_LECTURA)
_PRUEBA = (
    ("GET", r"/.+"),
    ("POST", r"/(ruta|ruta_editada|estimacion|medicion|presupuesto|subidas(/[^/]+(/\d+|/fin))?|masivas/(leer|iniciar)|masivas/[^/]+/(cancelar|pdf|descargar)|pdf/convertir|pdf/[^/]+/descargar|fusion/redactar|redes/[a-z_]+)"),
)
_REGLAS_ROL = {"guest": _GUEST, "prueba": _PRUEBA}
_NOMBRE_ROL = {"guest": "guest", "prueba": "prueba (solo lectura)"}
TTL_ROL_S = 30
_roles: dict[str, tuple[float, str | None]] = {}
_roles_lock = threading.Lock()


def permitido(rol: str | None, metodo: str, ruta: str) -> bool:
    """True when the role may call that endpoint (`ruta` as it arrives, «/visor/…»). Only guest and prueba are limited here; the other roles are decided by the
    network module and by each function."""
    reglas = _REGLAS_ROL.get(rol or "")
    if reglas is None:
        return True
    sub = ruta[len(_VISOR):] if ruta.startswith(_VISOR) else ruta
    return any(metodo.upper() == m and re.fullmatch(patron, sub) for m, patron in reglas)


def rol_de_persona(persona: str) -> str | None:
    """The role of the person in the network module (cached for 30 s). None when the module is not configured (nothing is limited then). A deactivated user is refused (403);
    when the database cannot be asked and there is no earlier answer, 503."""
    ahora = time.monotonic()
    with _roles_lock:
        visto = _roles.get(persona)
    if visto and ahora - visto[0] < TTL_ROL_S:
        return visto[1]
    from visor_rutas.redes.db import ErrorRedes, RedesNoDisponible, SinPermiso
    try:
        rol: str | None = servicio_redes().rol_de(persona_visor=persona)
    except RedesNoDisponible:
        rol = None
    except SinPermiso as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except (ErrorRedes, Exception) as exc:                       # noqa: BLE001 - the database does not answer
        if visto:
            return visto[1]                                       # the last answer is better than refusing everybody
        log.warning("Visor API: the role of %s could not be read (%s: %s)", persona, type(exc).__name__, str(exc)[:120])
        raise HTTPException(status_code=503, detail="No se pudo comprobar su rol: intente de nuevo en un momento") from None
    with _roles_lock:
        _roles[persona] = (ahora, rol)
    return rol


def olvidar_roles() -> None:
    """The roles changed (or tests): the next request asks again."""
    with _roles_lock:
        _roles.clear()


def _revisar_rol(persona: str, metodo: str, ruta: str) -> None:
    rol = rol_de_persona(persona)
    if not permitido(rol, metodo, ruta):
        log.warning("Visor API: %s (%s) refused on %s %s", persona, rol, metodo, ruta)
        raise HTTPException(status_code=403, detail=f"Su rol ({_NOMBRE_ROL.get(rol or '', rol)}) no permite esto")


def _dueno(clave: str | None, claves: dict[str, str]) -> str | None:
    if clave:
        for esperada, nombre in claves.items():
            if secrets.compare_digest(clave.encode("utf-8"), esperada.encode("utf-8")):
                return nombre
    return None


def persona_de_campo(request: Request, x_visor_key: str | None = Header(default=None)) -> str:
    """The person of the key for the FIELD app: a technician's key (CAMPO_API_KEYS), a viewer key (VISOR_API_KEYS: whoever reviews the
    field work from the desktop viewer) or the web session (cookie). 404 when neither list has keys and there is no session; 401 for a wrong or missing key."""
    if not x_visor_key and (sesion := persona_de_sesion(request)):
        return sesion
    visor, campo = claves_visor(), claves_campo()
    if not visor and not campo:
        raise HTTPException(status_code=404, detail="Not Found")
    persona = _dueno(x_visor_key, campo) or _dueno(x_visor_key, visor)
    if persona:
        return persona
    log.warning("Visor API: rejected field request (bad or missing X-Visor-Key)")
    raise HTTPException(status_code=401, detail="X-Visor-Key no válida o ausente")


def contar_consulta(persona: str) -> None:
    """Counts one query (Google) of the person for the hourly limit. The super administrator has no limit (and is not counted)."""
    if rol_de_persona(persona) == "super_administrador":
        return
    limitador.registrar(persona, limite_por_hora())


def persona_limitada(persona: str = Depends(persona_visor)) -> str:
    """persona_visor plus the hourly limit (endpoints that can call Google Directions); the super administrator is not limited."""
    contar_consulta(persona)
    return persona


@contextmanager
def _registro(persona: str, endpoint: str, coordenada: str | None = None) -> Iterator[dict[str, Any]]:
    estado: dict[str, Any] = {"resultado": "ok"}
    inicio = time.monotonic()
    try:
        yield estado
    except Exception:
        estado["resultado"] = "error"
        raise
    finally:
        log.info("Visor API: persona=%s endpoint=%s coordenada=%s resultado=%s duracion=%.1fs",
                 persona, endpoint, coordenada or "-", estado["resultado"], time.monotonic() - inicio)


# --------------------------------------------------------------------------- Api local compartida

_api_local: Any = None
_api_lock = threading.Lock()


def api_local() -> Any:
    """The local viewer's Api (local mode), shared by every request: its Google route cache lets an
    estimate after /visor/ruta of the same coordinate reuse that route."""
    global _api_local
    with _api_lock:
        if _api_local is None:
            from visor_rutas.ventana_web import Api
            _api_local = Api()
        return _api_local


_servicio_redes: Any = None


def servicio_redes() -> Any:
    """Network design module (visor_rutas/redes), shared by every request (one DB connection)."""
    global _servicio_redes
    with _api_lock:
        if _servicio_redes is None:
            from visor_rutas.redes.api import ServicioRedes
            _servicio_redes = ServicioRedes.compartido()
        return _servicio_redes


def reiniciar() -> None:
    """Fresh Api and limits (tests; also harmless at runtime)."""
    global _api_local, _servicio_redes
    olvidar_roles()
    with _api_lock:
        _api_local = None
        if _servicio_redes is not None:
            _servicio_redes.cerrar()
        _servicio_redes = None
    limitador.reiniciar()


def _para_remoto(respuesta: dict[str, Any]) -> dict[str, Any]:
    """Budget results name server files: give the client an id ("remoto:<name>") instead."""
    resultado = respuesta.get("resultado")
    if isinstance(resultado, dict) and resultado.get("archivo"):
        resultado["id"] = Path(resultado["archivo"]).stem
        resultado["archivo"] = PREFIJO_ARCHIVO + resultado["id"]
        resultado["carpeta"] = None
    return respuesta


def _resultado_ok(respuesta: dict[str, Any], estado: dict[str, Any]) -> dict[str, Any]:
    if not respuesta.get("ok"):
        estado["resultado"] = f"sin resultado: {str(respuesta.get('error', ''))[:120]}"
    return respuesta


# --------------------------------------------------------------------------- endpoints

class RutaPedido(BaseModel):
    texto: str | None = Field(default=None, max_length=200)
    lat: float | None = None
    lon: float | None = None


class EstimacionPedido(BaseModel):
    lat: float
    lon: float
    metraje_final_m: float | None = Field(default=None, ge=0)
    # new poles marked as existing on the map (route metres)
    postes_existentes_m: list[float] | None = Field(default=None, max_length=1000)
    # route edited / drawn by hand ([[lat, lon], ...]) and poles added by hand: the budget uses them instead of Google's route
    ruta: list[list[float]] | None = Field(default=None, max_length=3000)
    postes_extra: int = Field(default=0, ge=0, le=1000)
    mufas_tocadas: int | None = Field(default=None, ge=0, le=100)      # mufas of the edited fusion route


class RutaEditadaPedido(BaseModel):
    lat: float | None = None
    lon: float | None = None
    puntos: list[list[float]] = Field(min_length=2, max_length=3000)
    postes_extra: int = Field(default=0, ge=0, le=1000)


class MedicionPedido(BaseModel):
    puntos: list[list[float]] = Field(min_length=2, max_length=500)
    con_total: bool = False


class PresupuestoPedido(BaseModel):
    campos: dict[str, Any]


@router.get("/info")
def info(persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """API version, Visio network date, base map and the budget form options."""
    api = api_local()
    configuracion = {k: v for k, v in api.configuracion().items()
                     if k not in ("modo", "local_disponible", "sin_configurar")}
    presupuesto = {k: v for k, v in api.presupuesto_config().items() if k not in ("ok", "carpeta")}
    return {"version": VERSION, "persona": persona, "fecha_red": api._fecha_red(),
            "configuracion": configuracion, "presupuesto": presupuesto}


@router.post("/ruta")
def ruta(pedido: RutaPedido, persona: str = Depends(persona_limitada)) -> dict[str, Any]:
    """Same as the local viewer's "Generar ruta": {"ok", "datos" (= calculo.calcular_ruta), "coordenada"}."""
    texto = pedido.texto if pedido.texto else (
        f"{pedido.lat}, {pedido.lon}" if pedido.lat is not None and pedido.lon is not None else "")
    with _registro(persona, "ruta", texto) as estado:
        return _resultado_ok(api_local().calcular(texto), estado)


@router.post("/ruta_editada")
def ruta_editada(pedido: RutaEditadaPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The route result for a route edited / drawn on the map. No Google: it does not count for the hourly limit."""
    primero = pedido.puntos[0]
    with _registro(persona, "ruta_editada", f"{primero[0]:.6f}, {primero[1]:.6f}") as estado:
        return _resultado_ok(_para_remoto(api_local().calcular_con_ruta(pedido.lat, pedido.lon, pedido.puntos, pedido.postes_extra)), estado)


class MasivasLeerPedido(BaseModel):
    nombre: str = Field(max_length=200)
    datos: str = Field(default="", max_length=25_000_000)          # the file in base64, or...
    subida_id: str | None = Field(default=None, max_length=60)      # ...the id of a finished upload by parts


class SubidaPedido(BaseModel):
    nombre: str = Field(max_length=200)
    tamano: int = Field(ge=1, le=100_000_000)


@router.post("/subidas")
def subida_iniciar(pedido: SubidaPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Starts the upload of a big file by parts (a whole KMZ): the id is then used by importing a KMZ or by the bulk coordinates. Nothing goes to disk."""
    from visor_rutas import subidas
    with _registro(persona, "subidas.iniciar"):
        try:
            return {"ok": True, "id": subidas.almacen.iniciar(pedido.nombre, pedido.tamano)}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}


@router.post("/subidas/{subida}/fin")
def subida_fin(subida: str = PathParam(pattern=r"^[A-Za-z0-9_-]{8,40}$"), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    from visor_rutas import subidas
    with _registro(persona, "subidas.fin"):
        try:
            return {"ok": True, **subidas.almacen.terminar(subida)}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}


@router.post("/subidas/{subida}/{numero}")
async def subida_parte(request: Request, subida: str = PathParam(pattern=r"^[A-Za-z0-9_-]{8,40}$"), numero: int = PathParam(ge=0, le=100_000),
                       persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Part `numero` of an upload: the bytes as the body of the request."""
    from visor_rutas import subidas
    datos = await request.body()
    with _registro(persona, "subidas.parte"):
        try:
            return {"ok": True, "recibido": subidas.almacen.parte(subida, numero, datos)}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}


class MasivasIniciarPedido(BaseModel):
    nombre: str = Field(max_length=200)
    puntos: list[dict[str, Any]] = Field(min_length=1, max_length=2000)
    comentario: str = Field(default="", max_length=20000)


@router.post("/masivas/leer")
def masivas_leer(pedido: MasivasLeerPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The coordinates of a file (Excel, CSV, Word, text), to review them before calculating. No Google."""
    with _registro(persona, "masivas.leer") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_leer(pedido.nombre, pedido.datos, pedido.subida_id)), estado)


@router.post("/masivas/iniciar")
def masivas_iniciar(pedido: MasivasIniciarPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Starts a batch on the server. Every point can ask Google for a route, so each valid point counts for the hourly limit of the person."""
    validos = sum(1 for p in pedido.puntos if p.get("incluir") and p.get("estado") == "ok")
    for _ in range(validos):
        contar_consulta(persona)
    with _registro(persona, "masivas.iniciar") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_iniciar(pedido.nombre, pedido.puntos, pedido.comentario)), estado)


@router.get("/masivas/{lote}")
def masivas_estado(lote: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), desde: int = Query(default=0, ge=0), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    with _registro(persona, "masivas.estado") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_estado(lote, desde)), estado)


@router.post("/masivas/{lote}/cancelar")
def masivas_cancelar(lote: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    with _registro(persona, "masivas.cancelar") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_cancelar(lote)), estado)


@router.post("/masivas/{lote}/pdf")
def masivas_pdf(lote: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), cuales: str = Query(default="ambos", pattern=r"^(aprobados|desaprobados|ambos)$"),
                persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Starts the PDF of the aprobados, the desaprobados or both of a finished batch (background; progress in the batch state)."""
    with _registro(persona, "masivas.pdf") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_pdf(lote, cuales)), estado)


@router.post("/masivas/{lote}/descargar")
def masivas_descargar(lote: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), tipo: str = Query(default="xlsx", pattern=r"^(xlsx|pdf)$"),
                      persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The budgets of a finished batch as a .zip (base64): the Excel files or, with tipo=pdf, the PDFs."""
    with _registro(persona, "masivas.descargar") as estado:
        return _resultado_ok(_para_remoto(api_local().masivas_descargar(lote, tipo)), estado)


class FusionPedido(BaseModel):
    plan: dict[str, Any]
    opciones: dict[str, Any] | None = None


@router.post("/fusion/redactar")
def fusion_redactar(pedido: FusionPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The fusion route plan with the text of each step written again."""
    with _registro(persona, "fusion_redactar") as estado:
        return _resultado_ok(_para_remoto(api_local().redactar_fusion(pedido.plan)), estado)


@router.post("/fusion/exportar")
def fusion_exportar(pedido: FusionPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Adds the fusion route as a strip to the workbook of fusion routes of the server."""
    with _registro(persona, "fusion_exportar") as estado:
        return _resultado_ok(_para_remoto(api_local().exportar_fusion(pedido.plan, pedido.opciones)), estado)


@router.post("/estimacion")
def estimacion(pedido: EstimacionPedido, persona: str = Depends(persona_limitada)) -> dict[str, Any]:
    """Approximate budget (business_rules visor_estimacion). Without metraje_final_m the route is
    computed first (cached: no second Google call for the same coordinate)."""
    coordenada = f"{pedido.lat:.6f}, {pedido.lon:.6f}"
    with _registro(persona, "estimacion", coordenada) as estado:
        api = api_local()
        metraje = pedido.metraje_final_m
        if metraje is None:
            calculo = api.calcular(coordenada)
            if not calculo.get("ok"):
                return _resultado_ok(calculo, estado)
            if calculo["datos"]["ruta"]["aproximada"]:
                return _resultado_ok({"ok": False, "error": "Sin ruta de Google no hay presupuesto aproximado"}, estado)
            metraje = calculo["datos"]["ruta"]["metraje_final_m"]
        return _resultado_ok(_para_remoto(api.estimar_presupuesto(pedido.lat, pedido.lon, metraje,
                                                                  pedido.postes_existentes_m, pedido.ruta, pedido.postes_extra,
                                                                  pedido.mufas_tocadas)), estado)


@router.post("/medicion")
def medicion_ruta(pedido: MedicionPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Metraje final (and with con_total the Excel total) of a line measured on the map. No Google: not limited."""
    primero = pedido.puntos[0]
    with _registro(persona, "medicion", f"{primero[0]:.6f}, {primero[1]:.6f}") as estado:
        return _resultado_ok(_para_remoto(api_local().medir_ruta(pedido.puntos, pedido.con_total)), estado)


@router.post("/presupuesto")
def presupuesto(pedido: PresupuestoPedido, persona: str = Depends(persona_limitada)) -> dict[str, Any]:
    """Full budget from the viewer form (TicketRequest validation); files in output/visor."""
    with _registro(persona, "presupuesto", str(pedido.campos.get("coordenada") or "")) as estado:
        return _resultado_ok(_para_remoto(api_local().generar_presupuesto(pedido.campos, _dueno={"persona_visor": persona})), estado)


@router.get("/tickets")
def tickets_pendientes(persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The open Kayako tickets that ask for a budget, with what the budget form needs (the server reads Kayako; read only)."""
    with _registro(persona, "tickets") as estado:
        return _resultado_ok(_para_remoto(api_local().tickets_pendientes()), estado)


@router.get("/tickets/carpeta/{carpeta}")
def tickets_de_carpeta(carpeta: str = PathParam(pattern=r"^[a-z0-9_]{1,40}$"), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The other folders of «Tickets» (incidencias masivas, instalaciones): every ticket of the department except the closed ones (the server reads Kayako; read only)."""
    with _registro(persona, f"tickets/{carpeta}") as estado:
        return _resultado_ok(_para_remoto(api_local().tickets_carpeta(carpeta)), estado)


@router.get("/tickets/{kayako_id}/historial")
def historial_del_ticket(kayako_id: int = PathParam(ge=1, le=2_000_000_000), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The comments and notes of a ticket of «Incidencias masivas» / «Instalaciones» (the server reads Kayako; read only)."""
    with _registro(persona, f"tickets/{kayako_id}/historial") as estado:
        return _resultado_ok(_para_remoto(api_local().ticket_historial(kayako_id)), estado)


def _carpeta_actualizaciones() -> Path:
    """Where the published viewer is (VisorRutas.zip + version.json): the folder `actualizaciones` of the project (a mounted folder in the container)."""
    return Path(os.getenv("VISOR_ACTUALIZACIONES_DIR") or Path(__file__).resolve().parent / "actualizaciones")


@router.get("/actualizacion")
def actualizacion_vigente(persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The newest version of the viewer (VisorRutas.exe) the server offers, so the viewer can update itself when it opens (visor_rutas/actualizador.py)."""
    from visor_rutas import actualizador
    publicada = actualizador.leer_publicada(_carpeta_actualizaciones())
    return {"ok": True, "disponible": publicada is not None, **(publicada or {})}


@router.get("/actualizacion/paquete")
def actualizacion_paquete(persona: str = Depends(persona_visor)) -> FileResponse:
    """The package (VisorRutas.zip) of the version that /visor/actualizacion offers."""
    from visor_rutas import actualizador
    carpeta = _carpeta_actualizaciones()
    if actualizador.leer_publicada(carpeta) is None:
        raise HTTPException(404, "No hay una actualización publicada")
    with _registro(persona, "actualizacion"):
        return FileResponse(carpeta / actualizador.ARCHIVO_PAQUETE, media_type="application/zip", filename=actualizador.ARCHIVO_PAQUETE)


class PdfPedido(BaseModel):
    archivos: list[str] = Field(default_factory=list, max_length=600)
    carpetas: list[str] = Field(default_factory=list, max_length=100)


@router.get("/pdf/carpetas")
def pdf_carpetas(persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The batch folders of the server's output/visor with their groups, for choosing which to convert to PDF."""
    with _registro(persona, "pdf.carpetas") as estado:
        return _resultado_ok(_para_remoto(api_local().pdf_carpetas()), estado)


@router.post("/pdf/convertir")
def pdf_convertir(pedido: PdfPedido, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Starts the PDF of budgets that already exist: Excel files ("remoto:<id>" as the history gives them) and/or batch folders (masivo_X[/aprobados])."""
    archivos = [(a[len(PREFIJO_ARCHIVO):] + ".xlsx") if a.startswith(PREFIJO_ARCHIVO) else a for a in pedido.archivos]
    with _registro(persona, "pdf.convertir") as estado:
        return _resultado_ok(_para_remoto(api_local().pdf_convertir(archivos, pedido.carpetas)), estado)


@router.get("/pdf/{trabajo}")
def pdf_estado(trabajo: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    with _registro(persona, "pdf.estado") as estado:
        return _resultado_ok(_para_remoto(api_local().pdf_estado(trabajo)), estado)


@router.post("/pdf/{trabajo}/descargar")
def pdf_descargar(trabajo: str = PathParam(pattern=r"^[0-9a-f-]{1,40}$"), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The PDFs of a finished conversion as a .zip (base64)."""
    with _registro(persona, "pdf.descargar") as estado:
        return _resultado_ok(_para_remoto(api_local().pdf_descargar(trabajo)), estado)


@router.get("/presupuestos")
def presupuestos(persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """History of the viewer budgets (output/visor) with ids instead of server paths."""
    respuesta = api_local().historial_presupuestos()
    for p in respuesta.get("presupuestos", []):
        p["id"] = Path(p["archivo"]).stem
        p["archivo"] = PREFIJO_ARCHIVO + p["id"]
    return respuesta


@router.get("/presupuestos/{id_}")
def presupuesto_guardado(id_: str = PathParam(max_length=200), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """One saved budget (summary of the Excel) for the result area of the remote viewer."""
    from visor_rutas import presupuesto_visor
    if RE_ARCHIVO.match(f"{id_}.xlsx") is None or id_ in (".", ".."):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    with _registro(persona, "presupuestos.abrir"):
        return _para_remoto(api_local().abrir_presupuesto_guardado(str(presupuesto_visor.carpeta_visor() / f"{id_}.xlsx")))


@router.put("/presupuestos/{id_}/excel")
async def presupuesto_excel_editado(request: Request, id_: str = PathParam(max_length=200), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """The Excel of a budget as the person edited it in their computer (the body of the request): it replaces the one of the server, so the sheets and the PDF (made here)
    come out with the changes. Only an Excel that already exists in output/visor and is a real budget Excel."""
    from starlette.concurrency import run_in_threadpool

    from visor_rutas import presupuesto_visor
    if RE_ARCHIVO.match(f"{id_}.xlsx") is None or id_ in (".", ".."):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    try:
        declarado = int(request.headers.get("content-length") or 0)
    except ValueError:
        declarado = 0
    if declarado > presupuesto_visor.MAX_EXCEL_BYTES:
        raise HTTPException(status_code=413, detail="El Excel es demasiado grande")
    cuerpo = await request.body()
    with _registro(persona, "presupuestos.excel"):
        try:
            xlsx = presupuesto_visor.archivo_del_visor(presupuesto_visor.carpeta_visor() / f"{id_}.xlsx", (".xlsx",))
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        api = api_local()

        def reemplazar() -> str:
            with api._lock_presupuesto:                                  # not while its PDF is being made
                return presupuesto_visor.reemplazar_excel(xlsx, cuerpo)
        try:
            version = await run_in_threadpool(reemplazar)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True, "version": version}


@router.get("/archivo/{nombre}")
def archivo(nombre: str = PathParam(max_length=210), persona: str = Depends(persona_visor)) -> FileResponse:
    """<id>.xlsx or <id>.pdf of a visor budget; only files inside output/visor."""
    from visor_rutas import presupuesto_visor
    encontrado = RE_ARCHIVO.match(nombre)
    if encontrado is None or encontrado["id"] in (".", ".."):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    with _registro(persona, f"archivo.{encontrado['ext']}"):
        try:
            xlsx = presupuesto_visor.archivo_del_visor(
                presupuesto_visor.carpeta_visor() / f"{encontrado['id']}.xlsx", (".xlsx",))
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Archivo no encontrado")
        if encontrado["ext"] == "xlsx":
            return FileResponse(xlsx, filename=xlsx.name,
                                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        respuesta = api_local().pdf_presupuesto(str(xlsx))
        if not respuesta.get("ok"):
            raise HTTPException(status_code=503, detail=respuesta.get("error") or "PDF no disponible")
        pdf = xlsx.with_suffix(".pdf")
        return FileResponse(pdf, filename=pdf.name, media_type="application/pdf")


@router.get("/diagramas/buscar")
def diagramas_buscar(texto: str = Query(default="", max_length=100), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Search a text in ALL the Visio diagrams (read-only)."""
    with _registro(persona, "diagramas.buscar"):
        return api_local().buscar_texto_diagramas(texto)


@router.get("/diagrama/{md5}/buscar")
def diagrama_buscar(md5: str = PathParam(pattern=r"^[0-9a-fA-F]{32}$"), texto: str = Query(default="", max_length=100),
                    persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Search inside one diagram (text or coordinate), read-only. Declared before «/diagrama/{md5}/{pagina}»: «buscar» is not a page."""
    with _registro(persona, "diagrama.buscar"):
        return api_local().buscar_en_diagrama(md5.lower(), texto)


@router.get("/diagrama/{md5}/{pagina}")
def diagrama(md5: str = PathParam(pattern=r"^[0-9a-fA-F]{32}$"), pagina: int = PathParam(ge=0, le=50),
             persona: str = Depends(persona_visor)) -> Response:
    """Visio diagram image: SVG (PNG if the SVG export fails), as in the local viewer."""
    from visor_rutas import fusion
    with _registro(persona, "diagrama"):
        try:
            if pagina == 0:
                imagen, formato = fusion.diagrama_mejor(md5)
            else:
                imagen, formato = fusion.diagrama_png(md5, pagina), "png"
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Diagrama no disponible (no está convertido en el servidor)")
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=f"Diagrama no disponible ({exc})")
        if imagen is None:
            raise HTTPException(status_code=503, detail="Diagrama no disponible (falta LibreOffice en el servidor)")
        tipo = "image/svg+xml" if formato == "svg" else "image/png"
        return Response(content=Path(imagen).read_bytes(), media_type=tipo)


@router.get("/red/{capa}")
def red(capa: str, oeste: float = Query(), sur: float = Query(), este: float = Query(), norte: float = Query(),
        zoom: int = Query(ge=0, le=25), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Network layer inside the visible map rectangle (read-only; does not count for the limit)."""
    return api_local().red(capa, oeste, sur, este, norte, zoom)


# --------------------------------------------------------------------------- red KMZ ("Lugares")
# Read-only files of the KMZ cache (visor_rutas/kmz_capas.py). They need the key but do not count
# for the hourly limit: turning layers on loads several of them. JSON goes gzip-compressed.

_gzip_cache: dict[tuple[str, float], bytes] = {}
_gzip_lock = threading.Lock()


def _archivo_gzip(archivo: Path, aceptar: str | None, media_type: str) -> Response:
    datos = archivo.read_bytes()
    if "gzip" not in (aceptar or "").lower():
        return Response(content=datos, media_type=media_type)
    clave = (str(archivo), archivo.stat().st_mtime)
    with _gzip_lock:
        comprimido = _gzip_cache.get(clave)
        if comprimido is None:
            import gzip
            comprimido = gzip.compress(datos, compresslevel=6)
            if len(_gzip_cache) > 400:
                _gzip_cache.clear()
            _gzip_cache[clave] = comprimido
    return Response(content=comprimido, media_type=media_type,
                    headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})


@router.get("/kmz/arbol")
def kmz_arbol(accept_encoding: str | None = Header(default=None), persona: str = Depends(persona_visor)) -> Response:
    """arbol.json of the network KMZ (imported first if the KMZ changed)."""
    from visor_rutas import kmz_capas
    with _registro(persona, "kmz.arbol"):
        try:
            kmz_capas.asegurar()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=f"Red KMZ no disponible en el servidor: {exc}")
        return _archivo_gzip(kmz_capas.CARPETA_DATOS / "arbol.json", accept_encoding, "application/json")


@router.get("/kmz/capa/{cid}")
def kmz_capa(cid: str = PathParam(pattern=r"^[0-9a-f]{12}$"), accept_encoding: str | None = Header(default=None),
             persona: str = Depends(persona_visor)) -> Response:
    """GeoJSON of one folder of the KMZ."""
    from visor_rutas import kmz_capas
    try:
        archivo = kmz_capas.archivo_capa(cid)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capa no encontrada")
    return _archivo_gzip(archivo, accept_encoding, "application/geo+json")


@router.get("/kmz/indice")
def kmz_indice(accept_encoding: str | None = Header(default=None), persona: str = Depends(persona_visor)) -> Response:
    """Names and description text of every element, per folder (search box)."""
    from visor_rutas import kmz_capas
    try:
        archivo = kmz_capas.archivo_indice()
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Índice no encontrado")
    return _archivo_gzip(archivo, accept_encoding, "application/json")


@router.get("/kmz/archivo/{relativa:path}")
def kmz_archivo(relativa: str = PathParam(max_length=200), persona: str = Depends(persona_visor)) -> FileResponse:
    """iconos/<name> or fotos/<name> of the KMZ cache (nothing else)."""
    from visor_rutas import kmz_capas
    try:
        archivo = kmz_capas.archivo_seguro(relativa)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    return FileResponse(archivo)


# --------------------------------------------------------------------------- módulo de redes

class RedesPedido(BaseModel):
    args: dict[str, Any] = Field(default_factory=dict)


@router.post("/redes/{metodo}")
def redes(metodo: str = PathParam(pattern=r"^[a-z_]{1,40}$"), pedido: RedesPedido | None = None,
          persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Network design module: the same ServicioRedes.llamar as the local viewer; the user is the
    person of the X-Visor-Key (never a name sent by the client). Does not count for the limit,
    except the methods that call Google (CON_LIMITE: the address search)."""
    from visor_rutas.redes.api import CON_LIMITE
    if metodo in CON_LIMITE:                     # address search calls Google
        contar_consulta(persona)
    with _registro(persona, f"redes.{metodo}") as estado:
        respuesta = servicio_redes().llamar(metodo, (pedido.args if pedido else {}), persona_visor=persona)
        if metodo in ("guardar_usuario", "estado_usuario"):
            olvidar_roles()                                      # a role changed: everybody's next request asks again
        return _resultado_ok(respuesta, estado)


@router.get("/mufas")
def mufas(texto: str = Query(default="", max_length=100), persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Mufa search box (read-only)."""
    return api_local().buscar_mufa(texto)


@router.get("/mufas_cerca")
def mufas_cerca(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180), radio_m: float = Query(default=300, ge=10, le=5000),
                persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """Mufas / nodes of the Visio around a coordinate, nearest first (read-only)."""
    return api_local().buscar_mufa_cerca(lat, lon, radio_m)


@router.get("/mufa/{nodo_id}")
def mufa(nodo_id: int, persona: str = Depends(persona_visor)) -> dict[str, Any]:
    """One searched mufa: diagrams, hilos, splitters... (read-only)."""
    return api_local().mufa(nodo_id)
