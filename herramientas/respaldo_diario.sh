#!/usr/bin/env bash
# Respaldo diario de las bases de datos (Presupuesto_visio y Presupuesto_fibra) con pg_dump, conservando los últimos 7 días.
#
#   herramientas/respaldo_diario.sh                      # un respaldo ahora
#   herramientas/respaldo_diario.sh --instalar-cron      # lo programa todos los días a las 02:30 (idempotente)
#   herramientas/respaldo_diario.sh --verificar          # prueba que el último respaldo de cada base se puede leer (pg_restore --list)
#
# Dónde queda:   volumenes/respaldos/db/<base>_AAAA-MM-DD_HHMMSS.dump   (cambiar con RESPALDO_DIR=/otra/carpeta)
# Cuántos:       los 7 más recientes de cada base                       (cambiar con RESPALDO_DIAS=14)
# Qué bases:     RESPALDO_BASES="Presupuesto_visio Presupuesto_fibra"   (las del .env: VISIO_DB_NAME y DB_NAME)
#
# Se ejecuta en la VM, en la carpeta del proyecto, por el mismo usuario que usa docker. Necesita el contenedor `db` encendido (docker compose --profile db).
# Un respaldo que sale vacío o ilegible se descarta y el script termina con error (cron lo deja en el log); los anteriores no se tocan.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

DEST="${RESPALDO_DIR:-$RAIZ/volumenes/respaldos/db}"
DIAS="${RESPALDO_DIAS:-7}"
USUARIO_DB="${RESPALDO_DB_USUARIO:-postgres}"

valor_env() {            # valor_env CLAVE  -> lo que dice el .env (sin comillas), o vacío
    [ -f "$RAIZ/.env" ] || return 0
    sed -n "s/^$1=//p" "$RAIZ/.env" | tail -n 1 | tr -d '\r"' | sed "s/^'//; s/'\$//"
}

if [ -n "${RESPALDO_BASES:-}" ]; then
    BASES="$RESPALDO_BASES"
else
    BASES="$(valor_env VISIO_DB_NAME) $(valor_env DB_NAME)"
    BASES="$(echo "$BASES" | tr ' ' '\n' | sed '/^$/d' | sort -u | tr '\n' ' ')"
    [ -n "${BASES// /}" ] || BASES="Presupuesto_visio Presupuesto_fibra"
fi

registro() { echo "$(date '+%F %T') $*"; }

if [ "${1:-}" = "--instalar-cron" ]; then
    linea="30 2 * * * $RAIZ/herramientas/respaldo_diario.sh >> $RAIZ/volumenes/logs/respaldo.log 2>&1"
    mkdir -p "$RAIZ/volumenes/logs"
    ( crontab -l 2>/dev/null | grep -v 'respaldo_diario.sh' || true; echo "$linea" ) | crontab -
    registro "cron instalado: $linea"
    exit 0
fi

mkdir -p "$DEST"

if [ "${1:-}" = "--verificar" ]; then
    fallos=0
    for base in $BASES; do
        ultimo="$(ls -1t "$DEST/${base}_"*.dump 2>/dev/null | head -n 1 || true)"
        if [ -z "$ultimo" ]; then registro "SIN RESPALDO de $base en $DEST"; fallos=1; continue; fi
        if docker compose exec -T db pg_restore --list < "$ultimo" > /dev/null 2>&1; then registro "OK  $ultimo"; else registro "ILEGIBLE  $ultimo"; fallos=1; fi
    done
    exit "$fallos"
fi

# Un solo respaldo a la vez (si el anterior sigue, este no empieza)
exec 9> "$DEST/.respaldo.lock"
flock -n 9 || { registro "ya hay un respaldo en curso; no se hace otro"; exit 0; }

if ! docker compose ps --status running --services 2>/dev/null | grep -qx db; then
    registro "ERROR: el contenedor db no está encendido (docker compose --profile db up -d)"
    exit 1
fi

sello="$(date +%F_%H%M%S)"
fallos=0
for base in $BASES; do
    temporal="$DEST/.${base}_${sello}.tmp"
    final="$DEST/${base}_${sello}.dump"
    if docker compose exec -T db pg_dump -U "$USUARIO_DB" -Fc "$base" > "$temporal" 2> "$temporal.err" \
       && [ -s "$temporal" ] && docker compose exec -T db pg_restore --list < "$temporal" > /dev/null 2>&1; then
        mv "$temporal" "$final"
        rm -f "$temporal.err"
        registro "OK  $final ($(du -h "$final" | cut -f1))"
        # se conservan los DIAS más recientes de esta base; los demás se borran
        ls -1t "$DEST/${base}_"*.dump 2>/dev/null | tail -n +"$((DIAS + 1))" | while IFS= read -r viejo; do rm -f -- "$viejo"; done
    else
        registro "ERROR al respaldar $base: $(head -c 300 "$temporal.err" 2>/dev/null | tr '\n' ' ')"
        rm -f "$temporal" "$temporal.err"
        fallos=1
    fi
done
exit "$fallos"
