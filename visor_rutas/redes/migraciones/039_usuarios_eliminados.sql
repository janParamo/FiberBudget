-- Usuarios eliminados desde la pantalla de usuarios.
-- Quien nunca hizo nada se borra de verdad. Quien dejó registros (proyectos, cambios, puntos de campo, planificación...) NO se puede borrar sin perder quién los hizo:
-- se le quita todo lo que sirve para entrar o identificarse (usuario, contraseña, correo, claves del visor, sesiones, MFA) y se marca con `eliminado_en`.
-- La fila queda solo para que esos registros sigan mostrando su nombre; no sale en la lista de usuarios ni puede entrar.
ALTER TABLE redes.usuarios ADD COLUMN IF NOT EXISTS eliminado_en timestamptz;
