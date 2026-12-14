"""Luz de la red: ¿llega la luz del nodo hasta un hilo, una conexión o un cable?

Un hilo «trae luz» si, siguiendo las fusiones (conexiones) de mufa en mufa, la entrada de un splitter hacia sus salidas y los conectores, se llega a un hilo de un
cable que sale de un nodo / ODF (la fuente de la red). Un hilo en fibra oscura o dañado no deja pasar la luz. Solo lee; no cambia nada.
Los vértices del grafo son 'h<id>' (hilo) y 'p<id>' (puerto de splitter o conector).
"""
from typing import Any

_ARISTAS = """
WITH RECURSIVE ok AS MATERIALIZED (SELECT id FROM redes.hilos WHERE borrado_en IS NULL AND estado NOT IN ('oscura', 'danado')),
base AS MATERIALIZED (
  SELECT coalesce('h' || x.a_hilo_id, 'p' || x.a_puerto_id) AS a, coalesce('h' || x.b_hilo_id, 'p' || x.b_puerto_id) AS b
  FROM redes.conexiones x WHERE x.borrado_en IS NULL
    AND (x.a_hilo_id IS NULL OR x.a_hilo_id IN (SELECT id FROM ok)) AND (x.b_hilo_id IS NULL OR x.b_hilo_id IN (SELECT id FROM ok))
  UNION ALL
  SELECT 'p' || e.id, 'p' || s.id FROM redes.puertos e JOIN redes.puertos s ON s.splitter_id = e.splitter_id AND s.lado = 'salida'
    JOIN redes.splitters sp ON sp.id = e.splitter_id AND sp.borrado_en IS NULL WHERE e.lado = 'entrada'
  UNION ALL
  SELECT 'p' || e.id, 'p' || s.id FROM redes.puertos e JOIN redes.puertos s ON s.conector_id = e.conector_id AND s.lado = 'salida'
    JOIN redes.conectores k ON k.id = e.conector_id AND k.borrado_en IS NULL WHERE e.lado = 'entrada'
), arist AS MATERIALIZED (SELECT a, b FROM base UNION ALL SELECT b, a FROM base),
comp(v) AS (SELECT unnest(%(v)s::text[]) UNION SELECT r.b FROM comp c JOIN arist r ON r.a = c.v)
SELECT DISTINCT r.a, r.b FROM comp c JOIN arist r ON r.a = c.v
"""

_FUENTES = ("SELECT DISTINCT h.id FROM redes.hilos h JOIN redes.cables c ON c.id = h.cable_id AND c.borrado_en IS NULL "
            "JOIN redes.elementos o ON o.id IN (c.origen_id, c.destino_id) AND o.tipo IN ('nodo', 'odf') AND o.borrado_en IS NULL "
            "WHERE h.id = ANY(%s) AND h.borrado_en IS NULL AND h.estado NOT IN ('oscura', 'danado')")


def con_luz(con: Any, vertices: set[str]) -> set[str]:
    """Of the vertices given, the ones whose connected group reaches a fibre that leaves a node (they bring light)."""
    if not vertices:
        return set()
    padre: dict[str, str] = {}

    def raiz(v: str) -> str:
        padre.setdefault(v, v)
        while padre[v] != v:
            padre[v] = padre[padre[v]]
            v = padre[v]
        return v

    for v in vertices:
        raiz(v)
    for f in con.execute(_ARISTAS, {"v": sorted(vertices)}).fetchall():
        padre[raiz(f["a"])] = raiz(f["b"])
    hilos = [int(v[1:]) for v in padre if v[0] == "h"]
    fuentes = {f"h{f['id']}" for f in con.execute(_FUENTES, (hilos,)).fetchall()} if hilos else set()
    con_fuente = {raiz(v) for v in fuentes}
    return {v for v in vertices if raiz(v) in con_fuente}


def _vertice(hilo: Any, puerto: Any) -> str | None:
    return f"h{hilo}" if hilo else f"p{puerto}" if puerto else None


def luz_de_conexiones(con: Any, filas: list[dict[str, Any]]) -> dict[int, bool]:
    """{connection id: does light reach it}. `filas`: connections with a_hilo_id / a_puerto_id / b_hilo_id / b_puerto_id."""
    inicio = {x["id"]: _vertice(x["a_hilo_id"], x["a_puerto_id"]) for x in filas}
    luz = con_luz(con, {v for v in inicio.values() if v})
    return {i: v in luz for i, v in inicio.items() if v}


def luz_de_cables(con: Any, cables: list[int]) -> dict[int, bool | None]:
    """{cable id: True when light reaches at least one of its fibres; False when it has fibre splices but none gets light; None when nothing is known (no splice on any of
    its fibres and it does not leave a node)}."""
    if not cables:
        return {}
    hilos = con.execute("SELECT id, cable_id FROM redes.hilos WHERE cable_id = ANY(%s) AND borrado_en IS NULL", (list(cables),)).fetchall()
    luz = con_luz(con, {f"h{f['id']}" for f in hilos})
    empalmados = {f["h"] for f in con.execute(
        "SELECT a_hilo_id AS h FROM redes.conexiones WHERE borrado_en IS NULL AND a_hilo_id = ANY(%(h)s) UNION "
        "SELECT b_hilo_id FROM redes.conexiones WHERE borrado_en IS NULL AND b_hilo_id = ANY(%(h)s)", {"h": [f["id"] for f in hilos]}).fetchall()}
    de_nodo = {f["id"] for f in con.execute(
        "SELECT c.id FROM redes.cables c JOIN redes.elementos o ON o.id IN (c.origen_id, c.destino_id) AND o.tipo IN ('nodo', 'odf') "
        "WHERE c.id = ANY(%s)", (list(cables),)).fetchall()}
    salida: dict[int, bool | None] = {}
    for c in cables:
        propios = [f["id"] for f in hilos if f["cable_id"] == c]
        if any(f"h{h}" in luz for h in propios):
            salida[c] = True
        elif c in de_nodo or any(h in empalmados for h in propios):
            salida[c] = False
        else:
            salida[c] = None
    return salida
