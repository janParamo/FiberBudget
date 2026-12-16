# Imágenes de los diagramas exportadas por el propio Visio

**Fecha:** 2026-12-16 · **Estado:** aprobado por el usuario ("Me parece bien el diseño")

## Por qué
El visor mostraba los diagramas convertidos por LibreOffice (Visio → ODG → SVG). LibreOffice interpreta mal parte del formato,
sobre todo el `.vsd` antiguo (385 de los 427 archivos), y algunos textos, flechas o figuras salen descolocados. Actualizar LibreOffice
no ayuda: el servidor ya tiene la 25.2. Hay una PC con Visio 16 (la de desarrollo), que puede exportar cada diagrama a SVG sin ningún error.

## Enfoques considerados
1. **Exportar con el propio Visio en la PC que lo tiene** (elegido). Fidelidad total y sin costo.
2. Guardar los `.vsd` como `.vsdx`: también necesita Visio y mejora menos.
3. Aspose.Diagram (comercial): fiel y corre en el servidor, pero tiene licencia de pago.
4. Corregir con código errores puntuales de LibreOffice: no garantiza fidelidad.

## Diseño
- `herramientas/exportar_svg_visio.py` (solo en Windows con Visio):
  - Recorre `VISIO_ORIGEN` y abre cada `.vsd`/`.vsdx` por COM (invisible, solo lectura, sin macros).
  - Exporta la primera página de dibujo a `datos/cache/diagramas_visio/<md5>.svg`.
  - Solo procesa lo que falta (`--todos` lo rehace todo).
  - Rechaza un SVG cuya página no mida lo mismo que el `.odg` (tolerancia: 1 % o 0.2 cm).
  - Deja `.zip` de hasta unos 35 MB cada uno en `datos/exportes/svg_visio/`.
- `visor_rutas/diagramas_visio.py`:
  - Valida el SVG: tiene tamaño de página y no trae `script`.
  - Lo guarda en el almacén (espacio `diagramas_visio`, clave `<md5>.svg.gz`, comprimido) más una copia local.
  - `subir_zip` es solo para administradores y verificadores, y vuelve a revisar contra el `.odg` del servidor.
- Visor:
  - `fusion.diagrama_mejor` prefiere la imagen de Visio; sin ella, usa LibreOffice como antes.
  - La API devuelve `origen` (`visio` / `libreoffice`).
  - El diagrama lleva un sello "Visio" / "LibreOffice" en la esquina, y el pie de pantalla completa avisa cuando es una conversión de LibreOffice.
- Panel "Actualizar diagramas Visio":
  - Botón "Subir imágenes de Visio…", con un resumen de lo tomado y lo rechazado.
  - Cuenta de diagramas que tienen imagen de Visio.
- No cambia: los datos (textos, mufas, anclas, búsqueda, splitters) siguen saliendo del `.odg`. Las anclas se calculan como fracción de
  la página, por eso se exige el mismo tamaño de página.
- Un Visio actualizado cambia de md5: se verá con LibreOffice hasta que se vuelva a correr el exportador y se suba el `.zip`.
