-- Ubicar corte ya no guarda el enlace de cada cable con el KMZ (Jan, 2026-12-28): el trazo sobre las líneas del KMZ se calcula en el momento de medir
-- (enlace_kmz.trazos_en_vivo), siempre con el KMZ al día y sin paso de revisión. La tabla de la migración 048 se quita.
DROP TABLE IF EXISTS redes.cable_trazos_kmz;
