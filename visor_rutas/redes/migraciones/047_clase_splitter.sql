-- Clase de un splitter: primario o secundario; NULL = automática (la dice su nombre: «SPL 1/8 SECUNDARIO»).
-- Da el color de su tarjeta en el editor de mufa y el de las conexiones que llegan a él.
ALTER TABLE redes.splitters ADD COLUMN IF NOT EXISTS clase text;
ALTER TABLE redes.splitters DROP CONSTRAINT IF EXISTS splitters_clase_check;
ALTER TABLE redes.splitters ADD CONSTRAINT splitters_clase_check CHECK (clase IS NULL OR clase IN ('primario', 'secundario'));
