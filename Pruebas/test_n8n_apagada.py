"""La API de n8n (fase 6): apagada por defecto (404 como si no existiera) y, con N8N_API_ACTIVA=1, protegida por la clave X-API-Key. n8n está detenido por ahora: se reactiva
con la bandera y apuntando a http://<IP del servidor>:5730. La interfaz web no la usa."""
import importlib
import os

import pytest
from fastapi.testclient import TestClient

from make_sample_template import create_template

BODY = {"ticket_id": "T-1", "client_name": "Cliente", "client_code": "C1", "sales_exec": "Ana", "contact_name": "Roxana", "contact_phone": "5880",
        "raw_comment": "", "latitude": 12.1364, "longitude": -86.2514, "service_type": "internet", "medium": "fibra", "bandwidth": "100 Mbps"}


def _app(tmp_path, monkeypatch, **env):
    template = tmp_path / "t.xlsx"
    create_template(template)
    base = {"DB_HOST": "x", "DB_PORT": "5432", "DB_NAME": "x", "DB_USER": "x", "DB_PASSWORD": "x", "GOOGLE_API_KEY": "x", "TEMPLATE_PATH": str(template),
            "OUTPUT_DIR": str(tmp_path / "out"), "LOG_FILE": str(tmp_path / "log.txt"), "RED_FIBRA_DB": str(tmp_path / "missing.db"), "VISIO_DB_NAME": "",
            "RULES_PATH": os.path.join(os.path.dirname(__file__), "..", "business_rules.yaml")}
    for k, v in {**base, **env}.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    import config
    config.get_settings.cache_clear()
    import main
    importlib.reload(main)
    monkeypatch.setattr(main.db, "check_connection", lambda: None)
    return main, TestClient(main.app)


ENDPOINTS = (("post", "/presupuesto"), ("get", "/origen?latitude=12.1&longitude=-86.2"), ("get", "/presupuesto/abc/excel"), ("get", "/presupuesto/abc/pdf"))


def test_by_default_the_n8n_endpoints_do_not_exist_even_with_the_right_key(tmp_path, monkeypatch):
    main, c = _app(tmp_path, monkeypatch, N8N_API_ACTIVA=None, SERVICE_API_KEY="clave-de-n8n-larga-1234567890")
    assert main.settings.n8n_api_activa is False
    for metodo, ruta in ENDPOINTS:
        for cabeceras in ({}, {"X-API-Key": "clave-de-n8n-larga-1234567890"}):
            r = getattr(c, metodo)(ruta, headers=cabeceras, **({"json": BODY} if metodo == "post" else {}))
            assert r.status_code == 404, (ruta, cabeceras)
    assert c.get("/health").status_code == 200                                                    # the health check of the service stays


def test_the_service_starts_without_a_key_while_n8n_is_off_and_refuses_to_start_on_without_one(tmp_path, monkeypatch):
    main, c = _app(tmp_path, monkeypatch, N8N_API_ACTIVA=None, SERVICE_API_KEY=None)
    assert main.settings.service_api_key == "" and c.get("/health").status_code == 200
    with pytest.raises(RuntimeError, match="N8N_API_ACTIVA=1 needs SERVICE_API_KEY"):
        _app(tmp_path, monkeypatch, N8N_API_ACTIVA="1", SERVICE_API_KEY=None)


def test_switched_on_it_needs_the_key_in_the_header(tmp_path, monkeypatch):
    main, c = _app(tmp_path, monkeypatch, N8N_API_ACTIVA="1", SERVICE_API_KEY="clave-de-n8n-larga-1234567890")
    assert main.settings.n8n_api_activa is True
    for metodo, ruta in ENDPOINTS:
        kw = {"json": BODY} if metodo == "post" else {}
        assert getattr(c, metodo)(ruta, **kw).status_code == 401                                  # no key
        assert getattr(c, metodo)(ruta, headers={"X-API-Key": "otra-clave"}, **kw).status_code == 401
    assert c.get("/presupuesto/0123456789abcdef0123456789abcdef/excel", headers={"X-API-Key": "clave-de-n8n-larga-1234567890"}).status_code == 404       # the key passes: this one just does not exist
    assert c.get("/origen", headers={"X-API-Key": "clave-de-n8n-larga-1234567890"}).status_code == 422                          # the key passes: the coordinates are missing


def test_the_n8n_endpoints_never_ask_for_the_web_session_and_the_web_session_never_opens_them(tmp_path, monkeypatch):
    main, c = _app(tmp_path, monkeypatch, N8N_API_ACTIVA="1", SERVICE_API_KEY="clave-de-n8n-larga-1234567890")
    r = c.post("/presupuesto", json=BODY)                                                         # no cookie: the answer is the key's, not «Inicie sesión»
    assert r.status_code == 401 and r.json()["error"] == "unauthorized" and "Invalid or missing X-API-Key" in r.text
    c.cookies.set("fb_sesion", "cualquier-cosa")
    assert c.post("/presupuesto", json=BODY).status_code == 401                                    # a cookie is not a key


def test_the_documentation_of_the_flag_is_in_the_templates():
    raiz = os.path.join(os.path.dirname(__file__), "..")
    for archivo in (".env.example", os.path.join("docker", "env.ejemplo")):
        texto = open(os.path.join(raiz, archivo), encoding="utf-8").read()
        assert "N8N_API_ACTIVA=" in texto, archivo
