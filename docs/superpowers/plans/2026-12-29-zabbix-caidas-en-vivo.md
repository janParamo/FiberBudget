# Zabbix → caídas en vivo (fase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The program asks Zabbix (read-only, every 60 s) which client hosts are «Unavailable by ICMP ping». It places them in the zone schema and shows them live on the visor map: red «corte probable» when 2 or more converge, orange otherwise.

**Architecture:**
- `caidas.analizar` is the triangulation without saving, shared with «Caídas masivas».
- `zabbix.py` holds the read-only client, the turning of hosts into list rows, and the cycle that keeps `redes.zabbix_caidas` and the snapshot in `redes.caidas_vivo`.
- A thread started from `lifespan` runs the cycle.
- The page has a live layer on the map, a counter, and an «En vivo» tab that polls `caidas_en_vivo` every 30 s.

**Tech Stack:** FastAPI, `requests`, psycopg, vanilla JS with Leaflet, and pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-zabbix-caidas-en-vivo-design.md`

## Global Constraints

- The settings are `ZABBIX_ACTIVO`, `ZABBIX_URL`, `ZABBIX_TOKEN`, `ZABBIX_INTERVALO_S` (default 60, minimum 30) and `ZABBIX_TRIGGER` (default «Unavailable by ICMP ping»).
- `ZABBIX_ACTIVO=1` with no URL or token: `RuntimeError` at start, like n8n.
- The token never appears in logs, errors or answers.
- Only `trigger.get` is called on Zabbix. No write method is ever called.
- A host is a client only if its name starts with a code. Levels: `"rojo"` when a suspect point has 2 or more clients and its type is splitter, fibre or cable; `"naranja"` otherwise.

## Review Focus

- Zabbix unreachable, or answering with an error: the last snapshot stays, and `error` plus `ultima_consulta_ok` say so.
- A host that disappears from the problems gets `hasta` set and leaves the snapshot.
- Hosts without a code never reach the placement step.
- Two hosts of the same client (two sites) are both kept. A host's key is the Zabbix host id, not the code.
- `ZABBIX_ACTIVO` off: no thread starts, and `caidas_en_vivo` answers `{activo: false}`.

---

### Task 1: `caidas.analizar`, the site match and the levels

**Files:** `visor_rutas/redes/caidas.py`, `Pruebas/test_redes_caidas.py`.

**Interfaces:**
- `analizar(con, actor, filas: list[dict], kmz) -> {sospechosos, clientes, no_ubicados, resumen}`. Each suspect point gains `nivel`.
- `triangular` = `leer_lista` + `analizar` + `_guardar`. Rows may carry `clave`, which is kept on each client and in `no_ubicados`.
- `_sitio_por_nombre(kmz, codigo, nombre) -> LatLon | None`: the house end of the client's KMZ line whose name words best match the host's words. It requires at least 1 site word in common, and a strictly better match than the next line.

- [ ] Tests:
  - `test_levels_red_when_two_converge_orange_alone` (C10001 + C10002 → `rojo`; C10004 alone → `naranja`);
  - `test_a_site_name_picks_the_place_of_a_client_with_several` (C10001 is also on SPL Q's output 2; the KMZ lines «C10001 Uno Chinandega» near MF A and «C10001 Uno Leon» near MF Otra; the row «C10001 Uno - LEON» places it at MF Otra).
- [ ] Watch them fail; implement; watch them pass; commit.

### Task 2: `zabbix.py`, migration 052, and the API

**Files:** create `visor_rutas/redes/zabbix.py`, `visor_rutas/redes/migraciones/052_zabbix.sql` and `Pruebas/test_redes_zabbix.py`; modify `api.py`, `config.py` and `Pruebas/test_redes_visio_modelo.py` (migration range to 53).

**Interfaces:**
- `problemas(url, token, trigger, *, post=requests.post, timeout=20) -> list[{hostid, host, desde (iso)}]` (`trigger.get`, with Bearer, falling back to `auth`).
- `filas_de_hosts(lista) -> list[row of leer_lista + clave=hostid + host + desde]`.
- `ciclo(con, actor, problemas_actuales, *, kmz) -> snapshot` (it upserts `redes.zabbix_caidas` and writes `redes.caidas_vivo`).
- `caidas_en_vivo(con, actor) -> {activo, actualizado_en, ultima_consulta_ok, error, sospechosos, clientes, no_ubicados, resumen}`.
- `config.Settings`: `zabbix_activo`, `zabbix_url`, `zabbix_token`, `zabbix_intervalo_s` and `zabbix_trigger`.

- [ ] Tests:
  - `problemas` sends `trigger.get` with the filter and the Bearer header, and reads the hosts and `lastchange`. With an `error` in the answer it raises `ErrorZabbix`, without the token in the message;
  - `filas_de_hosts` keeps only the hosts with a code, and reads the ID;
  - `ciclo` opens and closes `zabbix_caidas` and writes the snapshot, keyed by host id;
  - `caidas_en_vivo` with nothing saved gives `activo` from the settings and empty lists;
  - config: `ZABBIX_ACTIVO=1` without a token raises.
- [ ] Watch them fail; implement; watch them pass; commit.

### Task 3: the thread at start-up

**Files:** `visor_rutas/redes/zabbix.py` (`arrancar(settings, servicio) -> threading.Thread | None`, `detener()`), `main.py` (`lifespan`).

- [ ] Test `arrancar` returns `None` when off. When on, it runs one cycle with a fake `problemas` and stops on `detener`. Implement and commit.

### Task 4: the live layer, the counter and the «En vivo» tab

**Files:** `visor_rutas/web/redes/ubicar_corte.js`, `visor.html`, `visor.css`, and `Pruebas/test_visor_pagina_ubicar_corte.py`.

- [ ] Page test `test_live_outages_are_drawn_on_the_map_without_opening_a_tab`:
  - `caidas_en_vivo` stubbed with 1 red point (2 clients) and 1 orange client;
  - after load, the map has `.uc-pin-caido` ×3, `.uc-marca-sospecha` ×1, `path.uc-luz-sin` and `path.uc-luz-naranja`;
  - the counter `.uc-vivo-contador` reads «3 caídos · 1 corte probable»;
  - the «En vivo» tab lists them.
- [ ] Implement it (poll every 30 s while the page is open; redraw only when `actualizado_en` changes; never move the map); watch it pass; commit.
