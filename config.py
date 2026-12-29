"""Environment variables, logging setup and business-rule loading."""
import logging
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Reasonable bounding box for Nicaragua (with a small margin).
NI_LAT_MIN, NI_LAT_MAX = 10.7, 15.1
NI_LON_MIN, NI_LON_MAX = -87.8, -82.5


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    api_host: str
    api_port: int
    log_level: str
    request_timeout_seconds: float
    output_retention_days: int
    google_api_key: str
    service_api_key: str                  # X-API-Key of n8n; required only when the n8n API is switched on
    template_path: Path
    output_dir: Path
    rules_path: Path
    log_file: Path
    n8n_api_activa: bool = False          # N8N_API_ACTIVA: the endpoints /presupuesto*, /origen answer only when it is on (off by default: n8n is stopped)
    campo_url_publica: str = ""   # HTTPS address of the field app once there is a certificate (phase 8), e.g. https://presupuestos.empresa.com; only informative (log, /visor/campo/config)
    libreoffice_path: str = ""   # empty: autodetect soffice (recalc.find_soffice)
    red_fibra_db: Path = BASE_DIR / "red_fibra" / "red_fibra.db"   # Visio SQLite (fallback)
    ruta_fusion_xlsx: Path = BASE_DIR / "datos" / "rutas_de_fusion" / "RUTA DE FUSION - Copia.xlsx"   # workbook of fusion routes (the viewer adds a strip)
    # Visio network in PostgreSQL (schema red_fibra). Empty VISIO_DB_NAME disables it.
    visio_db_host: str = "localhost"
    visio_db_port: int = 5432
    visio_db_name: str = ""
    visio_db_user: str = ""
    visio_db_password: str = ""
    radio_busqueda_m: float = 2000.0
    zabbix_activo: bool = False          # ZABBIX_ACTIVO: the live outages read from Zabbix (read-only, phase 1); off by default
    zabbix_url: str = ""                 # ZABBIX_URL: http://<zabbix>/api_jsonrpc.php
    zabbix_token: str = ""               # ZABBIX_TOKEN: API token of a read-only Zabbix user (never logged)
    zabbix_intervalo_s: int = 60
    zabbix_trigger: str = "Unavailable by ICMP ping"
    zabbix_max_dias: int = 7
    max_candidatos: int = 5


def zabbix_desde_entorno() -> dict[str, Any]:
    """The Zabbix settings of the live outages (visor_rutas/redes/zabbix.py). ZABBIX_ACTIVO=1 without ZABBIX_URL or ZABBIX_TOKEN: the service does not start."""
    activo = os.getenv("ZABBIX_ACTIVO", "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")
    url = os.getenv("ZABBIX_URL", "").strip()
    token = os.getenv("ZABBIX_TOKEN", "").strip()
    if activo:
        faltan = [n for n, v in (("ZABBIX_URL", url), ("ZABBIX_TOKEN", token)) if not v]
        if faltan:
            raise RuntimeError(f"ZABBIX_ACTIVO=1 needs {' and '.join(faltan)} (the API address http://<zabbix>/api_jsonrpc.php and a read-only API token)")
    try:
        intervalo = max(30, int(os.getenv("ZABBIX_INTERVALO_S", "60") or 60))
    except ValueError:
        raise RuntimeError("Environment variable ZABBIX_INTERVALO_S must be a whole number of seconds")
    try:
        max_dias = max(0, int(os.getenv("ZABBIX_MAX_DIAS", "7") or 7))      # problems open longer than this are left out (0: no limit)
    except ValueError:
        raise RuntimeError("Environment variable ZABBIX_MAX_DIAS must be a whole number of days (0: no limit)")
    return {"activo": activo, "url": url, "token": token, "intervalo_s": intervalo, "max_dias": max_dias,
            "trigger": os.getenv("ZABBIX_TRIGGER", "").strip() or "Unavailable by ICMP ping"}


def _require(name: str) -> str:
    """Return a mandatory env var or fail fast with a clear message."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def _path(name: str, default: str) -> Path:
    """Read a path env var; relative paths are resolved from the project folder."""
    p = Path(os.getenv(name, default))
    return p if p.is_absolute() else BASE_DIR / p


def _int_setting(name: str, default: str, *, minimum: int = 0) -> int:
    try:
        value = int(os.getenv(name, default))
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be an integer") from exc
    if value < minimum:
        raise RuntimeError(f"Environment variable {name} must be >= {minimum}")
    return value


def _float_setting(name: str, default: str, *, minimum: float = 0) -> float:
    try:
        value = float(os.getenv(name, default))
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be a number") from exc
    if not math.isfinite(value) or value <= minimum:
        raise RuntimeError(f"Environment variable {name} must be > {minimum}")
    return value


@lru_cache
def get_settings() -> Settings:
    """Load settings once from the environment (.env is loaded above)."""
    log_level = os.getenv("LOG_LEVEL", "INFO").upper()
    if not isinstance(getattr(logging, log_level, None), int):
        raise RuntimeError("Environment variable LOG_LEVEL must be a valid logging level")
    api_port = _int_setting("API_PORT", "5730", minimum=1)
    if api_port > 65535:
        raise RuntimeError("Environment variable API_PORT must be <= 65535")
    db_port = _int_setting("DB_PORT", _require("DB_PORT"), minimum=1)
    if db_port > 65535:
        raise RuntimeError("Environment variable DB_PORT must be <= 65535")
    api_host = os.getenv("API_HOST", "127.0.0.1").strip()
    if not api_host:
        raise RuntimeError("Environment variable API_HOST must not be empty")
    n8n_activa = os.getenv("N8N_API_ACTIVA", "").strip().lower() in ("1", "true", "si", "sí", "yes", "on")
    service_api_key = os.getenv("SERVICE_API_KEY", "").strip()
    if n8n_activa and not service_api_key:
        raise RuntimeError("N8N_API_ACTIVA=1 needs SERVICE_API_KEY (a long random value: "
                           "python -c \"import secrets; print(secrets.token_urlsafe(32))\")")
    zbx = zabbix_desde_entorno()
    return Settings(
        db_host=_require("DB_HOST"),
        db_port=db_port,
        db_name=_require("DB_NAME"),
        db_user=_require("DB_USER"),
        db_password=_require("DB_PASSWORD"),
        google_api_key=_require("GOOGLE_API_KEY"),
        service_api_key=service_api_key,
        n8n_api_activa=n8n_activa,
        template_path=_path("TEMPLATE_PATH", "templates/Plantilla.xlsx"),
        output_dir=_path("OUTPUT_DIR", "output"),
        rules_path=_path("RULES_PATH", "business_rules.yaml"),
        log_file=_path("LOG_FILE", "logs/service.log"),
        api_host=api_host,
        api_port=api_port,
        log_level=log_level,
        request_timeout_seconds=_float_setting("REQUEST_TIMEOUT_SECONDS", "60"),
        output_retention_days=_int_setting("OUTPUT_RETENTION_DAYS", "30"),
        campo_url_publica=os.getenv("CAMPO_URL_PUBLICA", "").strip().rstrip("/"),
        libreoffice_path=os.getenv("LIBREOFFICE_PATH", "").strip(),
        red_fibra_db=_path("RED_FIBRA_DB", "red_fibra/red_fibra.db"),
        ruta_fusion_xlsx=_path("RUTA_FUSION_XLSX", "datos/rutas_de_fusion/RUTA DE FUSION - Copia.xlsx"),
        visio_db_host=os.getenv("VISIO_DB_HOST", "localhost").strip() or "localhost",
        visio_db_port=_int_setting("VISIO_DB_PORT", "5432", minimum=1),
        visio_db_name=os.getenv("VISIO_DB_NAME", "").strip(),
        visio_db_user=os.getenv("VISIO_DB_USER", "").strip(),
        visio_db_password=os.getenv("VISIO_DB_PASSWORD", ""),
        radio_busqueda_m=_float_setting("RADIO_BUSQUEDA_M", "2000"),
        max_candidatos=_int_setting("MAX_CANDIDATOS", "5", minimum=1),
        zabbix_activo=zbx["activo"],
        zabbix_url=zbx["url"],
        zabbix_token=zbx["token"],
        zabbix_intervalo_s=zbx["intervalo_s"],
        zabbix_trigger=zbx["trigger"],
        zabbix_max_dias=zbx["max_dias"],
    )


def load_rules(path: Path) -> dict[str, Any]:
    """Read the business rules YAML file. Called per request so edits apply
    without touching code (restart not even required)."""
    with open(path, "r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


_logging_ready = False


def setup_logging(log_file: Path, log_level: str = "INFO") -> None:
    """Log to console and to a rotating file (5 MB x 3 backups). Idempotent."""
    global _logging_ready
    if _logging_ready:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    file_h = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    console_h = logging.StreamHandler()
    for h in (file_h, console_h):
        h.setFormatter(fmt)
    root = logging.getLogger()
    level = getattr(logging, log_level, None)
    if not isinstance(level, int):
        raise RuntimeError("Environment variable LOG_LEVEL must be a valid logging level")
    root.setLevel(level)
    root.addHandler(file_h)
    root.addHandler(console_h)
    _logging_ready = True
