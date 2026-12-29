# Zabbix → caídas en vivo (fase 1)

Draft for Jan's approval, 2026-12-29.

## Intent

When a client goes down, Zabbix knows it. The program should place that client in the zone schema and paint its fibre on the visor map on its own, with no tab opened and no list pasted. When several clients go down at once, it marks the mufa where they converge, like «Caídas masivas». The goal is that the NOC sees on the map where the problem is, and where to send the crew, as it happens.

## Phase 1, with only what exists today (Jan)

- **Only Zabbix.** The equipment (the Huawei OLT) can't be set up now. Every client host already has the ICMP check, so phase 1 uses the «Unavailable by ICMP ping» trigger.
- **ICMP alone can't tell fibre from power or equipment.** So the program shows how sure it is:
  - **Red, «corte probable»:** 2 or more down clients converge on the same point (splitter or fibre), as in «Caídas masivas».
  - **Orange, «caído, causa sin confirmar»:** a single client, or clients that do not converge.
- **Phase 2 (later, when the OLT can be set up):** the ONU's last down cause (dying-gasp → grey «falla de energía»; LOS → red «corte»), and the ONU's optical power for warnings before a client drops.

## How it connects (approved approach: the program asks Zabbix)

- The program asks the Zabbix API, read-only, every 60 s: «which "Unavailable by ICMP ping" triggers are in problem right now, and on which hosts?»
  - It uses `trigger.get` with `filter.value=1`, the name, monitored hosts only, `selectHosts`, and `lastchange` as the «desde».
  - It never writes to Zabbix. If the program restarts, the next query catches up.
  - When Zabbix closes the problem, the client leaves the red.
- **Auth:** an API token. It is sent as `Authorization: Bearer` (Zabbix 6.4+), with a fall back to the `auth` field for older versions.
- **Settings** (in the VM's `.env`, set by Jan; Claude does not touch `.env`):
  - `ZABBIX_ACTIVO=1`;
  - `ZABBIX_URL=http://<zabbix>/api_jsonrpc.php`;
  - `ZABBIX_TOKEN=<token>`;
  - optional: `ZABBIX_INTERVALO_S` (default 60) and `ZABBIX_TRIGGER` (default «Unavailable by ICMP ping»).

  It is off by default. With `ZABBIX_ACTIVO=1` and no URL or token, the service refuses to start and says why, like n8n. The token is never written to the logs.

## Which hosts are clients

- **A host is a client only if its name starts with a code:** «C20810 Casa Pellas Chinandega ID245030 - INTER», «C25898- BANCO AVANZ - LEON».
  - Network gear («MGA-ENT-SW-MET-001», «…-OLT-…») is ignored.
  - So are the client's own servers («SRV-PDC», «BD1-SOLEER-WMS»): if the client's router goes down they go down too, and they are noise.
  - Zabbix groups are not used; only clients with many sites have them.
- **Placing it** uses the rules of Ubicar corte:
  1. the ID in the name, if there is one;
  2. **new:** without an ID, the rest of the host's name («Chinandega», «Plaz Tonalli») is compared with the names of that client's KMZ lines. The line with the best clear match gives the site's coordinate, and from there the zone, the nearest mufa and the KMZ rules apply;
  3. still in doubt: listed as «no se pudo ubicar», never guessed.

  The site-name match also helps the lists pasted in «Caídas masivas».

## What the person sees

- **On the visor map, always** (a live layer; no need to open «Ubicar corte»):
  - the down client's fibre, from the house to its suspect point, pulsing red or orange;
  - the house pin blinking;
  - the suspect mufa with the yellow circle-and-cross marker, when 2 or more clients converge.
  - The map refreshes by itself every 30 s. It does not move or zoom by itself.
  - A small counter on the map, «3 caídos · 1 corte probable», opens the detail.
- **«En vivo» tab in Ubicar corte:** the down clients, with:
  - since when (Zabbix's time);
  - their place in the schema;
  - their level (red or orange);
  - the suspect points, with the mufa, splitter, coordinate and «Copiar»;
  - the ones that could not be placed, and why.

  A «Ver en el mapa» button zooms to them.
- Each time the set of down clients changes, the snapshot is kept, so it can be reviewed later.

## Built (my calls)

- **`visor_rutas/redes/zabbix.py`:** the read-only client (`trigger.get`), and turning hosts into list rows using the same reader as «Caídas masivas».
- **`caidas.py`:**
  - triangulation without saving, so a snapshot can be made;
  - the site-name match;
  - the red/orange level for each suspect point (red when 2 or more clients converge on a splitter or fibre).
- **Migration 052:**
  - `redes.zabbix_caidas` (host, code, since, until, place, last seen);
  - `redes.caidas_vivo` (the current snapshot: one row, the result as JSON, updated at).
- **The 60 s check** runs inside the service, started at startup (`lifespan`) only when `ZABBIX_ACTIVO=1`. Each query that changes the set recomputes the snapshot. An error talking to Zabbix is logged without the token, the last snapshot is kept, and it is marked «sin datos de Zabbix desde HH:MM».
- **The API:**
  - `caidas_en_vivo` (read-only): the snapshot, plus whether Zabbix is on and its last good query;
  - the map's layer and counter use it, polling every 30 s.
- **Not in phase 1:**
  - marking the service red inside the zone-schema drawing (Konva) — next step;
  - the OLT data (phase 2);
  - the attenuation warnings (phase 2).

## Setup in Zabbix (Jan)

1. **User group «FiberBudget lectura»:** Permissions → Read on the client host groups. Since not every client is in a group, the simplest is Read on all host groups.
2. **User «fiberbudget»:** in that group, role «User», no media.
3. **API token:** Users → API tokens → create it for «fiberbudget», copy it, and put it in the VM's `.env` as `ZABBIX_TOKEN`.
4. **Reachability:** the VM must be able to reach Zabbix's address (`http://<zabbix>/api_jsonrpc.php`).

## Approaches

- **(chosen) The program asks Zabbix (read-only).** Recovers by itself after a restart, never writes to Zabbix, and opens no new door into the program. It costs up to 1 min of delay.
- **(rejected for now) Zabbix webhook into the program.** Instant, but it needs a door that accepts writes, and it loses alerts while the program is down.
