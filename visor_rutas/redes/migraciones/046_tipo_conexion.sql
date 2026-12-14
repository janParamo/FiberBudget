-- Tipo de una conexión (fusión) dentro de la mufa: NULL = empalme normal; continuidad, en punta, splitter primario o secundario.
-- La sangría sigue siendo la columna `sangria` (el tipo «sangria» no se guarda aquí): el tipo que se ve es «sangria» cuando esa columna es verdadera.
ALTER TABLE redes.conexiones ADD COLUMN IF NOT EXISTS tipo text;
ALTER TABLE redes.conexiones DROP CONSTRAINT IF EXISTS conexiones_tipo_check;
ALTER TABLE redes.conexiones ADD CONSTRAINT conexiones_tipo_check CHECK (tipo IS NULL OR tipo IN ('continuidad', 'punta', 'primario', 'secundario'));
