"""/visor/* (visor_api.py) and the remote viewer (visor_rutas/remoto.py, Api in remote mode).

The remote viewer must get exactly what the local viewer computes, through the API, with its own
keys (never SERVICE_API_KEY), an hourly limit, and files only from output/visor.
"""
import importlib
import json
import logging
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from make_sample_template import create_template

CLAVES = "jan:clave-jan,maria:clave-maria"
JAN = {"X-Visor-Key": "clave-jan"}
LAT, LON = 12.1364, -86.2514
CAMPOS = {"ticket_id": "", "coordenada": f"{LAT}, {LON}", "client_name": "Cliente Remoto", "client_code": "C9",
          "sales_exec": "Ana", "contact_name": "", "contact_phone": "5880", "service_type": "Empresarial",
          "medium": "FO", "bandwidth": "50 Mbps", "technology": "auto", "odf_rack_ports": "ninguno", "raw_comment": ""}


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    template = tmp_path / "t.xlsx"
    create_template(template)
    env = {"DB_HOST": "x", "DB_PORT": "5432", "DB_NAME": "x", "DB_USER": "x", "DB_PASSWORD": "x",
           "GOOGLE_API_KEY": "x", "SERVICE_API_KEY": "secret",
           "TEMPLATE_PATH": str(template), "OUTPUT_DIR": str(tmp_path / "out"),
           "LOG_FILE": str(tmp_path / "log.txt"), "RED_FIBRA_DB": str(tmp_path / "missing.db"),
           "VISIO_DB_NAME": "", "RULES_PATH": os.path.join(os.path.dirname(__file__), "..", "business_rules.yaml"), "RUTA_FUSION_XLSX": str(tmp_path / "no_hay_libro_de_fusion.xlsx"),
           "VISOR_API_KEYS": CLAVES, "VISOR_RATE_LIMIT_PER_HOUR": "60"}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import config
    config.get_settings.cache_clear()
    import main
    importlib.reload(main)
    import visor_api
    visor_api.reiniciar()
    seg = main.db.Segment(id=7, tipo="mufa", lat=12.13, lon=-86.25, distance_m=120.0, is_mufa=True, nombre="MF PRUEBA")
    llamadas = {"google": 0}

    def get_route(origin, destination):
        llamadas["google"] += 1
        return main.routing.Route(distance_m=1850.0, duration_s=300.0,
                                  points=[(12.13, -86.25), (12.14, -86.25), (LAT, LON)])

    monkeypatch.setattr(main.db, "check_connection", lambda: None)
    monkeypatch.setattr(main.db, "find_nearest_connection_point", lambda *a, **k: seg)
    monkeypatch.setattr(main.db, "find_connection_candidates", lambda *a, **k: [])
    monkeypatch.setattr(main.db, "find_mufas_near_route", lambda *a, **k: [])
    monkeypatch.setattr(main.db, "find_point_coords", lambda ids: {})
    monkeypatch.setattr(main.db, "find_upstream_mufa_chain",
                        lambda mufa_id, nombre, *a, **k: [main.db.ChainMufa(mufa_id, nombre)])
    monkeypatch.setattr(main.db, "find_existing_poles_near_route", lambda *a, **k: [
        main.db.ExistingPole(id=8, lat=12.135, lon=-86.25, route_position_m=50.0)])
    monkeypatch.setattr(main.routing, "get_route", get_route)
    monkeypatch.setattr(main.recalc, "find_soffice", lambda *a, **k: None)
    monkeypatch.setattr(main.mapa_ruta, "generar_mapa_ruta", lambda *a, **k: None)
    yield main, visor_api, TestClient(main.app), tmp_path / "out", llamadas
    visor_api.reiniciar()


# --------------------------------------------------------------------------- autenticación







# --------------------------------------------------------------------------- mismos resultados















# --------------------------------------------------------------------------- límite y archivos







def test_presupuesto_endpoint_for_n8n_is_unchanged(entorno):
    main, _, cliente, salida, _ = entorno
    body = {"ticket_id": "T-1", "client_name": "Cliente", "client_code": "C1", "sales_exec": "Ana",
            "contact_name": "R", "contact_phone": "1", "raw_comment": "x", "latitude": LAT, "longitude": LON,
            "service_type": "Empresarial", "medium": "FO", "bandwidth": "50 Mbps"}
    respuesta = cliente.post("/presupuesto", json=body, headers={"X-API-Key": "secret"})
    assert respuesta.status_code == 200 and respuesta.json()["status"] == "ok"
    assert list(json.loads((salida / "budget_index.json").read_text(encoding="utf-8"))) == ["T-1"]




# --------------------------------------------------------------------------- cliente remoto
