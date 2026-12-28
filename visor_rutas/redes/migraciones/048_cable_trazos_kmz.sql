-- Enlace de cada cable de la red hecha a mano con su trazo en el KMZ (ubicar corte, enlace_kmz.py). El trazo a mano (redes.cables.geom) no se toca:
-- aquí va una copia del camino sobre las líneas del KMZ (red_lineas está en otra base: no hay llave), su estado y quién lo corrigió.
--   enlazado: el camino del KMZ mide parecido al trazo a mano; revisar: mide muy distinto; sin_trazo: el KMZ no une las dos puntas;
--   manual: una persona lo aceptó, eligió otro camino o pidió usar el trazo a mano (usar_a_mano). Un reenlace nunca pisa lo manual.
CREATE TABLE IF NOT EXISTS redes.cable_trazos_kmz (
    cable_id        bigint PRIMARY KEY REFERENCES redes.cables (id),
    geom            geometry(LineString, 4326),
    longitud_m      numeric(12, 2) NOT NULL DEFAULT 0,
    estado          text NOT NULL CHECK (estado IN ('enlazado', 'revisar', 'sin_trazo', 'manual')),
    motivo          text,
    lineas_kmz      bigint[],
    usar_a_mano     boolean NOT NULL DEFAULT false,
    version         integer NOT NULL DEFAULT 1,
    actualizado_en  timestamptz NOT NULL DEFAULT now(),
    actualizado_por bigint REFERENCES redes.usuarios (id)
);
CREATE INDEX IF NOT EXISTS cable_trazos_kmz_estado_ix ON redes.cable_trazos_kmz (estado);
