# Cinta del editor de mufa compacta y uniforme (estilo Excel)

Aprobado por el usuario el 2026-12-15.

## Intención
La cinta de herramientas del editor de mufa (en el visor y en la ventana aparte) cambia de alto según la
pestaña, mezcla tamaños de botón y ocupa demasiado en pantallas pequeñas. Debe verse uniforme y elegante.

## Diseño
1. Alto fijo de la cinta (≈92 px) en las cinco pestañas; nombre del grupo abajo.
2. Dos tamaños de botón: grande (icono 24 px + texto debajo) y pequeño (icono 16 px + texto al lado,
   apilados de 3 en 3). Las listas van en fila con su etiqueta al lado, del alto de un botón pequeño.
3. Pestañas:
   - Inicio: Insertar (Splitter + lista 1x8, Conector, Nota) · Edición · Organizar · Nodo.
   - Conexiones: Hilo (Estado, Trazar, Sangría) · Tipo de conexión · Empalmar varios.
   - Clientes: Acometida (sale de Inicio) · Dar de baja · Clientes.
   - Vista: Cambiar vista (Bandejas, Red, Diagrama, Ventana aparte) · Mostrar (Luz, Color, Hilos) ·
     Buffers (Cerrar, Abrir) · Leyenda (botón que abre la leyenda flotante).
   - Visio y exportar: Visio · Exportar.
4. Cabecera: solo el nombre de la mufa (izquierda) + maximizar / cerrar. Se quitan la ruta del proyecto
   y el campo «Nombre»; «N cambios sin guardar» pasa al pie junto a Aplicar.
5. Se quita la barra «Está en … conectada con» (se navega con «← Ir a …» de cada cable o doble clic).
6. < 1100 px de ancho: los botones pequeños muestran solo el icono (texto en el title); el alto no cambia.

## No objetivos
- No cambia ninguna función: solo su sitio y su aspecto. Los id de los controles se conservan.
