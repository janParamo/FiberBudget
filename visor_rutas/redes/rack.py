"""El rack de un nodo: dónde está cada ODF y cada OLT, de qué modelo es y cómo se conectan sus puertos, también de varios en varios.

Base de la pantalla del rack (como un Packet Tracer sencillo): un catálogo de modelos de ODF y OLT y de tipos de cable, un rack por nodo (por omisión uno vacío de 42 U), los equipos puestos en
sus U y las conexiones. Reutiliza los ODF, las OLT y los enlaces de `nodo.py` (nada se pierde: lo que ya existía queda «sin colocar» hasta que se ponga en el rack).

  catalogo            los modelos de ODF / OLT y los tipos de cable
  leer                los racks del nodo con sus equipos, lo que está sin colocar y las conexiones (crea el rack vacío la primera vez si quien mira puede editar)
  guardar_rack        crea, renombra, cambia las U o elimina un rack (no se achica por debajo de lo que tiene puesto)
  colocar_equipo      pone un equipo en una U: nuevo desde un modelo (arrastrado del catálogo) o uno que ya existe (se mueve); no se sale del rack ni pisa a otro
  quitar_equipo       lo saca del rack (queda «sin colocar», con sus conexiones)
  colocar_todo        acomoda de abajo hacia arriba todos los que están sin colocar
  ajustar_equipo      cambia el alto en U de un ODF / OLT y cómo se acomodan sus puertos (columnas × filas, o automática)
  marcar_enlace       marca una conexión «en falla» (parpadeo rojo en el rack) o que funciona (parpadeo verde)
  conectar_rango      une varios puertos / hilos de un lado con otros tantos del otro indicando los números («1-12», «1,3,5-8»), como en continuidad
  desconectar_rango   quita esas conexiones
  caras_odf           las dos caras de cada puerto de ODF: `frente` (patch cord a la OLT) y `trasera` (empalme con un hilo del cable, con su tubo y colores TIA-598)
  quitar_cara         quita solo una cara de un puerto de ODF (el patch cord o el empalme), sin tocar la otra
  empalmar_1a1        empalma automáticamente el puerto N del ODF con el hilo N del cable (TIA-598: puerto 13 = tubo naranja, hilo azul)
"""
import re
from typing import Any

from visor_rutas.redes import nodo as nodo_
from visor_rutas.redes import proyectos, repositorio
from visor_rutas.redes.db import DatosInvalidos, NoEncontrado

MAX_LISTA = 576
UNIDADES_POR_OMISION = 42
TIPOS = {"odf": ("nodo_odfs", "ODF"), "olt": ("nodo_olts", "OLT")}
TIA_598 = ["azul", "naranja", "verde", "marrón", "gris", "blanco", "rojo", "negro", "amarillo", "violeta", "rosa", "aqua"]   # the colour code of tubes and fibres, in order, repeated every 12
HILOS_POR_TUBO = 12


def tubo_de(numero: int) -> dict[str, Any]:
    """The tube and the colours of fibre `numero` (1-based) of a cable: fibre 13 = tube 2 (orange), fibre 1 of it (blue)."""
    i = int(numero) - 1
    tubo, pos = i // HILOS_POR_TUBO, i % HILOS_POR_TUBO
    return {"tubo": tubo + 1, "tubo_color": TIA_598[tubo % 12], "hilo_en_tubo": pos + 1, "hilo_color": TIA_598[pos]}


# --------------------------------------------------------------------------- los números de un rango: «1-12», «1,3,5-8», «12-9»
def rango(texto: Any, quien: str = "rango", maximo: int = MAX_LISTA) -> list[int]:
    """The numbers of an expression like «1-12», «1,3,5-8», «1 a 12» or «12-9» (a descending range keeps its order), in the order written, without repeats. DatosInvalidos if it is empty or wrong."""
    crudo = str(texto if texto is not None else "").strip()
    if not crudo:
        raise DatosInvalidos({quien: "escriba los números (por ejemplo 1-12 o 1,3,5-8)"})
    numeros: list[int] = []
    crudo = re.sub(r"(\d)\s*(?:a|al|hasta)\s*(\d)", r"\1-\2", crudo, flags=re.I)                          # «1 a 12» = «1-12»
    for trozo in re.split(r"[,;\s]+", crudo):
        trozo = trozo.strip()
        if not trozo:
            continue
        m = re.fullmatch(r"(\d{1,4})\s*(?:-|–|—|a|al|hasta)\s*(\d{1,4})", trozo, re.I)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            numeros.extend(range(a, b + 1) if a <= b else range(a, b - 1, -1))
        elif re.fullmatch(r"\d{1,4}", trozo):
            numeros.append(int(trozo))
        else:
            raise DatosInvalidos({quien: f"«{trozo}» no es un número ni un rango (use 1-12 o 1,3,5-8)"})
        if len(numeros) > maximo:
            raise DatosInvalidos({quien: f"son demasiados números (máximo {maximo})"})
    if any(n < 1 for n in numeros):
        raise DatosInvalidos({quien: "los números empiezan en 1"})
    repetidos = sorted({n for n in numeros if numeros.count(n) > 1})
    if repetidos:
        raise DatosInvalidos({quien: f"el {repetidos[0]} está repetido"})
    return numeros


# --------------------------------------------------------------------------- catálogo
def catalogo(con: Any, actor: dict[str, Any]) -> dict[str, Any]:
    """The models of ODF and OLT that can be put in a rack and the types of cable that join them."""
    modelos = [dict(f) for f in con.execute("SELECT id, tipo, nombre, puertos, alto_u, columnas, filas, es_base FROM redes.equipo_modelos WHERE borrado_en IS NULL ORDER BY tipo, alto_u, puertos, id").fetchall()]
    cables = [dict(f) for f in con.execute("SELECT id, clave, nombre, conector_a, conector_b, hilos, color, es_base FROM redes.tipos_cable WHERE borrado_en IS NULL ORDER BY id").fetchall()]
    return {"modelos": modelos, "tipos_cable": cables}


def _modelo(con: Any, modelo_id: Any, tipo: str) -> dict[str, Any]:
    m = con.execute("SELECT * FROM redes.equipo_modelos WHERE id = %s AND borrado_en IS NULL", (int(modelo_id or 0),)).fetchone()
    if m is None:
        raise NoEncontrado("Ese modelo ya no existe")
    if m["tipo"] != tipo:
        raise DatosInvalidos({"modelo": f"«{m['nombre']}» no es un {TIPOS[tipo][1]}"})
    return dict(m)


def _cable(con: Any, tipo_cable_id: Any) -> dict[str, Any] | None:
    if tipo_cable_id in (None, "", 0):
        return None
    c = con.execute("SELECT id, nombre FROM redes.tipos_cable WHERE id = %s AND borrado_en IS NULL", (int(tipo_cable_id),)).fetchone()
    if c is None:
        raise NoEncontrado("Ese tipo de cable ya no existe")
    return dict(c)


# --------------------------------------------------------------------------- racks
def _racks(con: Any, nodo_id: int) -> list[dict[str, Any]]:
    return [dict(f) for f in con.execute("SELECT id, nombre, unidades, version FROM redes.nodo_racks WHERE nodo_id = %s AND borrado_en IS NULL ORDER BY id", (nodo_id,)).fetchall()]


def _equipos(con: Any, nodo_id: int) -> list[dict[str, Any]]:
    filas = []
    for tipo, (tabla, _etiqueta) in TIPOS.items():
        columna = "odf_id" if tipo == "odf" else "olt_id"
        disposicion = "e.columnas, e.filas, e.disp_manual"
        for f in con.execute(
                f"SELECT e.id, e.nombre, e.puertos, e.version, e.modelo_id, m.nombre AS modelo, e.rack_id, e.rack_u, e.alto_u, {disposicion}, "
                f"(SELECT count(*) FROM redes.nodo_enlaces x WHERE x.{columna} = e.id AND x.borrado_en IS NULL) AS ocupados "
                f"FROM redes.{tabla} e LEFT JOIN redes.equipo_modelos m ON m.id = e.modelo_id WHERE e.nodo_id = %s AND e.borrado_en IS NULL ORDER BY e.rack_id, e.rack_u, lower(e.nombre), e.id", (nodo_id,)).fetchall():
            filas.append({**dict(f), "tipo": tipo, "libres": f["puertos"] - f["ocupados"]})
    return filas


# --------------------------------------------------------------------------- los cables del nodo (no son equipo: van en el ducto del lado derecho del rack)




def leer(con: Any, actor: dict[str, Any], *, nodo_id: int) -> dict[str, Any]:
    """{racks: [{id, nombre, unidades, equipos: [...], libres_u}], sin_colocar: [...], catalogo, enlaces, cables}: all that the rack screen draws. Whoever can edit finds an empty rack of 42 U
    the first time (so there is always one to drag the equipment into)."""
    n = nodo_._nodo(con, actor, nodo_id)
    racks = _racks(con, n["id"])
    if not racks and proyectos.puede_editar(con, actor, n["proyecto_id"]):
        with con.transaction():
            fila = repositorio.insertar(con, "nodo_racks", {"nodo_id": n["id"], "nombre": "Rack 1", "unidades": UNIDADES_POR_OMISION}, actor["id"])
            repositorio.registrar(con, actor["id"], "nodo_rack", fila["id"], "crear", {"nombre": [None, "Rack 1"], "unidades": [None, UNIDADES_POR_OMISION]}, proyecto_id=n["proyecto_id"])
        racks = _racks(con, n["id"])
    equipos = _equipos(con, n["id"])
    for r in racks:
        r["equipos"] = [e for e in equipos if e["rack_id"] == r["id"]]
        ocupadas = {u for e in r["equipos"] for u in range(e["rack_u"], e["rack_u"] + e["alto_u"])}
        r["libres_u"] = r["unidades"] - len(ocupadas)
    base = nodo_.leer(con, actor, nodo_id=n["id"])
    for c in base["cables"]:
        for f in c["fibras"]:
            f.update(tubo_de(f["numero"]))
    return {"nodo": base["nodo"], "racks": racks, "sin_colocar": [e for e in equipos if e["rack_id"] is None], "enlaces": base["enlaces"], "cables": base["cables"],
            "caras_odf": caras_odf(base["enlaces"], base["cables"], equipos), **catalogo(con, actor)}            # «cables»: those of the node (to the mufas); «tipos_cable»: the catalogue


def guardar_rack(con: Any, actor: dict[str, Any], *, nodo_id: int, rack_id: Any = None, nombre: Any = None, unidades: Any = None, eliminar: bool = False) -> dict[str, Any]:
    """Creates a rack (name and units), renames it, changes its units (never below the highest U in use) or deletes it (its equipment goes back to «sin colocar»)."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    with con.transaction():
        if rack_id in (None, "", 0):
            if eliminar:
                raise DatosInvalidos({"rack": "no hay nada que eliminar"})
            hay = len(_racks(con, n["id"]))
            limpio = nodo_._nombre(nombre, "rack", f"Rack {hay + 1}")
            if con.execute("SELECT 1 FROM redes.nodo_racks WHERE nodo_id = %s AND borrado_en IS NULL AND lower(nombre) = lower(%s)", (n["id"], limpio)).fetchone():
                raise DatosInvalidos({"rack": f"ya hay un rack llamado «{limpio}» en este nodo"})
            u = _unidades(unidades if unidades not in (None, "") else UNIDADES_POR_OMISION)
            fila = repositorio.insertar(con, "nodo_racks", {"nodo_id": n["id"], "nombre": limpio, "unidades": u}, actor["id"])
            repositorio.registrar(con, actor["id"], "nodo_rack", fila["id"], "crear", {"nombre": [None, limpio], "unidades": [None, u]}, proyecto_id=n["proyecto_id"])
            return leer(con, actor, nodo_id=n["id"])
        actual = con.execute("SELECT * FROM redes.nodo_racks WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(rack_id), n["id"])).fetchone()
        if actual is None:
            raise NoEncontrado("El rack ya no existe en este nodo")
        if eliminar:
            for tabla, _e in TIPOS.values():
                con.execute(f"UPDATE redes.{tabla} SET rack_id = NULL, rack_u = NULL, actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE rack_id = %s", (actor["id"], actual["id"]))
            con.execute("UPDATE redes.nodo_racks SET borrado_en = now(), actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (actor["id"], actual["id"]))
            repositorio.registrar(con, actor["id"], "nodo_rack", actual["id"], "eliminar", {"nombre": [actual["nombre"], None]}, proyecto_id=n["proyecto_id"])
            return leer(con, actor, nodo_id=n["id"])
        valores: dict[str, Any] = {}
        if nombre not in (None, ""):
            limpio = nodo_._nombre(nombre, "rack", actual["nombre"])
            if limpio.lower() != actual["nombre"].lower() and con.execute("SELECT 1 FROM redes.nodo_racks WHERE nodo_id = %s AND borrado_en IS NULL AND lower(nombre) = lower(%s) AND id <> %s",
                                                                          (n["id"], limpio, actual["id"])).fetchone():
                raise DatosInvalidos({"rack": f"ya hay un rack llamado «{limpio}» en este nodo"})
            valores["nombre"] = limpio
        if unidades not in (None, ""):
            nuevas = _unidades(unidades)
            tope = max((e["rack_u"] + e["alto_u"] - 1 for e in _equipos(con, n["id"]) if e["rack_id"] == actual["id"]), default=0)
            if nuevas < tope:
                raise DatosInvalidos({"rack": f"hay equipos hasta la U{tope}: el rack no puede tener menos de {tope} U"})
            valores["unidades"] = nuevas
        if valores:
            antes, despues = repositorio.actualizar(con, "nodo_racks", actual["id"], actual["version"], valores, actor["id"])
            repositorio.registrar(con, actor["id"], "nodo_rack", actual["id"], "editar", repositorio.diferencias({k: antes[k] for k in valores}, {k: despues[k] for k in valores}), proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


def _unidades(valor: Any) -> int:
    try:
        u = int(valor)
    except (TypeError, ValueError):
        raise DatosInvalidos({"rack": "las unidades son un número"}) from None
    if not 1 <= u <= 60:
        raise DatosInvalidos({"rack": "un rack tiene de 1 a 60 U"})
    return u


# --------------------------------------------------------------------------- equipos en el rack
def _verificar_lugar(con: Any, n: dict[str, Any], rack: dict[str, Any], u: int, alto: int, excepto: tuple[str, int] | None = None) -> None:
    """The equipment (`excepto` = ("odf" | "olt", id) of the one that is being moved) fits in the rack (U `u` is its lowest unit) and does not step on another one."""
    if u < 1 or u + alto - 1 > rack["unidades"]:
        raise DatosInvalidos({"rack": f"no cabe: {rack['nombre']} tiene {rack['unidades']} U y el equipo ocupa de la U{u} a la U{u + alto - 1}"})
    equipos = _equipos(con, n["id"])
    for e in equipos:
        if e["rack_id"] != rack["id"] or (excepto and (e["tipo"], e["id"]) == excepto):
            continue
        if u <= e["rack_u"] + e["alto_u"] - 1 and e["rack_u"] <= u + alto - 1:
            raise DatosInvalidos({"rack": f"la U{max(u, e['rack_u'])} ya la ocupa «{e['nombre']}» (U{e['rack_u']}" + (f"-U{e['rack_u'] + e['alto_u'] - 1}" if e["alto_u"] > 1 else "") + ")"})


def _rack_de(con: Any, n: dict[str, Any], rack_id: Any) -> dict[str, Any]:
    r = con.execute("SELECT id, nombre, unidades FROM redes.nodo_racks WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL", (int(rack_id or 0), n["id"])).fetchone()
    if r is None:
        raise NoEncontrado("El rack ya no existe en este nodo")
    return dict(r)


def colocar_equipo(con: Any, actor: dict[str, Any], *, nodo_id: int, rack_id: int, u: Any, tipo: str, modelo_id: Any = None, equipo_id: Any = None, nombre: Any = None) -> dict[str, Any]:
    """Puts an equipment in the U `u` (its lowest unit) of the rack. Without `equipo_id` a NEW ODF / OLT is made from the model (`modelo_id`: what is dragged from the catalogue); with it
    an existing one is moved (or put in the rack for the first time). It never leaves the rack and never steps on another equipment."""
    if tipo not in TIPOS:
        raise DatosInvalidos({"equipo": "el equipo es un ODF o una OLT"})
    tabla, etiqueta = TIPOS[tipo]
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    try:
        u = int(u)
    except (TypeError, ValueError):
        raise DatosInvalidos({"rack": "la U es un número"}) from None
    with con.transaction():
        rack = _rack_de(con, n, rack_id)
        if equipo_id in (None, "", 0):
            modelo = _modelo(con, modelo_id, tipo)
            _verificar_lugar(con, n, rack, u, modelo["alto_u"])
            hay = con.execute(f"SELECT count(*) AS n FROM redes.{tabla} WHERE nodo_id = %s AND borrado_en IS NULL", (n["id"],)).fetchone()["n"]
            limpio = nodo_._nombre(nombre, etiqueta, f"{etiqueta} {hay + 1}")
            while con.execute(f"SELECT 1 FROM redes.{tabla} WHERE nodo_id = %s AND borrado_en IS NULL AND lower(nombre) = lower(%s)", (n["id"], limpio)).fetchone():
                if nombre not in (None, ""):
                    raise DatosInvalidos({etiqueta: f"ya hay un {etiqueta} llamado «{limpio}» en este nodo"})
                hay += 1
                limpio = f"{etiqueta} {hay + 1}"
            valores: dict[str, Any] = {"nodo_id": n["id"], "nombre": limpio, "puertos": modelo["puertos"], "modelo_id": modelo["id"], "rack_id": rack["id"], "rack_u": u, "alto_u": modelo["alto_u"]}
            if tipo == "odf" and modelo["columnas"]:
                valores.update(columnas=modelo["columnas"], filas=modelo["filas"])
            fila = repositorio.insertar(con, tabla, valores, actor["id"])
            repositorio.registrar(con, actor["id"], tabla[:-1], fila["id"], "crear", {"nombre": [None, limpio], "puertos": [None, modelo["puertos"]], "rack": [None, f"{rack['nombre']} U{u}"]}, proyecto_id=n["proyecto_id"])
        else:
            actual = con.execute(f"SELECT * FROM redes.{tabla} WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(equipo_id), n["id"])).fetchone()
            if actual is None:
                raise NoEncontrado(f"El {etiqueta} ya no existe en este nodo")
            alto = actual["alto_u"]
            if modelo_id not in (None, ""):                                                    # the equipment takes the size of the model it is given
                modelo = _modelo(con, modelo_id, tipo)
                alto = modelo["alto_u"]
            _verificar_lugar(con, n, rack, u, alto, excepto=(tipo, actual["id"]))
            antes, despues = repositorio.actualizar(con, tabla, actual["id"], actual["version"], {"rack_id": rack["id"], "rack_u": u, "alto_u": alto,
                                                                                                  **({"modelo_id": modelo["id"]} if modelo_id not in (None, "") else {})}, actor["id"])
            repositorio.registrar(con, actor["id"], tabla[:-1], actual["id"], "editar", {"rack": [f"{antes['rack_id']} U{antes['rack_u']}" if antes["rack_id"] else None, f"{rack['nombre']} U{u}"]}, proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


def quitar_equipo(con: Any, actor: dict[str, Any], *, nodo_id: int, tipo: str, equipo_id: int) -> dict[str, Any]:
    """Takes an equipment out of the rack: it stays in the node «sin colocar», with its ports and its connections."""
    if tipo not in TIPOS:
        raise DatosInvalidos({"equipo": "el equipo es un ODF o una OLT"})
    tabla, etiqueta = TIPOS[tipo]
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    with con.transaction():
        actual = con.execute(f"SELECT * FROM redes.{tabla} WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(equipo_id or 0), n["id"])).fetchone()
        if actual is None:
            raise NoEncontrado(f"El {etiqueta} ya no existe en este nodo")
        if actual["rack_id"] is not None:
            con.execute(f"UPDATE redes.{tabla} SET rack_id = NULL, rack_u = NULL, actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (actor["id"], actual["id"]))
            repositorio.registrar(con, actor["id"], tabla[:-1], actual["id"], "editar", {"rack": ["en el rack", None]}, proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


def colocar_todo(con: Any, actor: dict[str, Any], *, nodo_id: int, rack_id: Any = None) -> dict[str, Any]:
    """Puts every equipment that is «sin colocar» in the rack, from the bottom up in the free U that fit (the ODFs first, then the OLTs). The ones that do not fit stay out and are reported."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    sin_cupo: list[str] = []
    with con.transaction():
        racks = _racks(con, n["id"])
        if not racks:
            leer(con, actor, nodo_id=n["id"])
            racks = _racks(con, n["id"])
        rack = _rack_de(con, n, rack_id) if rack_id not in (None, "", 0) else racks[0]
        equipos = _equipos(con, n["id"])
        ocupadas = {u for e in equipos if e["rack_id"] == rack["id"] for u in range(e["rack_u"], e["rack_u"] + e["alto_u"])}
        for e in [x for x in equipos if x["rack_id"] is None]:
            u = next((c for c in range(1, rack["unidades"] - e["alto_u"] + 2) if not any(k in ocupadas for k in range(c, c + e["alto_u"]))), None)
            if u is None:
                sin_cupo.append(e["nombre"])
                continue
            tabla = TIPOS[e["tipo"]][0]
            con.execute(f"UPDATE redes.{tabla} SET rack_id = %s, rack_u = %s, actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (rack["id"], u, actor["id"], e["id"]))
            ocupadas.update(range(u, u + e["alto_u"]))
    r = leer(con, actor, nodo_id=n["id"])
    r["sin_cupo"] = sin_cupo
    return r


def ajustar_equipo(con: Any, actor: dict[str, Any], *, nodo_id: int, tipo: str, equipo_id: int, alto_u: Any = None, columnas: Any = None, filas: Any = None, automatica: bool = False) -> dict[str, Any]:
    """Makes an ODF / OLT taller or shorter (`alto_u`: 1 to 12 U; in the rack it must fit where it is) and/or sets how its ports are laid out: `columnas` × `filas` (they must cover the ports
    and leave no empty row; with only one of them the other is worked out) or `automatica` (the rack lays them out by itself)."""
    if tipo not in TIPOS:
        raise DatosInvalidos({"equipo": "el equipo es un ODF o una OLT"})
    tabla, etiqueta = TIPOS[tipo]
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    with con.transaction():
        actual = con.execute(f"SELECT * FROM redes.{tabla} WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(equipo_id or 0), n["id"])).fetchone()
        if actual is None:
            raise NoEncontrado(f"El {etiqueta} ya no existe en este nodo")
        valores: dict[str, Any] = {}
        cambio: dict[str, Any] = {}
        if alto_u not in (None, ""):
            try:
                alto = int(alto_u)
            except (TypeError, ValueError):
                raise DatosInvalidos({"alto": "el alto son las U que ocupa: un número"}) from None
            if not 1 <= alto <= 12:
                raise DatosInvalidos({"alto": "un equipo ocupa de 1 a 12 U"})
            if alto != actual["alto_u"]:
                if actual["rack_id"] is not None:
                    _verificar_lugar(con, n, _rack_de(con, n, actual["rack_id"]), actual["rack_u"], alto, excepto=(tipo, actual["id"]))
                valores["alto_u"] = alto
                cambio["alto"] = [f"{actual['alto_u']} U", f"{alto} U"]
        if automatica:                                                                                   # the rule: an ODF has 12 columns (fewer if it has fewer ports); an OLT goes back to its model
            if tipo == "odf":
                c = min(actual["puertos"], nodo_.COLUMNAS_POR_OMISION)
                valores.update(columnas=c, filas=-(-actual["puertos"] // c), disp_manual=False)
            else:
                valores.update(columnas=None, filas=None, disp_manual=False)
            cambio["puertos"] = ["a mano", "por omisión"]
        elif columnas not in (None, "", 0, "0") or filas not in (None, "", 0, "0"):
            d = nodo_._disposicion(columnas, filas, actual["puertos"])
            if not nodo_._disposicion_cubre(d["columnas"], d["filas"], actual["puertos"]):
                c, f = d["columnas"], d["filas"]
                raise DatosInvalidos({etiqueta: f"{c} × {f} " + (f"son {c * f} lugares: no alcanzan para los {actual['puertos']} puertos" if c * f < actual["puertos"]
                                                                  else f"deja una fila vacía: con {c} columnas los {actual['puertos']} puertos caben en {-(-actual['puertos'] // c)} filas")})
            valores.update(columnas=d["columnas"], filas=d["filas"], disp_manual=True)
            cambio["puertos"] = [None, f"{d['columnas']} × {d['filas']}"]
        if valores:
            repositorio.actualizar(con, tabla, actual["id"], actual["version"], valores, actor["id"])
            repositorio.registrar(con, actor["id"], tabla[:-1], actual["id"], "editar", cambio, proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


def marcar_enlace(con: Any, actor: dict[str, Any], *, nodo_id: int, enlace_id: int, en_falla: Any = True) -> dict[str, Any]:
    """Marks a connection of the node as «en falla» (red blinking in the rack) or as working (green blinking, when it reaches from the OLT to a fibre of a cable)."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    marca = en_falla in (True, 1, "1", "true", "True", "si", "sí")
    with con.transaction():
        fila = con.execute("SELECT * FROM redes.nodo_enlaces WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(enlace_id or 0), n["id"])).fetchone()
        if fila is None:
            raise NoEncontrado("La conexión ya no existe")
        if bool(fila["en_falla"]) != marca:
            repositorio.actualizar(con, "nodo_enlaces", fila["id"], fila["version"], {"en_falla": marca}, actor["id"])
            repositorio.registrar(con, actor["id"], "nodo_enlace", fila["id"], "editar", {"estado": ["en falla" if fila["en_falla"] else "funciona", "en falla" if marca else "funciona"]}, proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


# --------------------------------------------------------------------------- conectar y desconectar de varios en varios
LADOS = ("olt", "odf", "hilos")


def _puntas(con: Any, n: dict[str, Any], lado: Any, quien: str) -> list[tuple[str, int, int, str]]:
    """The ends an expression names: [(kind, id, number, text)]: «olt» / «odf» ports of an equipment of the node, or «hilos» (fibres of a cable of the node)."""
    if not isinstance(lado, dict) or lado.get("tipo") not in LADOS:
        raise DatosInvalidos({quien: "indique qué se conecta: una OLT, un ODF o un cable"})
    tipo = lado["tipo"]
    if tipo == "hilos":
        cable = con.execute("SELECT id, nombre, hilos FROM redes.cables WHERE id = %s AND borrado_en IS NULL AND (origen_id = %s OR destino_id = %s)", (int(lado.get("cable_id") or 0), n["id"], n["id"])).fetchone()
        if cable is None:
            raise DatosInvalidos({quien: "el cable no es de este nodo"})
        numeros = rango(lado.get("hilos"), f"{quien} hilos")
        fibras = {f["numero"]: f["id"] for f in con.execute("SELECT id, numero FROM redes.hilos WHERE cable_id = %s AND borrado_en IS NULL", (cable["id"],)).fetchall()}
        faltan = [x for x in numeros if x not in fibras]
        if faltan:
            raise DatosInvalidos({f"{quien} hilos": f"{cable['nombre']} no tiene el hilo {faltan[0]}" + (f" (tiene {cable['hilos']})" if cable["hilos"] else "")})
        return [("hilo", fibras[x], x, f"{cable['nombre']} hilo {x}") for x in numeros]
    tabla, etiqueta = TIPOS[tipo]
    eq = con.execute(f"SELECT id, nombre, puertos FROM redes.{tabla} WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL", (int(lado.get("id") or 0), n["id"])).fetchone()
    if eq is None:
        raise NoEncontrado(f"El {etiqueta} ya no existe en este nodo")
    numeros = rango(lado.get("puertos"), f"{quien} puertos")
    fuera = [x for x in numeros if x > eq["puertos"]]
    if fuera:
        raise DatosInvalidos({f"{quien} puertos": f"{eq['nombre']} tiene {eq['puertos']} puertos: no existe el {fuera[0]}"})
    return [(tipo, eq["id"], x, f"{eq['nombre']} puerto {x}") for x in numeros]


def _fila_de(con: Any, punta: tuple[str, int, int, str]) -> dict[str, Any] | None:
    tipo, id_, numero, _t = punta
    if tipo == "olt":
        q, p = "olt_id = %s AND olt_puerto = %s", (id_, numero)
    elif tipo == "odf":
        q, p = "odf_id = %s AND odf_puerto = %s", (id_, numero)
    else:
        q, p = "hilo_id = %s", (id_,)
    return con.execute(f"SELECT * FROM redes.nodo_enlaces WHERE {q} AND borrado_en IS NULL FOR UPDATE", p).fetchone()


def _describir(con: Any, fila: dict[str, Any]) -> str:
    partes = []
    if fila["olt_id"]:
        partes.append(f"{con.execute('SELECT nombre FROM redes.nodo_olts WHERE id = %s', (fila['olt_id'],)).fetchone()['nombre']} puerto {fila['olt_puerto']}")
    if fila["odf_id"]:
        partes.append(f"{con.execute('SELECT nombre FROM redes.nodo_odfs WHERE id = %s', (fila['odf_id'],)).fetchone()['nombre']} puerto {fila['odf_puerto']}")
    if fila["hilo_id"]:
        h = con.execute("SELECT h.numero, c.nombre FROM redes.hilos h JOIN redes.cables c ON c.id = h.cable_id WHERE h.id = %s", (fila["hilo_id"],)).fetchone()
        partes.append(f"{h['nombre']} hilo {h['numero']}")
    return " ↔ ".join(partes)


def _campos(punta: tuple[str, int, int, str]) -> dict[str, Any]:
    tipo, id_, numero, _t = punta
    return {"olt_id": id_, "olt_puerto": numero} if tipo == "olt" else {"odf_id": id_, "odf_puerto": numero} if tipo == "odf" else {"hilo_id": id_}


def _plan_par(con: Any, a: tuple, b: tuple) -> tuple[str, dict[str, Any] | None, str | None]:
    """What joining the end `a` with the end `b` means: («insertar», None), («actualizar», row), («igual», row) or («conflicto», message). A link is one row that can join an OLT port, an ODF
    port and a fibre: an end that already has a row is completed with the other end if that place of the row is free."""
    ra, rb = _fila_de(con, a), _fila_de(con, b)
    if ra is None and rb is None:
        return "insertar", None, None
    if ra is not None and rb is not None:
        if ra["id"] == rb["id"]:
            return "igual", ra, None
        return "conflicto", None, f"{a[3]} ya está conectado ({_describir(con, ra)}) y {b[3]} también ({_describir(con, rb)})"
    fila, otra = (ra, b) if ra is not None else (rb, a)
    clave = {"olt": "olt_id", "odf": "odf_id", "hilo": "hilo_id"}[otra[0]]
    if fila[clave] is not None:
        return "conflicto", None, f"{(a if ra is not None else b)[3]} ya está conectado: {_describir(con, fila)}"
    return "actualizar", fila, None


def conectar_rango(con: Any, actor: dict[str, Any], *, nodo_id: int, a: Any, b: Any, tipo_cable_id: Any = None) -> dict[str, Any]:
    """Joins several ports / fibres of one side with as many of the other one, in the order written: `a` and `b` are {tipo: "olt"|"odf", id, puertos: "1-12"} or {tipo: "hilos", cable_id,
    hilos: "1-12"}; two different kinds (OLT↔ODF, OLT↔fibres, ODF↔fibres). «1-12» with «5-16» joins 1-5, 2-6… `tipo_cable_id`: the cable used. All or nothing: if any end is already taken
    by another link nothing is changed and every conflict is listed. A link can complete one that already exists (an ODF port that already goes to an OLT also gets its fibre)."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    cable = _cable(con, tipo_cable_id)
    with con.transaction():
        pa, pb = _puntas(con, n, a, "primer lado"), _puntas(con, n, b, "segundo lado")
        if pa[0][0] == pb[0][0]:
            raise DatosInvalidos({"conexión": "una conexión une dos cosas distintas (OLT con ODF, OLT con hilos u ODF con hilos)"})
        if len(pa) != len(pb):
            raise DatosInvalidos({"conexión": f"indicó {len(pa)} de un lado y {len(pb)} del otro: tienen que ser los mismos"})
        planes = [(x, y, *_plan_par(con, x, y)) for x, y in zip(pa, pb)]
        conflictos = [p[4] for p in planes if p[4]]
        if conflictos:
            raise DatosInvalidos({"conexión": f"{len(conflictos)} no se pueden conectar: " + "; ".join(conflictos[:5]) + ("…" if len(conflictos) > 5 else "")})
        columna_cable = "tipo_cable_hilo_id" if "hilo" in (pa[0][0], pb[0][0]) else "tipo_cable_id"
        creados = actualizados = iguales = 0
        for x, y, accion, fila, _m in planes:
            if accion == "insertar":
                nueva = repositorio.insertar(con, "nodo_enlaces", {"nodo_id": n["id"], **_campos(x), **_campos(y), **({columna_cable: cable["id"]} if cable else {})}, actor["id"])
                repositorio.registrar(con, actor["id"], "nodo_enlace", nueva["id"], "crear", {"conexión": [None, f"{x[3]} ↔ {y[3]}"]}, proyecto_id=n["proyecto_id"])
                creados += 1
            elif accion == "actualizar" or (accion == "igual" and cable):
                cambios = {**(_campos(y) if _fila_de_tiene(fila, x) else _campos(x)), **({columna_cable: cable["id"]} if cable else {})}
                antes, despues = repositorio.actualizar(con, "nodo_enlaces", fila["id"], fila["version"], {k: v for k, v in cambios.items() if k in repositorio.COLUMNAS["nodo_enlaces"]}, actor["id"])
                repositorio.registrar(con, actor["id"], "nodo_enlace", fila["id"], "editar", {"conexión": [_describir(con, antes), _describir(con, despues)]}, proyecto_id=n["proyecto_id"])
                actualizados += 1 if accion == "actualizar" else 0
                iguales += 1 if accion == "igual" else 0
            else:
                iguales += 1
    r = leer(con, actor, nodo_id=n["id"])
    r["resumen"] = {"creados": creados, "actualizados": actualizados, "iguales": iguales, "pares": len(planes)}
    return r


def _fila_de_tiene(fila: dict[str, Any], punta: tuple) -> bool:
    """True if the row already holds that end (so what is missing is the other one)."""
    tipo, id_, numero, _t = punta
    return (fila["olt_id"], fila["olt_puerto"]) == (id_, numero) if tipo == "olt" else (fila["odf_id"], fila["odf_puerto"]) == (id_, numero) if tipo == "odf" else fila["hilo_id"] == id_


def desconectar_rango(con: Any, actor: dict[str, Any], *, nodo_id: int, lado: Any) -> dict[str, Any]:
    """Takes away the links of several ports / fibres of one side (`lado`: {tipo, id, puertos} or {tipo: "hilos", cable_id, hilos}): the whole link of each one goes (as «quitar» does in the node)."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    quitados = 0
    with con.transaction():
        for punta in _puntas(con, n, lado, "lado"):
            fila = _fila_de(con, punta)
            if fila is None:
                continue
            con.execute("UPDATE redes.nodo_enlaces SET borrado_en = now(), actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (actor["id"], fila["id"]))
            repositorio.registrar(con, actor["id"], "nodo_enlace", fila["id"], "eliminar", {"conexión": [_describir(con, fila), None]}, proyecto_id=n["proyecto_id"])
            quitados += 1
    r = leer(con, actor, nodo_id=n["id"])
    r["resumen"] = {"quitados": quitados}
    return r


# --------------------------------------------------------------------------- las dos caras de un puerto de ODF
def caras_odf(enlaces: list[dict[str, Any]], cables: list[dict[str, Any]], equipos: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """{odf_id: [{numero, frente, trasera}]} for every port of every ODF. `frente`: {tipo: "patchcord", destino: {equipo: olt_id, nombre, puerto}} when the port goes to an OLT port, else None;
    `trasera`: {tipo: "empalme", cable, cable_id, tubo, hilo, ...} when it is spliced to a fibre of a cable, else None. Both live in the same row of `nodo_enlaces`, one per face: a face is
    taken by at most one connection (the unique indexes of the table) and a fibre goes to one port only."""
    olts = {e["id"]: e["nombre"] for e in equipos if e["tipo"] == "olt"}
    fibras = {(c["id"], f["numero"]): (c, f) for c in cables for f in c["fibras"]}
    por_puerto = {(x["odf_id"], x["odf_puerto"]): x for x in enlaces if x["odf_id"]}
    salida = {}
    for o in (e for e in equipos if e["tipo"] == "odf"):
        puertos = []
        for numero in range(1, o["puertos"] + 1):
            x = por_puerto.get((o["id"], numero))
            frente = trasera = None
            if x and x["olt_id"]:
                frente = {"tipo": "patchcord", "enlace_id": x["id"], "destino": {"equipo": x["olt_id"], "nombre": olts.get(x["olt_id"], ""), "puerto": x["olt_puerto"]}}
            if x and x["hilo_id"] and (x["cable_id"], x["hilo_numero"]) in fibras:
                c, f = fibras[(x["cable_id"], x["hilo_numero"])]
                trasera = {"tipo": "empalme", "enlace_id": x["id"], "cable": c["nombre"], "cable_id": c["id"], "hilo_numero": f["numero"], "tubo": f["tubo"], "tubo_color": f["tubo_color"],
                           "hilo": f["hilo_en_tubo"], "hilo_color": f["hilo_color"], "destino": c["otro"]["nombre"]}
            puertos.append({"numero": numero, "frente": frente, "trasera": trasera})
        salida[str(o["id"])] = puertos
    return salida


def quitar_cara(con: Any, actor: dict[str, Any], *, nodo_id: int, odf_id: int, puerto: int, cara: str) -> dict[str, Any]:
    """Takes away one face of an ODF port: «frente» (the patch cord to the OLT) or «trasera» (the splice to the fibre). The other face stays; a link left with nothing else is deleted."""
    if cara not in ("frente", "trasera"):
        raise DatosInvalidos({"cara": "la cara es «frente» o «trasera»"})
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    with con.transaction():
        fila = con.execute("SELECT * FROM redes.nodo_enlaces WHERE odf_id = %s AND odf_puerto = %s AND nodo_id = %s AND borrado_en IS NULL FOR UPDATE", (int(odf_id or 0), int(puerto or 0), n["id"])).fetchone()
        if fila is None:
            raise NoEncontrado("Ese puerto no tiene conexiones")
        quedan = fila["hilo_id"] if cara == "frente" else fila["olt_id"]
        tenia = fila["olt_id"] if cara == "frente" else fila["hilo_id"]
        if tenia is None:
            raise NoEncontrado(f"Ese puerto no tiene {'patch cord' if cara == 'frente' else 'empalme'}")
        antes = _describir(con, fila)
        if quedan is None:
            con.execute("UPDATE redes.nodo_enlaces SET borrado_en = now(), actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (actor["id"], fila["id"]))
            repositorio.registrar(con, actor["id"], "nodo_enlace", fila["id"], "eliminar", {"conexión": [antes, None]}, proyecto_id=n["proyecto_id"])
        else:
            con.execute("UPDATE redes.nodo_enlaces SET " + ("olt_id = NULL, olt_puerto = NULL" if cara == "frente" else "hilo_id = NULL") + ", actualizado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = %s", (actor["id"], fila["id"]))
            repositorio.registrar(con, actor["id"], "nodo_enlace", fila["id"], "editar", {"conexión": [antes, _describir(con, con.execute("SELECT * FROM redes.nodo_enlaces WHERE id = %s", (fila["id"],)).fetchone())]}, proyecto_id=n["proyecto_id"])
    return leer(con, actor, nodo_id=n["id"])


def empalmar_1a1(con: Any, actor: dict[str, Any], *, nodo_id: int, odf_id: int, cable_id: int, tipo_cable_id: Any = None) -> dict[str, Any]:
    """Splices port N of the ODF with fibre N of the cable (as many as both have): with a 48-fibre cable port 1 = blue tube / blue fibre, port 13 = orange tube / blue fibre… All or nothing:
    if a port or a fibre already has another splice nothing changes and the conflicts are listed (a splice that is already that very one is left as it is)."""
    n = nodo_._nodo(con, actor, nodo_id, editar=True)
    odf = con.execute("SELECT id, puertos FROM redes.nodo_odfs WHERE id = %s AND nodo_id = %s AND borrado_en IS NULL", (int(odf_id or 0), n["id"])).fetchone()
    if odf is None:
        raise NoEncontrado("El ODF ya no existe en este nodo")
    cable = con.execute("SELECT id, hilos FROM redes.cables WHERE id = %s AND borrado_en IS NULL AND (origen_id = %s OR destino_id = %s)", (int(cable_id or 0), n["id"], n["id"])).fetchone()
    if cable is None:
        raise DatosInvalidos({"cable": "el cable no es de este nodo"})
    cuantos = min(odf["puertos"], con.execute("SELECT count(*) AS c FROM redes.hilos WHERE cable_id = %s AND borrado_en IS NULL", (cable["id"],)).fetchone()["c"])
    if cuantos < 1:
        raise DatosInvalidos({"cable": "el cable no tiene hilos"})
    tc = tipo_cable_id
    if tc is None:
        f = con.execute("SELECT id FROM redes.tipos_cable WHERE clave = 'multihilo' AND borrado_en IS NULL").fetchone()
        tc = f["id"] if f else None
    r = conectar_rango(con, actor, nodo_id=n["id"], a={"tipo": "odf", "id": odf["id"], "puertos": f"1-{cuantos}"}, b={"tipo": "hilos", "cable_id": cable["id"], "hilos": f"1-{cuantos}"}, tipo_cable_id=tc)
    r["resumen"]["empalmes"] = cuantos
    return r
