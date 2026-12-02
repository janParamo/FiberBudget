"""Despliegue en la VM (fase 7): lo que se puede comprobar sin la VM. El compose publica solo el puerto de la aplicación (80) y nunca PostgreSQL, los logs rotan, hay límites de memoria, los scripts
(respaldo diario de 7 días y actualizar.sh) funcionan (con un `docker` de mentira), nada del código ni de la configuración trae IPs, contraseñas o rutas de Windows, y no
queda nada de ngrok ni de Cloudflare."""
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[1]
BASH = shutil.which("bash")


def _compose() -> dict:
    return yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- compose y Dockerfile
def test_only_the_port_of_the_app_is_published_and_it_is_never_the_ssh_one_and_never_postgresql():
    servicios = _compose()["services"]
    assert servicios["app"]["ports"] == ["${ESCUCHAR_EN:-0.0.0.0}:${PUERTO:-80}:5730"]          # outside: 80 (the 5730 of the host is the SSH); inside the container: 5730
    assert "PUERTO=80" in (RAIZ / "docker" / "env.ejemplo").read_text(encoding="utf-8")
    assert "ports" not in servicios["db"]                                    # Docker skips ufw: PostgreSQL publishes nothing (the line to open it stays commented)
    texto = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    assert not re.search(r"^\s*ports:.*5432", texto, re.M) and re.search(r"^\s*#\s*ports: \[\"127\.0\.0\.1:5432:5432\"\]", texto, re.M)
    assert servicios["caddy"]["ports"] == ["${HTTPS_ESCUCHAR_EN:-0.0.0.0}:80:80", "${HTTPS_ESCUCHAR_EN:-0.0.0.0}:443:443"]               # only with --profile https (phase 8)
    assert servicios["caddy"]["profiles"] == ["https"] and servicios["db"]["profiles"] == ["db"]


def test_the_internal_https_is_ready_and_points_to_the_right_port():
    caddy = (RAIZ / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy app:5730" in caddy and "tls internal" in caddy and "{$DOMINIO}" in caddy and "flush_interval -1" in caddy      # SSE goes out at once
    assert "8000" not in caddy
    script = (RAIZ / "herramientas" / "https_confianza.sh").read_bytes()
    assert script.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in script and b"certutil -user -addstore Root" in script        # no administrator needed on the PC
    compose = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    assert "${HTTPS_ESCUCHAR_EN:-0.0.0.0}:443:443" in compose


def test_every_service_rotates_its_docker_logs_and_has_a_memory_limit():
    for nombre, servicio in _compose()["services"].items():
        opciones = servicio["logging"]["options"]
        assert servicio["logging"]["driver"] == "json-file" and opciones["max-size"] and opciones["max-file"], nombre
        assert servicio["mem_limit"], nombre
    assert _compose()["services"]["app"]["restart"] == "unless-stopped" and _compose()["services"]["db"]["restart"] == "unless-stopped"


def test_the_image_listens_on_5730_with_one_process_and_checks_its_health():
    docker = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert "API_PORT=5730" in docker and "EXPOSE 5730" in docker and '"--port", "5730"' in docker and "127.0.0.1:5730/health" in docker
    assert '"--workers", "1"' in docker                                      # one process (the ticket index and the live notices do not allow several); threads serve the people
    assert "uvicorn" in docker and "reload" not in docker                    # a production server, not the development one


def test_nothing_is_left_of_ngrok_or_cloudflare_in_the_deployment_files():
    for archivo in ("docker-compose.yml", "Dockerfile", ".env.example", "docker/env.ejemplo", "requirements.txt", "requirements-servicio.txt", "start_service.bat", "actualizar.sh",
                    "herramientas/respaldo_diario.sh", "config.py", "main.py"):
        texto = (RAIZ / archivo).read_text(encoding="utf-8").lower()
        assert "ngrok" not in texto, archivo
        assert "cloudflare" not in texto or archivo == ".gitignore", archivo


def test_the_requirements_have_what_the_web_version_needs():
    for archivo in ("requirements.txt", "requirements-servicio.txt"):
        texto = (RAIZ / archivo).read_text(encoding="utf-8")
        assert "argon2-cffi" in texto and "psycopg-pool" in texto and "uvicorn" in texto, archivo


def test_the_templates_of_the_configuration_carry_no_secret_ip_or_windows_path():
    for archivo in (".env.example", "docker/env.ejemplo"):
        for numero, linea in enumerate((RAIZ / archivo).read_text(encoding="utf-8").splitlines(), 1):
            if linea.lstrip().startswith("#") or "=" not in linea:
                continue
            clave, valor = linea.split("=", 1)
            assert not re.search(r"[A-Za-z]:\\", valor), f"{archivo}:{numero} ruta de Windows"
            assert not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", valor.strip()) or valor.strip() in ("127.0.0.1", "0.0.0.0"), f"{archivo}:{numero} IP escrita"
            if re.search(r"(PASSWORD|API_KEY|SECRET|TOKEN)$", clave.strip()):
                assert valor.strip() in ("", "CAMBIAR", "replace_me", "your-key-here") or "<" in valor, f"{archivo}:{numero} {clave} trae un valor"
    # the port and the host come from the .env
    assert "API_HOST" in (RAIZ / ".env.example").read_text(encoding="utf-8") and "API_PORT=5730" in (RAIZ / ".env.example").read_text(encoding="utf-8")


def test_the_code_has_no_address_or_windows_folder_of_the_company_written_in_it():
    permitido = {"herramientas/comprobar_libreoffice.py"}                                                  # it names the Windows path of LibreOffice only as an example in its help
    for ruta in list(RAIZ.glob("*.py")) + list((RAIZ / "visor_rutas").rglob("*.py")) + list((RAIZ / "herramientas").glob("*.py")) + list((RAIZ / "red_fibra").glob("*.py")):
        relativa = ruta.relative_to(RAIZ).as_posix()
        if relativa in permitido:
            continue
        texto = ruta.read_text(encoding="utf-8", errors="replace")
        assert not re.search(r"10\.0\.40\.\d+", texto), relativa
        assert not re.search(r"[A-Za-z]:\\\\?Users", texto) and "jgutierrez\\" not in texto, relativa
        assert "Program Files" not in texto, relativa


# --------------------------------------------------------------------------- los scripts
@pytest.mark.parametrize("script", ["actualizar.sh", "herramientas/respaldo_diario.sh"])
def test_the_scripts_are_valid_bash_with_unix_line_endings(script):
    crudo = (RAIZ / script).read_bytes()
    assert crudo.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in crudo and b"set -euo pipefail" in crudo
    if BASH:
        r = subprocess.run([BASH, "-n", str(RAIZ / script)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    assert "eol=lf" in (RAIZ / ".gitattributes").read_text(encoding="utf-8")


@pytest.fixture
def falso_docker(tmp_path):
    """A `docker` and a `flock` that do what the VM's do, for the script to run here: pg_dump writes a line, pg_restore --list reads it and passes unless the dump says BAD."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "docker").write_text("""#!/usr/bin/env bash
# docker compose ps --status running --services | exec -T db pg_dump ... | exec -T db pg_restore --list
args="$*"
case "$args" in
  *"ps --status running --services"*) [ -n "${FALSO_SIN_DB:-}" ] || echo db ;;
  *pg_dump*) base="${args##* }"; if [ -n "${FALSO_DUMP_VACIO:-}" ]; then :; else echo "PGDMP $base"; fi ;;
  *"pg_restore --list"*) contenido="$(cat)"; case "$contenido" in PGDMP*) exit 0 ;; *) exit 1 ;; esac ;;
  *) exit 0 ;;
esac
""", encoding="utf-8", newline="\n")
    (bin_ / "flock").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8", newline="\n")
    for f in bin_.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return bin_


def _ejecutar(falso_docker, tmp_path, *args, **extra_env):
    destino = tmp_path / "respaldos"
    env = {**os.environ, "PATH": f"{falso_docker}{os.pathsep}{os.environ['PATH']}", "RESPALDO_DIR": str(destino), "RESPALDO_BASES": "Presupuesto_visio Presupuesto_fibra", **extra_env}
    r = subprocess.run([BASH, str(RAIZ / "herramientas" / "respaldo_diario.sh"), *args], capture_output=True, text=True, encoding="utf-8", env=env, cwd=RAIZ, timeout=60)
    return r, destino


@pytest.mark.skipif(not BASH, reason="necesita bash")
def test_the_daily_backup_writes_one_dump_per_database_and_keeps_only_the_last_seven(falso_docker, tmp_path):
    destino = tmp_path / "respaldos"
    destino.mkdir()
    ahora = time.time()
    for base in ("Presupuesto_visio", "Presupuesto_fibra"):
        for dias in range(1, 10):                                              # nine days of old backups
            f = destino / f"{base}_2026-11-{20 - dias:02d}_023000.dump"
            f.write_text("PGDMP viejo")
            os.utime(f, (ahora - dias * 86400, ahora - dias * 86400))
    r, destino = _ejecutar(falso_docker, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    for base in ("Presupuesto_visio", "Presupuesto_fibra"):
        quedan = sorted(destino.glob(f"{base}_*.dump"))
        assert len(quedan) == 7                                                # the new one + the six newest old ones
        nuevo = max(quedan, key=lambda p: p.stat().st_mtime)
        assert nuevo.read_text().startswith("PGDMP") and base in nuevo.read_text() and nuevo.stat().st_size > 0
        assert not any(p.name.startswith(f"{base}_2026-11-1") and "-11-1" in p.name and p.stat().st_mtime < ahora - 7 * 86400 for p in quedan)
    assert not list(destino.glob(".*.tmp")) and not list(destino.glob("*.err"))   # no leftovers


@pytest.mark.skipif(not BASH, reason="necesita bash")
def test_a_failed_backup_is_discarded_the_older_ones_stay_and_the_script_fails(falso_docker, tmp_path):
    destino = tmp_path / "respaldos"
    destino.mkdir()
    viejo = destino / "Presupuesto_visio_2026-11-01_023000.dump"
    viejo.write_text("PGDMP viejo")
    r, destino = _ejecutar(falso_docker, tmp_path, FALSO_DUMP_VACIO="1")           # pg_dump produces nothing
    assert r.returncode == 1 and "ERROR al respaldar" in r.stdout
    assert viejo.read_text() == "PGDMP viejo" and len(list(destino.glob("Presupuesto_visio_*.dump"))) == 1                  # the good one is untouched, no empty file was kept
    sin_db, _ = _ejecutar(falso_docker, tmp_path, FALSO_SIN_DB="1")
    assert sin_db.returncode == 1 and "contenedor db no está encendido" in sin_db.stdout


@pytest.mark.skipif(not BASH, reason="necesita bash")
def test_verify_reads_the_latest_backup_of_each_database(falso_docker, tmp_path):
    r, destino = _ejecutar(falso_docker, tmp_path)
    assert r.returncode == 0
    ok, _ = _ejecutar(falso_docker, tmp_path, "--verificar")
    assert ok.returncode == 0 and ok.stdout.count("OK ") == 2
    for f in destino.glob("Presupuesto_fibra_*.dump"):
        f.write_text("basura")
    mal, _ = _ejecutar(falso_docker, tmp_path, "--verificar")
    assert mal.returncode == 1 and "ILEGIBLE" in mal.stdout


def test_the_update_script_asks_for_the_right_things_and_explains_the_way_back():
    texto = (RAIZ / "actualizar.sh").read_text(encoding="utf-8")
    for pieza in ("git pull --ff-only", "respaldo_diario.sh", "docker compose build", "docker compose up -d", "/health", "visor_rutas.redes.migrar", "git checkout", "--sin-pull", "--sin-respaldo"):
        assert pieza in texto, pieza
    assert texto.index("respaldo_diario.sh") < texto.index("docker compose build") < texto.index("docker compose up -d")      # backup first, then build, then restart
    assert "PUERTO" in texto and "ngrok" not in texto


def test_the_mfa_settings_are_in_the_templates_with_mfa_on_and_no_key_inside_and_the_docs_use_editor():
    for archivo in (".env.example", "docker/env.ejemplo"):
        valores = dict(l.split("=", 1) for l in (RAIZ / archivo).read_text(encoding="utf-8").splitlines() if "=" in l and not l.lstrip().startswith("#"))
        assert valores["MFA_HABILITADO"].strip() == "1", archivo                             # on by default: only the older tests switch it off
        assert valores["MFA_ENCRYPTION_KEY"].strip() == "", archivo                          # the key is never in the repository
        roles = valores["MFA_OBLIGATORIO_ROLES"].strip().split(",")
        assert roles == ["super_administrador", "administrador", "editor"], archivo          # «editor», not «verificador» (that one is only an accepted alias)
    texto = (RAIZ / "DESPLIEGUE.md").read_text(encoding="utf-8")
    assert "MFA_ENCRYPTION_KEY" in texto and "timedatectl" in texto and "--reset-mfa" in texto and "MFA_HABILITADO=0" in texto
    assert texto.index("Generar `MFA_ENCRYPTION_KEY`") < texto.index("Actualizar con `MFA_HABILITADO=0`") < texto.index("Cambiar a `MFA_HABILITADO=1`") < texto.index("Enrolar primero al super administrador")


def test_the_mfa_libraries_are_in_both_requirements_files_that_the_dockerfile_installs():
    for archivo in ("requirements.txt", "requirements-servicio.txt"):
        texto = (RAIZ / archivo).read_text(encoding="utf-8")
        assert "pyotp==" in texto and "segno==" in texto and "cryptography==" in texto, archivo
    assert "requirements-servicio.txt" in (RAIZ / "Dockerfile").read_text(encoding="utf-8")
