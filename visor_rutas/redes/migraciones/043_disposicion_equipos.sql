-- La disposición de los puertos de un ODF / OLT en el rack la fija quien edita (columnas × filas) y el equipo puede ocupar más U para que los puertos se separen.
--   disp_manual   true cuando la persona eligió las columnas y las filas; false = el rack acomoda los puertos solo, con la celda más grande que cabe
--   columnas / filas en la OLT (el ODF ya los tenía)
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS columnas integer, ADD COLUMN IF NOT EXISTS filas integer;
ALTER TABLE redes.nodo_olts DROP CONSTRAINT IF EXISTS nodo_olts_disp_ck;
ALTER TABLE redes.nodo_olts ADD CONSTRAINT nodo_olts_disp_ck CHECK ((columnas IS NULL AND filas IS NULL) OR (columnas BETWEEN 1 AND 144 AND filas BETWEEN 1 AND 144));
ALTER TABLE redes.nodo_odfs ADD COLUMN IF NOT EXISTS disp_manual boolean NOT NULL DEFAULT false;
ALTER TABLE redes.nodo_olts ADD COLUMN IF NOT EXISTS disp_manual boolean NOT NULL DEFAULT false;
-- los ODF cuya disposición se puso a mano antes del rack (sin modelo) la conservan
UPDATE redes.nodo_odfs SET disp_manual = true WHERE columnas IS NOT NULL AND modelo_id IS NULL AND NOT disp_manual;
