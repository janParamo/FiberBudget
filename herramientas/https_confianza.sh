#!/usr/bin/env bash
# Saca el certificado RAÍZ del HTTPS interno (el de la autoridad de Caddy) para instalarlo UNA vez en cada PC y que el navegador deje de avisar.
#
#   herramientas/https_confianza.sh            # deja volumenes/https/ideay-root.crt (se copia a las PCs con scp, correo o carpeta compartida)
#
# En Windows, SIN permisos de administrador (solo para el usuario actual), en PowerShell:
#     certutil -user -addstore Root ideay-root.crt          # el sistema pide confirmar; después reiniciar el navegador
# o con interfaz: doble clic en el .crt -> «Instalar certificado» -> «Usuario actual» -> «Colocar todos los certificados en el siguiente almacén» -> «Entidades de certificación raíz de confianza».
# (Firefox usa su propio almacén: Ajustes -> Privacidad y seguridad -> Certificados -> Ver certificados -> Autoridades -> Importar.)
set -euo pipefail
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

if ! docker compose --profile https ps --status running --services 2> /dev/null | grep -qx caddy; then
    echo "El contenedor caddy no está encendido: docker compose --profile https up -d (con DOMINIO en el .env)"
    exit 1
fi
mkdir -p volumenes/https
ruta="/data/caddy/pki/authorities/local/root.crt"
for i in $(seq 1 20); do                                  # Caddy crea su autoridad al servir la primera petición HTTPS
    if docker compose --profile https exec -T caddy test -s "$ruta" 2> /dev/null; then break; fi
    sleep 1
done
docker compose --profile https cp "caddy:$ruta" volumenes/https/ideay-root.crt
echo "Listo: $RAIZ/volumenes/https/ideay-root.crt"
openssl x509 -in volumenes/https/ideay-root.crt -noout -subject -enddate -fingerprint -sha256 2> /dev/null || true
echo "Compruebe que la huella SHA-256 que ve la PC al instalarlo es la de arriba."
