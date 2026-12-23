# Nuevo aspecto del inicio de sesión y nuevo ícono (2026-12-23)

## Para qué
Jan quiere mejorar el aspecto visual de Fiber Budget **poco a poco**, sin pasar el proyecto a React ni rehacer el visor
(lo que intentó la rama `claude/project-analysis-82hsdd`, descartada). Se empieza por el inicio de sesión, tomando como
referencia el estilo del login de FiberLoom (escena oscura con hilos de fibra, tarjeta de vidrio, tipografía grande,
íconos de línea), **sin copiarlo** y **con los colores de Fiber Budget**. También se le da a Fiber Budget un ícono propio,
que hoy falta en la pestaña del visor.

## El programa completo (decidido por Jan)
Todas las aplicaciones mandan al mismo login, así que todas deben verse de la misma familia; que una parte se vea nueva
y otra vieja es justo lo que no se quiere. Se hace en tres pasos, cada uno con su propio diseño y sus maquetas:
1. **Pantallas de entrada** (login, «Olvidé mi contraseña», «Verificación en dos pasos», «Mi cuenta») y el **tema compartido**: este documento.
2. **El visor** (mapa, Presupuesto, Mis lugares, Proyectos…): diseño aparte, con sus maquetas.
3. **Campo, cuadrilla y planificación**: diseño aparte.

**Publicación:** se trabaja en una rama, sin publicar. A la VM suben **juntos el paso 1 y el paso 2**; el paso 3 va en
una segunda entrega. **Propuestas:** cuando una pantalla tenga varias opciones, se muestran lado a lado en la pestaña de
maquetas para que Jan elija.

**Tema compartido:** un solo archivo `visor_rutas/paginas/tema.css`, servido público en `/auth/tema.css`, con los colores,
bordes, sombras, letra y la apariencia base de los íconos. Lo usan las pantallas de entrada desde este paso, y el visor y
las otras apps en sus pasos. `estilo.css` queda solo con lo propio de las pantallas de entrada.

## Objetivos
- El tema compartido `tema.css`, listo para que lo usen los pasos 2 y 3.
- El login con la composición «A · Escena abierta» aprobada en las maquetas (segunda versión).
- Ícono nuevo «D · El corte del cable» en la pestaña del login y en la del visor.
- Mensaje de seguridad al pie que dice la verdad según cómo se entra.

## Fuera de alcance
- React, Node o cualquier compilación nueva. Nada en el Dockerfile, docker-compose, `.env` ni la VM.
- El aspecto del visor y de campo, cuadrilla y planificación: son los pasos 2 y 3. En este paso el visor solo recibe el
  ícono de la pestaña.
- Publicar en la VM: no se publica hasta que esté también el paso 2.
- El comportamiento del login: mismo formulario, mismas llamadas a `/auth/login`, misma ida a `/mfa` y `/cuenta`.

## Lo que haría que fallara aunque funcione
- Que el pie diga «Conexión cifrada» cuando se entra por http (hoy, `http://10.0.40.154`).
- Que se parezca a una copia de FiberLoom (sus colores cian-violeta, su logo, sus textos).
- Que la animación moleste: debe ser suave y apagarse con «reducir movimiento» del sistema.

## Enfoques considerados
1. **HTML y CSS, sin React (elegido por Jan).** Se rehacen `login.html` y `estilo.css`; los hilos son un SVG animado.
   Sin compilación ni cambios de despliegue; cada mejora es pequeña y fácil de revertir.
2. **React solo para el login.** Mismo resultado visual, pero exige Node y una compilación en el proyecto y en el Dockerfile.
   Solo compensa si muchas pantallas pasaran a React, y eso es lo que no se quiere.

## Lo decidido por Jan
- **Composición A:** a la izquierda la marca, el título, la frase y tres rasgos; a la derecha la tarjeta de vidrio; detrás,
  hilos de fibra que cruzan la pantalla con pulsos de luz y nodos que laten.
- **Textos:** título «Su red de fibra, *de la mufa al cliente.*» (la segunda parte en degradado celeste→violeta);
  frase «Rutas, postes, mufas y la red de IDEAY en un solo lugar.» Tarjeta: «Bienvenido de vuelta», «Ingrese a la gestión
  de su red de fibra.», campos «Usuario» y «Contraseña», botón «Continuar →», enlace «¿Olvidé mi contraseña?».
- **Rasgos (con íconos):** red (Red georreferenciada: KMZ, Visio, mufas y postes), ruta (Rutas y metrajes sobre el mapa),
  hoja de cálculo (Presupuesto y BOM de cada conexión).
- **Íconos de línea** como los de la referencia (estilo Lucide, trazo 1.8): candado en un cuadro sobre el título,
  usuario y candado dentro de los campos, flecha en el botón, escudo en el pie. Campos claros (`#e9f0ff`) con borde
  celeste al enfocar.
- **Ojo para mostrar u ocultar la contraseña**, con su título accesible («Mostrar contraseña» / «Ocultar contraseña»).
- **Colores de Fiber Budget:** fondo azul marino (`#030817` → `#06163f`), azul `#2f80ff`, celeste `#19b5ff`, el toque
  violeta que ya tenía el fondo (`#8f7bff` solo en hilos y en el degradado del título). Botón azul→celeste.
- **Pie que se adapta:**
  - por https: escudo verde + «Conexión cifrada»;
  - por http: escudo ámbar con signo + «Red interna de IDEAY»;
  - «· Verificación en dos pasos activa» se agrega solo si `MFA_HABILITADO` está encendido en el servidor.
- **Ícono D, el corte del cable:** cuadro redondeado azul marino con borde azul, la cubierta en anillo con degradado,
  cinco hilos celestes y uno blanco encendido con brillo, y el centro azul (ver `icono.html` de las maquetas).

## Llamadas mías (corregibles)
- **Las otras pantallas de entrada** («Olvidé mi contraseña», «Verificación en dos pasos» y «Mi cuenta») se pasan a la
  misma escena y tarjeta (Jan pidió que todo lo que depende del login se vea igual). Su contenido y su comportamiento no cambian.
- **El trabajo va en una rama nueva** desde `main` (`mejora-visual`), que crece con los pasos 1 y 2 hasta publicarse.
- **Los hilos animados viven en `red.svg`** (se reemplaza el mapa de red transparente por la escena de hilos). Así se
  sigue sirviendo en `/auth/red.svg` y la prueba que exige esa ruta en las pantallas sigue valiendo.
- **El estado de MFA llega a la página** porque el servidor, al servir `login.html`, `olvido.html` y `mfa.html`, cambia una
  marca del HTML (`data-mfa`) por `1` o `0` según `mfa.habilitado()`. El protocolo lo mira el navegador (`location.protocol`).
- **Tipografía del sistema** (system-ui / Segoe UI) en peso 800 para los títulos: sin fuentes externas, porque la VM
  sirve en la red interna.
- **En pantallas de menos de 800 px** se oculta la parte de la izquierda y queda solo la tarjeta.
- **El ícono en el visor:** `visor.html` gana `<link rel="icon" href="/auth/logo.svg">` (ruta pública ya existente);
  `logo.svg` pasa a ser el ícono D.

## Lo que queda al constructor
- Los trazados exactos de los hilos y los tiempos de la animación (tomar de `login-a-v2.html` de las maquetas).
- Pruebas: mantener `test_mfa_web.py` en verde; agregar que el pie lleva la marca de MFA correcta con
  `MFA_HABILITADO=1` y `=0`, y que `visor.html` enlaza el ícono.
- Probar a mano en Chrome y Edge, en escritorio y en celular, con y sin «reducir movimiento».
