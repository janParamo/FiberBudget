# Paso 2 de la mejora visual: el visor

Fecha: 2026-12-24 · Rama: `mejora-visual` (la misma del paso 1) · Antes: `docs/superpowers/specs/2026-12-23-login-visual-design.md`

## Para qué

Jan quiere que el visor se vea de la misma familia que las pantallas de entrada nuevas, para que al entrar no parezca otro programa, y quiere quitar el ruido del mapa. Lo que más le molesta es la barra de herramientas: una franja oscura de lado a lado, con unos 20 controles, que le quita alto al mapa. La referencia es FiberLoom: una barra pequeña y flotante, con un panelito que muestra solo lo de la herramienta activa. Como en el paso 1, la idea es inspirarse en FiberLoom, no copiarlo, y quedarse con la paleta de Fiber Budget.

Al revisar la medición, Jan pidió además quitar lo que no usa: las medidas de cada tramo, los mensajes largos y «Mis medidas» en el Resumen.

## Metas

1. **El tema oscuro toma el estilo del login:** fondo azul marino, celeste como acento, paneles de vidrio e íconos de línea. Los colores salen de `visor_rutas/paginas/tema.css` (paso 1).
2. **La barra de herramientas pasa a una columna flotante a la derecha** (propuesta «C», elegida por Jan). Mientras se usa una herramienta, **su panel sale abajo, al centro del mapa** (versión «2», elegida por Jan).
3. **La medición se simplifica:** sin tramos, con el total moviéndose junto con el cursor y con el total con reserva.
4. **Medir, ruta a mano y editar ruta usan los mismos controles,** y esos controles no se escriben en pantalla.
5. **Se quita la herramienta de polígono.**

## Lo que no se hace (y lo que sería un fracaso)

- No se usa React ni ningún framework. Se sigue con HTML, CSS y JS como hoy.
- No se cambia el mapa: capas base, colores de los troncales y estilos del KMZ, íconos de mufas, postes y clientes, ni la información de cada elemento.
- No se cambia el sitio del menú de la izquierda, del panel «Lugares», del buscador, de la leyenda ni de las ventanas. Solo cambian sus colores y bordes en el tema oscuro.
- **El tema claro no se rediseña** (nadie lo usa). Recibe la barra y los paneles nuevos porque son los mismos para los dos temas, pero se le ajusta solo lo necesario para que se lean bien. Sus colores no se tocan.
- Las cifras en vivo para el cable, la ruta de Mis lugares, etc. («camino 2») quedan para después.
- **Fracaso:** que se pierda una función que hoy está en la barra, que un atajo de teclado deje de funcionar, o que la medición o el dibujo de la red pongan puntos donde no deben.
- No se publica en la VM hasta que este paso esté hecho; entonces se publican juntos el paso 1 y el paso 2. El paso 3 (campo, cuadrilla y planificación) va en otra entrega.

## Cómo se construye: caminos que se consideraron

1. **Reacomodar lo que ya existe (elegido por Jan).** La columna usa los mismos botones y funciones de hoy (`mapa/barra_herramientas.js`). El panel de abajo al centro es uno solo y compartido, y cada herramienta le pone sus datos o su ayuda. La franja de abajo desaparece y sus controles se reparten. Además se hacen los cambios de funciones que pidió Jan: la medición, los controles comunes y quitar el polígono.
2. **Rehacer cada herramienta con su panel y sus cifras en vivo,** como FiberLoom. Es más trabajo y más riesgo, porque toca por dentro la medición, Mis lugares y el dibujo de la red, y agrega funciones nuevas. Se deja para después.

## El diseño

### Colores del tema oscuro

- Las variables de color del tema oscuro del visor (las de `body.tema-oscuro` en `visor_rutas/web/tema.css`) toman los valores de `visor_rutas/paginas/tema.css`:
  - fondo `#030817` / `#06163f`;
  - acento `#2f80ff`, con celeste `#19b5ff` para lo activo;
  - toque violeta `#8f7bff`;
  - texto `#eaf1ff` y texto suave `#9fb6e6`;
  - bordes `rgba(110,165,255,.26)`;
  - vidrio `rgba(8,20,54,.8)` con desenfoque;
  - verde, ámbar y rojo de avisos como en el login.
- `tema_oscuro.css` es **generado** por `herramientas/generar_tema_oscuro.py`. Si un color escrito a mano tiene que cambiar, se cambia en el generador o en `tema.css`, nunca a mano en el archivo generado.
- Menú de la izquierda: arriba va el ícono D (`/auth/logo.svg`). Debajo siguen los íconos de hoy, con el activo en celeste.
- Panel «Lugares», buscador, leyenda, troncales, ventanas y menús contextuales: mismos colores, bordes redondeados y vidrio, sin moverse de sitio.
- Las casillas y los botones se ven como en el login (azul `#2f80ff`, esquinas redondeadas).

### Columna de herramientas (derecha)

- Flota junto al borde derecho del mapa, centrada en vertical. Es una píldora de vidrio con botones de 36 px.
- **Orden:** Mano · Medir · Dibujar ▸ · Agregar a la red ▸ · Cable · Ruta a mano · separador · Más ▸.
  - **Mano:** sale de la herramienta activa (como Esc) y deja el mapa para mirar. Es el estado normal.
  - **Medir:** la medición de hoy, con los cambios de abajo.
  - **Dibujar ▸:** al abrirse ofrece Marca de posición y Ruta (de Mis lugares). Ya no hay Polígono.
  - **Agregar a la red ▸:** al abrirse, el panel de abajo muestra los tipos como chips (Nodo / OLT · Mufa · Poste · Cliente · ODF). Se elige uno y se toca el mapa. Hace exactamente lo mismo que hoy hacen los botones sueltos de mufa, poste, cliente, nodo y ODF: un clic coloca uno y abre su ventana de datos. *Decisión mía:* no se agrega «colocar varios seguidos», porque obligaría a cambiar Mis lugares por dentro, y eso es del camino 2.
  - **Cable:** la herramienta de hoy.
  - **Ruta a mano:** la de hoy (`#ruta-mano`), con los controles comunes.
  - **Más ▸:** abre un menú a la izquierda de la columna con Importar KMZ a la red, Coordenadas masivas, Recientes, Captura del mapa, Borrar medidas, Quitar ruta y Ocultar/mostrar postes. Ocultar postes conserva su aviso de hoy (rojo con la raya mientras están ocultos).
- Debajo de la columna, separado, va el zoom (+ −) de Leaflet con el mismo estilo.
- En la esquina de abajo a la derecha quedan dos chips pequeños: «Comandos Ctrl K» y el estado del servidor (`#estado-modo`, que al hacer clic abre la configuración, como hoy).
- **La franja de abajo (`#barra`) desaparece.** Sus controles van así:
  - herramientas a la columna;
  - Medir a la columna;
  - Nueva medida al panel de medir;
  - Borrar medidas al panel de medir y también a «Más», para poder usarlo sin estar midiendo;
  - Quitar ruta (`#limpiar`) a «Más»;
  - Captura y Recientes a «Más»;
  - Comandos y estado a los chips.

  Ninguna función se pierde. *Decisión mía* sobre dónde va cada uno.
  Los botones de «Más» que hoy se apagan cuando no aplican (Borrar medidas sin medidas, Quitar ruta sin ruta) se ven apagados en el menú.
- El tooltip de cada botón dice qué hace, en una línea corta.
- La paleta de comandos (Ctrl+K, `paleta.js`) sigue encontrando todas las herramientas por su nombre. El polígono ya no aparece.

### Panel de la herramienta activa (abajo, al centro)

- Una cajita de vidrio, centrada abajo, que se ve solo mientras hay una herramienta activa. Debajo lleva, si hace falta, una ayuda de una sola línea, corta.
- **Medir:** solo dos números: el **total** en grande (celeste) y, al lado, «con reserva» con el metraje final. Nada de tramos, de puntos contados ni de instrucciones. A la derecha van tres botones de ícono: deshacer el último punto, guardar y empezar otra medida (lo que hoy hace «Nueva medida»/N) y borrar las medidas.
- **Ruta a mano y editar ruta:** el mismo panel con el total y el total con reserva de la ruta, que el cálculo de hoy ya entrega después de cada cambio (`calcular_con_ruta`). *Decisión mía:* aquí los números se actualizan con cada punto, no con el cursor. Seguir el cursor exigiría muchos cálculos en el servidor o un cálculo nuevo en el navegador, y Jan lo pidió solo para medir.
- **Agregar a la red:** los chips de tipo y la ayuda «Elija el tipo y toque el mapa».
- **Cable y Marca o Ruta de Mis lugares:** la ayuda de hoy, acortada a una línea, y deshacer o terminar donde la herramienta ya los tiene. Sin cifras nuevas (eso es el camino 2).
- Junto al mouse no se muestra ningún número.

### Medición

- **El total va con el cursor.** Mientras se mueve el mouse, el total del panel ya incluye el tramo desde el último punto hasta el puntero (con el imán de hoy), sin esperar al clic. La línea punteada de guía sigue igual.
- **El total con reserva también va con el cursor.** Se calcula con la misma regla que `main.calcular_metraje_final` (reserva de conexión y 20 % de cada bloque de 300 m). Al terminar, el número debe ser **exactamente** el que da Python. El constructor decide si traslada la regla a JS, con los parámetros de `business_rules.yaml` pedidos una vez, o si pide el número a Python con poca espera.
- **Sin tramos:** las medidas guardadas ya no muestran la etiqueta de cada tramo (`tooltip-tramo`). El globo que sale al hacer clic en la línea tampoco los lista.
- En el mapa queda la etiqueta del final de cada medida, como hoy: «Medida 1: 190,0 m · final 290 m».
- **«Mis medidas» sale del Resumen** (tarjeta, leyenda y «Copiar resumen»). Al terminar una medida ya no se abre el panel de Resumen.
- *Decisión mía:* como el total en dinero solo se veía en «Mis medidas» y en el globo, **ya no se pide el presupuesto pesado de la medida** (`medir_ruta(puntos, true)`, que tarda de 10 a 30 s con LibreOffice). Así desaparece también el error que Jan vio en la captura. Sí se sigue pidiendo el metraje (`medir_ruta(puntos, false)`) para la etiqueta. El globo de la línea muestra la distancia, el metraje final y los botones Copiar y Borrar.
- El mensaje largo de ayuda de medir (`#medir-ayuda`, con Enter, N, Retroceso y Esc escritos) desaparece.

### Controles comunes: medir, ruta a mano y editar ruta

- **Clic:** pone un punto. En editar ruta, el clic en el punto medio de un tramo sigue agregando uno.
- **Ctrl + clic:** nunca pone un punto. Así se puede hacer clic o arrastrar con Ctrl para mover el mapa sin dejar un punto sin querer.
- **Arrastrar sin Ctrl** sigue moviendo el mapa, como hoy, porque arrastrar no pone puntos. En editar ruta, arrastrar un punto lo sigue moviendo.
- **Enter:** termina el trazo. En editar ruta, termina la edición.
- **Clic derecho en el mapa** sigue terminando la medida y la ruta a mano, como hoy, para no quitar un atajo que ya se usa. *Decisión mía.*
- Siguen igual, sin escribirse en pantalla: **Retroceso** (quita el último punto), **Esc** (cancela), **la rueda** (acerca o aleja), **N** (nueva medida, solo en medir) y **clic derecho en un punto** (lo quita, en editar ruta).
- **El doble clic** sigue acercando el mapa sin terminar, como hoy.
- Nada de esto se escribe en pantalla. El tooltip de cada botón puede recordar «Enter termina» en pocas palabras.

### Quitar el polígono

- Polígono desaparece de la barra, de la paleta de comandos y del menú de clic derecho de las carpetas de Mis lugares («Agregar polígono», decisión de Jan). Ya no queda ninguna forma de dibujar un polígono nuevo.
- Los polígonos ya guardados en Mis lugares (incluidos los que llegan de un KMZ) se siguen viendo, abriendo, editando y borrando como hoy.

## Pruebas y entrega

- Como en el paso 1: pruebas primero (pytest en `Pruebas/`, Edge sin ventana para lo que se ve) y cada cambio con su prueba.
- Puntos que deben quedar cubiertos:
  - que no se pierda ninguna función de la franja vieja;
  - el total con el cursor;
  - que el total con reserva coincida con el de Python;
  - que Ctrl + clic no ponga puntos;
  - que Enter termine en las tres herramientas;
  - que no quede ninguna etiqueta de tramo;
  - que «Mis medidas» ya no esté en el Resumen;
  - que el polígono no esté en la barra pero los polígonos guardados se sigan viendo.
- Las pruebas de hoy que dependen de la franja vieja (por ejemplo `#medir`, `#nueva-medida`, `#borrar-medidas`, `#barra`) se actualizan para el lugar nuevo de cada control, sin perder lo que comprobaban.
- Jan revisa en el servidor local antes de seguir. Al terminar, el paso 1 y el paso 2 se publican juntos en la VM.

## Lo que queda al constructor

- Los nombres de clases e ids nuevos, cómo se reparte el código en archivos y el ancho exacto de la columna y del panel, siguiendo las maquetas aprobadas. Están en `docs/superpowers/specs/maquetas-visor/`: `barra-herramientas-v2.html` (Jan eligió «C») y `visor-columna.html` (Jan eligió «2»), cada una con su captura `.png`. En las maquetas, la ayuda larga y «colocar varios seguidos» eran solo ejemplos; manda este documento.
- Cómo calcular en vivo el total con reserva, siempre que coincida con Python.
- Qué textos cortos llevan los tooltips y las ayudas de una línea.
- Cómo se ve la columna en pantallas angostas. El visor es de escritorio: basta con que nada quede tapado a 1280 px de ancho.
