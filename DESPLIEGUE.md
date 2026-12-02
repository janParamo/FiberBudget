# Despliegue en la VM — Fiber Budget (versión web)

La aplicación (visor de red + generador de presupuestos) corre como **una aplicación web en un servidor interno**. Las personas entran desde el navegador, conectadas por
la VPN de IDEAY, a **http://10.0.40.154** (puerto 80: la dirección va sin puerto). No hay túneles ni instalación en cada PC.

## 1. Cómo está armado

| Pieza | Qué es |
|---|---|
| `app` | La aplicación (FastAPI + Uvicorn, Python 3.13, LibreOffice para recalcular el Excel y hacer el PDF). Escucha en el 5730 *dentro del contenedor*; hacia afuera se publica en el **puerto 80** de la IP interna (el 5730 del servidor es el SSH de la VM: no se usa para la web). |
| `db` | PostgreSQL 18 + PostGIS, en la misma VM. Dos bases: `Presupuesto_fibra` (el KMZ) y `Presupuesto_visio` (Visio, módulo de redes, usuarios, sesiones). **No publica ningún puerto.** |
| `volumenes/` | Lo que no se puede perder, fuera de los contenedores: `datos/` (KMZ, fotos de campo), `output/` (presupuestos), `logs/`, `respaldos/` (respaldos del módulo de redes y los `.dump` diarios). |
| `.env` | Toda la configuración: host, puerto, bases, claves. Nunca se sube a Git. |

**¿Docker Compose o systemd? — Docker Compose.** La aplicación necesita LibreOffice con sus fuentes (para que el Excel y el PDF salgan como en Windows), el cliente `pg_dump`
de la misma versión que el servidor y Python 3.13. Con Docker todo eso viene en la imagen y se construye y se prueba igual en cualquier máquina; con systemd habría que instalar
y mantener cada pieza a mano en Ubuntu. Compose reinicia la aplicación sola si falla (`restart: unless-stopped`) y Docker arranca con el sistema.

**Un proceso con varios hilos (no «workers por `nproc`».)** El servidor corre con `--workers 1`: el índice de tickets y los avisos en tiempo real viven en la memoria del proceso
y no admiten varios procesos. Las llamadas de cada persona se atienden en hilos, y la base se usa por un **pool de conexiones** (`REDES_POOL_MIN` / `REDES_POOL_MAX`, nunca más de lo
que permite PostgreSQL). Para 8 GB de RAM sobra: la aplicación tiene un tope de 3 GB y PostgreSQL otro de 3 GB (`docker-compose.yml`).

**Por usuario, no compartido:** preferencias del menú y de las capas, subidas de archivos, lotes de coordenadas masivas y trabajos de PDF. Los lotes: uno activo por persona; máximo
2 calculando a la vez en todo el servidor (`MASIVAS_MAX_SIMULTANEOS`), los demás en cola; y un tope de llamadas por segundo a Google compartido (`MASIVAS_GOOGLE_POR_SEGUNDO`).

## 2. Preparar la VM (una vez)

Ubuntu 24.04 con `docker.io` y `docker-compose-v2` (ya instalados).

```bash
sudo usermod -aG docker jparamo            # usar docker sin sudo; cerrar la sesión SSH y volver a entrar
sudo systemctl enable --now docker         # Docker arranca con el sistema
docker version && docker compose version
sudo timedatectl set-timezone America/Managua
nproc && free -h && df -h /                # 8 GB de RAM y 60 GB de disco: de sobra (la imagen pesa ~2 GB)
```

## 3. El código

```bash
cd ~ && git clone https://github.com/janParamo/FiberBudget.git fiber_budget && cd fiber_budget
chmod +x actualizar.sh herramientas/respaldo_diario.sh
```

(Repositorio privado: GitHub pide un *Personal Access Token* en lugar de la contraseña. Sin Git: `scp -r` de la carpeta del proyecto, sin `.venv`.)

## 4. La configuración (`.env`)

```bash
cp docker/env.ejemplo .env && chmod 600 .env
openssl rand -base64 24 | tr -d '/+=$'     # una contraseña (sin el signo $: compose lo interpreta)
nano .env
```

| Variable | Qué poner |
|---|---|
| `DB_PASSWORD`, `VISIO_DB_PASSWORD` | La misma contraseña; la usa PostgreSQL al crearse. `DB_HOST` y `VISIO_DB_HOST` quedan en `db`. |
| `GOOGLE_API_KEY` | La llave de Google Directions. |
| `N8N_API_ACTIVA` / `SERVICE_API_KEY` | Vacíos: la API de n8n está **apagada** (`/presupuesto*` y `/origen` responden 404). Para reactivarla: `N8N_API_ACTIVA=1`, una `SERVICE_API_KEY` larga (`python3 -c "import secrets; print(secrets.token_urlsafe(32))"`), `docker compose up -d`, y n8n apunta a `http://10.0.40.154:5730` mandando la clave en el header `X-API-Key`. |
| `ESCUCHAR_EN` | **`10.0.40.154`**: la aplicación escucha solo en la IP interna. (`0.0.0.0` = todas las interfaces.) |
| `PUERTO` | `80` (la web queda en `http://10.0.40.154`, sin puerto). **No use el 5730**: es el SSH de la VM. |
| `COMPOSE_PROFILES` | `db` (PostgreSQL en esta VM; así no hace falta escribir `--profile db`). |
| `COOKIE_SEGURA` | Vacío mientras sea `http://`. `1` cuando haya HTTPS. |
| `MFA_HABILITADO`, `MFA_OBLIGATORIO_ROLES`, `MFA_ENCRYPTION_KEY` | Verificación en dos pasos: `1`, `super_administrador,administrador,editor` y la clave Fernet (ver **7.1**: generarla ANTES de actualizar y guardarla fuera de la VM). |
| `REDES_POOL_MIN` / `REDES_POOL_MAX` | `2` y `10`. |
| `MASIVAS_MAX_SIMULTANEOS` / `MASIVAS_GOOGLE_POR_SEGUNDO` | `2` y `1`. |
| `KAYAKO_DB_*` | Los datos de la base de tickets (MySQL, solo lectura). Vacío = el panel Tickets apagado. |
| `VISOR_API_KEYS`, `CAMPO_API_KEYS` | Solo para la app de campo y la planificación con clave. La web entra con usuario y contraseña y no las usa. Vacías = apagadas. |

Las carpetas que no se pierden:

```bash
mkdir -p volumenes/{datos/kmz,output,logs,respaldos/db}
sudo chown -R 1000:1000 volumenes          # 1000 es el usuario con el que corre el contenedor
```

El KMZ de la red va en `volumenes/datos/kmz/` (`scp red.kmz jparamo@10.0.40.154:~/fiber_budget/volumenes/datos/kmz/`).

## 5. Encender

```bash
docker compose up -d --build               # la primera vez, ~10 minutos (LibreOffice)
docker compose ps                          # app y db en «running / healthy»
docker compose logs --tail=50 app
curl -s http://10.0.40.154/health          # {"status":"ok"}
```

## 6. Pasar las bases de su PC a la VM

En **su PC** (PowerShell; `pg_dump` de la versión 18 o más nueva, la misma que la imagen o mayor):

```powershell
$pg = "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe"
& $pg -h localhost -U postgres -Fc -f visio.dump Presupuesto_visio
& $pg -h localhost -U postgres -Fc -f fibra.dump Presupuesto_fibra
scp visio.dump fibra.dump jparamo@10.0.40.154:~/
```

En la **VM** (las bases vacías ya existen con PostGIS; `--clean --if-exists` evita errores):

```bash
docker compose stop app
docker compose exec -T db pg_restore -U postgres -d Presupuesto_visio --no-owner --clean --if-exists < ~/visio.dump
docker compose exec -T db pg_restore -U postgres -d Presupuesto_fibra --no-owner --clean --if-exists < ~/fibra.dump
docker compose start app
rm ~/visio.dump ~/fibra.dump
```

Avisos como «extension "postgis" already exists» son normales.

## 7. La tabla de usuarios y el primer administrador

No hay que crear la tabla a mano: **al arrancar, la aplicación aplica las migraciones** (`visor_rutas/redes/migraciones/`), incluidas la de login (columnas `usuario`, `password_hash`,
bloqueo, último acceso en `redes.usuarios`; tablas `redes.sesiones` y `redes.auditoria`) y la de preferencias por usuario. Se ve el estado con:

```bash
docker compose exec app python -m visor_rutas.redes.migrar
```

El primer administrador (el nombre completo es el que sale en «Elaborado por» de sus presupuestos):

```bash
docker compose exec app python -m visor_rutas.crear_admin --usuario jan --nombre "Jan Paramo" --rol super_administrador
```

Pide la contraseña dos veces (mínimo 10 caracteres, con letras y números). El mismo comando crea al resto hasta que llegue la pantalla de usuarios (fase 4):

| Rol del pedido | `--rol` | Qué puede |
|---|---|---|
| admin | `administrador` / `super_administrador` | Todo, incluidos los usuarios y los archivos de actualización. |
| editor (verificador) | `editor` | Genera presupuestos y edita la red. |
| consulta | `lector` | Solo ve el mapa, las rutas y la red. |
| tecnico | `tecnico` | App de campo (`/campo/`) y de cuadrilla (`/cuadrilla/`). Entra con usuario y contraseña (se crea en **Usuarios** como cualquiera) y el login lo lleva directo a su app, no al mapa; no necesita clave en el `.env`. Las claves `CAMPO_API_KEYS` siguen funcionando como antes. La sesión dura 8 horas: si vence, lo pendiente sigue guardado en el teléfono y se envía al volver a entrar. |

Sesión: cookie `httpOnly`, 8 horas; 5 contraseñas malas bloquean al usuario 15 minutos; cada persona cambia su contraseña en **Mi cuenta**. Con MFA (sección **7.1**) la sesión completa solo se abre después del código.

## 8. Firewall (ufw) y puertos

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp comment 'Fiber Budget'
sudo ufw enable
sudo ufw status verbose
```

**Docker publica los puertos saltándose `ufw`**: la regla de arriba no es lo que protege la aplicación. Lo que la protege es que (1) escucha solo en `10.0.40.154` (`ESCUCHAR_EN`) y
(2) **PostgreSQL no publica ningún puerto** (el servicio `db` no tiene `ports:`). Compruébelo después de cada cambio del compose:

```bash
sudo ss -ltnp | grep -E ':80|:5432'
# debe verse SOLO 10.0.40.154:80. Si aparece 5432, algo publica PostgreSQL: el «ports» de db debe seguir comentado.
```

Para entrar a PostgreSQL desde la VM no se abre nada: `docker compose exec db psql -U postgres -d Presupuesto_visio`.

## 9. Comprobar conexiones

```bash
docker compose exec db pg_isready -U postgres
docker compose exec db psql -U postgres -d Presupuesto_visio -c "select count(*) from redes.usuarios;"
docker compose exec db psql -U postgres -d Presupuesto_fibra -c "select count(*) from red_puntos;"
docker compose exec db psql -U postgres -c "select datname, count(*) from pg_stat_activity group by 1;"   # el pool en uso

# Kayako (MySQL, solo lectura; usa KAYAKO_DB_* del .env). Primero la red, después el usuario:
nc -zv "$(grep '^KAYAKO_DB_HOST=' .env | cut -d= -f2)" 3306
docker compose exec app python - <<'PY'
import os, pymysql
c = pymysql.connect(host=os.environ["KAYAKO_DB_HOST"], port=int(os.environ.get("KAYAKO_DB_PORT", 3306)), user=os.environ["KAYAKO_DB_USER"],
                    password=os.environ["KAYAKO_DB_PASSWORD"], database=os.environ["KAYAKO_DB_NAME"], connect_timeout=5)
print("Kayako conecta:", c.get_server_info())
PY
```

Si Kayako no conecta desde el contenedor pero `nc` sí, falta el `GRANT SELECT` para la IP de la VM (ver `docs/kayako_solicitud_acceso_vm.md`).

## 7.1 Verificación en dos pasos (MFA)

Con MFA, después de la contraseña se pide un código de 6 dígitos de **Microsoft Authenticator** o **Google Authenticator** (cambia cada 30 s). Los roles `super_administrador`,
`administrador` y `editor` (el verificador) están **obligados** (`MFA_OBLIGATORIO_ROLES`): en su próximo ingreso ven la pantalla de activación con un QR y reciben 10 códigos de recuperación
(se muestran una sola vez; cada uno sirve una vez). Los demás roles pueden activarla en **Mi cuenta**. La API de n8n y las claves del visor/campo (`X-API-Key`, `X-Visor-Key`) no usan MFA.

### Orden seguro para activarlo en la VM

1. **Generar `MFA_ENCRYPTION_KEY`** y ponerla en el `.env` de la VM (todavía con `MFA_HABILITADO=0`):

   ```bash
   openssl rand -base64 32 | tr '+/' '-_'        # 44 caracteres; es una clave Fernet válida
   nano .env                                      # MFA_ENCRYPTION_KEY=<la clave>   y   MFA_HABILITADO=0
   ```

   **Guarde una copia de la clave FUERA de la VM** (gestor de contraseñas de la empresa). No está en el repositorio ni en los respaldos de la base: **si se pierde, todos deben reenrolarse**
   (cada persona vuelve a activar MFA; un administrador usa «Resetear MFA»). Tampoco la cambie sin necesidad: cambiarla equivale a perderla.
2. **Actualizar con `MFA_HABILITADO=0`** y comprobar que todo funciona como antes: `./actualizar.sh`, entrar con usuario y contraseña, generar un presupuesto. En el log del arranque aparece la
   advertencia «MFA_HABILITADO=0» y queda un registro en la auditoría: es lo esperado en este paso.
3. **Comprobar la hora de la VM** (los códigos dependen del reloj): `timedatectl` debe decir `System clock synchronized: yes`. Si no: `sudo timedatectl set-ntp true`.
4. **Cambiar a `MFA_HABILITADO=1`** en el `.env` y reiniciar: `docker compose up -d`. (Sin `MFA_ENCRYPTION_KEY` la app no arranca y el log lo dice: `docker compose logs app`.)
5. **Enrolar primero al super administrador**, con **una sesión SSH abierta** en otra ventana por si hay que usar `--reset-mfa` (abajo). Entre con usuario y contraseña, escanee el QR, escriba el código,
   **guarde los 10 códigos** (descárguelos) y marque «Ya los guardé».
6. **Luego los demás usuarios** (administradores y editores): cada uno la activa en su próximo ingreso. En la pantalla de usuarios la columna **MFA** dice «Activo» o «Pendiente».

### Si alguien pierde el teléfono

- Los **códigos de recuperación NO sirven para entrar** sin el teléfono: son para cuando se **olvida la contraseña** (en la pantalla de entrada, «¿Olvidé mi contraseña?»: usuario + un código de recuperación + contraseña nueva; cada código vale una vez y el cambio cierra todas sus sesiones). Perdido el teléfono, solo el administrador puede ayudar:
- Un administrador abre **Usuarios → Resetear MFA** (con confirmación); al siguiente ingreso la persona activa MFA de nuevo. El super administrador es el único que lo hace a los administradores.
- Si es **el único super administrador** (o todos los administradores) el que quedó fuera, por la línea de comandos en la VM:

  ```bash
  docker compose exec app python -m visor_rutas.crear_admin --reset-mfa jan        # pide confirmación (escribir el usuario); sin -T
  ```

  Queda en la auditoría con origen `cli`. Si la **clave** cambió o se perdió, en la pantalla de usuarios el estado dice «requiere reenrolar» y quien intente entrar lee «Tu MFA debe configurarse de nuevo»:
  se arregla igual, con «Resetear MFA» para cada persona.

### Apagarlo en una emergencia

`MFA_HABILITADO=0` en el `.env` y `docker compose up -d`: el login vuelve a pedir solo la contraseña (los secretos y códigos guardados no se tocan). Al arrancar queda una advertencia clara en el log y un
registro en `redes.auditoria`. Vuelva a `1` en cuanto pase la emergencia.

## 10. Respaldo diario (7 días)

```bash
herramientas/respaldo_diario.sh --instalar-cron     # todos los días a las 02:30; deja el log en volumenes/logs/respaldo.log
herramientas/respaldo_diario.sh                     # uno ahora, para probar
herramientas/respaldo_diario.sh --verificar         # comprueba que el último de cada base se puede leer
ls -lh volumenes/respaldos/db/
```

Guarda `Presupuesto_visio_AAAA-MM-DD_HHMMSS.dump` y `Presupuesto_fibra_….dump`, y conserva los **7 más recientes de cada base** (`RESPALDO_DIAS` lo cambia). Un respaldo vacío o ilegible se
descarta y el script termina con error; los anteriores no se tocan. El módulo de redes además hace sus propios respaldos (`.json` + `.sql`) en `volumenes/respaldos/`.

**Restaurar** (la aplicación detenida):

```bash
docker compose stop app
docker compose exec -T db pg_restore -U postgres -d Presupuesto_visio --no-owner --clean --if-exists < volumenes/respaldos/db/Presupuesto_visio_AAAA-MM-DD_HHMMSS.dump
docker compose start app
```

**La `MFA_ENCRYPTION_KEY` no está en estos respaldos** (ni debe estar): guárdela aparte, fuera de la VM. Sin ella, tras restaurar, cada persona debe activar MFA de nuevo.

Un respaldo que nunca se probó no es un respaldo: restáurelo una vez en una base de prueba. Y pida a Cloud que copie `volumenes/respaldos/db/` fuera de la VM.

## 11. Actualizar a una versión nueva

```bash
cd ~/fiber_budget && ./actualizar.sh
```

Hace: `git pull --ff-only` → respaldo de la base → construir la imagen → reiniciar → esperar a `/health` → aplicar y mostrar las migraciones → limpiar imágenes viejas. Si algo falla, dice cómo volver:

```bash
git checkout <versión anterior que mostró el script> && ./actualizar.sh --sin-pull
```

`business_rules.yaml` se lee en cada petición: editarlo en la VM no pide reiniciar nada. Un cambio en el `.env` sí pide `docker compose up -d`.

## 12. Día a día

```bash
docker compose ps                       # estado
docker compose logs -f app              # lo que pasa
docker compose restart app              # reiniciar
docker compose stop                     # apagar todo (los datos se quedan)
docker stats --no-stream                # memoria y CPU
du -sh volumenes/* && df -h /           # disco
```

Los logs de Docker rotan solos (5 archivos de 10 MB por servicio). `volumenes/output/` guarda los presupuestos generados (`OUTPUT_RETENTION_DAYS`).

## 13. Si algo falla

| Síntoma | Qué mirar |
|---|---|
| No abre `http://10.0.40.154` | `docker compose ps`; `curl http://10.0.40.154/health` desde la VM; `sudo ss -ltnp \| grep ':80'`; desde su PC `Test-NetConnection 10.0.40.154 -Port 80`; que la VPN esté conectada. |
| `app` reinicia | `docker compose logs --tail=100 app`. Lo común: contraseña o `DB_HOST` mal puestos, o `db` todavía arrancando. |
| «Inicie sesión» en cada llamada | La cookie no se guarda: con `COOKIE_SEGURA=1` y `http://` el navegador la rechaza. Dejarlo vacío mientras no haya HTTPS. |
| Un usuario bloqueado | Espera 15 minutos; o `crear_admin --usuario <él> --rol <su rol>` le pone una contraseña nueva y lo desbloquea. |
| `Permission denied` en `output` / `datos` / `respaldos` | `sudo chown -R 1000:1000 volumenes`. |
| El PDF sale sin precios o con `#NAME?` | LibreOffice viejo: `docker compose exec app python herramientas/comprobar_libreoffice.py`. |
| El respaldo del módulo de redes dice `server version mismatch` | Reconstruir con `--build-arg PG_CLIENT_VERSION=<versión del servidor>`. |
| `db` no arranca tras actualizar PostgreSQL | El volumen debe montarse en `/var/lib/postgresql` (como está en el compose). |

## 15. HTTPS interno (fase 8, opcional)

Sin HTTPS todo funciona (`http://10.0.40.154`), salvo la app del teléfono (GPS e instalación) y el portapapeles «moderno» (la página ya trae un plan B). Si se quiere HTTPS
con un certificado interno (sin comprar dominio), Caddy hace de puerta con su propia autoridad certificadora:

```bash
# 1. en el .env
DOMINIO=10.0.40.154                 # la IP de la VM (o un nombre interno: presupuestos.ideay.local, si el DNS interno lo resuelve)
ESCUCHAR_EN=127.0.0.1               # la app queda solo para Caddy (que toma los puertos 80 y 443)
PUERTO=8080                         # el 80 es de Caddy; no use el 5730 (SSH)
COOKIE_SEGURA=1                     # la cookie de sesión solo viaja cifrada
CAMPO_URL_PUBLICA=https://10.0.40.154
COMPOSE_PROFILES=db,https           # (o --profile https en cada comando)
# 2. encender y abrir los puertos
docker compose up -d
sudo ufw allow 443/tcp
# 3. sacar el certificado raíz para las PCs
herramientas/https_confianza.sh      # deja volumenes/https/ideay-root.crt
```

En cada PC se instala **una vez** ese certificado raíz. En Windows sin permisos de administrador sirve «solo para mi usuario», en PowerShell:
`certutil -user -addstore Root ideay-root.crt` (confirma una ventana) y se reinicia el navegador. Después se entra por **https://10.0.40.154**.
Para volver a HTTP: `ESCUCHAR_EN=10.0.40.154`, `PUERTO=80`, `COOKIE_SEGURA=` vacío, quitar `https` de `COMPOSE_PROFILES` y `docker compose up -d`.
Con un dominio público real, borrar la línea `tls internal` de `docker/Caddyfile` y Caddy pide el certificado a Let's Encrypt (puertos 80 y 443 abiertos desde Internet).

## 14. Fases del proyecto

Hecho: 1 (sin ngrok, host y puerto por `.env`), 2 (login, sesiones, auditoría), 3 (interfaz web, estado por usuario), 4 (pantalla de usuarios: alta con contraseña, resetear, desbloquear, auditoría; avisos
de conflicto cuando dos personas editan lo mismo), 5 (administradores y verificadores suben los archivos de actualización: Visio, Excel de anillos, KMZ), 6 (API de n8n apagada con bandera), 7 (este despliegue).
8 (HTTPS interno opcional, §15: preparado, sin probar en la VM). `VisorRutas.exe`, el modo remoto y los endpoints del visor con `X-Visor-Key` ya se quitaron (solo quedan `/visor/campo/*` y `/visor/planificacion/*`, con sus claves o con la sesión). Detalles de la imagen: `docker/LEEME.md`.
