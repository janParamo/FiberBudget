# Kayako confirms the fibre cuts of the live outages

## Why
- Zabbix only says that a client stopped answering ping. Correlation gives «corte probable» when 2 or more fall at once on the same point. But one client alone stays «sin confirmar»: it may be power or the client's equipment.
- The NOC already opens a ticket in Kayako for every fibre cut:
  - **Comunicaciones**, ticket type **«Fibra Óptica - Corte de Fibra»**, for a client's cut;
  - **Incidencias Masivas**, any type, for a massive cut.
- If a down client appears in one of those tickets, the cut is **confirmed**. Jan does not want to check the folders by hand.

## Goals
- Every few minutes, the program reads, read-only, the **not closed** tickets of those two folders with activity in the last 30 days.
- From each ticket it takes:
  - **client codes** (C34960);
  - **service IDs** (ID447050);
  - **coordinates** (12.628773, -87.119357).
- It looks in the subject, in the additional fields «Código de Cliente», «Diagnóstico», «Coordenadas» and «Service ID», in the yellow **notes**, and in **every comment**. Jan: the list of a massive cut comes in a note, the diagnosis or a comment, so all of them are always read.
- A down client (Zabbix) is **confirmed** when:
  - its code or ID is in one of those tickets, by code or ID; or
  - a coordinate of the ticket is ≤ 300 m from its house or from its suspect point, by proximity.
- A suspect point is confirmed when one of its clients is confirmed, or when a ticket coordinate is ≤ 300 m from it.
- **On the map, new level «corte confirmado»:**
  - magenta, above red and orange, with the suspect marker;
  - it applies even with a single client.
- **The counter** adds «· N confirmados».
- **«En vivo»** shows each ticket (number · subject · by what it matched) with a button that opens it in the **Tickets** view.
- **Tickets gets a new folder, «Cortes de fibra»:** Comunicaciones, only that type, all but the closed ones.

## Non-goals
- Never writing to Kayako.
- No ticket matching by OLT port or node name: Zabbix does not give the port. Maybe later.
- An open ticket with no down client changes nothing on the map.

## Constraints
- The viewer's Kayako fence stays: only the departments of its folders can be read. Comunicaciones enters **only with that ticket type**: department = 'Comunicaciones' AND type = 'Fibra Óptica - Corte de Fibra'.
- Without the Kayako connection in `.env` (`KAYAKO_DB_*`), nothing changes: Zabbix works as today.
- A Kayako failure never stops the Zabbix cycle. The last tickets read stay, with the error.
- Kayako is read every 5 minutes, not every Zabbix minute.
- The folders and the type are in `business_rules.yaml` (`kayako.carpetas`, `kayako.confirman_cortes`), not in code.

## Approaches
1. **Chosen: read the folders.** Every 5 min, one query for the not-closed tickets of the two folders, then their fields, notes and comments in batch. The codes, IDs and coordinates are extracted and kept in `redes.caidas_vivo.tickets`. The match is done when the live view is read, so a reused Zabbix snapshot still gets the newest tickets. Light: few open tickets.
2. **Search each down client in Kayako.** One text search per down client (150) in the comments table. Slow and heavy for Kayako. Rejected.

## Decided
- Folders: `cortes_fibra` {Comunicaciones, tipo «Fibra Óptica - Corte de Fibra», excluir Cerrado} and the existing `incidencias_masivas`. `kayako.confirman_cortes: [cortes_fibra, incidencias_masivas]`.
- Proximity: 300 m. Window: last activity ≤ 30 days.
- Storage: migration 053, columns `tickets jsonb`, `tickets_en timestamptz` and `tickets_error text` on `redes.caidas_vivo`.

## Left to the builder
- The exact SQL of the batch reading of notes, comments and fields (the tables are the ones `historial` and `consulta_personalizados` already use).
- The magenta shade, and the text of the labels.
