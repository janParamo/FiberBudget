-- Caídas masivas (caidas.py): cada triangulación de una lista de clientes caídos se guarda para volver a revisarla (Jan, 2026-12-28).
-- `lista` es lo que se pegó tal cual; `resultado` la respuesta completa (puntos sospechosos, clientes, ruta para el mapa, no ubicados);
-- `proyecto_ids` las zonas de los clientes ubicados: la ve quien ve todas esas zonas.
CREATE TABLE IF NOT EXISTS redes.caidas (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lista           text NOT NULL,
    resumen         text NOT NULL,
    sospechosos     text[] NOT NULL DEFAULT '{}',
    proyecto_ids    bigint[] NOT NULL DEFAULT '{}',
    resultado       jsonb NOT NULL,
    creado_en       timestamptz NOT NULL DEFAULT now(),
    creado_por      bigint REFERENCES redes.usuarios (id),
    borrado_en      timestamptz,
    version         integer NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS caidas_creado_idx ON redes.caidas (creado_en DESC) WHERE borrado_en IS NULL;
