# Clase del splitter y curvas entre tarjetas apiladas — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Elegir si un splitter es primario o secundario, colorear automáticamente sus conexiones y evitar que las conexiones entre tarjetas apiladas crucen las tarjetas.

**Architecture:** Columna nueva `redes.splitters.clase`; el editor de mufa (Konva, `editor_mufa.js`) calcula la clase efectiva (columna o, si es NULL, el nombre) y de ella el tipo de las conexiones que tocan un splitter. Las rutas `ruta`/`rutaOla` aprenden a rodear los marcos cuando los dos puertos miran al mismo lado.

**Tech Stack:** FastAPI + psycopg + PostgreSQL (migraciones SQL numeradas), JavaScript + Konva, pruebas pytest + Edge headless (`Pruebas/arnes_pagina.py`).

**Spec:** `docs/superpowers/specs/2026-12-15-clase-splitter-design.md`

## Global Constraints
- Colores: primario `#c99a06` en la tarjeta (banda de conexión `#d4a017`, como hoy), secundario `#8e24aa`, sin clase `#4f6d8f`.
- `clase` ∈ {NULL, 'primario', 'secundario'}; NULL = automático por el nombre (/SECUNDARI/ → secundario, /PRIMARI|PRINCIPAL/ → primario).
- Textos en español; no se quita funcionalidad; commit solo cuando el usuario diga «Realiza el commit y el push».

## Review Focus
- Splitter nuevo (id temporal) con clase elegida: la clase debe guardarse en el INSERT, no solo en el UPDATE.
- Conexión salida de primario → entrada de secundario: banda dorada (gana la salida, ambas reglas dan primario).
- Conexión que toca un secundario y tiene `tipo` guardado distinto (p. ej. 'continuidad'): se ve la del splitter; con sangría, roja.
- Selección mixta (una conexión con splitter y otra sin él) en «Tipo de conexión»: solo cambian las que no tocan splitter.
- Tarjetas apiladas cuyos puertos miran a la izquierda: la curva rodea por la izquierda.

---

### Task 1: Columna `clase` en el servidor

**Files:**
- Create: `visor_rutas/redes/migraciones/047_clase_splitter.sql`
- Modify: `visor_rutas/redes/mufa.py` (leer: SELECT de splitters incluye `clase`; guardar: `valores["clase"]` validado), `visor_rutas/redes/repositorio.py` (COLUMNAS["splitters"] incluye "clase" si existe esa lista)
- Test: `Pruebas/test_redes_clase_splitter.py`

**Interfaces:**
- Produces: cada splitter en `mufa.leer(...)["splitters"]` trae `"clase": None | "primario" | "secundario"`; `mufa.guardar` acepta `splitters[i]["clase"]` (None / "" → NULL; otro valor → `DatosInvalidos`).

- [ ] Step 1: test `test_splitter_class_is_saved_read_and_validated`: crear splitter con `clase="secundario"` (id nuevo) → `leer` devuelve "secundario"; editarlo a `"primario"` → "primario"; a `""` → None; `"otro"` → `DatosInvalidos`.
- [ ] Step 2: correrlo y verlo fallar.
- [ ] Step 3: migración `ALTER TABLE redes.splitters ADD COLUMN IF NOT EXISTS clase text` + CHECK (`clase IS NULL OR clase IN ('primario','secundario')`); validación en `mufa.py`.
- [ ] Step 4: `pytest Pruebas/test_redes_clase_splitter.py Pruebas/test_redes_tipo_conexion.py -q` → PASS.

### Task 2: Campo «Clase», color de la tarjeta y de las conexiones

**Files:**
- Modify: `visor_rutas/web/visor.html` (select `mu-ob-clase` en `#mu-ob-splitter`: "" Automático (por el nombre) / primario / secundario), `visor_rutas/web/redes/editor_mufa.js`
- Test: `Pruebas/test_visor_pagina_clase_splitter.py`

**Interfaces:**
- Consumes: `clase` de Task 1.
- Produces (en `editor_mufa.js`): `claseDeSplitter(s) -> "primario"|"secundario"|null`; `tipoPorSplitter(x) -> "primario"|"secundario"|null` (salida de secundario → secundario; salida de primario → primario; entrada de primario o secundario → primario; con dos splitters gana la salida); `tipoDeConexion(x) = x.sangria ? "sangria" : tipoPorSplitter(x) || x.tipo || null`. `colorSplitter` usa `claseDeSplitter`. `claseSplitter` desaparece.
- «Tipo de conexión»: si toda la selección toca splitters → select deshabilitado con «Automático (splitter)»; `cambiarTipoElegidas` ignora las que tocan splitter (salvo elegir «sangria»).
- Aviso no bloqueante (`Redes.estadoEn` en la barra, tipo "aviso") al crear una conexión entrada-de-secundario ↔ salida-de-secundario: «Un splitter secundario debe alimentarse de un primario».

- [ ] Step 1: test de página: mufa con splitter A (clase primario por el select) y B (nombre sin clase, clase secundario por el select); conexiones hilo→entrada A, salida A→entrada B, salida B→hilo, y hilo→salida B creada al revés. Asserts: tarjetas A `#c99a06`, B `#8e24aa`; bandas `["#8e24aa","#8e24aa","#d4a017","#d4a017"]` ordenadas; tras guardar, `clase` en la BD; select «Tipo de conexión» deshabilitado al elegir una de ellas; conexión salida B→entrada de otro secundario muestra el aviso; `p.errores() == []`.
- [ ] Step 2: verlo fallar.
- [ ] Step 3: implementar (formulario lee/escribe `clase`; `aceptarObjeto` la incluye en `datos`).
- [ ] Step 4: correr el test nuevo + `test_visor_pagina_tipos_conexion.py`, `test_visor_pagina_splitter_diseno.py`, `test_visor_pagina_sangria.py` → PASS.

### Task 3: Rutas entre tarjetas apiladas

**Files:**
- Modify: `visor_rutas/web/redes/editor_mufa.js` (`ruta`, `rutaOla`)
- Test: `Pruebas/test_visor_pagina_ruta_apiladas.py`

**Interfaces:**
- Produces: `rutaOla(p1, p2, carril)` — si `p1.salida === p2.salida`, el alcance horizontal desde cada puerto llega más allá del borde exterior de los marcos que cortan la franja vertical entre ambos (`st.marcos`) + 24 px y crece con `|dy| * 0.25` (máx. 280); `ruta` usa la misma x exterior para el tramo vertical.

- [ ] Step 1: test de página: dos cables con tarjetas apiladas (mismo x, y distintos), conexión entre un hilo de cada uno, vista «sueltos» y vista en ángulo recto. Assert: todos los puntos de control / vértices intermedios tienen x > borde derecho de ambos marcos (o < borde izquierdo si los puertos miran a la izquierda).
- [ ] Step 2: verlo fallar.
- [ ] Step 3: implementar.
- [ ] Step 4: test nuevo + `test_visor_pagina_mufa_vista.py`, `test_visor_pagina_acometida.py` → PASS; captura con `CAPTURAS=1` revisada a ojo.

### Task 4: Regresión
- [ ] `pytest Pruebas -q -k "redes or mufa or splitter or sangria or tipos or lienzo"` → sin fallos nuevos (el de gemelos puede tardar bajo carga: repetir aislado).
