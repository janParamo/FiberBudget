"""Vincular las mufas de la red (y las del KMZ) con sus nodos del Visio.

Dos problemas, dos herramientas:

  1. `reenlazar`: cada importación de los diagramas RENUMERA los nodos del Visio (`red_fibra.nodos.id`), pero la mufa migrada guardaba solo ese número (`ref_visio.nodo_id`):
     pasado un tiempo apuntaba a OTRA mufa («la gran mayoría no están asignadas»). Lo estable es la `clave` del nodo (nombre normalizado + coordenada a 4 decimales, la misma de la
     migración): se busca el nodo actual con esa clave y se corrige el número. NUNCA pisa lo que una persona asignó a mano (su `nombre_visio` ya no es el de la clave).
  2. `mufa_visio_kmz`: una mufa del KMZ que no tiene mufa migrada y cuyo nombre no coincide letra por letra con el del Visio («MF X» en el KMZ, «MUFA X IDEAY» en el Visio): busca el nodo por
     el nombre sin el prefijo MF/MC/MUFA (sus palabras contenidas en las del nodo), por el texto del comentario («MF APARECE EN DIAGRAMA MF Y») y por el texto escrito dentro de los diagramas.
     Solo lee: no asigna nada; el visor abre el diagrama que devuelve.
"""
import logging
import math
import re
import unicodedata
from typing import Any

from visor_rutas.redes import usuarios
from visor_rutas.redes.db import SinPermiso
from visor_rutas.redes.migrar_visio import clave_nodo

log = logging.getLogger(__name__)

RADIO_NOMBRE_M = 300          # nombre parecido (palabras contenidas): el nodo del Visio debe estar así de cerca
RADIO_EXACTO_M = 1500         # mismo nombre (MF = MC = MUFA): tolerancia de la coordenada
RADIO_TEXTO_M = 300           # el nombre está escrito dentro de un diagrama: el nodo de ese diagrama más cercano, hasta aquí
# palabras que no distinguen una mufa de otra
SOBRAN = {"de", "del", "la", "las", "los", "el", "y", "en", "a", "mufa", "mf", "mc", "col", "colonia", "res", "residencial", "urb", "interna", "interno", "ideay", "fosc", "pozo"}
GENERICAS = {"corte", "cortes", "continuidad", "sin", "info", "nodo", "mn", "uf", "ufinet", "aerea", "aereo", "plana", "lado", "derecho", "izquierdo"}


def _plano(texto: Any) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def canonico(texto: Any) -> str:
    """Como el visor: MF, MC y MUFA(S) son la misma palabra."""
    return " ".join(re.sub(r"\b(mf|mc|mufas?)\b", "mufa", _plano(texto)).split())


def palabras(texto: Any) -> set[str]:
    return {w for w in canonico(texto).split() if w not in SOBRAN}


def _metros(lat1: Any, lon1: Any, lat2: Any, lon2: Any) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return math.inf
    return math.hypot((lat1 - lat2) * 111320.0, (lon1 - lon2) * 111320.0 * math.cos(math.radians(lat1)))


# --------------------------------------------------------------------------- 1. re-enlazar por la clave estable

def reenlazar(con: Any, actor: dict[str, Any], *, aplicar: bool = True) -> dict[str, Any]:
    """Corrige `ref_visio.nodo_id` de las mufas migradas con la clave estable del nodo. {"revisadas", "ya_bien", "corregidas", "a_mano", "sin_nodo", "aplicado"};
    con `aplicar=False` solo cuenta."""
    if not usuarios.puede_subir(actor):
        raise SinPermiso("Solo un administrador o un verificador puede re-enlazar las mufas con el Visio")
    return _reenlazar(con, aplicar)


def reenlazar_tras_importar() -> dict[str, Any] | None:
    """Lo que corre solo al terminar el importador de diagramas (los nodos acaban de renumerarse). Nunca falla: si no hay base de redes, no hace nada."""
    from visor_rutas.redes import db
    try:
        con = db.conectar()
    except Exception:
        return None
    try:
        return _reenlazar(con, True)
    except Exception:
        log.exception("Visio: no se pudieron re-enlazar las mufas tras importar")
        return None
    finally:
        con.close()


def _reenlazar(con: Any, aplicar: bool) -> dict[str, Any]:
    nodos = con.execute("SELECT id, nombre, nombre_normalizado, lat, lon, zona FROM red_fibra.nodos").fetchall()
    por_clave = {clave_nodo(n): n for n in nodos}
    por_nombre: dict[str, list[dict[str, Any]]] = {}
    for n in nodos:
        por_nombre.setdefault(_plano(n["nombre"]), []).append(n)
    filas = con.execute(
        "SELECT e.id, e.ref_visio ->> 'clave' AS clave, e.ref_visio ->> 'nodo_id' AS nodo_id, e.ref_visio ->> 'nombre_visio' AS nombre_visio, "
        "ST_Y(e.ubicacion::geometry) AS lat, ST_X(e.ubicacion::geometry) AS lon "
        "FROM redes.elementos e WHERE e.borrado_en IS NULL AND e.ref_visio ? 'clave' AND e.ref_visio ? 'nodo_id' "
        "AND coalesce((e.ref_visio ->> 'sin_visio')::boolean, false) = false ORDER BY e.id").fetchall()
    cuenta = {"revisadas": len(filas), "ya_bien": 0, "corregidas": 0, "por_nombre": 0, "a_mano": 0, "ambiguas": 0, "sin_nodo": 0}
    cambios: list[tuple[int, str, int]] = []
    usados: set[int] = set()
    pendientes = []
    for f in filas:
        n = por_clave.get(f["clave"])
        if n is None:
            pendientes.append(f)
        elif str(n["id"]) == str(f["nodo_id"]):
            cuenta["ya_bien"] += 1
            usados.add(n["id"])
        elif _plano(f["nombre_visio"]) not in (_plano(n["nombre"]), _plano(n["nombre_normalizado"])):
            cuenta["a_mano"] += 1                         # una persona la asignó a otra mufa del Visio: no se toca
        else:
            cuenta["corregidas"] += 1
            cambios.append((f["id"], n["nombre"], n["id"]))
            usados.add(n["id"])
    # la clave ya no coincide (el nombre o la coordenada cambiaron en la actualización): por el nombre del Visio guardado, y entre varios iguales el más cercano (hasta 300 m)
    for f in pendientes:
        iguales = [n for n in por_nombre.get(_plano(f["nombre_visio"]), []) if n["id"] not in usados]
        if not iguales:
            cuenta["sin_nodo"] += 1
            continue
        elegido = None
        if len(iguales) == 1 and (iguales[0]["lat"] is None or f["lat"] is None or _metros(f["lat"], f["lon"], iguales[0]["lat"], iguales[0]["lon"]) <= RADIO_EXACTO_M):
            elegido = iguales[0]
        elif f["lat"] is not None:
            cerca = sorted((_metros(f["lat"], f["lon"], n["lat"], n["lon"]), n["id"], n) for n in iguales if n["lat"] is not None)
            if cerca and cerca[0][0] <= RADIO_NOMBRE_M and (len(cerca) == 1 or cerca[1][0] - cerca[0][0] > 20):
                elegido = cerca[0][2]
        if elegido is None:
            cuenta["ambiguas"] += 1
            continue
        usados.add(elegido["id"])
        cuenta["por_nombre"] += 1
        if str(elegido["id"]) != str(f["nodo_id"]):
            cambios.append((f["id"], elegido["nombre"], elegido["id"]))
    if aplicar and cambios:
        with con.transaction():
            for elemento_id, nombre, nodo_id in cambios:
                con.execute("UPDATE redes.elementos SET ref_visio = ref_visio || jsonb_build_object('nodo_id', %s::int, 'nombre_visio', %s::text) WHERE id = %s",
                            (nodo_id, nombre, elemento_id))
    return {**cuenta, "aplicado": bool(aplicar)}


# --------------------------------------------------------------------------- 2. mufa del KMZ → nodo del Visio por nombre, comentario y textos de los diagramas

def _candidatos(con: Any) -> list[dict[str, Any]]:
    filas = con.execute(
        "SELECT n.id, n.nombre, n.tipo, n.zona, n.lat, n.lon, n.fuente_coord, n.notas, "
        "(SELECT count(DISTINCT a.archivo_id) FROM red_fibra.nodo_apariciones a JOIN red_fibra.archivos f ON f.id = a.archivo_id "
        " WHERE a.nodo_id = n.id AND f.estado = 'ok' AND f.formato <> 'xlsx') AS diagramas "
        "FROM red_fibra.nodos n WHERE n.tipo <> 'CLIENTE'").fetchall()
    return [dict(f) for f in filas if f["diagramas"]]


def _por_nombre(nodos: list[dict[str, Any]], nombre: str, lat: Any, lon: Any, radio: float) -> dict[str, Any] | None:
    """Nodo con el mismo nombre (canónico) o cuyas palabras contienen las del nombre (o al revés), el más cercano dentro de `radio`."""
    c, w = canonico(nombre), palabras(nombre)
    mejores: list[tuple[float, dict[str, Any], str]] = []
    for n in nodos:
        d = _metros(lat, lon, n["lat"], n["lon"])
        if canonico(n["nombre"]) == c and (d <= RADIO_EXACTO_M or n["lat"] is None):
            mejores.append((d if d != math.inf else RADIO_EXACTO_M, n, "nombre"))
            continue
        wn = palabras(n["nombre"])
        if not w or not wn or w <= GENERICAS or wn <= GENERICAS:
            continue
        if (w <= wn or wn <= w) and len(w & wn) >= min(2, len(w), len(wn)) and d <= radio:          # sin coordenada solo vale el mismo nombre: no hay forma de comprobar que es la misma mufa
            mejores.append((d, n, "palabras"))
    if not mejores:
        return None
    mejores.sort(key=lambda x: (x[2] != "nombre", x[0]))
    return {**mejores[0][1], "metodo": mejores[0][2], "distancia_m": None if mejores[0][0] == math.inf else round(mejores[0][0], 1)}


def _diagrama_del_comentario(descripcion: Any) -> str | None:
    """«MF APARECE EN DIAGRAMA MF LADO DERECHO IDEAY»: el nombre de la mufa del Visio en cuyo diagrama está dibujada."""
    texto = re.sub(r"<br\s*/?>", "\n", str(descripcion or ""), flags=re.I)
    m = re.search(r"APARECEN?\s+EN\s+(?:EL\s+)?DIAGRAMA\s+(?:DE\s+)?(.+)", texto, re.I)
    if not m:
        return None
    linea = m.group(1).splitlines()[0]
    linea = re.split(r"\s+-\s+|\s*\d{1,2}\.\d{4,}", linea)[0].strip()
    return linea or None


def _por_texto_de_diagrama(con: Any, nodos: list[dict[str, Any]], nombre: str, lat: Any, lon: Any) -> dict[str, Any] | None:
    """El nombre está escrito dentro de algún diagrama aunque no sea un nodo: el nodo más cercano de ESE diagrama (el visor abre su imagen)."""
    c = canonico(nombre)
    w = [x for x in canonico(nombre).split() if x != "mufa"]
    if not w or lat is None or lon is None:
        return None
    archivos = {f["archivo_id"] for f in con.execute(
        "SELECT DISTINCT t.archivo_id, t.texto FROM red_fibra.textos_crudos t JOIN red_fibra.archivos f ON f.id = t.archivo_id "
        "WHERE f.estado = 'ok' AND f.formato <> 'xlsx' AND t.texto ILIKE %s", (f"%{w[0]}%",)).fetchall() if canonico(f["texto"]) == c or c in canonico(f["texto"]).split("\n")}
    if not archivos:
        return None
    por_id = {n["id"]: n for n in nodos}
    cerca = [(_metros(lat, lon, por_id[f["nodo_id"]]["lat"], por_id[f["nodo_id"]]["lon"]), por_id[f["nodo_id"]]) for f in con.execute(
        "SELECT DISTINCT nodo_id FROM red_fibra.nodo_apariciones WHERE archivo_id = ANY(%s)", (list(archivos),)).fetchall() if f["nodo_id"] in por_id]
    cerca = sorted((x for x in cerca if x[0] <= RADIO_TEXTO_M), key=lambda x: x[0])
    return {**cerca[0][1], "metodo": "texto_diagrama", "distancia_m": round(cerca[0][0], 1)} if cerca else None


def mufa_visio_kmz(con: Any, actor: dict[str, Any], *, nombre: str, descripcion: str | None = None, lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
    """{"nodo": {id, nombre, tipo, zona, lat, lon, diagramas, metodo, distancia_m} | None}: el nodo del Visio de una mufa del KMZ cuando la búsqueda directa no lo encontró."""
    nombre = " ".join(str(nombre or "").split())
    if not nombre:
        return {"nodo": None}
    lat = float(lat) if lat not in (None, "") else None
    lon = float(lon) if lon not in (None, "") else None
    nodos = _candidatos(con)
    nodo = _por_nombre(nodos, nombre, lat, lon, RADIO_NOMBRE_M)
    if nodo is None:
        dado = _diagrama_del_comentario(descripcion)
        if dado:
            nodo = _por_nombre(nodos, dado, lat, lon, RADIO_EXACTO_M)
            if nodo:
                nodo["metodo"] = "comentario"
    if nodo is None:
        nodo = _por_texto_de_diagrama(con, nodos, nombre, lat, lon)
    if nodo is None:
        return {"nodo": None}
    columnas = ("id", "nombre", "tipo", "zona", "lat", "lon", "fuente_coord", "notas", "diagramas", "metodo", "distancia_m")
    return {"nodo": {k: nodo.get(k) for k in columnas}}


def main(argv: list[str] | None = None) -> int:
    """`python -m visor_rutas.redes.vincular_visio [--aplicar]`: cuenta (o corrige) las mufas cuyo nodo del Visio quedó desfasado. Sin --aplicar no escribe nada."""
    import argparse
    from visor_rutas.redes import db
    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("--aplicar", action="store_true", help="escribe las correcciones (sin esto solo cuenta)")
    args = ap.parse_args(argv)
    con = db.conectar()
    try:
        print(_reenlazar(con, args.aplicar))
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
