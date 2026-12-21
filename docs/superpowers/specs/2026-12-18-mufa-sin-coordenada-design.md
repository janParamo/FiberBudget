# Mufas sin coordenada en el esquema de zona (y cables sin trazo)

**Fecha:** 2026-12-18 · **Estado:** borrador, pendiente de aprobación

## Por qué
En el Visio hay mufas que no tienen coordenada y que tampoco están en el KMZ, pero son parte de la red y tienen que estar
en el esquema de zona, conectadas con sus cables como en el diagrama. Hoy la ventana «Nueva mufa» exige una coordenada.
Además, el esquema no deja unir con cable una mufa sin coordenada, porque cada cable se guarda con su trazo en el mapa.
De paso se rediseña la ventana para que sea más clara y fácil de usar.

## Requisitos del usuario
1. Crear una mufa **sin coordenada** desde «Nueva mufa». Queda en el esquema aunque no esté en el KMZ.
2. Poder unirla con cables (opción 1, elegida por el usuario): el cable existe sin trazo en el mapa.
3. Rediseñar la ventana «Nueva mufa» / «Vincular con el Visio».
4. **Mover una caja en el esquema nunca cambia su coordenada ni el trazo de sus cables.** Lo que se guarda es solo su
   posición en el esquema, por estética.

## Lo que ya funciona hoy
- La base admite mufas sin ubicación (`ubicacion` NULL, `ubicacion_fuente = 'sin_ubicar'`, desde la migración 009).
- Mover cajas solo escribe `redes.lienzo_elementos (x, y)` (`lienzo.guardar_lienzo`). No toca `elementos.ubicacion`
  ni `cables`. El requisito 4 ya se cumple, y aquí se fija con pruebas para que no se rompa.
- Una caja sin coordenada se pone en el centro de la vista (`ponerPorCoordenada`).
- Cuando un elemento cambia de coordenada en el editor de mapa, `red._seguir_elementos` rehace el trazo de sus cables.

## Enfoques para el cable (decidido)
1. **Cable sin trazo** (elegido): se guarda sin recorrido. Se ve y se conecta en el esquema (hilos, fusiones), no se
   dibuja en el mapa y su metraje queda «sin medir». Cuando las dos puntas tengan coordenada, el trazo se completa solo
   en línea recta.
2. Pedir una ubicación aproximada al conectar: deja de ser «sin coordenada».
3. Sin cables hasta tener coordenada: lo menos útil.

## Diseño

### Base de datos (migración `048_cable_sin_trazo.sql`)
- `redes.cables.geom` pasa a admitir NULL.
- `geom_fuente` admite el valor nuevo `'sin_trazo'`.
- Regla: `(geom IS NULL) = (geom_fuente = 'sin_trazo')`.
- Un cable sin trazo tiene:
  - `vertices` = las dos puntas ancladas, con `lat`/`lon` NULL: `[{lat:null, lon:null, elemento_id:a}, {…b}]`;
  - `longitud_m = 0`;
  - `metraje = NULL`.

### Crear la mufa (`lienzo.crear_mufa`)
- Parámetro nuevo `sin_coordenada: bool = False`.
- Con `sin_coordenada=True` se crea con `ubicacion` NULL y `ubicacion_fuente 'sin_ubicar'`, y se omite la revisión de
  «otra mufa en el mismo punto».
- Sin coordenada y sin `sin_coordenada=True` sigue el error de hoy («Escriba la coordenada…»), para que la falta de
  coordenada siempre sea una decisión explícita.
- El nombre repetido en la zona se sigue rechazando igual que hoy.

### Cables (`red.guardar_red` / `_geometria` / `_seguir_elementos`)
- Al crear un cable, si alguna punta no tiene coordenada, se guarda **sin trazo**. Hoy el esquema lo rechaza con
  «colóquela en el mapa…». Un cable sin trazo no admite vértices intermedios.
- `_geometria`: si falta una coordenada, devuelve `geom` NULL, `geom_fuente 'sin_trazo'`, longitud 0 y metraje NULL.
- Cuando la mufa recibe coordenada, se completa el trazo en recta si las dos puntas ya tienen coordenada:
  - por el editor de mapa (`sin_ubicar` → `usuario`), con el `_seguir_elementos` que ya existe;
  - el trazo queda `geom_fuente 'recta'`, con longitud y metraje calculados.
- Si se le quita la coordenada a una punta, el cable vuelve a quedar sin trazo.

### Lo que lee los cables (sin romperse con un cable sin trazo)
- **Editor de mapa** (`editor_mapa.js`): no dibuja los cables sin trazo, pero los cuenta al borrar un elemento (la
  pregunta «tiene N cables» los incluye).
- **Esquema** (`lienzo.js`): los dibuja como cualquier cable, con una línea discontinua y el rótulo «sin trazo · sin
  medir». Al elegirlo, el panel dice «Este cable no tiene trazo en el mapa porque «X» no tiene coordenada».
- **Consultas SQL de mapa, búsqueda y problemas** (`campo.py`, `problemas.py`, `lugares_red.py`): las consultas
  espaciales ya excluyen NULL. En problemas, el punto medio del cable cae al de la nota (`COALESCE`, ya existe).
- **Respaldo y restauración** (`respaldo.py`): guarda y restaura `geom` NULL.
- **Metraje y presupuesto** (`metraje.py`, presupuesto/BOM): un cable sin trazo cuenta 0 m y sale marcado
  «sin medir», nunca como un número inventado.
- **Exportes a KMZ/mapa**: se omiten los cables sin trazo.
- Para lo demás que lee `geom` o `vertices`, la revisión decide caso por caso con el mismo criterio: nunca romper,
  nunca dibujar en el mapa algo sin trazo, nunca inventar metros.

### Ventana «Nueva mufa» (rediseño)
```
┌ Nueva mufa ─────────────────────────────────────────────┐
│ ① La mufa                                                │
│   Nombre  [ MF DE CORTE LAS COLINAS                    ] │
│   Ubicación  (● Con coordenada) (○ Sin coordenada)       │
│   [ 12.099916, -86.366598 ] ✓ coordenada válida          │
│   ↳ sin coordenada: «Se pone en el centro del esquema;   │
│     no aparece en el mapa ni en el KMZ. Sus cables       │
│     quedan sin trazo hasta que tenga coordenada.»        │
│                                                          │
│ ② Su mufa del Visio                                      │
│   (● Buscar en el Visio) (○ No tiene diagrama)           │
│   🔍 [ colinas                               ]           │
│   ┌──────────────────────────────────────────────────┐   │
│   │ ○ MF DE CORTE LAS COLINAS  Managua · 3 diagramas │   │
│   │   12.099916, -86.366598   [a 12 m]               │   │
│   │ ○ MF DE CORTE LAS COLINAS  Managua · 1 diagrama  │   │
│   │   sin coordenada                                 │   │
│   │   ⚑ ya es «MF CORTE 2» de esta zona · en esquema │   │
│   └──────────────────────────────────────────────────┘   │
│   Elegida: MF DE CORTE LAS COLINAS (#4521) [Cambiar]     │
│   Nombres: [Dejar cada nombre como está ▾] (si difieren) │
├──────────────────────────────────────────────────────────┤
│ ⚠ mensaje de error aquí            [Cancelar] [Crear mufa]│
└──────────────────────────────────────────────────────────┘
```
- Las dos decisiones (con o sin coordenada; con o sin Visio) son botones de opción visibles.
- La coordenada se valida mientras se escribe (✓ válida / ⚠ invertida / ✗ no se entiende).
- Resultados en tarjetas en lugar de la tabla de 6 columnas. La distancia va en un rótulo, naranja a más de 300 m.
  Los avisos «ya usada» y «sin diagramas» van dentro de la tarjeta.
- Sin coordenada: no hay distancia ni búsqueda «cerca»; la lista se ordena por nombre.
- Si se elige una mufa del Visio **con** coordenada y la mufa nueva va sin coordenada, la tarjeta ofrece «Usar su
  coordenada», que cambia a «Con coordenada» y la rellena.
- «Nombres» solo aparece si hay una mufa del Visio elegida con otro nombre.
- El pie (error y botones) queda fijo; la lista hace scroll por dentro.
- En modo «Vincular con el Visio» se usa la misma ventana con ① en solo lectura (nombre y coordenada, o «sin coordenada»)
  y «Quitar vínculo» en el pie.
- Se conserva todo lo de hoy: búsqueda por nombre y cerca (500 m), aviso de más de 300 m, `visio_ocupado` con «Asignar
  igual», «No tiene diagrama», igualar nombres, quitar vínculo.

### Esquema
- Las cajas sin coordenada llevan un distintivo «sin coordenada».
- «Acomodar por coordenadas» no las mueve.
- Colocar o mover una caja nunca llama a `guardar_red` ni cambia `ubicacion`. Lo fijan las pruebas.

## Pruebas
- Backend:
  - `crear_mufa` sin coordenada (con y sin la marca explícita);
  - cable a una mufa sin coordenada → sin trazo;
  - poner coordenada → el trazo se completa en recta;
  - quitar la coordenada → el cable vuelve a quedar sin trazo;
  - respaldo y restauración con un cable sin trazo;
  - metraje «sin medir»;
  - `guardar_lienzo` no cambia `ubicacion` ni `cables`.
- Página (Edge sin ventana):
  - crear una mufa sin coordenada, conectarla con cable y ver la línea discontinua;
  - el mapa no se rompe con un cable sin trazo;
  - arrastrar una caja y comprobar en la base que la coordenada y el trazo no cambiaron;
  - capturas de la ventana nueva.

## Fuera de alcance
- Dibujar a mano el trazo de un cable sin trazo desde el esquema (se hace en el editor de mapa cuando la mufa tenga coordenada).
- Cambiar la migración automática del Visio para crear los cables que omitió (se puede hacer después con este mismo soporte).
