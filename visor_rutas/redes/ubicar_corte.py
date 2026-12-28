"""Ubicar un corte de fibra con la traza OTDR (reemplaza «Problemas»; diseño docs/superpowers/specs/2026-12-28-ubicar-corte-design.md).

1. El cliente: por su coordenada (la línea del cliente en el KMZ, la de la carpeta «FIBRA OPTICA», cuya punta libre es la casa) o por su código.
2. Dónde está en el esquema: el hilo de un cable en una mufa (`hilo_servicios`) o la salida de un splitter (`puerto_servicios`).
3. El recorrido: UNA sola línea, la fibra exacta del cliente de su casa al nodo (Jan: la traza se sigue midiendo aunque pase por un splitter). Se sigue con el
   trazado de la red (trazado.py): en cada mufa la fusión de ese hilo; en su splitter, de la salida del cliente a la entrada; y así hasta el nodo, en cascada.
   Cada tramo va por su trazo del KMZ (enlace_kmz) o, si no tiene, por el trazo a mano; la acometida, por la línea del cliente en el KMZ.
4. El metraje se camina tal cual sobre ese recorrido (sin descontar reservas), desde la punta elegida.
"""
import json
import math
import re
from typing import Any

from visor_rutas.redes import enlace_kmz, proyectos, trazado
from visor_rutas.redes.db import NoEncontrado, SinPermiso

LatLon = tuple[float, float]
CODIGO = re.compile(r"^\s*(C\d{3,7})\b\s*(.*)$", re.I)
BUSCAR_CERCANO_M = 500.0           # how far the nearest client is looked for, to say who it is when the typed coordinate is not close enough


def _codigo(texto: Any) -> str:
    return str(texto or "").strip().upper()


# --------------------------------------------------------------------------- the client
def cliente_por_coordenada(kmz: Any, lat: float, lon: float, radio_m: float) -> dict[str, Any]:
    """{"cliente": {...} | None, "mas_cercano": {...} | None} — the client line of the KMZ whose free end (the house) is nearest to (lat, lon).
    `cliente` only when that end is within `radio_m`; each is {"codigo", "nombre", "casa", "acometida" (house -> network), "distancia_m"}."""
    o, s, e, n = enlace_kmz._caja([(lat, lon)], BUSCAR_CERCANO_M)
    filas = kmz.execute("SELECT id, nombre, ST_AsGeoJSON(geom, 7) AS geo FROM red_lineas WHERE geom IS NOT NULL AND nombre ~* '^\\s*C[0-9]{3,7}' "
                        "AND geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)", (o, s, e, n)).fetchall()
    mejor = None
    for f in filas:
        m = CODIGO.match(f["nombre"] or "")
        if not m:
            continue
        for linea in enlace_kmz._de_geojson(f["geo"]):
            for punta, orden in ((linea[0], linea), (linea[-1], list(reversed(linea)))):
                d = enlace_kmz.distancia_m((lat, lon), punta)
                if mejor is None or d < mejor["distancia_m"]:
                    mejor = {"codigo": m.group(1).upper(), "nombre": m.group(2).strip(), "casa": punta, "acometida": orden, "distancia_m": round(d, 1)}
    return {"cliente": mejor if mejor and mejor["distancia_m"] <= radio_m else None, "mas_cercano": mejor}


def ubicaciones(con: Any, actor: dict[str, Any], codigo: str) -> list[dict[str, Any]]:
    """Where the client `codigo` is in the scheme: on a fibre of a cable at a mufa, or on a splitter output. Only the projects the actor sees."""
    codigo = _codigo(codigo)
    salida: list[dict[str, Any]] = []
    vistos: dict[int, bool] = {}

    def visible(pid: int) -> bool:
        if pid not in vistos:
            vistos[pid] = proyectos.puede_ver(con, actor, pid)
        return vistos[pid]

    red = trazado._Red(con)
    for f in con.execute(
            "SELECT s.hilo_id, h.numero, c.id AS cable_id, c.nombre AS cable, c.origen_id, c.destino_id, c.proyecto_id FROM redes.hilo_servicios s "
            "JOIN redes.hilos h ON h.id = s.hilo_id JOIN redes.cables c ON c.id = h.cable_id "
            "WHERE upper(s.codigo_cliente) = %s AND s.borrado_en IS NULL AND h.borrado_en IS NULL AND c.borrado_en IS NULL ORDER BY s.id", (codigo,)).fetchall():
        if not visible(f["proyecto_id"]):
            continue
        extremos = [x for x in (f["origen_id"], f["destino_id"]) if red.elemento(x)["tipo"] in ("mufa", "nodo", "odf")]
        libres = [x for x in extremos if not red.conexiones_hilo(x, f["hilo_id"])]
        for mid in (libres if len(libres) == 1 else extremos):
            m = red.elemento(mid)
            salida.append({"tipo": "hilo", "mufa_id": mid, "mufa": m["nombre"], "hilo_id": f["hilo_id"], "proyecto_id": f["proyecto_id"],
                           "texto": f"{m['nombre']} · {f['cable']} H{f['numero']}"})
    for f in con.execute(
            "SELECT x.puerto_id, pu.numero, s.id AS splitter_id, s.nombre AS splitter, s.mufa_id, m.nombre AS mufa, m.proyecto_id FROM redes.puerto_servicios x "
            "JOIN redes.puertos pu ON pu.id = x.puerto_id JOIN redes.splitters s ON s.id = pu.splitter_id JOIN redes.elementos m ON m.id = s.mufa_id "
            "WHERE upper(x.codigo_cliente) = %s AND x.borrado_en IS NULL AND s.borrado_en IS NULL AND m.borrado_en IS NULL ORDER BY x.id", (codigo,)).fetchall():
        if not visible(f["proyecto_id"]):
            continue
        salida.append({"tipo": "puerto", "mufa_id": f["mufa_id"], "mufa": f["mufa"], "puerto_id": f["puerto_id"], "splitter_id": f["splitter_id"],
                       "numero": f["numero"], "proyecto_id": f["proyecto_id"], "texto": f"{f['mufa']} · {f['splitter']} salida {f['numero']}"})
    for i, u in enumerate(salida, 1):
        u["id"] = i
    return salida


def listado_sin_hilo(con: Any, actor: dict[str, Any], codigo: str) -> str | None:
    """The mufa where the client is only listed (redes.mufa_clientes: no fibre, no port), to say so; None when it is not there either."""
    for f in con.execute("SELECT m.nombre, m.proyecto_id FROM redes.mufa_clientes x JOIN redes.elementos m ON m.id = x.mufa_id "
                         "WHERE upper(x.codigo_cliente) = %s AND x.borrado_en IS NULL AND m.borrado_en IS NULL ORDER BY x.id", (_codigo(codigo),)).fetchall():
        if proyectos.puede_ver(con, actor, f["proyecto_id"]):
            return f["nombre"]
    return None


# --------------------------------------------------------------------------- the path of the client's fibre up to the node
def _elegir(caminos: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The path that reaches the node (through a splitter if one does, then the shortest); else the one that goes farthest."""
    al_nodo = [c for c in caminos if c["fin"]["motivo"] == "nodo"]
    if al_nodo:
        return min(al_nodo, key=lambda c: (not any(p["tipo"] == "splitter" for p in c["pasos"]), c["distancia_m"]))
    return max(caminos, key=lambda c: (sum(1 for p in c["pasos"] if p["tipo"] == "tramo"), c["distancia_m"])) if caminos else None


def _a_mano(con: Any, cable_ids: list[int]) -> dict[int, list[LatLon]]:
    if not cable_ids:
        return {}
    filas = con.execute("SELECT id, ST_AsGeoJSON(geom, 7) AS geo FROM redes.cables WHERE id = ANY(%s)", (cable_ids,)).fetchall()
    return {f["id"]: (enlace_kmz._de_geojson(f["geo"]) or [[]])[0] for f in filas}


def recorrido(con: Any, actor: dict[str, Any], ubicacion: dict[str, Any], *, casa: LatLon | None, acometida: list[LatLon] | None) -> dict[str, Any]:
    """The client's fibre from the house to the node: {"tramos", "splitter_indice", "splitters", "fin", "avisos"} (see the module's docstring)."""
    red = trazado._Red(con)
    t = trazado._Trazado(red)
    inicio = red.elemento(int(ubicacion["mufa_id"]))
    if not proyectos.puede_ver(con, actor, int(ubicacion["proyecto_id"])):
        raise SinPermiso("No tiene acceso a este proyecto")
    propio: dict[str, Any] | None = None                          # the client's own cable when it is the drop (the fibre is fused at its mufa)
    if ubicacion["tipo"] == "puerto":
        caminos = list(t.extremo(inicio, None, None, int(ubicacion["puerto_id"]), [], 0.0, frozenset()))
    else:
        h = red.hilo(int(ubicacion["hilo_id"]))
        cable = red.cable(h["cable_id"])
        conexiones = red.conexiones_hilo(inicio["id"], h["id"])
        visto = frozenset({("h", h["id"])})
        if conexiones:
            caminos = []
            for c in conexiones:
                otro_hilo, otro_puerto = trazado._otro_extremo(c, hilo_id=h["id"])
                caminos += list(t.extremo(inicio, c["id"], otro_hilo, otro_puerto, [], 0.0, visto, fusion=otro_hilo is not None))
            propio = {"cable": cable, "hilo": h}
        else:
            siguiente = cable["destino_id"] if cable["origen_id"] == inicio["id"] else cable["origen_id"]
            caminos = list(t.por_hilo(h["id"], siguiente, [], 0.0, visto))
    camino = _elegir(caminos)
    if camino is None:
        raise NoEncontrado("La fibra de este cliente no continúa en el esquema: no hay recorrido que medir")
    avisos: list[str] = list(camino["avisos"])
    if len(caminos) > 1:
        avisos.append(f"La fibra del cliente tiene una sangría (sigue por {len(caminos)} lados): se tomó el camino que llega al nodo")
    fin = "nodo" if camino["fin"]["motivo"] == "nodo" else "sin_continuidad"
    if fin != "nodo":
        avisos.append(camino["fin"]["texto"] + ": el recorrido termina ahí")

    pasos = camino["pasos"]
    cable_ids = [p["cable"]["id"] for p in pasos if p["tipo"] == "tramo"] + ([propio["cable"]["id"]] if propio else [])
    kmz = enlace_kmz.trazos_de(con, cable_ids)
    mano = _a_mano(con, cable_ids)

    def puntos_de(cable_id: int, origen_id: int, desde_id: int) -> tuple[list[LatLon], str]:
        if cable_id in kmz:
            puntos, fuente = list(kmz[cable_id]["puntos"]), "kmz"
        else:
            puntos, fuente = list(mano.get(cable_id) or []), "a_mano"
        return (puntos if desde_id == origen_id else list(reversed(puntos))), fuente

    tramos: list[dict[str, Any]] = []
    if acometida and len(acometida) >= 2:
        tramos.append({"tipo": "acometida", "cable": None, "hilo": None, "desde": "Cliente", "hasta": inicio["nombre"], "puntos": [tuple(p) for p in acometida],
                       "fuente": "kmz", "longitud_m": round(enlace_kmz.largo_m(list(acometida)), 1)})
    elif propio is not None:
        c = propio["cable"]
        otro = c["destino_id"] if c["origen_id"] == inicio["id"] else c["origen_id"]
        puntos, fuente = puntos_de(c["id"], c["origen_id"], otro)
        tramos.append({"tipo": "acometida", "cable": {"id": c["id"], "nombre": c["nombre"]}, "hilo": propio["hilo"]["numero"], "desde": red.elemento(otro)["nombre"],
                       "hasta": inicio["nombre"], "puntos": puntos, "fuente": fuente, "longitud_m": round(enlace_kmz.largo_m(puntos), 1)})
    elif casa is not None:
        recta = [tuple(casa), (inicio["lat"], inicio["lon"])]
        tramos.append({"tipo": "acometida", "cable": None, "hilo": None, "desde": "Cliente", "hasta": inicio["nombre"], "puntos": recta,
                       "fuente": "recta", "longitud_m": round(enlace_kmz.largo_m(recta), 1)})
        avisos.append("La acometida no está en el KMZ: se midió en línea recta de la casa a " + inicio["nombre"])

    splitters: list[dict[str, Any]] = []
    for p in pasos:
        if p["tipo"] == "tramo":
            c = red.cable(p["cable"]["id"])
            puntos, fuente = puntos_de(c["id"], c["origen_id"], p["desde"]["id"])
            tramos.append({"tipo": "cable", "cable": {"id": c["id"], "nombre": c["nombre"]}, "hilo": p["hilo"]["numero"], "desde": p["desde"]["nombre"],
                           "hasta": p["hasta"]["nombre"], "puntos": puntos, "fuente": fuente, "longitud_m": round(enlace_kmz.largo_m(puntos), 1)})
        elif p["tipo"] == "splitter":
            puerto = red.con.execute("SELECT nombre FROM redes.splitters WHERE id = %s", (p["splitter_id"],)).fetchone()
            splitters.append({"mufa": p["en"]["nombre"], "nombre": puerto["nombre"] if puerto else "Splitter", "salida": p["salida"], "despues_de_tramo": len(tramos)})
    sin_kmz = [t["cable"]["nombre"] for t in tramos if t["tipo"] == "cable" and t["fuente"] == "a_mano"]
    return {"tramos": tramos, "splitter_indice": splitters[0]["despues_de_tramo"] if splitters else None, "splitters": splitters, "fin": fin,
            "avisos": avisos, "sin_trazo_kmz": sin_kmz}
