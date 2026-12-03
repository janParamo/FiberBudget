-- Rack del nodo (fase 2 del editor de rack): catálogo de modelos de ODF y OLT, tipos de cable, racks con la posición de cada equipo y conexiones de varios hilos a la vez.
--
--   equipo_modelos   lo que se puede poner en un rack (ODF y OLT con medidas estándar: puertos, alto en U y cómo se acomodan los puertos). `es_base`: viene con el programa.
--   tipos_cable      los cables con los que se conecta (patch cord SC/APC, SC/UPC, LC, multihilo / pigtail) y el color con el que se dibujan.
--   nodo_racks       los racks de un nodo (por omisión uno de 42 U, vacío).
--   nodo_odfs / nodo_olts   ganan su modelo y su lugar en el rack: `rack_u` = la U de abajo del equipo, `alto_u` = cuántas U ocupa. Sin rack = «sin colocar».
--   nodo_enlaces     ganan el tipo de cable (`tipo_cable_id` el de OLT↔ODF, `tipo_cable_hilo_id` el que va al hilo del cable del nodo) y un enlace puede NO tener OLT: un puerto de ODF
--                    unido a un hilo de un cable (el pigtail hacia la mufa) cuando todavía no hay OLT. Un enlace une siempre al menos dos de: puerto de OLT, puerto de ODF, hilo.
CREATE TABLE IF NOT EXISTS redes.equipo_modelos (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo        text NOT NULL CHECK (tipo IN ('odf', 'olt')),
    nombre      text NOT NULL CHECK (btrim(nombre) <> ''),
    puertos     integer NOT NULL CHECK (puertos BETWEEN 1 AND 576),
    alto_u      integer NOT NULL DEFAULT 1 CHECK (alto_u BETWEEN 1 AND 20),
    columnas    integer CHECK (columnas IS NULL OR columnas BETWEEN 1 AND 144),
    filas       integer CHECK (filas IS NULL OR filas BETWEEN 1 AND 144),
    es_base     boolean NOT NULL DEFAULT false,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    borrado_en  timestamptz,
    version     integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS equipo_modelos_nombre_ux ON redes.equipo_modelos (tipo, lower(nombre)) WHERE borrado_en IS NULL;
INSERT INTO redes.equipo_modelos (tipo, nombre, puertos, alto_u, columnas, filas, es_base) VALUES
    ('odf', 'ODF 12 puertos 1U', 12, 1, 12, 1, true),
    ('odf', 'ODF 12 puertos 2U', 12, 2, 12, 1, true),
    ('odf', 'ODF 24 puertos 1U', 24, 1, 12, 2, true),
    ('odf', 'ODF 24 puertos 2U', 24, 2, 12, 2, true),
    ('odf', 'ODF 48 puertos 1U', 48, 1, 12, 4, true),
    ('odf', 'ODF 48 puertos 2U', 48, 2, 12, 4, true),
    ('odf', 'ODF 72 puertos 1U', 72, 1, 12, 6, true),
    ('odf', 'ODF 72 puertos 2U', 72, 2, 12, 6, true),
    ('odf', 'ODF 96 puertos 1U', 96, 1, 12, 8, true),
    ('odf', 'ODF 96 puertos 2U', 96, 2, 12, 8, true),
    ('olt', 'OLT 4 puertos PON 1U', 4, 1, 4, 1, true),
    ('olt', 'OLT 4 puertos PON 2U', 4, 2, 4, 1, true),
    ('olt', 'OLT 8 puertos PON 1U', 8, 1, 8, 1, true),
    ('olt', 'OLT 8 puertos PON 2U', 8, 2, 8, 1, true),
    ('olt', 'OLT 16 puertos PON 1U', 16, 1, 8, 2, true),
    ('olt', 'OLT 16 puertos PON 2U', 16, 2, 8, 2, true),
    ('olt', 'OLT 32 puertos PON 1U', 32, 1, 8, 4, true),
    ('olt', 'OLT 32 puertos PON 2U', 32, 2, 8, 4, true)
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS redes.tipos_cable (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    clave       text NOT NULL CHECK (clave ~ '^[a-z0-9_]{1,30}$'),
    nombre      text NOT NULL CHECK (btrim(nombre) <> ''),
    conector_a  text NOT NULL DEFAULT '',
    conector_b  text NOT NULL DEFAULT '',
    hilos       integer NOT NULL DEFAULT 1 CHECK (hilos BETWEEN 1 AND 576),
    color       text NOT NULL DEFAULT '#888888' CHECK (color ~ '^#[0-9a-fA-F]{6}$'),
    es_base     boolean NOT NULL DEFAULT false,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    borrado_en  timestamptz,
    version     integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS tipos_cable_clave_ux ON redes.tipos_cable (clave) WHERE borrado_en IS NULL;
INSERT INTO redes.tipos_cable (clave, nombre, conector_a, conector_b, hilos, color, es_base) VALUES
    ('sc_apc',    'Patch cord SC/APC',         'SC/APC', 'SC/APC', 1,  '#2e9d4a', true),
    ('sc_upc',    'Patch cord SC/UPC',         'SC/UPC', 'SC/UPC', 1,  '#1f6feb', true),
    ('lc',        'Patch cord LC',             'LC',     'LC',     1,  '#8e24aa', true),
    ('multihilo', 'Cable multihilo / pigtail', 'empalme', 'empalme', 12, '#f5a623', true)
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS redes.nodo_racks (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nodo_id         bigint NOT NULL REFERENCES redes.elementos (id),
    nombre          text NOT NULL CHECK (btrim(nombre) <> ''),
    unidades        integer NOT NULL DEFAULT 42 CHECK (unidades BETWEEN 1 AND 60),
    creado_en       timestamptz NOT NULL DEFAULT now(),
    creado_por      bigint REFERENCES redes.usuarios (id),
    actualizado_en  timestamptz,
    actualizado_por bigint REFERENCES redes.usuarios (id),
    borrado_en      timestamptz,
    version         integer NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS nodo_racks_nombre_ux ON redes.nodo_racks (nodo_id, lower(nombre)) WHERE borrado_en IS NULL;

ALTER TABLE redes.nodo_odfs ADD COLUMN IF NOT EXISTS modelo_id bigint REFERENCES redes.equipo_modelos (id);
ALTER TABLE redes.nodo_odfs ADD COLUMN IF NOT EXISTS rack_id   bigint REFERENCES redes.nodo_racks (id);
ALTER TABLE redes.nodo_odfs ADD COLUMN IF NOT EXISTS rack_u    integer CHECK (rack_u IS NULL OR rack_u >= 1);
ALTER TABLE redes.nodo_odfs ADD COLUMN IF NOT EXISTS alto_u    integer NOT NULL DEFAULT 1 CHECK (alto_u BETWEEN 1 AND 20);
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS modelo_id bigint REFERENCES redes.equipo_modelos (id);
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS rack_id   bigint REFERENCES redes.nodo_racks (id);
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS rack_u    integer CHECK (rack_u IS NULL OR rack_u >= 1);
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS alto_u    integer NOT NULL DEFAULT 1 CHECK (alto_u BETWEEN 1 AND 20);
ALTER TABLE redes.nodo_odfs DROP CONSTRAINT IF EXISTS nodo_odfs_rack_ck;
ALTER TABLE redes.nodo_odfs ADD CONSTRAINT nodo_odfs_rack_ck CHECK ((rack_id IS NULL) = (rack_u IS NULL));
ALTER TABLE redes.nodo_olts DROP CONSTRAINT IF EXISTS nodo_olts_rack_ck;
ALTER TABLE redes.nodo_olts ADD CONSTRAINT nodo_olts_rack_ck CHECK ((rack_id IS NULL) = (rack_u IS NULL));

ALTER TABLE redes.nodo_enlaces ADD COLUMN IF NOT EXISTS tipo_cable_id      bigint REFERENCES redes.tipos_cable (id);
ALTER TABLE redes.nodo_enlaces ADD COLUMN IF NOT EXISTS tipo_cable_hilo_id bigint REFERENCES redes.tipos_cable (id);
ALTER TABLE redes.nodo_enlaces ALTER COLUMN olt_id DROP NOT NULL;
ALTER TABLE redes.nodo_enlaces ALTER COLUMN olt_puerto DROP NOT NULL;
DO $$
DECLARE c record;
BEGIN                                    -- the old table checks (an ODF or a fibre was always needed beside the OLT) give way to the new rule
    FOR c IN SELECT conname FROM pg_constraint WHERE conrelid = 'redes.nodo_enlaces'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) ILIKE '%hilo_id IS NOT NULL%' LOOP
        EXECUTE format('ALTER TABLE redes.nodo_enlaces DROP CONSTRAINT %I', c.conname);
    END LOOP;
END $$;
ALTER TABLE redes.nodo_enlaces DROP CONSTRAINT IF EXISTS nodo_enlaces_olt_ck;
ALTER TABLE redes.nodo_enlaces ADD CONSTRAINT nodo_enlaces_olt_ck CHECK ((olt_id IS NULL) = (olt_puerto IS NULL));
ALTER TABLE redes.nodo_enlaces DROP CONSTRAINT IF EXISTS nodo_enlaces_une_ck;
ALTER TABLE redes.nodo_enlaces ADD CONSTRAINT nodo_enlaces_une_ck CHECK ((olt_id IS NOT NULL)::int + (odf_id IS NOT NULL)::int + (hilo_id IS NOT NULL)::int >= 2);
