-- Formato BOM del presupuesto de fibra (visor_rutas/bom.py): una fila por presupuesto del visor (la clave es la del Excel en el almacén «visor»).
-- `datos` son los campos del formato (cabecera, capítulos con sus líneas, notas, anexo técnico) tal como se ven y se editan; `mapa` es la imagen de la
-- ruta que traía el Excel; `excel_md5` dice de qué Excel salió (si el Excel cambia y se vuelve a subir, el BOM se rehace); `editado` marca que alguien
-- lo corrigió a mano; `pdf` es el PDF ya hecho (se borra con cualquier cambio). El número PRES-<año>-<consecutivo> lo da (anio, consecutivo).
-- Tabla nueva: no cambia datos existentes.
CREATE TABLE IF NOT EXISTS redes.presupuesto_bom (
    archivo       text        PRIMARY KEY,
    anio          integer     NOT NULL,
    consecutivo   integer     NOT NULL,
    datos         jsonb       NOT NULL,
    mapa          bytea,
    excel_md5     text,
    editado       boolean     NOT NULL DEFAULT false,
    editado_por   text,
    pdf           bytea,
    creado_en     timestamptz NOT NULL DEFAULT now(),
    modificado_en timestamptz NOT NULL DEFAULT now(),
    UNIQUE (anio, consecutivo)
);
ALTER TABLE redes.presupuesto_bom ALTER COLUMN mapa SET STORAGE EXTERNAL;
ALTER TABLE redes.presupuesto_bom ALTER COLUMN pdf SET STORAGE EXTERNAL;
