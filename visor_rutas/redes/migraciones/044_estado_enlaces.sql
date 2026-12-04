-- Estado de un enlace del nodo: «en falla» lo marca quien edita. Sin monitoreo en vivo, el rack dibuja con parpadeo verde un enlace completo (OLT ↔ ODF ↔ hilo de la mufa) que no está en falla,
-- y con parpadeo rojo el que está marcado en falla o el que no llega de punta a punta (le falta la OLT, el ODF o el hilo).
ALTER TABLE redes.nodo_enlaces ADD COLUMN IF NOT EXISTS en_falla boolean NOT NULL DEFAULT false;
