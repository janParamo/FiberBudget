# Nuevo aspecto de las pantallas de entrada — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Las cuatro pantallas de entrada (login, olvido, mfa, cuenta) con el estilo «A · Escena abierta», el ícono D y un tema compartido que luego usarán el visor y las otras apps.

**Architecture:** Solo HTML, CSS y JavaScript sin framework, servidos por FastAPI desde `visor_rutas/paginas/` en `/auth/*`. Un `tema.css` con los tokens; `estilo.css` con lo propio de la entrada; un `entrada.js` común que pone el ojo en las contraseñas y llena el pie de seguridad. El servidor marca en cada página si la verificación en dos pasos está encendida (`data-mfa`).

**Tech Stack:** FastAPI (`visor_rutas/web_auth.py`), HTML/CSS/SVG, JavaScript del navegador, pytest + Edge sin ventana (`Pruebas/arnes_pagina.py`).

**Spec:** `docs/superpowers/specs/2026-12-23-login-visual-design.md`

## Global Constraints

- Nada de React, Node, compilación, ni cambios en `Dockerfile`, `docker-compose.yml`, `.env` o la VM.
- Colores (exactos): fondo `#030817` → `#06163f`; azul `#2f80ff`; celeste `#19b5ff`; violeta `#8f7bff` (solo hilos y degradado del título); campos `#e9f0ff`; ok `#5fe0a0`; aviso `#f2d98b`; error `#ff8a8a`.
- Letra: `system-ui, "Segoe UI", Roboto, sans-serif`; títulos en peso 800. Sin fuentes externas.
- Íconos de línea estilo Lucide: `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`, `stroke-width="1.8"`, puntas redondeadas.
- Textos del login (exactos): título «Su red de fibra, » + «de la mufa al cliente.» (en degradado); frase «Rutas, postes, mufas y la red de IDEAY en un solo lugar.»; rasgos «Red georreferenciada: KMZ, Visio, mufas y postes», «Rutas y metrajes sobre el mapa», «Presupuesto y BOM de cada conexión»; tarjeta «Bienvenido de vuelta», «Ingrese a la gestión de su red de fibra.», etiquetas «Usuario» y «Contraseña», botón «Continuar», enlace «¿Olvidé mi contraseña?».
- Pie: https → escudo verde + «Conexión cifrada»; http → escudo ámbar con signo + «Red interna de IDEAY»; se agrega « · Verificación en dos pasos activa» solo si `data-mfa="1"`.
- Ojo: `title`/`aria-label` «Mostrar contraseña» / «Ocultar contraseña».
- No cambian los `id` ni el comportamiento de ningún formulario (`form`, `usuario`, `password`, `entrar`, `error` en el login; los de olvido, mfa y cuenta tal como están). El `<title>` del login sigue «Iniciar sesión – Fiber Budget».
- Las páginas siguen enlazando `/auth/estilo.css` y `/auth/red.svg` y contienen «Bienvenido» y «Fiber Budget» (prueba existente en `Pruebas/test_mfa_web.py`).
- Menos de 800 px de ancho: se oculta la parte izquierda (`.heroe`). `prefers-reduced-motion: reduce`: sin animaciones.

## Review Focus

- **Contraseña visible y luego enviar:** el formulario debe mandar la misma contraseña con el ojo abierto o cerrado, y el autocompletado del navegador debe seguir funcionando → la prueba de navegador del Task 3 entra con el ojo abierto.
- **`MFA_HABILITADO` cambia sin reiniciar** (se lee en cada llamada): la marca `data-mfa` debe salir de `mfa.habilitado()` en cada petición, no al arrancar → prueba del Task 2 con 1 y luego 0 en el mismo proceso.
- **La caché de `/auth/*` es de una hora:** las páginas HTML no se cachean (`no-store`), pero `estilo.css` sí; nombrar el archivo común nuevo (`tema.css`, `entrada.js`) evita que un navegador con el `estilo.css` viejo vea una mezcla rara → no requiere prueba; anotarlo en el mensaje final a Jan (recargar con Ctrl+F5).
- **El código de 6 dígitos de MFA es `type="password"`:** el ojo no debe aparecer en los campos con clase `codigo` (se ven asteriscos a propósito) → prueba del Task 4.
- **Pantalla angosta (celular):** la tarjeta debe quedar usable a 390 px → prueba de navegador del Task 3 a 390×844 comprueba que `.heroe` está oculto y el botón visible.

---

### Task 1: Tema compartido, archivos comunes públicos e ícono D

**Files:**
- Create: `visor_rutas/paginas/tema.css`, `visor_rutas/paginas/entrada.js` (vacío con su comentario de cabecera; se llena en el Task 3)
- Modify: `visor_rutas/paginas/logo.svg` (ícono D), `visor_rutas/web_auth.py` (servir y eximir de sesión `tema.css` y `entrada.js`), `visor_rutas/web/visor.html` (ícono de la pestaña)
- Test: `Pruebas/test_mfa_web.py`, `Pruebas/test_login.py`

**Interfaces:**
- Produces: rutas públicas `/auth/tema.css` (`text/css`) y `/auth/entrada.js` (`text/javascript`). Variables CSS en `:root` de `tema.css`: `--fb-fondo-1`, `--fb-fondo-2`, `--fb-azul`, `--fb-celeste`, `--fb-violeta`, `--fb-texto`, `--fb-suave`, `--fb-borde` (`rgba(110,165,255,.26)`), `--fb-vidrio` (`rgba(8,20,54,.66)`), `--fb-campo`, `--fb-ok`, `--fb-aviso`, `--fb-error`, `--fb-radio` (`12px`), `--fb-radio-tarjeta` (`22px`), `--fb-sombra` (`0 30px 70px rgba(0,6,30,.65)`), `--fb-letra`. Clase `.fb-ico` (svg de línea: 18×18, `fill:none`, `stroke:currentColor`, `stroke-width:1.8`, puntas redondeadas, `flex:none`).

- [ ] **Step 1: Write the failing tests**

En `test_mfa_web.py`, en `test_the_style_logo_and_picture_of_the_entry_screens_are_public_and_the_other_auth_routes_still_work`, agregar a la tupla de rutas públicas `("/auth/tema.css", "text/css")` y `("/auth/entrada.js", "text/javascript")` (el `len(r.content) > 200` vale también para estas), y luego:

```python
    tema = anonimo.get("/auth/tema.css").text
    assert "--fb-celeste: #19b5ff" in tema and "--fb-azul: #2f80ff" in tema and ".fb-ico" in tema
    logo = anonimo.get("/auth/logo.svg").text
    assert 'aria-label="Fiber Budget"' in logo and logo.count("<circle") >= 8          # the cable cut: sheath, six fibres, centre
```

En `test_login.py`, una prueba nueva:

```python
def test_the_viewer_tab_shows_the_fiber_budget_icon(web):
    _entrar(web)
    assert '<link rel="icon" href="/auth/logo.svg" type="image/svg+xml">' in web.get("/", headers={"Accept": "text/html"}).text
```

(`web` es el `TestClient` del fixture local de `test_login.py`; `_entrar(web)` es el ayudante que ya usan sus pruebas vecinas).

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest Pruebas/test_mfa_web.py::test_the_style_logo_and_picture_of_the_entry_screens_are_public_and_the_other_auth_routes_still_work Pruebas/test_login.py::test_the_viewer_tab_shows_the_fiber_budget_icon -q`
Expected: FAIL (`/auth/tema.css` responde 401/404; el visor no enlaza el ícono)

- [ ] **Step 3: Implement**

- `tema.css`: solo los tokens de *Interfaces* y `.fb-ico`, con los valores de *Global Constraints*. Comentario de cabecera: es el tema compartido de Fiber Budget (entrada ahora; visor, campo, cuadrilla y planificación en sus pasos).
- `entrada.js`: cabecera con su propósito y, para pasar `> 200` bytes, el esqueleto `(function () { "use strict"; window.Entrada = {}; })();` con el comentario.
- `logo.svg`: el ícono D tal como `icoD` de las maquetas (`viewBox="0 0 64 64"`, `role="img"`, `aria-label="Fiber Budget"`): cuadro `rx="15"` con degradado `#0b2c80`→`#050d24` y borde `#2f80ff` al 45 %; anillo `r="21"` con trazo 4.5 en degradado `#2f80ff`→`#7fe0ff`; cinco hilos `r="4"` `#7fe0ff` y uno blanco con brillo radial en (21.2, 25.75); centro `r="4.2"` `#2f80ff`. Hilos en (32,19.5) (42.8,25.75) (42.8,38.25) (32,44.5) (21.2,38.25) (21.2,25.75).
- `web_auth.py`: agregar `"/auth/tema.css"` y `"/auth/entrada.js"` a `EXENTOS_EXACTOS` y `("tema.css", "text/css; charset=utf-8"), ("entrada.js", "text/javascript; charset=utf-8")` al bucle de `_servir_estatico`.
- `visor.html`: en `<head>`, después del `<title>`, `<link rel="icon" href="/auth/logo.svg" type="image/svg+xml">`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: el mismo comando del Step 2, más `Pruebas/test_login.py -q`.
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add visor_rutas/paginas/tema.css visor_rutas/paginas/entrada.js visor_rutas/paginas/logo.svg visor_rutas/web_auth.py visor_rutas/web/visor.html Pruebas/test_mfa_web.py Pruebas/test_login.py
git commit -m "tema compartido, entrada.js público e ícono D del corte del cable (también en la pestaña del visor)"
```

---

### Task 2: El servidor marca en cada página de entrada si la verificación en dos pasos está encendida

**Files:**
- Modify: `visor_rutas/web_auth.py` (`_pagina`), `visor_rutas/paginas/{login,olvido,mfa,cuenta}.html` (`<body data-mfa="?">`)
- Test: `Pruebas/test_mfa_web.py`

**Interfaces:**
- Consumes: `mfa.habilitado() -> bool` (ya existe; lee `MFA_HABILITADO` en cada llamada).
- Produces: cada página servida por `_pagina(nombre: str) -> HTMLResponse` lleva `<body data-mfa="1">` o `<body data-mfa="0">`; el marcador en los archivos es exactamente `data-mfa="?"`.

- [ ] **Step 1: Write the failing test**

```python
def test_the_entry_screens_say_whether_mfa_is_on(web, con_redes, monkeypatch):
    anonimo = TestClient(main.app, follow_redirects=False)
    for pagina in ("/login", "/olvido", "/mfa"):
        assert 'data-mfa="1"' in anonimo.get(pagina).text, pagina
    monkeypatch.setenv("MFA_HABILITADO", "0")                        # read on every request: no restart
    for pagina in ("/login", "/olvido", "/mfa"):
        cuerpo = anonimo.get(pagina).text
        assert 'data-mfa="0"' in cuerpo and 'data-mfa="?"' not in cuerpo, pagina
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.venv\Scripts\python.exe -m pytest Pruebas/test_mfa_web.py::test_the_entry_screens_say_whether_mfa_is_on -q`
Expected: FAIL (no hay `data-mfa`)

- [ ] **Step 3: Implement**

En los cuatro HTML, `<body>` → `<body data-mfa="?">`. En `_pagina`, reemplazar `data-mfa="?"` por `data-mfa="1"` o `"0"` según `mfa.habilitado()` (importar `mfa` desde `visor_rutas` si aún no está importado en el módulo; si importarlo arriba crea un ciclo, importarlo dentro de la función, como ya hace `diagramas_visio.py` con otros módulos).

- [ ] **Step 4: Run it to verify it passes**

Run: el comando del Step 2 y `Pruebas/test_mfa_web.py -q`.
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add visor_rutas/web_auth.py visor_rutas/paginas/login.html visor_rutas/paginas/olvido.html visor_rutas/paginas/mfa.html visor_rutas/paginas/cuenta.html Pruebas/test_mfa_web.py
git commit -m "las pantallas de entrada saben si la verificación en dos pasos está encendida (data-mfa)"
```

---

### Task 3: El login nuevo: escena de hilos, tarjeta de vidrio, ojo y pie que se adapta

**Files:**
- Modify: `visor_rutas/paginas/login.html`, `visor_rutas/paginas/estilo.css` (se reescribe), `visor_rutas/paginas/red.svg` (escena de hilos animada), `visor_rutas/paginas/entrada.js`
- Test: `Pruebas/test_web_navegador.py`, `Pruebas/test_mfa_web.py`

**Interfaces:**
- Consumes: tokens y `.fb-ico` de `tema.css` (Task 1); `data-mfa` en `<body>` (Task 2).
- Produces (los usa el Task 4):
  - Estructura: `<div class="escena"><img class="hilos" src="/auth/red.svg" alt="" aria-hidden="true"><section class="heroe">…</section><main class="vidrio">…</main></div>`; `main.vidrio.sola` para una sola columna centrada.
  - Piezas de `estilo.css`: `.heroe`, `.marca`, `.rasgo`, `.vidrio`, `.icono-tarjeta` (cuadro del ícono sobre el título), `.etiqueta`, `.campo` (claro, con ícono), `.ojo`, `button`/`a.boton` y su variante `.sec`, `.olvido`, `.pie-seguridad`, `#error`, `.aviso`, `.pasos`, `.qr`, `.secreto`, `.codigos`, `.marca-check`, `.seccion`, `.pastilla`, `.caja`, `.barra`, `.botones`, `small.err`, `.mensaje`, `ol.instrucciones`, `[hidden]`.
  - `entrada.js` expone `window.Entrada.textoPie(protocolo: string, mfa: boolean) -> {texto: string, cifrada: boolean}` y `window.Entrada.ponerOjos(raiz: Element = document) -> void`; al cargar, (a) `ponerOjos()` agrega un `button.ojo` a cada `.campo` cuyo `input[type=password]` no tenga la clase `codigo` (sin duplicar si ya lo tiene), y (b) llena cada `.pie-seguridad` con el ícono y `textoPie(location.protocol, document.body.dataset.mfa === "1")`.
  - En las páginas, `entrada.js` se carga con `<script src="/auth/entrada.js" defer></script>` en `<head>`; `tema.css` antes que `estilo.css`.

- [ ] **Step 1: Write the failing tests**

En `test_mfa_web.py`, en la comprobación de las tres páginas (línea del `for pagina in ("/login", "/olvido", "/mfa")`) agregar `"/auth/tema.css" in cuerpo and "/auth/entrada.js" in cuerpo` (fallará para olvido y mfa hasta el Task 4: para este task, sacar `/olvido` y `/mfa` de esa línea con un comentario y devolverlos en el Task 4).

En `test_web_navegador.py`, una prueba nueva con el servidor real (http) y Edge, siguiendo `test_login_then_the_viewer_works_in_a_real_browser`:

```python
def test_the_new_login_eye_footer_and_phone_width(mundo, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")
    # 1366×900, /login:
    #   pie == "Red interna de IDEAY"  (http, sin MFA)
    #   Entrada.textoPie("https:", true) == {texto: "Conexión cifrada · Verificación en dos pasos activa", cifrada: true}
    #   Entrada.textoPie("http:", true).texto == "Red interna de IDEAY · Verificación en dos pasos activa"
    #   hay exactamente un .ojo; #password.type == "password"; clic en .ojo → type "text" y title "Ocultar contraseña"; otro clic → "password" y "Mostrar contraseña"
    #   agregar por JS un <label class="campo"><input class="codigo" type="password"></label>, llamar Entrada.ponerOjos() → sigue habiendo un solo .ojo
    #   (y llamar ponerOjos() dos veces no duplica el ojo del #password)
    #   con el ojo abierto, escribir usuario/clave de ana y requestSubmit() → llega al visor (location.pathname == "/")
    # 390×844, /login:
    #   getComputedStyle(document.querySelector('.heroe')).display == "none"
    #   el botón #entrar está dentro del ancho de la ventana (getBoundingClientRect().right <= 390)
```

(cada comentario es una aserción con `await p.evaluar(...)`/`p.esperar(...)` como en las pruebas vecinas; para el ancho de celular abrir un segundo `navegador(ancho=390, alto=844)`).

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest Pruebas/test_web_navegador.py::test_the_new_login_eye_footer_and_phone_width Pruebas/test_mfa_web.py -q`
Expected: FAIL (no hay `.ojo`, ni `.pie-seguridad`, ni `window.Entrada.textoPie`)

- [ ] **Step 3: Implement `red.svg`**

La escena de `login-a-v2.html` de las maquetas como SVG suelto (`viewBox="0 0 1000 520"`, `preserveAspectRatio="xMidYMid slice"`): cinco hilos con degradado `#19b5ff`(8 %)→`#2f80ff`→`#8f7bff`(15 %), tres pulsos (`stroke-dasharray: 30 900`, 7 s / 9 s / 8 s), cinco nodos que laten (3.5 s), y su propio `<style>` con `@media (prefers-reduced-motion: reduce) { * { animation: none !important } }`. Mantener más de 200 bytes y tipo `image/svg+xml` (prueba existente).

- [ ] **Step 4: Implement `estilo.css`**

Reescribir con las piezas de *Interfaces* y las medidas de la maqueta `login-a-v2.html` (tarjeta `--fb-radio-tarjeta`, padding 26px; título de la tarjeta 23px/800; campos 42px de alto, `--fb-campo`, borde celeste y halo `rgba(25,181,255,.18)` al enfocar; botón 46px, degradado `--fb-azul`→`--fb-celeste`, sombra `0 10px 28px rgba(25,140,255,.45)`; título del héroe `clamp(30px, 3.6vw, 46px)`/800, segunda parte con degradado celeste→`#5b8dff`→violeta). Fondo del `body`: los dos radiales de la maqueta sobre `--fb-fondo-1`→`--fb-fondo-2`. `img.hilos` a pantalla completa, `position: fixed`, `object-fit: cover`, `pointer-events: none`. Pie: borde superior `rgba(110,165,255,.16)`, 11.5px, escudo `--fb-ok` (o `--fb-aviso` con `.pie-seguridad.abierta`). `@media (max-width: 800px)`: `.heroe { display: none }` y la tarjeta a todo el ancho con margen 16px. Variables viejas (`--texto`, `--suave`, `--error`, `--ok`, `--aviso`, `--borde`) se definen como alias de los tokens para que los `style="color:var(--ok)"` en línea de olvido/cuenta sigan funcionando.

- [ ] **Step 5: Implement `entrada.js`**

`textoPie`: `cifrada = protocolo === "https:"`; texto base «Conexión cifrada» o «Red interna de IDEAY»; si `mfa`, agrega « · Verificación en dos pasos activa». El pie pone el escudo con palomita (cifrada) o con signo (abierta, y clase `abierta`). El ojo: `button type="button" class="ojo"` con los dos íconos de Lucide (`eye`, `eye-off`), alterna `input.type` entre `password` y `text` y su `title`/`aria-label`; `tabindex` normal. Íconos: los trazados de la maqueta `login-a-v2.html`.

- [ ] **Step 6: Implement `login.html`**

La estructura de *Interfaces* con los textos de *Global Constraints*: en `.heroe`, `.marca` (`<img src="/auth/logo.svg">` + «Fiber <b>Budget</b>»), `h2` del título, la frase y los tres `.rasgo` con los íconos Lucide `network`, `route` y `file-spreadsheet` (trazados en la maqueta). En `main.vidrio`: `.icono-tarjeta` con `lock`, `h1` «Bienvenido de vuelta», `p.sub`, el formulario con los mismos `id` y atributos de hoy, `label.etiqueta` + `.campo` con íconos `user` y `lock`, botón `#entrar` «Continuar» + ícono `arrow-right`, `#error`, `.olvido` con el enlace a `/olvido`, y `<div class="pie-seguridad" role="note"></div>`. El script del formulario queda igual.

- [ ] **Step 7: Run the tests to verify they pass**

Run: el comando del Step 2, más `Pruebas/test_login.py Pruebas/test_web_navegador.py Pruebas/test_mfa_navegador.py -q`.
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add visor_rutas/paginas/login.html visor_rutas/paginas/estilo.css visor_rutas/paginas/red.svg visor_rutas/paginas/entrada.js Pruebas/test_web_navegador.py Pruebas/test_mfa_web.py
git commit -m "login nuevo: escena de hilos, tarjeta de vidrio, ojo para la contraseña y pie de seguridad que dice la verdad"
```

---

### Task 4: Olvido, verificación en dos pasos y Mi cuenta con el mismo estilo

**Files:**
- Modify: `visor_rutas/paginas/olvido.html`, `visor_rutas/paginas/mfa.html`, `visor_rutas/paginas/cuenta.html`
- Test: `Pruebas/test_mfa_web.py`, `Pruebas/test_web_navegador.py`

**Interfaces:**
- Consumes: estructura, piezas de `estilo.css` y `entrada.js` del Task 3.

- [ ] **Step 1: Write the failing tests**

En `test_mfa_web.py`, devolver `/olvido` y `/mfa` a la comprobación de páginas del Task 3. En `test_web_navegador.py`, una prueba nueva:

```python
def test_mfa_code_field_has_no_eye_and_account_password_fields_do(mundo, monkeypatch):
    monkeypatch.setenv("MFA_HABILITADO", "0")
    # ana entra (como en las pruebas vecinas) y abre /cuenta:
    #   document.querySelectorAll('.campo .ojo').length == 4          (actual, nueva, repetir, x-password)
    #   document.querySelector('.pie-seguridad') === null             (pantalla interna, sin pie)
    # /olvido sin sesión:
    #   document.querySelectorAll('.campo .ojo').length == 2          (nueva, repetir)
    #   document.querySelector('.pie-seguridad').textContent == "Red interna de IDEAY"
```

En `test_mfa_web.py`, junto a la comprobación de páginas: `'class="codigo" type="password"' in anonimo.get("/mfa").text` (el código de 6 dígitos sigue oculto y, por su clase, sin ojo: lo garantiza la prueba de `ponerOjos` del Task 3).

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv\Scripts\python.exe -m pytest Pruebas/test_mfa_web.py Pruebas/test_web_navegador.py::test_mfa_code_field_has_no_eye_and_account_password_fields_do -q`
Expected: FAIL

- [ ] **Step 3: Implement**

- `olvido.html` y `mfa.html`: la misma `.escena` con `img.hilos`, la misma `.heroe` que el login (copia exacta), y su contenido actual dentro de `main.vidrio`. Los avatares redondos pasan a `.icono-tarjeta` (llave para olvido; escudo para mfa). Botones en mayúsculas pasan a tipo oración («Continuar», «Cambiar contraseña», «Ir a iniciar sesión», «Verificar», «Confirmar y activar», «Descargar como .txt»). `<div class="pie-seguridad" role="note"></div>` al final de la tarjeta. Mismos `id`, mismos scripts.
- `cuenta.html`: `.escena` con `img.hilos`, sin `.heroe`, contenido en `main.vidrio.sola` (ancho máx. 560px, centrada); sin pie de seguridad; botones a tipo oración («Cambiar contraseña», «Activar», «Descargar como .txt»).
- Las tres cargan `tema.css`, `estilo.css` y `entrada.js` como el login, y conservan `data-mfa="?"` en `<body>`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python.exe -m pytest Pruebas/test_mfa_web.py Pruebas/test_login.py Pruebas/test_web_navegador.py Pruebas/test_mfa_navegador.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add visor_rutas/paginas/olvido.html visor_rutas/paginas/mfa.html visor_rutas/paginas/cuenta.html Pruebas/test_mfa_web.py Pruebas/test_web_navegador.py
git commit -m "olvido, verificación en dos pasos y Mi cuenta con el estilo nuevo"
```

---

### Task 5: Revisión visual con Jan

**Files:** ninguno (si Jan pide ajustes, cada ajuste es un commit pequeño sobre los archivos de los Tasks 1–4)

- [ ] **Step 1:** Arrancar el servidor local como en la sesión (`.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 5730 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1`) y pedirle a Jan que abra `http://localhost:5730/login` (Ctrl+F5 la primera vez), «¿Olvidé mi contraseña?» y «Mi cuenta».
- [ ] **Step 2:** Correr toda la batería de las pantallas de entrada: `.venv\Scripts\python.exe -m pytest Pruebas/test_login.py Pruebas/test_mfa_web.py Pruebas/test_web_navegador.py Pruebas/test_mfa_navegador.py -q` → todo en verde.
- [ ] **Step 3:** No publicar: la rama `mejora-visual` espera al paso 2 (visor).
