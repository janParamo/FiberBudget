# Caídas masivas: triangular de dónde derivan los clientes caídos

Jan approved this on 2026-12-28. He confirmed it is option (b) and the grouping by points.

## Intent

When several clients go down at once, nobody gives a distance. The NOC hands over the list of down clients, and the job is to know **where to send the crew**: the mufa, with its coordinate, where the clients converge.

Later this will connect to Zabbix, so the map turns red on its own. For now the list is entered by hand. This lives as a section of Ubicar corte.

## What the person does and sees

1. They paste the list exactly as it arrives:

   `| MGA-ENT-OLT-001 | 0/2/3 | 34 | C30112 Cairo Orlando Casanova Sequeira - ID250970 |`

   Loose lines with just «C12345 nombre» also work.
   Jan (2026-12-29): the list will not always come in that format; what matters is the code, the name and the ID. So the program also accepts:
   - columns copied from a sheet (tabs), in any order;
   - an ID column holding the number alone;
   - separators such as commas, dashes and semicolons;
   - several clients on one line.
2. They press «Triangular».
3. The result shows:
   - **The suspect points.** Each one has the mufa's name, its coordinate («Copiar»), the splitter to check if there is one, and the clients that converge there.
   - **The count:** «14 de 16 ubicados». It also lists each client that could not be placed, and why: «no está en el esquema de ninguna zona», «sin hilo asignado» or «está en N lugares y no se pudo decidir».
   - **«Ver en el mapa».** The down clients' pins pulse red. The fibre of each client lights up red up to its suspect point. Each suspect mufa gets a marker with its name. It is reactive, like the cut.
4. Each triangulation is saved, like the cuts, so it can be reviewed later.

## Rules (Jan's)

- Each client is placed in the scheme with the same rules as the cut. The ID decides first. The zone and the nearest mufa use the client's saved coordinate (COORDENADA CLIENTES).
  - In a mass outage nobody can be asked about each client. So when one is in doubt, the zones of the clients already placed decide.
  - If it is still in doubt, it goes to the list of «no se pudo decidir» and does not take part.
- From each client, its fibre is followed up to the node, as in the cut: fibres, splitters and mufas.
- **First, keep looking for a connection.** The suspect point is the **deepest** point, closest to the clients, that all the down clients share: a splitter, or a fibre between two mufas.
  - With different secondary splitters and the same primary splitter, the suspect is the primary splitter and its mufa.
- **If there is no common point before the node**, the clients are split into groups: by the fibre they leave the node on, and within each group the deepest common point again.
  - For each group the program returns its mufa and its splitter, if it has one. Example: «los de 32 clientes → MUFA X, SPL 1/8 principal» and «los de 8 → MUFA Y, SPL 1/8».
- If a group is a single client, its suspect is the client's own place (its mufa and splitter).

## Calls of mine

- **What sharing means.** Two clients share a point if they share the same splitter (by its id) or the same fibre (cable plus fibre number).
  - If they share no fibre, but they do share the same **cable** between two mufas, that counts as a common point, of kind «cable». The suspect is then the cable, with the mufa at its client-side end.
- **What the suspect gives.** Mufa name, coordinate («lat, lon» with 5 decimals), splitter name if there is one, kind (splitter / fibra / cable / lugar del cliente), and the codes of its clients.
- **The OLT port of the list (0/2/3)** is shown on each client and used to label the groups. It does not drive the triangulation: the schema saves OLT ports as plain numbers, not frame/slot/port.
- **Saving.** Each triangulation goes to the new table `redes.caidas` (migration 051). It stores the list as pasted, the result, the date and the user. There is a «Caídas guardadas» list in the same section.
- **The count of clients hanging from the suspect who are still up** («dependen 32, caídos 8») is left for later. It needs a downstream trace that does not exist yet.

## Approaches

- **(chosen) Reuse the route of the cut.** Each client's `recorrido` (house → node) is turned into a chain of keys (splitter / fibre / cable). The deepest common key is found, and the clients are grouped when there is none. It is new logic in its own module, `caidas.py`, which reuses `ubicaciones`, `elegir_lugar` and `recorrido` from `ubicar_corte`.
- **(rejected) Tracing down from the node** and marking which branch holds every down client. That needs a downstream trace, which is not there; the upward route already exists and is tested.

## Not in scope

- The Zabbix connection.
- The satellite capture for a mass outage.
- The count of clients still up under the suspect.
