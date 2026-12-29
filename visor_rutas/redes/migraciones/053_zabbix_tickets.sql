-- Kayako confirms the cuts of the live outages: the last not closed tickets of «Cortes de fibra» (Comunicaciones) and «Incidencias Masivas» read,
-- with their client codes, IDs and coordinates (visor_rutas/redes/zabbix.py). The match with the down clients is done when the live view is read.
ALTER TABLE redes.caidas_vivo ADD COLUMN IF NOT EXISTS tickets jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE redes.caidas_vivo ADD COLUMN IF NOT EXISTS tickets_en timestamptz;
ALTER TABLE redes.caidas_vivo ADD COLUMN IF NOT EXISTS tickets_error text;
