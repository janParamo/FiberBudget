-- Caídas en vivo desde Zabbix, fase 1 (zabbix.py): el programa le pregunta a Zabbix (solo lectura) qué clientes están «Unavailable by ICMP ping».
-- zabbix_caidas  cada host cliente caído: desde (el lastchange de Zabbix), hasta (cuando Zabbix cerró el problema), visto_en (la última consulta que lo traía).
--                A lo sumo una caída abierta por host (un cliente con varias sedes tiene un host por sede).
-- caidas_vivo    la foto de ahora (una sola fila): los puntos sospechosos y los clientes ubicados, para el mapa; `claves` los hosts que la forman.
CREATE TABLE IF NOT EXISTS redes.zabbix_caidas (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hostid          text NOT NULL,
    host            text NOT NULL,
    codigo          text,
    desde           timestamptz NOT NULL,
    hasta           timestamptz,
    visto_en        timestamptz NOT NULL DEFAULT now(),
    creado_en       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS zabbix_caidas_abierta_uk ON redes.zabbix_caidas (hostid) WHERE hasta IS NULL;
CREATE INDEX IF NOT EXISTS zabbix_caidas_codigo_idx ON redes.zabbix_caidas (codigo, desde DESC);
CREATE TABLE IF NOT EXISTS redes.caidas_vivo (
    id                  smallint PRIMARY KEY CHECK (id = 1),
    claves              text[] NOT NULL DEFAULT '{}',
    resultado           jsonb NOT NULL,
    actualizado_en      timestamptz NOT NULL DEFAULT now(),
    ultima_consulta_ok  timestamptz,
    error               text
);
