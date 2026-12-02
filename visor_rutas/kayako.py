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
               # the «Tickets» view of the viewer: the budget folder also shows the tickets «En Progreso» (`estados` stays the one of planning), and no folder shows a ticket whose
               # due time is more than `plazo_max_dias` days away (0 = no limit); searching by ticket number ignores both
               "estados_vista": ["Abierto", "En Progreso"], "plazo_max_dias": 20,
               "campos_personalizados": ["Código de Cliente", "Sucursal", "Ejecutivo de Cuenta", "Tipo de Cliente", "Servicio Asociado", "Medio", "Coordenadas"],
               # the other folders of the «Tickets» view: the tickets of a department (no date, no type) in the wanted statuses (`estados`) or, without that list,
               # in every status except the ones in `excluir_estados`
               "carpetas": {"incidencias_masivas": {"titulo": "Incidencias masivas", "departamento": "Incidencias Masivas", "excluir_estados": ["Cerrado"]},
                            "instalaciones": {"titulo": "Instalaciones", "departamento": "Instalaciones",
                                              "estados": ["Abierto", "Agendado", "Planificación", "En Progreso", "En Espera del Cliente"]}}}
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


def consulta_busqueda(base: str) -> str:
    """The SELECT to find a ticket by its number: the mask written on the ticket («ABC-123-45678», or part of it) or the internal id; any department, any status, any date."""
    return _desde(base) + f"""WHERE (T.ticketmaskid LIKE %s OR T.ticketid = %s)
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
            excluir: bool = False) -> list[dict[str, Any]]:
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
            con_tipo = departamento_like is None and str(cfg["tipo_like"] or "%").strip() not in ("", "%")          # the type filter is the budget folder's
            cur.execute(consulta(_entorno()["base"], len(estados), con_tipo, excluir),
                        (int(cfg["campo_ejecutivo_id"]), departamento, *([cfg["tipo_like"]] if con_tipo else []), *estados, int(desde_unix), max(1, min(int(limite), 5000))))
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
    """The tickets whose number («ABC-123-45678», or a part of it) or internal id is `texto`, in ANY status and department (a closed one too), parsed like the others.
    ValueError («Escriba el número del ticket») if `texto` is empty or has strange characters. Reads only."""
    limpio = str(texto or "").strip().lstrip("#").strip()
    if not _RE_NUMERO.match(limpio):
        raise ValueError("Escriba el número del ticket (letras, números y guiones)")
    cfg = configuracion()
    con = abrir()
    try:
        with con.cursor() as cur:
            cur.execute(consulta_busqueda(_entorno()["base"]), (int(cfg["campo_ejecutivo_id"]), f"%{limpio}%", int(limpio) if limpio.isdigit() else -1, max(1, min(int(limite), 100))))
            filas = list(cur.fetchall())
            _con_personalizados(cur, filas, cfg)
    finally:
        con.close()
    return [datos_del_ticket(f) for f in filas]


def dentro_del_plazo(ticket: dict[str, Any], ahora: float | None = None) -> bool:
    """False for a ticket whose due time is more than `plazo_max_dias` days away (business_rules.yaml, `kayako`; 0 = no limit). A ticket with no due time, or an overdue one, stays."""
    try:
        maximo = float(configuracion().get("plazo_max_dias") or 0)
    except (TypeError, ValueError):
        maximo = 0
    vence = ticket.get("vence")
    if maximo <= 0 or not vence:
        return True
    try:
        return datetime.fromisoformat(str(vence)).timestamp() <= (time.time() if ahora is None else ahora) + maximo * 86400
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


def tickets_de_carpeta(clave: str, limite: int = 1000, abrir: Callable[[], Any] = conectar) -> list[dict[str, Any]]:
    """The tickets of the department of a folder (any date, any type) in its wanted statuses (`estados`) or, without that list, in every status but its excluded ones
    (the closed), parsed like the budget ones. KeyError when the folder does not exist. Reads only."""
    carpeta = carpetas_de_tickets()[clave]
    quiere = [str(e) for e in carpeta.get("estados") or []]
    return [datos_del_ticket(f) for f in tickets(0, limite, abrir, departamento_like=str(carpeta["departamento"]),
                                                  estados=quiere or [str(e) for e in carpeta.get("excluir_estados") or ["Cerrado"]], excluir=not quiere)]


MAX_HISTORIAL = 300                                                  # comments (and notes) of a ticket that are read
MAX_TEXTO = 30000


def _base() -> str:
    base = _entorno()["base"]
    if not _RE_ETIQUETA.match(base):
        raise ValueError("Nombre de base no válido")
    return base


def historial(kayako_id: int, abrir: Callable[[], Any] = conectar) -> dict[str, Any]:
    """The whole history of a ticket of the folders of «Tickets»: its comments (replies, in order) and its notes (the yellow notes staff leave). Read only.
    KeyError when the ticket is not of a department of those folders (so nothing else of Kayako can be read through here)."""
    departamentos = [str(c["departamento"]) for c in carpetas_de_tickets().values()]
    if not departamentos:
        raise KeyError(kayako_id)
    base, ticket = _base(), int(kayako_id)
    con = abrir()
    try:
        with con.cursor() as cur:
            cur.execute(f"SELECT ticketid FROM {base}.swtickets WHERE ticketid = %s AND departmenttitle IN ({', '.join(['%s'] * len(departamentos))})", (ticket, *departamentos))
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
