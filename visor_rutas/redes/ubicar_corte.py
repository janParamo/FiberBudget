"""Ubicar un corte de fibra con la traza OTDR (reemplaza «Problemas»; diseño docs/superpowers/specs/2026-12-28-ubicar-corte-design.md).

1. El cliente: por su coordenada (la línea del cliente en el KMZ, la de la carpeta «FIBRA OPTICA», cuya punta libre es la casa) o por su código.
2. Dónde está en el esquema: el hilo de un cable en una mufa (`hilo_servicios`) o la salida de un splitter (`puerto_servicios`).
3. El recorrido: UNA sola línea, la fibra exacta del cliente de su casa al nodo (Jan: la traza se sigue midiendo aunque pase por un splitter). Se sigue con el
   trazado de la red (trazado.py): en cada mufa la fusión de ese hilo; en su splitter, de la salida del cliente a la entrada; y así hasta el nodo, en cascada.
   Cada tramo va por el camino que se busca EN EL MOMENTO sobre las líneas del KMZ (enlace_kmz.trazos_en_vivo) o, si no hay uno creíble, por el trazo a
   mano (y se avisa); la acometida, por la línea del cliente en el KMZ, empezando en la casa guardada en «COORDENADA CLIENTES» cuando la hay.
4. El metraje se camina tal cual sobre ese recorrido (sin descontar reservas), desde la punta elegida.
"""
import json
import math
import re
import unicodedata
from typing import Any

from visor_rutas.redes import enlace_kmz, proyectos, trazado
from visor_rutas.redes.db import NoEncontrado, SinPermiso

LatLon = tuple[float, float]
CODIGO = re.compile(r"^\s*(C\d{3,7})\b\s*(.*)$", re.I)
ID_SERVICIO = re.compile(r"\bID\s*(\d{5,7})\b", re.I)   # the client's service ID, unique: «ID496240» (in the box or in the KMZ description)
ZONA_M = 3000.0                    # a zone (project) counts for a coordinate when one of its mufas is this close
GANA_M, GANA_VECES = 40.0, 1.3     # the nearest mufa wins only when the next one is this much farther (and this many times as far)
BUSCAR_CERCANO_M = 500.0           # how far the nearest client is looked for, to say who it is when the typed coordinate is not close enough


def _codigo(texto: Any) -> str:
    return str(texto or "").strip().upper()


def _id_servicio(texto: Any) -> str | None:
    m = ID_SERVICIO.search(str(texto or ""))
    return f"ID{m.group(1)}" if m else None


def _palabras(texto: Any) -> frozenset[str]:
    """The words of a name, without accents, case or punctuation, to compare «Optica Central S.A» with «OPTICA CENTRAL SA»."""
    plano = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return frozenset(re.findall(r"[a-z0-9]+", plano))


# --------------------------------------------------------------------------- the client
def cliente_por_coordenada(kmz: Any, lat: float, lon: float, radio_m: float) -> dict[str, Any]:
    """{"cliente": {...} | None, "mas_cercano": {...} | None} — the client line of the KMZ whose free end (the house) is nearest to (lat, lon).
    `cliente` only when that end is within `radio_m`; each is {"codigo", "nombre", "casa", "acometida" (house -> network), "distancia_m"}."""
    o, s, e, n = enlace_kmz._caja([(lat, lon)], BUSCAR_CERCANO_M)
    filas = kmz.execute("SELECT id, nombre, descripcion, ST_AsGeoJSON(geom, 7) AS geo FROM red_lineas WHERE geom IS NOT NULL AND nombre ~* '^\\s*C[0-9]{3,7}' "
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
                    mejor = {"codigo": m.group(1).upper(), "nombre": m.group(2).strip(), "casa": punta, "acometida": orden, "distancia_m": round(d, 1),
                             "id_servicio": _id_servicio(f.get("descripcion"))}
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
            "SELECT s.hilo_id, s.nombre AS cliente, s.id_servicio, h.numero, c.id AS cable_id, c.nombre AS cable, c.origen_id, c.destino_id, c.proyecto_id FROM redes.hilo_servicios s "
            "JOIN redes.hilos h ON h.id = s.hilo_id JOIN redes.cables c ON c.id = h.cable_id "
            "WHERE upper(s.codigo_cliente) = %s AND s.borrado_en IS NULL AND h.borrado_en IS NULL AND c.borrado_en IS NULL ORDER BY s.id", (codigo,)).fetchall():
        if not visible(f["proyecto_id"]):
            continue
        extremos = [x for x in (f["origen_id"], f["destino_id"]) if red.elemento(x)["tipo"] in ("mufa", "nodo", "odf")]
        libres = [x for x in extremos if not red.conexiones_hilo(x, f["hilo_id"])]
        for mid in (libres if len(libres) == 1 else extremos):
            m = red.elemento(mid)
            salida.append({"tipo": "hilo", "mufa_id": mid, "mufa": m["nombre"], "hilo_id": f["hilo_id"], "proyecto_id": f["proyecto_id"],
                           "nombre": f["cliente"], "id_servicio": _id_servicio(f["id_servicio"]), "lat": m["lat"], "lon": m["lon"],
                           "texto": f"{m['nombre']} · {f['cable']} H{f['numero']}"})
    for f in con.execute(
            "SELECT x.puerto_id, x.nombre AS cliente, x.id_servicio, ST_Y(m.ubicacion) AS lat, ST_X(m.ubicacion) AS lon, pu.numero, s.id AS splitter_id, s.nombre AS splitter, s.mufa_id, m.nombre AS mufa, m.proyecto_id FROM redes.puerto_servicios x "
            "JOIN redes.puertos pu ON pu.id = x.puerto_id JOIN redes.splitters s ON s.id = pu.splitter_id JOIN redes.elementos m ON m.id = s.mufa_id "
            "WHERE upper(x.codigo_cliente) = %s AND x.borrado_en IS NULL AND s.borrado_en IS NULL AND m.borrado_en IS NULL ORDER BY x.id", (codigo,)).fetchall():
        if not visible(f["proyecto_id"]):
            continue
        salida.append({"tipo": "puerto", "mufa_id": f["mufa_id"], "mufa": f["mufa"], "puerto_id": f["puerto_id"], "splitter_id": f["splitter_id"],
                       "nombre": f["cliente"], "id_servicio": _id_servicio(f["id_servicio"]), "lat": f["lat"], "lon": f["lon"],
                       "numero": f["numero"], "proyecto_id": f["proyecto_id"], "texto": f"{f['mufa']} · {f['splitter']} salida {f['numero']}"})
    for i, u in enumerate(salida, 1):
        u["id"] = i
    return salida


def _codigo_por_id(con: Any, actor: dict[str, Any], id_servicio: str) -> str | None:
    """The client code of the scheme's place with that service ID (in a zone the actor sees)."""
    for f in con.execute(
            "SELECT s.codigo_cliente, c.proyecto_id FROM redes.hilo_servicios s JOIN redes.hilos h ON h.id = s.hilo_id JOIN redes.cables c ON c.id = h.cable_id "
            "WHERE upper(regexp_replace(s.id_servicio, '\\s', '', 'g')) = %(id)s AND s.borrado_en IS NULL AND s.codigo_cliente IS NOT NULL "
            "UNION ALL SELECT x.codigo_cliente, m.proyecto_id FROM redes.puerto_servicios x JOIN redes.puertos pu ON pu.id = x.puerto_id "
            "JOIN redes.splitters sp ON sp.id = pu.splitter_id JOIN redes.elementos m ON m.id = sp.mufa_id "
            "WHERE upper(regexp_replace(x.id_servicio, '\\s', '', 'g')) = %(id)s AND x.borrado_en IS NULL AND x.codigo_cliente IS NOT NULL",
            {"id": id_servicio}).fetchall():
        if proyectos.puede_ver(con, actor, f["proyecto_id"]):
            return _codigo(f["codigo_cliente"])
    return None


def zonas_cerca(con: Any, punto: LatLon, metros: float = ZONA_M) -> set[int]:
    """The projects (zones) with a mufa, node or ODF within `metros` of `punto`."""
    return {f["proyecto_id"] for f in con.execute(
        "SELECT DISTINCT proyecto_id FROM redes.elementos WHERE borrado_en IS NULL AND tipo IN ('mufa', 'nodo', 'odf') "
        "AND ST_DWithin(ubicacion::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, %s)", (punto[1], punto[0], metros)).fetchall()}


def elegir_lugar(lugares: list[dict[str, Any]], *, punto: LatLon | None, id_servicio: str | None, kmz_cliente: dict[str, Any] | None,
                 zonas: set[int] | None = None) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
    """Where the client comes out of, as a technician decides it: (place, note, the places still in doubt).
    1 the ID (unique); 2 only the zones near the coordinate; 3 the nearest mufa, when it clearly wins; 4 at the same mufa, the KMZ line of the
    client (its ID, else its name); else (None, None, the places left) and the person chooses."""
    if not lugares:
        return None, None, []
    por_id = None
    for clave in (id_servicio, (kmz_cliente or {}).get("id_servicio")):
        con_id = [u for u in lugares if clave and u.get("id_servicio") == clave]
        if len(con_id) == 1:
            return con_id[0], f"Elegido por {clave}", []
        if con_id:                                                     # the same fibre at both of its ends: the ID narrows, the mufa decides
            lugares, por_id = con_id, clave
            break
    if len(lugares) == 1:
        return lugares[0], None, []
    quedan = [u for u in lugares if u["proyecto_id"] in zonas] if zonas else []
    quedan = quedan or lugares
    if len(quedan) == 1:
        return quedan[0], "Elegido por la zona de la coordenada", []
    if punto is None or any(u.get("lat") is None for u in quedan):
        return None, None, quedan
    por_mufa: dict[int, float] = {u["mufa_id"]: enlace_kmz.distancia_m(punto, (u["lat"], u["lon"])) for u in quedan}
    orden = sorted(por_mufa, key=por_mufa.get)
    primera = orden[0]
    if len(orden) > 1:
        d1, d2 = por_mufa[primera], por_mufa[orden[1]]
        if not (d2 - d1 >= GANA_M and d2 >= d1 * GANA_VECES):
            return None, None, quedan
    en_mufa = [u for u in quedan if u["mufa_id"] == primera]
    nota_mufa = (f"Elegido por {por_id} y la mufa más cercana: " if por_id else "Elegido por la zona y la mufa más cercana: ") \
        + f"{en_mufa[0]['mufa']} a {por_mufa[primera]:.0f} m"
    if len(en_mufa) == 1:
        return en_mufa[0], nota_mufa, []
    if kmz_cliente:
        buscado = _palabras(kmz_cliente.get("nombre"))
        iguales = [u for u in en_mufa if buscado and _palabras(u.get("nombre")) == buscado]
        if len(iguales) == 1:
            return iguales[0], f"Elegido por el KMZ: {kmz_cliente.get('nombre')} en {iguales[0]['mufa']}", []
    return None, None, en_mufa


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


def recorrido(con: Any, actor: dict[str, Any], ubicacion: dict[str, Any], *, casa: LatLon | None, acometida: list[LatLon] | None, kmz: Any = None) -> dict[str, Any]:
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
    vivos = enlace_kmz.trazos_en_vivo(con, cable_ids, kmz) if cable_ids and kmz is not None else {}
    mano = _a_mano(con, cable_ids)

    def puntos_de(cable_id: int, origen_id: int, desde_id: int) -> tuple[list[LatLon], str]:
        v = vivos.get(cable_id)
        if v and v["estado"] == "enlazado":
            puntos, fuente = list(v["puntos"]), "kmz"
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

    def lugar(e: dict[str, Any]) -> dict[str, Any]:
        return {"id": e["id"], "nombre": e["nombre"], "lat": e.get("lat"), "lon": e.get("lon")}

    splitters: list[dict[str, Any]] = []
    cadena: list[dict[str, Any]] = []                              # what the fibre goes through, house -> node: splitters, fibres and cables (caídas masivas)
    for p in pasos:
        if p["tipo"] == "tramo":
            c = red.cable(p["cable"]["id"])
            puntos, fuente = puntos_de(c["id"], c["origen_id"], p["desde"]["id"])
            tramos.append({"tipo": "cable", "cable": {"id": c["id"], "nombre": c["nombre"]}, "hilo": p["hilo"]["numero"], "desde": p["desde"]["nombre"],
                           "hasta": p["hasta"]["nombre"], "puntos": puntos, "fuente": fuente, "longitud_m": round(enlace_kmz.largo_m(puntos), 1)})
            junto = lugar(red.elemento(p["desde"]["id"]))
            cadena.append({"clave": f"f:{c['id']}:{p['hilo']['numero']}", "tipo": "fibra", "mufa": junto, "splitter": None,
                           "cable": f"{c['nombre']} H{p['hilo']['numero']}", "tramo": len(tramos)})
            cadena.append({"clave": f"c:{c['id']}", "tipo": "cable", "mufa": junto, "splitter": None, "cable": c["nombre"], "tramo": len(tramos)})
        elif p["tipo"] == "splitter":
            puerto = red.con.execute("SELECT nombre FROM redes.splitters WHERE id = %s", (p["splitter_id"],)).fetchone()
            nombre = puerto["nombre"] if puerto else "Splitter"
            splitters.append({"mufa": p["en"]["nombre"], "nombre": nombre, "salida": p["salida"], "despues_de_tramo": len(tramos)})
            cadena.append({"clave": f"s:{p['splitter_id']}", "tipo": "splitter", "mufa": lugar(red.elemento(p["en"]["id"])), "splitter": nombre,
                           "cable": None, "tramo": len(tramos)})
    if kmz is not None:                                   # why each one went by its hand trace (without the KMZ database, ubicar says it once)
        for t in tramos:
            v = vivos.get(t["cable"]["id"]) if t["cable"] else None
            if t["fuente"] == "a_mano" and v and v["estado"] != "enlazado":
                avisos.append(f"{t['cable']['nombre']}: {(v['motivo'] or 'sin camino en el KMZ').rstrip('.')}; se midió por el trazo a mano")
    vistos: list[dict[str, Any]] = []                              # the mufas the fibre goes through, from the house to the node
    def mufa_del_camino(e: dict[str, Any] | None) -> None:
        if e and e.get("lat") is not None and all(v["id"] != e["id"] for v in vistos):
            vistos.append({"id": e["id"], "nombre": e["nombre"], "lat": float(e["lat"]), "lon": float(e["lon"])})
    if propio is not None:
        c = propio["cable"]
        mufa_del_camino(red.elemento(c["destino_id"] if c["origen_id"] == inicio["id"] else c["origen_id"]))
    mufa_del_camino(inicio)
    for p in pasos:
        if p["tipo"] == "tramo":
            mufa_del_camino(red.elemento(p["desde"]["id"]))
            mufa_del_camino(red.elemento(p["hasta"]["id"]))
    return {"tramos": tramos, "splitter_indice": splitters[0]["despues_de_tramo"] if splitters else None, "splitters": splitters, "fin": fin,
            "avisos": avisos, "mufas": vistos, "cadena": cadena}


# --------------------------------------------------------------------------- walking the metres of the trace
from visor_rutas.redes import lienzo  # noqa: E402
from visor_rutas.redes.db import DatosInvalidos, ErrorRedes  # noqa: E402

PUNTAS = {"cliente": "Desde el cliente (hacia el nodo)", "splitter_cliente": "Desde el splitter del cliente, hacia el cliente",
          "splitter_nodo": "Desde el splitter del cliente, hacia la alimentación", "nodo": "Desde el nodo (hacia el cliente)"}
PARES = ({"cliente", "splitter_cliente"}, {"cliente", "nodo"}, {"splitter_nodo", "nodo"})
LADO_CUADRO_M = 40.0               # the box of one point: about ±20 m around it
LADO_MINIMO_M = 15.0               # the box that holds two points that meet is never smaller than this
POSTE_CERCANO_M = 50.0


def metraje(valor: Any) -> float:
    """The metres of a trace as typed: «1234», «1234,5», «1.234» (= 1234), «1.234,5», «1,234.5», «150.5», «87 m». Zero, negative or not a number: DatosInvalidos."""
    texto = re.sub(r"[^\d,.\-]", "", str(valor if valor is not None else "")).strip()
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".") if texto.rfind(",") > texto.rfind(".") else texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", texto):                # «1.234» / «12.500»: the technicians' thousands separator, not a decimal
        texto = texto.replace(".", "")
    try:
        metros = float(texto)
    except ValueError:
        raise DatosInvalidos({"metraje": "escriba los metros que da la traza (por ejemplo 1234,5)"}) from None
    if not math.isfinite(metros) or metros <= 0:
        raise DatosInvalidos({"metraje": "los metros de la traza deben ser mayores que cero"})
    return metros


def caminar(tramos: list[list[LatLon]], metros: float) -> dict[str, Any]:
    """Walks `metros` along the tramos in order, each one along its own points (the gap between two tramos is not fibre: it is not counted).
    {"punto", "indice_tramo", "a_m" (metres into that tramo), "pasado_m" (what was left over at the end)}."""
    resto = float(metros)
    ultimo = None
    for i, puntos in enumerate(tramos):
        dentro = 0.0
        for a, b in zip(puntos, puntos[1:]):
            d = enlace_kmz.distancia_m(a, b)
            if d > 0 and resto <= d:
                f = resto / d
                return {"punto": (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), "indice_tramo": i, "a_m": round(dentro + resto, 1), "pasado_m": 0.0}
            resto -= d
            dentro += d
        if len(puntos) >= 2:
            ultimo = {"punto": puntos[-1], "indice_tramo": i, "a_m": round(dentro, 1)}
    if ultimo is None:
        raise NoEncontrado("El recorrido no tiene trazo para medir")
    return {**ultimo, "pasado_m": round(resto, 1)}


def _texto(p: LatLon) -> str:
    return f"{p[0]:.5f}, {p[1]:.5f}"


def _coordenada(texto: Any) -> LatLon:
    numeros = re.findall(r"-?\d+(?:\.\d+)?", str(texto or ""))
    if len(numeros) != 2:
        raise DatosInvalidos({"cliente": "escriba la coordenada como «12.12345, -86.12345» o el código del cliente (C12345)"})
    lat, lon = float(numeros[0]), float(numeros[1])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise DatosInvalidos({"cliente": "esa coordenada no es válida"})
    return lat, lon


def _linea_del_codigo(kmz: Any, codigo: str, cerca: LatLon, id_servicio: str | None = None) -> dict[str, Any] | None:
    """The client line of the KMZ of `codigo` nearest to its mufa, oriented from the house (the end farther from the mufa).
    With `id_servicio`, a line whose description carries that ID wins (a client with several sites has several drops)."""
    filas = kmz.execute("SELECT id, nombre, descripcion, ST_AsGeoJSON(geom, 7) AS geo FROM red_lineas WHERE geom IS NOT NULL AND upper(nombre) ~ %s",
                        (f"^\\s*{re.escape(codigo)}([^0-9]|$)",)).fetchall()   # «\b» is not a word boundary in PostgreSQL
    mejor = None
    for f in filas:
        m = CODIGO.match(f["nombre"] or "")
        if not m or m.group(1).upper() != codigo:
            continue
        otra = not (id_servicio and _id_servicio(f.get("descripcion")) == id_servicio)
        for linea in enlace_kmz._de_geojson(f["geo"]):
            da, db = enlace_kmz.distancia_m(cerca, linea[0]), enlace_kmz.distancia_m(cerca, linea[-1])
            orden = linea if da > db else list(reversed(linea))
            d = min(da, db)
            if d <= 500 and (mejor is None or (otra, d) < mejor[0]):
                mejor = ((otra, d), {"codigo": codigo, "nombre": m.group(2).strip(), "casa": orden[0], "acometida": orden})
    return mejor[1] if mejor else None


def _poste_cercano(kmz: Any, p: LatLon) -> dict[str, Any] | None:
    o, s, e, n = enlace_kmz._caja([p], POSTE_CERCANO_M)
    filas = kmz.execute("SELECT nombre, categoria, ST_Y(geom) AS lat, ST_X(geom) AS lon FROM red_puntos WHERE geom IS NOT NULL AND categoria ILIKE '%%poste%%' "
                        "AND geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326)", (o, s, e, n)).fetchall()
    mejor = None
    for f in filas:
        d = enlace_kmz.distancia_m(p, (float(f["lat"]), float(f["lon"])))
        if d <= POSTE_CERCANO_M and (mejor is None or d < mejor["distancia_m"]):
            mejor = {"nombre": f["nombre"] or f["categoria"] or "Poste", "lat": float(f["lat"]), "lon": float(f["lon"]), "distancia_m": round(d, 1)}
    return mejor


def red_en_imagen(kmz: Any, cuadros: list[dict[str, Any]]) -> tuple[list[list[LatLon]], list[LatLon]]:
    """The KMZ network inside the picture, as it is (Jan): every line of red_lineas, and the poles of red_puntos (a mufa as a white dot would look like
    a pole: the mufas of the client's route are drawn apart, as pins)."""
    if kmz is None:
        return [], []
    import mapa_corte
    o, s, e, n = mapa_corte.caja(cuadros)
    try:
        lineas = enlace_kmz.lineas_en_caja(kmz, o, s, e, n)
        filas = kmz.execute("SELECT categoria, ST_Y(geom) AS lat, ST_X(geom) AS lon FROM red_puntos WHERE geom IS NOT NULL "
                            "AND geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326) LIMIT 5000", (o, s, e, n)).fetchall()
    except Exception:                                                # noqa: BLE001 - a picture without the rest of the network is still useful
        return [], []
    return lineas, [(float(f["lat"]), float(f["lon"])) for f in filas if "poste" in str(f.get("categoria") or "").lower()]


def _ruta_fusion(con: Any, actor: dict[str, Any], lugar: dict[str, Any]) -> dict[str, Any] | None:
    """The client's fusion route, the same texts as «Ruta de fusión» of the zone schema (ruta_hilos): {"lineas", "fin", "avisos"}; None if it cannot be built."""
    from visor_rutas.redes import ruta_hilos
    try:
        if lugar["tipo"] == "puerto":
            r = ruta_hilos.ruta_cliente(con, actor, mufa_id=lugar["mufa_id"], splitter_id=lugar["splitter_id"], numero=lugar["numero"])
        else:
            r = ruta_hilos.ruta_cliente(con, actor, mufa_id=lugar["mufa_id"], hilo_id=lugar["hilo_id"])
    except Exception:                                                # noqa: BLE001 - the cut is still located without it
        return None
    return {"lineas": list(r["plan"]["lineas"]), "fin": r["fin"], "avisos": list(r.get("avisos") or [])}


def _mufas_en_kmz(con: Any, kmz: Any, mufas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The mufas of the route where the KMZ has them (a point with the same name), else at their own coordinate."""
    if kmz is None or not mufas:
        return [{k: m[k] for k in ("nombre", "lat", "lon")} for m in mufas]
    try:
        en_kmz = lienzo.coincidencias_kmz(mufas, kmz, lienzo._cambios_puntos(con))
    except Exception:                                                # noqa: BLE001 - their own coordinate is good enough
        en_kmz = {}
    return [{"nombre": m["nombre"], "lat": (en_kmz.get(m["id"]) or m)["lat"], "lon": (en_kmz.get(m["id"]) or m)["lon"]} for m in mufas]


def _ruta_para_mapa(kmz: Any, recorrido: list[LatLon], sin_servicio: list[LatLon], con_servicio: list[LatLon]) -> dict[str, list[list[LatLon]]]:
    """The client's route for the visor map, split at the cut and coloured over the same KMZ lines as the picture (without the KMZ: as walked)."""
    import mapa_corte
    lineas: list[list[LatLon]] = []
    if kmz is not None and recorrido:
        try:
            lineas = enlace_kmz.lineas_en_caja(kmz, *enlace_kmz._caja(recorrido, 30.0))
        except Exception:                                            # noqa: BLE001
            lineas = []
    if not lineas:
        return {"sin_servicio": [sin_servicio] if len(sin_servicio) > 1 else [], "con_servicio": [con_servicio] if len(con_servicio) > 1 else []}
    return {"sin_servicio": mapa_corte.sobre_red(sin_servicio, lineas), "con_servicio": mapa_corte.sobre_red(con_servicio, lineas)}


def partir(tramos: list[dict[str, Any]], indice: int, corte: LatLon) -> tuple[list[LatLon], list[LatLon]]:
    """The client's path split at the cut: (house -> cut: without service, cut -> node: still working). `indice`: the tramo where the cut fell."""
    antes = [p for t in tramos[:indice] for p in t["puntos"]]
    puntos = list(tramos[indice]["puntos"]) if 0 <= indice < len(tramos) else []
    j = 0
    if len(puntos) >= 2:
        def dist(k: int) -> float:                                  # distance (m) from the cut to the segment k -> k+1
            a, b = puntos[k], puntos[k + 1]
            kx = math.cos(math.radians(corte[0]))
            ax, ay, bx, by = (a[1] - corte[1]) * kx, a[0] - corte[0], (b[1] - corte[1]) * kx, b[0] - corte[0]
            dx, dy = bx - ax, by - ay
            f = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
            return math.hypot(ax + f * dx, ay + f * dy)
        j = min(range(len(puntos) - 1), key=dist)
    despues = [p for t in tramos[indice + 1:] for p in t["puntos"]]
    return antes + puntos[:j + 1] + [corte], [corte] + puntos[j + 1:] + despues


def casas_guardadas(con: Any, codigo: str) -> list[LatLon]:
    """Every saved coordinate of the client in «COORDENADA CLIENTES» of Mis lugares (coordenadas_clientes_lugares)."""
    filas = con.execute("SELECT DISTINCT ST_Y(geom) AS lat, ST_X(geom) AS lon FROM redes.lugares_elementos WHERE borrado_en IS NULL AND tipo = 'marca' "
                        "AND propiedades ->> 'origen' = 'coordenadas_clientes' AND upper(propiedades ->> 'codigo') = %s", (codigo,)).fetchall()
    return [(float(f["lat"]), float(f["lon"])) for f in filas]


def casa_guardada(con: Any, codigo: str, cerca: LatLon) -> LatLon | None:
    """The client's house as saved in «COORDENADA CLIENTES» of Mis lugares, the one nearest to its mufa (≤ 2 km)."""
    casas = [c for c in casas_guardadas(con, codigo) if enlace_kmz.distancia_m(c, cerca) <= 2000]
    return min(casas, key=lambda c: enlace_kmz.distancia_m(c, cerca)) if casas else None


def _con_casa_guardada(cliente: dict[str, Any] | None, casa: LatLon | None, codigo: str) -> dict[str, Any] | None:
    """The KMZ drop oriented to start at the saved house; without a KMZ drop, the saved house alone (the drop is measured straight)."""
    if casa is None:
        return cliente
    if cliente and cliente.get("acometida") and len(cliente["acometida"]) >= 2:
        linea = list(cliente["acometida"])
        if enlace_kmz.distancia_m(casa, linea[-1]) < enlace_kmz.distancia_m(casa, linea[0]):
            linea.reverse()
        return {**cliente, "casa": linea[0], "acometida": linea}
    return {**(cliente or {"codigo": codigo, "nombre": ""}), "casa": casa, "acometida": None}


def _caminata(rec: dict[str, Any], desde: str) -> tuple[list[int], bool]:
    """(indices of the tramos in walking order, backwards?) for a starting point."""
    n = len(rec["tramos"])
    i = rec["splitter_indice"]
    if desde in ("splitter_cliente", "splitter_nodo") and i is None:
        raise DatosInvalidos({"desde": "este cliente no tiene splitter en su camino: mida desde el cliente o desde el nodo"})
    if desde == "cliente":
        return list(range(n)), False
    if desde == "nodo":
        return list(reversed(range(n))), True
    if desde == "splitter_nodo":
        return list(range(i, n)), False
    return list(reversed(range(i))), True


def _punto(rec: dict[str, Any], desde: str, metros: float, numero: int, avisos: list[str]) -> dict[str, Any]:
    orden, atras = _caminata(rec, desde)
    tramos = [list(reversed(rec["tramos"][k]["puntos"])) if atras else rec["tramos"][k]["puntos"] for k in orden]
    if not tramos:
        raise DatosInvalidos({"desde": "no hay recorrido desde esa punta"})
    r = caminar(tramos, metros)
    t = rec["tramos"][orden[r["indice_tramo"]]]
    if r["pasado_m"] > 0:
        fin = t["desde"] if atras else t["hasta"]
        avisos.append(f"La traza {numero} ({metros:g} m) pasa del final del recorrido por {r['pasado_m']:g} m: el punto quedó en {fin}")
    return {"traza": numero, "desde": desde, "metros": metros, "lat": r["punto"][0], "lon": r["punto"][1], "tipo": t["tipo"],
            "cable": t["cable"]["nombre"] if t["cable"] else "Acometida del cliente", "hilo": t["hilo"], "fuente": t["fuente"],
            "desde_mufa": t["hasta"] if atras else t["desde"], "a_m": r["a_m"], "pasado_m": r["pasado_m"], "tramo": orden[r["indice_tramo"]]}


def _largo_entre(rec: dict[str, Any], a: str, b: str) -> float:
    """Length of the stretch between two opposite starting points (what the two traces should add up to)."""
    i = rec["splitter_indice"]
    n = len(rec["tramos"])
    rango = {frozenset(("cliente", "nodo")): range(n), frozenset(("cliente", "splitter_cliente")): range(i or 0),
             frozenset(("splitter_nodo", "nodo")): range(i or 0, n)}[frozenset((a, b))]
    return round(sum(rec["tramos"][k]["longitud_m"] for k in rango), 1)


def ubicar(con: Any, actor: dict[str, Any], *, coordenada: str | None = None, codigo: str | None = None, ubicacion: int | None = None,
           trazas: list[dict[str, Any]] | None = None, kmz: Any = None) -> dict[str, Any]:
    """Locates the cut: see the module's docstring. Several places of the client in the scheme and no `ubicacion`: {"cliente", "opciones"} to choose one."""
    cfg = enlace_kmz.cargar_configuracion()
    lista = [t for t in (trazas or []) if isinstance(t, dict)]
    if not 1 <= len(lista) <= 2:
        raise DatosInvalidos({"trazas": "escriba una traza, o dos desde las dos puntas del mismo tramo"})
    limpias = []
    for t in lista:
        if t.get("desde") not in PUNTAS:
            raise DatosInvalidos({"desde": "elija desde dónde se midió"})
        limpias.append({"desde": t["desde"], "metros": metraje(t.get("metros"))})
    if len(limpias) == 2 and {limpias[0]["desde"], limpias[1]["desde"]} not in PARES:
        raise DatosInvalidos({"desde": "la segunda traza debe ser desde la otra punta del mismo tramo (cliente y splitter, cliente y nodo, o splitter y nodo)"})

    avisos: list[str] = []
    cerrar = kmz is None
    kmz = kmz if kmz is not None else lienzo.conexion_kmz()
    try:
        cliente: dict[str, Any] | None = None
        punto: LatLon | None = None
        id_buscado = _id_servicio(codigo) or _id_servicio(coordenada)
        if id_buscado and not CODIGO.match(str(codigo or "")):
            codigo = _codigo_por_id(con, actor, id_buscado) or codigo
            coordenada = None if _id_servicio(coordenada) else coordenada
            if not codigo and not coordenada:
                raise DatosInvalidos({"cliente": f"{id_buscado} no está en el esquema de ninguna zona que usted vea: escriba la coordenada o el código del cliente"})
        if coordenada and str(coordenada).strip() and not CODIGO.match(str(coordenada)):
            lat, lon = _coordenada(coordenada)
            punto = (lat, lon)
            if kmz is None:
                raise ErrorRedes("Sin la base del KMZ no se puede buscar el cliente por su coordenada: escriba su código (C12345)")
            r = cliente_por_coordenada(kmz, lat, lon, float(cfg["radio_cliente_m"]))
            if r["cliente"] is None:
                cerca = r["mas_cercano"]
                quien = (f"el cliente más cercano, {cerca['codigo']} {cerca['nombre']}, está a {cerca['distancia_m']:g} m" if cerca
                         else "no hay clientes del KMZ cerca")
                raise DatosInvalidos({"cliente": f"No hay un cliente a {cfg['radio_cliente_m']:g} m de esa coordenada: {quien}"})
            cliente = r["cliente"]
            codigo = cliente["codigo"]
        codigo = _codigo(codigo or (coordenada if coordenada and CODIGO.match(str(coordenada)) else ""))
        if not CODIGO.match(codigo):
            raise DatosInvalidos({"cliente": "escriba la coordenada del cliente o su código (C12345)"})
        codigo = CODIGO.match(codigo).group(1).upper()
        lugares = ubicaciones(con, actor, codigo)
        if not lugares:
            listado = listado_sin_hilo(con, actor, codigo)
            raise DatosInvalidos({"cliente": f"{codigo} está anotado en {listado} pero no tiene hilo asignado en el esquema: asígnelo para poder medir" if listado
                                  else f"{codigo} no está en el esquema de ninguna zona que usted vea"})
        eleccion: str | None = None
        if ubicacion is not None:
            lugar = next((u for u in lugares if u["id"] == int(ubicacion)), None)
            if lugar is None:
                raise DatosInvalidos({"ubicacion": "elija una de las opciones"})
            eleccion = f"Elegido por usted entre {len(lugares)} lugares" if len(lugares) > 1 else None
        else:
            if punto is None and len(lugares) > 1:
                guardadas = casas_guardadas(con, codigo)
                punto = guardadas[0] if len(guardadas) == 1 else None
            lugar, eleccion, dudas = elegir_lugar(lugares, punto=punto, id_servicio=id_buscado, kmz_cliente=cliente,
                                                  zonas=zonas_cerca(con, punto) if punto else None)
            if lugar is None:
                return {"cliente": {"codigo": codigo, **({k: cliente[k] for k in ("nombre", "casa")} if cliente else {})}, "opciones": dudas}
        m = red_elemento(con, lugar["mufa_id"])
        if cliente is None:
            if kmz is None:
                avisos.append("Se calculó sin la base del KMZ: se midió por los trazos hechos a mano, sin la acometida del cliente")
            else:
                cliente = _linea_del_codigo(kmz, codigo, (m["lat"], m["lon"]))
        cliente = _con_casa_guardada(cliente, casa_guardada(con, codigo, (m["lat"], m["lon"])), codigo)
        rec = recorrido(con, actor, lugar, casa=cliente["casa"] if cliente else None, acometida=cliente["acometida"] if cliente else None, kmz=kmz)
        avisos += rec["avisos"]

        puntos = [_punto(rec, t["desde"], t["metros"], i, avisos) for i, t in enumerate(limpias, 1)]
        coinciden = None
        suma = None
        if len(puntos) == 1:
            p = (puntos[0]["lat"], puntos[0]["lon"])
            corte = {"lat": p[0], "lon": p[1], "cuadros": [{"centro": p, "lado_m": LADO_CUADRO_M, "texto": "Corte: " + _texto(p)}]}
        else:
            a, b = (puntos[0]["lat"], puntos[0]["lon"]), (puntos[1]["lat"], puntos[1]["lon"])
            d = enlace_kmz.distancia_m(a, b)
            medio = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            coinciden = d <= float(cfg["coinciden_m"])
            if coinciden:
                corte = {"lat": medio[0], "lon": medio[1], "cuadros": [{"centro": medio, "lado_m": max(LADO_MINIMO_M, d * 1.5), "texto": "Corte: " + _texto(medio)}]}
            else:
                avisos.append(f"Las dos trazas no coinciden por {d:,.0f} m: revise los dos puntos".replace(",", "."))
                corte = {"lat": medio[0], "lon": medio[1], "cuadros": [{"centro": a, "lado_m": LADO_CUADRO_M, "texto": "Traza 1: " + _texto(a)},
                                                                     {"centro": b, "lado_m": LADO_CUADRO_M, "texto": "Traza 2: " + _texto(b)}]}
            largo = _largo_entre(rec, limpias[0]["desde"], limpias[1]["desde"])
            suma = {"suma_m": round(limpias[0]["metros"] + limpias[1]["metros"], 1), "recorrido_m": largo}
            if abs(suma["suma_m"] - largo) > float(cfg["coinciden_m"]):
                avisos.append(f"Las dos trazas suman {suma['suma_m']:g} m y el tramo entre sus puntas mide {largo:g} m: puede faltar un cable en el esquema o en el KMZ")
        poste = None
        if kmz is not None:
            try:
                poste = _poste_cercano(kmz, (corte["lat"], corte["lon"]))
            except Exception:                                        # noqa: BLE001 - only informative
                poste = None
        recorrido_puntos = [p for t in rec["tramos"] for p in t["puntos"]]
        sin_servicio, con_servicio = partir(rec["tramos"], puntos[0]["tramo"], (corte["lat"], corte["lon"]))
        red_lineas, red_puntos = red_en_imagen(kmz, corte["cuadros"])
        mufas = _mufas_en_kmz(con, kmz, rec["mufas"])
        ruta_mapa = _ruta_para_mapa(kmz, recorrido_puntos, sin_servicio, con_servicio)
        resultado = {"cliente": {"codigo": codigo, "nombre": (cliente or {}).get("nombre") or "", "lugar": lugar["texto"], "eleccion": eleccion or ""},
                     "tramos": rec["tramos"], "splitters": rec["splitters"], "splitter_indice": rec["splitter_indice"], "fin": rec["fin"],
                     "puntos": puntos, "corte": {**corte, "texto": _texto((corte["lat"], corte["lon"]))}, "coinciden": coinciden,
                     "suma_vs_recorrido": suma, "poste_cercano": poste, "avisos": avisos, "recorrido": recorrido_puntos,
                     "mufas": mufas, "ruta_mapa": ruta_mapa, "ruta_fusion": _ruta_fusion(con, actor, lugar)}
    finally:
        if cerrar and kmz is not None:
            kmz.close()
    png = _imagen(resultado, red_lineas, red_puntos, sin_servicio, con_servicio, mufas)
    resultado["imagen"] = _data_url(png)
    if png is None:
        resultado["avisos"].append("Sin captura: no se pudo bajar la imagen satelital (copie la coordenada)")
    resultado["corte_id"] = _guardar(con, actor, lugar, limpias, resultado, png)
    con.execute("INSERT INTO redes.auditoria (usuario_id, usuario, accion, detalle) VALUES (%s, %s, 'ubicar_corte', %s)",
                (actor.get("id"), actor.get("nombre"), json.dumps({"cliente": codigo, "trazas": limpias, "corte": resultado["corte"]["texto"]})))
    return resultado


def red_elemento(con: Any, elemento_id: int) -> dict[str, Any]:
    return trazado._Red(con).elemento(int(elemento_id))


def _data_url(png: bytes | None) -> str | None:
    import base64
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii") if png else None


def _guardar(con: Any, actor: dict[str, Any], lugar: dict[str, Any], trazas: list[dict[str, Any]], resultado: dict[str, Any], png: bytes | None) -> int:
    """Every located cut is kept (Jan: to look at it again): the whole answer without the picture, and the picture apart."""
    from psycopg.types.json import Jsonb
    datos = json.loads(json.dumps({k: v for k, v in resultado.items() if k not in ("imagen", "corte_id")}))
    fila = con.execute(
        "INSERT INTO redes.cortes (proyecto_id, codigo_cliente, nombre_cliente, trazas, lat, lon, coordenada, resultado, imagen, creado_por) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (int(lugar["proyecto_id"]), resultado["cliente"]["codigo"], resultado["cliente"].get("nombre") or None, Jsonb(trazas), resultado["corte"]["lat"],
         resultado["corte"]["lon"], resultado["corte"]["texto"], Jsonb(datos), png, actor.get("id"))).fetchone()
    return int(fila["id"])


def cortes_guardados(con: Any, actor: dict[str, Any], *, texto: str | None = None, limite: int = 200) -> dict[str, Any]:
    """The saved cuts the actor can see (those of the projects they see), newest first; `texto` filters by the client's code or name."""
    filtro, args = "c.borrado_en IS NULL", []
    t = " ".join(str(texto or "").split())
    if t:
        filtro += " AND (c.codigo_cliente ILIKE %s OR c.nombre_cliente ILIKE %s)"
        args += [f"%{t}%", f"%{t}%"]
    filas = con.execute(
        "SELECT c.id, c.proyecto_id, p.nombre AS proyecto, c.codigo_cliente, c.nombre_cliente, c.trazas, c.coordenada, c.lat, c.lon, c.creado_en, "
        "u.nombre AS usuario FROM redes.cortes c JOIN redes.proyectos p ON p.id = c.proyecto_id LEFT JOIN redes.usuarios u ON u.id = c.creado_por "
        f"WHERE {filtro} ORDER BY c.creado_en DESC, c.id DESC LIMIT %s", (*args, max(1, min(int(limite), 1000)))).fetchall()
    vistos: dict[int, bool] = {}
    cortes = []
    for f in filas:
        if f["proyecto_id"] not in vistos:
            vistos[f["proyecto_id"]] = proyectos.puede_ver(con, actor, f["proyecto_id"])
        if vistos[f["proyecto_id"]]:
            cortes.append({**dict(f), "creado_en": f["creado_en"].isoformat()})
    return {"cortes": cortes}


def corte_guardado(con: Any, actor: dict[str, Any], *, id: int) -> dict[str, Any]:
    """A saved cut as it was answered then (with its picture), plus {"guardado": {id, creado_en, usuario}}."""
    f = con.execute("SELECT c.*, u.nombre AS usuario FROM redes.cortes c LEFT JOIN redes.usuarios u ON u.id = c.creado_por "
                    "WHERE c.id = %s AND c.borrado_en IS NULL", (int(id),)).fetchone()
    if f is None or not proyectos.puede_ver(con, actor, f["proyecto_id"]):
        raise NoEncontrado("Ese corte no está guardado o no es de un proyecto que usted vea")
    return {**f["resultado"], "imagen": _data_url(bytes(f["imagen"]) if f["imagen"] is not None else None), "corte_id": f["id"],
            "guardado": {"id": f["id"], "creado_en": f["creado_en"].isoformat(), "usuario": f["usuario"]}}


def _imagen(r: dict[str, Any], red_lineas: list[list[LatLon]], red_puntos: list[LatLon], sin_servicio: list[LatLon], con_servicio: list[LatLon],
            mufas: list[dict[str, Any]]) -> bytes | None:
    """The picture for the crews (PNG), None when the satellite tiles cannot be downloaded."""
    import mapa_corte
    return mapa_corte.generar(red=red_lineas, puntos=red_puntos, sin_servicio=sin_servicio, con_servicio=con_servicio, cuadros=r["corte"]["cuadros"], mufas=mufas)
