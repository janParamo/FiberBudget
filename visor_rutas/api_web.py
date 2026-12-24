"""La interfaz web: POST /api/<método>, la página del visor en «/» y sus archivos en «/estatico/».

El visor de escritorio llama a `window.pywebview.api.<método>(...)`. En el navegador el adaptador (web/adaptador_web.js) ofrece ese mismo objeto y manda cada llamada a
`POST /api/<método>` con {"args": [...]}. Aquí se contesta con la MISMA lógica del visor (visor_rutas/ventana_web.Api, una sola instancia compartida), sin cambiar resultados.

Seguridad:
  - Solo se puede llamar lo que está en METODOS_WEB (lista blanca explícita, cada método con los roles que lo pueden usar). Lo demás responde 404: no hay `getattr` sobre lo que
    escribe el cliente; los métodos se resuelven UNA vez, al cargar el módulo, a partir de los nombres de la lista.
  - Todo exige sesión (el filtro de web_auth.py): sin ella, 401.
  - El estado de cada persona (preferencias, subidas, lotes, trabajos de PDF) se guarda por usuario: nadie ve ni toca lo de otro (un administrador ve y cancela los lotes ajenos).
  - Las rutas (ruta de Google, presupuestos) respetan el límite por hora de cada persona, salvo el super administrador, como en /visor/*.
  - Lo que en el escritorio abría un diálogo de Windows (guardar como, elegir carpeta...) se resuelve en el navegador: el servidor devuelve el archivo y el adaptador lo descarga.

Métodos que NO están (404): configuracion_visor, probar_conexion, guardar_configuracion (servidor y clave: no aplican en la web), pdf_elegir (explorador de archivos del equipo),
abrir_excel, abrir_carpeta, pdf_abrir_carpeta, masivas_abrir_carpeta (abrían el Explorador de Windows: se usa «Descargar»), abrir_ventana, cerrar_ventana, copiar,
guardar_archivo, campo_escuchar, campo_detener (los resuelve el navegador: pestañas, portapapeles, descarga y eventos del servidor).
"""
import base64
import inspect
import io
import json
import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from psycopg.types.json import Jsonb

import visor_api
from visor_rutas import auth, presupuesto_visor
from visor_rutas.redes.api import ServicioRedes

log = logging.getLogger("api_web")

WEB = Path(__file__).resolve().parent / "web"
MAX_ESTADO = 2_000_000                       # bytes of one preference / layer state
MAX_IMAGEN = 25 * 1024 * 1024
router = APIRouter(tags=["interfaz web"])

# --------------------------------------------------------------------------- quién puede qué
TODOS = frozenset({"super_administrador", "administrador", "editor", "lector", "guest", "prueba"})
PERSONAL = frozenset({"super_administrador", "administrador", "editor", "lector"})           # staff: not guest, not prueba, not the technicians
CON_PRUEBA = PERSONAL | {"prueba"}
# «tecnico» (field crew) is in none of them: it only uses the field app (/campo)


@dataclass(frozen=True)
class Metodo:
    roles: frozenset[str]
    google: bool = False                     # it can ask Google for a route: counts for the hourly limit of the person
    propio: bool = False                     # implemented here (needs the user), not a plain call of ventana_web.Api
    auditar: str | None = None               # action written to redes.auditoria when it works


METODOS_WEB: dict[str, Metodo] = {
    # --- the map and its layers
    "estado": Metodo(TODOS, propio=True), "red": Metodo(TODOS), "configuracion": Metodo(TODOS), "presupuesto_config": Metodo(TODOS), "nodos_lista": Metodo(TODOS),
    "kmz_arbol": Metodo(TODOS), "kmz_progreso": Metodo(TODOS), "kmz_capa": Metodo(TODOS), "kmz_indice": Metodo(TODOS), "kmz_foto": Metodo(TODOS),
    "buscar_mufa": Metodo(TODOS), "buscar_mufa_cerca": Metodo(TODOS), "mufa": Metodo(TODOS), "buscar_en_diagrama": Metodo(TODOS),
    "buscar_texto_diagramas": Metodo(TODOS), "diagrama": Metodo(TODOS),
    # --- this person's preferences
    "preferencias": Metodo(TODOS, propio=True), "guardar_preferencias": Metodo(TODOS, propio=True),
    "capas_estado": Metodo(TODOS, propio=True), "guardar_capas_estado": Metodo(TODOS, propio=True),
    # --- routes and budgets
    "calcular": Metodo(TODOS, google=True), "calcular_con_ruta": Metodo(TODOS, google=True), "estimar_presupuesto": Metodo(TODOS, google=True),
    "medir_ruta": Metodo(TODOS), "reglas_metraje": Metodo(TODOS), "generar_presupuesto": Metodo(TODOS, google=True, propio=True, auditar="presupuesto_generado"),
    "subir_excel_editado": Metodo(TODOS - {"prueba"}, auditar="excel_editado_subido"),            # the role «prueba» only reads
    "historial_presupuestos": Metodo(TODOS), "abrir_presupuesto_guardado": Metodo(TODOS), "hoja_excel": Metodo(TODOS), "pdf_presupuesto": Metodo(TODOS),
    "bom_abrir": Metodo(TODOS), "bom_guardar": Metodo(TODOS - {"prueba"}, auditar="bom_editado"), "bom_mapa": Metodo(TODOS), "bom_pdf": Metodo(TODOS),   # the BOM format of a budget
    "guardar_como": Metodo(TODOS, propio=True), "preparar_descarga": Metodo(TODOS, propio=True),
    "redactar_fusion": Metodo(CON_PRUEBA), "exportar_fusion": Metodo(PERSONAL),
    # --- uploads, bulk coordinates and PDFs (each person's own)
    "subir_iniciar": Metodo(TODOS), "subir_parte": Metodo(TODOS), "subir_fin": Metodo(TODOS, auditar="archivo_subido"),
    "masivas_leer": Metodo(TODOS), "masivas_iniciar": Metodo(TODOS, google=True, auditar="lote_iniciado"), "masivas_estado": Metodo(TODOS),
    "masivas_cancelar": Metodo(TODOS), "masivas_pdf": Metodo(TODOS), "masivas_descargar": Metodo(TODOS),
    "pdf_carpetas": Metodo(TODOS), "pdf_convertir": Metodo(TODOS), "pdf_estado": Metodo(TODOS), "pdf_descargar": Metodo(TODOS),
    # --- the network module (it checks the role of each of its own operations) and the other windows
    "redes": Metodo(TODOS, propio=True),
    "guardar_imagen": Metodo(PERSONAL, propio=True),
    "tickets_pendientes": Metodo(PERSONAL), "tickets_carpeta": Metodo(PERSONAL), "ticket_buscar": Metodo(PERSONAL), "ticket_historial": Metodo(PERSONAL),
    "ticket_estados": Metodo(PERSONAL), "ticket_adjuntos": Metodo(PERSONAL), "ticket_indicadores": Metodo(PERSONAL, propio=True), "ticket_adjunto": Metodo(PERSONAL, propio=True),
    "planificacion_acceso": Metodo(PERSONAL, propio=True), "mis_consultas": Metodo(TODOS, propio=True),
}

# operations of the network module that go to the audit table (who did it and when); the edits of the network itself are already in redes.historial
REDES_AUDITADAS = {"subir_kmz_red", "visio_subir", "visio_actualizar", "importar_kmz_red", "incorporar_kmz_red", "importar_lugares_kmz", "aplicar_importacion_kmz",
                   "publicar_importacion_kmz", "revertir_importacion_kmz", "restaurar_respaldo", "restaurar_proyecto", "crear_respaldo", "borrar_kmz", "aplicar_lugares_a_red"}                                     # (the user operations write their own audit entries)


_DE_LA_API: dict[str, Callable[..., Any]] = {}


def _de_la_api() -> dict[str, Callable[..., Any]]:
    """The functions behind the whitelist, found ONCE (the first call), from the names of the list and never from a name that comes from a request.
    ventana_web is imported here, not at the top: the desktop viewer imports ventana_web first, and main (which loads this module) imports it too."""
    if not _DE_LA_API:
        from visor_rutas.ventana_web import Api
        for nombre, spec in METODOS_WEB.items():
            if not spec.propio:
                _DE_LA_API[nombre] = getattr(Api, nombre)            # AttributeError if the list names something that does not exist (the tests check it)
    return _DE_LA_API


def a_json(valor: Any) -> Any:
    from visor_rutas.ventana_web import a_json as convertir
    return convertir(valor)


def _parametros_publicos(funcion: Callable[..., Any]) -> list[inspect.Parameter]:
    return [p for p in list(inspect.signature(funcion).parameters.values())[1:] if not p.name.startswith("_")]


# --------------------------------------------------------------------------- lo que es de cada persona
def _quien(usuario: dict[str, Any]) -> dict[str, Any]:
    return {"id": usuario["id"], "admin": usuario["rol"] in ("super_administrador", "administrador")}


def _servicio() -> ServicioRedes:
    return ServicioRedes.compartido()


def _leer_preferencia(usuario: dict[str, Any], clave: str) -> Any:
    fila = _servicio().con_conexion(lambda con: con.execute("SELECT valor FROM redes.preferencias_usuario WHERE usuario_id = %s AND clave = %s", (usuario["id"], clave)).fetchone())
    return fila["valor"] if fila else None                                # no row: the page's defaults


def _guardar_preferencia(usuario: dict[str, Any], clave: str, valor: Any) -> dict[str, Any]:
    if len(json.dumps(valor, ensure_ascii=False, separators=(",", ":"))) > MAX_ESTADO:
        return {"ok": False, "error": "Datos demasiado grandes"}
    _servicio().con_conexion(lambda con: con.execute(
        "INSERT INTO redes.preferencias_usuario (usuario_id, clave, valor) VALUES (%s, %s, %s) "
        "ON CONFLICT (usuario_id, clave) DO UPDATE SET valor = EXCLUDED.valor, actualizado_en = now()", (usuario["id"], clave, Jsonb(valor))))
    return {"ok": True}


def _preferencias(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    datos = _leer_preferencia(usuario, "preferencias")
    return {"ok": True, "preferencias": datos if isinstance(datos, dict) else {}}


def _guardar_preferencias(usuario: dict[str, Any], api: Any, cambios: Any) -> dict[str, Any]:
    if not isinstance(cambios, dict):
        return {"ok": False, "error": "Preferencias no válidas"}
    actuales = _leer_preferencia(usuario, "preferencias")
    return _guardar_preferencia(usuario, "preferencias", {**(actuales if isinstance(actuales, dict) else {}), **cambios})


def _capas_estado(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    return {"ok": True, "estado": _leer_preferencia(usuario, "capas")}


def _guardar_capas_estado(usuario: dict[str, Any], api: Any, estado: Any) -> dict[str, Any]:
    return _guardar_preferencia(usuario, "capas", estado if isinstance(estado, dict) else {})


def _redes(usuario: dict[str, Any], api: Any, metodo: Any, args: Any = None) -> dict[str, Any]:
    """The network module as this person (their role decides what each operation may do)."""
    try:
        return a_json(_servicio().llamar(str(metodo or ""), args if args is not None else {}, usuario_id=usuario["id"]))
    except Exception as exc:                                              # noqa: BLE001
        log.exception("Web: network module call %s failed", metodo)
        return {"ok": False, "error": f"Error inesperado en el módulo de redes ({type(exc).__name__}). Detalle en el log."}


def _generar_presupuesto(usuario: dict[str, Any], api: Any, campos: Any) -> dict[str, Any]:
    """The budget of the form. Its route goes to the Mis lugares of this person and «Elaborado por» carries their full name."""
    return api.generar_presupuesto(campos, _dueno={"usuario_id": usuario["id"], "nombre": usuario.get("nombre") or ""})


# --------------------------------------------------------------------------- descargas
# What the page «saves» (Excel, PDF, images, backups) is kept here for a few minutes and downloaded from /descargas/<token> as a NORMAL file (Content-Disposition:
# attachment): the browser lists it in its downloads. A file made in the page with a blob did not always reach the downloads of the browser on a plain-http address.
TTL_DESCARGA_S = 600
MAX_DESCARGAS_POR_PERSONA = 20
MAX_BYTES_DESCARGAS = 300 * 1024 * 1024
_descargas: dict[str, dict[str, Any]] = {}
_candado_descargas = threading.Lock()


def _limpiar_descargas(ahora: float) -> None:
    for token in [t for t, d in _descargas.items() if ahora - d["creada"] > TTL_DESCARGA_S]:
        del _descargas[token]


def _descarga(usuario: dict[str, Any], nombre: str, tipo: str, crudo: bytes) -> dict[str, Any]:
    """Keeps the file for this person and answers with its address; the adapter makes the browser go to it."""
    if not crudo:
        return {"ok": False, "error": "El archivo está vacío"}
    ahora = time.time()
    with _candado_descargas:
        _limpiar_descargas(ahora)
        propias = sorted((t for t, d in _descargas.items() if d["dueno"] == usuario["id"]), key=lambda t: _descargas[t]["creada"])
        for viejo in propias[:max(0, len(propias) - MAX_DESCARGAS_POR_PERSONA + 1)]:
            del _descargas[viejo]
        while _descargas and sum(len(d["crudo"]) for d in _descargas.values()) + len(crudo) > MAX_BYTES_DESCARGAS:
            del _descargas[min(_descargas, key=lambda t: _descargas[t]["creada"])]
        token = uuid.uuid4().hex
        _descargas[token] = {"dueno": usuario["id"], "nombre": nombre, "tipo": tipo, "crudo": crudo, "creada": ahora}
    return {"ok": True, "descarga": {"nombre": nombre, "tipo": tipo, "url": f"/descargas/{token}"}, "ruta": nombre}


TIPOS_ARCHIVO = {"kmz": "application/vnd.google-earth.kmz", "geojson": "application/geo+json", "json": "application/json", "sql": "application/sql",
                 "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip": "application/zip"}
MAX_ARCHIVO_PREPARADO = 60 * 1024 * 1024


def _preparar_descarga(usuario: dict[str, Any], api: Any, nombre: Any, datos: Any, tipo: Any) -> dict[str, Any]:
    """A file the page made (a KMZ / GeoJSON export, a backup, a zip): base64 in, a download address out. Only the types of the network module."""
    if tipo not in TIPOS_ARCHIVO:
        return {"ok": False, "error": "Tipo de archivo no permitido"}
    try:
        crudo = base64.b64decode(str(datos or ""), validate=False)
    except ValueError:
        return {"ok": False, "error": "El archivo no es válido"}
    if len(crudo) > MAX_ARCHIVO_PREPARADO:
        return {"ok": False, "error": "El archivo es demasiado grande"}
    limpio = _nombre_seguro(nombre, "archivo")
    sufijo = f".{tipo}"
    return _descarga(usuario, limpio if limpio.lower().endswith(sufijo) else limpio + sufijo, TIPOS_ARCHIVO[tipo], crudo)


def _nombre_seguro(nombre: Any, defecto: str) -> str:
    limpio = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", str(nombre or "")).strip()[:120]
    return limpio or defecto


def _guardar_como(usuario: dict[str, Any], api: Any, archivo: Any, tipo: Any = "xlsx") -> dict[str, Any]:
    """«Guardar Excel / PDF como…»: the file of the visor's folder, to be downloaded by the browser."""
    try:
        if tipo in ("pdf", "bom"):
            r = (api.pdf_presupuesto if tipo == "pdf" else api.bom_pdf)(str(archivo))
            if not r.get("ok"):
                return r
            return _descarga(usuario, r["nombre"], "application/pdf", base64.b64decode(r["base64"]))
        xlsx = presupuesto_visor.archivo_del_visor(str(archivo), (".xlsx",))
        return _descarga(usuario, xlsx.name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", xlsx.read_bytes())
    except FileNotFoundError as exc:
        return {"ok": False, "error": str(exc)}


def _guardar_imagen(usuario: dict[str, Any], api: Any, nombre: Any, datos: Any, tipo: Any = "png") -> dict[str, Any]:
    """Export of a diagram / mufa / zone: the page sends the PNG; it is returned as PNG, or as a one-page PDF."""
    try:
        crudo = base64.b64decode(str(datos or "").split(",", 1)[-1], validate=False)
        if not crudo.startswith(b"\x89PNG") or len(crudo) > MAX_IMAGEN:
            return {"ok": False, "error": "La imagen del diagrama no es válida"}
        limpio = _nombre_seguro(nombre, "Diagrama logico")
        if tipo != "pdf":
            return _descarga(usuario, limpio + ".png", "image/png", crudo)
        from PIL import Image
        salida = io.BytesIO()
        with Image.open(io.BytesIO(crudo)) as imagen:
            hoja = Image.new("RGB", imagen.size, "white")
            hoja.paste(imagen, mask=imagen.convert("RGBA").split()[-1])
            hoja.save(salida, "PDF", resolution=150, title=limpio)
        return _descarga(usuario, limpio + ".pdf", "application/pdf", salida.getvalue())
    except Exception as exc:                                              # noqa: BLE001
        log.exception("Web: image export failed")
        return {"ok": False, "error": f"No se pudo exportar ({type(exc).__name__}: {exc})"}


def _estado(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    """The status bar. The files of the budgets and batches are on the server, as in the «remote» mode of the desktop viewer: the page then offers «Descargar» (not «Abrir carpeta»)."""
    r = dict(api.estado())
    if r.get("ok"):
        r.update(modo="remoto", servidor="servidor interno")
    return r


def _planificacion_acceso(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    """The planning app is of this same server: no address and no key, the session of the browser is the key."""
    return {"ok": True, "url": "", "clave": "", "modo": "web"}


def _ticket_indicadores(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    """The panel of indicators of «Tickets»: the numbers from Kayako (each with its own error if it could not be read) and the ones of this program (budgets made in the web by each
    person, activities passed to planning). The web part comes even when Kayako cannot be read."""
    from visor_rutas.redes import indicadores_web
    kayako_r = api.ticket_indicadores_kayako()
    try:
        web = a_json(_servicio().con_conexion(indicadores_web.resumen))
    except Exception as exc:                                              # noqa: BLE001
        log.warning("Web: the indicators of the program could not be read (%s)", type(exc).__name__)
        web = None
    return {"ok": True, "kayako": kayako_r.get("kayako") if kayako_r.get("ok") else None, "kayako_error": None if kayako_r.get("ok") else kayako_r.get("error"), "web": web}


def _ticket_adjunto(usuario: dict[str, Any], api: Any, kayako_id: Any, adjunto_id: Any) -> dict[str, Any]:
    """An attachment of a ticket of the folders (the PDF of a closed budget...), put together from Kayako's database and handed to the browser as a download."""
    from visor_rutas import kayako
    try:
        numero, adjunto = int(kayako_id), int(adjunto_id)
    except (TypeError, ValueError):
        return {"ok": False, "error": "Archivo no válido"}
    if not kayako.configurada():
        return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
    try:
        nombre, crudo = kayako.adjunto_contenido(numero, adjunto)
    except KeyError:
        return {"ok": False, "error": "Ese archivo no es de un ticket de las carpetas de Tickets"}
    except (FileNotFoundError, ValueError) as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:                                              # noqa: BLE001
        log.warning("Web: an attachment of Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
        from visor_rutas.ventana_web import _motivo_kayako
        return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)})"}
    seguro = _nombre_seguro(nombre, "adjunto")
    tipo = "application/pdf" if nombre.lower().endswith(".pdf") else "application/octet-stream"
    return _descarga(usuario, seguro if "." in seguro else (seguro + (".pdf" if tipo == "application/pdf" else "")), tipo, crudo)


def _mis_consultas(usuario: dict[str, Any], api: Any) -> dict[str, Any]:
    return {"ok": True, **visor_api.consumo_google(usuario)}


PROPIOS: dict[str, Callable[..., dict[str, Any]]] = {
    "ticket_indicadores": _ticket_indicadores, "ticket_adjunto": _ticket_adjunto,
    "mis_consultas": _mis_consultas,
    "preferencias": _preferencias, "guardar_preferencias": _guardar_preferencias, "capas_estado": _capas_estado, "guardar_capas_estado": _guardar_capas_estado,
    "redes": _redes, "generar_presupuesto": _generar_presupuesto, "guardar_como": _guardar_como, "guardar_imagen": _guardar_imagen, "preparar_descarga": _preparar_descarga,
    "planificacion_acceso": _planificacion_acceso, "estado": _estado,
}
assert {n for n, m in METODOS_WEB.items() if m.propio} == set(PROPIOS), "cada método «propio» de la lista debe tener su función"


# --------------------------------------------------------------------------- ejecutar una llamada
class Rechazo(Exception):
    def __init__(self, estado: int, mensaje: str):
        super().__init__(mensaje)
        self.estado, self.mensaje = estado, mensaje


def _limitar_google(usuario: dict[str, Any], nombre: str, args: list[Any]) -> None:
    """The hourly limit of Google queries per person: the one set for them in the users screen, or the general one (the super administrator has none); each valid point of a batch counts one."""
    if usuario["rol"] == "super_administrador":
        return
    veces = 1
    if nombre == "masivas_iniciar" and len(args) >= 2 and isinstance(args[1], list):
        veces = sum(1 for p in args[1] if isinstance(p, dict) and p.get("incluir") and p.get("estado") == "ok")
    persona = f"#id:{usuario['id']}"
    try:
        for _ in range(veces):
            visor_api.limitador.registrar(persona, int(usuario.get("limite_consultas_hora") or visor_api.limite_por_hora()))      # their own limit, or the general one
    except Exception as exc:                                              # HTTPException 429 from the limiter
        raise Rechazo(429, getattr(exc, "detail", "Límite de consultas por hora alcanzado")) from None


def _auditar(accion: str, usuario: dict[str, Any], detalle: dict[str, Any], ip: str | None) -> None:
    _servicio().con_conexion(lambda con: auth.registrar(con, accion, usuario, detalle, ip))


def ejecutar(usuario: dict[str, Any], nombre: str, args: list[Any], ip: str | None = None) -> Any:
    """The result of the call, or Rechazo(404 / 403 / 422 / 429). Blocking (runs in a thread)."""
    spec = METODOS_WEB.get(nombre)
    if spec is None:
        raise Rechazo(404, "Not Found")
    if usuario["rol"] not in spec.roles:
        log.warning("Web: %s (%s) refused on %s", usuario.get("usuario"), usuario["rol"], nombre)
        raise Rechazo(403, f"Su rol ({usuario['rol']}) no permite esto")
    api = visor_api.api_local()
    funcion = PROPIOS[nombre] if spec.propio else _de_la_api()[nombre]
    parametros = list(inspect.signature(funcion).parameters.values())[2:] if spec.propio else _parametros_publicos(funcion)
    obligatorios = sum(1 for p in parametros if p.default is inspect.Parameter.empty)
    if not obligatorios <= len(args) <= len(parametros):
        raise Rechazo(422, "Argumentos no válidos")
    if spec.google:
        _limitar_google(usuario, nombre, args)
    try:
        if spec.propio:
            resultado = funcion(usuario, api, *args)
        elif "_quien" in inspect.signature(funcion).parameters:
            resultado = funcion(api, *args, _quien=_quien(usuario))
        else:
            resultado = funcion(api, *args)
    except TypeError as exc:
        log.warning("Web: bad arguments for %s (%s)", nombre, exc)
        raise Rechazo(422, "Argumentos no válidos") from None
    resultado = a_json(resultado)
    ok = isinstance(resultado, dict) and resultado.get("ok", True) is not False
    if ok and (spec.auditar or (nombre == "redes" and args and args[0] in REDES_AUDITADAS)):
        accion = spec.auditar or f"red:{args[0]}"
        _auditar(accion, usuario, _detalle(nombre, args), ip)
    return resultado


def _detalle(nombre: str, args: list[Any]) -> dict[str, Any]:
    """A short, harmless description of the call for the audit (never the content of a file)."""
    if nombre == "generar_presupuesto" and args and isinstance(args[0], dict):
        c = args[0]
        return {k: str(c.get(k))[:120] for k in ("ticket_id", "client_name", "client_code", "coordenada") if c.get(k)}
    if nombre == "masivas_iniciar":
        return {"nombre": str(args[0])[:120] if args else "", "puntos": len(args[1]) if len(args) > 1 and isinstance(args[1], list) else 0}
    if nombre == "subir_excel_editado":
        return {"archivo": Path(str(args[0])).name[:160] if args else ""}
    if nombre == "subir_fin":
        return {"subida": str(args[0])[:40] if args else ""}
    if nombre == "redes" and len(args) > 1 and isinstance(args[1], dict):
        return {"metodo": str(args[0])[:60], "ids": {k: v for k, v in args[1].items() if k.endswith("id") and isinstance(v, (int, str))}}
    return {}


@router.post("/api/{metodo}", include_in_schema=False)
async def llamar(metodo: str, request: Request) -> Response:
    usuario = getattr(request.state, "usuario", None)
    if usuario is None:
        return JSONResponse({"ok": False, "error": "unauthorized", "detail": "Inicie sesión"}, status_code=401)
    if metodo not in METODOS_WEB:
        return JSONResponse({"ok": False, "error": "Not Found"}, status_code=404)
    if "application/json" not in request.headers.get("content-type", ""):
        return JSONResponse({"ok": False, "error": "Solicitud no válida"}, status_code=415)
    try:
        cuerpo = json.loads((await request.body()) or b"{}")
        args = cuerpo.get("args", []) if isinstance(cuerpo, dict) else None
        if not isinstance(args, list):
            raise ValueError
    except ValueError:
        return JSONResponse({"ok": False, "error": "Solicitud no válida"}, status_code=422)
    ip = request.client.host if request.client else None
    try:
        resultado = await anyio.to_thread.run_sync(lambda: ejecutar(usuario, metodo, args, ip))
    except Rechazo as exc:
        return JSONResponse({"ok": False, "error": exc.mensaje}, status_code=exc.estado)
    except Exception as exc:                                              # noqa: BLE001
        log.exception("Web: %s failed", metodo)
        return JSONResponse({"ok": False, "error": f"Error inesperado ({type(exc).__name__}). Detalle en el log del servidor."}, status_code=500)
    return JSONResponse(resultado)


# --------------------------------------------------------------------------- la página y sus archivos
_RELATIVA = re.compile(r'(\b(?:src|href)=")(?!https?:|//|/|#|data:|mailto:|javascript:)([^"]+)"')
TIPOS_ESTATICOS = {".js", ".css", ".png", ".svg", ".jpg", ".jpeg", ".ico", ".gif", ".woff", ".woff2", ".json", ".map", ".webp"}


def pagina_visor() -> str:
    """visor.html as the browser needs it: its files come from /estatico/ and the adapter of pywebview goes first. The file itself is the desktop viewer's, unchanged."""
    html = (WEB / "visor.html").read_text(encoding="utf-8")
    html = _RELATIVA.sub(lambda m: f'{m.group(1)}/estatico/{m.group(2)}"', html)
    return html.replace('<meta charset="utf-8">', '<meta charset="utf-8">\n  <script src="/estatico/adaptador_web.js"></script>', 1)


@router.get("/", include_in_schema=False)
async def inicio(request: Request) -> Response:
    """The viewer (the map and everything else). A field technician (role «tecnico») does not use it: their home is the field app, which is where login sends them."""
    usuario = getattr(request.state, "usuario", None) or {}
    if usuario.get("rol") == "tecnico":
        return RedirectResponse("/campo/", status_code=303)
    return HTMLResponse(pagina_visor(), headers={"Cache-Control": "no-store"})


@router.get("/descargas/{token}", include_in_schema=False)
async def descargar(token: str, request: Request) -> Response:
    """A file prepared for this person (their session): a normal download, with its name. Someone else's token, or an old one, is a 404."""
    usuario = getattr(request.state, "usuario", None)
    if usuario is None:
        return JSONResponse({"ok": False, "error": "unauthorized", "detail": "Inicie sesión"}, status_code=401)
    with _candado_descargas:
        _limpiar_descargas(time.time())
        d = _descargas.get(token)
    if d is None or d["dueno"] != usuario["id"]:
        return JSONResponse({"ok": False, "error": "Not Found"}, status_code=404)
    ascii_ = re.sub(r"[^A-Za-z0-9._ -]", "_", d["nombre"]) or "archivo"
    return Response(d["crudo"], media_type=d["tipo"], headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_}\"; filename*=UTF-8''{quote(d['nombre'])}",
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/estatico/{relativa:path}", include_in_schema=False)
async def estatico(relativa: str) -> Response:
    """A file of web/ (scripts, styles, libraries, icons). Nothing outside that folder, nothing of another type."""
    try:
        ruta = (WEB / relativa).resolve()
        ruta.relative_to(WEB.resolve())
    except (ValueError, OSError):
        return JSONResponse({"ok": False, "error": "Not Found"}, status_code=404)
    if not ruta.is_file() or ruta.suffix.lower() not in TIPOS_ESTATICOS:
        return JSONResponse({"ok": False, "error": "Not Found"}, status_code=404)
    return FileResponse(ruta, headers={"Cache-Control": "no-cache"})
