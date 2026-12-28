"""Trazo de cada cable de la red hecha a mano sobre las líneas del KMZ, calculado en el momento (ubicar corte).

El esquema de zona dice por dónde va la fibra (qué cable, de qué mufa a qué mufa); el KMZ dice por dónde va físicamente. Para cada cable se busca el camino
más corto entre sus dos puntas sobre las líneas del KMZ (el mismo buscador de `ruta_red`, el que usa el presupuesto) y se compara con el trazo a mano:
  - `enlazado`: hay camino y su largo está entre `enlace_min_ratio` y `enlace_max_ratio` veces el trazo a mano: se mide por el KMZ;
  - `revisar`: hay camino pero mide muy distinto (puede ir por un cable paralelo equivocado): se mide por el trazo a mano y se avisa;
  - `sin_trazo`: ninguna punta está a `enlace_punta_m` de una línea, o las líneas no las unen: se mide por el trazo a mano y se avisa.
No se guarda nada (Jan, 2026-12-28: sin paso de enlace ni revisión): siempre se usa el KMZ al día. El trazo a mano no se toca nunca.
"""
import json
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


# --------------------------------------------------------------------------- the KMZ lines and the cables
from visor_rutas.redes import lienzo  # noqa: E402

_M_POR_GRADO = 111320.0
MARGEN_LARGO = 0.3                 # the KMZ lines are read at least this share of the cable's length around it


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


def _cables(con: Any, ids: list[int]) -> list[dict[str, Any]]:
    filas = con.execute(
        "SELECT c.id, c.nombre, c.origen_id, c.destino_id, ST_AsGeoJSON(c.geom, 7) AS geo, "
        "o.nombre AS o_nombre, ST_Y(o.ubicacion) AS o_lat, ST_X(o.ubicacion) AS o_lon, d.nombre AS d_nombre, ST_Y(d.ubicacion) AS d_lat, ST_X(d.ubicacion) AS d_lon "
        "FROM redes.cables c JOIN redes.elementos o ON o.id = c.origen_id JOIN redes.elementos d ON d.id = c.destino_id WHERE c.id = ANY(%s) ORDER BY c.id",
        ([int(i) for i in ids],)).fetchall()
    salida = []
    for f in filas:
        partes = _de_geojson(f["geo"])
        salida.append({**dict(f), "a_mano": partes[0] if partes else []})
    return salida


def trazos_en_vivo(con: Any, cable_ids: list[int], kmz: Any, cfg: dict[str, Any] | None = None) -> dict[int, dict[str, Any]]:
    """{cable id: {"estado", "puntos" (from its origin to its destination), "longitud_m", "motivo", "a_mano"}} computed now over the KMZ lines.
    Each end is the mufa's point in the KMZ when one has its name (else its own coordinate). Without `kmz` every cable is `sin_trazo`."""
    cfg = cfg or cargar_configuracion()
    cables = _cables(con, cable_ids) if cable_ids else []
    sin = {c["id"]: {"estado": "sin_trazo", "puntos": [], "longitud_m": 0.0, "motivo": "sin la base del KMZ", "a_mano": c["a_mano"]} for c in cables}
    con_trazo = [c for c in cables if c["a_mano"]]
    if kmz is None or not con_trazo:
        return sin
    elementos = {}
    for c in con_trazo:
        elementos[c["origen_id"]] = {"id": c["origen_id"], "nombre": c["o_nombre"], "lat": c["o_lat"], "lon": c["o_lon"]}
        elementos[c["destino_id"]] = {"id": c["destino_id"], "nombre": c["d_nombre"], "lat": c["d_lat"], "lon": c["d_lon"]}
    puntos_kmz = lienzo.coincidencias_kmz(list(elementos.values()), kmz, lienzo._cambios_puntos(con))
    def margen(c: dict[str, Any]) -> float:                          # a long cable drawn straight can have its street a few hundred metres away
        return max(float(cfg["margen_caja_m"]), MARGEN_LARGO * largo_m(c["a_mano"]))
    lineas = lineas_en_caja(kmz, *_caja([p for c in con_trazo for p in c["a_mano"]], max(margen(c) for c in con_trazo)))
    salida = dict(sin)
    for c in con_trazo:
        def punta(eid: int, propia: LatLon) -> LatLon:
            k = puntos_kmz.get(eid)
            return (k["lat"], k["lon"]) if k else propia
        a, b = punta(c["origen_id"], c["a_mano"][0]), punta(c["destino_id"], c["a_mano"][-1])
        caja = _caja([a, b, *c["a_mano"]], margen(c))
        salida[c["id"]] = {**trazo_cable(a, b, c["a_mano"], [l for l in lineas if _toca(l, caja)], cfg), "a_mano": c["a_mano"]}
    return salida
