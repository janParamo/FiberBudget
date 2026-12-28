# Ubicar un corte de fibra con la traza OTDR — diseño

Fecha: 2026-12-28 · Rama sugerida: `ubicar-corte` (desde `main`)

## Para qué

Cuando un cliente se cae, la cuadrilla tira una traza OTDR y manda el metraje donde está la falla. Hoy alguien recorre a ojo el cable en Google Earth, mide ese metraje y le
manda a la cuadrilla una captura satelital con el posible corte encerrado y su coordenada escrita al lado (ver el ejemplo real de Jan: cable en azul, postes en blanco, cuadro
amarillo con cuatro rayitas, coordenada en amarillo). La red ya está diagramada en los esquemas de zona (por dónde va la fibra de cada cliente) y el KMZ tiene el trazo físico de
los cables: el programa tiene todo para hacer esa medición solo, más rápido y sin equivocarse de rama.

«Problemas» deja de ser el registro de fallas (título, severidad, fotos) y pasa a ser esta herramienta.

## Metas

1. Con la coordenada del cliente (o su código) y el metraje de la traza, dar el punto del posible corte y una captura lista para mandar a la cuadrilla.
2. Recorrer el camino que dice el esquema de zona (la red hecha a mano), midiendo sobre el trazo físico del KMZ.
3. Enlazar una vez cada cable de la red hecha a mano con su trazo en el KMZ, con una lista para revisar lo dudoso (opción B, elegida por Jan).
4. Medir desde el cliente, desde el splitter (hacia el cliente o hacia la alimentación) o desde el nodo, y con una segunda traza desde la otra punta del mismo tramo.

## No metas

- No se descuentan reservas, holguras ni factor de torsión: el metraje de la traza se camina tal cual sobre el cable del KMZ (decisión de Jan: así lo hacen hoy).
- No se lee el archivo de la OTDR (.sor): se escribe el metraje a mano.
- No se cambia el archivo KMZ ni las tablas `red_puntos` / `red_lineas`; el enlace se guarda en la base de redes.
- No se crea un registro nuevo de fallas con severidad, fotos, estados, etc.

## Anti-metas (sería un fracaso aunque funcione)

- Dar un punto cuando no se sabe por dónde va la fibra (cliente no encontrado, sin ruta en el esquema): un punto inventado manda la cuadrilla al lugar equivocado. Se avisa y no se calcula.
- Tomar en silencio un cable paralelo equivocado del KMZ: por eso el enlace se revisa (B) y el detalle dice qué tramos no tienen trazo del KMZ.
- Ensuciar la captura: la imagen que va a la cuadrilla lleva solo satélite, cable, postes, cuadro y coordenada; el detalle va fuera de la imagen.

## Enfoques considerados

- **A · Buscar el trazo del KMZ en cada consulta** (camino más corto entre las dos mufas sobre `red_lineas`). Rápido de hacer, pero puede tomar un cable paralelo sin que nadie lo vea y no corrige los proyectos.
- **B · Enlazar una vez y guardar** — **elegido por Jan.** El mismo buscador asigna a cada cable su trazo del KMZ, se guarda, y lo dudoso queda en una lista de revisión. El cálculo es rápido y repetible, y los proyectos se ven sobre la calle.
- **C · Medir solo sobre el KMZ, sin el esquema.** Descartado: en cada bifurcación no se sabe por qué rama sigue la fibra del cliente.

## Lo que ya existe y se usa

| Pieza | Dónde | Para qué aquí |
|---|---|---|
| Coordenada → código del cliente | carpeta «COORDENADA CLIENTES» (`coordenadas_clientes.py`, `redes/coordenadas_clientes_lugares.py`) | encontrar al cliente por su coordenada |
| Cliente en el esquema | `redes.hilo_servicios`, `redes.puerto_servicios`, `redes.mufa_clientes` (por `codigo_cliente`) | la mufa y el hilo / puerto del cliente |
| Ruta del cliente hasta el splitter | `redes/ruta_hilos.ruta_cliente`, `redes/trazado.py` | el camino mufa por mufa |
| Mufa ↔ punto del KMZ por nombre | `redes/lienzo.py` (busca en `red_puntos` el del mismo nombre, el más cercano) | las puntas de cada cable en el KMZ |
| Camino sobre las líneas del KMZ | `ruta_red.py` (`_Grafo`, `ruta_por_lineas`) | el trazo de cada cable (enlace) |
| Líneas del KMZ en una caja | `db.py` (líneas que tocan una caja) | leer las líneas cerca de un cable |
| Captura satelital | `mapa_ruta.py` (teselas Esri + Pillow) | la imagen del corte |
| Subir KMZ nuevo | `redes/actualizar_red.subir_kmz`, `incorporar_kmz` | volver a enlazar tras un KMZ nuevo |

Nota: la red de redes (`redes.*`) y la del KMZ (`red_puntos` / `red_lineas`, base `DB_*`) son **bases distintas**: el enlace guarda una copia de la geometría, no una llave a la otra base.

## Parte 1 · Enlace de los cables con el KMZ

**Qué se guarda.** Por cada cable de `redes.cables` (de la red existente y de los proyectos), en una tabla nueva `redes.cable_trazos_kmz` (migración 048):
`cable_id`, `geom` (LineString 4326 del trazo en el KMZ, de la punta de origen a la de destino), `longitud_m`, `estado` (`enlazado` | `revisar` | `sin_trazo` | `manual`),
`motivo` (texto corto), `lineas_kmz` (ids de `red_lineas` usados, solo como referencia), `kmz_md5` (de qué KMZ salió), `version`, quién y cuándo. El trazo a mano del cable
(`redes.cables.geom`) **no se toca**.

**Cómo se enlaza un cable** (origen → destino):
1. La punta de cada extremo: el punto del KMZ del mismo nombre que la mufa / nodo (la misma regla del esquema de zona); si no hay, la coordenada del elemento.
2. El camino más corto entre esas dos puntas sobre las líneas del KMZ (`ruta_red`), leyendo las líneas en la caja del cable con un margen.
3. Estado:
   - `enlazado`: hay camino y su largo está entre 0,8 y 1,6 veces el largo del trazo a mano (y a no más de 60 m de cada punta);
   - `revisar`: hay camino pero fuera de ese rango, o una punta se pegó a más de 60 m;
   - `sin_trazo`: no hay camino.
   (Los números son llamada mía; quedan en `business_rules.yaml`, sección nueva `ubicar_corte`, para ajustarlos.)
4. Discrepancia (`revisar` sin corregir o `sin_trazo`): **gana la red hecha a mano** (regla de Jan); el cálculo usa `redes.cables.geom` y lo dice en el detalle.

**Cuándo se corre.** Un botón «Enlazar con el KMZ» (solo administradores) en la vista nueva; y solo al subir o incorporar un KMZ nuevo (los que tengan otro `kmz_md5`).
Un cable `manual` (corregido por una persona) no se pisa al reenlazar. Al mover o redibujar un cable en el editor, su enlace se marca para recalcular.

**Revisión.** Pestaña «Enlace con el KMZ»: conteo por estado y la lista de `revisar` y `sin_trazo`. Al abrir uno se ve en el mapa el trazo a mano (gris punteado) y el del
KMZ (azul). Acciones (administradores y editores): **Aceptar** (pasa a `manual`), **Elegir otro camino** (clic en las líneas del KMZ por las que va; se arma el camino por
ellas), **Usar el trazo a mano** (`manual` sin KMZ). Con versión, como lo demás.

**Proyectos sobre la calle.** En el editor de mapa y el esquema, un cable con enlace `enlazado` o `manual` se dibuja por su trazo del KMZ (el trazo a mano queda como
respaldo). Es un cambio de dibujo, no de datos.

## Parte 2 · Ubicar el corte

**Formulario** (vista «Problemas», renombrada «Ubicar corte»; mismo ícono y lugar en el menú):
- Cliente: coordenada (`12.xxxxx, -86.xxxxx`, se acepta pegar con o sin espacio) **o** código (`C12345`).
- Traza 1: metraje (m) y desde dónde se midió:
  1. Desde el cliente (hacia el nodo).
  2. Desde el splitter del cliente, hacia el cliente.
  3. Desde el splitter del cliente, hacia la alimentación (rumbo al nodo).
  4. Desde el nodo (hacia el cliente).
- «+ Traza desde la otra punta» (opcional): metraje y punta, entre las que miran a la primera desde el otro lado: cliente ↔ splitter (1 y 2), cliente ↔ nodo (1 y 4),
  splitter ↔ nodo (3 y 4).
- Botón «Ubicar».

**Encontrar al cliente.** Con coordenada: el cliente más cercano de «COORDENADA CLIENTES»; si está a más de 30 m, se avisa («el cliente más cercano, C…, está a X m»)
y no se calcula. Con código: directo. Luego, en el esquema: dónde está ese código (hilo de una mufa, puerto de un splitter o cliente de una mufa). Si no está o no tiene
ruta hasta un splitter / nodo: aviso y nada más. Si el código está en más de un lugar (varias sedes / fibras): se listan y se elige uno.

**El recorrido** es UNO solo: la fibra exacta del cliente, de su casa hasta el nodo (Jan: la traza se sigue midiendo aunque pase por un splitter, hasta completar el
metraje; lo que importa es distinguir en qué hilo va el cliente y de cuál depende). Es una lista ordenada de tramos, cada uno un cable con su hilo y su trazo:
- De la casa del cliente a su splitter: la ruta de fusión del cliente (`ruta_hilos`), hilo por hilo, mufa por mufa.
  La acometida (casa → primera mufa) usa la línea del KMZ con el código del cliente (carpeta «FIBRA OPTICA», la misma de la que sale su coordenada); si no hay, el
  cable de acometida del esquema; si tampoco, una recta, marcada en el detalle. (Llamada mía.)
- En el splitter: del puerto de salida del cliente a la entrada del splitter (el hilo que le da potencia).
- De ahí al nodo: el hilo de la alimentación siguiendo la fusión mufa por mufa (`trazado`); en un splitter de más arriba (cascada) se pasa de su salida a su entrada igual,
  hasta llegar al nodo. Si la continuidad se corta antes del nodo, el recorrido termina ahí y se avisa.
- Las opciones solo cambian dónde empieza y hacia dónde se avanza sobre ese mismo recorrido: 1 cliente → nodo; 2 splitter → cliente; 3 splitter → nodo (pasando
  splitters de arriba si hace falta); 4 nodo → cliente (pasando splitters si hace falta). «El splitter» es siempre el del que depende el cliente.
- Cada tramo usa su trazo del enlace (`enlazado` / `manual`) o, si no, el trazo a mano (marcado «sin trazo del KMZ»). Los tramos se orientan para que el recorrido sea continuo.

**Caminar el metraje.** Desde la punta elegida se avanza exactamente ese metraje sobre el recorrido (sin descuentos) y se interpola el punto en el tramo donde cae.
Si el metraje es mayor que el recorrido: aviso «la traza pasa del final del recorrido por X m» y el punto se pone al final.

**Dos trazas.** Se camina cada una desde su punta. Si los dos puntos quedan a 30 m o menos: un cuadro que abarca los dos, con la coordenada del punto medio. Si más:
aviso «las dos trazas no coinciden por X m» y un cuadro con su coordenada en cada punto. Siempre se informa la suma de las dos trazas frente al largo del recorrido.

**Resultado en pantalla.**
- La captura (abajo) con botones **Descargar PNG** y **Copiar imagen**.
- La coordenada del corte con botón **Copiar**.
- El detalle (fuera de la imagen): cliente y dónde está en el esquema; el hilo del cliente, el puerto del splitter del que depende y el hilo de la alimentación; los tramos (cable, de qué mufa a qué mufa, largo, si es del KMZ o a mano); en qué cable, en qué
  hilo y a cuántos metros de qué mufa cae el punto; el poste más cercano («a 12 m del poste X»; el punto **no** se mueve al poste); los avisos.

## La captura (como la que hoy se manda a las cuadrillas)

Server-side, con lo de `mapa_ruta.py` (teselas Esri, Pillow):
- Satélite, sin leyenda ni títulos.
- El recorrido en **azul** (`#1a1aff` aprox., como el ejemplo), grosor parecido al del presupuesto.
- Postes del KMZ cerca del recorrido como **puntos blancos**.
- **Cuadro amarillo** con cuatro rayitas que salen del centro de cada lado (una mira), centrado en el punto; con dos trazas que coinciden, el cuadro abarca los dos puntos.
- La **coordenada en amarillo** al lado del cuadro (`12.12345, -86.12345`, 5 decimales), con halo oscuro para que se lea.
- Encuadre: unos 300 m de ancho alrededor del punto (zoom 18–19), el punto cerca del centro; con dos cuadros separados, lo justo para ver los dos.

## Lo que pasa con «Problemas» de ahora

Los problemas ya registrados no se borran: quedan en una pestaña «Registros anteriores» de la vista, solo para ver. Ya no se crean nuevos, y los íconos de alerta del
editor de mapa (filtro `er-problemas`) se quitan.

## Permisos

- Ubicar corte: quien puede ver la red (no invitados, como hoy «Problemas»). Cada cálculo queda en el registro de auditoría con quién, cliente y metrajes (sin guardar la imagen).
- Enlazar todo: administradores. Corregir en la revisión: administradores y editores.

## Restricciones

- Sin React; HTML + JS como el resto del visor, con el tema oscuro del paso 2 (panel, botones, cuadro de resultado).
- No tocar `.env`, claves, puertos, `Dockerfile` ni `docker-compose.yml`.
- Si la base del KMZ (`DB_*`) no responde: el cálculo sigue con los trazos ya guardados del enlace y los trazos a mano, y lo avisa; el enlace no se puede correr.
- Pruebas: pytest; las de página con Edge sin ventana (`Pruebas/arnes_pagina.py`). Casos de cálculo con una red pequeña de prueba (cliente → 2 mufas → splitter → alimentación → nodo).

## Queda a criterio de quien lo construye

- La forma exacta del grafo y el margen de la caja al enlazar (reusar `ruta_red._Grafo`).
- Cómo se ve la lista de revisión, siempre que tenga los tres estados y las tres acciones.
- Nombres internos, endpoints y la forma de la respuesta del cálculo.

## Llamadas mías (para que Jan las revise)

- Umbrales: cliente a ≤ 30 m de la coordenada; enlace `enlazado` si el largo está entre 0,8 y 1,6 veces el trazo a mano y las puntas a ≤ 60 m; dos trazas «coinciden» a ≤ 30 m.
  Todos en `business_rules.yaml`.
- La opción 4 (desde el nodo) la propuse yo; Jan la aprobó.
- Los problemas viejos quedan solo para ver; se quitan los íconos de alerta del mapa.
- No se guarda cada cálculo como un registro (solo auditoría).
- La acometida se mide por la línea del cliente en el KMZ.
