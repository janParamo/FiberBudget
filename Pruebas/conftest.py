"""Fixtures shared by every test of the folder."""
import pytest


@pytest.fixture(autouse=True)
def _api_de_n8n_encendida(monkeypatch):
    """The n8n API is off by default (N8N_API_ACTIVA); the tests of those endpoints run with it on, and test_n8n_apagada.py tests the default."""
    monkeypatch.setenv("N8N_API_ACTIVA", "1")
    monkeypatch.setenv("SERVICE_API_KEY", "secret-con-largo-suficiente-123")


@pytest.fixture(autouse=True)
def _mfa_apagado(monkeypatch):
    """The older tests log in with a password only: MFA is off for them (MFA_HABILITADO=0). test_mfa*.py turn it on for themselves; the default of the app is ON."""
    monkeypatch.setenv("MFA_HABILITADO", "0")


@pytest.fixture(autouse=True)
def _sin_pozos_reales(monkeypatch, request):
    """The route's wells come from PostGIS (red_puntos): no test asks the real database for them. Tests of the wells replace this."""
    if "pozos_reales" in request.keywords:
        return
    try:
        import db
    except Exception:                                               # noqa: BLE001 - a test that cannot import db does not need the patch
        return
    monkeypatch.setattr(db, "find_pozos_near_route", lambda *a, **k: [])


@pytest.fixture(autouse=True)
def _sin_lineas_reales(monkeypatch, request):
    """The fibre lines that guide the routes (ruta_red) and the KMZ nodes (Metro) come from PostGIS: no test asks the real database for them.
    Tests of those replace these."""
    if "lineas_reales" in request.keywords:
        return
    try:
        import db
    except Exception:                                               # noqa: BLE001
        return
    monkeypatch.setattr(db, "find_lineas_en_caja", lambda *a, **k: [])
    monkeypatch.setattr(db, "find_nearest_nodo", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _sin_guardar_splitters(monkeypatch, request):
    """Generating a route stores the splitters it read in the redes database: no test writes to the real one (tests of that module replace this)."""
    if "guardar_splitters" in request.keywords:
        return
    try:
        from visor_rutas import splitters_diagrama
    except Exception:                                               # noqa: BLE001
        return
    monkeypatch.setattr(splitters_diagrama, "guardar_en_redes", lambda splitters: {})


@pytest.fixture(autouse=True)
def _respaldos_en_carpeta_temporal(monkeypatch, tmp_path_factory):
    """The .env points the backups to a real folder (the user's Respaldos): no test writes there (a test can still set its own folder)."""
    monkeypatch.setenv("REDES_RESPALDOS_DIR", str(tmp_path_factory.mktemp("respaldos_pruebas")))
    monkeypatch.delenv("REDES_RESPALDOS_CONSERVAR", raising=False)


@pytest.fixture(autouse=True)
def _sin_almacen_real(monkeypatch, request):
    """The files store (redes.almacen_archivos) lives in the real Presupuesto_visio: no test writes there. Tests of the store use the `almacen_pruebas` fixture."""
    if "almacen_pruebas" in request.fixturenames:
        return
    try:
        from visor_rutas import almacen_archivos
    except Exception:                                               # noqa: BLE001
        return
    monkeypatch.setattr(almacen_archivos, "ACTIVO", False)


@pytest.fixture(autouse=True)
def _sin_reenlazar_real(monkeypatch):
    """When the importer of diagrams ends, the app re-links the migrated mufas on the REAL database: no test touches it."""
    try:
        from visor_rutas.redes import vincular_visio
    except Exception:                                               # noqa: BLE001
        return
    monkeypatch.setattr(vincular_visio, "reenlazar_tras_importar", lambda: None)


@pytest.fixture(autouse=True)
def _sin_reenlazar_kmz_real(monkeypatch):
    """After a KMZ synchronization the app links the cables again in the background on the REAL databases: no test does."""
    try:
        from visor_rutas.redes import enlace_kmz
    except Exception:                                               # noqa: BLE001
        return
    monkeypatch.setattr(enlace_kmz, "reenlazar_en_fondo", lambda: None)


# ----------------------------------------------------------------------------- the tests that open the page in Edge are the heavy ones
def pytest_configure(config):
    config.addinivalue_line("markers", "pagina: abre el visor en Edge sin ventana (lenta); -m \"not pagina\" corre solo la parte rápida")


def pytest_collection_modifyitems(config, items):
    for item in items:
        if "pagina" in item.path.name or "pagina_edge" in getattr(item, "fixturenames", ()) or "arnes_pagina" in getattr(item.module, "__dict__", {}).get("__name__", ""):
            item.add_marker("pagina")
        elif any(hasattr(item.module, n) for n in ("pagina_edge", "ruta_edge", "hay_edge")):   # opens Edge itself (test_web_navegador, test_campo_pwa…)
            item.add_marker("pagina")
