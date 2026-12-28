-- Cortes ubicados con la traza OTDR (ubicar_corte.py): cada cálculo se guarda para volver a revisarlo (Jan, 2026-12-28).
-- `resultado` es la respuesta completa (ruta de fusión, puntos, avisos, ruta para el mapa…) sin la imagen, que va aparte en `imagen` (PNG).
CREATE TABLE IF NOT EXISTS redes.cortes (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    proyecto_id     bigint NOT NULL REFERENCES redes.proyectos (id),
    codigo_cliente  text NOT NULL,
    nombre_cliente  text,
    trazas          jsonb NOT NULL,
    lat             double precision NOT NULL,
    lon             double precision NOT NULL,
    coordenada      text NOT NULL,
    resultado       jsonb NOT NULL,
    imagen          bytea,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    creado_por      bigint REFERENCES redes.usuarios (id),
    borrado_en      timestamptz,
    version         integer NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS cortes_creado_idx ON redes.cortes (creado_en DESC) WHERE borrado_en IS NULL;
CREATE INDEX IF NOT EXISTS cortes_cliente_idx ON redes.cortes (upper(codigo_cliente)) WHERE borrado_en IS NULL;
