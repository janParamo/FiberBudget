"""Lectura de los tickets de Kayako (visor_rutas/kayako.py): solo SELECT y en modo solo lectura, los filtros de business_rules.yaml, y de cada ticket el texto de sus
comentarios (HTML), los datos del cliente y las coordenadas que traiga escritas. La base se simula: no se conecta a ninguna."""
import re

import main  # noqa: F401  (loads visor_api before the fixtures change the environment, as in the whole suite)
import pytest

from visor_rutas import kayako

FILA = {"prioridad": "Prioridad Alta", "organizacion": "Equipos y Sistemas", "ultimo_respondedor": "fibra@ideay.com", "respuestas": 1, "vence": 1_792_001_800, "id": 501, "ticket": "XKJ-813-61728", "asunto": "Presupuesto FO Tiendas Matagalpa", "cliente": "DAVID ALBERTO TOVAR JUAREZ", "ejecutivo": "Yader Ramirez",
        "departamento": "Fibra Optica", "tipo": "Presupuesto FO", "estado": "Abierto", "owner": "Jan", "creado": 1_792_000_000,
        "primer_comentario": "<p>• Nombre de cliente: David Alberto Tovar Juarez<br>• Código de cliente: C35307<br>• Persona de contacto: Grace Gutiérrez<br>"
                             "• Teléfono: 85999439</p><div>Ubicación: 12.727598, -86.125644 y también 12.836523, -85.462874</div>&nbsp;Ancho de Banda: 20M",
        "primer_html": 1, "ultimo_comentario": "Favor revisar&nbsp;la zona.\r\n\r\n\r\n\r\nGracias", "ultimo_html": 0, "ultima_actividad": 1_792_100_000}


class Cursor:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.con.ejecutados.append((sql, params))

    def fetchall(self):
        if "swcustomfieldvalues AS V" in self.con.ejecutados[-1][0]:                  # the additional fields of the tickets
            return [{"ticketid": 501, "titulo": "Sucursal", "valor": "Rivas"}, {"ticketid": 501, "titulo": "Medio", "valor": "FO"}, {"ticketid": 501, "titulo": "Vacío", "valor": ""}]
        return [dict(FILA)]


class Conexion:
    def __init__(self):
        self.ejecutados, self.cerrada = [], False

    def cursor(self):
        return Cursor(self)

    def close(self):
        self.cerrada = True


def test_the_query_is_one_select_with_the_filters_as_parameters_and_the_connection_is_read_only(monkeypatch):
    con = Conexion()
    filas = kayako.tickets(1_700_000_000, 20, abrir=lambda: con)
    assert filas == [{**FILA, "personalizados": {"Sucursal": "Rivas", "Medio": "FO"}}] and con.cerrada                          # an empty value is not a value
    sql, params = con.ejecutados[0]
    assert sql.strip().upper().startswith("SELECT") and not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE)\b", sql, re.I)
    assert "kayako_fusion.swtickets" in sql and "swcustomfieldvalues" in sql and sql.count("%s") == len(params)
    assert params == (64, "%Fibra%Optica%", "Abierto", 1_700_000_000, 20)                                      # the department and the open ones, like Kayako's own list; any type, "En Espera" no
    assert "tickettypetitle LIKE" not in sql and "tickettypetitle LIKE" in kayako.consulta("kayako_fusion", 1, True)    # the type is filtered only when business_rules.yaml asks (tipo_like other than «%»)
    with pytest.raises(ValueError):
        kayako.consulta("kayako; DROP TABLE x", 1)                                                                  # the name of the database is checked
    # the real connection function opens read-only: first thing it runs
    import pymysql
    llamadas = {}
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    real = Conexion()
    monkeypatch.setattr(pymysql, "connect", lambda **kw: llamadas.update(kw) or real)
    kayako.conectar()
    assert real.ejecutados[0][0] == "SET SESSION TRANSACTION READ ONLY" and llamadas["host"] == "10.0.0.5" and llamadas["database"] == "kayako_fusion" and llamadas["port"] == 3306


def test_without_the_connection_in_the_env_it_says_what_is_missing(monkeypatch):
    for k in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(k, "")
    assert kayako.configurada() is False
    with pytest.raises(RuntimeError, match="KAYAKO_DB_HOST"):
        kayako.conectar()


def test_the_columns_of_kayako_own_list_come_with_each_ticket():
    d = kayako.datos_del_ticket(FILA)
    assert (d["prioridad"], d["organizacion"], d["ultimo_respondedor"], d["respuestas"], d["owner"]) == ("Prioridad Alta", "Equipos y Sistemas", "fibra@ideay.com", 1, "Jan")
    assert d["vencido"] is True and d["vence"]                                                                  # its due time (SLA) passed long ago: Kayako paints the row pink
    futuro = kayako.datos_del_ticket({**FILA, "vence": int(__import__("time").time()) + 600})
    assert futuro["vencido"] is False
    assert kayako.datos_del_ticket({"id": 1, "ticket": "T-1"})["vencido"] is False and kayako.datos_del_ticket({"id": 1, "ticket": "T-1"})["respuestas"] == 0


def test_a_ticket_becomes_text_client_data_and_coordinates():
    d = kayako.datos_del_ticket(FILA)
    assert (d["ticket"], d["cliente"], d["ejecutivo"], d["estado"], d["kayako_id"]) == ("XKJ-813-61728", "DAVID ALBERTO TOVAR JUAREZ", "Yader Ramirez", "Abierto", 501)
    assert d["campos"] == {"client_name": "David Alberto Tovar Juarez", "client_code": "C35307", "contact_name": "Grace Gutiérrez", "contact_phone": "85999439"}
    assert d["coordenadas"] == [[12.727598, -86.125644], [12.836523, -85.462874]]
    assert "<" not in d["comentario"] and "Código de cliente: C35307" in d["comentario"] and "\xa0" not in d["comentario"]
    assert d["ultimo_comentario"] == "Favor revisar la zona.\n\nGracias"                                           # entities decoded, blank lines squeezed
    assert d["creado"] and d["ultima_actividad"]
    # a ticket with nothing written in it: nothing is invented
    vacio = kayako.datos_del_ticket({"id": 1, "ticket": "T-1", "cliente": "Ana", "primer_comentario": None, "ultimo_comentario": None})
    assert vacio["campos"] == {} and vacio["coordenadas"] == [] and vacio["comentario"] == "" and vacio["creado"] is None


def test_the_preview_asks_for_the_last_days_and_parses_every_ticket(monkeypatch):
    pedido = {}
    monkeypatch.setattr(kayako, "tickets", lambda desde, limite, abrir: pedido.update(desde=desde, limite=limite) or [dict(FILA)])
    lista = kayako.vista_previa(2, 5)
    assert [t["ticket"] for t in lista] == ["XKJ-813-61728"] and pedido["limite"] == 5 and 2 * 86400 - 60 < __import__("time").time() - pedido["desde"] < 2 * 86400 + 60


# the ticket of the screenshot of 2026-10-28 (Compañía Licorera de Nicaragua, Rivas)
LICORERA = {"id": 900, "ticket": "DTF-377-48662", "asunto": "C22344 Compañia Licorera de Nicaragua, S.A - presupuesto de FO - Rivas", "cliente": "Área de Ventas", "ejecutivo": "Claudia Miranda",
            "departamento": "Fibra Optica", "tipo": "Ventas - Presupuesto FO", "estado": "Abierto", "owner": "Marlon Putoy", "creado": 1_792_000_000, "ultima_actividad": 1_792_000_100,
            "primer_comentario": "¡Buenos dias!\n\nFavor de su apoyo con presupuesto de FO para cambio de medio\n\n• Nombre: Compañia Licorera de Nicaragua, S.A (residencia de colaborador)\n"
                                 "• Código: C22344\nID:ID000451\n• Contacto: Carlos Canales\n• teléfonos: 7877 3419\n• Correo: ccanales@serlicorera.com\n• dirección: Rivas\n"
                                 "• coordenadas: 11.446029, -85.824754\n• Servicio: Transmisión de datos Departamental 25 Mbps\n• Ancho de banda: 25mbps\nmedio: FO\n\nsaludos\n\n"
                                 "Área de Ventas\nPista Jean Paul Genie\nCostado Suroeste Centro Comercial El Tiangue\nLas Cumbres, Managua, Nicaragua\nventas@ideay.com\nTel.: (505) 2255 9755",
            "prioridad": "Nivel 6", "organizacion": "Equipos y Sistemas", "ultimo_respondedor": "Área de Ventas", "respuestas": 0, "vence": 1_793_200_274,
            "primer_html": 0, "ultimo_comentario": None, "ultimo_html": None, "personalizados": {"Código de Cliente": "C22344", "Sucursal": "Rivas", "Tipo de Cliente": "Esmeralda", "Medio": "FO"}}


def test_everything_the_budget_needs_is_read_from_a_real_ticket():
    t = kayako.datos_del_ticket(LICORERA)
    s = t["sugerencia"]
    assert s == {"ticket_id": "DTF-377-48662", "client_name": "Compañia Licorera de Nicaragua, S.A (residencia de colaborador)", "client_code": "C22344", "sales_exec": "Claudia Miranda",
                 "contact_name": "Carlos Canales", "contact_phone": "7877 3419", "coordenadas": ["11.446029, -85.824754"], "servicio": "Transmisión de datos Departamental 25 Mbps",
                 "bandwidth": "25 Mbps", "medium": "FO", "direccion": "Rivas", "correo": "ccanales@serlicorera.com", "sucursal": "Rivas", "tipo_cliente": "Esmeralda"}
    assert t["coordenadas"] == [[11.446029, -85.824754]] and t["personalizados"]["Sucursal"] == "Rivas"
    # the signature of the sales area (its phone, its address) is not taken for the client's
    assert "2255" not in str(s) and "Tiangue" not in str(s)
    # the code and the executive fall back to Kayako's additional fields when the comment does not write them
    sin = kayako.datos_del_ticket({**LICORERA, "primer_comentario": "• Nombre: Casa Azul\n• coordenadas: 12.1364, -86.2514", "ejecutivo": ""})["sugerencia"]
    assert (sin["client_name"], sin["client_code"], sin["coordenadas"], sin["bandwidth"]) == ("Casa Azul", "C22344", ["12.136400, -86.251400"], "")
    # no name in the comment and Kayako's «client» is an e-mail: the subject
    asunto = kayako.datos_del_ticket({**LICORERA, "primer_comentario": "hola", "cliente": "fibra@ideay.com"})["sugerencia"]
    assert asunto["client_name"].startswith("C22344 Compañia Licorera")
    # the coordinate of the additional field «Coordenadas» when the comment has none
    campo = kayako.datos_del_ticket({**LICORERA, "primer_comentario": "hola", "personalizados": {"Coordenadas": "12.5, -86.5"}})["sugerencia"]
    assert campo["coordenadas"] == ["12.500000, -86.500000"]


def test_the_budgets_already_made_for_a_ticket_are_found_by_the_name_of_their_excel(tmp_path):
    from visor_rutas import presupuesto_visor as pv
    (tmp_path / "masivo_20261026-091704_Tiendas" / "aprobados").mkdir(parents=True)
    for ruta in ("DTF-377-48662_Compania_Licorera.xlsx", "DTF-377-48662_Otra_sucursal.xlsx", "XQV-620-37848_Casa.xlsx", "Estimacion_12.1_-86.2_20261020-100000.xlsx", "Resumen.xlsx",
                 "masivo_20261026-091704_Tiendas/aprobados/XKJ-813-61728_DARIO_1.xlsx", "masivo_20261026-091704_Tiendas/Resumen.xlsx", "~$DTF-377-48662_x.xlsx"):
        (tmp_path / ruta).write_bytes(b"x")
    hechos = pv.presupuestos_por_ticket(tmp_path)
    assert hechos["dtf-377-48662"] == ["DTF-377-48662_Compania_Licorera.xlsx", "DTF-377-48662_Otra_sucursal.xlsx"] and hechos["xkj-813-61728"] == ["masivo_20261026-091704_Tiendas/aprobados/XKJ-813-61728_DARIO_1.xlsx"]
    assert "fmo-311-48543" not in hechos and "resumen.xlsx" not in hechos




# --------------------------------------------------------------------------- the other folders of «Tickets»: incidencias masivas, instalaciones

def test_the_folders_read_their_department_incidencias_all_but_the_closed_and_instalaciones_in_five_statuses():
    con = Conexion()
    filas = kayako.tickets_de_carpeta("instalaciones", abrir=lambda: con)
    assert [t["ticket"] for t in filas] == ["XKJ-813-61728"] and con.cerrada
    sql, params = con.ejecutados[0]
    assert sql.strip().upper().startswith("SELECT") and "ticketstatustitle IN" in sql and "NOT IN" not in sql and "tickettypetitle LIKE" not in sql and sql.count("%s") == len(params)
    assert params == (64, "Instalaciones", "Abierto", "Agendado", "Planificación", "En Progreso", "En Espera del Cliente", 0, 1000)      # only those statuses, from the beginning (no date), any type
    con = Conexion()
    kayako.tickets_de_carpeta("incidencias_masivas", abrir=lambda: con)
    sql, params = con.ejecutados[0]
    assert "ticketstatustitle NOT IN" in sql and params[1] == "Incidencias Masivas" and params[2] == "Cerrado"                          # every status but «Cerrado»
    with pytest.raises(KeyError):
        kayako.tickets_de_carpeta("presupuesto")                                    # the budget folder has its own read
    assert set(kayako.carpetas_de_tickets()) == {"incidencias_masivas", "instalaciones", "cortes_fibra"}
    # the budget query is the same as before: only the open ones, with the date
    assert "ticketstatustitle IN" in kayako.consulta("kayako_fusion", 1) and "NOT IN" not in kayako.consulta("kayako_fusion", 1)




def test_the_cuts_folder_reads_only_its_ticket_type_of_comunicaciones():
    # Jan: the fibre cuts are tickets of Comunicaciones of the type «Fibra Óptica - Corte de Fibra»; that department enters the viewer only with that type
    con = Conexion()
    kayako.tickets_de_carpeta("cortes_fibra", abrir=lambda: con)
    sql, params = con.ejecutados[0]
    assert "tickettypetitle LIKE %s" in sql and "ticketstatustitle NOT IN" in sql and sql.count("%s") == len(params)
    assert params[1:4] == ("Comunicaciones", "Fibra Óptica - Corte de Fibra", "Cerrado")
    clausula, parametros = kayako._clausula_departamentos("T")
    assert "(T.departmenttitle = %s AND T.tickettypetitle = %s)" in clausula and parametros[-2:] == ["Comunicaciones", "Fibra Óptica - Corte de Fibra"]
    assert "Comunicaciones" not in parametros[:-2]                                                     # never the whole department


NOTA_MASIVA = """0/ 2/2 0 C34960- Cliente Uno - ID447050
0/ 2/2 2 C35080 Cliente Dos/ID435630/Rivas-Tola
0/ 2/2 9 C31276 Cliente Tres / ID546560 / Contiguo al hotel"""


def test_the_references_of_a_ticket_are_its_codes_ids_and_coordinates():
    r = kayako.referencias("C050000 EQUIPOS Y SISTEMAS -- CAIDA TOTAL DE FO PUERTO 0/2/2", NOTA_MASIVA,
                           "Cliente indica caída\nIp wan:170.246.152.54 Mask:170.246.152.1\n12.628773, -87.119357 -> coordenadas", "C26560 Cliente Cuatro - ID003805")
    assert r["codigos"] == ["C050000", "C26560", "C31276", "C34960", "C35080"]
    assert r["ids"] == ["ID003805", "ID435630", "ID447050", "ID546560"]
    assert r["coordenadas"] == [[12.628773, -87.119357]]                                        # an IP address is not a coordinate


class CursorCortes(Cursor):
    def execute(self, sql, params=None):
        self.con.ejecutados.append((sql, params))
        self.ultimo = sql

    def fetchall(self):
        if "FROM kayako_fusion.swtickets AS T" in self.ultimo:                    # the tickets of a folder (that query joins the posts too)
            if "Comunicaciones" in str(self.con.ejecutados[-1][1]):
                return [{**FILA, "id": 601, "ticket": "FTD-207-93940", "asunto": "C26560 Cliente Cuatro - Caida de servicio", "estado": "Abierto", "departamento": "Comunicaciones"}]
            return [{**FILA, "id": 602, "ticket": "IDH-497-37062", "asunto": "C050000 -- CAIDA TOTAL DE FO PUERTO 0/2/2 OLT", "estado": "En Progreso", "departamento": "Incidencias Masivas"}]
        if "swcustomfieldvalues AS V" in self.ultimo:
            return [{"ticketid": 601, "titulo": "Diagnóstico", "valor": "Corte FO\n12.628773, -87.119357"}, {"ticketid": 601, "titulo": "Código de Cliente", "valor": "C26560"}]
        if "swticketnotes" in self.ultimo:
            return [{"ticketid": 602, "note": NOTA_MASIVA}]
        if "swticketposts" in self.ultimo:
            return [{"ticketid": 602, "contents": "<p>Se agrega C33387 - ID354080</p>", "ishtml": 1}]
        return []


class ConexionCortes(Conexion):
    def cursor(self):
        return CursorCortes(self)


def test_the_cut_tickets_bring_what_their_fields_notes_and_comments_say():
    # Jan: the list of a massive cut comes in a note, in the diagnosis or in a comment: all of them are read, in batch, read-only
    con = ConexionCortes()
    lista = kayako.tickets_de_corte(abrir=lambda: con, ahora=1_800_000_000)
    por = {t["ticket"]: t for t in lista}
    assert set(por) == {"FTD-207-93940", "IDH-497-37062"} and con.cerrada
    assert por["FTD-207-93940"]["codigos"] == ["C26560"] and por["FTD-207-93940"]["coordenadas"] == [[12.628773, -87.119357]]
    assert por["FTD-207-93940"]["carpeta"] == "Cortes de fibra" and por["FTD-207-93940"]["kayako_id"] == 601
    assert por["IDH-497-37062"]["codigos"] == ["C050000", "C31276", "C33387", "C34960", "C35080"] and "ID354080" in por["IDH-497-37062"]["ids"]
    for sql, params in con.ejecutados:
        assert sql.strip().upper().startswith("SELECT") and not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE)\b", sql, re.I)
        assert sql.count("%s") == len(params)
    primeras = [p for s, p in con.ejecutados if "FROM kayako_fusion.swtickets AS T" in s]
    assert all(p[-2] == 1_800_000_000 - 30 * 86400 for p in primeras)                                # only the last 30 days of activity


# --------------------------------------------------------------------------- the history of a ticket: its comments and its notes

class CursorHistorial:
    def __init__(self, con):
        self.con = con

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.con.ejecutados.append((sql, params))
        self.ultimo = sql

    def fetchone(self):
        return {"ticketid": 270846} if self.con.es_de_las_carpetas else None

    def fetchall(self):
        if "swticketposts" in self.ultimo:
            return [{"id": 1, "dateline": 1_794_319_337, "autor": "Andrew Reyes", "creator": 1, "staffid": 268, "isprivate": 0, "ishtml": 0, "hasattachments": 0, "contents": "Apertura: corte de fibra"},
                    {"id": 2, "dateline": 1_794_330_000, "autor": "Cliente Uno", "creator": 2, "staffid": 0, "isprivate": 0, "ishtml": 1, "hasattachments": 1, "contents": "<p>Gracias</p><p>Seguimos sin servicio</p>"}]
        return [{"id": 9, "dateline": 1_794_325_063, "autor": "César Muñoz", "isedited": 1, "notecolor": 1, "note": "| MGA-ENT-OLT-001 | 0/2/1 | 20 | C29715 ILSE |"}]


class ConexionHistorial(Conexion):
    def __init__(self, es_de_las_carpetas=True):
        super().__init__()
        self.es_de_las_carpetas = es_de_las_carpetas

    def cursor(self):
        return CursorHistorial(self)


def test_the_history_has_the_comments_and_the_notes_and_only_of_tickets_of_the_folders():
    con = ConexionHistorial()
    h = kayako.historial(270846, abrir=lambda: con)
    assert con.cerrada and [c["autor"] for c in h["comentarios"]] == ["Andrew Reyes", "Cliente Uno"]
    assert [c["origen"] for c in h["comentarios"]] == ["personal", "cliente"] and h["comentarios"][1]["adjuntos"] is True and h["comentarios"][1]["texto"] == "Gracias\nSeguimos sin servicio"      # html turned into lines
    assert h["notas"] == [{"id": 9, "fecha": kayako._fecha(1_794_325_063), "autor": "César Muñoz", "editada": True, "color": 1, "texto": "| MGA-ENT-OLT-001 | 0/2/1 | 20 | C29715 ILSE |"}]
    for sql, params in con.ejecutados:
        assert sql.strip().upper().startswith("SELECT") and sql.count("%s") == len(params)
    assert con.ejecutados[0][1] == (270846, "%Fibra%Optica%", "Incidencias Masivas", "Instalaciones", "Comunicaciones", "Fibra Óptica - Corte de Fibra")      # a folder's (or the budget one)
    with pytest.raises(KeyError):
        kayako.historial(1, abrir=lambda: ConexionHistorial(False))                                       # any other ticket of Kayako is not read through here


def test_the_history_of_the_viewer_api(monkeypatch):
    from visor_rutas.ventana_web import Api
    api = Api()
    api._modo = "local"
    for k in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(k, "")
    assert api.ticket_historial("abc")["ok"] is False and api.ticket_historial(5)["ok"] is False and "KAYAKO_DB_HOST" in api.ticket_historial(5)["error"]
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(kayako, "historial", lambda n, *a, **k: {"comentarios": [{"id": 1, "texto": "hola"}], "notas": []})
    r = api.ticket_historial(270846)
    assert r["ok"] and r["kayako_id"] == 270846 and r["comentarios"][0]["texto"] == "hola"
    monkeypatch.setattr(kayako, "historial", lambda n, *a, **k: (_ for _ in ()).throw(KeyError(n)))
    assert api.ticket_historial(1)["ok"] is False and "carpetas" in api.ticket_historial(1)["error"]
    monkeypatch.setattr(kayako, "historial", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("password is secret123")))
    caido = api.ticket_historial(2)
    assert caido["ok"] is False and "VPN" in caido["error"] and "secret123" not in caido["error"]


def test_the_message_says_why_kayako_failed_without_quoting_anything_else(monkeypatch):
    """The first time on the VM the screen only said «OperationalError»: the database's own code and message (timeout, access denied...) tell what to fix."""
    import pymysql
    from visor_rutas import ventana_web
    assert ventana_web._motivo_kayako(pymysql.err.OperationalError(2003, "Can't connect to MySQL server on 'kayako' (timed out)")) == \
        "OperationalError 2003: Can't connect to MySQL server on 'kayako' (timed out)"
    assert ventana_web._motivo_kayako(pymysql.err.OperationalError(1045, "Access denied for user 'ro'@'10.0.40.154'")).startswith("OperationalError 1045: Access denied")
    assert ventana_web._motivo_kayako(RuntimeError("password is secret123")) == "RuntimeError"              # any other exception: only its name


# --------------------------------------------------------------------------- the «Tickets» view: in progress, due time, search by number

def test_the_viewer_opens_on_the_open_tickets_and_planning_keeps_its_own_statuses():
    cfg = kayako.configuracion()
    assert cfg["estado_por_defecto"] == "Abierto" and cfg["plazo_max_dias"] == 20 and cfg["estados"] == ["Abierto"]      # the viewer: «Abierto»; planning: as it was
    con = Conexion()
    kayako.vista_previa(30, 50, abrir=lambda: con)
    assert con.ejecutados[0][1][2] == "Abierto" and "En Progreso" not in con.ejecutados[0][1]                              # planning still asks as always


def test_a_ticket_with_no_activity_for_more_than_twenty_days_is_left_out_whatever_its_status():
    ahora = 1_800_000_000
    en = lambda dias: __import__("datetime").datetime.fromtimestamp(ahora - dias * 86400).isoformat(timespec="seconds")
    assert kayako.desde_plazo(ahora) == ahora - 20 * 86400
    assert kayako.dentro_del_plazo({"ultima_actividad": en(0)}, ahora) is True and kayako.dentro_del_plazo({"ultima_actividad": en(19.9)}, ahora) is True
    assert kayako.dentro_del_plazo({"ultima_actividad": en(20.5)}, ahora) is False and kayako.dentro_del_plazo({"ultima_actividad": en(961)}, ahora) is False      # the 961 d of the screen
    assert kayako.dentro_del_plazo({"ultima_actividad": None}, ahora) is True and kayako.dentro_del_plazo({}, ahora) is True                                      # no date: it stays
    # and it is asked in the SQL too: the last activity is never older than that, in every folder and for any status chosen
    con = ConexionGeneral()
    kayako.tickets_de_carpeta("instalaciones", abrir=lambda: con, estado="Cerrado")
    desde = con.ejecutados[0][1][3]
    assert abs(desde - (__import__("time").time() - 20 * 86400)) < 120 and "GREATEST(" in con.ejecutados[0][0] and ">= %s" in con.ejecutados[0][0]


def test_the_search_finds_a_ticket_by_its_number_in_any_status_and_department():
    con = Conexion()
    lista = kayako.buscar_por_numero(" #xkj-813-61728 ", abrir=lambda: con)
    assert [t["ticket"] for t in lista] == ["XKJ-813-61728"] and con.cerrada
    sql, params = con.ejecutados[0]
    assert sql.strip().upper().startswith("SELECT") and not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE)\b", sql, re.I)
    assert "ticketmaskid LIKE" in sql and "ticketid = %s" in sql and sql.count("%s") == len(params)
    assert "ticketstatustitle" not in sql.split("FROM")[1]                                                # no status filter: a closed ticket is found too
    assert "departmenttitle LIKE %s OR T.departmenttitle IN (%s, %s) OR (T.departmenttitle = %s AND T.tickettypetitle = %s)" in sql     # only the viewer's folders: nothing else of Kayako
    assert params == (64, "%xkj-813-61728%", -1, "%Fibra%Optica%", "Incidencias Masivas", "Instalaciones", "Comunicaciones", "Fibra Óptica - Corte de Fibra", 20)      # a text: the mask
    con = Conexion()
    kayako.buscar_por_numero("501", abrir=lambda: con)
    assert con.ejecutados[0][1][1:3] == ("%501%", 501)                                                     # digits: the mask that contains them, or that internal id
    for malo in ("", "   ", "a b", "x'; DROP TABLE t;--", "%", "a" * 41, None):
        with pytest.raises(ValueError):
            kayako.buscar_por_numero(malo, abrir=lambda: Conexion())


def test_the_search_of_the_viewer_api_adds_the_budgets_made_and_hides_the_connection_errors(monkeypatch):
    from visor_rutas import presupuesto_visor
    from visor_rutas.ventana_web import Api
    api = Api()
    api._modo = "local"
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(presupuesto_visor, "presupuestos_por_ticket", lambda: {"xkj-813-61728": ["XKJ-813-61728_Cliente.xlsx"]})
    monkeypatch.setattr(kayako, "buscar_por_numero", lambda texto, *a, **k: [kayako.datos_del_ticket({**FILA, "estado": "Cerrado"})])
    r = api.ticket_buscar("61728")
    assert r["ok"] and r["tickets"][0]["estado"] == "Cerrado" and r["tickets"][0]["pendiente"] is False and r["tickets"][0]["presupuestos"] == ["XKJ-813-61728_Cliente.xlsx"]
    monkeypatch.setattr(kayako, "buscar_por_numero", lambda texto, *a, **k: (_ for _ in ()).throw(ValueError("Escriba el número del ticket")))
    assert api.ticket_buscar("")["error"] == "Escriba el número del ticket"
    monkeypatch.setattr(kayako, "buscar_por_numero", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("password is secret123")))
    caido = api.ticket_buscar("1")
    assert caido["ok"] is False and "VPN" in caido["error"] and "secret123" not in caido["error"]
    for k in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(k, "")
    assert "KAYAKO_DB_HOST" in api.ticket_buscar("1")["error"]


def test_searching_by_number_ignores_the_age_of_the_ticket(monkeypatch):
    from visor_rutas import presupuesto_visor
    from visor_rutas.ventana_web import Api
    api = Api()
    api._modo = "local"
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(presupuesto_visor, "presupuestos_por_ticket", lambda: {})
    viejo = {**kayako.datos_del_ticket({**FILA, "id": 3, "ticket": "VIE-3"}), "ultima_actividad": "2024-01-01T00:00:00"}
    monkeypatch.setattr(kayako, "buscar_por_numero", lambda *a, **k: [dict(viejo)])
    assert [t["ticket"] for t in api.ticket_buscar("VIE-3")["tickets"]] == ["VIE-3"]            # the one who looks for a ticket by its number gets it, however old



# --------------------------------------------------------------------------- filter by status, attachments, indicators panel
class CursorGeneral:
    """A cursor that answers by the kind of query (statuses, attachments, counts...), to see what is asked and how the answers are put together."""

    def __init__(self, con):
        self.con = con
        self.ultimo = ""

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.con.ejecutados.append((sql, params))
        self.ultimo = sql
        assert sql.count("%s") == len(params or ()), sql                                    # every placeholder has its parameter
        assert sql.strip().upper().startswith(("SELECT", "SHOW")) and not re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE)\b", sql, re.I)
        for patron in self.con.falla:
            if patron in sql:
                raise RuntimeError(f"Unknown column in {patron}")

    def fetchone(self):
        if "swattachments WHERE attachmentid" in self.ultimo:
            return self.con.adjunto
        if "T.ticketid = %s AND" in self.ultimo:                                            # the ticket belongs to the viewer's departments?
            return {"ticketid": 501} if self.con.permitido else None
        if "COUNT(*)" in self.ultimo:
            return {"n": self.con.cuenta}
        if "AVG(" in self.ultimo:
            return {"s": 44210.0}
        return None

    def fetchall(self):
        s = self.ultimo
        if "swticketstatus" in s:
            return [{"title": "Abierto"}, {"title": "En Progreso"}, {"title": "Cerrado"}]
        if "FROM kayako_fusion.swattachments WHERE ticketid" in s:
            return [{"id": 7, "filename": "Presupuesto_FO.pdf", "filetype": "application/pdf", "filesize": 120_000, "dateline": 1_794_319_337, "attachmenttype": 0},
                    {"id": 8, "filename": "foto.jpg", "filetype": "image/jpeg", "filesize": 3_000, "dateline": 1_794_319_400, "attachmenttype": 1}]
        if "swattachmentchunks" in s:
            return self.con.trozos
        if "GROUP BY T.ticketstatustitle" in s:
            return [{"estado": "Abierto", "n": 12}, {"estado": "Cerrado", "n": 40}]
        if "GROUP BY T.ownerstaffname" in s:
            return [{"nombre": "Jan Páramo", "n": 6}, {"nombre": "Hilario Medina", "n": 2}, {"nombre": None, "n": 1}]
        if "SHOW COLUMNS FROM kayako_fusion.swattachments" in s:
            return [{"Field": "attachmentid"}, {"Field": "ticketid"}, {"Field": "filename"}]
        if "SHOW COLUMNS" in s:
            return [{"Field": c} for c in ("ticketid", "ticketmaskid", "departmenttitle", "tickettypetitle", "ticketstatustitle", "ownerstaffname", "dateline", "lastactivity", "duetime",
                                           "firstpostid", "lastpostid", "ticketpostid", "contents", "hasattachments", "title", "displayorder", "attachmentid", "chunkid", "notbase64")]
        return [dict(FILA)]


class ConexionGeneral(Conexion):
    def __init__(self, **kw):
        super().__init__()
        self.permitido, self.cuenta, self.falla, self.trozos, self.adjunto = True, 5, [], [], {"attachmentid": 7, "filename": "Presupuesto_FO.pdf", "filesize": 1000}
        self.__dict__.update(kw)

    def cursor(self):
        return CursorGeneral(self)


def test_the_statuses_of_kayako_come_in_its_order_and_are_kept_for_half_an_hour():
    kayako._estados_cache.update(hora=0.0, lista=[])
    con = ConexionGeneral()
    assert kayako.estados_de_kayako(abrir=lambda: con, ahora=1000.0) == ["Abierto", "En Progreso", "Cerrado"] and con.cerrada
    assert kayako.estados_de_kayako(abrir=lambda: (_ for _ in ()).throw(AssertionError("it should not ask again")), ahora=1500.0) == ["Abierto", "En Progreso", "Cerrado"]
    nueva = ConexionGeneral()
    kayako.estados_de_kayako(abrir=lambda: nueva, ahora=1000.0 + 1801)
    assert nueva.ejecutados                                                                   # after half an hour it asks again
    kayako._estados_cache.update(hora=0.0, lista=[])


def test_a_chosen_status_is_asked_alone_for_the_last_twenty_days_in_the_folder_department_and_in_the_budget_one():
    tiempo = __import__("time").time()
    con = ConexionGeneral()
    kayako.tickets_de_carpeta("instalaciones", abrir=lambda: con, estado="Cerrado")
    sql, params = con.ejecutados[0]
    assert "ticketstatustitle IN" in sql and "NOT IN" not in sql and params[:3] == (64, "Instalaciones", "Cerrado") and params[4] == 300      # only that status, the newest 300
    assert abs(params[3] - (tiempo - 20 * 86400)) < 120
    con = ConexionGeneral()
    kayako.tickets_de_carpeta("incidencias_masivas", abrir=lambda: con, estado="Cerrado")
    assert "NOT IN" not in con.ejecutados[0][0] and con.ejecutados[0][1][1:3] == ("Incidencias Masivas", "Cerrado")           # «Cerrado» is wanted here, although the old usual list left it out
    con = ConexionGeneral()
    kayako.tickets_del_presupuesto("Abierto", abrir=lambda: con)
    assert con.ejecutados[0][1][:3] == (64, "%Fibra%Optica%", "Abierto") and abs(con.ejecutados[0][1][3] - (tiempo - 20 * 86400)) < 120
    con = ConexionGeneral()
    kayako.tickets_del_presupuesto(kayako.TODOS, abrir=lambda: con)                                                             # every status: NOT IN a name no status has
    assert "ticketstatustitle NOT IN" in con.ejecutados[0][0] and con.ejecutados[0][1][2] == "__ningun_estado__"


def test_the_viewer_opens_on_abierto_checks_the_status_and_leaves_out_the_old_tickets(monkeypatch):
    from visor_rutas import presupuesto_visor
    from visor_rutas.ventana_web import Api
    api = Api()
    api._modo = "local"
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(presupuesto_visor, "presupuestos_por_ticket", lambda: {"nue-2": ["NUE-2_Cliente.xlsx"]})
    monkeypatch.setattr(kayako, "estados_de_kayako", lambda *a, **k: ["Abierto", "En Progreso", "Cerrado"])
    ahora = __import__("time").time()
    iso = lambda dias: __import__("datetime").datetime.fromtimestamp(ahora - dias * 86400).isoformat(timespec="seconds")
    nuevo = {**kayako.datos_del_ticket({**FILA, "id": 2, "ticket": "NUE-2", "estado": "Cerrado"}), "ultima_actividad": iso(3)}
    viejo = {**kayako.datos_del_ticket({**FILA, "id": 3, "ticket": "VIE-3", "estado": "Abierto"}), "ultima_actividad": iso(961)}
    pedido = {}
    monkeypatch.setattr(kayako, "tickets_del_presupuesto", lambda estado, *a, **k: pedido.update(presupuesto=estado) or [dict(nuevo), dict(viejo)])
    monkeypatch.setattr(kayako, "tickets_de_carpeta", lambda clave, *a, estado=None, **k: pedido.update(carpeta=(clave, estado)) or [dict(nuevo), dict(viejo)])
    r = api.tickets_pendientes()                                                                # no status chosen: «Abierto»
    assert r["ok"] and r["estado"] == "Abierto" and pedido["presupuesto"] == "Abierto"
    assert [t["ticket"] for t in r["tickets"]] == ["NUE-2"] and r["tickets"][0]["presupuestos"] == ["NUE-2_Cliente.xlsx"]      # the 961-day-old one is not shown, whatever its status
    r = api.tickets_pendientes("cerrado")                                                       # the case does not matter; it goes as Kayako writes it
    assert r["estado"] == "Cerrado" and pedido["presupuesto"] == "Cerrado" and [t["ticket"] for t in r["tickets"]] == ["NUE-2"]
    assert api.tickets_pendientes("*")["estado"] == "*" and pedido["presupuesto"] == "*" and api.tickets_pendientes("Todos")["estado"] == "*"
    r = api.tickets_carpeta("instalaciones")
    assert r["ok"] and r["estado"] == "Abierto" and pedido["carpeta"] == ("instalaciones", "Abierto") and [t["ticket"] for t in r["tickets"]] == ["NUE-2"] and r["tickets"][0]["pendiente"] is False
    assert api.tickets_carpeta("instalaciones", "Inventado")["ok"] is False and "no existe" in api.tickets_carpeta("instalaciones", "Inventado")["error"]
    assert api.tickets_pendientes("x" * 80)["ok"] is False
    assert api.ticket_estados() == {"ok": True, "estados": ["Abierto", "En Progreso", "Cerrado"]}


def test_the_attachments_of_a_ticket_are_listed_and_put_together_from_the_chunks_of_kayako():
    import base64
    con = ConexionGeneral()
    lista = kayako.adjuntos(501, abrir=lambda: con)
    assert [(a["nombre"], a["en_base"]) for a in lista] == [("Presupuesto_FO.pdf", True), ("foto.jpg", False)] and lista[0]["tamano"] == 120_000    # the second one is on Kayako's disk
    con = ConexionGeneral(permitido=False)
    with pytest.raises(KeyError):
        kayako.adjuntos(999, abrir=lambda: con)                                                # a ticket of another department is not reachable
    pdf = b"%PDF-1.4 un presupuesto " * 50
    mitad = len(pdf) // 2
    con = ConexionGeneral(trozos=[{"contents": base64.b64encode(pdf[:mitad]), "notbase64": 0}, {"contents": base64.b64encode(pdf[mitad:]).decode(), "notbase64": 0}])
    assert kayako.adjunto_contenido(501, 7, abrir=lambda: con) == ("Presupuesto_FO.pdf", pdf)
    con = ConexionGeneral(trozos=[{"contents": pdf, "notbase64": 1}])
    assert kayako.adjunto_contenido(501, 7, abrir=lambda: con)[1] == pdf                         # raw chunks too
    with pytest.raises(FileNotFoundError, match="disco"):
        kayako.adjunto_contenido(501, 7, abrir=lambda: ConexionGeneral(trozos=[]))
    with pytest.raises(KeyError):
        kayako.adjunto_contenido(501, 7, abrir=lambda: ConexionGeneral(permitido=False))
    with pytest.raises(KeyError):
        kayako.adjunto_contenido(501, 7, abrir=lambda: ConexionGeneral(adjunto=None))          # the file is not of that ticket
    with pytest.raises(ValueError, match="grande"):
        kayako.adjunto_contenido(501, 7, abrir=lambda: ConexionGeneral(adjunto={"attachmentid": 7, "filename": "x.pdf", "filesize": 30_000_000}))


def test_the_indicators_panel_reads_every_number_on_its_own_and_one_failing_does_not_take_the_rest_down():
    con = ConexionGeneral(cuenta=5, falla=["AVG("])                                            # this Kayako cannot give the mean time
    r = kayako.indicadores(abrir=lambda: con, ahora=1_800_000_000)
    assert r["abiertos_hoy"] == r["atendidos_ayer"] == r["pendientes"] == {"valor": 5} and r["sla_aprobado"] == {"valor": 5} and con.cerrada
    assert r["mttr_s"]["valor"] is None and "RuntimeError" in r["mttr_s"]["error"]            # only that tile has its reason
    assert r["por_estado"]["valor"] == [{"estado": "Abierto", "n": 12}, {"estado": "Cerrado", "n": 40}]
    assert r["por_especialista"]["valor"] == [{"nombre": "Jan Páramo", "n": 6}, {"nombre": "Hilario Medina", "n": 2}, {"nombre": "Sin asignar", "n": 1}]
    assert r["ventana_dias"] == 30
    # the budget department (and type when asked) in every query, the dates of today / yesterday as Unix numbers
    assert all("T.departmenttitle LIKE %s" in sql and "%Fibra%Optica%" in params for sql, params in con.ejecutados)
    ayer, hoy = [p for sql, p in con.ejecutados if "T.dateline >= %s AND T.dateline < %s" in sql][1][1:3], [p for sql, p in con.ejecutados if "T.dateline >= %s AND T.dateline < %s" in sql][0][1:3]
    assert hoy[1] - hoy[0] == 86400 and ayer[1] == hoy[0] and ayer[1] - ayer[0] == 86400


def test_the_diagnosis_says_which_columns_this_kayako_lacks_and_the_command_prints_it(monkeypatch, capsys):
    con = ConexionGeneral()
    r = kayako.diagnostico(abrir=lambda: con)
    assert "resolutiondateline" in r["faltan"]["swtickets"] and "resolutionduedateline" in r["faltan"]["swtickets"]          # what the fake lacks
    assert r["faltan"]["swattachments"] == ["filetype", "filesize", "dateline", "attachmenttype"] and "indicadores" in r
    for k in ("KAYAKO_DB_HOST", "KAYAKO_DB_USER", "KAYAKO_DB_PASSWORD"):
        monkeypatch.setenv(k, "")
    assert kayako.main([]) == 2 and "KAYAKO_DB_HOST" in capsys.readouterr().err
    monkeypatch.setenv("KAYAKO_DB_HOST", "10.0.0.5")
    monkeypatch.setenv("KAYAKO_DB_USER", "lector")
    monkeypatch.setenv("KAYAKO_DB_PASSWORD", "x")
    monkeypatch.setattr(kayako, "conectar", lambda: ConexionGeneral())
    monkeypatch.setattr(kayako, "diagnostico", lambda abrir=None: kayako.diagnostico.__wrapped__(abrir) if hasattr(kayako.diagnostico, "__wrapped__") else {"faltan": {"swtickets": ["resolutiondateline"]}, "indicadores": {"mttr_s": {"valor": None, "error": "X"}, "abiertos_hoy": {"valor": 3}}})
    assert kayako.main([]) == 0
    salida = capsys.readouterr().out
    assert "swtickets: ['resolutiondateline']" in salida and "mttr_s: NO SE PUDO -> X" in salida and "abiertos_hoy: bien" in salida
