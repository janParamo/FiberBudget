"""Caídas masivas: several clients go down at once and nobody gives a distance. Where must the crew go?

The NOC's list is pasted as it arrives («| MGA-ENT-OLT-001 | 0/2/3 | 34 | C30112 Cairo Orlando … - ID250970 |»).
- Each client is placed in the zone scheme with the same rules as a cut (ubicar_corte.elegir_lugar: the ID, the zone and the nearest mufa by its saved
  coordinate). Nobody can be asked about each one, so a client in doubt takes the zones of the clients already placed; if it is still in doubt, it is left
  out and said so.
- Its fibre is followed up to the node (ubicar_corte.recorrido -> "cadena": the splitters, fibres and cables it goes through, house -> node).
- Jan's rule: first keep looking for a connection. The suspect point is the deepest point that all of them share (a splitter, or a fibre between two
  mufas; else the same cable). With no common point before the node, they are grouped by the fibre they leave the node on, and each group gets its own
  suspect point the same way: its mufa (with the coordinate for the crew) and its splitter, if it has one.
Each triangulation is saved (redes.caidas) to look at it again. Later the list will come from Zabbix; for now it is entered by hand.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from collections import defaultdict
from typing import Any

from visor_rutas.redes import enlace_kmz, lienzo, proyectos, ubicar_corte
from visor_rutas.redes.db import DatosInvalidos, ErrorRedes, NoEncontrado

CODIGO = re.compile(r"\b(C\d{3,7})\b", re.I)
SEPARADORES = re.compile(r"(?:\s*[-/|;]\s*){2,}")
PUERTO = re.compile(r"^\d{1,2}/\d{1,2}/\d{1,3}$")                 # the OLT port: frame/slot/port
OLT = re.compile(r"\bOLT\b", re.I)
ONU = re.compile(r"^\d{1,4}$")
SOLO_ID = re.compile(r"^\d{5,7}$")                                  # an ID column with the number alone
BORDES = " \t-/|,;:"
LatLon = tuple[float, float]


# --------------------------------------------------------------------------- the list
def leer_lista(texto: Any) -> list[dict[str, Any]]:
    """[{codigo, id_servicio, nombre, olt, puerto, onu, linea}] from whatever arrives: the NOC's table (OLT | port | ONU | «C##### name / ID######»),
    columns copied from a sheet (tabs), or loose lines «C12345 name ID123456» with any separator; several clients on one line count apart.
    Jan: what matters is the code, the name and the ID. The OLT, port and ONU are found by their look, not by their place."""
    filas = []
    for linea in str(texto or "").splitlines():
        crudo = linea.strip()
        if not crudo:
            continue
        olt = puerto = onu = None
        if "|" in crudo or "\t" in crudo:
            celdas = [c.strip() for c in re.split(r"[|\t]", crudo)]
            celdas = [c for c in celdas if c]
            resto = []
            for k, c in enumerate(celdas):
                if puerto is None and PUERTO.match(c):
                    puerto = c
                elif olt is None and OLT.search(c) and not CODIGO.search(c):
                    olt = c
                elif puerto is not None and onu is None and ONU.match(c) and k and celdas[k - 1] == puerto:
                    onu = c
                else:
                    resto.append(f"ID{c}" if SOLO_ID.match(c) else c)
            cliente = " | ".join(resto)
        else:
            cliente = crudo
        marcas = list(CODIGO.finditer(cliente))
        trozos = ([cliente[m.start():(marcas[n + 1].start() if n + 1 < len(marcas) else len(cliente))] for n, m in enumerate(marcas)]
                  if len(marcas) > 1 else [cliente])
        for trozo in trozos:
            m = CODIGO.search(trozo)
            id_servicio = ubicar_corte._id_servicio(trozo)
            if not m and not id_servicio:
                continue
            nombre = ubicar_corte.ID_SERVICIO.sub(" ", CODIGO.sub(" ", trozo))
            nombre = SEPARADORES.sub(" / ", nombre)
            nombre = " ".join(nombre.split()).strip(BORDES)
            filas.append({"codigo": m.group(1).upper() if m else None, "id_servicio": id_servicio, "nombre": nombre, "olt": olt, "puerto": puerto,
                          "onu": onu, "linea": crudo})
    return filas


# --------------------------------------------------------------------------- where they converge
def _comun(grupo: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The deepest point (closest to the clients) of the chain of the first client that all the others go through: splitter or fibre first, then cable."""
    for tipos in (("splitter", "fibra"), ("cable",)):
        otras = [{e["clave"] for e in c["cadena"]} for c in grupo[1:]]
        for e in grupo[0]["cadena"]:
            if e["tipo"] in tipos and all(e["clave"] in o for o in otras):
                return e
    return None


def _agrupar(grupo: list[dict[str, Any]]) -> list[tuple[dict[str, Any] | None, list[dict[str, Any]]]]:
    """[(point, clients)]: one point when they converge; else a group per fibre out of the node, each with its own point."""
    if len(grupo) == 1:
        propia = next((e for e in grupo[0]["cadena"] if e["tipo"] in ("splitter", "fibra")), None)
        return [(propia, grupo)]
    e = _comun(grupo)
    if e is not None:
        return [(e, grupo)]
    partes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in grupo:
        fibras = [x["clave"] for x in c["cadena"] if x["tipo"] == "fibra"]
        partes[fibras[-1] if fibras else f"solo:{c['codigo']}"].append(c)
    if len(partes) == 1:                                               # the same way out and still nothing in common: each one alone
        return [r for c in grupo for r in _agrupar([c])]
    return [r for g in partes.values() for r in _agrupar(g)]


def _coordenada(lat: float, lon: float) -> str:
    return f"{lat:.5f}, {lon:.5f}"


JUNTOS_S = 30 * 60          # a cut takes its clients down at once (Jan): two down further apart than this are two separate problems


def _cayeron_juntos(clientes: list[dict[str, Any]]) -> bool:
    """True when at least two went down within JUNTOS_S of each other; without the times (a pasted list) only the count decides."""
    horas = []
    for c in clientes:
        try:
            horas.append(datetime.fromisoformat(str(c.get("desde"))).timestamp())
        except (TypeError, ValueError):
            return True
    horas.sort()
    return any(b - a <= JUNTOS_S for a, b in zip(horas, horas[1:]))


def _sospechoso(punto: dict[str, Any] | None, clientes: list[dict[str, Any]]) -> dict[str, Any]:
    if punto is None:                                                  # a single client whose fibre goes nowhere: its own place
        c = clientes[0]
        lat, lon = c["mufa"]["lat"], c["mufa"]["lon"]
        return {"tipo": "lugar", "nivel": "naranja", "mufa": c["mufa"]["nombre"], "lat": lat, "lon": lon, "coordenada": _coordenada(lat, lon), "splitter": None, "cable": None,
                "clientes": [c["codigo"]], "texto": c["mufa"]["nombre"]}
    m = punto["mufa"]
    detalle = punto["splitter"] or punto["cable"]
    # ICMP alone cannot tell fibre from power or equipment (Jan): two or more converging on a splitter or fibre is a probable cut; one alone is not confirmed
    nivel = "rojo" if len(clientes) >= 2 and punto["tipo"] in ("splitter", "fibra", "cable") and _cayeron_juntos(clientes) else "naranja"
    return {"tipo": punto["tipo"], "nivel": nivel, "mufa": m["nombre"], "lat": m["lat"], "lon": m["lon"], "coordenada": _coordenada(m["lat"], m["lon"]),
            "splitter": punto["splitter"], "cable": punto["cable"] if punto["tipo"] != "splitter" else None,
            "clientes": [c["codigo"] for c in clientes], "texto": f"{m['nombre']} · {detalle}" if detalle else m["nombre"], "clave": punto["clave"]}


def _seguidos(tramos: list[dict[str, Any]]) -> list[LatLon]:
    salida: list[LatLon] = []
    for t in tramos:
        for p in t["puntos"]:
            p = (float(p[0]), float(p[1]))
            if not salida or salida[-1] != p:
                salida.append(p)
    return salida


# --------------------------------------------------------------------------- the triangulation
def _ubicar(con: Any, actor: dict[str, Any], f: dict[str, Any], codigo: str, lugar: dict[str, Any], nota: str | None, kmz: Any) -> dict[str, Any]:
    inicio = ubicar_corte.red_elemento(con, lugar["mufa_id"])
    cerca = (float(inicio["lat"]), float(inicio["lon"]))
    # the drop of the client (house -> network) from the KMZ, as in the cut, so it is painted red too; oriented to the saved house when there is one
    linea = ubicar_corte._linea_del_codigo(kmz, codigo, cerca, f["id_servicio"] or lugar.get("id_servicio")) if kmz is not None else None
    cliente = ubicar_corte._con_casa_guardada(linea, ubicar_corte.casa_guardada(con, codigo, cerca), codigo)
    casa = tuple(cliente["casa"]) if cliente else None
    rec = ubicar_corte.recorrido(con, actor, lugar, casa=casa, acometida=cliente.get("acometida") if cliente else None, kmz=kmz)
    donde = casa or cerca
    return {"codigo": codigo, "nombre": lugar.get("nombre") or f["nombre"], "id_servicio": f["id_servicio"] or lugar.get("id_servicio"),
            "olt": f["olt"], "puerto": f["puerto"], "onu": f["onu"], "lugar": lugar["texto"], "eleccion": nota or "", "proyecto_id": lugar["proyecto_id"],
            "casa": [donde[0], donde[1]], "mufa": {"nombre": inicio["nombre"], "lat": float(inicio["lat"]), "lon": float(inicio["lon"])},
            "cadena": rec["cadena"], "tramos": rec["tramos"]}


def _sitio_por_nombre(kmz: Any, codigo: str, nombre: str) -> tuple[LatLon, dict[str, Any]] | None:
    """A client with several sites and no ID: the rest of its name («… - LEON», «Plaz Tonalli») against the names of its KMZ lines.
    Only the words that tell the lines apart count (not the client's name, which all of them carry). The line with strictly the most of them in common
    with `nombre` gives the site: (a point of it, {"nombre", "id_servicio"} for the tie at the same mufa); None when no line clearly wins."""
    if kmz is None or not nombre:
        return None
    try:
        filas = kmz.execute("SELECT id, nombre, descripcion, ST_AsGeoJSON(geom, 7) AS geo FROM red_lineas WHERE geom IS NOT NULL AND upper(nombre) ~ %s",
                            (f"^\\s*{re.escape(codigo)}([^0-9]|$)",)).fetchall()
    except Exception:                                                  # noqa: BLE001 - without the KMZ the site cannot be told; the other rules go on
        return None
    lineas = []
    for f in filas:
        m = CODIGO.search(f["nombre"] or "")
        partes = [p for p in enlace_kmz._de_geojson(f["geo"]) if p]
        if m and m.group(1).upper() == codigo and partes:
            resto = CODIGO.sub(" ", f["nombre"] or "")
            lineas.append((ubicar_corte._palabras(resto), resto.strip(), f.get("descripcion"), partes[0]))
    if len(lineas) < 2:
        return None
    comunes = frozenset.intersection(*[l[0] for l in lineas])
    buscadas = ubicar_corte._palabras(nombre) - comunes
    puntaje = sorted(((len((l[0] - comunes) & buscadas), n) for n, l in enumerate(lineas)), reverse=True)
    if puntaje[0][0] < 1 or puntaje[0][0] == puntaje[1][0]:
        return None
    palabras, resto, descripcion, linea = lineas[puntaje[0][1]]
    medio = linea[len(linea) // 2]
    return (float(medio[0]), float(medio[1])), {"nombre": " ".join(resto.split()), "id_servicio": ubicar_corte._id_servicio(descripcion)}


def analizar(con: Any, actor: dict[str, Any], filas: list[dict[str, Any]], kmz: Any) -> dict[str, Any]:
    """The triangulation of the rows of `leer_lista` (or of Zabbix's hosts), without saving it:
    {sospechosos: [{tipo, nivel, mufa, coordenada, lat, lon, splitter, cable, clientes, texto}], clientes: [...], no_ubicados: [...], resumen}.
    A row may carry `clave` (Zabbix's host): rows are told apart by it, so two hosts of the same client (two sites) both count."""
    clientes: list[dict[str, Any]] = []
    no_ubicados: list[dict[str, Any]] = []
    en_duda: list[tuple[dict[str, Any], str, list[dict[str, Any]], LatLon | None]] = []
    vistos: set[str] = set()
    total = 0

    def fuera(f: dict[str, Any], codigo: str | None, motivo: str, punto: LatLon | None = None) -> None:
        # the saved house («COORDENADA CLIENTES») only when it is sure: the site the host name chose, or the client's only saved house
        if punto is None and codigo:
            casas = ubicar_corte.casas_guardadas(con, codigo)
            punto = casas[0] if len(casas) == 1 else None
        no_ubicados.append({"codigo": codigo or f["id_servicio"], "nombre": f["nombre"], "puerto": f.get("puerto"), "motivo": motivo,
                            "clave": f.get("clave"), "host": f.get("host"), "desde": f.get("desde"),
                            "casa": [punto[0], punto[1]] if punto else None})

    def poner(f: dict[str, Any], codigo: str, lugar: dict[str, Any], nota: str | None) -> None:
        try:
            c = _ubicar(con, actor, f, codigo, lugar, nota, kmz)
            c.update({"clave": f.get("clave"), "host": f.get("host"), "desde": f.get("desde")})
            clientes.append(c)
        except (NoEncontrado, ErrorRedes) as exc:
            fuera(f, codigo, str(exc))

    for f in filas:
        codigo = f["codigo"] or (ubicar_corte._codigo_por_id(con, actor, f["id_servicio"]) if f["id_servicio"] else None)
        clave = f.get("clave") or codigo or f["id_servicio"]
        if clave in vistos:
            continue
        vistos.add(clave)
        total += 1
        if not codigo:
            fuera(f, None, f"{f['id_servicio']} no está en el esquema de ninguna zona que usted vea")
            continue
        lugares = ubicar_corte.ubicaciones(con, actor, codigo)
        if not lugares:
            listado = ubicar_corte.listado_sin_hilo(con, actor, codigo)
            fuera(f, codigo, f"está anotado en {listado} pero sin hilo asignado en el esquema" if listado
                  else "no está en el esquema de ninguna zona que usted vea")
            continue
        casas = ubicar_corte.casas_guardadas(con, codigo)
        punto = casas[0] if len(casas) == 1 else None
        kmz_cliente = None
        if len(lugares) > 1 and not f["id_servicio"]:
            sitio = _sitio_por_nombre(kmz, codigo, f["nombre"])
            if sitio is not None:
                punto, kmz_cliente = sitio
        lugar, nota, dudas = ubicar_corte.elegir_lugar(lugares, punto=punto, id_servicio=f["id_servicio"], kmz_cliente=kmz_cliente,
                                                       zonas=ubicar_corte.zonas_cerca(con, punto) if punto else None)
        if lugar is None:
            en_duda.append((f, codigo, dudas, punto))
        else:
            poner(f, codigo, lugar, nota)
    zonas = {c["proyecto_id"] for c in clientes}
    for f, codigo, dudas, punto in en_duda:                                   # the zones of the others decide; still in doubt: left out, and said so
        quedan = [u for u in dudas if u["proyecto_id"] in zonas]
        if len(quedan) == 1:
            poner(f, codigo, quedan[0], "Elegido por la zona de los otros clientes caídos")
        else:
            fuera(f, codigo, f"está en {len(dudas)} lugares del esquema y no se pudo decidir cuál", punto)

    sospechosos: list[dict[str, Any]] = []
    for punto_comun, grupo in (_agrupar(clientes) if clientes else []):
        s = _sospechoso(punto_comun, grupo)
        indice = len(sospechosos)
        sospechosos.append(s)
        for c in grupo:
            c["sospecha"] = indice
            c["nivel"] = s["nivel"]
            hasta = next((e["tramo"] for e in c["cadena"] if punto_comun is not None and e["clave"] == punto_comun["clave"]), 0)
            todo = _seguidos(c["tramos"])
            c["ruta_mapa"] = ubicar_corte._ruta_para_mapa(kmz, todo, _seguidos(c["tramos"][:hasta]), _seguidos(c["tramos"][hasta:]))
    salida = {"sospechosos": [{k: v for k, v in s.items() if k != "clave"} for s in sospechosos],
              "clientes": [{k: v for k, v in c.items() if k not in ("cadena", "tramos")} for c in clientes],
              "no_ubicados": no_ubicados, "resumen": f"{len(clientes)} de {total} ubicados"}
    return json.loads(json.dumps(salida))


def triangular(con: Any, actor: dict[str, Any], *, lista: str, kmz: Any = None) -> dict[str, Any]:
    """The list pasted in «Caídas masivas»: analizar + saved (redes.caidas). {..., caida_id}."""
    filas = leer_lista(lista)
    if not filas:
        raise DatosInvalidos({"lista": "pegue la lista de clientes caídos (C12345 …), una línea por cliente"})
    cerrar = kmz is None
    kmz = kmz if kmz is not None else lienzo.conexion_kmz()
    try:
        salida = analizar(con, actor, filas, kmz)
        salida["caida_id"] = _guardar(con, actor, lista, salida)
        return salida
    finally:
        if cerrar and kmz is not None:
            kmz.close()


# --------------------------------------------------------------------------- saved, to look at them again
def _guardar(con: Any, actor: dict[str, Any], lista: str, salida: dict[str, Any]) -> int:
    from psycopg.types.json import Jsonb
    fila = con.execute(
        "INSERT INTO redes.caidas (lista, resumen, sospechosos, proyecto_ids, resultado, creado_por) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        (str(lista), salida["resumen"], [s["texto"] for s in salida["sospechosos"]], sorted({c["proyecto_id"] for c in salida["clientes"]}),
         Jsonb(salida), actor.get("id"))).fetchone()
    return int(fila["id"])


def _visible(con: Any, actor: dict[str, Any], proyecto_ids: list[int], cache: dict[int, bool]) -> bool:
    for pid in proyecto_ids or []:
        if pid not in cache:
            cache[pid] = proyectos.puede_ver(con, actor, pid)
        if not cache[pid]:
            return False
    return True


def caidas_guardadas(con: Any, actor: dict[str, Any], *, texto: str | None = None, limite: int = 200) -> dict[str, Any]:
    """The saved triangulations the actor can see (all their zones), newest first; `texto` filters by what was pasted (a code, a name, a port)."""
    filtro, args = "c.borrado_en IS NULL", []
    t = " ".join(str(texto or "").split())
    if t:
        filtro += " AND c.lista ILIKE %s"
        args.append(f"%{t}%")
    filas = con.execute(
        "SELECT c.id, c.resumen, c.sospechosos, c.proyecto_ids, c.creado_en, u.nombre AS usuario FROM redes.caidas c "
        f"LEFT JOIN redes.usuarios u ON u.id = c.creado_por WHERE {filtro} ORDER BY c.creado_en DESC, c.id DESC LIMIT %s",
        (*args, max(1, min(int(limite), 1000)))).fetchall()
    cache: dict[int, bool] = {}
    return {"caidas": [{"id": f["id"], "resumen": f["resumen"], "sospechosos": list(f["sospechosos"] or []), "creado_en": f["creado_en"].isoformat(),
                        "usuario": f["usuario"]} for f in filas if _visible(con, actor, list(f["proyecto_ids"] or []), cache)]}


def caida_guardada(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    f = con.execute("SELECT c.*, u.nombre AS usuario FROM redes.caidas c LEFT JOIN redes.usuarios u ON u.id = c.creado_por "
                    "WHERE c.id = %s AND c.borrado_en IS NULL", (int(id),)).fetchone()
    if f is None or not _visible(con, actor, list(f["proyecto_ids"] or []), {}):
        raise NoEncontrado("Esa caída no está guardada o tiene clientes de un proyecto que usted no ve")
    return {**f["resultado"], "lista": f["lista"], "caida_id": f["id"],
            "guardado": {"id": f["id"], "creado_en": f["creado_en"].isoformat(), "usuario": f["usuario"]}}
