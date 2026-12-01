-- Login de la versión web: usuario y contraseña (hash argon2), bloqueo por intentos, sesiones en el servidor y auditoría.
-- Los usuarios que ya existen (persona_visor / usuario_windows) siguen igual; reciben usuario y contraseña con
-- `python -m visor_rutas.crear_admin` (o el administrador desde la pantalla de usuarios).
--   usuario             nombre con el que entra (único, sin distinguir mayúsculas)
--   password_hash       argon2id; nunca la contraseña
--   intentos_fallidos   se pone en 0 al entrar bien; al llegar a 5 se bloquea unos minutos (bloqueado_hasta)
--   cambiar_password    true tras un reseteo: la persona debe elegir una contraseña nueva al entrar
ALTER TABLE redes.usuarios
    ADD COLUMN IF NOT EXISTS usuario           text CHECK (usuario IS NULL OR usuario ~ '^[A-Za-z0-9._@-]{1,64}$'),
    ADD COLUMN IF NOT EXISTS password_hash     text,
    ADD COLUMN IF NOT EXISTS intentos_fallidos integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS bloqueado_hasta   timestamptz,
    ADD COLUMN IF NOT EXISTS ultimo_acceso     timestamptz,
    ADD COLUMN IF NOT EXISTS cambiar_password  boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS usuarios_usuario_uk ON redes.usuarios (lower(usuario)) WHERE usuario IS NOT NULL;

-- Sesiones: la cookie lleva un token al azar; aquí solo está su SHA-256 (quien lea la tabla no puede usarlo).
CREATE TABLE IF NOT EXISTS redes.sesiones (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    token_hash  text NOT NULL UNIQUE,
    usuario_id  bigint NOT NULL REFERENCES redes.usuarios (id) ON DELETE CASCADE,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    expira_en   timestamptz NOT NULL,
    ip          text,
    agente      text
);
CREATE INDEX IF NOT EXISTS sesiones_usuario_ix ON redes.sesiones (usuario_id);
CREATE INDEX IF NOT EXISTS sesiones_expira_ix ON redes.sesiones (expira_en);

-- Auditoría simple: quién entró, generó un presupuesto, subió un archivo, cambió una contraseña... y cuándo.
-- (Lo que se edita en la red sigue en redes.historial, con el antes y el después.)
CREATE TABLE IF NOT EXISTS redes.auditoria (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    creado_en   timestamptz NOT NULL DEFAULT now(),
    usuario_id  bigint REFERENCES redes.usuarios (id) ON DELETE SET NULL,
    usuario     text,
    accion      text NOT NULL,
    detalle     jsonb,
    ip          text
);
CREATE INDEX IF NOT EXISTS auditoria_fecha_ix ON redes.auditoria (creado_en DESC);
CREATE INDEX IF NOT EXISTS auditoria_usuario_ix ON redes.auditoria (usuario_id, creado_en DESC);
