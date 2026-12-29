"""Caídas en vivo desde Zabbix, fase 1 (visor_rutas/redes/zabbix.py): read-only (trigger.get «Unavailable by ICMP ping»), only the hosts named with a client
code, placed in the zone schema like «Caídas masivas», kept in redes.zabbix_caidas and in the live snapshot redes.caidas_vivo."""
import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_redes_caidas import VACIO, zona  # noqa: F401  (fixture)
from visor_rutas.redes import caidas, zabbix

TOKEN = "token-secreto-de-prueba-1234567890"
SISTEMA = {"id": None, "nombre": "Zabbix", "rol": "administrador", "borrado_en": None}


class Respuesta:
    def __init__(self, datos):
        self.datos = datos

    def raise_for_status(self):
        pass

    def json(self):
        return self.datos


def _trigger(triggerid, hostid, nombre, lastchange=1767000000):
    return {"triggerid": triggerid, "description": "Unavailable by ICMP ping", "lastchange": str(lastchange), "priority": "4",
            "hosts": [{"hostid": hostid, "host": nombre, "name": nombre}]}


def test_it_only_asks_zabbix_with_trigger_get_and_the_bearer_token():
    pedidos = []

    def post(url, json=None, headers=None, timeout=None):
        pedidos.append({"url": url, "json": json, "headers": headers})
        return Respuesta({"jsonrpc": "2.0", "result": [_trigger("11", "101", "C10001 Uno - ID111111"), _trigger("12", "102", "MGA-ENT-SW-MET-001")], "id": 1})

    r = zabbix.problemas("http://zbx/api_jsonrpc.php", TOKEN, "Unavailable by ICMP ping", post=post)
    assert [p["json"]["method"] for p in pedidos] == ["trigger.get"]
    params = pedidos[0]["json"]["params"]
    assert params["filter"] == {"value": 1} and params["search"] == {"description": "Unavailable by ICMP ping"} and params["monitored"] is True
    assert pedidos[0]["headers"]["Authorization"] == f"Bearer {TOKEN}" and "auth" not in pedidos[0]["json"]
    assert [(x["hostid"], x["nombre"]) for x in r] == [("101", "C10001 Uno - ID111111"), ("102", "MGA-ENT-SW-MET-001")]
    assert r[0]["desde"].startswith("2025-12-29")


def test_an_older_zabbix_gets_the_token_in_auth():
    pedidos = []

    def post(url, json=None, headers=None, timeout=None):
        pedidos.append({"json": json, "headers": headers})
        if "auth" not in json:
            return Respuesta({"jsonrpc": "2.0", "error": {"code": -32602, "message": "Invalid params.", "data": "Not authorised."}, "id": 1})
        return Respuesta({"jsonrpc": "2.0", "result": [], "id": 1})

    assert zabbix.problemas("http://zbx/api_jsonrpc.php", TOKEN, "Unavailable by ICMP ping", post=post) == []
    assert pedidos[1]["json"]["auth"] == TOKEN


def test_a_zabbix_error_never_shows_the_token():
    def post(url, json=None, headers=None, timeout=None):
        return Respuesta({"jsonrpc": "2.0", "error": {"code": -32500, "message": "Application error.", "data": f"bad token {TOKEN}"}, "id": 1})

    with pytest.raises(zabbix.ErrorZabbix) as e:
        zabbix.problemas("http://zbx/api_jsonrpc.php", TOKEN, "Unavailable by ICMP ping", post=post)
    assert TOKEN not in str(e.value)


def test_only_hosts_named_with_a_client_code_are_clients():
    filas = zabbix.filas_de_hosts([
        {"hostid": "1", "nombre": "C20810 Casa Pellas Chinandega ID245030 - INTER", "desde": "x"},
        {"hostid": "2", "nombre": "C25898- BANCO AVANZ - LEON", "desde": "x"},
        {"hostid": "3", "nombre": "MGA-ENT-SW-MET-001", "desde": "x"},
        {"hostid": "4", "nombre": "SRV-PDC", "desde": "x"},
        {"hostid": "5", "nombre": "ASR920-INISER-SW-ACCESO", "desde": "x"}])
    assert [(f["clave"], f["codigo"], f["id_servicio"]) for f in filas] == [("1", "C20810", "ID245030"), ("2", "C25898", None)]
    assert filas[1]["nombre"] == "BANCO AVANZ - LEON" and filas[0]["host"] == "C20810 Casa Pellas Chinandega ID245030 - INTER"


def test_wireless_hosts_are_not_fibre_clients_even_with_a_code():
    filas = zabbix.filas_de_hosts([
        {"hostid": "13056", "nombre": "C90020-PBE-CLIENTE-J", "desde": "x"},
        {"hostid": "13057", "nombre": "PTMP-PBE500-90021-AIRPAK-SITIO-K", "desde": "x"},
        {"hostid": "13058", "nombre": "PBE-90022-CLIENTE-L", "desde": "x"},
        {"hostid": "13060", "nombre": "C90023-Cliente-M-Sede Norte", "desde": "x"},
        {"hostid": "13061", "nombre": "SU-90024-CLIENTE-N", "desde": "x"},
        {"hostid": "13062", "nombre": "C90025 Comercial Sur - SU sucursal", "desde": "x"},
        {"hostid": "13063", "nombre": "C90026-AIRPAK-SITIO-O", "desde": "x"}])
    assert [f["codigo"] for f in filas] == ["C90023", "C90025"]


def test_equipment_hosts_are_not_fibre_clients_either():
    # Jan 2026-12-29, from the real list: firewalls, access points, wifi, masters, radios and other spellings of the wireless links are equipment
    nombres = ["C90001-NANOSTATION_M3-AIRPACK_SITIO_A", "C90002-PBE5AC400ISO-CLIENTE-B", "C90003-PTP-PBE400ISO-CLIENTE-C-NODO",
               "C90004-PTP-NSEL-CLIENTE-D", "C90004-AP-CLIENTE-D", "C90004-WIFI-CLIENTE-D-SEDE", "C90005-MASTER--CLIENTE-E",
               "C90006-FGT100E-CLIENTE-F", "C90007-FGT60E-CLIENTE-G", "C90008 -FGT30E-CLIENTE-H", "C90009-FGT30E_CLIENTE_I",
               "C90010-CLIENTE_UNO", "C90011-Cliente Residencial Dos", "C90012 Empresa Tres Sociedad Anónima"]
    filas = zabbix.filas_de_hosts([{"hostid": str(i), "nombre": n, "desde": "x"} for i, n in enumerate(nombres)])
    assert [f["codigo"] for f in filas] == ["C90010", "C90011", "C90012"]


def test_outages_older_than_the_limit_are_left_out_and_counted(zona):
    con, admin, p, ids = zona
    con.execute("DELETE FROM redes.caidas_vivo; DELETE FROM redes.zabbix_caidas")
    from datetime import datetime, timedelta, timezone
    ahora = datetime.now(timezone.utc)
    nuevo = {"hostid": "101", "nombre": "C10001 Uno", "desde": (ahora - timedelta(hours=2)).isoformat()}
    viejo = {"hostid": "102", "nombre": "C10002 Dos", "desde": (ahora - timedelta(days=200)).isoformat()}
    vivo = zabbix.ciclo(con, SISTEMA, [nuevo, viejo], kmz=VACIO, max_dias=7)
    assert [c["codigo"] for c in vivo["clientes"]] == ["C10001"] and vivo["antiguos"] == 1 and vivo["max_dias"] == 7
    assert zabbix.caidas_en_vivo(con, admin)["antiguos"] == 1
    vivo = zabbix.ciclo(con, SISTEMA, [nuevo, viejo], kmz=VACIO, max_dias=0)    # 0: no limit
    assert sorted(c["codigo"] for c in vivo["clientes"]) == ["C10001", "C10002"] and vivo["antiguos"] == 0


def test_a_snapshot_of_an_older_version_is_recomputed_even_with_the_same_hosts(zona):
    # Jan saw no grey pins: the snapshot came from the previous version (without the houses) and the same hosts were still down
    con, admin, p, ids = zona
    con.execute("DELETE FROM redes.caidas_vivo")
    uno = {"hostid": "101", "nombre": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00"}
    zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)
    con.execute("UPDATE redes.caidas_vivo SET resultado = '{\"sospechosos\": [], \"clientes\": [], \"no_ubicados\": [], \"resumen\": \"viejo\"}'::jsonb")
    vivo = zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)
    assert [c["codigo"] for c in vivo["clientes"]] == ["C10001"] and vivo["formato"] == zabbix.FORMATO


def test_with_the_same_hosts_the_snapshot_is_still_recomputed_every_ten_minutes(zona):
    # the zone schemas change (a thread assigned to a client): the live map follows without waiting for the down hosts to change
    con, admin, p, ids = zona
    con.execute("DELETE FROM redes.caidas_vivo; DELETE FROM redes.caidas")
    uno = {"hostid": "101", "nombre": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00"}
    zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)
    con.execute("UPDATE redes.caidas_vivo SET resultado = jsonb_set(resultado, '{resumen}', '\"marca\"')")
    assert zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)["resumen"] == "marca"                  # recent: kept
    con.execute("UPDATE redes.caidas_vivo SET actualizado_en = now() - interval '20 minutes'")
    assert zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)["resumen"] == "1 de 1 ubicados"        # old: recomputed
    assert con.execute("SELECT count(*) AS n FROM redes.caidas").fetchone()["n"] == 1             # but not saved again: same hosts


def test_switched_on_reads_the_age_limit(monkeypatch):
    import config
    monkeypatch.setenv("ZABBIX_ACTIVO", "0")
    monkeypatch.delenv("ZABBIX_MAX_DIAS", raising=False)
    assert config.zabbix_desde_entorno()["max_dias"] == 7
    monkeypatch.setenv("ZABBIX_MAX_DIAS", "3")
    assert config.zabbix_desde_entorno()["max_dias"] == 3
    monkeypatch.setenv("ZABBIX_MAX_DIAS", "0")
    assert config.zabbix_desde_entorno()["max_dias"] == 0


def test_the_cycle_keeps_who_is_down_and_the_live_snapshot(zona):
    con, admin, p, ids = zona
    con.execute("DELETE FROM redes.caidas_vivo; DELETE FROM redes.zabbix_caidas; DELETE FROM redes.caidas")
    uno = {"hostid": "101", "nombre": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00"}
    dos = {"hostid": "102", "nombre": "C10002 Dos", "desde": "2026-12-29T10:01:00+00:00"}
    vivo = zabbix.ciclo(con, SISTEMA, [uno, dos], kmz=VACIO)
    assert [(s["texto"], s["nivel"]) for s in vivo["sospechosos"]] == [("MF A · SPL A", "rojo")]
    abiertas = con.execute("SELECT hostid, codigo FROM redes.zabbix_caidas WHERE hasta IS NULL ORDER BY hostid").fetchall()
    assert [(f["hostid"], f["codigo"]) for f in abiertas] == [("101", "C10001"), ("102", "C10002")]
    assert con.execute("SELECT count(*) AS n FROM redes.caidas WHERE lista LIKE '[Zabbix]%%'").fetchone()["n"] == 1

    vivo = zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)                        # C10002 came back
    assert [c["codigo"] for c in vivo["clientes"]] == ["C10001"] and vivo["sospechosos"][0]["nivel"] == "naranja"
    cerradas = con.execute("SELECT hostid FROM redes.zabbix_caidas WHERE hasta IS NOT NULL").fetchall()
    assert [f["hostid"] for f in cerradas] == ["102"]

    zabbix.ciclo(con, SISTEMA, [uno], kmz=VACIO)                               # nothing changed: no new saved snapshot
    assert con.execute("SELECT count(*) AS n FROM redes.caidas WHERE lista LIKE '[Zabbix]%%'").fetchone()["n"] == 2
    en_vivo = zabbix.caidas_en_vivo(con, admin)
    assert [c["codigo"] for c in en_vivo["clientes"]] == ["C10001"] and en_vivo["ultima_consulta_ok"] and en_vivo["error"] is None


def test_an_error_keeps_the_last_snapshot_and_says_so(zona):
    con, admin, p, ids = zona
    zabbix.ciclo(con, SISTEMA, [{"hostid": "101", "nombre": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00"}], kmz=VACIO)
    zabbix.marcar_error(con, "Zabbix no responde")
    en_vivo = zabbix.caidas_en_vivo(con, admin)
    assert [c["codigo"] for c in en_vivo["clientes"]] == ["C10001"] and en_vivo["error"] == "Zabbix no responde"


def test_with_nothing_yet_the_live_view_is_empty(con_redes, monkeypatch):
    monkeypatch.setenv("ZABBIX_ACTIVO", "0")
    con_redes.execute("DELETE FROM redes.caidas_vivo")
    en_vivo = zabbix.caidas_en_vivo(con_redes, SISTEMA)
    assert en_vivo["activo"] is False and en_vivo["clientes"] == [] and en_vivo["sospechosos"] == []


def test_switched_on_without_url_or_token_refuses_to_start(monkeypatch):
    import config
    monkeypatch.setenv("ZABBIX_ACTIVO", "1")
    monkeypatch.delenv("ZABBIX_TOKEN", raising=False)
    monkeypatch.setenv("ZABBIX_URL", "http://zbx/api_jsonrpc.php")
    with pytest.raises(RuntimeError, match="ZABBIX_TOKEN"):
        config.zabbix_desde_entorno()
    monkeypatch.setenv("ZABBIX_ACTIVO", "0")
    assert config.zabbix_desde_entorno()["activo"] is False


def test_switched_off_no_thread_starts():
    assert zabbix.arrancar({"activo": False}, lambda f: None) is None


def test_the_thread_asks_runs_the_cycle_and_stops(zona, monkeypatch):
    con, admin, p, ids = zona
    con.execute("DELETE FROM redes.caidas_vivo")
    monkeypatch.setattr(zabbix.lienzo, "conexion_kmz", lambda: VACIO)
    preguntas = []

    def consultar(url, token, trigger):
        preguntas.append((url, trigger))
        return [{"hostid": "101", "nombre": "C10001 Uno", "desde": "2026-12-29T10:00:00+00:00"}]

    cfg = {"activo": True, "url": "http://zbx/api_jsonrpc.php", "token": TOKEN, "intervalo_s": 3600, "trigger": "Unavailable by ICMP ping"}
    hilo = zabbix.arrancar(cfg, lambda f: f(con), consultar=consultar)
    import time
    for _ in range(200):
        if con.execute("SELECT 1 FROM redes.caidas_vivo WHERE id = 1").fetchone():
            break
        time.sleep(0.1)
    zabbix.detener()
    hilo.join(timeout=10)
    assert not hilo.is_alive() and preguntas == [("http://zbx/api_jsonrpc.php", "Unavailable by ICMP ping")]
    assert [c["codigo"] for c in zabbix.caidas_en_vivo(con, admin)["clientes"]] == ["C10001"]


def test_a_failed_question_is_kept_as_the_error_without_the_token(zona):
    con, admin, p, ids = zona

    def consultar(url, token, trigger):
        raise zabbix.ErrorZabbix("Zabbix no responde (ConnectionError: ...)")

    zabbix.una_vez({"url": "u", "token": TOKEN, "trigger": "t"}, lambda f: f(con), consultar=consultar)
    error = zabbix.caidas_en_vivo(con, admin)["error"]
    assert error.startswith("Zabbix no responde") and TOKEN not in error
