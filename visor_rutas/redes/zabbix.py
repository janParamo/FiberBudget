"""Caídas en vivo desde Zabbix, fase 1 (Jan, 2026-12-29).

The program asks Zabbix every minute, read-only, which hosts have the «Unavailable by ICMP ping» trigger in problem (trigger.get, nothing else: it never
writes to Zabbix). Only the hosts whose name starts with a client code are clients («C20810 Casa Pellas Chinandega ID245030 - INTER»); switches, OLTs and the
clients' own servers are left out. They are placed in the zone schema and grouped like «Caídas masivas» (caidas.analizar): red «corte probable» when two
or more converge on a splitter or fibre, orange «caído, causa sin confirmar» otherwise — ICMP alone cannot tell a cut from power or equipment (phase 2 will
read the OLT: dying-gasp / LOS / Rx power).

- redes.zabbix_caidas: who is down, since when, until when (a host per site: the key is Zabbix's host id).
- redes.caidas_vivo: the snapshot of now for the visor map (caidas_en_vivo), recomputed only when the set of down hosts changes; each new snapshot is also
  saved in redes.caidas («[Zabbix] …») to look at it again.
- The token never goes to the logs, the errors or the answers.
Settings: ZABBIX_ACTIVO, ZABBIX_URL, ZABBIX_TOKEN, ZABBIX_INTERVALO_S, ZABBIX_TRIGGER (config.zabbix_desde_entorno).
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

from visor_rutas import kayako
from visor_rutas.redes import caidas, enlace_kmz, lienzo, proyectos

log = logging.getLogger(__name__)
CLIENTE = re.compile(r"^\s*C\d{3,7}\b", re.I)
# equipment, not GPON fibre clients (Jan 2026-12-29): wireless links (PBE…, PTP, PTMP, AIRPAK/AIRPACK, NANOSTATION…), FortiGate firewalls (FGT…),
# access points, wifi and masters, anywhere as a word of the name; SU only at its start ("SU-22559-…")
INALAMBRICO = re.compile(r"(^|[\s_-])(PBE\w*|PTP|PTMP|AIRPA[CK]K?|NANOSTATION\w*|FGT\w*|AP|WIFI|MASTER)([\s_-]|$)|^\s*SU[\s_-]", re.I)
FORMATO = 2                 # the version of the live snapshot: a snapshot of an older version is recomputed even with the same hosts down
RECALCULAR_S = 10 * 60      # with the same hosts down, the snapshot is still recomputed this often (the zone schemas change)
SISTEMA = {"id": None, "nombre": "Zabbix", "rol": "administrador", "borrado_en": None}   # the cycle sees every zone; the answers are filtered per person


class ErrorZabbix(Exception):
    """Zabbix did not answer, or answered with an error. The message never carries the token."""


def _sin_token(texto: Any, token: str) -> str:
    t = str(texto or "")
    return t.replace(token, "***") if token else t


# --------------------------------------------------------------------------- asking Zabbix (read-only)
def problemas(url: str, token: str, trigger: str, *, post: Callable[..., Any] | None = None, timeout: float = 20) -> list[dict[str, Any]]:
    """[{hostid, host, nombre (the visible name), desde (iso)}] of the hosts whose trigger `trigger` is in problem now (trigger.get).
    The token goes as «Authorization: Bearer» (Zabbix 6.4+); an older Zabbix that refuses it gets it in «auth»."""
    if post is None:
        import requests
        post = requests.post
    params = {"output": ["triggerid", "description", "lastchange", "priority"], "filter": {"value": 1}, "search": {"description": trigger},
              "monitored": True, "skipDependent": False, "expandDescription": True, "selectHosts": ["hostid", "host", "name"]}

    def pedir(con_auth: bool) -> dict[str, Any]:
        cuerpo: dict[str, Any] = {"jsonrpc": "2.0", "method": "trigger.get", "params": params, "id": 1}
        cabeceras = {"Content-Type": "application/json-rpc"}
        if con_auth:
            cuerpo["auth"] = token
        else:
            cabeceras["Authorization"] = f"Bearer {token}"
        try:
            r = post(url, json=cuerpo, headers=cabeceras, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as exc:                                       # noqa: BLE001 - the message must not carry the token
            raise ErrorZabbix(f"Zabbix no responde ({type(exc).__name__}: {_sin_token(exc, token)[:200]})") from None

    datos = pedir(False)
    if "error" in datos and "auth" in _sin_token(datos["error"], token).lower():
        datos = pedir(True)
    if "error" in datos:
        e = datos["error"] or {}
        raise ErrorZabbix(f"Zabbix respondió con un error: {_sin_token(e.get('message'), token)} {_sin_token(e.get('data'), token)}".strip()[:300])
    salida = []
    for t in datos.get("result") or []:
        try:
            desde = datetime.fromtimestamp(int(t.get("lastchange") or 0), timezone.utc).isoformat()
        except (TypeError, ValueError):
            desde = datetime.now(timezone.utc).isoformat()
        for h in t.get("hosts") or []:
            salida.append({"hostid": str(h.get("hostid")), "host": h.get("host") or "", "nombre": h.get("name") or h.get("host") or "", "desde": desde})
    return salida


def filas_de_hosts(lista: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The hosts that are fibre clients (their name starts with a code and is not a wireless link) as rows of caidas.leer_lista, with clave = the host id, host and desde."""
    filas = []
    for h in lista:
        nombre = str(h.get("nombre") or "")
        if not CLIENTE.match(nombre) or INALAMBRICO.search(nombre):
            continue
        leidas = caidas.leer_lista(nombre)
        if leidas:
            filas.append({**leidas[0], "clave": str(h["hostid"]), "host": nombre, "desde": h.get("desde")})
    return filas


# --------------------------------------------------------------------------- the cycle
def _antiguo(f: dict[str, Any], limite: float | None) -> bool:
    if limite is None:
        return False
    try:
        return datetime.fromisoformat(str(f.get("desde"))).timestamp() < limite
    except (TypeError, ValueError):
        return False


def ciclo(con: Any, actor: dict[str, Any], actuales: list[dict[str, Any]], *, kmz: Any, max_dias: int = 0) -> dict[str, Any]:
    """One answer of Zabbix -> redes.zabbix_caidas up to date and the live snapshot. The snapshot is recomputed when the set of down hosts changed,
    when it is of an older version, or every RECALCULAR_S; it is saved in «Caídas guardadas» only when the set changed.
    Problems open longer than max_dias (0: no limit) are left out of the snapshot and only counted (clients cancelled, equipment gone)."""
    from psycopg.types.json import Jsonb
    todas = filas_de_hosts(actuales)
    limite = datetime.now(timezone.utc).timestamp() - max_dias * 86400 if max_dias else None
    filas = [f for f in todas if not _antiguo(f, limite)]
    antiguos = len(todas) - len(filas)
    claves = sorted({f["clave"] for f in filas})
    for f in todas:
        abierta = con.execute("SELECT id FROM redes.zabbix_caidas WHERE hostid = %s AND hasta IS NULL", (f["clave"],)).fetchone()
        if abierta:
            con.execute("UPDATE redes.zabbix_caidas SET visto_en = now(), host = %s WHERE id = %s", (f["host"], abierta["id"]))
        else:
            con.execute("INSERT INTO redes.zabbix_caidas (hostid, host, codigo, desde) VALUES (%s, %s, %s, %s)",
                        (f["clave"], f["host"], f["codigo"], f.get("desde") or datetime.now(timezone.utc)))
    con.execute("UPDATE redes.zabbix_caidas SET hasta = now() WHERE hasta IS NULL AND NOT (hostid = ANY(%s))", ([f["clave"] for f in todas],))
    previa = con.execute("SELECT claves, resultado, now() - actualizado_en < make_interval(secs => %s) AS reciente FROM redes.caidas_vivo WHERE id = 1",
                         (RECALCULAR_S,)).fetchone()
    mismas = previa is not None and sorted(previa["claves"] or []) == claves
    if mismas and previa["reciente"] and (previa["resultado"] or {}).get("formato") == FORMATO and (previa["resultado"] or {}).get("antiguos") == antiguos:
        con.execute("UPDATE redes.caidas_vivo SET ultima_consulta_ok = now(), error = NULL WHERE id = 1")
        return previa["resultado"]
    resultado = caidas.analizar(con, actor, filas, kmz) if filas else {"sospechosos": [], "clientes": [], "no_ubicados": [], "resumen": "0 de 0 ubicados"}
    resultado.update({"formato": FORMATO, "antiguos": antiguos, "max_dias": max_dias})
    con.execute("INSERT INTO redes.caidas_vivo (id, claves, resultado, actualizado_en, ultima_consulta_ok, error) VALUES (1, %s, %s, now(), now(), NULL) "
                "ON CONFLICT (id) DO UPDATE SET claves = EXCLUDED.claves, resultado = EXCLUDED.resultado, actualizado_en = now(), "
                "ultima_consulta_ok = now(), error = NULL", (claves, Jsonb(resultado)))
    if filas and not mismas:
        lista = "[Zabbix] " + "\n".join(f["host"] for f in filas)
        caidas._guardar(con, actor, lista, resultado)                  # each new snapshot is kept, to look at it again in «Caídas guardadas»
    log.info("Zabbix: %d down client host(s), %s", len(filas), resultado["resumen"])
    return resultado


# --------------------------------------------------------------------------- Kayako confirms the cuts
CERCA_M = 300               # a coordinate of a cut ticket this close to a down client's house or to its suspect point confirms it
TICKETS_CADA_S = 5 * 60     # Kayako is read this often, not every Zabbix round


def _cerca(punto: Any, ticket: dict[str, Any]) -> bool:
    if not punto:
        return False
    try:
        p = (float(punto[0]), float(punto[1]))
    except (TypeError, ValueError, IndexError):
        return False
    return any(enlace_kmz.distancia_m(p, (float(c[0]), float(c[1]))) <= CERCA_M for c in ticket.get("coordenadas") or [])


def _referencia(t: dict[str, Any], por: str) -> dict[str, Any]:
    return {"ticket": t.get("ticket"), "asunto": t.get("asunto"), "carpeta": t.get("carpeta"), "estado": t.get("estado"), "por": por}


def _tickets_de(cliente: dict[str, Any], tickets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The cut tickets that name the down client (its code, else its service ID) or have a coordinate near its house."""
    salida = []
    codigo, ident = str(cliente.get("codigo") or "").upper(), str(cliente.get("id_servicio") or "").upper().replace(" ", "")
    for t in tickets:
        if codigo and codigo in t.get("codigos", []):
            salida.append(_referencia(t, "código"))
        elif ident and ident in t.get("ids", []):
            salida.append(_referencia(t, "ID"))
        elif _cerca(cliente.get("casa"), t):
            salida.append(_referencia(t, "cercanía"))
    return salida


def confirmar(resultado: dict[str, Any], tickets: list[dict[str, Any]]) -> dict[str, Any]:
    """A copy of the live snapshot where the down clients named by a not closed cut ticket of Kayako (code, ID, or a coordinate ≤ CERCA_M from the house) are «confirmado»,
    and so are their suspect points (or a suspect point with a ticket coordinate near it). The stored snapshot is not changed."""
    import copy
    r = copy.deepcopy(resultado or {})
    if not tickets:
        return r
    por_sospecha: dict[int, list[dict[str, Any]]] = {}
    for c in r.get("clientes") or []:
        propios = _tickets_de(c, tickets)
        if propios:
            c["tickets"], c["nivel"] = propios, "confirmado"
            if c.get("sospecha") is not None:
                por_sospecha.setdefault(int(c["sospecha"]), []).extend(propios)
    for n in r.get("no_ubicados") or []:
        propios = _tickets_de(n, tickets)
        if propios:
            n["tickets"] = propios
    for i, s in enumerate(r.get("sospechosos") or []):
        propios = por_sospecha.get(i, []) + [_referencia(t, "cercanía") for t in tickets if _cerca((s.get("lat"), s.get("lon")), t)]
        unicos = list({t["ticket"]: t for t in propios}.values())
        if unicos:
            s["tickets"], s["nivel"] = unicos, "confirmado"
    return r


def guardar_tickets(con: Any, tickets: list[dict[str, Any]]) -> None:
    """The cut tickets just read from Kayako replace the previous ones (the live row is created if Zabbix has not answered yet)."""
    from psycopg.types.json import Jsonb
    con.execute("INSERT INTO redes.caidas_vivo (id, resultado, tickets, tickets_en, tickets_error) VALUES "
                "(1, '{\"sospechosos\": [], \"clientes\": [], \"no_ubicados\": []}'::jsonb, %s, now(), NULL) "
                "ON CONFLICT (id) DO UPDATE SET tickets = EXCLUDED.tickets, tickets_en = now(), tickets_error = NULL", (Jsonb(tickets),))


def marcar_error_tickets(con: Any, mensaje: str) -> None:
    """Kayako failed: the last tickets read stay, with the error."""
    con.execute("INSERT INTO redes.caidas_vivo (id, resultado, tickets_error) VALUES (1, '{\"sospechosos\": [], \"clientes\": [], \"no_ubicados\": []}'::jsonb, %s) "
                "ON CONFLICT (id) DO UPDATE SET tickets_error = EXCLUDED.tickets_error", (str(mensaje)[:300],))


def tickets_una_vez(con_conexion: Callable[[Callable[[Any], Any]], Any], *, leer: Callable[[], list[dict[str, Any]]] | None = None) -> None:
    """One reading of the cut tickets of Kayako (only with KAYAKO_DB_* in the .env); a failure is logged and kept, never stops the Zabbix thread."""
    if not kayako.configurada():
        return
    try:
        tickets = (leer or kayako.tickets_de_corte)()
    except Exception as exc:                                           # noqa: BLE001 - Kayako down must not stop the live outages
        mensaje = f"Kayako no responde ({type(exc).__name__}: {str(exc)[:150]})"
        log.warning("Zabbix: %s", mensaje)
        try:
            con_conexion(lambda con: marcar_error_tickets(con, mensaje))
        except Exception as otro:                                      # noqa: BLE001
            log.warning("Zabbix: the Kayako error could not be kept (%s)", type(otro).__name__)
        return
    try:
        con_conexion(lambda con: guardar_tickets(con, tickets))
    except Exception as exc:                                           # noqa: BLE001
        log.warning("Zabbix: the Kayako tickets could not be kept (%s)", type(exc).__name__)


def marcar_error(con: Any, mensaje: str) -> None:
    """Zabbix failed: the last snapshot stays, with the error (the map says since when there is no data)."""
    con.execute("INSERT INTO redes.caidas_vivo (id, resultado, error) VALUES (1, '{\"sospechosos\": [], \"clientes\": [], \"no_ubicados\": []}'::jsonb, %s) "
                "ON CONFLICT (id) DO UPDATE SET error = EXCLUDED.error", (str(mensaje)[:300],))


def caidas_en_vivo(con: Any, actor: dict[str, Any]) -> dict[str, Any]:
    """The live snapshot for the visor map and the «En vivo» tab, only with the clients of the zones the person sees."""
    import config
    try:
        activo = bool(config.zabbix_desde_entorno()["activo"])
    except RuntimeError:
        activo = False
    f = con.execute("SELECT resultado, actualizado_en, ultima_consulta_ok, error, tickets, tickets_en, tickets_error FROM redes.caidas_vivo WHERE id = 1").fetchone()
    vacio = {"activo": activo, "actualizado_en": None, "ultima_consulta_ok": None, "error": None, "sospechosos": [], "clientes": [], "no_ubicados": [],
             "resumen": "", "antiguos": 0, "tickets_en": None, "tickets_error": None}
    if f is None:
        return vacio
    r = confirmar(f["resultado"] or {}, f["tickets"] or [])
    vistos: dict[int, bool] = {}

    def ve(pid: Any) -> bool:
        if pid is None:
            return True
        if pid not in vistos:
            vistos[pid] = proyectos.puede_ver(con, actor, int(pid))
        return vistos[pid]

    indices = {}
    sospechosos = []
    clientes = [c for c in r.get("clientes") or [] if ve(c.get("proyecto_id"))]
    codigos = {c["codigo"] for c in clientes}
    for i, s in enumerate(r.get("sospechosos") or []):
        propios = [c for c in s.get("clientes") or [] if c in codigos]
        if propios:
            indices[i] = len(sospechosos)
            sospechosos.append({**s, "clientes": propios})
    for c in clientes:
        c["sospecha"] = indices.get(c.get("sospecha"))
    return {**vacio, "actualizado_en": f["actualizado_en"].isoformat() if f["actualizado_en"] else None,
            "ultima_consulta_ok": f["ultima_consulta_ok"].isoformat() if f["ultima_consulta_ok"] else None, "error": f["error"],
            "sospechosos": sospechosos, "clientes": clientes, "no_ubicados": r.get("no_ubicados") or [], "resumen": r.get("resumen") or "",
            "antiguos": int(r.get("antiguos") or 0), "max_dias": int(r.get("max_dias") or 0),
            "tickets_en": f["tickets_en"].isoformat() if f["tickets_en"] else None, "tickets_error": f["tickets_error"]}


# --------------------------------------------------------------------------- the thread of the service
_parar = threading.Event()


def una_vez(cfg: dict[str, Any], con_conexion: Callable[[Callable[[Any], Any]], Any], *, consultar: Callable[..., list[dict[str, Any]]] = problemas) -> None:
    """One round: ask Zabbix and run the cycle; any error is logged (without the token) and kept on the snapshot."""
    try:
        actuales = consultar(cfg["url"], cfg["token"], cfg["trigger"])
    except ErrorZabbix as exc:
        log.warning("Zabbix: %s", exc)
        try:
            con_conexion(lambda con: marcar_error(con, str(exc)))
        except Exception as otro:                                      # noqa: BLE001 - the thread must go on to the next round
            log.warning("Zabbix: the error could not be kept (%s)", type(otro).__name__)
        return

    def correr(con: Any) -> None:
        kmz = lienzo.conexion_kmz()
        try:
            ciclo(con, SISTEMA, actuales, kmz=kmz, max_dias=int(cfg.get("max_dias") or 0))
        finally:
            if kmz is not None:
                kmz.close()
    try:
        con_conexion(correr)
    except Exception as exc:                                           # noqa: BLE001 - the thread must go on to the next round
        log.warning("Zabbix: the outages could not be placed (%s: %s)", type(exc).__name__, _sin_token(exc, cfg["token"])[:200])


def arrancar(cfg: dict[str, Any], con_conexion: Callable[[Callable[[Any], Any]], Any], *, consultar: Callable[..., list[dict[str, Any]]] = problemas,
             leer_tickets: Callable[[], list[dict[str, Any]]] | None = None) -> threading.Thread | None:
    """Starts the thread that asks Zabbix every `intervalo_s` seconds (None when ZABBIX_ACTIVO is off)."""
    if not cfg.get("activo"):
        return None
    _parar.clear()

    def bucle() -> None:
        log.info("Zabbix: live outages on, asking every %ss for «%s»%s", cfg["intervalo_s"], cfg["trigger"],
                 "; Kayako confirms the cuts" if kayako.configurada() else "")
        ultima_kayako = 0.0
        while not _parar.is_set():
            if time.monotonic() - ultima_kayako >= TICKETS_CADA_S or not ultima_kayako:
                ultima_kayako = time.monotonic()
                tickets_una_vez(con_conexion, leer=leer_tickets)
            una_vez(cfg, con_conexion, consultar=consultar)
            _parar.wait(cfg["intervalo_s"])
    hilo = threading.Thread(target=bucle, name="zabbix-caidas", daemon=True)
    hilo.start()
    return hilo


def detener() -> None:
    _parar.set()
