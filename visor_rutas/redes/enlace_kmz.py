"""Enlace de los cables de la red hecha a mano con su trazo en el KMZ (ubicar corte, opción B).

Un cable de la red (de la mufa A a la mufa B) se dibujó a mano, muchas veces en línea recta; el KMZ tiene por dónde va de verdad (las líneas de `red_lineas`).
Enlazar un cable es buscar el camino más corto entre sus dos puntas sobre las líneas del KMZ (el mismo buscador de `ruta_red`, el que usa el presupuesto) y
comparar su largo con el del trazo a mano:
  - `enlazado`: hay camino y su largo está entre `enlace_min_ratio` y `enlace_max_ratio` veces el trazo a mano;
  - `revisar`: hay camino pero mide muy distinto (puede ir por un cable paralelo equivocado): una persona lo revisa;
  - `sin_trazo`: ninguna punta está a `enlace_punta_m` de una línea, o las líneas no las unen.
Si no coinciden, gana la red hecha a mano (regla de Jan): el trazo a mano no se toca nunca.
"""
import math
from typing import Any

import ruta_red

LatLon = tuple[float, float]

POR_DEFECTO = {
    "radio_cliente_m": 30.0,       # the client line of the KMZ must end this close to the typed coordinate
    "coinciden_m": 30.0,           # two traces from opposite ends "meet" when their points are this close
    "enlace_min_ratio": 0.8,       # the KMZ path of a cable is accepted when it measures between these times its hand trace
    "enlace_max_ratio": 1.6,
    "enlace_punta_m": 60.0,        # each end of the cable must be this close to a KMZ line
    "margen_caja_m": 150.0,        # the KMZ lines are read this far around the cable
}
_R_TIERRA = 6371008.8


def configuracion(reglas: dict[str, Any] | None) -> dict[str, Any]:
    """The `ubicar_corte` section of business_rules.yaml over the defaults."""
    propias = (reglas or {}).get("ubicar_corte") or {}
    return {**POR_DEFECTO, **{k: v for k, v in propias.items() if k in POR_DEFECTO}}


def cargar_configuracion() -> dict[str, Any]:
    """`configuracion` of the business_rules.yaml in use (the defaults when it cannot be read)."""
    try:
        import yaml
        from pathlib import Path
        from config import get_settings
        reglas = yaml.safe_load(Path(get_settings().rules_path).read_text(encoding="utf-8")) or {}
    except Exception:                                                # noqa: BLE001 - defaults are fine
        reglas = {}
    return configuracion(reglas)


def distancia_m(a: LatLon, b: LatLon) -> float:
    la1, la2 = math.radians(a[0]), math.radians(b[0])
    dla, dlo = la2 - la1, math.radians(b[1] - a[1])
    h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * _R_TIERRA * math.asin(min(1.0, math.sqrt(h)))


def largo_m(puntos: list[LatLon]) -> float:
    return sum(distancia_m(a, b) for a, b in zip(puntos, puntos[1:]))


def _m(valor: float) -> str:
    return f"{valor:,.0f}".replace(",", ".")


def trazo_cable(a: LatLon, b: LatLon, a_mano: list[LatLon], lineas: list[list[LatLon]], cfg: dict[str, Any]) -> dict[str, Any]:
    """The KMZ trace of a cable from end `a` to end `b`: {"estado", "puntos", "longitud_m", "motivo"}."""
    punta = float(cfg["enlace_punta_m"])
    buscador = {**ruta_red.POR_DEFECTO, "attach_origin_m": punta, "attach_client_m": punta}
    hallado = ruta_red.ruta_por_lineas(tuple(a), tuple(b), lineas, buscador) if lineas else None
    if hallado is None:
        return {"estado": "sin_trazo", "puntos": [], "longitud_m": 0.0,
                "motivo": f"Las líneas del KMZ no unen las dos puntas (o una está a más de {_m(punta)} m de una línea)"}
    _, puntos = hallado
    puntos = [(float(p[0]), float(p[1])) for p in puntos]
    largo, mano = largo_m(puntos), largo_m(list(a_mano))
    estado, motivo = "enlazado", None
    if mano > 0:
        ratio = largo / mano
        if not float(cfg["enlace_min_ratio"]) <= ratio <= float(cfg["enlace_max_ratio"]):
            estado = "revisar"
            motivo = f"El trazo del KMZ mide {_m(largo)} m y el hecho a mano {_m(mano)} m"
    return {"estado": estado, "puntos": puntos, "longitud_m": round(largo, 2), "motivo": motivo}


# --------------------------------------------------------------------------- saved link (redes.cable_trazos_kmz)
import json  # noqa: E402
import logging  # noqa: E402
import threading  # noqa: E402

from visor_rutas.redes import lienzo, proyectos, repositorio, usuarios  # noqa: E402
from visor_rutas.redes.db import ConflictoVersion, DatosInvalidos, ErrorRedes, NoEncontrado, SinPermiso  # noqa: E402

log = logging.getLogger(__name__)
ESTADOS = ("enlazado", "revisar", "sin_trazo", "manual")
_M_POR_GRADO = 111320.0
CLIC_M = 15.0                  # «elegir otro camino»: a KMZ line this close to a clicked point is one the cable goes by


def _sin_kmz() -> ErrorRedes:
    return ErrorRedes("No se pudo leer el KMZ (la base de la red no responde): inténtelo más tarde")


def _de_geojson(texto: Any) -> list[list[LatLon]]:
    geom = json.loads(texto) if isinstance(texto, str) else texto
    if not geom:
        return []
    partes = geom["coordinates"] if geom["type"] == "MultiLineString" else [geom["coordinates"]] if geom["type"] == "LineString" else []
    return [[(float(c[1]), float(c[0])) for c in parte] for parte in partes if len(parte) >= 2]


def lineas_en_caja(kmz: Any, oeste: float, sur: float, este: float, norte: float) -> list[list[LatLon]]:
    """The fibre lines of the KMZ (red_lineas) that touch the box, as polylines [(lat, lon)] (a multiline split into its parts)."""
    filas = kmz.execute("SELECT id, ST_AsGeoJSON(geom, 7) AS geo FROM red_lineas WHERE geom IS NOT NULL AND geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)",
                        (oeste, sur, este, norte)).fetchall()
    return [parte for f in filas for parte in _de_geojson(f["geo"])]


def _caja(puntos: list[LatLon], margen_m: float) -> tuple[float, float, float, float]:
    lats, lons = [p[0] for p in puntos], [p[1] for p in puntos]
    dlat = margen_m / _M_POR_GRADO
    dlon = margen_m / (_M_POR_GRADO * max(0.2, math.cos(math.radians(sum(lats) / len(lats)))))
    return min(lons) - dlon, min(lats) - dlat, max(lons) + dlon, max(lats) + dlat


def _toca(linea: list[LatLon], caja: tuple[float, float, float, float]) -> bool:
    o, s, e, n = caja
    return not (max(p[1] for p in linea) < o or min(p[1] for p in linea) > e or max(p[0] for p in linea) < s or min(p[0] for p in linea) > n)


def _ewkt(puntos: list[LatLon]) -> str | None:
    if len(puntos) < 2:
        return None
    return "SRID=4326;LINESTRING(" + ", ".join(f"{lon:.8f} {lat:.8f}" for lat, lon in puntos) + ")"


def _cables(con: Any, proyecto_id: int | None, ids: list[int] | None = None) -> list[dict[str, Any]]:
    filtro, args = "c.borrado_en IS NULL", []
    if proyecto_id is not None:
        filtro += " AND c.proyecto_id = %s"
        args.append(int(proyecto_id))
    if ids is not None:
        filtro += " AND c.id = ANY(%s)"
        args.append([int(i) for i in ids])
    filas = con.execute(
        "SELECT c.id, c.nombre, c.proyecto_id, c.origen_id, c.destino_id, ST_AsGeoJSON(c.geom, 7) AS geo, "
        "o.nombre AS o_nombre, ST_Y(o.ubicacion) AS o_lat, ST_X(o.ubicacion) AS o_lon, d.nombre AS d_nombre, ST_Y(d.ubicacion) AS d_lat, ST_X(d.ubicacion) AS d_lon "
        f"FROM redes.cables c JOIN redes.elementos o ON o.id = c.origen_id JOIN redes.elementos d ON d.id = c.destino_id WHERE {filtro} ORDER BY c.id", args).fetchall()
    salida = []
    for f in filas:
        partes = _de_geojson(f["geo"])
        salida.append({**dict(f), "a_mano": partes[0] if partes else []})
    return salida


def _guardar(con: Any, cable_id: int, r: dict[str, Any], usuario_id: int | None, *, estado: str | None = None, usar_a_mano: bool = False) -> None:
    con.execute(
        "INSERT INTO redes.cable_trazos_kmz (cable_id, geom, longitud_m, estado, motivo, usar_a_mano, actualizado_por) VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT (cable_id) DO UPDATE SET geom = EXCLUDED.geom, longitud_m = EXCLUDED.longitud_m, estado = EXCLUDED.estado, motivo = EXCLUDED.motivo, "
        "usar_a_mano = EXCLUDED.usar_a_mano, version = redes.cable_trazos_kmz.version + 1, actualizado_en = now(), actualizado_por = EXCLUDED.actualizado_por",
        (cable_id, _ewkt(r["puntos"]), r["longitud_m"], estado or r["estado"], r["motivo"], usar_a_mano, usuario_id))


def _enlazar_cables(con: Any, cables: list[dict[str, Any]], kmz: Any, cfg: dict[str, Any], usuario_id: int | None) -> dict[str, int]:
    manuales = {f["cable_id"] for f in con.execute("SELECT cable_id FROM redes.cable_trazos_kmz WHERE estado = 'manual' AND cable_id = ANY(%s)",
                                                    ([c["id"] for c in cables],)).fetchall()}
    cables = [c for c in cables if c["id"] not in manuales and c["a_mano"]]
    if not cables:
        return {}
    elementos = {}
    for c in cables:
        elementos[c["origen_id"]] = {"id": c["origen_id"], "nombre": c["o_nombre"], "lat": c["o_lat"], "lon": c["o_lon"]}
        elementos[c["destino_id"]] = {"id": c["destino_id"], "nombre": c["d_nombre"], "lat": c["d_lat"], "lon": c["d_lon"]}
    puntos_kmz = lienzo.coincidencias_kmz(list(elementos.values()), kmz, lienzo._cambios_puntos(con))
    todo = [p for c in cables for p in c["a_mano"]]
    lineas = lineas_en_caja(kmz, *_caja(todo, float(cfg["margen_caja_m"])))
    conteo: dict[str, int] = {}
    for c in cables:
        def punta(eid: int, propia: LatLon) -> LatLon:
            k = puntos_kmz.get(eid)
            return (k["lat"], k["lon"]) if k else propia
        a, b = punta(c["origen_id"], c["a_mano"][0]), punta(c["destino_id"], c["a_mano"][-1])
        caja = _caja([a, b, *c["a_mano"]], float(cfg["margen_caja_m"]))
        r = trazo_cable(a, b, c["a_mano"], [l for l in lineas if _toca(l, caja)], cfg)
        _guardar(con, c["id"], r, usuario_id)
        conteo[r["estado"]] = conteo.get(r["estado"], 0) + 1
    return conteo


def enlazar(con: Any, actor: dict[str, Any], *, proyecto_id: int | None = None, kmz: Any = None) -> dict[str, Any]:
    """Links every active cable (of a project, or of all) with its KMZ trace; a manual correction is kept. Administrators only."""
    usuarios.exigir_admin(actor)
    cerrar = kmz is None
    kmz = kmz if kmz is not None else lienzo.conexion_kmz()
    if kmz is None:
        raise _sin_kmz()
    try:
        conteo = _enlazar_cables(con, _cables(con, proyecto_id), kmz, cargar_configuracion(), actor["id"])
    except ErrorRedes:
        raise
    except Exception as exc:                                         # noqa: BLE001
        log.warning("Enlace con el KMZ: falló la lectura del KMZ (%s)", type(exc).__name__)
        raise _sin_kmz() from None
    finally:
        if cerrar:
            kmz.close()
    repositorio.registrar(con, actor["id"], "enlace_kmz", None, "editar", {"enlazar": conteo}, proyecto_id=proyecto_id)
    return {"conteo": conteo}


def estado_enlace(con: Any, actor: dict[str, Any], *, proyecto_id: int | None = None, todos: bool = False) -> dict[str, Any]:
    """How many cables are in each state, and the ones a person has to look at (`revisar`, `sin_trazo`; every one with `todos`)."""
    if proyecto_id is not None and not proyectos.puede_ver(con, actor, int(proyecto_id)):
        raise SinPermiso("No tiene acceso a este proyecto")
    filtro, args = "c.borrado_en IS NULL", []
    if proyecto_id is not None:
        filtro += " AND c.proyecto_id = %s"
        args.append(int(proyecto_id))
    filas = con.execute(
        "SELECT t.cable_id, t.estado, t.motivo, t.version, t.usar_a_mano, t.longitud_m, ST_AsGeoJSON(t.geom, 7) AS kmz, ST_AsGeoJSON(c.geom, 7) AS mano, "
        "c.nombre, c.proyecto_id, p.nombre AS proyecto FROM redes.cable_trazos_kmz t JOIN redes.cables c ON c.id = t.cable_id "
        f"JOIN redes.proyectos p ON p.id = c.proyecto_id WHERE {filtro} ORDER BY p.nombre, c.nombre, c.id", args).fetchall()
    vistos: dict[int, bool] = {}
    conteo: dict[str, int] = {}
    pendientes = []
    for f in filas:
        if f["proyecto_id"] not in vistos:
            vistos[f["proyecto_id"]] = proyectos.puede_ver(con, actor, f["proyecto_id"])
        if not vistos[f["proyecto_id"]]:
            continue
        conteo[f["estado"]] = conteo.get(f["estado"], 0) + 1
        if todos or f["estado"] in ("revisar", "sin_trazo"):
            kmz_p, mano = _de_geojson(f["kmz"]), _de_geojson(f["mano"])
            pendientes.append({"cable_id": f["cable_id"], "nombre": f["nombre"], "proyecto_id": f["proyecto_id"], "proyecto": f["proyecto"],
                               "estado": f["estado"], "motivo": f["motivo"], "version": f["version"], "usar_a_mano": f["usar_a_mano"],
                               "longitud_m": float(f["longitud_m"] or 0), "a_mano": mano[0] if mano else [], "kmz": kmz_p[0] if kmz_p else []})
    return {"conteo": conteo, "pendientes": pendientes}


def corregir_enlace(con: Any, actor: dict[str, Any], *, cable_id: int, accion: str, version: int, puntos: list[Any] | None = None,
                    kmz: Any = None) -> dict[str, Any]:
    """A person settles the link of a cable: `aceptar` the KMZ trace, `a_mano` (use the hand trace) or `camino` (the KMZ lines near the clicked `puntos`).
    All leave it `manual`. Administrators and editors of the project."""
    fila = con.execute("SELECT t.*, c.proyecto_id FROM redes.cable_trazos_kmz t JOIN redes.cables c ON c.id = t.cable_id "
                       "WHERE t.cable_id = %s AND c.borrado_en IS NULL FOR UPDATE OF t", (int(cable_id),)).fetchone()
    if fila is None:
        raise NoEncontrado("Ese cable no está enlazado todavía: use «Enlazar con el KMZ»")
    if not proyectos.puede_editar(con, actor, fila["proyecto_id"]):
        raise SinPermiso("No tiene permiso para editar este proyecto")
    if int(version) != fila["version"]:
        raise ConflictoVersion()
    if accion == "aceptar":
        if fila["geom"] is None:
            raise DatosInvalidos({"accion": "este cable no tiene trazo del KMZ para aceptar: elija otro camino o use el trazo a mano"})
        con.execute("UPDATE redes.cable_trazos_kmz SET estado = 'manual', usar_a_mano = false, version = version + 1, actualizado_en = now(), "
                    "actualizado_por = %s WHERE cable_id = %s", (actor["id"], fila["cable_id"]))
    elif accion == "a_mano":
        con.execute("UPDATE redes.cable_trazos_kmz SET estado = 'manual', usar_a_mano = true, version = version + 1, actualizado_en = now(), "
                    "actualizado_por = %s WHERE cable_id = %s", (actor["id"], fila["cable_id"]))
    elif accion == "camino":
        clics = [(float(p[0]), float(p[1])) for p in (puntos or [])]
        if not clics:
            raise DatosInvalidos({"puntos": "marque en el mapa al menos una línea del KMZ por la que va el cable"})
        cable = _cables(con, None, [fila["cable_id"]])[0]
        cerrar = kmz is None
        kmz = kmz if kmz is not None else lienzo.conexion_kmz()
        if kmz is None:
            raise _sin_kmz()
        try:
            cfg = cargar_configuracion()
            lineas = lineas_en_caja(kmz, *_caja([*cable["a_mano"], *clics], float(cfg["margen_caja_m"])))
        finally:
            if cerrar:
                kmz.close()
        elegidas = [l for l in lineas if any(_cerca_de_linea(c, l, CLIC_M) for c in clics)]
        r = trazo_cable(cable["a_mano"][0], cable["a_mano"][-1], cable["a_mano"], elegidas, {**cfg, "enlace_max_ratio": math.inf, "enlace_min_ratio": 0})
        if r["estado"] == "sin_trazo":
            raise DatosInvalidos({"puntos": "las líneas marcadas no unen las dos puntas del cable: marque las que faltan"})
        con.execute("UPDATE redes.cable_trazos_kmz SET geom = %s, longitud_m = %s, estado = 'manual', motivo = NULL, usar_a_mano = false, "
                    "version = version + 1, actualizado_en = now(), actualizado_por = %s WHERE cable_id = %s",
                    (_ewkt(r["puntos"]), r["longitud_m"], actor["id"], fila["cable_id"]))
    else:
        raise DatosInvalidos({"accion": "acción no válida"})
    repositorio.registrar(con, actor["id"], "enlace_kmz", fila["cable_id"], "editar", {"corregir": accion}, proyecto_id=fila["proyecto_id"])
    nuevo = con.execute("SELECT cable_id, estado, usar_a_mano, version FROM redes.cable_trazos_kmz WHERE cable_id = %s", (fila["cable_id"],)).fetchone()
    return {"enlace": dict(nuevo)}


def _cerca_de_linea(p: LatLon, linea: list[LatLon], max_m: float) -> bool:
    k = math.cos(math.radians(p[0]))
    def xy(q: LatLon) -> tuple[float, float]:
        return ((q[1] - p[1]) * k * _M_POR_GRADO, (q[0] - p[0]) * _M_POR_GRADO)
    for a, b in zip(linea, linea[1:]):
        _, _, _, d = ruta_red._proyectar(0.0, 0.0, xy(a), xy(b))
        if d <= max_m:
            return True
    return False


def trazos_de(con: Any, cable_ids: list[int]) -> dict[int, dict[str, Any]]:
    """{cable id: {"puntos", "estado"}} of the cables whose KMZ trace is to be used (enlazado, or manual without «use the hand trace»)."""
    if not cable_ids:
        return {}
    filas = con.execute("SELECT cable_id, estado, ST_AsGeoJSON(geom, 7) AS geo FROM redes.cable_trazos_kmz WHERE cable_id = ANY(%s) AND geom IS NOT NULL "
                        "AND (estado = 'enlazado' OR (estado = 'manual' AND NOT usar_a_mano))", ([int(i) for i in cable_ids],)).fetchall()
    salida = {}
    for f in filas:
        partes = _de_geojson(f["geo"])
        if partes:
            salida[f["cable_id"]] = {"puntos": partes[0], "estado": f["estado"]}
    return salida


def descartar(con: Any, cable_ids: list[int]) -> None:
    """A cable redrawn or moved to other ends loses its link (the next link computes it again; meanwhile its hand trace is used)."""
    if cable_ids:
        con.execute("DELETE FROM redes.cable_trazos_kmz WHERE cable_id = ANY(%s)", ([int(i) for i in cable_ids],))


def tras_sincronizar(con: Any) -> None:
    """The KMZ lines changed (actualizar_red.sincronizar): the automatic links are dropped and computed again in the background."""
    con.execute("DELETE FROM redes.cable_trazos_kmz WHERE estado <> 'manual'")
    reenlazar_en_fondo()


def reenlazar_en_fondo() -> None:
    """Links again every cable without a link, in a thread with its own connection. Never fails: errors go to the log."""
    def correr() -> None:
        from visor_rutas.redes import db
        try:
            con = db.conectar()
        except Exception:                                            # noqa: BLE001
            return
        try:
            kmz = lienzo.conexion_kmz()
            if kmz is None:
                return
            try:
                with con.transaction():
                    conteo = _enlazar_cables(con, _cables(con, None), kmz, cargar_configuracion(), None)
                log.info("Enlace con el KMZ rehecho: %s", conteo)
            finally:
                kmz.close()
        except Exception:                                            # noqa: BLE001
            log.exception("Enlace con el KMZ: no se pudo rehacer")
        finally:
            con.close()
    threading.Thread(target=correr, name="reenlazar-kmz", daemon=True).start()
