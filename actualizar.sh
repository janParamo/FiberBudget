#!/usr/bin/env bash
# Despliega una versión nueva en la VM: git pull, respaldo de la base, construir la imagen, reiniciar el servicio (las migraciones de la base se aplican solas al arrancar)
# y comprobar que contesta. Si algo falla, dice cómo volver a la versión anterior.
#
#   ./actualizar.sh                  # lo normal
#   ./actualizar.sh --sin-pull       # no hace git pull (ya se copió el código, o se volvió a una versión con git checkout)
#   ./actualizar.sh --sin-respaldo   # no respalda la base antes (solo para urgencias)
#
# Se ejecuta en la VM, en la carpeta del proyecto. Con COMPOSE_PROFILES=db en el .env (PostgreSQL en esta misma VM) no hace falta nada más.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$RAIZ"

PULL=1; RESPALDO=1
for arg in "$@"; do
    case "$arg" in
        --sin-pull) PULL=0 ;;
        --sin-respaldo) RESPALDO=0 ;;
        *) echo "Opción desconocida: $arg (use --sin-pull o --sin-respaldo)"; exit 2 ;;
    esac
done

paso() { echo; echo "==> $*"; }
valor_env() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r"' || true; }

[ -f .env ] || { echo "Falta el archivo .env (copie docker/env.ejemplo a .env y complételo)"; exit 1; }
command -v docker > /dev/null || { echo "docker no está instalado"; exit 1; }

ANTES="$(git rev-parse --short HEAD 2> /dev/null || echo desconocida)"

if [ "$PULL" = 1 ]; then
    paso "Bajando la versión nueva (git pull)"
    if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
        echo "Hay cambios locales en archivos del proyecto: guárdelos o descártelos antes de actualizar (git status)."
        exit 1
    fi
    git pull --ff-only
fi
AHORA="$(git rev-parse --short HEAD 2> /dev/null || echo desconocida)"
echo "Versión: $ANTES -> $AHORA"

if [ "$RESPALDO" = 1 ] && docker compose ps --status running --services 2> /dev/null | grep -qx db; then
    paso "Respaldo de la base antes de actualizar"
    "$RAIZ/herramientas/respaldo_diario.sh"
fi

paso "Construyendo la imagen"
VERSION="${AHORA}" docker compose build

paso "Reiniciando el servicio (las migraciones se aplican al arrancar)"
VERSION="${AHORA}" docker compose up -d --remove-orphans

paso "Esperando a que conteste"
HOST="$(valor_env ESCUCHAR_EN)"; [ -n "$HOST" ] && [ "$HOST" != "0.0.0.0" ] || HOST="127.0.0.1"
PUERTO="$(valor_env PUERTO)"; PUERTO="${PUERTO:-5730}"
listo=0
for i in $(seq 1 60); do
    if curl -fsS "http://$HOST:$PUERTO/health" > /dev/null 2>&1; then listo=1; break; fi
    sleep 2
done
if [ "$listo" != 1 ]; then
    echo
    echo "ERROR: el servicio no contestó en http://$HOST:$PUERTO/health. Últimas líneas del log:"
    docker compose logs --tail=40 app || true
    echo
    echo "Para volver a la versión anterior:   git checkout $ANTES && ./actualizar.sh --sin-pull"
    echo "(la base se respaldó antes de empezar: ver herramientas/respaldo_diario.sh --verificar)"
    exit 1
fi

paso "Estado de las migraciones de la base"
docker compose exec -T app python -m visor_rutas.redes.migrar || echo "(no se pudo leer el estado de las migraciones: revise el log)"

paso "Limpiando imágenes viejas"
docker image prune -f > /dev/null

echo
echo "Listo: versión $AHORA en http://$HOST:$PUERTO"
docker compose ps
