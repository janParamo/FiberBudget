-- Preferencias de cada persona en la versión web (menú plegado, capas del panel Lugares...). Antes eran archivos de %APPDATA% de cada PC;
-- en el servidor son por usuario. Sin fila = los valores por defecto de la página (sin preferencias guardadas).
--   clave   'preferencias' (de la página) o 'capas' (estado del panel Lugares)
CREATE TABLE IF NOT EXISTS redes.preferencias_usuario (
    usuario_id      bigint NOT NULL REFERENCES redes.usuarios (id) ON DELETE CASCADE,
    clave           text NOT NULL CHECK (clave IN ('preferencias', 'capas')),
    valor           jsonb NOT NULL,
    actualizado_en  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario_id, clave)
);
