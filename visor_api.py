"""Quién llama, para la app de campo, la planificación y la interfaz web: la persona de una sesión (cookie) o de una clave, el límite de consultas por hora, el rol
de cada persona y la Api local compartida.

Ya no hay endpoints del visor aquí: la interfaz web usa POST /api/<método> (visor_rutas/api_web.py). Quedan:
  - la persona de la sesión web («#id:N», `persona_de_sesion`);
  - las claves de la app de campo y de la planificación (X-Visor-Key): CAMPO_API_KEYS (técnicos) y VISOR_API_KEYS (quienes revisan lo de campo con clave);
    el archivo .env se vuelve a leer cuando cambia;
  - el límite VISOR_RATE_LIMIT_PER_HOUR por persona y hora, y el rol de cada persona (30 s de caché).
"""
import logging
import os
import secrets
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from fastapi import Header, HTTPException, Request

log = logging.getLogger("visor_api")

VERSION = "1.0"
LIMITE_POR_DEFECTO = 60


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

    def uso(self, persona: str, ahora: float | None = None) -> tuple[int, float | None]:
        """(queries in the last hour, seconds until the oldest one stops counting — None when there are none). It does not count a new one."""
        ahora = time.time() if ahora is None else ahora
        with self._lock:
            consultas = self._consultas.get(persona)
            if not consultas:
                return 0, None
            while consultas and ahora - consultas[0] >= 3600:
                consultas.popleft()
            return len(consultas), (max(0.0, 3600 - (ahora - consultas[0])) if consultas else None)

    def reiniciar(self) -> None:
        with self._lock:
            self._consultas.clear()


limitador = Limitador()


def consumo_google(usuario: dict[str, Any]) -> dict[str, Any]:
    """What the person has used of their hourly limit of Google queries (for the bar of the user section): {sin_limite} for the super administrator, else
    {usadas, limite, restantes, libera_en_min (minutes until one more is free, when none is left), propio (the limit was set for them)}."""
    if usuario.get("rol") == "super_administrador":
        return {"sin_limite": True}
    propio = usuario.get("limite_consultas_hora")
    limite = int(propio or limite_por_hora())
    usadas, libera = limitador.uso(f"#id:{usuario['id']}")
    return {"sin_limite": False, "usadas": usadas, "limite": limite, "restantes": max(0, limite - usadas), "propio": bool(propio),
            "libera_en_min": (max(1, round(libera / 60)) if libera is not None and usadas >= limite else None)}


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




TTL_ROL_S = 30
_roles: dict[str, tuple[float, str | None]] = {}
_roles_lock = threading.Lock()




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
