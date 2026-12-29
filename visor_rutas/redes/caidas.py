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
from collections import defaultdict
from typing import Any

from visor_rutas.redes import lienzo, proyectos, ubicar_corte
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


def _sospechoso(punto: dict[str, Any] | None, clientes: list[dict[str, Any]]) -> dict[str, Any]:
    if punto is None:                                                  # a single client whose fibre goes nowhere: its own place
        c = clientes[0]
        lat, lon = c["mufa"]["lat"], c["mufa"]["lon"]
        return {"tipo": "lugar", "mufa": c["mufa"]["nombre"], "lat": lat, "lon": lon, "coordenada": _coordenada(lat, lon), "splitter": None, "cable": None,
                "clientes": [c["codigo"]], "texto": c["mufa"]["nombre"]}
    m = punto["mufa"]
    detalle = punto["splitter"] or punto["cable"]
    return {"tipo": punto["tipo"], "mufa": m["nombre"], "lat": m["lat"], "lon": m["lon"], "coordenada": _coordenada(m["lat"], m["lon"]),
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


def triangular(con: Any, actor: dict[str, Any], *, lista: str, kmz: Any = None) -> dict[str, Any]:
    """{sospechosos: [{tipo, mufa, coordenada, lat, lon, splitter, cable, clientes, texto}], clientes: [...], no_ubicados: [{codigo, nombre, motivo}],
    resumen: «N de M ubicados», caida_id}."""
    filas = leer_lista(lista)
    if not filas:
        raise DatosInvalidos({"lista": "pegue la lista de clientes caídos (C12345 …), una línea por cliente"})
    cerrar = kmz is None
    kmz = kmz if kmz is not None else lienzo.conexion_kmz()
    try:
        clientes: list[dict[str, Any]] = []
        no_ubicados: list[dict[str, Any]] = []
        en_duda: list[tuple[dict[str, Any], str, list[dict[str, Any]]]] = []
        vistos: set[str] = set()
        total = 0

        def fuera(f: dict[str, Any], codigo: str | None, motivo: str) -> None:
            no_ubicados.append({"codigo": codigo or f["id_servicio"], "nombre": f["nombre"], "puerto": f["puerto"], "motivo": motivo})

        def poner(f: dict[str, Any], codigo: str, lugar: dict[str, Any], nota: str | None) -> None:
            try:
                clientes.append(_ubicar(con, actor, f, codigo, lugar, nota, kmz))
            except (NoEncontrado, ErrorRedes) as exc:
                fuera(f, codigo, str(exc))

        for f in filas:
            codigo = f["codigo"] or (ubicar_corte._codigo_por_id(con, actor, f["id_servicio"]) if f["id_servicio"] else None)
            clave = codigo or f["id_servicio"]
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
            lugar, nota, dudas = ubicar_corte.elegir_lugar(lugares, punto=punto, id_servicio=f["id_servicio"], kmz_cliente=None,
                                                           zonas=ubicar_corte.zonas_cerca(con, punto) if punto else None)
            if lugar is None:
                en_duda.append((f, codigo, dudas))
            else:
                poner(f, codigo, lugar, nota)
        zonas = {c["proyecto_id"] for c in clientes}
        for f, codigo, dudas in en_duda:                               # the zones of the others decide; still in doubt: left out, and said so
            quedan = [u for u in dudas if u["proyecto_id"] in zonas]
            if len(quedan) == 1:
                poner(f, codigo, quedan[0], "Elegido por la zona de los otros clientes caídos")
            else:
                fuera(f, codigo, f"está en {len(dudas)} lugares del esquema y no se pudo decidir cuál")

        sospechosos: list[dict[str, Any]] = []
        for punto, grupo in (_agrupar(clientes) if clientes else []):
            s = _sospechoso(punto, grupo)
            indice = len(sospechosos)
            sospechosos.append(s)
            for c in grupo:
                c["sospecha"] = indice
                hasta = next((e["tramo"] for e in c["cadena"] if punto is not None and e["clave"] == punto["clave"]), 0)
                todo = _seguidos(c["tramos"])
                sin = _seguidos(c["tramos"][:hasta])
                con_servicio = _seguidos(c["tramos"][hasta:])
                c["ruta_mapa"] = ubicar_corte._ruta_para_mapa(kmz, todo, sin, con_servicio)
        sospechosos = [{k: v for k, v in s.items() if k != "clave"} for s in sospechosos]
        salida = {"sospechosos": sospechosos,
                  "clientes": [{k: v for k, v in c.items() if k not in ("cadena", "tramos")} for c in clientes],
                  "no_ubicados": no_ubicados, "resumen": f"{len(clientes)} de {total} ubicados"}
        salida = json.loads(json.dumps(salida))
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
