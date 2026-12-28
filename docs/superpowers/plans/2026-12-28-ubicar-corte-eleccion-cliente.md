# Ubicar corte: elegir solo de dónde sale el cliente — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When locating a cut, the program picks the client's place in the scheme on its own. It uses the ID first, then the zone near the coordinate, then the nearest mufa, then the KMZ. The options menu appears only when there is real doubt.

**Architecture:** A new pure function, `elegir_lugar`, in `visor_rutas/redes/ubicar_corte.py` filters and ranks the places that `ubicaciones` returns. `ubicar` calls it before falling back to the menu, and adds the reason to the result as `cliente.eleccion`. The page shows that reason in the result.

**Tech Stack:** Python and FastAPI, PostgreSQL through psycopg, vanilla JS, and pytest with the `redes_base` fixtures.

**Spec:** `docs/superpowers/specs/2026-12-28-ubicar-corte-eleccion-cliente-design.md`

## Global Constraints

- The rules apply in this order: ID → zone (a project with a mufa within 3 km) → nearest mufa → KMZ (ID or name) at the same mufa → options.
- A clear win at the mufa step means the second mufa is ≥ 40 m farther **and** ≥ 1.3 times as far as the first.
- The ID is written `ID` followed by 5–7 digits. It may have spaces; it is compared without spaces and in upper case. It comes from the box or from the description of the nearest KMZ line.
- Names are compared normalized: no accents, no case, words only.
- The note copy uses the texts «Elegido por ID496240», «Elegido por la zona y la mufa más cercana: <mufa> a <n> m», «Elegido por el KMZ: <nombre>» and «Elegido por usted entre <n> lugares».

## Review Focus

- A client with an ID in the box that is not in the scheme: the program falls back to the code rules. It never fails because of an ID that is not found.
- A KMZ line description with no ID: the rules continue by zone.
- Places in a zone the user cannot see are never offered or chosen (`ubicaciones` already filters them).
- A coordinate far from every zone: no place is discarded by zone.
- Code only, without a saved coordinate, in two places: options (the current test stays green).

---

### Task 1: `elegir_lugar` and its use in `ubicar`

**Files:**
- Modify: `visor_rutas/redes/ubicar_corte.py`
- Test: `Pruebas/test_redes_ubicar_corte.py`

**Interfaces:**
- `ubicaciones(...)` also returns `id_servicio`, `nombre`, `lat` and `lon` (the mufa's position) for each place.
- `cliente_por_coordenada(...)` also returns `id_servicio` (from `descripcion`, or `None`) in its `cliente` and `mas_cercano` dicts.
- `elegir_lugar(lugares, *, punto: LatLon | None, id_servicio: str | None, kmz_cliente: dict | None) -> tuple[dict | None, str | None]` returns `(lugar, nota)`, or `(None, None)` when there is real doubt.
- `ubicar(..., coordenada="ID496240")` is accepted, and so is an ID inside the coordinate text.
- The result gains `cliente.eleccion: str`.

- [ ] **Step 1:** Write these failing tests on top of `red_corte`, with a second place added. The `puerto` row at MF Spl's output 5 gets `nombre="Otro"`.
  - `test_the_id_picks_the_place_without_asking`: the hilo row gets `id_servicio='ID496240'`. Then `ubicar(codigo="ID496240")` gives `"puntos" in r` and `r["cliente"]["eleccion"] == "Elegido por ID496240"`.
  - `test_a_coordinate_near_one_mufa_picks_it`: a KMZ line `C12345 Casa Pérez` whose house end is 10 m east of MF Cli. `ubicar(coordenada=…)` picks the hilo place, and the note starts with «Elegido por la zona y la mufa más cercana: MF Cli».
  - `test_two_places_at_the_same_mufa_are_told_apart_by_the_kmz_name`: both places at MF Cli (a second hilo, H4, with `nombre="Otro"`). The KMZ line is named `C12345 Casa Pérez`. The H3 place is picked, with «Elegido por el KMZ».
  - `test_a_zone_far_from_the_coordinate_is_not_offered`: a second project far away (lat 13.0) with the same client. The coordinate is near Jalapa, and the Jalapa place is picked.
  - `test_the_id_of_the_kmz_line_description_is_used`: unit test of `cliente_por_coordenada` with a description `CLIENTE ORO<br>ID 496240`, giving `id_servicio == "ID496240"`. This needs `KmzFalso` to return `descripcion`.
  - `test_a_real_tie_still_asks`: the existing `test_several_places_return_the_options_until_one_is_chosen` stays green.
- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest Pruebas/test_redes_ubicar_corte.py -q -p no:cacheprovider`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement as the Interfaces block says.
  - In `ubicar`, the point is the typed coordinate. Without one, it is the client's single saved coordinate (`casa_guardada` with no `cerca`, only when there is exactly one).
  - The zone filter keeps the projects with a mufa (`redes.elementos` of `tipo` mufa/nodo, not deleted) within 3 km of the point. If none is that close, it keeps all places.
  - When the person chose from the options, the note is «Elegido por usted entre <n> lugares».
- [ ] **Step 4:** Run the same command. Expected: all PASS.
- [ ] **Step 5:** Commit.

### Task 2: the page shows how the place was chosen

**Files:**
- Modify: `visor_rutas/web/redes/ubicar_corte.js`, `visor_rutas/web/visor.html` (the version becomes `?v=6`)
- Test: `Pruebas/test_visor_pagina_ubicar_corte.py`

- [ ] **Step 1:** In the page test, `RESULTADO["cliente"]["eleccion"] = "Elegido por ID496240"`. Assert that `#uc-eleccion` contains that text after locating. The options text becomes «No se pudo decidir solo: … elija por cuál va la fibra medida». Run it and confirm it FAILS.
- [ ] **Step 2:** Add `<p id="uc-eleccion" class="nota">` inside `#uc-resultado`, filled from `r.cliente.eleccion` (hidden when empty), and the new options text.
- [ ] **Step 3:** Run `test_visor_pagina_ubicar_corte.py`. Expected: PASS. Commit.
