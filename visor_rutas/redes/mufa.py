"""Editor de mufa (fase 4): hilos, splitters, conectores y conexiones dentro de una mufa.

Una vista por mufa: los cables que llegan o salen de ella (cada uno con sus hilos), sus
splitters y conectores, y las conexiones entre hilos y puertos. Desde aquí se navega a la mufa
del otro extremo de cada cable.

    cambios = {"posiciones": [{cable_id, x, y}],
               "splitters":  [{id, version?, nombre, salidas, relacion?, conector?, x, y, eliminar?}],
               "conectores": [{id, version?, nombre, tipo?, x, y, eliminar?}],
               "conexiones": [{id, version?, a: extremo, b: extremo, eliminar?}],
               "hilos":      [{id, version, estado, observacion?}],
               "notas":      [{id, version?, html, x, y, ancho?, eliminar?}]}
    extremo = {"hilo": id} | {"splitter": id|"n3", "lado": "entrada"|"salida", "numero": n}
              | {"conector": id|"n4", "lado": "entrada"|"salida"}

Como en el editor de mapa: ids de texto ("n3") = nuevos, una sola transacción, bloqueo
optimista por registro e historial (entidad splitter / conector / conexion / hilo / nota).
"""
import re
from typing import Any

from visor_rutas.redes import bandejas, energia, proyectos, repositorio, texto
from visor_rutas.redes.db import ConflictoVersion, DatosInvalidos, NoEncontrado, SinPermiso

SALIDAS = (2, 4, 8, 16, 32)
CLASES_SPLITTER = (None, "primario", "secundario")                                    # None: automatic, its name says it
ESTADOS = ("activo", "oscura", "baja", "reservado", "danado")
TIPOS_CONEXION = ("continuidad", "sangria", "punta", "primario", "secundario")      # None: a plain splice. «sangria» lives in the `sangria` column, the others in `tipo`


def tipo_conexion(fila: Any) -> str | None:
    """The kind a connection is shown as: «sangria» when it is a tap, else its saved type (None: a plain splice)."""
    return "sangria" if fila["sangria"] else fila.get("tipo")


def _tipo_valido(valor: Any, quien: str) -> str | None:
    t = (str(valor).strip().lower() if valor else "") or None
    if t == "empalme":
        t = None
    if t is not None and t not in TIPOS_CONEXION:
        raise DatosInvalidos({quien: "tipo de conexión no válido"})
    return t
NOMBRE_ESTADO = {"activo": "activo", "oscura": "fibra oscura", "baja": "cliente de baja", "reservado": "reservado",
                 "danado": "dañado"}


# --------------------------------------------------------------------------- lectura

def _mufa(con: Any, mufa_id: int) -> dict[str, Any]:
    fila = con.execute("SELECT id, proyecto_id, tipo, subtipo, nombre, codigo, propiedades, fuente, confianza, estado_migracion, "
                       "ref_visio ->> 'nombre_visio' AS nombre_visio, ref_visio ->> 'nodo_id' AS nodo_visio, coalesce((ref_visio ->> 'sin_visio')::boolean, false) AS sin_visio, "
                       "ST_Y(ubicacion::geometry) AS lat, ST_X(ubicacion::geometry) AS lon, version FROM redes.elementos "
                       "WHERE id = %s AND borrado_en IS NULL", (int(mufa_id),)).fetchone()
    if fila is None or fila["tipo"] not in ("mufa", "nodo", "odf"):
        raise NoEncontrado("La mufa no existe (o fue eliminada)")
    return dict(fila)


def _describir_extremo(con: Any, hilo_id: int, mufa_id: int) -> str | None:
    """What fibre `hilo_id` is connected to inside mufa `mufa_id` (None: nothing)."""
    cs = con.execute("SELECT * FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL "
                     "AND (a_hilo_id = %s OR b_hilo_id = %s) ORDER BY id", (mufa_id, hilo_id, hilo_id)).fetchall()
    if not cs:
        return None
    return " + ".join(_texto_extremo(con, *((c["b_hilo_id"], c["b_puerto_id"]) if c["a_hilo_id"] == hilo_id else (c["a_hilo_id"], c["a_puerto_id"])))
                      for c in cs)                               # a tapped fibre (sangría) has several ends


def _texto_extremo(con: Any, hilo_id: int | None, puerto_id: int | None) -> str:
    if hilo_id is not None:
        f = con.execute("SELECT h.numero, c.nombre FROM redes.hilos h JOIN redes.cables c ON c.id = h.cable_id WHERE h.id = %s",
                        (hilo_id,)).fetchone()
        return f"fusión con {f['nombre']} hilo {f['numero']}"
    p = con.execute("SELECT p.lado, p.numero, s.nombre AS splitter, k.nombre AS conector FROM redes.puertos p "
                    "LEFT JOIN redes.splitters s ON s.id = p.splitter_id LEFT JOIN redes.conectores k ON k.id = p.conector_id "
                    "WHERE p.id = %s", (puerto_id,)).fetchone()
    if p["splitter"]:
        puerto = "entrada" if p["lado"] == "entrada" else f"salida {p['numero']}"
        return f"{p['splitter']} · {puerto}"
    return f"conector {p['conector']}"


def _ref_puerto(con: Any, puerto_id: int) -> dict[str, Any]:
    p = con.execute("SELECT splitter_id, conector_id, lado, numero FROM redes.puertos WHERE id = %s", (puerto_id,)).fetchone()
    if p["splitter_id"] is not None:
        return {"splitter": p["splitter_id"], "lado": p["lado"], "numero": p["numero"]}
    return {"conector": p["conector_id"], "lado": p["lado"]}


def leer(con: Any, actor: dict[str, Any], *, mufa_id: int) -> dict[str, Any]:
    """Everything the mufa editor draws."""
    m = _mufa(con, mufa_id)
    if not proyectos.puede_ver(con, actor, m["proyecto_id"]):
        raise SinPermiso("No tiene acceso a este proyecto")
    proyecto = con.execute("SELECT id, codigo, nombre FROM redes.proyectos WHERE id = %s", (m["proyecto_id"],)).fetchone()
    posiciones = {f["cable_id"]: (f["x"], f["y"], f["version"], bool(f["espejo"])) for f in con.execute(
        "SELECT cable_id, x, y, version, espejo FROM redes.mufa_cables WHERE mufa_id = %s", (m["id"],)).fetchall()}
    cables = []
    for c in con.execute(
            "SELECT c.*, o.nombre AS o_nombre, o.tipo AS o_tipo, o.subtipo AS o_subtipo, d.nombre AS d_nombre, d.tipo AS d_tipo, "
            "d.subtipo AS d_subtipo FROM redes.cables c JOIN redes.elementos o ON o.id = c.origen_id "
            "JOIN redes.elementos d ON d.id = c.destino_id WHERE c.borrado_en IS NULL AND (c.origen_id = %(m)s OR c.destino_id = %(m)s) "
            f"AND {repositorio.cable_visible('c')} ORDER BY c.id", {"m": m["id"]}).fetchall():
        llega = c["destino_id"] == m["id"]
        otro_id = c["origen_id"] if llega else c["destino_id"]
        pre = "o_" if llega else "d_"
        fibras = []
        clientes_hilo: dict[int, dict[str, Any]] = {}                # the client at the end of the fibre (where it goes to the client)
        clientes_segmento: dict[int, dict[str, Any]] = {}            # the client on the segment of the fibre (as the Visio draws it: an arrow from the client to the fibre)
        for f in con.execute(
                "SELECT s.id, s.version, s.hilo_id, s.codigo_cliente, s.nombre, s.id_servicio, s.elemento_id, s.hilo_cliente, s.segmento, s.fuente FROM redes.hilo_servicios s "
                "JOIN redes.hilos h ON h.id = s.hilo_id WHERE h.cable_id = %s AND s.borrado_en IS NULL", (c["id"],)).fetchall():
            (clientes_segmento if f["segmento"] else clientes_hilo)[f["hilo_id"]] = {k: f[k] for k in ("id", "version", "codigo_cliente", "nombre", "id_servicio", "elemento_id", "hilo_cliente", "fuente")}
        for h in con.execute("SELECT id, numero, buffer, color, color_buffer, estado, observacion, version FROM redes.hilos "
                             "WHERE cable_id = %s AND borrado_en IS NULL ORDER BY numero", (c["id"],)).fetchall():
            fibras.append({**h, "lejos": _describir_extremo(con, h["id"], otro_id) if c[pre + "tipo"] in ("mufa", "nodo", "odf") else None,
                           "cliente": clientes_hilo.get(h["id"]),                       # the client that is on this fibre by itself (None: no one)
                           "cliente_segmento": clientes_segmento.get(h["id"])})
        x, y, pos_version, espejo = posiciones.get(c["id"], (None, None, None, False))
        cables.append({"id": c["id"], "nombre": c["nombre"], "clase": c["clase"], "tipo": c["tipo"], "hilos": c["hilos"],
                       "hilos_por_buffer": c["hilos_por_buffer"], "color": c["color"], "longitud_m": float(c["longitud_m"]),
                       "metraje": c["metraje"], "lado": "entrada" if llega else "salida", "version": c["version"],
                       "origen": {"id": c["origen_id"], "nombre": c["o_nombre"], "tipo": c["o_tipo"], "subtipo": c["o_subtipo"]},
                       "destino": {"id": c["destino_id"], "nombre": c["d_nombre"], "tipo": c["d_tipo"], "subtipo": c["d_subtipo"]},
                       "otro": {"id": otro_id, "nombre": c[pre + "nombre"], "tipo": c[pre + "tipo"], "subtipo": c[pre + "subtipo"]},
                       "x": x, "y": y, "pos_version": pos_version, "espejo": espejo, "fibras": fibras})
    servicios: dict[int, dict[int, dict[str, Any]]] = {}
    for f in con.execute(
            "SELECT p.splitter_id, p.numero, x.version, x.codigo_cliente, x.nombre, x.id_servicio, x.elemento_id, x.hilo_cliente, x.fuente FROM redes.puerto_servicios x "
            "JOIN redes.puertos p ON p.id = x.puerto_id JOIN redes.splitters s ON s.id = p.splitter_id "
            "WHERE s.mufa_id = %s AND s.borrado_en IS NULL AND x.borrado_en IS NULL", (m["id"],)).fetchall():
        servicios.setdefault(f["splitter_id"], {})[f["numero"]] = {k: f[k] for k in ("version", "codigo_cliente", "nombre", "id_servicio", "elemento_id", "hilo_cliente", "fuente")}
    splitters = [dict(s) | {"puertos": _puertos(con, splitter_id=s["id"]), "servicios": servicios.get(s["id"], {}),
                            "propiedades": s["propiedades"] or {}} for s in con.execute(
        "SELECT id, nombre, salidas, relacion, conector, clase, x, y, propiedades, fuente, confianza, version FROM redes.splitters "
        "WHERE mufa_id = %s AND borrado_en IS NULL ORDER BY id", (m["id"],)).fetchall()]
    clientes = [dict(f) for f in con.execute(
        "SELECT codigo_cliente, nombre, id_servicio, elemento_id, hilos, x, y, largo, baja, fuente FROM redes.mufa_clientes WHERE mufa_id = %s AND borrado_en IS NULL "
        "ORDER BY codigo_cliente NULLS LAST, nombre", (m["id"],)).fetchall()]
    conectores = [dict(k) for k in con.execute(
        "SELECT id, nombre, tipo, x, y, version FROM redes.conectores WHERE mufa_id = %s AND borrado_en IS NULL ORDER BY id",
        (m["id"],)).fetchall()]
    hilos_visibles = {f["id"] for c in cables for f in c["fibras"]}
    conexiones = []
    filas_conexion = con.execute("SELECT * FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL ORDER BY id", (m["id"],)).fetchall()
    con_luz = energia.luz_de_conexiones(con, filas_conexion)                      # does the light of the node reach each connection
    for x in filas_conexion:
        if any(h and h not in hilos_visibles for h in (x["a_hilo_id"], x["b_hilo_id"])):
            continue                                                      # a connection of a hidden cable (see repositorio.cable_visible) is not drawn
        conexiones.append({"id": x["id"], "version": x["version"], "fuente": x["fuente"], "confianza": x["confianza"],
                           "bandeja": x["bandeja"], "posicion": x["posicion_en_bandeja"], "posicion_estimada": x["posicion_estimada"], "sangria": x["sangria"], "tipo": tipo_conexion(x), "luz": con_luz.get(x["id"], False),
                           "a": {"hilo": x["a_hilo_id"]} if x["a_hilo_id"] else _ref_puerto(con, x["a_puerto_id"]),
                           "b": {"hilo": x["b_hilo_id"]} if x["b_hilo_id"] else _ref_puerto(con, x["b_puerto_id"])})
    notas = [dict(n) for n in con.execute(
        "SELECT id, html, x, y, ancho, color_fondo, color_texto, version FROM redes.notas WHERE mufa_id = %s AND contexto = 'mufa' AND borrado_en IS NULL "
        "ORDER BY id", (m["id"],)).fetchall()]
    return {"proyecto": dict(proyecto), "mufa": {**{k: m[k] for k in ("id", "tipo", "subtipo", "nombre", "codigo", "fuente", "confianza",
                                                                      "estado_migracion", "nombre_visio", "lat", "lon", "version")},
                                                 "nodo_visio": int(m["nodo_visio"]) if str(m["nodo_visio"] or "").isdigit() else None, "sin_visio": bool(m["sin_visio"]),
                                                 "propiedades": m["propiedades"] or {},
                                                 "puede_editar": proyectos.puede_editar(con, actor, m["proyecto_id"])},
            "cables": cables, "splitters": splitters, "conectores": conectores, "conexiones": conexiones, "notas": notas,
            "clientes": clientes, **bandejas.leer(con, m["id"])}


def _puertos(con: Any, *, splitter_id: int | None = None, conector_id: int | None = None) -> dict[str, list[int]]:
    filas = con.execute("SELECT lado, numero FROM redes.puertos WHERE splitter_id IS NOT DISTINCT FROM %s "
                        "AND conector_id IS NOT DISTINCT FROM %s ORDER BY lado, numero", (splitter_id, conector_id)).fetchall()
    return {"entrada": [f["numero"] for f in filas if f["lado"] == "entrada"],
            "salida": [f["numero"] for f in filas if f["lado"] == "salida"]}


# --------------------------------------------------------------------------- escritura

def _crear_puertos(con: Any, *, splitter_id: int | None = None, conector_id: int | None = None, salidas: int = 1) -> None:
    con.execute("INSERT INTO redes.puertos (splitter_id, conector_id, lado, numero) VALUES (%s, %s, 'entrada', 1) "
                "ON CONFLICT DO NOTHING", (splitter_id, conector_id))
    for n in range(1, salidas + 1):
        con.execute("INSERT INTO redes.puertos (splitter_id, conector_id, lado, numero) VALUES (%s, %s, 'salida', %s) "
                    "ON CONFLICT DO NOTHING", (splitter_id, conector_id, n))


def _texto_corto(valor: Any, maximo: int) -> str | None:
    t = " ".join(str(valor or "").split())
    return t[:maximo] or None


def _numero(valor: Any, quien: str, campo: str) -> float:
    try:
        n = float(valor)
    except (TypeError, ValueError):
        raise DatosInvalidos({quien: f"{campo} no válido"}) from None
    if not -1e6 < n < 1e6:
        raise DatosInvalidos({quien: f"{campo} fuera de rango"})
    return n


def _es_nuevo(ref: Any) -> bool:
    return isinstance(ref, str) and not ref.lstrip("-").isdigit()


def _actualizar(con: Any, tabla: str, id_: int, d: dict[str, Any], valores: dict[str, Any], actor: dict[str, Any],
                quien: str) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        return repositorio.actualizar(con, tabla, id_, int(d.get("version") or 0), valores, actor["id"])
    except ConflictoVersion:
        raise ConflictoVersion(f"{quien}: otro usuario lo cambió mientras usted editaba. Recargue la mufa.") from None


def _valores_cliente(con: Any, actor: dict[str, Any], d: dict[str, Any], quien: str, proyecto_id: int) -> dict[str, Any]:
    """The checked fields of a client put on a fibre or on a splitter output (code C#####, name, service ID, and the client of the map when there is one)."""
    codigo = _texto_corto(d.get("codigo_cliente"), 20)
    codigo = codigo.upper() if codigo else None
    if codigo and not re.fullmatch(r"C\d{3,7}", codigo):
        raise DatosInvalidos({quien: "el código del cliente es una C seguida de números (por ejemplo C23839)"})
    nombre, servicio = _texto_corto(d.get("nombre"), 160) or None, _texto_corto(d.get("id_servicio"), 40) or None
    if not (codigo or nombre or servicio):
        raise DatosInvalidos({quien: "escriba el código, el nombre o el ID de servicio del cliente"})
    elemento = None
    if d.get("elemento_id"):
        # the client of the map may live in another project (the existing network is split by zone: a client is in the zone project of the map, not always in this mufa's)
        e = con.execute("SELECT id, tipo, proyecto_id FROM redes.elementos WHERE id = %s AND borrado_en IS NULL", (int(d["elemento_id"]),)).fetchone()
        if e is None or e["tipo"] != "cliente":
            raise DatosInvalidos({quien: "el cliente del mapa ya no existe"})
        if e["proyecto_id"] != proyecto_id and not proyectos.puede_ver(con, actor, e["proyecto_id"]):
            raise DatosInvalidos({quien: "no tiene acceso al proyecto del cliente del mapa"})
        elemento = e["id"]
    return {"codigo_cliente": codigo, "nombre": nombre, "id_servicio": servicio, "elemento_id": elemento, "hilo_cliente": _hilo_cliente(d.get("hilo_cliente"), quien)}


MAX_HILOS_CLIENTE = 48


def _color(valor: Any, quien: str) -> str | None:
    """#rrggbb in lower case, or None (the default colour)."""
    if valor in (None, ""):
        return None
    t = str(valor).strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", t):
        raise DatosInvalidos({quien: "el color va como #rrggbb"})
    return t


def _hilo_cliente(valor: Any, quien: str, campo: str = "hilo del cliente") -> int:
    """The number of the client's own fibre that is on this fibre / output (1 when the client has a single line)."""
    try:
        n = int(valor if valor not in (None, "") else 1)
    except (TypeError, ValueError):
        raise DatosInvalidos({quien: f"el {campo} es un número"}) from None
    if not 1 <= n <= MAX_HILOS_CLIENTE:
        raise DatosInvalidos({quien: f"el {campo} va de 1 a {MAX_HILOS_CLIENTE}"})
    return n


def _guardar_cliente_mufa(con: Any, actor: dict[str, Any], mid: int, d: dict[str, Any], proyecto_id: int) -> None:
    """A client of the mufa (how many fibres it has, where its card is on the canvas): created when the mufa did not list it, else updated.
    Only what the person configured: putting a client on a fibre does not list it in the mufa (that decides whether a fusion is a tap)."""
    codigo = _texto_corto(d.get("codigo_cliente"), 20)
    codigo = codigo.upper() if codigo else None
    nombre, servicio = _texto_corto(d.get("nombre"), 160) or None, _texto_corto(d.get("id_servicio"), 40) or None
    if not (codigo or nombre or servicio):
        raise DatosInvalidos({"Cliente": "escriba el código, el nombre o el ID de servicio del cliente"})
    quien = f"Cliente {codigo or nombre or servicio}"
    if codigo and not re.fullmatch(r"C\d{3,7}", codigo):
        raise DatosInvalidos({quien: "el código del cliente es una C seguida de números (por ejemplo C23839)"})
    if codigo:
        # the code and then the service ID: the same code with another ID is another service
        previo = con.execute("SELECT * FROM redes.mufa_clientes WHERE mufa_id = %s AND borrado_en IS NULL AND codigo_cliente = %s "
                             "AND upper(replace(coalesce(id_servicio, ''), ' ', '')) = upper(replace(%s, ' ', '')) FOR UPDATE", (mid, codigo, servicio or "")).fetchone()
    else:
        previo = con.execute("SELECT * FROM redes.mufa_clientes WHERE mufa_id = %s AND borrado_en IS NULL AND codigo_cliente IS NULL AND lower(nombre) = lower(%s) FOR UPDATE",
                             (mid, nombre or servicio)).fetchone()
    valores: dict[str, Any] = {"hilos": _hilo_cliente(d.get("hilos"), quien, "número de hilos del cliente")}
    if d.get("x") is not None and d.get("y") is not None:
        valores["x"], valores["y"] = _numero(d["x"], quien, "x"), _numero(d["y"], quien, "y")
    largo = _numero(d["largo"], quien, "largo") if d.get("largo") is not None else None          # a client with one fibre: the length of its straight line (None: automatic)
    if largo is not None and not 10 <= largo <= 3000:
        raise DatosInvalidos({quien: "el largo de la línea va de 10 a 3000"})
    valores["largo"] = largo
    valores["baja"] = bool(d.get("baja"))                                           # the client was taken off (drawn in light blue)
    if previo is None:
        fila = repositorio.insertar(con, "mufa_clientes", {"mufa_id": mid, "codigo_cliente": codigo, "nombre": nombre, "id_servicio": servicio,
                                                           **valores, "fuente": "usuario", "confianza": "verificada"}, actor["id"])
        repositorio.registrar(con, actor["id"], "mufa_cliente", fila["id"], "crear", {"cliente": [None, codigo or nombre or servicio]}, proyecto_id=proyecto_id)
        return
    antes, despues = _actualizar(con, "mufa_clientes", previo["id"], {"version": previo["version"]}, valores, actor, quien)
    cambio = repositorio.diferencias({k: antes[k] for k in valores}, {k: despues[k] for k in valores})
    if "hilos" in cambio:
        repositorio.registrar(con, actor["id"], "mufa_cliente", previo["id"], "editar", {"hilos": cambio["hilos"]}, proyecto_id=proyecto_id)


def _alimenta_cliente(con: Any, mufa_id: int, hilo_id: int) -> bool:
    """True when the client that is on this fibre is one of the clients of THIS mufa (so the fibre is tapped here)."""
    return con.execute(
        "SELECT 1 FROM redes.hilo_servicios s WHERE s.hilo_id = %s AND s.borrado_en IS NULL AND s.codigo_cliente IS NOT NULL AND EXISTS ("
        "SELECT 1 FROM redes.mufa_clientes m WHERE m.mufa_id = %s AND m.borrado_en IS NULL AND m.codigo_cliente = s.codigo_cliente)",
        (hilo_id, mufa_id)).fetchone() is not None


def _propio(con: Any, tabla: str, id_: int, mufa_id: int, quien: str) -> dict[str, Any]:
    fila = repositorio.obtener(con, tabla, int(id_), bloquear=True)
    if fila.get("mufa_id") != mufa_id or fila["borrado_en"] is not None:
        raise ConflictoVersion(f"{quien}: ya no existe en esta mufa. Recargue la mufa.")
    return fila


def quitar_conexiones(con: Any, condicion: str, parametros: tuple, usuario_id: int, proyecto_id: int, motivo: str) -> int:
    """Soft-deletes the active connections matching `condicion` (history: one entry each)."""
    filas = con.execute(f"UPDATE redes.conexiones SET borrado_en = now(), actualizado_en = now(), actualizado_por = %s, "
                        f"version = version + 1 WHERE borrado_en IS NULL AND ({condicion}) RETURNING id",
                        (usuario_id, *parametros)).fetchall()
    for f in filas:
        repositorio.registrar(con, usuario_id, "conexion", f["id"], "eliminar", {"motivo": [None, motivo]}, proyecto_id=proyecto_id)
    return len(filas)


def guardar(con: Any, actor: dict[str, Any], *, mufa_id: int, cambios: dict[str, Any]) -> dict[str, Any]:
    """Applies the mufa editor's changes in one transaction; returns leer() + {"ids": {...}}."""
    m = _mufa(con, mufa_id)
    if not proyectos.puede_editar(con, actor, m["proyecto_id"]):
        raise SinPermiso("No tiene permiso para editar este proyecto")
    proyecto_id, mid = m["proyecto_id"], m["id"]
    cambios = cambios if isinstance(cambios, dict) else {}
    lista = lambda k: [c for c in (cambios.get(k) or []) if isinstance(c, dict)]
    ids: dict[str, int] = {}
    reglas_bandejas = bandejas.reglas()
    with con.transaction():
        con.execute("SELECT 1 FROM redes.elementos WHERE id = %s FOR UPDATE", (mid,))
        cables_aqui = {f["id"] for f in con.execute(
            "SELECT id FROM redes.cables WHERE borrado_en IS NULL AND (origen_id = %(m)s OR destino_id = %(m)s)", {"m": mid}).fetchall()}
        # 1) positions of the cables in this mufa's canvas (optimistic lock: the version read with leer())
        for p in lista("posiciones"):
            cid = int(p.get("cable_id") or 0)
            if cid not in cables_aqui:
                continue
            x, y = _numero(p.get("x"), "Cable", "x"), _numero(p.get("y"), "Cable", "y")
            espejo = bool(p.get("espejo"))                                            # the connection points of the cable on the other side of its box
            fila = con.execute("SELECT version FROM redes.mufa_cables WHERE mufa_id = %s AND cable_id = %s FOR UPDATE", (mid, cid)).fetchone()
            if fila is None:
                con.execute("INSERT INTO redes.mufa_cables (mufa_id, cable_id, x, y, espejo) VALUES (%s, %s, %s, %s, %s)", (mid, cid, x, y, espejo))
                continue
            if p.get("version") is None or int(p["version"]) != fila["version"]:
                nombre = con.execute("SELECT nombre FROM redes.cables WHERE id = %s", (cid,)).fetchone()["nombre"]
                raise ConflictoVersion(f"Otro usuario movió el cable {nombre} en esta mufa mientras usted editaba. Recargue la mufa.")
            con.execute("UPDATE redes.mufa_cables SET x = %s, y = %s, espejo = %s, version = version + 1 WHERE mufa_id = %s AND cable_id = %s",
                        (x, y, espejo, mid, cid))
        # 2) splitters and connectors (create / edit / delete with their connections)
        for tabla, entidad in (("splitters", "splitter"), ("conectores", "conector")):
            for d in lista(tabla):
                quien = f"{'Splitter' if tabla == 'splitters' else 'Conector'} {_texto_corto(d.get('nombre'), 60) or d.get('id')}"
                if d.get("eliminar"):
                    if _es_nuevo(d.get("id")):
                        continue
                    actual = _propio(con, tabla, int(d["id"]), mid, quien)
                    columna = "splitter_id" if tabla == "splitters" else "conector_id"
                    quitar_conexiones(con, f"a_puerto_id IN (SELECT id FROM redes.puertos WHERE {columna} = %s) OR "
                                           f"b_puerto_id IN (SELECT id FROM redes.puertos WHERE {columna} = %s)",
                                      (actual["id"], actual["id"]), actor["id"], proyecto_id, f"{entidad} eliminado")
                    if tabla == "splitters":
                        bandejas.liberar_splitter(con, actual["id"], reglas_bandejas)
                    ahora = con.execute("SELECT now() AS n").fetchone()["n"]
                    _actualizar(con, tabla, actual["id"], d, {"borrado_en": ahora}, actor, quien)
                    repositorio.registrar(con, actor["id"], entidad, actual["id"], "eliminar", {"nombre": [actual["nombre"], None]},
                                          proyecto_id=proyecto_id)
                    continue
                nombre = _texto_corto(d.get("nombre"), 120)
                if not nombre:
                    raise DatosInvalidos({quien: "falta el nombre"})
                valores: dict[str, Any] = {"nombre": nombre, "x": _numero(d.get("x", 0), quien, "x"), "y": _numero(d.get("y", 0), quien, "y")}
                if tabla == "splitters":
                    try:
                        salidas = int(d.get("salidas") or 0)
                    except (TypeError, ValueError):
                        salidas = 0
                    if salidas not in SALIDAS:
                        raise DatosInvalidos({quien: "salidas: 2, 4, 8, 16 o 32"})
                    relacion = _texto_corto(d.get("relacion"), 5)
                    if relacion:
                        partes = relacion.split("/")
                        if salidas != 2 or len(partes) != 2 or not all(x.isdigit() for x in partes) or sum(map(int, partes)) != 100:
                            raise DatosInvalidos({quien: "la relación desbalanceada es solo para 1x2 y debe sumar 100 (70/30)"})
                    valores.update(salidas=salidas, relacion=relacion, conector=_texto_corto(d.get("conector"), 20))
                    if "clase" in d or _es_nuevo(d.get("id")):              # a save that does not mention it (a move, an old screen) keeps the one it had
                        clase = str(d.get("clase") or "").strip().lower() or None
                        if clase not in CLASES_SPLITTER:
                            raise DatosInvalidos({quien: "la clase es primario, secundario o vacía (automática por el nombre)"})
                        valores["clase"] = clase
                else:
                    valores["tipo"] = _texto_corto(d.get("tipo"), 40)
                if _es_nuevo(d.get("id")):
                    origen = {"fuente": "usuario", "confianza": "verificada"} if tabla == "splitters" else {}   # a person drew it
                    fila = repositorio.insertar(con, tabla, {**valores, **origen, "proyecto_id": proyecto_id, "mufa_id": mid}, actor["id"])
                    ids[str(d["id"])] = fila["id"]
                    if tabla == "splitters":
                        _crear_puertos(con, splitter_id=fila["id"], salidas=valores["salidas"])
                    else:
                        _crear_puertos(con, conector_id=fila["id"], salidas=1)
                    repositorio.registrar(con, actor["id"], entidad, fila["id"], "crear",
                                          repositorio.diferencias(None, {k: v for k, v in valores.items() if k not in ("x", "y")}),
                                          proyecto_id=proyecto_id)
                else:
                    actual = _propio(con, tabla, int(d["id"]), mid, quien)
                    if tabla == "splitters" and valores["salidas"] < actual["salidas"]:
                        usadas = con.execute(
                            "SELECT p.numero FROM redes.puertos p JOIN redes.conexiones c ON c.borrado_en IS NULL "
                            "AND (c.a_puerto_id = p.id OR c.b_puerto_id = p.id) WHERE p.splitter_id = %s AND p.lado = 'salida' "
                            "AND p.numero > %s", (actual["id"], valores["salidas"])).fetchall()
                        if usadas:
                            raise DatosInvalidos({quien: "tiene conectadas las salidas " + ", ".join(str(u["numero"]) for u in usadas)
                                                         + ": quite esas conexiones antes de reducirlo"})
                    antes, despues = _actualizar(con, tabla, actual["id"], d, valores, actor, quien)
                    if tabla == "splitters":
                        _crear_puertos(con, splitter_id=actual["id"], salidas=valores["salidas"])
                    cambio = repositorio.diferencias({k: antes[k] for k in valores if k not in ("x", "y")},
                                                     {k: despues[k] for k in valores if k not in ("x", "y")})
                    if cambio:
                        repositorio.registrar(con, actor["id"], entidad, actual["id"], "editar", cambio, proyecto_id=proyecto_id)

        def real(ref: Any) -> int:
            if _es_nuevo(ref):
                if ref not in ids:
                    raise DatosInvalidos({"conexion": f"se refiere a un splitter o conector que no viene en el envío ({ref})"})
                return ids[ref]
            return int(ref)

        def extremo(e: Any, quien: str) -> tuple[int | None, int | None, str]:
            """(hilo_id, puerto_id, key) of an end, checked against this mufa."""
            e = e if isinstance(e, dict) else {}
            if e.get("hilo") is not None:
                h = con.execute("SELECT h.id, h.cable_id, h.numero, c.nombre FROM redes.hilos h JOIN redes.cables c ON c.id = h.cable_id "
                                "WHERE h.id = %s AND h.borrado_en IS NULL", (int(e["hilo"]),)).fetchone()
                if h is None or h["cable_id"] not in cables_aqui:
                    raise DatosInvalidos({quien: "un hilo no pertenece a un cable de esta mufa"})
                return h["id"], None, f"hilo:{h['id']}"
            columna, objeto = ("splitter_id", e.get("splitter")) if e.get("splitter") is not None else ("conector_id", e.get("conector"))
            if objeto is None:
                raise DatosInvalidos({quien: "extremo de conexión no válido"})
            oid = real(objeto)
            tabla = "splitters" if columna == "splitter_id" else "conectores"
            if con.execute(f"SELECT 1 FROM redes.{tabla} WHERE id = %s AND mufa_id = %s AND borrado_en IS NULL", (oid, mid)).fetchone() is None:
                raise DatosInvalidos({quien: "un splitter o conector no está en esta mufa"})
            lado = e.get("lado") if e.get("lado") in ("entrada", "salida") else None
            numero = int(e.get("numero") or 1)
            p = con.execute(f"SELECT id FROM redes.puertos WHERE {columna} = %s AND lado = %s AND numero = %s", (oid, lado, numero)).fetchone()
            if p is None:
                raise DatosInvalidos({quien: f"el puerto {lado or '?'} {numero} no existe"})
            return None, p["id"], f"{columna}:{oid}"

        # 3) connections: deletes first (they free their ends), then the new ones
        liberados: set[int] = set()
        for d in lista("conexiones"):
            if d.get("eliminar") and not _es_nuevo(d.get("id")):
                actual = _propio(con, "conexiones", int(d["id"]), mid, "Conexión")
                ahora = con.execute("SELECT now() AS n").fetchone()["n"]
                _actualizar(con, "conexiones", actual["id"], d, {"borrado_en": ahora}, actor, "Conexión")
                repositorio.registrar(con, actor["id"], "conexion", actual["id"], "eliminar", None, proyecto_id=proyecto_id)
                liberados.update(h for h in (actual["a_hilo_id"], actual["b_hilo_id"]) if h)
        for h in liberados:                                        # a fibre left with one end only is not a tap any more (unless it still feeds a client of this mufa)
            quedan = con.execute("SELECT id FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL AND (a_hilo_id = %s OR b_hilo_id = %s)", (mid, h, h)).fetchall()
            if len(quedan) == 1 and not _alimenta_cliente(con, mid, h):
                con.execute("UPDATE redes.conexiones SET sangria = false, version = version + 1, actualizado_en = now(), actualizado_por = %s WHERE id = %s AND sangria",
                            (actor["id"], quedan[0]["id"]))
        for d in lista("conexiones"):                              # the kind of an existing fusion (continuity, tap, in the tip, primary, secondary; empty: a plain splice)
            if d.get("eliminar") or _es_nuevo(d.get("id")) or "tipo" not in d:
                continue
            actual = _propio(con, "conexiones", int(d["id"]), mid, "Conexión")
            nuevo = _tipo_valido(d["tipo"], "Conexión")
            if nuevo == tipo_conexion(actual):
                continue
            if nuevo == "sangria" and not (actual["a_hilo_id"] or actual["b_hilo_id"]):
                raise DatosInvalidos({"Conexión": "la sangría es de un hilo: elija una conexión que tenga un hilo"})
            valores = {"sangria": nuevo == "sangria", "tipo": None if nuevo == "sangria" else nuevo}
            antes, despues = _actualizar(con, "conexiones", actual["id"], d, valores, actor, "Conexión")
            repositorio.registrar(con, actor["id"], "conexion", actual["id"], "editar",
                                  repositorio.diferencias({"tipo": tipo_conexion(antes)}, {"tipo": tipo_conexion(despues)}), proyecto_id=proyecto_id)
        for d in lista("conexiones"):                              # sangría: an existing fusion marked (or unmarked) as the tap of its fibre
            if d.get("eliminar") or _es_nuevo(d.get("id")) or "sangria" not in d or "tipo" in d:
                continue
            actual = _propio(con, "conexiones", int(d["id"]), mid, "Conexión")
            marca = bool(d["sangria"])
            if marca == bool(actual["sangria"]):
                continue
            if marca and not (actual["a_hilo_id"] or actual["b_hilo_id"]):
                raise DatosInvalidos({"Conexión": "la sangría es de un hilo: elija una conexión que tenga un hilo"})
            antes, despues = _actualizar(con, "conexiones", actual["id"], d, {"sangria": marca}, actor, "Conexión")
            repositorio.registrar(con, actor["id"], "conexion", actual["id"], "editar", repositorio.diferencias({"sangria": antes["sangria"]}, {"sangria": despues["sangria"]}),
                                  proyecto_id=proyecto_id)
        for d in lista("conexiones"):
            if d.get("eliminar") or not _es_nuevo(d.get("id")):
                continue
            quien = "Conexión"
            a_hilo, a_puerto, a_objeto = extremo(d.get("a"), quien)
            b_hilo, b_puerto, b_objeto = extremo(d.get("b"), quien)
            if a_objeto == b_objeto:
                raise DatosInvalidos({quien: "no se puede conectar un elemento consigo mismo"})
            if a_hilo and b_hilo:
                cables = con.execute("SELECT count(DISTINCT cable_id) AS n FROM redes.hilos WHERE id IN (%s, %s)", (a_hilo, b_hilo)).fetchone()["n"]
                if cables < 2:
                    raise DatosInvalidos({quien: "una fusión une hilos de cables distintos"})
            # a fibre that is already connected here takes one more end: it is a tap (sangría) and all its connections are marked
            tomados = [h for h in (a_hilo, b_hilo) if h and con.execute(
                "SELECT 1 FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL AND (a_hilo_id = %s OR b_hilo_id = %s)", (mid, h, h)).fetchone()]
            if a_hilo and b_hilo and con.execute("SELECT 1 FROM redes.conexiones WHERE mufa_id = %s AND borrado_en IS NULL AND "
                                                 "((a_hilo_id = %s AND b_hilo_id = %s) OR (a_hilo_id = %s AND b_hilo_id = %s))", (mid, a_hilo, b_hilo, b_hilo, a_hilo)).fetchone():
                raise DatosInvalidos({quien: "esos dos hilos ya están conectados entre sí"})
            for puerto in (a_puerto, b_puerto):
                if puerto and con.execute("SELECT 1 FROM redes.conexiones WHERE borrado_en IS NULL AND (a_puerto_id = %s OR b_puerto_id = %s)",
                                          (puerto, puerto)).fetchone():
                    raise DatosInvalidos({quien: "ese puerto ya está conectado: quite primero su conexión"})
            # a fusion whose fibre already feeds a client of this mufa is a tap (sangría) by itself
            tipo_nuevo = _tipo_valido(d.get("tipo"), quien)
            sangria = bool((a_hilo or b_hilo) and (d.get("sangria") or tipo_nuevo == "sangria" or tomados or (a_hilo and b_hilo and any(_alimenta_cliente(con, mid, h) for h in (a_hilo, b_hilo)))))
            if tomados:
                con.execute("UPDATE redes.conexiones SET sangria = true, version = version + 1, actualizado_en = now(), actualizado_por = %s "
                            "WHERE mufa_id = %s AND borrado_en IS NULL AND NOT sangria AND (a_hilo_id = ANY(%s) OR b_hilo_id = ANY(%s))",
                            (actor["id"], mid, tomados, tomados))
            fila = repositorio.insertar(con, "conexiones", {"proyecto_id": proyecto_id, "mufa_id": mid, "a_hilo_id": a_hilo,
                                                            "a_puerto_id": a_puerto, "b_hilo_id": b_hilo, "b_puerto_id": b_puerto,
                                                            "sangria": sangria, "tipo": None if (sangria or tipo_nuevo == "sangria") else tipo_nuevo,
                                                            "fuente": "usuario", "confianza": "verificada"}, actor["id"])
            ids[str(d["id"])] = fila["id"]
            repositorio.registrar(con, actor["id"], "conexion", fila["id"], "crear",
                                  {"a": [None, _texto_extremo(con, a_hilo, a_puerto)], "b": [None, _texto_extremo(con, b_hilo, b_puerto)]},
                                  proyecto_id=proyecto_id)
        # 4) fibre states
        for d in lista("hilos"):
            estado = d.get("estado")
            if estado not in ESTADOS:
                raise DatosInvalidos({"hilo": "estado no válido"})
            actual = repositorio.obtener(con, "hilos", int(d.get("id") or 0), bloquear=True)
            if actual["cable_id"] not in cables_aqui or actual["borrado_en"] is not None:
                raise DatosInvalidos({"hilo": "el hilo no es de un cable de esta mufa"})
            valores = {"estado": estado, "observacion": _texto_corto(d.get("observacion"), 300)}
            antes, despues = _actualizar(con, "hilos", actual["id"], d, valores, actor, f"Hilo {actual['numero']}")
            repositorio.registrar(con, actor["id"], "hilo", actual["id"], "editar",
                                  repositorio.diferencias({k: antes[k] for k in valores}, {k: despues[k] for k in valores}),
                                  proyecto_id=proyecto_id)
        # 4b) the client that is on a fibre by itself (not through a splitter): set, changed or taken off
        for d in lista("hilo_clientes"):
            actual_hilo = con.execute("SELECT h.id, h.numero, h.cable_id, h.borrado_en FROM redes.hilos h WHERE h.id = %s", (int(d.get("hilo_id") or 0),)).fetchone()
            if actual_hilo is None or actual_hilo["borrado_en"] is not None or actual_hilo["cable_id"] not in cables_aqui:
                raise DatosInvalidos({"hilo": "el hilo no es de un cable de esta mufa"})
            segmento = bool(d.get("segmento"))                                        # on the segment of the fibre, or at its end (each fibre can have one of each)
            quien = f"Hilo {actual_hilo['numero']}{' (segmento)' if segmento else ''}"
            previo = con.execute("SELECT * FROM redes.hilo_servicios WHERE hilo_id = %s AND segmento = %s AND borrado_en IS NULL FOR UPDATE", (actual_hilo["id"], segmento)).fetchone()
            if d.get("quitar"):
                if previo is not None:
                    ahora = con.execute("SELECT now() AS n").fetchone()["n"]
                    _actualizar(con, "hilo_servicios", previo["id"], {"version": d.get("version", previo["version"])}, {"borrado_en": ahora}, actor, quien)
                    repositorio.registrar(con, actor["id"], "hilo_servicio", previo["id"], "eliminar",
                                          {"cliente": [previo["codigo_cliente"] or previo["nombre"], None]}, proyecto_id=proyecto_id)
                continue
            valores = _valores_cliente(con, actor, d, quien, proyecto_id)
            codigo, nombre, servicio = valores["codigo_cliente"], valores["nombre"], valores["id_servicio"]
            if previo is None:
                fila = repositorio.insertar(con, "hilo_servicios", {**valores, "hilo_id": actual_hilo["id"], "segmento": segmento, "fuente": "usuario", "confianza": "verificada"}, actor["id"])
                repositorio.registrar(con, actor["id"], "hilo_servicio", fila["id"], "crear", {"cliente": [None, codigo or nombre or servicio], "hilo": [None, actual_hilo["numero"]]},
                                      proyecto_id=proyecto_id)
            else:
                antes, despues = _actualizar(con, "hilo_servicios", previo["id"], {"version": d.get("version", previo["version"])}, {**valores, "fuente": "usuario", "confianza": "verificada"}, actor, quien)
                cambio = repositorio.diferencias({k: antes[k] for k in valores}, {k: despues[k] for k in valores})
                if cambio:
                    repositorio.registrar(con, actor["id"], "hilo_servicio", previo["id"], "editar", cambio, proyecto_id=proyecto_id)
            if _alimenta_cliente(con, mid, actual_hilo["id"]):          # the fibre continues AND feeds a client here: its fusion is a tap
                con.execute("UPDATE redes.conexiones SET sangria = true, version = version + 1, actualizado_en = now(), actualizado_por = %s "
                            "WHERE mufa_id = %s AND borrado_en IS NULL AND NOT sangria AND a_hilo_id IS NOT NULL AND b_hilo_id IS NOT NULL "
                            "AND (a_hilo_id = %s OR b_hilo_id = %s)", (actor["id"], mid, actual_hilo["id"], actual_hilo["id"]))
        # 4c) the client that is on an output of a splitter: set, changed, moved or taken off (same rules as the client on a fibre)
        for d in lista("puerto_clientes"):
            oid = real(d.get("splitter"))
            numero = int(d.get("numero") or 0)
            sp = con.execute("SELECT id, nombre FROM redes.splitters WHERE id = %s AND mufa_id = %s AND borrado_en IS NULL", (oid, mid)).fetchone()
            puerto = con.execute("SELECT id FROM redes.puertos WHERE splitter_id = %s AND lado = 'salida' AND numero = %s", (oid, numero)).fetchone() if sp else None
            if puerto is None:
                raise DatosInvalidos({"Splitter": "la salida no existe en esta mufa"})
            quien = f"{sp['nombre']}, salida {numero}"
            previo = con.execute("SELECT * FROM redes.puerto_servicios WHERE puerto_id = %s AND borrado_en IS NULL FOR UPDATE", (puerto["id"],)).fetchone()
            if d.get("quitar"):
                if previo is not None:
                    ahora = con.execute("SELECT now() AS n").fetchone()["n"]
                    _actualizar(con, "puerto_servicios", previo["id"], {"version": d.get("version", previo["version"])}, {"borrado_en": ahora}, actor, quien)
                    repositorio.registrar(con, actor["id"], "puerto_servicio", previo["id"], "eliminar",
                                          {"cliente": [previo["codigo_cliente"] or previo["nombre"], None]}, proyecto_id=proyecto_id)
                continue
            valores = _valores_cliente(con, actor, d, quien, proyecto_id)
            if previo is None:
                fila = repositorio.insertar(con, "puerto_servicios", {**valores, "puerto_id": puerto["id"], "fuente": "usuario", "confianza": "verificada"}, actor["id"])
                repositorio.registrar(con, actor["id"], "puerto_servicio", fila["id"], "crear",
                                      {"cliente": [None, valores["codigo_cliente"] or valores["nombre"] or valores["id_servicio"]], "salida": [None, numero]}, proyecto_id=proyecto_id)
            else:
                antes, despues = _actualizar(con, "puerto_servicios", previo["id"], {"version": d.get("version", previo["version"])}, {**valores, "fuente": "usuario", "confianza": "verificada"}, actor, quien)
                cambio = repositorio.diferencias({k: antes[k] for k in valores}, {k: despues[k] for k in valores})
                if cambio:
                    repositorio.registrar(con, actor["id"], "puerto_servicio", previo["id"], "editar", cambio, proyecto_id=proyecto_id)
        # 4d) the clients of the mufa: how many fibres each one has and where its card is drawn
        for d in lista("clientes_mufa"):
            _guardar_cliente_mufa(con, actor, mid, d, proyecto_id)
        # 5) notes inside the canvas
        for d in lista("notas"):
            if d.get("eliminar"):
                if not _es_nuevo(d.get("id")):
                    actual = _propio(con, "notas", int(d["id"]), mid, "Nota")
                    ahora = con.execute("SELECT now() AS n").fetchone()["n"]
                    _actualizar(con, "notas", actual["id"], d, {"borrado_en": ahora}, actor, "Nota")
                    repositorio.registrar(con, actor["id"], "nota", actual["id"], "eliminar", None, proyecto_id=proyecto_id)
                continue
            html = texto.limpiar_html(d.get("html"))
            if not html:
                raise DatosInvalidos({"Nota": "la nota está vacía"})
            try:
                ancho = max(80, min(1200, int(d.get("ancho") or 220)))
            except (TypeError, ValueError):
                ancho = 220
            valores = {"html": html, "x": _numero(d.get("x", 0), "Nota", "x"), "y": _numero(d.get("y", 0), "Nota", "y"), "ancho": ancho,
                       "color_fondo": _color(d.get("color_fondo"), "Nota"), "color_texto": _color(d.get("color_texto"), "Nota")}
            if _es_nuevo(d.get("id")):
                fila = repositorio.insertar(con, "notas", {**valores, "proyecto_id": proyecto_id, "contexto": "mufa", "mufa_id": mid}, actor["id"])
                ids[str(d["id"])] = fila["id"]
                repositorio.registrar(con, actor["id"], "nota", fila["id"], "crear", {"html": [None, html[:300]]}, proyecto_id=proyecto_id)
            else:
                actual = _propio(con, "notas", int(d["id"]), mid, "Nota")
                _actualizar(con, "notas", actual["id"], d, valores, actor, "Nota")
        # 6) a migrated mufa that a person changes is "editada": a re-import never overwrites it
        if any(lista(k) for k in ("splitters", "conectores", "conexiones", "hilos", "hilo_clientes", "puerto_clientes", "clientes_mufa", "notas")):
            con.execute("UPDATE redes.elementos SET estado_migracion = 'editada' WHERE id = %s AND estado_migracion IN ('automatica', 'en_revision')",
                        (mid,))
        # 7) a mufa with a model: new splitters get a tray and new splices a position (estimated)
        if con.execute("SELECT 1 FROM redes.mufa_modelos WHERE mufa_id = %s AND borrado_en IS NULL", (mid,)).fetchone():
            bandejas.ubicar_splitters(con, mid, reglas_bandejas)
            bandejas.ubicar_empalmes(con, mid, reglas_bandejas)
    return {**leer(con, actor, mufa_id=mid), "ids": ids}


# --------------------------------------------------------------------------- hilos de los cables (desde red.py)

def sincronizar_hilos(con: Any, cable_id: int, hilos: int | None, usuario_id: int) -> None:
    """The cable has fibres 1..hilos: missing ones are created, extra ones are removed (logical
    delete) unless they are connected somewhere. Unknown count (None, migrated cables): untouched."""
    if hilos is None:
        return
    actuales = {f["numero"]: f["id"] for f in con.execute(
        "SELECT id, numero FROM redes.hilos WHERE cable_id = %s AND borrado_en IS NULL", (cable_id,)).fetchall()}
    sobran = [i for n, i in actuales.items() if n > hilos]
    if sobran:
        usados = con.execute("SELECT DISTINCT h.numero FROM redes.hilos h JOIN redes.conexiones c ON c.borrado_en IS NULL "
                             "AND (c.a_hilo_id = h.id OR c.b_hilo_id = h.id) WHERE h.id = ANY(%s) ORDER BY h.numero", (sobran,)).fetchall()
        if usados:
            raise DatosInvalidos({"cable": "no se puede reducir la cantidad de hilos: están conectados los hilos "
                                           + ", ".join(str(u["numero"]) for u in usados[:10])})
        con.execute("UPDATE redes.hilos SET borrado_en = now(), version = version + 1, actualizado_por = %s WHERE id = ANY(%s)",
                    (usuario_id, sobran))
    faltan = [n for n in range(1, hilos + 1) if n not in actuales]
    if faltan:
        con.execute("INSERT INTO redes.hilos (cable_id, numero, creado_por) SELECT %s, g, %s FROM unnest(%s::int[]) AS g",
                    (cable_id, usuario_id, faltan))
