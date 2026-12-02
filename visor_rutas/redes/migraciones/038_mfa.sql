-- Autenticación de dos factores (TOTP: Microsoft Authenticator, Google Authenticator...).
--
-- Tabla aparte (1 a 1 con el usuario) y no columnas en redes.usuarios: esa fila se lee y se manda a la pantalla en muchos sitios y el secreto
-- (aunque va cifrado) no debe viajar con ella; además, «resetear MFA» es borrar una fila.
--   secreto_cifrado         secreto TOTP cifrado con Fernet (MFA_ENCRYPTION_KEY del .env, que NO está en la base ni en sus respaldos)
--   mfa_activo              false mientras la persona no confirme con un código válido
--   mfa_confirmado_en       cuándo lo confirmó
--   ultimo_paso_totp_usado  número de intervalo de 30 s del último código aceptado: el mismo código no vale dos veces
CREATE TABLE IF NOT EXISTS redes.usuarios_mfa (
    usuario_id              bigint PRIMARY KEY REFERENCES redes.usuarios (id) ON DELETE CASCADE,
    secreto_cifrado         text NOT NULL,
    mfa_activo              boolean NOT NULL DEFAULT false,
    mfa_confirmado_en       timestamptz,
    ultimo_paso_totp_usado  bigint,
    creado_en               timestamptz NOT NULL DEFAULT now()
);

-- Códigos de recuperación: 10 por persona, de un solo uso (formato XXXX-XXXX). Solo se guarda su hash argon2: se muestran una vez al activar.
CREATE TABLE IF NOT EXISTS redes.mfa_codigos_recuperacion (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id  bigint NOT NULL REFERENCES redes.usuarios (id) ON DELETE CASCADE,
    codigo_hash text NOT NULL,
    usado_en    timestamptz,
    creado_en   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mfa_codigos_usuario_ix ON redes.mfa_codigos_recuperacion (usuario_id) WHERE usado_en IS NULL;

-- Sesiones en dos pasos. `estado`:
--   completa                 la de siempre (8 h): la única que abre /api/*, las descargas, el SSE y la página del visor
--   pendiente_mfa            contraseña bien y falta el código (5 minutos; solo abre la pantalla del código)
--   pendiente_enrolamiento   contraseña bien pero su rol obliga a activar MFA y aún no lo hizo (5 minutos; solo abre la pantalla de activación)
-- `intentos_mfa`: códigos equivocados en esta sesión pendiente (a los 5 se cierra y cuenta como un intento fallido del usuario).
-- Las sesiones que ya existen quedan como «completa».
ALTER TABLE redes.sesiones
    ADD COLUMN IF NOT EXISTS estado       text    NOT NULL DEFAULT 'completa',
    ADD COLUMN IF NOT EXISTS intentos_mfa integer NOT NULL DEFAULT 0;
ALTER TABLE redes.sesiones DROP CONSTRAINT IF EXISTS sesiones_estado_ck;
ALTER TABLE redes.sesiones ADD CONSTRAINT sesiones_estado_ck CHECK (estado IN ('completa', 'pendiente_mfa', 'pendiente_enrolamiento'));
