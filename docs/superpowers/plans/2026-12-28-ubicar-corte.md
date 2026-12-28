# Ubicar corte con la traza OTDR — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Con la coordenada (o el código) de un cliente y el metraje de una traza OTDR, dar el punto del posible corte sobre el trazo del KMZ de la fibra exacta del cliente y una captura como la que se manda a las cuadrillas.

**Architecture:** Dos módulos nuevos en `visor_rutas/redes`: `enlace_kmz.py` (cada cable de la red hecha a mano con su trazo en el KMZ, guardado y revisable) y `ubicar_corte.py` (cliente → recorrido de su fibra hasta el nodo → caminar el metraje). La captura sale de `mapa_corte.py` (raíz, junto a `mapa_ruta.py`, reusando sus teselas y dibujo). En la página, la vista «Problemas» pasa a ser «Ubicar corte» con una pestaña de enlace y otra de registros anteriores.

**Tech Stack:** Python 3.13, psycopg 3 + PostGIS, Pillow/staticmap (como `mapa_ruta.py`), JS sin framework (Leaflet), pytest + Edge sin ventana (`Pruebas/arnes_pagina.py`).

**Spec:** `docs/superpowers/specs/2026-12-28-ubicar-corte-design.md`

## Global Constraints

- Sin React; HTML + JS como el resto del visor, con el tema oscuro del paso 2.
- No tocar `.env`, claves, puertos, `Dockerfile` ni `docker-compose.yml`.
- No se descuentan reservas: el metraje de la traza se camina tal cual.
- No se cambia el archivo KMZ ni `red_puntos` / `red_lineas`; el trazo a mano (`redes.cables.geom`) no se toca.
- En discrepancia entre KMZ y red hecha a mano gana la red hecha a mano.
- Umbrales en `business_rules.yaml`, sección nueva `ubicar_corte`: `radio_cliente_m: 30`, `coinciden_m: 30`, `enlace_min_ratio: 0.8`, `enlace_max_ratio: 1.6`, `enlace_punta_m: 60`, `margen_caja_m: 150`.
- Captura: recorrido azul `#1a1aff`, postes como puntos blancos, cuadro amarillo `#ffd400` con cuatro rayitas, coordenada en amarillo con 5 decimales (`12.12345, -86.12345`) y halo oscuro, ~300 m de ancho, sin leyenda.
- Puntas de la traza (texto exacto del formulario): «Desde el cliente (hacia el nodo)», «Desde el splitter del cliente, hacia el cliente», «Desde el splitter del cliente, hacia la alimentación», «Desde el nodo (hacia el cliente)». Claves internas: `cliente`, `splitter_cliente`, `splitter_nodo`, `nodo`.
- Pares válidos de dos trazas: `cliente`+`splitter_cliente`, `cliente`+`nodo`, `splitter_nodo`+`nodo`.
- Ninguna prueba toca la base real del KMZ: el KMZ se pasa como objeto (`kmz=`) o se reemplaza `lienzo.conexion_kmz`, como en `Pruebas/test_redes_lienzo_kmz.py`.

## Review Focus

1. Un cliente cuyo código está en dos lugares del esquema (dos sedes / dos hilos): se devuelven las opciones y no se elige uno a ciegas → prueba en Task 3.
2. Una sangría en el camino hacia el nodo (el hilo sigue por dos lados): se toma el camino que llega al nodo y el detalle lo avisa → prueba en Task 3.
3. Metraje 0, negativo o con coma decimal («1.234,5» / «1234,5»): 0 y negativo se rechazan con mensaje; la coma decimal se acepta → prueba en Task 4.
4. La base del KMZ no responde: el cálculo sigue con los trazos guardados y los trazos a mano, y lo avisa; enlazar responde un error claro → pruebas en Task 2 y Task 4.
5. Un cable redibujado después de enlazado: su enlace se descarta y el cálculo usa el trazo a mano hasta el próximo enlace → prueba en Task 2.

## Rulings tomados al planear (desviaciones del spec)

- La coordenada del cliente se busca directo en las líneas de clientes del KMZ (`red_lineas` cuyo nombre empieza con `C` + dígitos, la misma fuente de «COORDENADA CLIENTES»), no en la carpeta de Mis lugares: esa carpeta es de un usuario y puede no existir para quien consulta. Mismo resultado, sin depender de quién la sincronizó.
- En vez de `kmz_md5`, al terminar `actualizar_red.sincronizar` (que es lo que cambia `red_lineas`) se borran los enlaces no `manual` y se lanza el reenlace en un hilo aparte (`enlace_kmz.reenlazar_en_fondo`), como `vincular_visio.reenlazar_tras_importar`. El reenlace depende de `red_lineas`, no del archivo.
- Un cable al que se le cambian los vértices o los extremos pierde su enlace (cualquier estado): se borra la fila y el cálculo usa el trazo a mano hasta el próximo enlace.
- Cliente de `mufa_clientes` (listado en una mufa sin hilo ni puerto): no tiene fibra en el esquema → aviso «el cliente no tiene hilo asignado en el esquema» y no se calcula.

---

### Task 1: Trazo de un cable sobre el KMZ (puro) y reglas

**Files:**
- Create: `visor_rutas/redes/enlace_kmz.py`
- Modify: `business_rules.yaml` (sección `ubicar_corte`)
- Test: `Pruebas/test_redes_enlace_kmz.py`

**Interfaces:**
- Consumes: `ruta_red.ruta_por_lineas(origen, destino, lineas, cfg) -> (metros, puntos) | None` (cfg con `snap_m`, `attach_origin_m`, `attach_client_m`, `max_straight_m`).
- Produces:
  - `configuracion(reglas: dict | None) -> dict` con las 6 claves de `ubicar_corte` y sus valores por defecto.
  - `trazo_cable(a: LatLon, b: LatLon, a_mano: list[LatLon], lineas: list[list[LatLon]], cfg: dict) -> dict` → `{"estado": "enlazado"|"revisar"|"sin_trazo", "puntos": [LatLon], "longitud_m": float, "motivo": str | None}`. `a`/`b` son las puntas (punto KMZ de la mufa o su coordenada); `a_mano` el trazo a mano para comparar largos.
  - `largo_m(puntos: list[LatLon]) -> float` (haversine).

- [ ] **Step 1: Pruebas que fallan**

```python
def test_a_cable_follows_the_kmz_line_between_its_ends():
    # KMZ: an L-shaped line 12.1000,-86.3000 -> 12.1000,-86.2990 -> 12.1010,-86.2990 ; hand trace: the straight diagonal
    r = enlace_kmz.trazo_cable((12.1000, -86.3000), (12.1010, -86.2990), [(12.1000, -86.3000), (12.1010, -86.2990)],
                               [[(12.1000, -86.3000), (12.1000, -86.2990), (12.1010, -86.2990)]], enlace_kmz.configuracion(None))
    assert r["estado"] == "enlazado" and 215 < r["longitud_m"] < 222 and r["puntos"][0] == (12.1000, -86.3000)

def test_a_kmz_path_much_longer_than_the_hand_trace_is_to_review():   # ratio > 1.6
    ...assert r["estado"] == "revisar" and "1,6" in r["motivo"] or "largo" in r["motivo"]

def test_an_end_far_from_any_kmz_line_has_no_trace():                # > enlace_punta_m from the line
    ...assert r["estado"] == "sin_trazo" and r["puntos"] == []

def test_the_rules_come_from_business_rules_with_defaults():
    cfg = enlace_kmz.configuracion({"ubicar_corte": {"radio_cliente_m": 25}})
    assert cfg["radio_cliente_m"] == 25 and cfg["coinciden_m"] == 30 and cfg["enlace_max_ratio"] == 1.6
```

- [ ] **Step 2:** `.venv/Scripts/python.exe -m pytest Pruebas/test_redes_enlace_kmz.py -q` → FAIL (`No module named ... enlace_kmz` / atributo).
- [ ] **Step 3: Implementar.** `trazo_cable` llama a `ruta_red.ruta_por_lineas` con `attach_origin_m = attach_client_m = cfg["enlace_punta_m"]`; sin camino → `sin_trazo`; con camino, `ratio = metros / largo_m(a_mano)` fuera de `[min, max]` → `revisar` con motivo «el trazo del KMZ mide X m y el hecho a mano Y m»; si no, `enlazado`. Los puntos empiezan en `a`. Agregar la sección `ubicar_corte` a `business_rules.yaml` con los valores de Global Constraints.
- [ ] **Step 4:** misma orden → PASS.
- [ ] **Step 5: Commit** `enlace con el KMZ: el trazo de un cable sobre las líneas del KMZ (enlazado / revisar / sin trazo)`.

### Task 2: Enlace guardado, revisión e invalidación

**Files:**
- Create: `visor_rutas/redes/migraciones/048_cable_trazos_kmz.sql`
- Modify: `visor_rutas/redes/enlace_kmz.py`, `visor_rutas/redes/api.py`, `visor_rutas/redes/red.py` (invalidar al editar), `visor_rutas/redes/actualizar_red.py` (reenlazar tras sincronizar), `Pruebas/conftest.py` (fixture autouse que anula `enlace_kmz.reenlazar_en_fondo`)
- Test: `Pruebas/test_redes_enlace_kmz.py`

**Interfaces:**
- Consumes: Task 1; `lienzo.coincidencias_kmz(elementos, kmz, cambios) -> {elemento_id: {"id","lat","lon","distancia_m"}}`; `lienzo.conexion_kmz()`.
- Produces:
  - Tabla `redes.cable_trazos_kmz(cable_id bigint PK REFERENCES redes.cables, geom geometry(LineString,4326) NULL, longitud_m numeric(12,2), estado text CHECK IN ('enlazado','revisar','sin_trazo','manual'), motivo text, lineas_kmz bigint[], usar_a_mano boolean NOT NULL DEFAULT false, version int NOT NULL DEFAULT 1, actualizado_en timestamptz, actualizado_por bigint REFERENCES redes.usuarios)`.
  - `lineas_en_caja(kmz, oeste, sur, este, norte) -> list[list[LatLon]]` (lee `red_lineas` por la conexión `kmz`).
  - `enlazar(con, actor, *, proyecto_id: int | None = None, kmz=None) -> {"ok"?, "conteo": {estado: n}}` — solo administradores; recorre los cables activos (de un proyecto o de todos), no pisa `manual`. Sin KMZ → `DatosInvalidos`/error «No se pudo leer el KMZ».
  - `estado_enlace(con, actor, *, proyecto_id: int | None = None) -> {"conteo": {...}, "pendientes": [{"cable_id","nombre","proyecto","estado","motivo","a_mano":[LatLon],"kmz":[LatLon]}]}`.
  - `corregir_enlace(con, actor, *, cable_id: int, accion: "aceptar"|"a_mano"|"camino", puntos: list[LatLon] | None = None, version: int) -> {"enlace": {...}}` — administradores y editores del proyecto; `camino` arma el trazo con `ruta_red` restringido a las líneas que tocan los `puntos` clicados; todas dejan `estado='manual'` (`a_mano` con `usar_a_mano=true`).
  - `trazos_de(con, cable_ids: list[int]) -> {cable_id: {"puntos": [LatLon], "estado": str} }` — solo `enlazado` y `manual` sin `usar_a_mano` (lo que usan Task 3 y Task 7).
  - `reenlazar_en_fondo() -> None`.
  - API: `"enlazar_kmz"`, `"estado_enlace_kmz"` (en `SOLO_LECTURA`), `"corregir_enlace_kmz"`.

- [ ] **Step 1: Pruebas que fallan** (con el fixture `mundo` de `test_redes_hilo_clientes.py` y un `KmzFalso` que responde `red_puntos` y `red_lineas`):
  - `test_linking_saves_each_cable_with_its_kmz_trace_and_counts_by_state` — «Distribución» con línea del KMZ → `enlazado`; «Otro» sin línea → `sin_trazo`; `conteo == {"enlazado": 1, "sin_trazo": 1}`.
  - `test_only_an_administrator_links` → `SinPermiso` para un editor.
  - `test_a_manual_correction_is_not_overwritten_by_a_new_link`.
  - `test_redrawing_a_cable_drops_its_link` — `red.guardar` con vértices nuevos → `trazos_de` ya no lo trae (Review Focus 5).
  - `test_without_the_kmz_database_linking_says_so` — `conexion_kmz` devuelve `None` → error con «KMZ» (Review Focus 4).
  - `test_accept_and_use_hand_trace_need_the_current_version` — versión vieja → `ConflictoVersion`.
- [ ] **Step 2:** `pytest Pruebas/test_redes_enlace_kmz.py -q` → FAIL.
- [ ] **Step 3: Implementar** migración, funciones y registros en `METODOS`. Puntas: `coincidencias_kmz` sobre los dos extremos; sin coincidencia, la coordenada del elemento. Caja: el sobre de las puntas y el trazo a mano más `margen_caja_m`. En `red.guardar`, al actualizar un cable cuyo `vertices`, `origen_id` o `destino_id` cambió: `DELETE FROM redes.cable_trazos_kmz WHERE cable_id = %s`. En `actualizar_red.sincronizar`, tras confirmar: borrar los no `manual` y llamar `enlace_kmz.reenlazar_en_fondo()` (hilo daemon con su propia conexión del pool, actor sistema; los errores solo se registran en el log).
- [ ] **Step 4:** `pytest Pruebas/test_redes_enlace_kmz.py Pruebas/test_redes_fase3.py -q` → PASS (la segunda prueba que `red.guardar` sigue igual; si el archivo no existe, usar `-k "red_ and guardar"`).
- [ ] **Step 5: Commit** `enlace con el KMZ: guardado, revisión (aceptar / otro camino / trazo a mano) y se rehace al cambiar el cable o el KMZ`.

### Task 3: Cliente y recorrido de su fibra hasta el nodo

**Files:**
- Create: `visor_rutas/redes/ubicar_corte.py`
- Test: `Pruebas/test_redes_ubicar_corte.py`

**Interfaces:**
- Consumes: `trazado._Red`, `trazado._Trazado.por_hilo / extremo`, `trazado._otro_extremo`; `enlace_kmz.trazos_de`, `enlace_kmz.configuracion`.
- Produces:
  - `cliente_por_coordenada(kmz, lat: float, lon: float, radio_m: float) -> {"codigo","nombre","casa": LatLon, "acometida": [LatLon], "distancia_m"}` (casa → red) o `None` + el más cercano para el aviso. Lee de `red_lineas` las líneas cuyo nombre empieza con `C\d{3,7}`; la casa es la punta de la línea más cercana a la coordenada.
  - `ubicaciones(con, actor, codigo: str) -> list[{"tipo": "hilo"|"puerto", "mufa_id", "mufa", "hilo_id"?, "splitter_id"?, "numero"?, "texto"}]` desde `hilo_servicios` (la mufa es el extremo del cable donde el hilo no tiene conexión; si los dos o ninguno, una opción por extremo) y `puerto_servicios`.
  - `recorrido(con, actor, ubicacion: dict, *, casa: LatLon | None, acometida: list[LatLon] | None) -> {"tramos": [Tramo], "splitter_indice": int | None, "fin": "nodo"|"sin_continuidad", "avisos": [str]}` con `Tramo = {"tipo": "acometida"|"cable", "cable": {"id","nombre"} | None, "hilo": int | None, "desde": str, "hasta": str, "puntos": [LatLon], "fuente": "kmz"|"a_mano"|"recta", "longitud_m": float}` ordenados de la casa al nodo. `splitter_indice` = índice del primer tramo después del splitter del cliente (la frontera para `splitter_*`); `None` si no hay splitter (entonces `splitter_*` se rechaza con «este cliente no tiene splitter en su camino»). Además `"splitters": [{"mufa", "nombre", "salida": int, "despues_de_tramo": int}]` para el detalle (hilo del cliente = `tramos[0 o 1]["hilo"]`, puerto = `splitters[0]["salida"]`, hilo de alimentación = `tramos[splitter_indice]["hilo"]`).

- [ ] **Step 1: Pruebas que fallan.** Fixture `red_corte`: proyecto con Nodo N (12.1000, -86.3000), MF Spl (12.1000, -86.2990), MF Cli (12.1000, -86.2980); cables «Alimentación» N→MF Spl y «Distribución» MF Spl→MF Cli (rectos); en MF Spl un splitter 1x8 con la entrada fusionada a Alimentación H1 y la salida 3 a Distribución H3; cliente C12345 en Distribución H3 en MF Cli. Pruebas:
  - `test_the_path_goes_from_the_client_through_its_splitter_to_the_node` — tramos `["Distribución H3", "Alimentación H1"]`, `splitter_indice == 1`, `fin == "nodo"`, largos ≈ 108.9 m cada uno (±1).
  - `test_the_drop_is_the_client_line_of_the_kmz` — con `acometida` dada, el primer tramo es `tipo == "acometida"`, `fuente == "kmz"`.
  - `test_a_linked_cable_uses_its_kmz_trace_else_the_hand_one` — con un enlace `enlazado` en Distribución, `fuente` `kmz` / `a_mano`.
  - `test_a_client_in_two_places_returns_both_options` (Review Focus 1).
  - `test_a_tap_on_the_way_takes_the_path_that_reaches_the_node` (Review Focus 2) — sangría en MF Spl; aviso con «sangría».
  - `test_a_coordinate_finds_the_nearest_client_line_within_30_m` y `..._farther_says_who_is_nearest`.
  - `test_a_client_without_fibre_in_the_scheme_says_so` (`mufa_clientes` solo).
- [ ] **Step 2:** `pytest Pruebas/test_redes_ubicar_corte.py -q` → FAIL.
- [ ] **Step 3: Implementar.** Desde la ubicación: hilo → si tiene conexiones en la mufa, `t.extremo(...)` por cada una; si no, `t.por_hilo(hilo, otro_extremo)`; puerto → `t.extremo` desde la entrada de ese splitter (salida → entrada). De los caminos, el que termina en `nodo`; si ninguno, el más largo con `fin = "sin_continuidad"`. Cada `tramo` del trazado se convierte con su trazo (`trazos_de`, si no la `geom` a mano del cable) orientado desde `desde` hacia `hasta`.
- [ ] **Step 4:** misma orden → PASS.
- [ ] **Step 5: Commit** `ubicar corte: el cliente (por coordenada o código) y el recorrido de su fibra hasta el nodo`.

### Task 4: Caminar el metraje, dos trazas y la llamada `ubicar_corte`

**Files:**
- Modify: `visor_rutas/redes/ubicar_corte.py`, `visor_rutas/redes/api.py`
- Test: `Pruebas/test_redes_ubicar_corte.py`

**Interfaces:**
- Consumes: Task 3.
- Produces:
  - `caminar(linea: list[LatLon], metros: float) -> {"punto": LatLon, "indice_tramo": int, "pasado_m": float}` sobre la polilínea completa (concatenada) del recorrido.
  - `metraje(valor) -> float` — acepta «1234», «1234,5», «1.234,5», «1,234.5»; ≤ 0 o vacío → `DatosInvalidos({"metraje": "..."})`.
  - `ubicar(con, actor, *, coordenada: str | None = None, codigo: str | None = None, ubicacion: int | None = None, trazas: list[{"desde": str, "metros": Any}], kmz=None) -> dict` con `{"cliente", "opciones"? (si hay varias ubicaciones y no vino `ubicacion`), "tramos", "puntos": [{"traza": 1|2, "lat","lon","cable","hilo","desde_mufa","a_m"}], "corte": {"lat","lon","cuadros": [[LatLon, LatLon]]}, "coinciden": bool | None, "suma_vs_recorrido": {...} | None, "poste_cercano": {...} | None, "avisos": [str]}`. Se registra en la auditoría (`repositorio.auditar` o el que usen los demás módulos) con cliente y metrajes.
  - API: `"ubicar_corte"` en `METODOS` (no en `PERMITIDOS_GUEST`).
- [ ] **Step 1: Pruebas que fallan** (fixture `red_corte`):
  - `test_from_the_client_the_point_is_that_many_metres_along_the_fibre` — 150 m desde `cliente` cae en Alimentación a ≈ 41 m de MF Spl (±2).
  - `test_from_the_splitter_towards_the_node` — `splitter_nodo` 50 m → en Alimentación a 50 m de MF Spl.
  - `test_from_the_node_crosses_the_splitter_towards_the_client` — `nodo` 150 m → en Distribución.
  - `test_a_trace_longer_than_the_path_warns_and_stays_at_the_end` — aviso «pasa del final del recorrido por».
  - `test_two_traces_that_meet_give_one_box_at_the_midpoint` (`cliente` 100 + `nodo` 120 en recorrido de ≈ 217.8 m) y `test_two_traces_that_do_not_meet_give_two_boxes_and_a_warning` («no coinciden por»).
  - `test_an_invalid_pair_of_traces_is_refused` (`cliente` + `splitter_nodo`).
  - `test_metres_accept_decimal_comma_and_refuse_zero` (Review Focus 3).
  - `test_without_the_kmz_database_it_uses_saved_traces_and_says_so` (Review Focus 4) — con `codigo`, `kmz` caído: calcula y avisa «sin la base del KMZ».
- [ ] **Step 2:** `pytest Pruebas/test_redes_ubicar_corte.py -q` → FAIL en las nuevas.
- [ ] **Step 3: Implementar.** La polilínea completa es la concatenación de los tramos (casa → nodo). Por punta: `cliente` camina desde el inicio; `nodo` desde el final hacia atrás; `splitter_cliente` desde el inicio del tramo `splitter_indice` hacia atrás; `splitter_nodo` desde ahí hacia adelante. Dos trazas: si `distancia ≤ coinciden_m`, un cuadro que encierra los dos puntos (con mínimo 15 m de lado) y la coordenada del punto medio; si no, un cuadro por punto y el aviso. Poste cercano: el `red_puntos` con «poste» en la categoría más cercano (≤ 50 m), solo informativo.
- [ ] **Step 4:** `pytest Pruebas/test_redes_ubicar_corte.py Pruebas/test_redes_enlace_kmz.py -q` → PASS.
- [ ] **Step 5: Commit** `ubicar corte: caminar el metraje desde cualquiera de las cuatro puntas y con dos trazas`.

### Task 5: La captura

**Files:**
- Create: `mapa_corte.py`
- Modify: `visor_rutas/redes/ubicar_corte.py` (añade `"imagen"`: data URL PNG o `None` + aviso)
- Test: `Pruebas/test_mapa_corte.py`

**Interfaces:**
- Consumes: de `mapa_ruta`: `SIZE`, `TILE_SIZE`, `_tiles`, `_label`, `_dot`, `_font`, `_lon_to_x`/`_lat_to_y` y la sesión falsa de `Pruebas/test_mapa_ruta.py` como patrón.
- Produces: `generar(recorrido: list[LatLon], cuadros: list[{"centro": LatLon, "lado_m": float, "texto": str}], postes: list[LatLon], *, imagery_url: str | None = None, timeout_s: float = 10) -> bytes | None` (PNG; `None` si no hay teselas, sin lanzar).
- [ ] **Step 1: Pruebas que fallan:**
  - `test_the_picture_has_the_blue_path_the_yellow_box_and_the_coordinate` — con teselas falsas verdes: hay píxeles ≈ `#1a1aff` y ≈ `#ffd400`; el tamaño es `SIZE`.
  - `test_two_boxes_fit_in_the_picture` — los dos cuadros dentro de la imagen.
  - `test_without_tiles_it_returns_none` — sesión que responde 500 → `None`.
  - `test_the_window_is_about_300_m_wide` — con un solo cuadro, el zoom elegido deja entre 250 y 450 m de ancho.
- [ ] **Step 2:** `pytest Pruebas/test_mapa_corte.py -q` → FAIL.
- [ ] **Step 3: Implementar.** Zoom: el mayor (≤ 19) que muestra todos los cuadros con margen y no deja menos de 250 m de ancho; centro en el punto medio de los cuadros. Dibujo: recorrido azul ancho 4, postes `_dot` blancos r=5 dentro de la imagen, cuadro amarillo ancho 4 con rayitas de `lado/2` desde el centro de cada lado hacia afuera, texto `_label` amarillo a la derecha (izquierda si no cabe). En `ubicar`, `imagen = "data:image/png;base64,..."` o `None` + aviso «no se pudo bajar la imagen satelital».
- [ ] **Step 4:** `pytest Pruebas/test_mapa_corte.py Pruebas/test_redes_ubicar_corte.py -q` → PASS.
- [ ] **Step 5: Commit** `ubicar corte: la captura como la que se manda a las cuadrillas`.

### Task 6: Vista «Ubicar corte» en lugar de «Problemas»

**Files:**
- Create: `visor_rutas/web/redes/ubicar_corte.js`
- Modify: `visor_rutas/web/visor.html` (vista `problemas`: título, formulario, resultado, pestañas «Ubicar corte» · «Enlace con el KMZ» · «Registros anteriores»; quitar `#er-problemas`), `visor_rutas/web/redes/problemas.js` (solo lectura dentro de su pestaña: sin «Nuevo», sin editar ni eliminar), `visor_rutas/web/redes/editor_mapa.js` (quitar la capa y el filtro de problemas y el «Reportar problema» del inspector), `visor_rutas/web/tema.css` (estilos oscuros del formulario y resultado)
- Test: `Pruebas/test_visor_pagina_ubicar_corte.py`; actualizar `Pruebas/test_visor_pagina_fase6.py` y `test_visor_pagina_roles.py` donde esperan el alta de problemas o `#er-problemas`.

**Interfaces:**
- Consumes: `Redes.llamar("ubicar_corte", {...})` de Task 4/5.
- Produces: `window.UbicarCorte = { abrir(), ubicar(datos) }`.
- [ ] **Step 1: Pruebas que fallan** (stubs de `Redes.llamar` con `window.__stubs`, como en las pruebas de página existentes):
  - `test_the_menu_item_opens_cut_finder_with_its_four_starting_points` — botón del menú dice «Ubicar corte»; el select tiene los cuatro textos de Global Constraints.
  - `test_the_second_trace_only_offers_the_opposite_ends` — elegida `cliente`, la segunda ofrece `splitter_cliente` y `nodo`.
  - `test_the_result_shows_the_picture_the_coordinate_and_the_detail` — `img` con el data URL, botón «Copiar» de la coordenada, lista de tramos y avisos.
  - `test_several_places_ask_which_one` — respuesta con `opciones` → lista para elegir y se vuelve a llamar con `ubicacion`.
  - `test_old_problems_are_read_only` — pestaña «Registros anteriores» sin botón de nuevo ni de eliminar.
  - `test_the_map_editor_has_no_problem_icons` — `#er-problemas` no existe.
- [ ] **Step 2:** `pytest Pruebas/test_visor_pagina_ubicar_corte.py -q` → FAIL.
- [ ] **Step 3: Implementar.** Formulario: «Cliente (coordenada o código)», «Metraje (m)», «Desde», «+ Traza desde la otra punta», «Ubicar». Resultado: imagen, «Descargar PNG» (`a[download]`), «Copiar imagen» (`navigator.clipboard.write` con `ClipboardItem`; si no se puede, aviso), coordenada con «Copiar», detalle (cliente, hilo del cliente, puerto del splitter, hilo de alimentación, tramos con fuente KMZ / a mano, dónde cae, poste cercano), avisos en amarillo. Versión `?v=` nueva en los JS tocados.
- [ ] **Step 4:** `pytest Pruebas/test_visor_pagina_ubicar_corte.py Pruebas/test_visor_pagina_fase6.py Pruebas/test_visor_pagina_roles.py -q` → PASS.
- [ ] **Step 5: Commit** `ubicar corte: la vista reemplaza Problemas (los registros viejos quedan para ver)`.

### Task 7: Revisión del enlace en la página y cables dibujados por su trazo del KMZ

**Files:**
- Create: `visor_rutas/web/redes/enlace_kmz.js`
- Modify: `visor_rutas/web/visor.html` (pestaña «Enlace con el KMZ»), `visor_rutas/redes/red.py` (`red()` agrega `trazo_kmz` a cada cable con `trazos_de`), `visor_rutas/redes/lienzo.py` (igual en los cables del esquema), `visor_rutas/web/redes/editor_mapa.js` (dibuja `trazo_kmz` si existe y el cable no se está editando), `visor_rutas/web/redes/lienzo.js` (igual, pasando cada punto por la misma conversión lat/lon → lienzo de las cajas)
- Test: `Pruebas/test_visor_pagina_enlace_kmz.py`, `Pruebas/test_redes_enlace_kmz.py` (que `red()` trae `trazo_kmz`)

**Interfaces:**
- Consumes: `estado_enlace_kmz`, `enlazar_kmz`, `corregir_enlace_kmz` de Task 2.
- Produces: `window.EnlaceKmz = { abrir() }`.
- [ ] **Step 1: Pruebas que fallan:**
  - `test_the_network_of_a_project_brings_the_kmz_trace_of_linked_cables` (Python).
  - `test_the_link_tab_shows_counts_and_the_cables_to_review` — conteos por estado y filas de `revisar` / `sin_trazo`.
  - `test_opening_a_cable_shows_hand_and_kmz_traces_on_the_map` — dos polilíneas (gris punteada y azul).
  - `test_accept_and_hand_trace_call_the_server_with_the_version`.
  - `test_link_all_is_only_for_administrators` — un editor no ve «Enlazar con el KMZ».
  - `test_the_map_editor_draws_a_linked_cable_by_its_kmz_trace` — la polilínea del cable tiene los puntos de `trazo_kmz`.
- [ ] **Step 2:** `pytest Pruebas/test_visor_pagina_enlace_kmz.py -q` → FAIL.
- [ ] **Step 3: Implementar.** «Elegir otro camino»: modo de clic sobre el mapa (controles comunes: clic pone punto, Ctrl+clic no, Enter termina) y se manda `accion: "camino", puntos`.
- [ ] **Step 4:** `pytest Pruebas/test_visor_pagina_enlace_kmz.py Pruebas/test_redes_enlace_kmz.py Pruebas/test_visor_pagina_lienzo.py -q` → PASS.
- [ ] **Step 5: Commit** `enlace con el KMZ: revisión en la página y los cables enlazados se dibujan sobre la calle`.

## Cierre

- [ ] Correr: `.venv/Scripts/python.exe -m pytest Pruebas -q -k "redes or visor or mapa" -p no:cacheprovider` y comparar con `main` (los que ya fallaban antes: `test_visor_pagina_mapa_tiles`, `test_visor_pagina_sin_circulos`, `test_visor_pagina_superpuestos` intermitente).
- [ ] Probar con Jan en http://localhost:5730 con un cliente real de una zona ya diagramada antes de subir.
