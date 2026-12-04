-- El panel de hilos de un cable del nodo dentro del rack.
--
-- Cada cable del nodo hacia una mufa se dibuja en el rack como un panel que ocupa sus U (1 U hasta 24 hilos, 2 U hasta 96, 3 U hasta 192, 4 U más). Su lugar se guarda aquí para que todos lo vean
-- igual y para que el servidor no ponga un equipo encima. Sin fila, el servidor lo acomoda solo (justo encima del equipo más alto) y guarda ese lugar la primera vez que alguien que edita lo lee.
CREATE TABLE IF NOT EXISTS redes.nodo_paneles (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nodo_id         bigint NOT NULL REFERENCES redes.elementos (id),
    cable_id        bigint NOT NULL REFERENCES redes.cables (id),
    rack_id         bigint NOT NULL REFERENCES redes.nodo_racks (id),
    rack_u          integer NOT NULL CHECK (rack_u >= 1),
    alto_u          integer NOT NULL DEFAULT 1 CHECK (alto_u BETWEEN 1 AND 20),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    actualizado_en  timestamptz NOT NULL DEFAULT now(),
    actualizado_por bigint,
    borrado_en      timestamptz,
    version         integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS nodo_paneles_cable_ux ON redes.nodo_paneles (nodo_id, cable_id) WHERE borrado_en IS NULL;

-- Los ODF de 72 y 96 puertos en 1 U quedan fuera del catálogo: los puertos no se leen. Se ofrecen en 2 U (los equipos que ya los usan se quedan como están).
UPDATE redes.equipo_modelos SET borrado_en = now() WHERE es_base AND tipo = 'odf' AND alto_u = 1 AND puertos >= 72 AND borrado_en IS NULL;
