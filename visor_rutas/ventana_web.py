"""La clase Api del visor: la lógica de cada acción de la página (calcular rutas, presupuestos, red, lotes...).

La versión web la llama por POST /api/<método> (visor_rutas/api_web.py, con lista blanca y roles). El resto del código local (calculo.py, fusion.py,
red.py, presupuesto_visor.py) se importa dentro de un try.
"""
import base64
import ctypes
import logging
import math
import os
import subprocess
import json
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote
from typing import Any

from visor_rutas import almacen_archivos, excel_html

log = logging.getLogger(__name__)

try:   # local mode: the service code, its .env and databases (not in the remote-only .exe)
    import psycopg

    import pdf_export
    import recalc
    import metro
    import red_fibra_pg
    from config import get_settings
    from mapa_ruta import DROP_MIN_M, IMAGERY_URL, LABELS_URL
    from visor_rutas import bom, fusion, kmz_capas, masivas, medicion, pdf_lote, presupuesto_visor, red, ruta_fusion_plan, subidas
    from visor_rutas.exportar_fusion import exportar_fusion
    from visor_rutas.calculo import RutaFija, VisorError, calcular_con_ruta, calcular_ruta, parsear_coordenadas, usando_rutas
    from visor_rutas.redes.api import ServicioRedes
    LOCAL_DISPONIBLE, MOTIVO_SIN_LOCAL = True, None
except Exception as _exc:          # ImportError in the .exe; RuntimeError when the .env is incomplete
    LOCAL_DISPONIBLE, MOTIVO_SIN_LOCAL = False, f"{type(_exc).__name__}: {_exc}"
    log.info("Local mode not available (%s): remote mode only", MOTIVO_SIN_LOCAL)

HTML = Path(__file__).resolve().parent / "web" / "visor.html"

# "Calles": Esri World Street Map. OpenStreetMap was tried first (as in the Tkinter window), but
# WebView2 sends no Referer from file:// pages and OSM answers every tile with an
# "Access blocked" image (HTTP 200, so it looks like a normal tile). Esri has no such restriction.
STREETS_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
STREETS_ATTRIBUTION = "Calles © Esri, HERE, Garmin, OpenStreetMap"
DIAGRAMA_URL = "https://basemaps.cartocdn.com/light_nolabels/{z}/{x}/{y}{r}.png"       # CARTO «Positron no labels», base map to draw diagrams on


def _url_diagrama() -> str:
    """The CARTO tile URL with the key of CARTO_API_KEY (.env of the machine that serves the viewer) when there is one; without it the public tiles."""
    clave = os.environ.get("CARTO_API_KEY", "").strip()
    return f"{DIAGRAMA_URL}?key={quote(clave, safe='')}" if clave else DIAGRAMA_URL
INICIO = (12.13, -86.25)          # Managua
ZOOM_INICIAL = 13
TIPOS_IMAGEN = {".png": "image/png", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}


def data_url(archivo: Path) -> str:
    """Image file as a data: URL (the page never reads local files itself)."""
    tipo = TIPOS_IMAGEN.get(archivo.suffix.lower(), "application/octet-stream")
    return f"data:{tipo};base64,{base64.b64encode(archivo.read_bytes()).decode('ascii')}"


def _motivo_kayako(exc: Exception) -> str:
    """What the database said, short and without secrets: «OperationalError 2003: Can't connect to MySQL server on 'host' (timed out)», «OperationalError 1045: Access denied
    for user…». Only the errors of the MySQL driver say more than their class: any other exception is named, never quoted (its text could carry anything)."""
    nombre = type(exc).__name__
    if not type(exc).__module__.startswith("pymysql"):
        return nombre
    argumentos = getattr(exc, "args", ())
    codigo = argumentos[0] if argumentos and isinstance(argumentos[0], int) else None
    mensaje = next((str(a) for a in argumentos if isinstance(a, str)), "")
    return f"{nombre}{' ' + str(codigo) if codigo else ''}{': ' + mensaje[:160] if mensaje else ''}"


def a_json(valor: Any) -> Any:
    """Copy of `valor` that json.dumps (and pywebview) can always serialize."""
    if valor is None or isinstance(valor, (bool, str)):
        return valor
    if isinstance(valor, int):
        return valor if abs(valor) < 2 ** 53 else str(valor)     # JS numbers lose precision above
    if isinstance(valor, float):
        return valor if math.isfinite(valor) else None
    if isinstance(valor, Decimal):
        return a_json(float(valor))
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {str(k): a_json(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set, frozenset)):
        return [a_json(v) for v in valor]
    return str(valor)


# --------------------------------------------------------------------------- portapapeles

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002


def copiar_al_portapapeles(texto: str) -> None:
    """Copy text to the Windows clipboard (Win32 API through ctypes, no Tk)."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]

    datos = (texto or "").encode("utf-16-le") + b"\x00\x00"
    for _ in range(10):                        # another program may hold the clipboard briefly
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise OSError("El portapapeles está ocupado por otro programa")
    try:
        user32.EmptyClipboard()
        memoria = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(datos))
        if not memoria:
            raise OSError("No se pudo reservar memoria para el portapapeles")
        puntero = kernel32.GlobalLock(memoria)
        ctypes.memmove(puntero, datos, len(datos))
        kernel32.GlobalUnlock(memoria)
        if not user32.SetClipboardData(_CF_UNICODETEXT, memoria):
            kernel32.GlobalFree(memoria)
            raise OSError("No se pudo escribir en el portapapeles")
    finally:
        user32.CloseClipboard()


def _abrir_en_explorador(archivo: Path | None, carpeta: Path) -> None:
    if archivo is not None:
        subprocess.Popen(["explorer", "/select,", str(archivo)])
    else:
        carpeta.mkdir(parents=True, exist_ok=True)
        os.startfile(carpeta)                                          # type: ignore[attr-defined]


# --------------------------------------------------------------------------- API para JS

class Api:
    """Methods callable from JavaScript as window.pywebview.api.<name>(...).

    (Attributes starting with "_" are not exposed to JavaScript.)
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._visio = None              # Visio PostgreSQL connection reused by the mufa search
        self._visio_probada = False
        self._lock_kmz = threading.Lock()
        self._kmz = None                # KMZ PostGIS connection reused by the network layers
        self._rutas = presupuesto_visor.CacheRutas() if LOCAL_DISPONIBLE else None   # Google routes of this session
        self._lock_presupuesto = threading.Lock()      # one budget (LibreOffice) at a time
        self._lock_fusion = threading.Lock()           # one write to the workbook of fusion routes at a time
        self._lotes = masivas.GestorLotes() if LOCAL_DISPONIBLE else None      # bulk coordinates batches (this process)
        self._pdfs = pdf_lote.GestorPdf() if LOCAL_DISPONIBLE else None        # PDF of budgets that already exist (this process)
        self._redes = None              # ServicioRedes (network design module), created on first use






    @staticmethod
    def _estado_valido(kayako: Any, estado: Any) -> str | None:
        """The status the person chose, as Kayako writes it (None = the usual ones); ValueError when it does not exist (the list of statuses is read from Kayako)."""
        texto = str(estado or "").strip() or str(kayako.configuracion().get("estado_por_defecto") or kayako.TODOS)           # none chosen: the default one («Abierto»)
        if texto == kayako.TODOS or texto.casefold() == "todos":
            return kayako.TODOS
        if len(texto) > 60:
            raise ValueError("Ese estado no existe")
        try:
            conocidos = kayako.estados_de_kayako()
        except Exception:                                               # noqa: BLE001 - without the list the text goes as a parameter (it is never put in the SQL)
            return texto
        for e in conocidos:
            if e.casefold() == texto.casefold():
                return e
        raise ValueError("Ese estado no existe en Kayako")

    def tickets_pendientes(self, estado: Any = None) -> dict[str, Any]:
        """The open Kayako tickets that ask for a budget (Kayako is only read), each one with what the budget form needs and the budgets already made for it
        (the Excel files named after the ticket). `estado`: one status of Kayako, or «*» for all (the default one, «Abierto», when none is given); never a ticket whose last activity is
        older than `plazo_max_dias`. Remote mode: the server's Kayako connection."""
        from visor_rutas import kayako
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            elegido = self._estado_valido(kayako, estado)
            lista = [x for x in kayako.tickets_del_presupuesto(elegido) if kayako.dentro_del_plazo(x)]
            hechos = presupuesto_visor.presupuestos_por_ticket()
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:                                       # noqa: BLE001 - the VPN is off, the password changed...: in words, without the detail
            log.warning("Visor web: Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)}): revise la VPN o la red hacia Kayako y los datos KAYAKO_DB_* del .env"}
        for t in lista:
            t["presupuestos"] = hechos.get(t["ticket"].casefold(), [])
            t["pendiente"] = not t["presupuestos"]
        return {"ok": True, "estado": elegido, "tickets": a_json(lista), "plazo_max_dias": kayako.configuracion().get("plazo_max_dias")}

    def ticket_estados(self) -> dict[str, Any]:
        """The statuses that exist in Kayako, in its order (for the filter by status of every folder)."""
        from visor_rutas import kayako
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            return {"ok": True, "estados": kayako.estados_de_kayako()}
        except Exception as exc:                                       # noqa: BLE001
            log.warning("Visor web: the statuses of Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)})"}

    def tickets_carpeta(self, carpeta: str, estado: Any = None) -> dict[str, Any]:
        """The tickets of another folder of «Tickets» («incidencias_masivas», «instalaciones»): those of that Kayako department in one status (or all: «*»; the default one, «Abierto»,
        when none is given), never one whose last activity is older than `plazo_max_dias`. Read only. Remote mode: the server's Kayako connection."""
        from visor_rutas import kayako
        if carpeta not in kayako.carpetas_de_tickets():
            return {"ok": False, "error": "Esa carpeta de tickets no existe"}
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            elegido = self._estado_valido(kayako, estado)
            lista = [x for x in kayako.tickets_de_carpeta(carpeta, estado=elegido) if kayako.dentro_del_plazo(x)]
            hechos = presupuesto_visor.presupuestos_por_ticket()
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:                                       # noqa: BLE001 - the VPN is off, the password changed...: in words, without the detail
            log.warning("Visor web: Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)}): revise la VPN o la red hacia Kayako y los datos KAYAKO_DB_* del .env"}
        for t in lista:
            t["presupuestos"] = hechos.get(t["ticket"].casefold(), [])                    # the budgets of this program for the ticket (to open them from a closed one)
            t["pendiente"] = not t["presupuestos"]
        return {"ok": True, "carpeta": carpeta, "estado": elegido, "titulo": kayako.carpetas_de_tickets()[carpeta].get("titulo") or carpeta, "tickets": a_json(lista)}

    def ticket_adjuntos(self, kayako_id: int) -> dict[str, Any]:
        """The files attached to a ticket of the folders (name, type, size): the PDF of a closed budget, for example. Kayako is only read."""
        from visor_rutas import kayako
        try:
            numero = int(kayako_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Ticket no válido"}
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            return {"ok": True, "kayako_id": numero, "adjuntos": kayako.adjuntos(numero)}
        except KeyError:
            return {"ok": False, "error": "Ese ticket no es de las carpetas de Tickets"}
        except Exception as exc:                                       # noqa: BLE001
            log.warning("Visor web: the attachments of a ticket could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)})"}

    def ticket_indicadores_kayako(self) -> dict[str, Any]:
        """The numbers of the panel of indicators that come from Kayako (each one with its own error if that one could not be read)."""
        from visor_rutas import kayako
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            return {"ok": True, "kayako": a_json(kayako.indicadores())}
        except Exception as exc:                                       # noqa: BLE001
            log.warning("Visor web: the indicators of Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)}): revise la VPN o la red hacia Kayako y los datos KAYAKO_DB_* del .env"}

    def ticket_buscar(self, texto: Any = "") -> dict[str, Any]:
        """Looks a ticket up by its number (or part of it): any status, department or date, the closed ones too. The tickets come like the budget ones (with the budgets already
        made for each). Kayako is only read."""
        from visor_rutas import kayako
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            lista = kayako.buscar_por_numero(texto)
            hechos = presupuesto_visor.presupuestos_por_ticket()
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:                                       # noqa: BLE001 - the VPN is off, the password changed...: in words, without the detail
            log.warning("Visor web: Kayako could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)}): revise la VPN o la red hacia Kayako y los datos KAYAKO_DB_* del .env"}
        for t in lista:
            t["presupuestos"] = hechos.get(t["ticket"].casefold(), [])
            t["pendiente"] = not t["presupuestos"]
        return {"ok": True, "texto": str(texto or "").strip(), "tickets": a_json(lista)}

    def ticket_historial(self, kayako_id: int) -> dict[str, Any]:
        """The comments and the notes of a ticket of the folders «Incidencias masivas» / «Instalaciones» (Kayako is only read). Remote mode: the server's connection."""
        from visor_rutas import kayako
        try:
            numero = int(kayako_id)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Ticket no válido"}
        if not kayako.configurada():
            return {"ok": False, "error": "Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)"}
        try:
            return {"ok": True, "kayako_id": numero, **a_json(kayako.historial(numero))}
        except KeyError:
            return {"ok": False, "error": "Ese ticket no es de una de las carpetas de Incidencias masivas o Instalaciones"}
        except Exception as exc:                                       # noqa: BLE001 - the VPN is off, the password changed...: in words, without the detail
            log.warning("Visor web: the history of a ticket could not be read (%s: %s)", type(exc).__name__, str(exc)[:160])
            return {"ok": False, "error": f"No se pudo leer Kayako ({_motivo_kayako(exc)}): revise la VPN o la red hacia Kayako y los datos KAYAKO_DB_* del .env"}

    def planificacion_acceso(self) -> dict[str, Any]:
        """Where the planning app is (/planificacion/ of the service) and the key to enter it, for the «Planificación» window of the viewer.
        Server mode: the server and the key of the configuration. Local mode: this computer's service (API_HOST / API_PORT) and the viewer key of the .env
        of the person «planificacion» (or one whose name has it: «janPlanificacion»), else of this Windows user, else the first one."""
        import getpass                                               # only this computer's own service needs these: the .exe (remote mode) does not carry visor_api
        import urllib.request
        import visor_api
        ajustes = get_settings()
        host = "127.0.0.1" if ajustes.api_host in ("", "0.0.0.0", "::") else ajustes.api_host
        url = f"http://{host}:{ajustes.api_port}"
        try:
            urllib.request.urlopen(f"{url}/planificacion/", timeout=3).close()
        except Exception as exc:
            if getattr(exc, "code", None) == 404:
                return {"ok": False, "error": "El servicio está en marcha pero la planificación está apagada: falta VISOR_API_KEYS en el .env"}
            return {"ok": False, "error": f"El servicio no responde en {url}: abra start_service.bat y vuelva a intentar"}
        claves = visor_api.claves_visor()                                  # {key: person}
        usuario = getpass.getuser().casefold()
        def preferencia(persona: str) -> int:             # «planificacion», then any name that has it («janPlanificacion»), then this Windows user, then the rest
            nombre = persona.casefold()
            return 0 if nombre == "planificacion" else 1 if "planificacion" in nombre else 2 if nombre == usuario else 3
        clave = min(claves.items(), key=lambda kv: preferencia(kv[1]))[0] if claves else ""
        return {"ok": True, "url": url, "clave": clave, "modo": "local"}



    def estado(self) -> dict[str, Any]:
        """Status bar: mode, server and date of the Visio network."""
        return {"ok": True, "modo": "local", "servidor": None, "fecha_red": self._fecha_red()}

    def _fecha_red(self) -> str | None:
        """Date of the last Visio import: PostgreSQL copy, else red_fibra.db."""
        try:
            with self._lock:
                conexion = self._conexion_visio()
                if conexion is not None:
                    fila = conexion.execute(red_fibra_pg._FECHA_RED_SQL).fetchone()
                    if fila and fila[0]:
                        return fila[0].isoformat(sep=" ", timespec="seconds")
        except psycopg.Error as exc:
            log.warning("Visor web: Visio network date failed (%s)", type(exc).__name__)
        archivo = get_settings().red_fibra_db
        if archivo.is_file():
            import sqlite3
            try:
                con = sqlite3.connect(f"{archivo.resolve().as_uri()}?mode=ro", uri=True)
                try:
                    fila = con.execute("SELECT max(fecha) FROM importaciones").fetchone()
                finally:
                    con.close()
                return str(fila[0]) if fila and fila[0] else None
            except sqlite3.Error:
                return None
        return None

    # ----------------------------------------------------------------------- mapa y red

    def _conexion_kmz(self) -> Any:
        if self._kmz is not None and (getattr(self._kmz, "closed", False) or getattr(self._kmz, "broken", False)):
            self._kmz = None
        if self._kmz is None:
            self._kmz = red.conectar_kmz()          # psycopg.Error when PostGIS is down
        return self._kmz

    def red(self, capa: str, oeste: float, sur: float, este: float, norte: float, zoom: int) -> dict[str, Any]:
        """Network layer (KMZ mufas / reservas / postes / lines, Visio nodes / links) inside the
        visible map rectangle. Only called when the user turns a layer on, and on map moves."""
        config = red.CAPAS.get(str(capa))
        if config is None:
            return {"ok": False, "error": "Capa desconocida"}
        try:
            if config["origen"] == "kmz":
                with self._lock_kmz:
                    conexion = self._conexion_kmz() if int(zoom) >= config["zoom_min"] else None
                    datos = red.consultar(capa, oeste, sur, este, norte, zoom, kmz_con=conexion)
            else:
                with self._lock:
                    datos = red.consultar(capa, oeste, sur, este, norte, zoom, visio_con=self._conexion_visio(),
                                          archivo_sqlite=get_settings().red_fibra_db)
        except (red.CapaNoValida, TypeError, ValueError) as exc:
            return {"ok": False, "error": str(exc) or "Datos no válidos"}
        except FileNotFoundError:
            return {"ok": False, "error": "No se encontró la base de diagramas (red_fibra)"}
        except (psycopg.Error, ConnectionError) as exc:
            if config["origen"] == "kmz":
                self._kmz = None
            log.warning("Visor web: layer %s failed (%s: %s)", capa, type(exc).__name__, str(exc).strip()[:200])
            base = "del KMZ (PostGIS)" if config["origen"] == "kmz" else "Visio"
            return {"ok": False, "error": f"No se pudo consultar la base {base} para {config['nombre']}"}
        except Exception as exc:
            log.exception("Visor web: layer %s failed", capa)
            return {"ok": False, "error": f"No se pudo cargar {config['nombre']} ({type(exc).__name__})"}
        return {"ok": True, **a_json(datos)}

    # ----------------------------------------------------------------------- panel "Lugares" (KMZ)

    def kmz_arbol(self) -> dict[str, Any]:
        """Folder tree of the KMZ cache (imported first if missing or the KMZ changed) and its
        icons as data URLs. Remote mode: from the server, cached in %APPDATA%\\VisorRutas\\kmz_cache."""
        try:
            arbol = kmz_capas.asegurar()
        except FileNotFoundError as exc:
            return {"ok": False, "error": f"{exc}. Revise KMZ_PATH en el .env"}
        except Exception as exc:
            log.exception("Visor web: KMZ import failed")
            return {"ok": False, "error": f"No se pudo leer el KMZ ({type(exc).__name__}: {exc})"}
        iconos = {}
        for nombre in arbol.get("iconos", []):
            try:
                iconos[nombre] = data_url(kmz_capas.archivo_seguro(f"iconos/{nombre}"))
            except FileNotFoundError:
                pass
        return {"ok": True, "arbol": arbol, "iconos": iconos}

    def kmz_progreso(self) -> dict[str, Any]:
        """Progress of an import in course (the page polls it while kmz_arbol runs)."""
        if not LOCAL_DISPONIBLE:
            return {"activo": False}
        return kmz_capas.progreso_actual()

    def kmz_capa(self, cid: str) -> dict[str, Any]:
        """GeoJSON of one folder's elements (loaded the first time the folder is turned on)."""
        try:
            import json
            return {"ok": True, "capa": json.loads(kmz_capas.archivo_capa(str(cid or "")).read_text(encoding="utf-8"))}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: KMZ layer %s failed", cid)
            return {"ok": False, "error": f"No se pudo leer la capa ({type(exc).__name__})"}

    def kmz_indice(self) -> dict[str, Any]:
        """{folder id: [[name, description text], ...]} for the search box (loaded on the first search)."""
        try:
            import json
            return {"ok": True, "indice": json.loads(kmz_capas.archivo_indice().read_text(encoding="utf-8"))}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}

    def kmz_foto(self, nombre: str) -> dict[str, Any]:
        """A photo of the KMZ (files/) as a data URL, for the popup."""
        try:
            return {"ok": True, "data_url": data_url(kmz_capas.archivo_seguro(f"fotos/{nombre}"))}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}

    # ----------------------------------------------------------------------- módulo de redes

    def _servicio_redes(self) -> Any:
        with self._lock:
            if self._redes is None:
                self._redes = ServicioRedes.compartido()
            return self._redes

    def redes(self, metodo: str, args: Any = None) -> dict[str, Any]:
        """Network design module (visor_rutas/redes): the same call in both modes. Local: the
        user is this PC's Windows user. Remote: POST /visor/redes/{metodo} with the X-Visor-Key."""
        import getpass
        try:
            return a_json(self._servicio_redes().llamar(str(metodo or ""), args if args is not None else {},
                                                        usuario_windows=getpass.getuser()))
        except Exception as exc:
            log.exception("Visor web: network module call %s failed", metodo)
            return {"ok": False, "error": f"Error inesperado en el módulo de redes ({type(exc).__name__}). Detalle en el log."}

    # ----------------------------------------------------------------------- app de campo: avisos en tiempo real hacia la página




    def _conexion_visio(self) -> Any:
        """Reused connection (None -> the searches read red_fibra.db); reconnects if it broke."""
        if self._visio is not None and (getattr(self._visio, "closed", False) or getattr(self._visio, "broken", False)):
            self._visio, self._visio_probada = None, False
        if not self._visio_probada:
            self._visio = red_fibra_pg.connect_or_none()
            self._visio_probada = True
        return self._visio

    def buscar_mufa(self, texto: str) -> dict[str, Any]:
        """Mufas / nodes whose name contains the typed words (search box at the top of the map)."""
        try:
            with self._lock:
                resultados = fusion.buscar_mufas(str(texto or ""), visio_con=self._conexion_visio(),
                                                 archivo_sqlite=get_settings().red_fibra_db)
        except FileNotFoundError:
            return {"ok": False, "error": "No se encontró la base de diagramas (red_fibra)"}
        except Exception as exc:
            log.exception("Visor web: mufa search failed")
            return {"ok": False, "error": f"No se pudo buscar ({type(exc).__name__})"}
        return {"ok": True, "resultados": a_json(resultados)}

    def buscar_mufa_cerca(self, lat: Any, lon: Any, radio_m: Any = 300) -> dict[str, Any]:
        """Mufas / nodes of the Visio around a coordinate (nearest first), whatever their name."""
        try:
            lat, lon, radio = float(lat), float(lon), float(radio_m)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Coordenada no válida"}
        try:
            with self._lock:
                resultados = fusion.buscar_mufas_cerca(lat, lon, radio, visio_con=self._conexion_visio(), archivo_sqlite=get_settings().red_fibra_db)
        except FileNotFoundError:
            return {"ok": False, "error": "No se encontró la base de diagramas (red_fibra)"}
        except Exception as exc:
            log.exception("Visor web: mufa search by coordinate failed")
            return {"ok": False, "error": f"No se pudo buscar ({type(exc).__name__})"}
        return {"ok": True, "resultados": a_json(resultados)}

    def mufa(self, nodo_id: int) -> dict[str, Any]:
        """One searched mufa: coordinates, diagrams (with its position in each), hilos, splitters..."""
        try:
            with self._lock:
                detalle = fusion.detalle_mufa(int(nodo_id), visio_con=self._conexion_visio(),
                                              archivo_sqlite=get_settings().red_fibra_db)
        except (TypeError, ValueError):
            return {"ok": False, "error": "Mufa no válida"}
        except FileNotFoundError:
            return {"ok": False, "error": "No se encontró la base de diagramas (red_fibra)"}
        except Exception as exc:
            log.exception("Visor web: mufa %s failed", nodo_id)
            return {"ok": False, "error": f"No se pudo leer la mufa ({type(exc).__name__})"}
        if detalle is None:
            return {"ok": False, "error": "La mufa ya no está en la base de diagramas"}
        return {"ok": True, "mufa": a_json(detalle)}

    def buscar_en_diagrama(self, md5: str, texto: str) -> dict[str, Any]:
        """Search inside one Visio diagram: text (words) or a coordinate. {"modo", "resultados": [{texto, x_cm, y_cm, ancho_cm, alto_cm, …}], "total"}."""
        try:
            with self._lock:
                respuesta = fusion.buscar_en_diagrama(str(md5 or ""), str(texto or ""), visio_con=self._conexion_visio(),
                                                      archivo_sqlite=get_settings().red_fibra_db)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": f"No se puede buscar en este diagrama ({exc})"}
        except Exception as exc:
            log.exception("Visor web: diagram search failed")
            return {"ok": False, "error": f"No se pudo buscar ({type(exc).__name__})"}
        return {"ok": True, **a_json(respuesta)}

    def buscar_texto_diagramas(self, texto: str) -> dict[str, Any]:
        """Search a text in ALL the Visio diagrams: {"resultados": [{md5, nombre, ruta_relativa, coincidencias, texto}], "total"}."""
        try:
            with self._lock:
                respuesta = fusion.buscar_texto_en_diagramas(str(texto or ""), visio_con=self._conexion_visio(),
                                                             archivo_sqlite=get_settings().red_fibra_db)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except FileNotFoundError:
            return {"ok": False, "error": "No se encontró la base de diagramas (red_fibra)"}
        except Exception as exc:
            log.exception("Visor web: text search in the diagrams failed")
            return {"ok": False, "error": f"No se pudo buscar ({type(exc).__name__})"}
        return {"ok": True, **a_json(respuesta)}

    def configuracion(self) -> dict[str, Any]:
        """Tile URLs and constants shared with the Tkinter window and the Excel map, plus the mode."""
        modo = {"modo": "local", "local_disponible": True, "sin_configurar": False}
        return {"imagery_url": IMAGERY_URL, "labels_url": LABELS_URL, "streets_url": STREETS_URL,
                "streets_attribution": STREETS_ATTRIBUTION, "diagram_url": _url_diagrama(),
                "drop_min_m": DROP_MIN_M, "inicio": list(INICIO), "zoom_inicial": ZOOM_INICIAL, **modo}

    def calcular(self, texto: str) -> dict[str, Any]:
        """{"ok": true, "datos": {...}, "coordenada": "lat, lon"} or {"ok": false, "error": "..."}.

        "coordenada" (normalized text, for the history) is also returned when the text was a
        valid coordinate but the calculation failed, as the Tkinter window does.
        """
        try:
            lat, lon = parsear_coordenadas(str(texto or ""))
        except VisorError as exc:
            return {"ok": False, "error": str(exc)}
        coordenada = f"{lat:.6f}, {lon:.6f}"
        try:
            with usando_rutas(self._rutas):      # the approximate budget reuses these Google routes
                datos = a_json(calcular_ruta(lat, lon))
        except VisorError as exc:
            return {"ok": False, "error": str(exc), "coordenada": coordenada}
        except Exception as exc:
            log.exception("Visor web: route calculation failed")
            return {"ok": False, "coordenada": coordenada,
                    "error": f"Error inesperado ({type(exc).__name__}): {exc}. Detalle en logs/visor.log"}
        return {"ok": True, "datos": datos, "coordenada": coordenada}

    def calcular_con_ruta(self, lat: float | None, lon: float | None, puntos: list[list[float]], postes_extra: int = 0) -> dict[str, Any]:
        """The same as `calcular` for a route the user edited or drew on the map (no Google): distance, metraje final, poles, mufas
        and quantities are recalculated from the polyline. (lat, lon): the client (None: the last point). postes_extra: poles added
        by hand."""
        try:
            datos = a_json(calcular_con_ruta(lat, lon, puntos, presupuesto_visor.postes_a_mano(postes_extra)))
        except VisorError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: edited route calculation failed")
            return {"ok": False, "error": f"Error inesperado ({type(exc).__name__}): {exc}. Detalle en logs/visor.log"}
        return {"ok": True, "datos": datos, "coordenada": f"{datos['cliente']['lat']:.6f}, {datos['cliente']['lon']:.6f}"}

    def diagrama(self, md5: str, pagina: int = 0) -> dict[str, Any]:
        """Real Visio diagram as a data URL (the page must not read local files itself).

        The image exported by Visio itself when it was uploaded (origen "visio"); else LibreOffice's SVG (vector, sharp at any zoom), PNG only if the
        SVG export fails (origen "libreoffice"). The first time a
        diagram is converted with LibreOffice (~5-15 s); then it comes from datos/cache/diagramas.
        """
        try:
            archivo, formato = fusion.diagrama_mejor(md5)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except FileNotFoundError:
            return {"ok": False, "error": "Diagrama no disponible (no está convertido: ni en la base ni en datos/cache/odg)"}
        except Exception as exc:
            log.exception("Visor web: diagram %s failed", md5)
            return {"ok": False, "error": f"Diagrama no disponible ({exc})"}
        if archivo is None:
            return {"ok": False, "error": "Diagrama no disponible (falta LibreOffice)"}
        tipo = "image/svg+xml" if formato == "svg" else "image/png"
        datos = base64.b64encode(archivo.read_bytes()).decode("ascii")
        return {"ok": True, "data_url": f"data:{tipo};base64,{datos}", "formato": formato, "origen": fusion.origen_imagen(archivo)}

    # ----------------------------------------------------------------------- presupuestos

    def presupuesto_config(self) -> dict[str, Any]:
        """Options and defaults of the "Generar presupuesto" form."""
        rules = presupuesto_visor.main.load_rules(get_settings().rules_path)
        return {"ok": True, "servicios": list(presupuesto_visor.SERVICIOS), "medios": list(presupuesto_visor.MEDIOS),
                "estimacion": {**presupuesto_visor.ESTIMACION_POR_DEFECTO, **(rules.get("visor_estimacion") or {})},
                "umbral_m": rules["cable"]["adss_threshold_m"],
                "libreoffice": recalc.find_soffice(get_settings().libreoffice_path) is not None,
                "carpeta": str(presupuesto_visor.carpeta_visor())}

    def _presupuesto(self, accion: Any) -> dict[str, Any]:
        """Runs a budget action with the shared errors (form, no connection point, Google...)."""
        try:
            with self._lock_presupuesto:
                return {"ok": True, **a_json(accion())}
        except presupuesto_visor.ErrorFormulario as exc:
            return {"ok": False, "error": "Revise los datos marcados", "errores": exc.errores}
        except presupuesto_visor.PresupuestoError as exc:
            return {"ok": False, "error": f"No se pudo generar el presupuesto: {exc}"}
        except Exception as exc:
            log.exception("Visor web: budget failed")
            return {"ok": False, "error": f"Error inesperado ({type(exc).__name__}): {exc}. Detalle en logs/visor.log"}

    def nodos_lista(self) -> dict[str, Any]:
        """The names of the nodes of the network (Visio and KMZ), to suggest them in the «Nodo de la ruta» field of the Metro budget."""
        try:
            with self._lock:
                return {"ok": True, "nodos": metro.nombres_de_nodos(self._conexion_visio())}
        except Exception as exc:                             # noqa: BLE001 - the list is optional
            log.warning("Visor web: node names not available (%s)", type(exc).__name__)
            return {"ok": True, "nodos": []}

    def generar_presupuesto(self, campos: dict[str, Any], _dueno: dict[str, str] | None = None) -> dict[str, Any]:
        """Full budget from the form, with the same generation as POST /presupuesto, in output/visor. The route also goes to the Mis lugares of
        whoever makes it (this PC's Windows user; the server passes the person of the key in `_dueno`)."""
        import getpass
        dueno = _dueno or {"usuario_windows": getpass.getuser()}

        def accion() -> dict[str, Any]:
            campos_form = dict(campos or {})
            solicitud = presupuesto_visor.construir_solicitud(campos_form, desde_formulario=True)
            marcados = presupuesto_visor.postes_marcados(campos_form.get(presupuesto_visor.CAMPO_POSTES_MARCADOS))
            ruta = self._ruta_editada(campos_form.get("ruta_editada"))
            respuesta = presupuesto_visor.generar(solicitud, ruta or self._rutas, postes_existentes_m=marcados,
                                                  postes_extra=presupuesto_visor.postes_a_mano(campos_form.get("postes_a_mano")),
                                                  mufas_tocadas=presupuesto_visor.mufas_tocadas(campos_form.get("mufas_tocadas")),
                                                  dueno_lugares=dueno, reemplazar=str(campos_form.get("reemplazar_presupuesto") or "") or None)
            return {"resultado": presupuesto_visor.resultado_para_visor(respuesta)}
        return self._presupuesto(accion)

    # ---- coordenadas masivas: leer el archivo, calcular un presupuesto por punto en segundo plano, seguirlo y bajar el resultado
    # ---- archivos grandes por partes (un KMZ completo, un Excel grande): primero se suben, después se usa el id
    # `_quien` ({"id": id of the web user, "admin": bool}) is given only by the web server (api_web.py): the uploads, batches and PDF jobs then belong to that person.
    @staticmethod
    def _id_de(quien: dict[str, Any] | None) -> Any:
        return (quien or {}).get("id")

    @staticmethod
    def _admin_de(quien: dict[str, Any] | None) -> bool:
        return bool((quien or {}).get("admin"))

    def subir_iniciar(self, nombre: str, tamano: int, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "id": subidas.almacen.iniciar(nombre, tamano, self._id_de(_quien))}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}

    def subir_parte(self, id: str, numero: int, datos: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """Part `numero` of the upload `id` (base64)."""
        try:
            return {"ok": True, "recibido": subidas.almacen.parte(id, numero, base64.b64decode(str(datos or ""), validate=False), self._id_de(_quien))}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}

    def subir_fin(self, id: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, **subidas.almacen.terminar(id, self._id_de(_quien))}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}

    def masivas_leer(self, nombre: str, datos: str = "", subida_id: str | None = None, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """The coordinates of an Excel / CSV / Word / text file (base64, or the id of a finished upload): {"puntos": [...], "formato", "avisos"}."""
        try:
            if subida_id:
                nombre_subido, crudo = subidas.almacen.tomar(subida_id, self._id_de(_quien))
                nombre = nombre or nombre_subido
            else:
                crudo = base64.b64decode(str(datos or ""), validate=False)
            return {"ok": True, **masivas.extraer(str(nombre or ""), crudo)}
        except (ValueError, subidas.ErrorSubida) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: bulk file could not be read")
            return {"ok": False, "error": f"No se pudo leer el archivo ({type(exc).__name__})"}

    def masivas_iniciar(self, nombre: str, puntos: list[dict[str, Any]], comentario: str = "", _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """Starts the batch (one approximate budget per valid point, in the background). Returns its state; ask for it with masivas_estado.
        `comentario`: the general ticket comment (client code, data of each client); each budget takes the part about its client."""
        try:
            reglas = presupuesto_visor.main.load_rules(get_settings().rules_path).get("visor_masivo") or {}
            lote = self._lotes.iniciar(str(nombre or "lote"), masivas.revisar(puntos), presupuesto_visor.carpeta_visor(), int(reglas.get("google_por_minuto", 30)),
                                       int(reglas.get("max_puntos", 200)), self._lock_presupuesto, presupuesto_visor.CacheRutas, str(comentario or ""), **({"dueno": self._id_de(_quien)} if _quien else {}))
            return {"ok": True, "lote": lote.publico()}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    def masivas_estado(self, id: str, desde: int = 0, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """Progress of a batch and the results from the `desde`-th on."""
        try:
            return {"ok": True, "lote": self._lotes.obtener(id, self._id_de(_quien), self._admin_de(_quien)).publico(desde)}
        except KeyError as exc:
            return {"ok": False, "error": str(exc.args[0])}

    def masivas_cancelar(self, id: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            self._lotes.obtener(id, self._id_de(_quien), self._admin_de(_quien)).cancelar.set()
            return {"ok": True}
        except KeyError as exc:
            return {"ok": False, "error": str(exc.args[0])}

    def masivas_pdf(self, id: str, cuales: str = "ambos", _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """Starts converting the budgets of the finished batch to PDF: the aprobados, the desaprobados or both (in the background; progress in
        masivas_estado -> lote.pdf). The PDFs go to the aprobados_pdf / desaprobados_pdf folders of the batch."""
        try:
            from recalc import find_soffice
            import pdf_export
            soffice = find_soffice(get_settings().libreoffice_path)
            if soffice is None:
                return {"ok": False, "error": "LibreOffice no está instalado en este equipo: no se pueden hacer PDF"}
            quien, admin = self._id_de(_quien), self._admin_de(_quien)
            self._lotes.convertir_pdf(id, lambda xlsx, destino: pdf_export.xlsx_a_pdf(xlsx, soffice, carpeta_pdf=destino), str(cuales or "ambos"), quien, admin)
            return {"ok": True, "lote": self._lotes.obtener(id, quien, admin).publico()}
        except (KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc.args[0])}

    def masivas_descargar(self, id: str, tipo: str = "xlsx", _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """The Excel of every budget and the summary (tipo "xlsx"), or the PDFs (tipo "pdf"), as a .zip (base64)."""
        try:
            nombre, datos = self._lotes.comprimir(id, "pdf" if tipo == "pdf" else "xlsx", self._id_de(_quien), self._admin_de(_quien))
            return {"ok": True, "nombre": nombre, "datos": base64.b64encode(datos).decode("ascii")}
        except (KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc.args[0])}

    # ---- PDF de presupuestos que ya existen (Excel sueltos o carpetas de coordenadas masivas)
    def pdf_carpetas(self) -> dict[str, Any]:
        """The batch folders of output/visor with their groups (aprobados / desaprobados) and how many Excel and PDF each has."""
        try:
            return {"ok": True, "carpetas": pdf_lote.carpetas(presupuesto_visor.carpeta_visor())}
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo leer output/visor: {exc}"}


    def pdf_convertir(self, archivos: list[str], carpetas: list[str], externos: dict[str, Any] | None = None, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """Starts, in the background, the PDF of the chosen Excel files and/or of the chosen batch folders (their groups). Ask with pdf_estado.
        `externos` (files chosen in the explorer of the PC, in the desktop viewer) is refused: a server never reads paths that a person writes."""
        if externos and (externos.get("archivos") or externos.get("carpetas")):
            return {"ok": False, "error": "Solo se pueden convertir los presupuestos de la lista: no se aceptan rutas de archivos"}
        try:
            base = presupuesto_visor.carpeta_visor().resolve()
            claves = []
            for a in archivos or []:
                ruta = Path(str(a))
                claves.append(ruta.resolve().relative_to(base).as_posix() if ruta.is_absolute() else str(a))
            plan = []
            if claves or carpetas:
                plan += pdf_lote.planificar(base, claves, [str(c) for c in carpetas or []])
            if not plan:
                return {"ok": False, "error": "No hay nada marcado para convertir"}
            soffice = recalc.find_soffice(get_settings().libreoffice_path)
            if soffice is None:
                return {"ok": False, "error": "LibreOffice no está instalado en este equipo: no se pueden hacer PDF"}
            trabajo = self._pdfs.iniciar(base, plan, lambda xlsx, destino: pdf_export.xlsx_a_pdf(xlsx, soffice, carpeta_pdf=destino), self._id_de(_quien))
            return {"ok": True, "trabajo": trabajo.publico()}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    def pdf_estado(self, id: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            return {"ok": True, "trabajo": self._pdfs.obtener(id, self._id_de(_quien), self._admin_de(_quien)).publico()}
        except KeyError as exc:
            return {"ok": False, "error": str(exc.args[0])}

    def pdf_descargar(self, id: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """The PDFs made, as a .zip (base64) keeping their folders."""
        try:
            nombre, datos = self._pdfs.comprimir(id, self._id_de(_quien), self._admin_de(_quien))
            return {"ok": True, "nombre": nombre, "datos": base64.b64encode(datos).decode("ascii")}
        except (KeyError, ValueError) as exc:
            return {"ok": False, "error": str(exc.args[0])}



    # ---- ruta de fusión: texto de cada paso y franja en el libro de rutas de fusión
    def redactar_fusion(self, plan: dict[str, Any]) -> dict[str, Any]:
        """The plan of the fusion route with the text of every step written again (after the user edited it)."""
        try:
            return {"ok": True, "plan": ruta_fusion_plan.redactar(plan)}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

    def exportar_fusion(self, plan: dict[str, Any], opciones: dict[str, Any] | None = None) -> dict[str, Any]:
        """Adds the fusion route as a new strip to the workbook of fusion routes (RUTA_FUSION_XLSX; remote mode: the server's)."""
        with self._lock_fusion:
            return exportar_fusion(plan, opciones or {})

    @staticmethod
    def _ruta_editada(puntos: Any) -> Any:
        """RutaFija of a route edited on the map (None when there is none): the budget uses it instead of asking Google."""
        return RutaFija(puntos) if puntos else None

    def estimar_presupuesto(self, lat: float, lon: float, metraje_final_m: float,
                            postes_existentes_m: list[float] | None = None, ruta: list[list[float]] | None = None,
                            postes_extra: int = 0, mufas_tocadas: int | None = None) -> dict[str, Any]:
        """Approximate budget of the main view (coordinate only, defaults from visor_estimacion).
        postes_existentes_m: new poles marked as existing on the map (route metres)."""

        def accion() -> dict[str, Any]:
            estimacion = presupuesto_visor.estimar(float(lat), float(lon), float(metraje_final_m), self._ruta_editada(ruta) or self._rutas,
                                                   presupuesto_visor.postes_marcados(postes_existentes_m),
                                                   presupuesto_visor.postes_a_mano(postes_extra),
                                                   None if mufas_tocadas is None else max(0, min(int(mufas_tocadas), 100)))
            return {"supuestos": estimacion["supuestos"], "campos": estimacion["campos"],
                    "resultado": presupuesto_visor.resultado_para_visor(estimacion["respuesta"])}
        return self._presupuesto(accion)

    def reglas_metraje(self) -> dict[str, Any]:
        """The route numbers of the business rules that give the metraje final (presupuesto.calcular_metraje_final): the viewer shows it while measuring
        (mapa/metraje.js applies the same rule in the page)."""
        try:
            ruta = presupuesto_visor.main.load_rules(get_settings().rules_path).get("route") or {}
            claves = ("safety_margin", "reserve_interval_m", "reserve_percent", "connection_reserve_m", "slack_per_endpoint_m", "metraje_multiplo_m")
            return {"ok": True, "route": {k: float(ruta.get(k) or 0) for k in claves}}
        except Exception as exc:                                 # noqa: BLE001  (the page then shows only the total)
            log.warning("Visor web: rules for the metraje failed (%s)", type(exc).__name__)
            return {"ok": False, "error": f"No se pudieron leer las reglas: {exc}"}

    def medir_ruta(self, puntos: list[list[float]], con_total: bool = False) -> dict[str, Any]:
        """Metraje final (business rules) of a line measured on the map; con_total also fills the Excel template and
        recalculates it (LibreOffice) to give the total. No Google involved."""
        if not con_total:
            try:
                return {"ok": True, "medicion": medicion.calcular(puntos)}
            except medicion.MedicionError as exc:
                return {"ok": False, "error": str(exc)}
            except Exception as exc:
                log.exception("Visor web: measurement failed")
                return {"ok": False, "error": f"Error inesperado ({type(exc).__name__}): {exc}. Detalle en logs/visor.log"}
        return self._presupuesto(lambda: medicion.estimar(puntos))

    def historial_presupuestos(self) -> dict[str, Any]:
        """Budgets saved by the viewer (output/visor; remote mode: the server's), newest first."""
        try:
            return {"ok": True, "presupuestos": presupuesto_visor.historial()}
        except OSError as exc:
            return {"ok": False, "error": f"No se pudo leer output/visor: {exc}"}

    def abrir_presupuesto_guardado(self, archivo: str) -> dict[str, Any]:
        """One budget of the history, shown in the result area (sheets, PDF, save as...)."""
        try:
            return {"ok": True, "resultado": a_json(presupuesto_visor.abrir_guardado(archivo))}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: saved budget %s failed", archivo)
            return {"ok": False, "error": f"No se pudo abrir el presupuesto ({type(exc).__name__})"}

    def hoja_excel(self, archivo: str, hoja: str, calculado: bool = True) -> dict[str, Any]:
        """One sheet of a visor budget as an HTML table (values, never formulas)."""
        try:
            if hoja not in presupuesto_visor.HOJAS:
                return {"ok": False, "error": "Hoja no válida"}
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            return {"ok": True, "html": excel_html.hoja_a_html(xlsx, hoja, bool(calculado))}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: sheet %s of %s failed", hoja, archivo)
            return {"ok": False, "error": f"No se pudo mostrar la hoja ({type(exc).__name__})"}

    def _pdf(self, xlsx: Path) -> Path:
        soffice = recalc.find_soffice(get_settings().libreoffice_path)
        if soffice is None:
            raise pdf_export.PdfExportError("LibreOffice no disponible")
        pdf_previo = xlsx.with_suffix(".pdf")
        try:                                                   # a PDF already made is kept in the database: no need to convert again, unless the Excel was edited since
            clave = pdf_previo.relative_to(presupuesto_visor.carpeta_visor().resolve()).as_posix()
            guardado = almacen_archivos.info("visor", clave)
            if guardado is not None and guardado["modificado_en"].timestamp() >= xlsx.stat().st_mtime:
                almacen_archivos.restaurar("visor", clave, pdf_previo)
        except ValueError:
            pass
        pdf = pdf_export.xlsx_a_pdf(xlsx, soffice)
        presupuesto_visor.subir_a_la_base()
        return pdf

    def subir_excel_editado(self, archivo: str, subida_id: str, _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """The Excel of a budget as the person edited it on their PC (uploaded with subir_iniciar / subir_parte / subir_fin): it replaces the one of the server, so the sheets and
        the PDF (made here) come out with the changes. Only an Excel that already exists in output/visor and is a real budget Excel (the two sheets of a budget)."""
        try:
            _, contenido = subidas.almacen.tomar(subida_id, self._id_de(_quien))
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            with self._lock_presupuesto:                                  # not while its PDF is being made
                version = presupuesto_visor.reemplazar_excel(xlsx, contenido)
            return {"ok": True, "version": version}
        except subidas.ErrorSubida as exc:
            return {"ok": False, "error": str(exc)}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        except ValueError as exc:                                         # not an Excel, not a budget, too big: a sentence for the person
            return {"ok": False, "error": str(exc)}

    def pdf_presupuesto(self, archivo: str) -> dict[str, Any]:
        """PDF of a visor budget (same pdf_export as the API) as base64, for the PDF tab."""
        try:
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            with self._lock_presupuesto:
                pdf = self._pdf(xlsx)
            return {"ok": True, "base64": base64.b64encode(pdf.read_bytes()).decode("ascii"), "nombre": pdf.name}
        except (FileNotFoundError, pdf_export.PdfExportError) as exc:
            return {"ok": False, "error": f"PDF no disponible: {exc}"}
        except Exception as exc:
            log.exception("Visor web: PDF of %s failed", archivo)
            return {"ok": False, "error": f"PDF no disponible ({type(exc).__name__})"}

    # ----------------------------------------------------------------------- formato BOM del presupuesto (visor_rutas/bom.py)
    def bom_abrir(self, archivo: str, forzar: bool = False) -> dict[str, Any]:
        """The BOM format of a budget of the history: it is made if the budget has none yet, or again if its Excel changed since (forzar: always, from the Excel)."""
        try:
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            return {"ok": True, "bom": a_json(bom.obtener(xlsx, forzar=bool(forzar)))}
        except (FileNotFoundError, bom.BomError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: BOM of %s failed", archivo)
            return {"ok": False, "error": f"No se pudo preparar el formato BOM ({type(exc).__name__})"}

    def bom_guardar(self, archivo: str, datos: dict[str, Any], _quien: dict[str, Any] | None = None) -> dict[str, Any]:
        """What the person corrected by hand in the BOM (a data, a line changed, added or removed)."""
        try:
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            return {"ok": True, "bom": a_json(bom.guardar_edicion(xlsx, datos, str(self._id_de(_quien) or "")))}
        except (FileNotFoundError, bom.BomError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: saving the BOM of %s failed", archivo)
            return {"ok": False, "error": f"No se pudo guardar el formato BOM ({type(exc).__name__})"}

    def bom_mapa(self, archivo: str) -> dict[str, Any]:
        """The route map of the BOM (the picture the Excel had), base64."""
        try:
            imagen = bom.mapa(presupuesto_visor.archivo_del_visor(archivo, (".xlsx",)))
            return {"ok": True, "base64": base64.b64encode(imagen).decode("ascii") if imagen else ""}
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.exception("Visor web: BOM map of %s failed", archivo)
            return {"ok": False, "error": f"No se pudo leer el mapa ({type(exc).__name__})"}

    def bom_pdf(self, archivo: str) -> dict[str, Any]:
        """PDF of the BOM format as base64 (the one already made is reused until something changes)."""
        try:
            xlsx = presupuesto_visor.archivo_del_visor(archivo, (".xlsx",))
            contenido, nombre = bom.pdf(xlsx)
            return {"ok": True, "base64": base64.b64encode(contenido).decode("ascii"), "nombre": nombre}
        except (FileNotFoundError, bom.BomError) as exc:
            return {"ok": False, "error": f"PDF no disponible: {exc}"}
        except Exception as exc:
            log.exception("Visor web: BOM PDF of %s failed", archivo)
            return {"ok": False, "error": f"PDF no disponible ({type(exc).__name__})"}


    # ----------------------------------------------------------------------- ventanas aparte
    # The Visio diagram and the editor of a mufa can live in their own window of Windows (moved to another screen, side by side with the
    # other one) to fill the mufa by hand from the diagram. They are the same page with `?ventana=<tipo>`: it shows only that window.




