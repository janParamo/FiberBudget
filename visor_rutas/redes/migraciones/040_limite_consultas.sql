-- Límite de consultas por hora de cada persona (las que piden una ruta a Google: calcular, presupuestos, lotes de coordenadas).
-- NULL = el límite general (VISOR_RATE_LIMIT_PER_HOUR, 60 por defecto). Solo lo aplican los roles con límite; el super administrador no tiene.
ALTER TABLE redes.usuarios
    ADD COLUMN IF NOT EXISTS limite_consultas_hora integer;
ALTER TABLE redes.usuarios DROP CONSTRAINT IF EXISTS usuarios_limite_consultas_ck;
ALTER TABLE redes.usuarios ADD CONSTRAINT usuarios_limite_consultas_ck CHECK (limite_consultas_hora IS NULL OR limite_consultas_hora BETWEEN 1 AND 100000);
