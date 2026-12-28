# Caídas masivas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Paste the list of down clients and get the suspect points. Each point has a mufa, a coordinate, a splitter and its clients, and is shown on the map pulsing red. Each triangulation is saved.

**Architecture:**
- `ubicar_corte.recorrido` also returns `cadena`, the keys from the house to the node.
- A new module, `visor_rutas/redes/caidas.py`, reads the list, places each client, finds the deepest common key (or groups the clients), and saves the result in `redes.caidas`.
- The page gets a «Caídas masivas» tab in Ubicar corte, and a view on the visor map.

**Tech Stack:** Python and psycopg, vanilla JS and Leaflet, and pytest with `redes_base`.

**Spec:** `docs/superpowers/specs/2026-12-28-caidas-masivas-design.md`

## Global Constraints

- The order of the keys is: splitter and fibre first, then cable. When there is no common key, the clients are grouped by the last fibre (the one from the node) and the grouping repeats inside each group.
- A client in doubt uses the zones of the clients already placed. If it is still in doubt, it goes to `no_ubicados` with «está en N lugares y no se pudo decidir».
- Coordinates are written «lat, lon» with 5 decimals, like the cut.

## Review Focus

- An empty list, or one with no codes: a clear error, «pegue la lista de clientes caídos (C12345 …)».
- A client repeated in the list is placed once.
- A list where nobody can be placed: no suspects, only `no_ubicados`.
- A client whose fibre does not reach the node: it takes part with the chain it has.
- Projects the user cannot see: their clients count as «no está en el esquema de ninguna zona que usted vea».

---

### Task 1: the chain in `recorrido`, and `caidas.triangular`

**Files:** modify `visor_rutas/redes/ubicar_corte.py`; create `visor_rutas/redes/caidas.py` and `visor_rutas/redes/migraciones/051_caidas.sql`; modify `visor_rutas/redes/api.py`; test in `Pruebas/test_redes_caidas.py`.

**Interfaces:**
- `recorrido(...)["cadena"]` is a list of entries `{"clave": str, "tipo": "splitter"|"fibra"|"cable", "mufa": {id, nombre, lat, lon}, "splitter": str|None, "cable": str|None, "tramo": int}`.
  - The keys are `"s:<id>"`, `"f:<cable>:<hilo>"` and `"c:<cable>"`.
  - `tramo` is how many of the result's `tramos` lie before the point, red included.
- `caidas.leer_lista(texto) -> list[{codigo, id_servicio, nombre, olt, puerto, onu, linea}]`
- `caidas.triangular(con, actor, *, lista: str, kmz=None) -> {sospechosos: [...], clientes: [...], no_ubicados: [...], resumen: str, caida_id}`
- `caidas.caidas_guardadas(con, actor, *, texto=None)` and `caidas.caida_guardada(con, actor, *, id)`
- New API methods: `triangular_caidas`, plus `caidas_guardadas` and `caida_guardada` (both read-only).

- [ ] **Step 1:** Write the failing tests. The fixture network:
  - The node feeds MF Prin by F1 H1. SPL principal's output 1 goes to MF A and output 2 to MF B.
  - MF A has SPL A, with C1 on output 1 and C2 on output 2. MF B has SPL B, with C3 on output 1.
  - The node also feeds MF Otra by F2 H1, through SPL Q, with C4.

  The tests:
  - `leer_lista` reads Jan's format: the code, the ID with any separator, the OLT, the port and the ONU.
  - C1 and C2 give one suspect: SPL A at MF A.
  - C1 and C3 give SPL principal at MF Prin.
  - C1, C3 and C4 give two suspects: MF Prin (C1, C3) and MF Otra (C4).
  - An unknown code goes to `no_ubicados`.
  - A repeated client is counted once.
  - An empty list gives `DatosInvalidos`.
  - Each client brings `ruta_mapa` and `casa`.
  - A triangulation is saved and can be opened again.
- [ ] **Step 2:** Run them and watch them fail. Implement. Run them again until they PASS. Commit.

### Task 2: the «Caídas masivas» tab and the map

**Files:** `visor_rutas/web/visor.html`, `visor_rutas/web/redes/ubicar_corte.js`, `visor_rutas/web/visor.css`, and the test `Pruebas/test_visor_pagina_ubicar_corte.py`.

- [ ] **Step 1:** Write the failing page test, `test_mass_outage_tab_triangulates_and_shows_the_suspects`:
  - the tab is `[data-uc-pestana="caidas"]`;
  - the input is `#uc-caidas-lista`, and the button `#uc-triangular` calls `triangular_caidas` with `{lista}`;
  - `#uc-caidas-resultado` shows the mufa, the splitter, the coordinate and «2 de 3 ubicados»;
  - `#uc-caidas-mapa` draws the red pins (`.uc-pin-caido`) and the suspect markers (`.uc-marca-sospecha`) on the map.
- [ ] **Step 2:** Implement it, run it until it PASSES, and commit.
