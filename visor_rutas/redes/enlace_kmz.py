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
