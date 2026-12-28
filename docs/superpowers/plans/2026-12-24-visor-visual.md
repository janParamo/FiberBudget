# Paso 2 · Visor — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que el visor tome el estilo del login, con una columna de herramientas a la derecha, un panel abajo al centro para la herramienta activa, la medición simplificada, controles comunes y sin polígono.

**Architecture:**
- Se reacomoda lo que ya existe («camino 1»): los botones y las funciones de hoy cambian de lugar y de estilo.
- `mapa/barra_herramientas.js` arma la columna, sus menús y el panel de abajo. El resto de `#barra` (la franja de abajo) se reparte entre la columna, el panel, «Más» y los chips de la esquina.
- La medición deja de pedir el presupuesto pesado y calcula en vivo el total y el total con reserva. Para eso, la regla de `presupuesto.calcular_metraje_final` se traslada a JS (`mapa/metraje.js`), con parámetros que entrega Python.

**Tech Stack:** HTML, CSS y JS sin framework, Leaflet, Geoman y FastAPI. Pruebas con pytest y Edge sin ventana (`Pruebas/arnes_pagina.py`: `pagina_edge`, `__stubs`).

**Spec:** `docs/superpowers/specs/2026-12-24-visor-visual-design.md` (maquetas aprobadas en `docs/superpowers/specs/maquetas-visor/`: «C» de `barra-herramientas-v2.html` y «2» de `visor-columna.html`).

## Global Constraints

- Sin React ni otro framework, y sin dependencias nuevas.
- Colores del tema oscuro, tomados de `visor_rutas/paginas/tema.css`:
  - fondos `#030817` y `#06163f`;
  - acento `#2f80ff`;
  - activo en celeste `#19b5ff`;
  - violeta `#8f7bff`;
  - texto `#eaf1ff` y texto suave `#9fb6e6`;
  - borde `rgba(110,165,255,.26)`;
  - vidrio `rgba(8,20,54,.8)`.
- El tema claro conserva sus colores. Solo se ajusta lo que haga falta para leer la columna y el panel.
- `visor_rutas/web/tema_oscuro.css` es generado (`herramientas/generar_tema_oscuro.py`): nunca se edita a mano.
- No se cambian las capas del mapa, los colores del KMZ, los íconos de los elementos ni sus fichas.
- No se pierde ninguna función de la franja vieja ni ningún atajo: Ctrl+K, Enter, Esc, Retroceso, N, clic derecho que termina la medida o la ruta a mano, rueda, doble clic que acerca.
- Textos en español, cortos. El panel de medir muestra **solo** el total y el total con reserva. No muestra tramos, puntos contados, instrucciones ni números junto al mouse.
- Rama `mejora-visual`. No se publica en la VM: el paso 1 y el paso 2 se publican juntos, y lo decide Jan.

## Review Focus

- **Guest y lector:** hoy un guest no ve las herramientas de dibujo (`body.es-guest .barra-herramientas { display:none }`), pero sí Captura, Recientes, Medir y Quitar ruta, que están en la franja. En la columna se debe conservar exactamente eso. Prueba en el Task 3, con `body.es-guest`.
- **Modo captura y ventana aparte:** la columna, el panel y los chips se ocultan como hoy se oculta `#barra` (`body.modo-captura`, `body.ventana-aparte`, `body.editando-red`). Prueba en el Task 3.
- **Reserva cuando la regla no llega:** si `reglas_metraje` falla o no responde, el panel muestra solo el total, sin romperse y sin «NaN». Prueba en el Task 2.
- **Ventana angosta (1280 px):** la columna, el zoom, los chips y el panel no se tapan entre sí ni tapan el buscador. Prueba en el Task 3, con `cajas` y `se_cruzan`.
- **Ctrl + clic con el imán:** con Ctrl, un clic cerca de un poste o una mufa tampoco pone un punto pegado. Prueba en el Task 5.

---

### Task 1: Colores del tema oscuro y logo en el menú

**Files:**
- Modify: `visor_rutas/web/tema.css` (variables de `body.tema-oscuro` y las de la barra/dock; la columna y el panel llegan en el Task 3)
- Modify: `herramientas/generar_tema_oscuro.py` (si un color escrito a mano tiene que cambiar), y luego se regenera `visor_rutas/web/tema_oscuro.css`
- Modify: `visor_rutas/web/visor.html` (logo arriba de `#menu-lateral`)
- Test: `Pruebas/test_visor_pagina_tema_nuevo.py` (nuevo)

**Interfaces:**
- Produces: `body.tema-oscuro` con `--primario: #2f80ff`, `--fondo: #030817` o `#06163f` (el que corresponda al fondo principal) y `--texto: #eaf1ff`; un `<img class="menu-logo" src="/auth/logo.svg">` en `#menu-lateral`. Las variables `--fb-*` se repiten en `tema.css` del visor con los mismos nombres que en `paginas/tema.css`, para que los Tasks 3 y 4 las usen.

- [ ] **Step 1: Write the failing test** `test_dark_theme_uses_the_login_colours_and_the_menu_shows_the_icon`:
  - abre `pagina_edge(1366, 768)`, espera `window.Tema`, `Tema.elegir('oscuro')`;
  - `getComputedStyle(document.body).getPropertyValue('--primario').trim() == '#2f80ff'`, `--fb-celeste` `== '#19b5ff'` y `--texto` `== '#eaf1ff'`;
  - `document.querySelector('#menu-lateral img.menu-logo').getAttribute('src') == '/auth/logo.svg'`;
  - `Tema.elegir('claro')`: `--primario` sigue siendo `#2563eb` (el claro no cambia);
  - `await p.errores() == []`.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_tema_nuevo.py -q`. Expected: FAIL (`--primario` es otro valor).
- [ ] **Step 3: Implement.**
  - Cambiar las variables de `body.tema-oscuro` en `tema.css` a los valores de las Global Constraints.
  - Pasar el dock, los paneles, los menús y las ventanas del tema oscuro a fondo azul marino o vidrio, con borde `rgba(110,165,255,.26)`.
  - Casillas y botones primarios en `#2f80ff`. Íconos activos del menú lateral en `#19b5ff`.
  - Agregar el logo, de 30 px, arriba de los ítems del menú.
  - Regenerar `tema_oscuro.css` con `.venv/Scripts/python.exe herramientas/generar_tema_oscuro.py`.
- [ ] **Step 4: Run** the same test plus `Pruebas/test_visor_pagina_fase1.py Pruebas/test_visor_pagina_roles.py`. Expected: PASS.
- [ ] **Step 5: Commit** `visor: tema oscuro con los colores del login y el ícono en el menú`.

### Task 2: Regla del metraje final para el navegador (`reglas_metraje` + `mapa/metraje.js`)

**Files:**
- Modify: `visor_rutas/ventana_web.py` (método `reglas_metraje`), `visor_rutas/api_web.py` (`"reglas_metraje": Metodo(TODOS)`)
- Create: `visor_rutas/web/mapa/metraje.js`; agregar el `<script>` en `visor_rutas/web/visor.html` antes de `visor.js`
- Test: `Pruebas/test_metraje_navegador.py` (nuevo)

**Interfaces:**
- Produces:
  - Python: `Api.reglas_metraje() -> {"ok": True, "route": {"safety_margin": float, "reserve_interval_m": float, "reserve_percent": float, "connection_reserve_m": float, "slack_per_endpoint_m": float, "metraje_multiplo_m": float}}`, con los valores de `rules["route"]` (0 si falta).
  - JS: `window.Metraje = { cargar(api) -> Promise<void>, final(distanciaM: number) -> number | null }`. `final` devuelve `null` mientras no hay reglas o si fallaron.

- [ ] **Step 1: Write the failing tests:**
  - `test_reglas_metraje_gives_the_route_numbers_of_the_rules`: `crear_api_prueba().reglas_metraje()` es `ok`, y sus claves son las seis de arriba con los valores de `main.load_rules(main.settings.rules_path)["route"]`.
  - `test_the_browser_final_length_matches_python`: en `pagina_edge`, `await Metraje.cargar(window.pywebview.api)`. Para `d` en `[0, 1, 16.4, 67, 145, 299.9, 300, 300.1, 410.5, 1234.56, 5000]`, `Metraje.final(d)` es igual a `presupuesto.calcular_metraje_final(d, reglas)`.
  - `test_without_rules_the_final_length_is_null`: con `window.__stubs.reglas_metraje = () => ({ok:false, error:'x'})`, `await Metraje.cargar(...)`, entonces `Metraje.final(100) === null`, sin errores en la página.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_metraje_navegador.py -q`. Expected: FAIL (no existe `reglas_metraje`).
- [ ] **Step 3: Implement.**
  - `reglas_metraje` lee las reglas con `main.load_rules(main.settings.rules_path)`.
  - `Metraje.final` traslada exactamente `presupuesto.calcular_metraje_final` y `redondear_metraje`:
    - total = `distancia·(1+safety_margin) + ceil(d/intervalo)·intervalo·porcentaje + connection_reserve + 2·slack`, con la reserva periódica solo si intervalo > 0 y porcentaje > 0;
    - se redondea a 6 decimales;
    - luego `ceil(round(total/múltiplo, 6))·múltiplo`, si el múltiplo es mayor que 0.
- [ ] **Step 4: Run** the same tests. Expected: PASS.
- [ ] **Step 5: Commit** `metraje final también en el navegador (misma regla que Python) para verlo mientras se mide`.

### Task 3: Columna de herramientas, «Más», chips de la esquina; sin franja y sin polígono

**Files:**
- Modify: `visor_rutas/web/mapa/barra_herramientas.js` (rehacer la columna), `visor_rutas/web/visor.html` (quitar `<footer id="barra">` y el bloque `#medir-ayuda`; mover los controles), `visor_rutas/web/tema.css` (estilos de la columna, el menú y los chips), `visor_rutas/web/visor.css` y `visor_rutas/web/lugares/mis_lugares.css` (las reglas de ocultar que hoy nombran `#barra`)
- Modify: `visor_rutas/web/paleta.js` (las herramientas salen de la columna nueva; sin polígono), `visor_rutas/web/lugares/mis_lugares.js` (quitar «Agregar polígono» del menú de carpetas, ~línea 844; el polígono sigue pudiendo verse, editarse y borrarse)
- Modify (pruebas viejas que nombran la franja): `test_visor_pagina_fase3.py`, `test_visor_pagina_captura.py`, `test_visor_pagina_fase1.py`, `test_visor_pagina_roles.py`, `test_visor_ventana_aparte.py`, `test_visor_pagina_lienzo_nombres.py`, `test_visor_pagina_fase4c.py`, `test_visor_pagina_medicion.py` (solo el selector de inicio), `test_mfa_navegador.py:191` (revisar: `#barra` ahí es otra cosa, el medidor de la clave; no se toca si no es la franja)
- Test: `Pruebas/test_visor_pagina_columna.py` (nuevo)

**Interfaces:**
- Consumes: variables `--fb-*` del Task 1.
- Produces:
  - `<aside id="herramientas" class="columna-herramientas">` dentro de `#mapa`, que contiene `<nav id="barra-herramientas" class="barra-herramientas">`. Los botones llevan `data-bh` en este orden: `mano, medir, dibujar, red, cable, ruta-mano, mas`.
  - Menú flotante `#bh-menu` (a la izquierda de la columna):
    - para `dibujar`: `data-bh="marca"`, `data-bh="ruta"`;
    - para `mas`: `data-bh="importar"`, `"masivas"`, `"recientes"`, `"captura"`, `"borrar-medidas"`, `"limpiar"`, `"postes"`.
  - `red` llena el panel del Task 4 con chips `data-bh="nodo"|"mufa"|"poste"|"cliente"|"odf"`.
  - `BarraHerramientas.iniciar({accion(id)})` y `BarraHerramientas.marcarActivo(id|null)` siguen con la misma firma. `accion` recibe los mismos ids de hoy (`marca`, `ruta`, `medir`, `mufa`, …, `importar`, `masivas`, `postes`), más los nuevos `mano`, `ruta-mano`, `recientes`, `captura`, `borrar-medidas` y `limpiar`. Los nuevos hacen lo que hacían `#ruta-mano`, `#hist-btn`, `#captura`, `#borrar-medidas` y `#limpiar`. `mano` hace lo de Esc sobre la herramienta activa.
  - Esquina: `<div id="esquina-mapa">` con `#abrir-paleta` y `#estado-modo` (mismos ids y comportamiento).
  - `#historial`, `#coord` y `#generar` conservan sus ids. Su contenedor cambia de lugar; el desplegable de Recientes abre junto a la columna.
  - Para el guest se ocultan `dibujar`, `red`, `cable`, `importar`, `masivas`, `ruta-mano` y `postes`, como hoy. Quedan `mano`, `medir`, `mas` (con recientes, captura, borrar-medidas y limpiar).
  - El zoom de Leaflet pasa a `bottomright`, debajo de la columna, con el mismo estilo.

- [ ] **Step 1: Write the failing tests** in `test_visor_pagina_columna.py`:
  - `test_the_tools_are_a_column_on_the_right_and_the_bottom_strip_is_gone`:
    - en `pagina_edge(1366, 768)`, `[...document.querySelectorAll('#barra-herramientas > [data-bh]')].map(b => b.dataset.bh)` es `['mano','medir','dibujar','red','cable','ruta-mano','mas']`;
    - `document.getElementById('barra') === null`;
    - la caja de `#herramientas` toca el borde derecho de `#mapa` (a menos de 24 px) y su ancho es de 56 px o menos;
    - `#abrir-paleta` y `#estado-modo` están dentro de `#esquina-mapa`;
    - no existe `[data-bh=poligono]` en ningún lugar;
    - `await p.errores() == []`.
  - `test_nothing_of_the_old_strip_is_lost`:
    - clic en `[data-bh=mas]` muestra `#bh-menu` con `data-bh` `['importar','masivas','recientes','captura','borrar-medidas','limpiar','postes']`;
    - clic en `[data-bh=dibujar]` muestra `['marca','ruta']`;
    - con `Paleta`/Ctrl+K, buscar «polígono» no da resultados y buscar «medir» sí.
  - `test_guest_keeps_measure_and_more_but_not_drawing`: con `document.body.classList.add('es-guest')`, `dibujar`, `red`, `cable` y `ruta-mano` tienen `display none`, y `mano`, `medir` y `mas` siguen visibles; en «Más», `importar`, `masivas` y `postes` están ocultos.
  - `test_capture_mode_hides_the_column_corner_and_panel`: con `body.modo-captura`, `#herramientas`, `#esquina-mapa` y `#panel-herramienta` tienen `display none`.
  - `test_at_1280_px_column_zoom_corner_and_search_do_not_overlap`: en `pagina_edge(1280, 720)`, `se_cruzan` es falso para cada par entre `#herramientas`, `.leaflet-control-zoom`, `#esquina-mapa` y `#buscador`.
  - `test_the_folder_menu_has_no_polygon`: abrir el menú de clic derecho de una carpeta de Mis lugares (como en `test_visor_pagina_fase3.py`). Su texto no contiene «polígono» y sí contiene «Agregar ruta».
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_columna.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** según las Interfaces y la maqueta «C»:
  - Píldora de vidrio y botones de 36 px.
  - El activo en celeste (`rgba(25,181,255,.14)` y borde `rgba(25,181,255,.55)`).
  - Los botones con submenú llevan un triangulito.
  - Separador antes de «Más».
  - Clic fuera del menú o Esc lo cierran.
- [ ] **Step 4: Update the old tests** listed under Files, so they check the same thing in the new place:
  - `#barra [data-bh=medir]` pasa a `[data-bh=medir]`;
  - la lista de `data-bh` de `fase3` pasa al orden nuevo, sin `poligono`;
  - la prueba de dibujar un polígono de `fase3` sale, porque ya no hay botón; el orden de capas sigue cubierto con un polígono creado por la API;
  - `captura` usa `[data-bh=captura]` y `#herramientas`;
  - `cajas(barra="#barra")` pasa a `cajas(barra="#herramientas")`, con las mismas reglas de no cruzarse;
  - `#limpiar` y `#ruta-mano` pasan a sus `data-bh`.

  Cada cambio de prueba vieja va con una línea de ruling en el registro.
- [ ] **Step 5: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_columna.py Pruebas/test_visor_pagina_fase3.py Pruebas/test_visor_pagina_captura.py Pruebas/test_visor_pagina_fase1.py Pruebas/test_visor_pagina_roles.py Pruebas/test_visor_ventana_aparte.py Pruebas/test_visor_pagina_lienzo_nombres.py Pruebas/test_visor_pagina_fase4c.py -q`. Expected: PASS.
- [ ] **Step 6: Commit** `visor: herramientas en una columna a la derecha, «Más» y chips en la esquina; sin franja de abajo ni polígono`.

### Task 4: Panel abajo al centro y medición simplificada

**Files:**
- Modify: `visor_rutas/web/mapa/barra_herramientas.js` (panel `#panel-herramienta`), `visor_rutas/web/visor.js` (medición: `iniciarMedicion`, `actualizarAyuda`, `alMoverMouse`, `salirModoMedicion`, `crearMedida`, popup de la medida, `renderPanel` sin «Mis medidas», leyenda y «Copiar resumen» sin «Mis medidas»), `visor_rutas/web/mapa/medicion_total.js` (solo la llamada ligera), `visor_rutas/web/tema.css`
- Modify: `Pruebas/test_visor_pagina_medicion.py` (rehacerla para el comportamiento nuevo), `Pruebas/test_visor_pagina_fase1.py` (la leyenda ya no tiene «Mis medidas»)
- Test: `Pruebas/test_visor_pagina_medicion.py`

**Interfaces:**
- Consumes: `Metraje.final(d)` (Task 2); `[data-bh=medir]` y `[data-bh=borrar-medidas]` (Task 3).
- Produces:
  - `<div id="panel-herramienta" class="panel-herramienta" hidden>`, abajo al centro de `#mapa`, con `#ph-total`, `#ph-final`, `#ph-acciones` y `#ph-ayuda` (una línea).
  - `BarraHerramientas.panel({total: string|null, final: string|null, acciones: [{id, titulo, icono, alClic}], ayuda: string|null})` lo muestra.
  - `BarraHerramientas.panel(null)` lo oculta.
  - Medir pone sus acciones: `deshacer` (Retroceso), `nueva-medida` (N) y `borrar-medidas`.
  - `#nueva-medida`, `#borrar-medidas` y `#medir` dejan de ser botones de la franja. Sus funciones (`nuevaMedida`, `borrarMedidas`, `terminarMedicion`) siguen igual.

- [ ] **Step 1: Rewrite the failing test** `test_visor_pagina_medicion.py`:
  - `test_measuring_shows_only_the_total_and_the_final_length_and_follows_the_mouse`:
    - stub `medir_ruta`: la ligera devuelve `MEDICION`; cuenta las pesadas en `__pesadas`;
    - clic en `[data-bh=medir]`, `#panel-herramienta` visible y clic en (800, 380);
    - `p.mover(1000, 380)` sin hacer clic: `#ph-total` cambia a un valor mayor que 0 m, y `#ph-final` muestra `Metraje.final(total_en_metros)` formateado;
    - `#panel-herramienta` no contiene «Tramo» ni «puntos», ni la palabra «Enter»;
    - clic en (1000, 380) y luego un tercer punto; Enter termina;
    - no hay ninguna `.tooltip-tramo` en la página;
    - `.tooltip-medida` contiene «Medida 1:» y, después de la respuesta ligera, «final 520 m»;
    - `window.__pesadas == 0` tras 2 s;
    - `document.querySelector('.medidas') === null` y el Resumen no contiene «Mis medidas»;
    - el popup de la línea no lista «Tramo» y sí tiene «Copiar medida» y «Borrar»;
    - `await p.errores() == []`.
  - `test_measure_keys_and_panel_buttons_still_work`:
    - N guarda la medida y empieza otra, igual que `#ph-acciones [data-ph=nueva-medida]`;
    - Retroceso quita un punto, igual que `[data-ph=deshacer]`;
    - el clic derecho termina;
    - el doble clic acerca el mapa sin terminar (se conserva lo que hoy prueba esa parte);
    - Esc cancela y oculta el panel;
    - `[data-ph=borrar-medidas]` y `[data-bh=borrar-medidas]` en «Más» borran las medidas.
  - `test_without_rules_the_panel_shows_only_the_total`: con `__stubs.reglas_metraje` fallando antes de cargar la página (`consulta` o `Metraje.cargar` otra vez), al medir `#ph-final` está vacío u oculto, `#ph-total` tiene número y el texto no contiene «NaN».
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_medicion.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **Panel de medir:** `actualizarAyuda(cursor)` calcula `total = distanciaTotal(puntos) + (cursor ? último→cursor : 0)`. Pone `#ph-total = metros(total)` y `#ph-final = "con reserva " + metros(Metraje.final(total))` cuando no es `null`. No muestra texto de tramos. Sin puntos, el total es «0 m».
  - **Medidas guardadas:** `crearMedida` ya no crea las etiquetas de tramo.
  - **Popup de la línea:** sin la lista de tramos ni `MedicionTotal.htmlDetalle`. Muestra solo distancia, metraje final y los botones.
  - **`MedicionTotal.pedir`** hace solo la llamada `medir_ruta(puntos, false)`. Quitar el estado del total, la descarga y los reintentos que ya no se ven. `textoCorto` sigue dando « · final N m».
  - **«Mis medidas»** sale de `renderPanel`, de la leyenda (`visor.js:263`) y del texto de «Copiar resumen». Al crear una medida ya no se llama a `mostrarPestana("resumen")`.
  - **Estilo del panel** según la maqueta «2»: vidrio, el total en 19 px y peso 700 en `#19b5ff`, el final en `#9fb6e6`, botones de ícono de 17 px.
- [ ] **Step 4: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_medicion.py Pruebas/test_visor_pagina_fase1.py Pruebas/test_visor_pagina_columna.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `medir: solo el total y el total con reserva, en el panel de abajo y siguiendo el mouse; sin tramos ni «Mis medidas»`.

### Task 5: Controles comunes en medir, ruta a mano y editar ruta; panel de las demás herramientas

**Files:**
- Modify: `visor_rutas/web/visor.js` (`alClicMapa` de medir), `visor_rutas/web/mapa/editar_ruta.js` (clic con Ctrl, Enter en editar, panel con total y final, sin `#medir-ayuda`), `visor_rutas/web/lugares/mis_lugares.js` y `visor_rutas/web/lugares/dibujar_red.js` (sus ayudas largas pasan a una línea en `BarraHerramientas.panel({ayuda})`)
- Modify: `Pruebas/arnes_pagina.py` (`clic(..., modificadores=0)`, que se pasa como `modifiers` a `Input.dispatchMouseEvent`; 2 es Ctrl)
- Test: `Pruebas/test_visor_pagina_controles.py` (nuevo); `Pruebas/test_visor_pagina_fase4c.py` (si nombra la ayuda vieja)

**Interfaces:**
- Consumes: `BarraHerramientas.panel(...)` (Task 4), `[data-bh=ruta-mano]` (Task 3).
- Produces:
  - En medir y ruta a mano, un clic con `originalEvent.ctrlKey || originalEvent.metaKey` no pone un punto.
  - En editar ruta, Enter llama a `terminar()`.
  - Ruta a mano y editar ruta muestran en el panel `total = metros(r.datos.ruta.distancia_m)` y `final = "con reserva " + metros(r.datos.ruta.metraje_final_m)` después de cada recálculo, y «—» mientras no hay ninguno. No se usa `#medir-ayuda`, que ya no existe.

- [ ] **Step 1: Write the failing tests** in `test_visor_pagina_controles.py`:
  - `test_ctrl_click_never_puts_a_point_when_measuring`: medir, clic normal en (800, 380), `p.clic(1000, 380, modificadores=2)` y `p.clic(1010, 385, modificadores=2)` cerca del mismo lugar. Enter da una medida que **no** se crea (menos de dos puntos), con el mensaje de cancelada. Luego, con dos clics normales, la medida sí se crea.
  - `test_ctrl_click_never_snaps_a_point_to_a_pole`: como el anterior, pero con el Ctrl+clic sobre un poste de la red de prueba (el imán): sigue sin punto.
  - `test_hand_route_uses_the_same_controls_and_the_panel`:
    - con la ruta generada como en `test_visor_pagina_fase4c.py`, clic en `[data-bh=ruta-mano]`;
    - Ctrl+clic no pone punto; los clics normales sí;
    - el panel muestra el total y el total con reserva tras el recálculo (stub de `calcular_con_ruta` con `distancia_m: 410.5`, `metraje_final_m: 520.25`): `#ph-total` contiene «410» y `#ph-final` contiene «520»;
    - el clic derecho termina; Enter termina.
  - `test_enter_ends_editing_a_generated_route`: «✎ Editar ruta» y luego Enter. El modo de edición termina (`window.EditarRuta.activo` falso o la capa editable ya no está) y el panel se oculta.
  - `test_other_tools_show_a_one_line_help_in_the_panel`: con `[data-bh=cable]`, `#ph-ayuda` es una sola línea (sin «·», o como mucho 80 caracteres) y `#ph-total` está oculto. Con `[data-bh=red]`, `#panel-herramienta` tiene los cinco chips; un clic en «Mufa» y otro en el mapa abren la ventana de datos de la mufa, como hoy.
- [ ] **Step 2: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_controles.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Agregar el chequeo de Ctrl al principio de los manejadores de clic de medir y de `editar_ruta`. En editar, registrar `alTecla` también en el modo `editar` (solo Enter y Esc).
  - Mover las ayudas de `mis_lugares.js`, `dibujar_red.js` y `editar_ruta.js` al panel, en una línea, por ejemplo «Clic en el elemento de inicio, el recorrido y el final».
  - El clic derecho que termina la medida o la ruta a mano sigue funcionando.
- [ ] **Step 4: Run** `.venv/Scripts/python.exe -m pytest Pruebas/test_visor_pagina_controles.py Pruebas/test_visor_pagina_fase4c.py Pruebas/test_visor_pagina_medicion.py Pruebas/test_visor_pagina_fase3.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `medir, ruta a mano y editar ruta: clic pone, Ctrl+clic no, Enter termina; las demás herramientas con su ayuda de una línea en el panel`.

### Task 6: Suite completa del visor y revisión de Jan

**Files:** ninguno nuevo.

- [ ] **Step 1: Run** `.venv/Scripts/python.exe -m pytest Pruebas/ -q -k "visor or metraje or web_navegador or mfa_web or login" > <workspace>/task-6-tests.log` and read the tail. Expected: todo pasa. Si una prueba vieja falla por la franja, arreglarla como en el Task 3, Step 4, con su ruling.
- [ ] **Step 2:** Arrancar el servidor local en el puerto 5730 y pedirle a Jan que revise el visor (Ctrl+F5): la columna, «Más», medir, ruta a mano y los colores.
- [ ] **Step 3:** Subir la rama `mejora-visual` a GitHub (`git push`), como pidió Jan. Sin fusionar a `main` y sin publicar en la VM.
