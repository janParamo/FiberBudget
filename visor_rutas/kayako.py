"""Lectura de los tickets de Kayako desde su base de datos (MySQL, la réplica que se actualiza en milisegundos). SOLO LECTURA.

Nunca escribe en Kayako: la conexión se abre en modo «solo lectura» (`SET SESSION TRANSACTION READ ONLY`), el único SQL que corre es un SELECT y el
usuario de la base debería tener solo permiso de SELECT. Los datos de la conexión van en el .env (KAYAKO_DB_HOST, KAYAKO_DB_PORT, KAYAKO_DB_NAME,
KAYAKO_DB_USER, KAYAKO_DB_PASSWORD), nunca en el código. Los filtros (departamento, tipo, estados, campo del ejecutivo) están en business_rules.yaml, sección `kayako`.

La consulta es la que ya usa n8n: el ticket, su primer y último comentario, el ejecutivo de cuenta (campo personalizado) y la última actividad.
De cada ticket se sacan, del texto del comentario, los datos del cliente («Código de cliente: …», «Persona de contacto: …», «Teléfono: …») con el mismo
lector que las coordenadas masivas (comentario_ticket) y las coordenadas que traiga escritas.
"""
import html
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Callable

log = logging.getLogger(__name__)

POR_DEFECTO = {"departamento_like": "%Fibra%Optica%", "tipo_like": "%", "estados": ["Abierto"], "campo_ejecutivo_id": 64, "dias_atras": 30,
               # the «Tickets» view of the viewer (`estados` stays the one of planning): every folder opens on the status `estado_por_defecto` (the person picks another one, or all, in the
               # «Estado» column), and none shows a ticket whose last activity is more than `plazo_max_dias` days old, whatever its status (0 = no limit); searching by number ignores it
               "estado_por_defecto": "Abierto", "plazo_max_dias": 20,
               # the panel of indicators (the numbers of the Grafana dashboard «Fibra Óptica - Presupuestos»), over the budget department: which statuses count as «atendido» (closed) and as
               # «pendiente», the status of planning, and how many days back the SLA, the MTTR and the statuses chart look
               "indicadores": {"atendidos_estados": ["Cerrado"], "pendientes_estados": ["Abierto"], "planificacion_estado": "Planificación", "ventana_dias": 30},
               "campos_personalizados": ["Código de Cliente", "Sucursal", "Ejecutivo de Cuenta", "Tipo de Cliente", "Servicio Asociado", "Medio", "Coordenadas"],
               # the other folders of the «Tickets» view: the tickets of a department (no date, no type) in the wanted statuses (`estados`) or, without that list,
               # in every status except the ones in `excluir_estados`
               "carpetas": {"incidencias_masivas": {"titulo": "Incidencias masivas", "departamento": "Incidencias Masivas", "excluir_estados": ["Cerrado"]},
                            "instalaciones": {"titulo": "Instalaciones", "departamento": "Instalaciones",
                                              "estados": ["Abierto", "Agendado", "Planificación", "En Progreso", "En Espera del Cliente"]},
                            # a folder with `tipo` reads only that ticket type of its department (and the viewer can reach nothing else of that department)
                            "cortes_fibra": {"titulo": "Cortes de fibra", "departamento": "Comunicaciones", "tipo": "Fibra Óptica - Corte de Fibra",
                                             "excluir_estados": ["Cerrado"]}},
               # the folders whose not closed tickets confirm the cuts of the live outages from Zabbix (visor_rutas/redes/zabbix.py)
               "confirman_cortes": ["cortes_fibra", "incidencias_masivas"]}
_RE_ETIQUETA = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def configuracion() -> dict[str, Any]:
    """The `kayako` section of business_rules.yaml over the defaults."""
    try:
        from pathlib import Path

        import yaml
        from config import get_settings
        datos = (yaml.safe_load(Path(get_settings().rules_path).read_text(encoding="utf-8")) or {}).get("kayako") or {}
    except Exception:                                                # noqa: BLE001 - the defaults are the query of n8n
        datos = {}
    return {**POR_DEFECTO, **{k: v for k, v in datos.items() if k in POR_DEFECTO}}


def _entorno() -> dict[str, str]:
    import config  # noqa: F401  (loads the .env)
    return {"host": os.getenv("KAYAKO_DB_HOST", "").strip(), "puerto": os.getenv("KAYAKO_DB_PORT", "3306").strip() or "3306", "base": os.getenv("KAYAKO_DB_NAME", "kayako_fusion").strip() or "kayako_fusion",
            "usuario": os.getenv("KAYAKO_DB_USER", "").strip(), "clave": os.getenv("KAYAKO_DB_PASSWORD", "")}


def configurada() -> bool:
    e = _entorno()
    return bool(e["host"] and e["usuario"] and e["clave"])


def conectar() -> Any:
    """A read-only connection to the Kayako database (dictionary rows). The caller closes it."""
    import pymysql
    e = _entorno()
    if not (e["host"] and e["usuario"] and e["clave"]):
        raise RuntimeError("Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD)")
    con = pymysql.connect(host=e["host"], port=int(e["puerto"]), user=e["usuario"], password=e["clave"], database=e["base"], charset="utf8mb4",
                          connect_timeout=8, read_timeout=30, cursorclass=pymysql.cursors.DictCursor, autocommit=True)
    with con.cursor() as cur:
        cur.execute("SET SESSION TRANSACTION READ ONLY")
    return con


_ULTIMA = "GREATEST(IFNULL(T.dateline, 0), IFNULL(T.lastactivity, 0), IFNULL(TP.editeddateline, 0), IFNULL(TL.dateline, 0), IFNULL(TL.editeddateline, 0))"


def _desde(base: str) -> str:
    """The SELECT list and the joins shared by every query of tickets (the query of n8n plus what Kayako's own list shows: priority, organization, last replier, replies, owner and
    due time; the dates stay as Unix numbers and are converted here). The first placeholder is the custom field of the account executive."""
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    return f"""
SELECT T.ticketid AS id, T.ticketmaskid AS ticket, T.subject AS asunto, T.fullname AS cliente, CFO.optionvalue AS ejecutivo,
       T.departmenttitle AS departamento, T.tickettypetitle AS tipo, T.ticketstatustitle AS estado, T.ownerstaffname AS owner, T.dateline AS creado,
       TP.contents AS primer_comentario, TP.ishtml AS primer_html,
       CASE WHEN TL.ticketpostid <> TP.ticketpostid THEN TL.contents ELSE NULL END AS ultimo_comentario,
       CASE WHEN TL.ticketpostid <> TP.ticketpostid THEN TL.ishtml ELSE NULL END AS ultimo_html,
       {_ULTIMA} AS ultima_actividad, T.prioritytitle AS prioridad, ORG.organizationname AS organizacion, T.lastreplier AS ultimo_respondedor,
       T.totalreplies AS respuestas, T.duetime AS vence
FROM {base}.swtickets AS T
  LEFT JOIN {base}.swusers AS U ON U.userid = T.userid
  LEFT JOIN {base}.swuserorganizations AS ORG ON ORG.userorganizationid = U.userorganizationid
  LEFT JOIN {base}.swticketposts AS TP ON TP.ticketpostid = T.firstpostid
  LEFT JOIN {base}.swticketposts AS TL ON TL.ticketpostid = T.lastpostid
  LEFT JOIN {base}.swcustomfieldvalues AS CFV ON CFV.typeid = T.ticketid AND CFV.customfieldid = %s
  LEFT JOIN {base}.swcustomfieldoptions AS CFO ON CFO.customfieldoptionid = CFV.fieldvalue
"""


def consulta(base: str, estados: int, con_tipo: bool = True, excluir: bool = False) -> str:
    """The SELECT of the tickets of a department. `estados`: how many status placeholders; `con_tipo`: filter by the ticket type (with «%» every type is wanted);
    `excluir`: the statuses are the ones left OUT (NOT IN) instead of the only ones wanted."""
    return _desde(base) + f"""WHERE T.departmenttitle LIKE %s{" AND T.tickettypetitle LIKE %s" if con_tipo else ""} AND T.ticketstatustitle {"NOT IN" if excluir else "IN"} ({", ".join(["%s"] * estados)}) AND {_ULTIMA} >= %s
ORDER BY {_ULTIMA} DESC
LIMIT %s"""


def _clausula_departamentos(alias: str = "T") -> tuple[str, list[str]]:
    """The only tickets of Kayako the viewer can look up, read the history of or take the attachments from: the budget department (LIKE pattern), the departments of the
    other folders, and for a folder with a `tipo` only that ticket type of its department. Nothing else of Kayako is reachable through the viewer."""
    carpetas = list(carpetas_de_tickets().values())
    exactos = [str(c["departamento"]) for c in carpetas if not c.get("tipo")]
    con_tipo = [(str(c["departamento"]), str(c["tipo"])) for c in carpetas if c.get("tipo")]
    texto = f"({alias}.departmenttitle LIKE %s" + (f" OR {alias}.departmenttitle IN ({', '.join(['%s'] * len(exactos))})" if exactos else "")
    texto += "".join(f" OR ({alias}.departmenttitle = %s AND {alias}.tickettypetitle = %s)" for _ in con_tipo)
    return texto + ")", [str(configuracion()["departamento_like"]), *exactos, *[x for par in con_tipo for x in par]]


def consulta_busqueda(base: str, clausula: str) -> str:
    """The SELECT to find a ticket by its number: the mask written on the ticket («ABC-123-45678», or part of it) or the internal id; any status, any date, but only in the
    departments of the viewer's folders (`clausula`, from _clausula_departamentos)."""
    return _desde(base) + f"""WHERE (T.ticketmaskid LIKE %s OR T.ticketid = %s) AND {clausula}
ORDER BY {_ULTIMA} DESC
LIMIT %s"""


def consulta_personalizados(base: str, tickets: int, titulos: int) -> str:
    """The additional fields of the tickets («Código de Cliente», «Sucursal», «Servicio Asociado»…): the typed text, or the text of the option chosen in a list."""
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    return f"""
SELECT V.typeid AS ticketid, F.title AS titulo, COALESCE(O.optionvalue, V.fieldvalue) AS valor
FROM {base}.swcustomfieldvalues AS V
  JOIN {base}.swcustomfields AS F ON F.customfieldid = V.customfieldid
  LEFT JOIN {base}.swcustomfieldoptions AS O ON O.customfieldid = V.customfieldid AND O.customfieldoptionid = V.fieldvalue
WHERE V.typeid IN ({", ".join(["%s"] * tickets)}) AND F.title IN ({", ".join(["%s"] * titulos)})"""


def tickets(desde_unix: int, limite: int = 500, abrir: Callable[[], Any] = conectar, *, departamento_like: str | None = None, estados: list[str] | None = None,
            excluir: bool = False, tipo: str | None = None) -> list[dict[str, Any]]:
    """The tickets of the filters (business_rules.yaml, `kayako`) with activity since `desde_unix`, newest activity first. Read only.
    `departamento_like`, `estados` and `excluir` replace the configured department and statuses (the other folders of the «Tickets» view, which have no type filter);
    with `excluir` the statuses are the ones left out.
    Each one also carries `personalizados` ({title: value} of its additional fields); if that second query fails the tickets still come, without them."""
    cfg = configuracion()
    if estados is None:
        estados = [str(e) for e in cfg["estados"]] or ["Abierto"]
    else:
        estados = [str(e) for e in estados] or ["Cerrado"]
    departamento = departamento_like if departamento_like is not None else cfg["departamento_like"]
    con = abrir()
    try:
        with con.cursor() as cur:
            # the type filter is the budget folder's, or the one of a folder with `tipo` (only that ticket type of its department)
            con_tipo = bool(tipo) or (departamento_like is None and str(cfg["tipo_like"] or "%").strip() not in ("", "%"))
            cur.execute(consulta(_entorno()["base"], len(estados), con_tipo, excluir),
                        (int(cfg["campo_ejecutivo_id"]), departamento, *([tipo or cfg["tipo_like"]] if con_tipo else []), *estados, int(desde_unix), max(1, min(int(limite), 5000))))
            filas = list(cur.fetchall())
            _con_personalizados(cur, filas, cfg)
            return filas
    finally:
        con.close()


def _con_personalizados(cur: Any, filas: list[dict[str, Any]], cfg: dict[str, Any]) -> None:
    """Puts `personalizados` ({title: value} of the additional fields) in each ticket; if that second query fails the tickets still come, without them."""
    titulos = [str(t) for t in cfg["campos_personalizados"] or []]
    por_ticket: dict[Any, dict[str, str]] = {}
    if filas and titulos:
        try:
            cur.execute(consulta_personalizados(_entorno()["base"], len(filas), len(titulos)), (*[f["id"] for f in filas], *titulos))
            for v in cur.fetchall():
                if v["valor"] not in (None, ""):
                    por_ticket.setdefault(v["ticketid"], {}).setdefault(str(v["titulo"]), str(v["valor"]).strip())
        except Exception as exc:                          # noqa: BLE001 - the names of those tables are not ours: the tickets are still useful without them
            log.warning("Kayako: the additional fields could not be read (%s: %s)", type(exc).__name__, str(exc)[:120])
    for f in filas:
        f["personalizados"] = por_ticket.get(f["id"], {})


_RE_NUMERO = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def buscar_por_numero(texto: Any, limite: int = 20, abrir: Callable[[], Any] = conectar) -> list[dict[str, Any]]:
    """The tickets whose number («ABC-123-45678», or a part of it) or internal id is `texto`, in ANY status (a closed one too) but only of the departments of the viewer's folders, parsed like the others.
    ValueError («Escriba el número del ticket») if `texto` is empty or has strange characters. Reads only."""
    limpio = str(texto or "").strip().lstrip("#").strip()
    if not _RE_NUMERO.match(limpio):
        raise ValueError("Escriba el número del ticket (letras, números y guiones)")
    cfg = configuracion()
    con = abrir()
    try:
        with con.cursor() as cur:
            clausula, parametros = _clausula_departamentos("T")
            cur.execute(consulta_busqueda(_entorno()["base"], clausula), (int(cfg["campo_ejecutivo_id"]), f"%{limpio}%", int(limpio) if limpio.isdigit() else -1, *parametros,
                                                                         max(1, min(int(limite), 100))))
            filas = list(cur.fetchall())
            _con_personalizados(cur, filas, cfg)
    finally:
        con.close()
    return [datos_del_ticket(f) for f in filas]


def dentro_del_plazo(ticket: dict[str, Any], ahora: float | None = None) -> bool:
    """False for a ticket whose last activity is more than `plazo_max_dias` days old (business_rules.yaml, `kayako`; 0 = no limit), whatever its status. A ticket with no date stays."""
    desde = desde_plazo(ahora)
    actividad = ticket.get("ultima_actividad")
    if not desde or not actividad:
        return True
    try:
        return datetime.fromisoformat(str(actividad)).timestamp() >= desde
    except ValueError:
        return True


def a_texto(contenido: Any, es_html: Any) -> str:
    """The text of a comment: HTML turned into lines (breaks and paragraphs become new lines), entities decoded, blank lines squeezed."""
    texto = str(contenido or "")
    if es_html or re.search(r"<\s*(br|p|div|li|table|tr)\b", texto, re.I):
        texto = re.sub(r"<\s*br\s*/?\s*>|</\s*(p|div|li|tr|h\d)\s*>", "\n", texto, flags=re.I)
        texto = re.sub(r"<[^>]+>", "", texto)
    texto = html.unescape(texto).replace("\xa0", " ").replace("\r", "")
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linea.rstrip() for linea in texto.split("\n"))).strip()


def _fecha(unix: Any) -> str | None:
    try:
        return datetime.fromtimestamp(int(unix)).isoformat(timespec="seconds") if unix else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def velocidad_en_mbps(texto: Any) -> str:
    """«25mbps» -> «25 Mbps»; «1G» -> «1000 Mbps»; «Transmisión de datos Departamental 25 Mbps» -> «25 Mbps»; empty when there is no speed in the text."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([kmg])\s*(?:b|bps|bit|bits)?\b", str(texto or ""), re.I)
    if not m:
        return ""
    n = float(m.group(1).replace(",", ".")) * {"k": 0.001, "m": 1, "g": 1000}[m.group(2).lower()]
    return f"{n:g} Mbps"


def sugerencia_presupuesto(t: dict[str, Any]) -> dict[str, Any]:
    """What the form of «Nuevo presupuesto» can be filled with from a ticket (already parsed by datos_del_ticket): ticket, client, code, executive, contact, phone,
    coordinate, speed, medium and the service as the ticket says it (the page matches it with its own list). Empty text = the ticket does not say."""
    c, p = t["campos_presupuesto"], t["personalizados"]
    nombre = c.get("client_name") or ("" if "@" in t["cliente"] else t["cliente"]) or t["asunto"]
    servicio = c.get("service") or p.get("Servicio Asociado", "")
    lugares = t["coordenadas"] or []
    if not lugares and p.get("Coordenadas"):                       # the additional field «Coordenadas», when the comment has none
        lugares = _coordenadas_de(p["Coordenadas"])
    return {"ticket_id": t["ticket"], "client_name": nombre, "client_code": c.get("client_code") or p.get("Código de Cliente", ""),
            "sales_exec": t["ejecutivo"] or p.get("Ejecutivo de Cuenta", "") or c.get("sales_exec", ""), "contact_name": c.get("contact_name", ""),
            "contact_phone": c.get("contact_phone", ""), "coordenadas": [f"{la:.6f}, {lo:.6f}" for la, lo in lugares], "servicio": servicio,
            "bandwidth": velocidad_en_mbps(c.get("bandwidth")) or velocidad_en_mbps(servicio), "medium": c.get("medium") or p.get("Medio", ""),
            "direccion": c.get("address", "") or p.get("Sucursal", ""), "correo": c.get("client_email", ""), "sucursal": p.get("Sucursal", ""), "tipo_cliente": p.get("Tipo de Cliente", "")}


def _coordenadas_de(texto: str) -> list[tuple[float, float]]:
    from visor_rutas import masivas
    try:
        return [(p["lat"], p["lon"]) for p in masivas.extraer("ticket.txt", str(texto).encode("utf-8"))["puntos"] if p["estado"] == masivas.OK]
    except ValueError:
        return []


def datos_del_ticket(fila: dict[str, Any]) -> dict[str, Any]:
    """A ticket of the query, ready for planning: its fields, the text of its comments, the client data written in them and the coordinates written in them."""
    from visor_rutas import comentario_ticket, masivas
    primero = a_texto(fila.get("primer_comentario"), fila.get("primer_html"))
    ultimo = a_texto(fila.get("ultimo_comentario"), fila.get("ultimo_html"))
    campos = {**comentario_ticket.extraer_campos(ultimo), **comentario_ticket.extraer_campos(primero)}      # the first comment (the request) wins over the last
    coordenadas: list[list[float]] = []
    for texto in (primero, ultimo):
        try:
            puntos = masivas.extraer("ticket.txt", texto.encode("utf-8"))["puntos"] if texto else []
        except ValueError:                                                                                 # no coordinate in that text
            puntos = []
        for p in puntos:
            if p["estado"] == masivas.OK and [p["lat"], p["lon"]] not in coordenadas:
                coordenadas.append([p["lat"], p["lon"]])
    vence = fila.get("vence")
    datos = {"prioridad": str(fila.get("prioridad") or ""), "organizacion": str(fila.get("organizacion") or ""), "ultimo_respondedor": str(fila.get("ultimo_respondedor") or ""),
             "respuestas": int(fila.get("respuestas") or 0), "vence": _fecha(vence), "vencido": bool(vence and int(vence) < time.time()), "kayako_id": fila.get("id"), "ticket": str(fila.get("ticket") or ""), "asunto": str(fila.get("asunto") or ""), "cliente": str(fila.get("cliente") or ""),
             "ejecutivo": str(fila.get("ejecutivo") or ""), "departamento": fila.get("departamento"), "tipo": fila.get("tipo"), "estado": fila.get("estado"),
             "owner": fila.get("owner"), "creado": _fecha(fila.get("creado")), "ultima_actividad": _fecha(fila.get("ultima_actividad")),
             "comentario": primero, "ultimo_comentario": ultimo, "campos": campos, "coordenadas": coordenadas, "personalizados": dict(fila.get("personalizados") or {}),
             "campos_presupuesto": {**comentario_ticket.extraer_campos(ultimo, True), **comentario_ticket.extraer_campos(primero, True)}}
    datos["sugerencia"] = sugerencia_presupuesto(datos)
    return datos


def vista_previa(dias: float | None = None, limite: int = 50, abrir: Callable[[], Any] = conectar, estados: list[str] | None = None) -> list[dict[str, Any]]:
    """The tickets that would reach planning (last `dias` days of activity), parsed. Reads only; creates nothing anywhere. `estados`: other statuses than the
    configured ones (the viewer's budget folder also wants the «En Progreso»)."""
    dias = float(dias if dias is not None else configuracion()["dias_atras"])
    extra = {"estados": estados} if estados else {}                 # only when given: planning keeps asking as always
    return [datos_del_ticket(f) for f in tickets(int(time.time() - dias * 86400), limite, abrir, **extra)]


def carpetas_de_tickets() -> dict[str, dict[str, Any]]:
    """The folders of the «Tickets» view besides the budget one: {key: {titulo, departamento, excluir_estados}} (business_rules.yaml, `kayako.carpetas`)."""
    return {str(k): dict(v) for k, v in (configuracion().get("carpetas") or {}).items() if isinstance(v, dict) and v.get("departamento")}


MAX_POR_ESTADO = 300                                                  # tickets of one chosen status (a closed one can have thousands): the newest activity first
TODOS = "*"                                                           # «every status» in the status filter


def _estados_de(estado: str) -> dict[str, Any]:
    """The `estados` / `excluir` arguments of `tickets` for a status the person chose: that one alone, or (TODOS) every status (NOT IN a name no status has)."""
    return {"estados": ["__ningun_estado__"], "excluir": True} if estado == TODOS else {"estados": [str(estado)]}


def desde_plazo(ahora: float | None = None) -> int:
    """The Unix time before which a ticket's last activity is too old for the viewer (`plazo_max_dias` days back); 0 when there is no limit."""
    try:
        dias = float(configuracion().get("plazo_max_dias") or 0)
    except (TypeError, ValueError):
        dias = 0
    return max(0, int((time.time() if ahora is None else ahora) - dias * 86400)) if dias > 0 else 0


def tickets_del_presupuesto(estado: str, limite: int = MAX_POR_ESTADO, abrir: Callable[[], Any] = conectar) -> list[dict[str, Any]]:
    """The tickets of the budget folder (its department and type) in ONE status the person chose (or all of them), with activity in the last `plazo_max_dias` days, newest activity first,
    parsed. Reads only."""
    return [datos_del_ticket(f) for f in tickets(desde_plazo(), min(limite, MAX_POR_ESTADO), abrir, **_estados_de(estado))]


_estados_cache: dict[str, Any] = {"hora": 0.0, "lista": []}


def estados_de_kayako(abrir: Callable[[], Any] = conectar, ahora: float | None = None) -> list[str]:
    """The statuses that exist in Kayako (to filter the folders by status), in the order Kayako shows them; kept 30 minutes. From its statuses table, or (if that has another shape)
    from the statuses the tickets have. Reads only."""
    ahora = time.time() if ahora is None else ahora
    if _estados_cache["lista"] and ahora - _estados_cache["hora"] < 1800:
        return list(_estados_cache["lista"])
    base = _base()
    con = abrir()
    try:
        with con.cursor() as cur:
            try:
                cur.execute(f"SELECT title FROM {base}.swticketstatus ORDER BY displayorder, title")
                lista = [str(f["title"]) for f in cur.fetchall() if f.get("title")]
            except Exception:                                          # noqa: BLE001 - another shape of that table: the statuses the tickets have
                cur.execute(f"SELECT DISTINCT ticketstatustitle AS title FROM {base}.swtickets ORDER BY 1")
                lista = [str(f["title"]) for f in cur.fetchall() if f.get("title")]
    finally:
        con.close()
    _estados_cache.update(hora=ahora, lista=lista)
    return list(lista)


def tickets_de_carpeta(clave: str, limite: int = 1000, abrir: Callable[[], Any] = conectar, estado: str | None = None) -> list[dict[str, Any]]:
    """The tickets of the department of a folder (any date, any type) in its wanted statuses (`estados`) or, without that list, in every status but its excluded ones
    (the closed), parsed like the budget ones. KeyError when the folder does not exist. Reads only."""
    carpeta = carpetas_de_tickets()[clave]
    tipo = str(carpeta["tipo"]) if carpeta.get("tipo") else None
    if estado:                                                          # one status chosen by the person (or all): closed ones included, but only the recent ones (`plazo_max_dias`)
        return [datos_del_ticket(f) for f in tickets(desde_plazo(), min(limite, MAX_POR_ESTADO), abrir, departamento_like=str(carpeta["departamento"]), tipo=tipo,
                                                      **_estados_de(estado))]
    return [datos_del_ticket(f) for f in tickets(0, limite, abrir, departamento_like=str(carpeta["departamento"]), tipo=tipo, **_estados_de_carpeta(carpeta))]


def _estados_de_carpeta(carpeta: dict[str, Any]) -> dict[str, Any]:
    """The statuses a folder shows by default: its wanted ones (`estados`), or every status but its excluded ones (the closed)."""
    quiere = [str(e) for e in carpeta.get("estados") or []]
    return {"estados": quiere or [str(e) for e in carpeta.get("excluir_estados") or ["Cerrado"]], "excluir": not quiere}


# --------------------------------------------------------------------------- the tickets that confirm the cuts of the live outages (Zabbix)
_RE_CODIGO = re.compile(r"(?<![A-Za-z0-9])C\d{4,7}(?!\d)", re.I)
_RE_ID = re.compile(r"(?<![A-Za-z0-9])ID\s?(\d{5,7})(?!\d)", re.I)
CAMPOS_CORTE = ["Código de Cliente", "Diagnóstico", "Coordenadas", "Service ID"]
MAX_TEXTOS_CORTE = 5000                                               # comments and notes read in one batch for every cut ticket


def referencias(*textos: Any) -> dict[str, Any]:
    """The client codes (C34960), the service IDs (ID447050) and the coordinates written in the texts of a ticket, each list sorted and without repeats."""
    texto = "\n".join(str(t or "") for t in textos)
    coordenadas = sorted({(round(lat, 6), round(lon, 6)) for lat, lon in _coordenadas_de(texto)})
    return {"codigos": sorted({c.upper() for c in _RE_CODIGO.findall(texto)}), "ids": sorted({f"ID{d}" for d in _RE_ID.findall(texto)}),
            "coordenadas": [[lat, lon] for lat, lon in coordenadas]}


def tickets_de_corte(abrir: Callable[[], Any] = conectar, ahora: float | None = None, dias: int = 30) -> list[dict[str, Any]]:
    """The not closed tickets of the folders of `confirman_cortes` (Comunicaciones «Fibra Óptica - Corte de Fibra», Incidencias Masivas) with activity in the last `dias` days,
    each with the codes, IDs and coordinates of its subject, its additional fields, its notes and every comment (Jan: the list of a massive cut can be in any of them).
    [{kayako_id, ticket, asunto, estado, carpeta, creado, codigos, ids, coordenadas}]. Reads only, in batch."""
    desde = int((time.time() if ahora is None else ahora) - dias * 86400)
    carpetas = carpetas_de_tickets()
    filas: list[tuple[str, dict[str, Any]]] = []
    for clave in configuracion().get("confirman_cortes") or []:
        carpeta = carpetas.get(str(clave))
        if not carpeta:
            continue
        for f in tickets(desde, 1000, abrir, departamento_like=str(carpeta["departamento"]), tipo=str(carpeta["tipo"]) if carpeta.get("tipo") else None,
                         **_estados_de_carpeta(carpeta)):
            filas.append((str(carpeta.get("titulo") or clave), f))
    if not filas:
        return []
    ids = list(dict.fromkeys(int(f["id"]) for _, f in filas))
    textos: dict[int, list[str]] = {i: [] for i in ids}
    base, marcas = _base(), ", ".join(["%s"] * len(ids))
    con = abrir()
    try:
        with con.cursor() as cur:
            cur.execute(consulta_personalizados(base, len(ids), len(CAMPOS_CORTE)), (*ids, *CAMPOS_CORTE))
            for v in cur.fetchall():
                textos.setdefault(int(v["ticketid"]), []).append(str(v.get("valor") or ""))
            cur.execute(f"SELECT linktypeid AS ticketid, note FROM {base}.swticketnotes WHERE linktype = 1 AND linktypeid IN ({marcas}) LIMIT %s", (*ids, MAX_TEXTOS_CORTE))
            for n in cur.fetchall():
                textos.setdefault(int(n["ticketid"]), []).append(a_texto(n.get("note"), False))
            cur.execute(f"SELECT ticketid, contents, ishtml FROM {base}.swticketposts WHERE ticketid IN ({marcas}) LIMIT %s", (*ids, MAX_TEXTOS_CORTE))
            for p in cur.fetchall():
                textos.setdefault(int(p["ticketid"]), []).append(a_texto(p.get("contents"), p.get("ishtml")))
    finally:
        con.close()
    salida, vistos = [], set()
    for titulo, f in filas:
        if int(f["id"]) in vistos:
            continue
        vistos.add(int(f["id"]))
        salida.append({"kayako_id": int(f["id"]), "ticket": str(f.get("ticket") or ""), "asunto": str(f.get("asunto") or ""), "estado": str(f.get("estado") or ""),
                       "carpeta": titulo, "creado": _fecha(f.get("creado")), **referencias(f.get("asunto"), *textos.get(int(f["id"]), []))})
    return salida


MAX_HISTORIAL = 300                                                  # comments (and notes) of a ticket that are read
MAX_TEXTO = 30000


def _base() -> str:
    base = _entorno()["base"]
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    return base


def historial(kayako_id: int, abrir: Callable[[], Any] = conectar) -> dict[str, Any]:
    """The whole history of a ticket of the folders of «Tickets» (the budget department too): its comments (replies, in order) and its notes (the yellow notes staff leave).
    Read only. KeyError when the ticket is not of a department of those folders (so nothing else of Kayako can be read through here)."""
    base, ticket = _base(), int(kayako_id)
    clausula, parametros = _clausula_departamentos("T")
    con = abrir()
    try:
        with con.cursor() as cur:
            cur.execute(f"SELECT T.ticketid FROM {base}.swtickets AS T WHERE T.ticketid = %s AND {clausula}", (ticket, *parametros))
            if cur.fetchone() is None:
                raise KeyError(kayako_id)
            cur.execute(f"SELECT ticketpostid AS id, dateline, fullname AS autor, creator, staffid, isprivate, ishtml, hasattachments, contents FROM {base}.swticketposts "
                        "WHERE ticketid = %s ORDER BY dateline, ticketpostid LIMIT %s", (ticket, MAX_HISTORIAL))
            posts = list(cur.fetchall())
            cur.execute(f"SELECT ticketnoteid AS id, dateline, staffname AS autor, isedited, notecolor, note FROM {base}.swticketnotes "
                        "WHERE linktype = 1 AND linktypeid = %s ORDER BY dateline, ticketnoteid LIMIT %s", (ticket, MAX_HISTORIAL))
            notas = list(cur.fetchall())
    finally:
        con.close()
    comentarios = [{"id": p["id"], "fecha": _fecha(p["dateline"]), "autor": str(p.get("autor") or ""), "origen": "cliente" if p.get("creator") == 2 else "personal" if (p.get("creator") == 1 or p.get("staffid")) else "otro",
                    "privado": bool(p.get("isprivate")), "adjuntos": bool(p.get("hasattachments")), "texto": a_texto(p.get("contents"), p.get("ishtml"))[:MAX_TEXTO]} for p in posts]
    return {"comentarios": comentarios,
            "notas": [{"id": n["id"], "fecha": _fecha(n["dateline"]), "autor": str(n.get("autor") or ""), "editada": bool(n.get("isedited")), "color": int(n.get("notecolor") or 0),
                       "texto": a_texto(n.get("note"), False)[:MAX_TEXTO]} for n in notas]}


# --------------------------------------------------------------------------- attachments of a ticket (the PDF of a closed budget)
MAX_ADJUNTO = 25 * 1024 * 1024


def _permitido(cur: Any, base: str, ticket: int) -> bool:
    clausula, parametros = _clausula_departamentos("T")
    cur.execute(f"SELECT T.ticketid FROM {base}.swtickets AS T WHERE T.ticketid = %s AND {clausula}", (ticket, *parametros))
    return cur.fetchone() is not None


def adjuntos(kayako_id: int, abrir: Callable[[], Any] = conectar) -> list[dict[str, Any]]:
    """The files attached to a ticket (name, type, size, date; not their content): [{id, nombre, tipo, tamano, fecha, en_base}]. KeyError when the ticket is not of the departments
    of the viewer's folders. `en_base` False: Kayako keeps that file on its own disk, not in the database (it cannot be read from here)."""
    base, ticket = _base(), int(kayako_id)
    con = abrir()
    try:
        with con.cursor() as cur:
            if not _permitido(cur, base, ticket):
                raise KeyError(kayako_id)
            cur.execute(f"SELECT attachmentid AS id, filename, filetype, filesize, dateline, attachmenttype FROM {base}.swattachments WHERE ticketid = %s ORDER BY dateline, attachmentid LIMIT 100", (ticket,))
            filas = list(cur.fetchall())
    finally:
        con.close()
    return [{"id": f["id"], "nombre": str(f.get("filename") or f"adjunto-{f['id']}"), "tipo": str(f.get("filetype") or ""), "tamano": int(f.get("filesize") or 0), "fecha": _fecha(f.get("dateline")),
             "en_base": int(f.get("attachmenttype") or 0) == 0} for f in filas]


def adjunto_contenido(kayako_id: int, adjunto_id: int, abrir: Callable[[], Any] = conectar) -> tuple[str, bytes]:
    """(name, bytes) of an attachment of the ticket, put together from the chunks Kayako keeps in its database (base64 text, or raw bytes when `notbase64`). KeyError if the ticket is not
    of the viewer's departments or the file is not that ticket's; FileNotFoundError when Kayako keeps the file on its disk or it has no content; ValueError when it is too big."""
    import base64
    base, ticket = _base(), int(kayako_id)
    con = abrir()
    try:
        with con.cursor() as cur:
            if not _permitido(cur, base, ticket):
                raise KeyError(kayako_id)
            cur.execute(f"SELECT attachmentid, filename, filesize FROM {base}.swattachments WHERE attachmentid = %s AND ticketid = %s", (int(adjunto_id), ticket))
            f = cur.fetchone()
            if f is None:
                raise KeyError(adjunto_id)
            if int(f.get("filesize") or 0) > MAX_ADJUNTO:
                raise ValueError("El archivo es demasiado grande para bajarlo desde aquí")
            cur.execute(f"SELECT contents, notbase64 FROM {base}.swattachmentchunks WHERE attachmentid = %s ORDER BY chunkid", (int(adjunto_id),))
            trozos = list(cur.fetchall())
    finally:
        con.close()
    if not trozos:
        raise FileNotFoundError("Kayako no guarda este archivo en su base de datos (está en su disco): ábralo desde Kayako")
    partes: list[bytes] = []
    for z in trozos:
        crudo = z["contents"] if isinstance(z["contents"], (bytes, bytearray)) else str(z["contents"] or "").encode("latin-1", "ignore")
        partes.append(bytes(crudo) if int(z.get("notbase64") or 0) else base64.b64decode(bytes(crudo)))
    datos = b"".join(partes)
    if len(datos) > MAX_ADJUNTO:
        raise ValueError("El archivo es demasiado grande para bajarlo desde aquí")
    return str(f.get("filename") or f"adjunto-{adjunto_id}"), datos


# --------------------------------------------------------------------------- the indicators panel (the numbers of the Grafana dashboard «Fibra Óptica - Presupuestos»)
def _medianoche(dias_atras: int = 0, ahora: float | None = None) -> int:
    d = datetime.fromtimestamp(time.time() if ahora is None else ahora).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(d.timestamp()) - dias_atras * 86400


def _filtro_presupuesto() -> tuple[str, list[Any]]:
    """The WHERE of the budget tickets (its department and, when business_rules.yaml asks, its type) over the alias T."""
    cfg = configuracion()
    texto, parametros = "T.departmenttitle LIKE %s", [cfg["departamento_like"]]
    if str(cfg["tipo_like"] or "%").strip() not in ("", "%"):
        texto += " AND T.tickettypetitle LIKE %s"
        parametros.append(cfg["tipo_like"])
    return texto, parametros


def _metrica(funcion: Callable[[], Any]) -> dict[str, Any]:
    """One number of the panel: {valor} or, if its query fails (a column that this Kayako does not have...), {valor: None, error}: the others still come."""
    try:
        return {"valor": funcion()}
    except Exception as exc:                                          # noqa: BLE001 - one indicator must not take the others down
        codigo = f" {exc.args[0]}" if exc.args and isinstance(exc.args[0], int) else ""
        log.warning("Kayako indicators: one number could not be read (%s%s: %s)", type(exc).__name__, codigo, str(exc)[:160])
        return {"valor": None, "error": f"{type(exc).__name__}{codigo}: {str(exc.args[-1] if exc.args else exc)[:140]}"}


def indicadores(abrir: Callable[[], Any] = conectar, ahora: float | None = None) -> dict[str, Any]:
    """The numbers of the panel, from Kayako, for the budget department: pending, passed to planning (today), opened and attended today and yesterday, SLA passed / failed and MTTR (last
    `ventana_dias` days), tickets by status and attended by specialist (today). «Atendido» = closed (`atendidos_estados`) and counted by its resolution date; every number is its own query.
    Reads only."""
    cfg = configuracion()
    ind = cfg["indicadores"]
    base = _entorno()["base"]
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    ahora = time.time() if ahora is None else ahora
    hoy, ayer, manana = _medianoche(0, ahora), _medianoche(1, ahora), _medianoche(0, ahora) + 86400
    ventana = int(ahora) - int(ind.get("ventana_dias") or 30) * 86400
    donde, par = _filtro_presupuesto()
    atendidos = [str(e) for e in ind.get("atendidos_estados") or ["Cerrado"]]
    pendientes = [str(e) for e in ind.get("pendientes_estados") or ["Abierto"]]
    en = lambda lista: ", ".join(["%s"] * len(lista))                        # noqa: E731
    con = abrir()
    try:
        with con.cursor() as cur:
            def uno(sql: str, parametros: list[Any]) -> Any:
                cur.execute(sql, parametros)
                fila = cur.fetchone() or {}
                return next(iter(fila.values()), None) if fila else None

            def cuenta(extra: str, parametros: list[Any]) -> int:
                return int(uno(f"SELECT COUNT(*) AS n FROM {base}.swtickets AS T WHERE {donde} AND {extra}", [*par, *parametros]) or 0)

            def abiertos(desde: int, hasta: int) -> int:
                return cuenta("T.dateline >= %s AND T.dateline < %s", [desde, hasta])

            def atendidos_entre(desde: int, hasta: int) -> int:
                return cuenta(f"T.ticketstatustitle IN ({en(atendidos)}) AND T.resolutiondateline >= %s AND T.resolutiondateline < %s", [*atendidos, desde, hasta])

            def sla(aprobado: bool) -> int:
                operador = "<=" if aprobado else ">"
                return cuenta(f"T.ticketstatustitle IN ({en(atendidos)}) AND T.resolutiondateline >= %s AND T.resolutiondateline > 0 AND IF(T.resolutionduedateline > 0, T.resolutionduedateline, T.duetime) > 0 "
                              f"AND T.resolutiondateline {operador} IF(T.resolutionduedateline > 0, T.resolutionduedateline, T.duetime)", [*atendidos, ventana])

            def mttr() -> float | None:
                valor = uno(f"SELECT AVG(T.resolutiondateline - T.dateline) AS s FROM {base}.swtickets AS T WHERE {donde} AND T.ticketstatustitle IN ({en(atendidos)}) "
                            "AND T.resolutiondateline >= %s AND T.resolutiondateline > T.dateline", [*par, *atendidos, ventana])
                return float(valor) if valor is not None else None

            def por_estado() -> list[dict[str, Any]]:
                cur.execute(f"SELECT T.ticketstatustitle AS estado, COUNT(*) AS n FROM {base}.swtickets AS T WHERE {donde} AND T.dateline >= %s GROUP BY T.ticketstatustitle ORDER BY n DESC", [*par, ventana])
                return [{"estado": str(f["estado"] or "—"), "n": int(f["n"])} for f in cur.fetchall()]

            def por_especialista(desde: int, hasta: int) -> list[dict[str, Any]]:
                cur.execute(f"SELECT T.ownerstaffname AS nombre, COUNT(*) AS n FROM {base}.swtickets AS T WHERE {donde} AND T.ticketstatustitle IN ({en(atendidos)}) "
                            "AND T.resolutiondateline >= %s AND T.resolutiondateline < %s GROUP BY T.ownerstaffname ORDER BY n DESC", [*par, *atendidos, desde, hasta])
                return [{"nombre": str(f["nombre"] or "Sin asignar"), "n": int(f["n"])} for f in cur.fetchall()]

            return {"ventana_dias": int(ind.get("ventana_dias") or 30), "generado": _fecha(ahora),
                    "pendientes": _metrica(lambda: cuenta(f"T.ticketstatustitle IN ({en(pendientes)})", pendientes)),
                    "planificacion_hoy": _metrica(lambda: cuenta("T.ticketstatustitle = %s AND T.lastactivity >= %s", [str(ind.get("planificacion_estado") or "Planificación"), hoy])),
                    "abiertos_hoy": _metrica(lambda: abiertos(hoy, manana)), "abiertos_ayer": _metrica(lambda: abiertos(ayer, hoy)),
                    "atendidos_hoy": _metrica(lambda: atendidos_entre(hoy, manana)), "atendidos_ayer": _metrica(lambda: atendidos_entre(ayer, hoy)),
                    "sla_aprobado": _metrica(lambda: sla(True)), "sla_reprobado": _metrica(lambda: sla(False)), "mttr_s": _metrica(mttr),
                    "por_estado": _metrica(por_estado), "por_especialista": _metrica(lambda: por_especialista(hoy, manana))}
    finally:
        con.close()


COLUMNAS_NECESARIAS = {"swtickets": ["ticketid", "ticketmaskid", "departmenttitle", "tickettypetitle", "ticketstatustitle", "ownerstaffname", "dateline", "lastactivity", "duetime", "resolutiondateline",
                                     "resolutionduedateline", "firstpostid", "lastpostid"],
                       "swticketposts": ["ticketpostid", "ticketid", "dateline", "contents", "hasattachments"], "swticketstatus": ["title", "displayorder"],
                       "swattachments": ["attachmentid", "ticketid", "filename", "filetype", "filesize", "dateline", "attachmenttype"], "swattachmentchunks": ["attachmentid", "chunkid", "contents", "notbase64"]}


def diagnostico(abrir: Callable[[], Any] = conectar) -> dict[str, Any]:
    """What this Kayako has and what it does not, for the panel, the statuses filter and the attachments: for each table the columns that are missing, and the answer of every indicator. Reads only."""
    base = _entorno()["base"]
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    faltan: dict[str, Any] = {}
    con = abrir()
    try:
        with con.cursor() as cur:
            for tabla, columnas in COLUMNAS_NECESARIAS.items():
                try:
                    cur.execute(f"SHOW COLUMNS FROM {base}.{tabla}")
                    tiene = {str(f["Field"]).lower() for f in cur.fetchall()}
                    faltan[tabla] = [c for c in columnas if c not in tiene]
                except Exception as exc:                                  # noqa: BLE001
                    faltan[tabla] = f"no se pudo leer la tabla ({type(exc).__name__})"
    finally:
        con.close()
    return {"faltan": faltan, "indicadores": indicadores(abrir)}


def main(argv: list[str] | None = None) -> int:
    """`python -m visor_rutas.kayako`: checks, from the server, that Kayako can be read and which of the panel's numbers it can give (what to run on the VM once Kayako is reachable)."""
    import json
    import sys
    if not configurada():
        print("Falta la conexión de Kayako en el .env (KAYAKO_DB_HOST, KAYAKO_DB_USER y KAYAKO_DB_PASSWORD).", file=sys.stderr)
        return 2
    try:
        r = diagnostico()
    except Exception as exc:                                              # noqa: BLE001
        print(f"No se pudo leer Kayako: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print("Columnas que faltan por tabla (vacío = todo está):")
    for tabla, falta in r["faltan"].items():
        print(f"  {tabla}: {falta if falta else 'completa'}")
    print()
    print("Indicadores:")
    for nombre, m in r["indicadores"].items():
        if isinstance(m, dict) and "valor" in m:
            print(f"  {nombre}: " + (f"NO SE PUDO -> {m['error']}" if m.get("error") else "bien"))
    if "--json" in (argv if argv is not None else sys.argv[1:]):
        print(json.dumps(r, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
