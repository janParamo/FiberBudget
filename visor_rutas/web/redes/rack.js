/* Rack del nodo (redes/rack.js): el editor tipo «Packet Tracer sencillo» de la ventana del nodo.
 *
 *   Izquierda  el catálogo: modelos de ODF y de OLT (dibujados en vectores), lo que está «sin colocar» y los tipos de cable. Se arrastra al rack.
 *   Centro     el rack con sus U, y los equipos puestos en él como placas frontales en SVG. Rueda = acercar (tres niveles de detalle: bloque, placa con puertos, puertos numerados);
 *              arrastrar el fondo = mover la vista; doble clic en un equipo = acercarse a él. Un equipo se arrastra a otra U, o a la lista de la izquierda para sacarlo del rack.
 *   Derecha    lo que se eligió: el equipo (nombre, modelo, U, puertos, conexiones) o el rack.
 *
 * Datos: Redes.llamar("rack" | "guardar_rack" | "colocar_equipo" | "quitar_equipo" | "colocar_todo_rack"), visor_rutas/redes/rack.py. Todo lo que cambia lo guarda el servidor y devuelve el rack entero.
 * La ventana del nodo (redes/nodo.js) lo muestra como su vista principal; las listas de ODF / OLT siguen ahí («Listas») para editar nombres, puertos y enlaces.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const UH = 40, ANCHO_EQ = 440, RIEL = 16, REGLA = 38, MARGEN = 34;            // px of the scene: height of one U, width of the equipment, rack rail, ruler, margin above / below
  const DUCTO = 204, CARRILES = 44, X_DUCTO = REGLA + RIEL + ANCHO_EQ + RIEL + 8;                // the vertical cable manager (duct) at the right of the rails: the patch cords run in it
  const X_BLOQUES = X_DUCTO + CARRILES + 4;                                                          // the fibres of the cables of the node: in the duct, at the right of the lanes of the cords
  const ANCHO_RACK = X_DUCTO + DUCTO + 6;
  const K_MIN = 0.12, K_MAX = 6, K_BLOQUE = 0.5, K_NUMEROS = 1.35;               // zoom limits and the levels of detail (block / faceplate / numbered ports)
  const rk = { datos: null, nodoId: null, rackId: null, sel: null, vista: { x: 20, y: 10, k: 0.55 }, arrastre: null, ocupado: false, panel: null,
               cable: null, cx: null, hoverCx: null, cara: "frente", otra: null, animando: false, duracion: 700 };                                       // cable: the type of cable chosen for the next connections (null = automatic); cx: a connection being dragged
  const TIA_NOM = ["azul", "naranja", "verde", "marrón", "gris", "blanco", "rojo", "negro", "amarillo", "violeta", "rosa", "aqua"];       // TIA-598: the colour of tubes and fibres, in this order, repeated every 12
  const TIA = ["#1f5fd1", "#f28c28", "#2e9d4a", "#8b5a2b", "#8c8c8c", "#ffffff", "#e53935", "#111111", "#f7d117", "#7e3fbf", "#f06ba8", "#2ec4d6"];
  
  /** Tube and fibre of fibre `n` of a cable (12 per tube): fibre 13 = tube 2 (orange), fibre 1 of it (blue). */
  const tuboDe = (n) => { const i = n - 1, t = Math.floor(i / 12), p = i % 12; return { tubo: t + 1, tubo_color: TIA_NOM[t % 12], tubo_hex: TIA[t % 12], hilo: p + 1, hilo_color: TIA_NOM[p], hilo_hex: TIA[p] }; };
  const tras = () => rk.cara === "trasera";
  const puedeEditar = () => !!(rk.datos && rk.datos.nodo && rk.datos.nodo.puede_editar);
  const rackActual = () => (rk.datos ? rk.datos.racks.find((r) => r.id === rk.rackId) || rk.datos.racks[0] || null : null);
  const estado = (t, tipo) => { const e = $("rk-estado"); if (e) { e.textContent = t || ""; e.className = `vp-estado${tipo === "error" ? " error" : ""}`; } };
  const errores = (r) => (r.errores ? Object.values(r.errores).join(" · ") : r.error);

  // ------------------------------------------------------------------ datos
  async function llamar(metodo, args) {
    rk.ocupado = true;
    let r;
    try { r = await Redes.llamar(metodo, args); } finally { rk.ocupado = false; }
    if (!r.ok) { estado(errores(r), "error"); return null; }
    estado("");
    return r;
  }

  async function cargar() {
    if (rk.nodoId == null) return false;
    const r = await llamar("rack", { nodo_id: rk.nodoId });
    if (!r) return false;
    aplicar(r);
    return true;
  }

  function aplicar(r, avisar = false) {
    rk.datos = r;
    if (!r.racks.some((x) => x.id === rk.rackId)) rk.rackId = r.racks[0] ? r.racks[0].id : null;
    if (rk.sel && (rk.sel.tipo === "conexion" ? !r.enlaces.some((x) => x.id === rk.sel.id) : !equipoDe(rk.sel.tipo, rk.sel.id))) rk.sel = null;
    pintar();
    if (avisar && window.Nodo && window.Nodo.recargar) { rk.ocupado = true; Promise.resolve(window.Nodo.recargar()).finally(() => { rk.ocupado = false; }); }       // the lists and the node drawing follow
  }

  const todosLosEquipos = () => (rk.datos ? [...rk.datos.racks.flatMap((r) => r.equipos), ...rk.datos.sin_colocar] : []);
  const equipoDe = (tipo, id) => todosLosEquipos().find((e) => e.tipo === tipo && e.id === id) || null;
  const modeloDe = (e) => (rk.datos ? rk.datos.modelos.find((m) => m.id === e.modelo_id) || null : null);
  const disposicion = (e) => {
    const m = modeloDe(e), columnas = e.columnas || (m && m.columnas) || Math.min(e.puertos, e.tipo === "olt" ? 8 : 12);
    return { columnas, filas: e.filas || (m && m.filas && m.columnas === columnas ? m.filas : Math.ceil(e.puertos / columnas)) };
  };

  /** The state of a connection: «ok» when it reaches from the OLT through the ODF to a fibre of a cable and is not marked as failing; «mal» otherwise (green / red blinking in the rack). */
  const estadoEnlace = (x) => (!x.en_falla && x.olt_id && x.odf_id && x.hilo_id ? "ok" : "mal");
  /** Map(port → "ok" | "mal") of the connected ports of an equipment. */
  /** Does this row belong to the face `cara` of its ODF port? (front = the patch cord to the OLT, back = the splice to the fibre; null = either) */
  const deCara = (x, e, cara) => e.tipo !== "odf" || !cara || (cara === "frente" ? !!x.olt_id : !!x.hilo_id);
  function estadosPuertos(e, cara) {
    const mapa = new Map();
    (rk.datos ? rk.datos.enlaces : []).filter((x) => deCara(x, e, cara)).forEach((x) => {
      if (e.tipo === "odf" && x.odf_id === e.id) mapa.set(x.odf_puerto, estadoEnlace(x));
      if (e.tipo === "olt" && x.olt_id === e.id) mapa.set(x.olt_puerto, estadoEnlace(x));
    });
    return mapa;
  }

  /** Map(port → colour of the cord plugged in it): the cable type of the patch (OLT↔ODF) or, with no OLT, the one to the fibre. */
  function coloresPuertos(e, cara) {
    const mapa = new Map();
    (rk.datos ? rk.datos.enlaces : []).filter((x) => deCara(x, e, cara)).forEach((x) => {
      const color = colorCable(x.olt_id && x.odf_id ? x.tipo_cable_id : x.tipo_cable_hilo_id || x.tipo_cable_id, "#9ca3af");
      if (e.tipo === "odf" && x.odf_id === e.id) mapa.set(x.odf_puerto, color);
      if (e.tipo === "olt" && x.olt_id === e.id) mapa.set(x.olt_puerto, color);
    });
    return mapa;
  }

  /** What is connected to each port of an equipment: Map(port → text). */
  function conexiones(e, cara) {
    const mapa = new Map();
    (rk.datos ? rk.datos.enlaces : []).filter((x) => deCara(x, e, cara)).forEach((x) => {
      const t = x.hilo_numero ? tuboDe(x.hilo_numero) : null, hilo = x.hilo_numero ? `${x.cable_nombre} hilo ${x.hilo_numero} (tubo ${t.tubo_color}, hilo ${t.hilo_color})${x.destino_nombre ? ` → ${x.destino_nombre}` : ""}` : "";
      if (e.tipo === "odf" && x.odf_id === e.id) mapa.set(x.odf_puerto, [cara === "trasera" ? "" : x.olt_nombre ? `${x.olt_nombre} puerto ${x.olt_puerto}` : "", cara === "frente" ? "" : hilo].filter(Boolean).join(" · ") || "conectado");
      if (e.tipo === "olt" && x.olt_id === e.id) mapa.set(x.olt_puerto, [x.odf_nombre ? `${x.odf_nombre} puerto ${x.odf_puerto}` : "", hilo].filter(Boolean).join(" · ") || "conectado");
    });
    return mapa;
  }

  // ------------------------------------------------------------------ placas frontales en SVG (las mismas para el rack y para las miniaturas del catálogo)
  const COL = { libre: "#35b36a", ocupado: "#3b82f6", ledOff: "#2a3340" };

  /** The faceplate of an ODF `ancho` × `alto` (scene units): a light panel with rack ears and a grid of SC adapters (blue = in use, green = free). */
  /** Where the grid of ports of an equipment is on its faceplate: the same numbers draw the ports and place the ends of the cables. */
  function rejilla(e, ancho, alto) {
    const olt = e.tipo === "olt", x0 = olt ? 120 : 86, x1 = olt ? ancho - 112 : ancho - 26, y0 = 7, y1 = alto - 7;
    const { columnas, filas } = disposicion(e);                                                      // as set (an ODF is created with 12 columns); the ports fill the faceplate, so more U or fewer rows / columns make them bigger
    return { columnas, filas, x0, y0, cw: (x1 - x0) / columnas, ch: (y1 - y0) / filas, hueco: olt ? 4 : 3 };
  }
  /** The centre of port `n` in the scene (the equipment must be in the rack). */
  function centroPuerto(r, e, n) {
    const alto = e.alto_u * UH - 2, g = rejilla(e, ANCHO_EQ, alto), i = n - 1, c = i % g.columnas, f = Math.floor(i / g.columnas);
    return { x: REGLA + RIEL + g.x0 + c * g.cw + (g.cw - g.hueco) / 2, y: yDeU(r, e.rack_u, e.alto_u) + 1 + g.y0 + f * g.ch + (g.ch - 3) / 2 };
  }

  function placaOdf(e, ancho, alto, op) {
    const usados = op.usados || new Map();
    const { columnas, x0, y0, cw, ch } = rejilla(e, ancho, alto);
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-odf)" stroke="#7b8797" stroke-width="1.2"/>
      <rect width="18" height="${alto}" rx="3" fill="#a9b2bf"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#a9b2bf"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#6b7686"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#6b7686"/>`).join("")}
      <rect class="rk-etq" x="24" y="${alto / 2 - 11}" width="54" height="22" rx="3" fill="#eef1f5" stroke="#9aa4b2"/>`;
    s += `<text class="rk-etq" x="51" y="${alto / 2 + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="#1f2937"${op.etiqueta.length > 7 ? ` textLength="48" lengthAdjust="spacingAndGlyphs"` : ""}>${esc(op.etiqueta || "ODF")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 + 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#374151">${usados.size}/${e.puertos} puertos</text>`;
    for (let i = 0; i < e.puertos; i++) {
      const c = i % columnas, f = Math.floor(i / columnas), x = x0 + c * cw, y = y0 + f * ch, w = Math.max(3, cw - 3), h = Math.max(3, ch - 3), n = i + 1, ocupado = usados.has(n);
      s += `<g data-rk-puerto="${n}"><title>Puerto ${n} · ${ocupado ? esc(usados.get(n)) : "libre"}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="url(#rk-sc)" stroke="${ocupado ? "#93c5fd" : "#0f2a5e"}" stroke-width="${ocupado ? 1.8 : 1}"/>
        <rect x="${x + w * 0.2}" y="${y + h * 0.22}" width="${w * 0.6}" height="${h * 0.56}" rx="1.4" fill="${ocupado ? "#e8f0ff" : "#07142e"}"/>
        ${ocupado ? `<rect x="${x + w * 0.3}" y="${y + h * 0.3}" width="${w * 0.4}" height="${h * 0.4}" rx="1" fill="${(op.colores && op.colores.get(n)) || "#9ca3af"}" stroke="#05070b" stroke-width=".6"/>` : `<rect x="${x + w * 0.34}" y="${y + h * 0.42}" width="${w * 0.32}" height="${h * 0.16}" rx=".8" fill="#274a8f"/>`}
        ${op.estados && op.estados.has(n) ? `<circle class="rk-led ${op.estados.get(n)}" cx="${x + w - Math.min(4, w * 0.16) - 1}" cy="${y + Math.min(4, h * 0.16) + 1}" r="${Math.max(1.4, Math.min(3.4, Math.min(w, h) * 0.13))}"/>` : ""}
        ${op.numeros && w * rk.vista.k >= 9 ? `<text x="${x + w / 2}" y="${y + h * 0.5 + Math.min(22, h * 0.5, w * 0.5) * 0.36}" text-anchor="middle" font-size="${Math.min(22, h * 0.5, w * 0.5)}" font-weight="700" fill="${ocupado ? "#fff" : "#1e3a5f"}">${n}</text>` : ""}</g>`;
    }
    return s;
  }

  /** The faceplate of an OLT: a dark chassis with status LEDs, management ports, the PON ports as SFP cages (LED blue = in use, green = free) and two power supplies. */
  function placaOlt(e, ancho, alto, op) {
    const { columnas, filas } = disposicion(e), usados = op.usados || new Map();
    const { x0, y0, cw, ch } = rejilla(e, ancho, alto);
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-olt)" stroke="#0a0c10" stroke-width="1.4"/>
      <rect width="18" height="${alto}" rx="3" fill="#10131a"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#10131a"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#586174"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#586174"/>`).join("")}
      <rect class="rk-etq" x="24" y="${alto / 2 - 11}" width="86" height="22" rx="3" fill="#0f141c" stroke="#3a4558"/>
      <text class="rk-etq" x="67" y="${alto / 2 + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="#93c5fd"${op.etiqueta.length > 11 ? ` textLength="78" lengthAdjust="spacingAndGlyphs"` : ""}>${esc(op.etiqueta || "OLT")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 + 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#cbd5e1">${usados.size}/${e.puertos} puertos PON</text>`;
    if (alto >= UH * 1.5) s += ["#22c55e", "#3b82f6", "#475569"].map((c, i) => `<circle cx="${34 + i * 16}" cy="12" r="3" fill="${c}"/>`).join("");              // status LEDs (power, running, alarm)
    for (let i = 0; i < e.puertos; i++) {
      const c = i % columnas, f = Math.floor(i / columnas), x = x0 + c * cw, y = y0 + f * ch, w = Math.max(3, cw - 4), h = Math.max(3, ch - 3), n = i + 1, ocupado = usados.has(n);
      s += `<g data-rk-puerto="${n}"><title>Puerto PON ${n} · ${ocupado ? esc(usados.get(n)) : "libre"}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="#0b0e14" stroke="${ocupado ? COL.ocupado : "#5b6678"}" stroke-width="${ocupado ? 1.5 : 1}"/>
        <rect x="${x + w * 0.12}" y="${y + h * 0.45}" width="${w * 0.76}" height="${h * 0.42}" rx="1" fill="#1a2230"/>
        <circle ${op.estados && op.estados.has(n) ? `class="rk-led ${op.estados.get(n)}"` : `fill="${COL.ledOff}"`} cx="${x + w / 2}" cy="${y + h * 0.24}" r="${Math.max(1.6, Math.min(3.6, h * 0.14))}"/>
        ${op.numeros && w * rk.vista.k >= 9 ? `<text x="${x + w / 2}" y="${y + h * 0.78}" text-anchor="middle" font-size="${Math.min(16, w * 0.38, h * 0.3)}" font-weight="700" fill="#cbd5e1">${n}</text>` : ""}</g>`;
    }
    for (let i = 0; i < 2; i++) {                                                                   // the two power supplies
      const px = ancho - 104 + i * 42;
      s += `<rect x="${px}" y="7" width="38" height="${alto - 14}" rx="3" fill="#2b3342" stroke="#475569"/><circle cx="${px + 19}" cy="${alto / 2}" r="${Math.min(9, (alto - 14) / 3)}" fill="#0b0e14" stroke="#64748b"/>
        <text x="${px + 19}" y="${alto - 11}" text-anchor="middle" font-size="7" fill="#94a3b8">PWR</text>`;
    }
    if (alto >= UH * 1.5) s += `${[0, 1, 2, 3].map((i) => `<rect x="${28 + (i % 2) * 20}" y="${alto / 2 + 18 + Math.floor(i / 2) * 11}" width="16" height="9" rx="1.5" fill="#0b0e14" stroke="#64748b"/>`).join("")}`;
    return s;
  }

  // ------------------------------------------------------------------ la parte trasera: ODF espejado (el puerto 1 a la derecha, números legibles) y OLT sin puertos PON
  /** The grid of ports of the back of an equipment: the same cells as the front, mirrored (the label goes to the other side). */
  function rejillaTras(e, ancho, alto) {
    const g = rejilla(e, ancho, alto), olt = e.tipo === "olt", x0 = olt ? 112 : 26, x1 = olt ? ancho - 120 : ancho - 86;
    return { ...g, x0, cw: (x1 - x0) / g.columnas };
  }
  const xEquipoTras = () => ANCHO_RACK - (REGLA + RIEL) - ANCHO_EQ;
  /** The centre of port `n` seen from behind (the scene of the back face is the front one mirrored: the duct, the cable and the cords are at the other side). */
  function centroPuertoTras(r, e, n) {
    const alto = e.alto_u * UH - 2, g = rejillaTras(e, ANCHO_EQ, alto), i = n - 1, c = g.columnas - 1 - (i % g.columnas), f = Math.floor(i / g.columnas);
    return { x: xEquipoTras() + g.x0 + c * g.cw + (g.cw - g.hueco) / 2, y: yDeU(r, e.rack_u, e.alto_u) + 1 + g.y0 + f * g.ch + (g.ch - 3) / 2 };
  }

  /** The back of an ODF: the rear of each SC adapter (a dot with the colour of the fibre spliced to it), the number readable, port 1 at the right. */
  function placaOdfTras(e, ancho, alto, op) {
    const { columnas, x0, y0, cw, ch } = rejillaTras(e, ancho, alto), usados = op.usados || new Map();
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-odf-t)" stroke="#6b7686" stroke-width="1.2"/>
      <rect width="18" height="${alto}" rx="3" fill="#8f99a8"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#8f99a8"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#5b6574"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#5b6574"/>`).join("")}
      <rect x="${ancho - 78}" y="${alto / 2 - 11}" width="54" height="22" rx="3" fill="#dfe4ea" stroke="#8892a0"/>
      <text class="rk-etq-t" x="${ancho - 51}" y="${alto / 2 + 4}" text-anchor="middle" font-size="10" font-weight="700" fill="#1f2937"${op.etiqueta.length > 7 ? ` textLength="48" lengthAdjust="spacingAndGlyphs"` : ""}>${esc(op.etiqueta || "ODF")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 - 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#374151">trasera · ${usados.size}/${e.puertos} empalmes</text>`;
    for (let i = 0; i < e.puertos; i++) {
      const c = columnas - 1 - (i % columnas), f = Math.floor(i / columnas), x = x0 + c * cw, y = y0 + f * ch, w = Math.max(3, cw - 3), h = Math.max(3, ch - 3), n = i + 1, ocupado = usados.has(n);
      const hx = ocupado && op.hilos && op.hilos.get(n) ? op.hilos.get(n) : null;
      s += `<g data-rk-puerto="${n}" data-rk-cara="trasera"><title>Puerto ${n} (trasera) · ${ocupado ? esc(usados.get(n)) : "sin empalme"}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="#4b5563" stroke="${ocupado ? "#93c5fd" : "#1f2937"}" stroke-width="${ocupado ? 1.8 : 1}"/>
        <rect x="${x + w * 0.16}" y="${y + h * 0.16}" width="${w * 0.68}" height="${h * 0.68}" rx="1.4" fill="#2b3340"/>
        <circle cx="${x + w / 2}" cy="${y + h * 0.5}" r="${Math.max(1.4, Math.min(w, h) * 0.2)}" fill="${hx || "#111827"}" stroke="${hx ? "#05070b" : "#374151"}" stroke-width=".6"/>
        ${op.numeros && w * rk.vista.k >= 9 ? `<text x="${x + w / 2}" y="${y + h - Math.min(2.5, h * 0.08)}" text-anchor="middle" font-size="${Math.min(14, h * 0.3, w * 0.45)}" font-weight="700" fill="#e5e7eb">${n}</text>` : ""}</g>`;
    }
    return s;
  }

  /** The back of an OLT: two power supplies with their inlets, the fan modules and the ground screw. There are no PON ports to connect here. */
  function placaOltTras(e, ancho, alto, op) {
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-olt)" stroke="#0a0c10" stroke-width="1.4"/>
      <rect width="18" height="${alto}" rx="3" fill="#10131a"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#10131a"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#586174"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#586174"/>`).join("")}
      <rect class="rk-etq-t" x="${ancho - 112}" y="${alto / 2 - 11}" width="86" height="22" rx="3" fill="#0f141c" stroke="#3a4558"/>
      <text x="${ancho - 69}" y="${alto / 2 + 4}" text-anchor="middle" font-size="10" font-weight="700" fill="#93c5fd"${op.etiqueta.length > 11 ? ` textLength="78" lengthAdjust="spacingAndGlyphs"` : ""}>${esc(op.etiqueta || "OLT")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 - 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#cbd5e1">OLT · parte trasera</text>`;
    for (let i = 0; i < 2; i++) {                                                                                  // power supplies (C14 inlet and the switch)
      const px = 28 + i * 70;
      s += `<rect x="${px}" y="7" width="64" height="${alto - 14}" rx="3" fill="#2b3342" stroke="#475569"/><rect x="${px + 8}" y="${alto / 2 - Math.min(9, (alto - 14) / 4)}" width="26" height="${Math.min(18, (alto - 14) / 2)}" rx="2" fill="#0b0e14" stroke="#64748b"/>
        <circle cx="${px + 49}" cy="${alto / 2}" r="${Math.min(7, (alto - 14) / 4)}" fill="#111827" stroke="#64748b"/><text x="${px + 32}" y="${alto - 10}" text-anchor="middle" font-size="7" fill="#94a3b8">PSU ${i + 1}</text>`;
    }
    for (let i = 0; i < 3; i++) {                                                                                    // fan modules
      const cx = 200 + i * 52, r = Math.min(20, (alto - 14) / 2 - 1);
      s += `<rect x="${cx - 24}" y="7" width="48" height="${alto - 14}" rx="3" fill="#1b2230" stroke="#475569"/><circle cx="${cx}" cy="${alto / 2}" r="${r}" fill="#0b0e14" stroke="#64748b"/>
        <path d="M${cx - r * 0.7},${alto / 2} h${r * 1.4} M${cx},${alto / 2 - r * 0.7} v${r * 1.4}" stroke="#334155" stroke-width="1.4"/>`;
    }
    return s + `<circle cx="${ancho - 40}" cy="${alto - 12}" r="4" fill="#9ca3af" stroke="#05070b"/><text x="${ancho - 52}" y="${alto - 9}" text-anchor="end" font-size="7" fill="#94a3b8">GND</text>`;
  }
  const placaTras = (e, ancho, alto, op) => (e.tipo === "olt" ? placaOltTras(e, ancho, alto, op) : placaOdfTras(e, ancho, alto, op)) + `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-brillo)" pointer-events="none"/>`;

  const rejillaDe = (e) => rejilla(e, ANCHO_EQ, e.alto_u * UH - 2);
  const placa = (e, ancho, alto, op) => (e.tipo === "olt" ? placaOlt(e, ancho, alto, op) : placaOdf(e, ancho, alto, op)) + `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-brillo)" pointer-events="none"/>`;       // (a soft light on the top edge: the metal)
  const defs = `<defs>
    <linearGradient id="rk-odf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e6ebf1"/><stop offset="1" stop-color="#c3cad5"/></linearGradient>
    <linearGradient id="rk-odf-t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#cdd3dc"/><stop offset="1" stop-color="#a4adba"/></linearGradient>
    <linearGradient id="rk-olt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b323f"/><stop offset="1" stop-color="#171b23"/></linearGradient>
    <linearGradient id="rk-sc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3b82f6"/><stop offset="1" stop-color="#1d4ed8"/></linearGradient>
    <linearGradient id="rk-brillo" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".55"/><stop offset=".18" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="#000" stop-opacity=".18"/></linearGradient>
    <linearGradient id="rk-metal" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#3a4357"/><stop offset="0.5" stop-color="#2a3142"/><stop offset="1" stop-color="#3a4357"/></linearGradient>
  </defs>`;

  /** A catalogue model drawn as a thumbnail (an equipment that is not in any rack). */
  function miniatura(m) {
    const e = { tipo: m.tipo, id: 0, puertos: m.puertos, columnas: m.columnas, filas: m.filas, modelo_id: m.id, alto_u: m.alto_u };
    const alto = m.alto_u * UH - 2;
    return `<svg viewBox="0 0 ${ANCHO_EQ} ${alto}" width="100%" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${placa(e, ANCHO_EQ, alto, { etiqueta: m.tipo.toUpperCase(), numeros: false })}</svg>`;
  }

  // ------------------------------------------------------------------ el rack
  const yDeU = (r, u, alto) => MARGEN + (r.unidades - (u + alto - 1)) * UH;

  const tituloRack = (r) => `${r.nombre} · ${r.unidades} U · Vista ${tras() ? "trasera" : "frontal"}`;
  function dibujarRack(r) {
    const alto = r.unidades * UH, xEq = REGLA + RIEL;
    let s = `<g class="rk-rack" data-rk-rack="${r.id}">
      <text class="rk-titulo" x="${ANCHO_RACK / 2}" y="${MARGEN - 20}" text-anchor="middle" font-size="15" font-weight="700" fill="#cbd5e1">${esc(tituloRack(r))}</text>
      <rect x="${REGLA - 16}" y="${MARGEN - 16}" width="${X_DUCTO + DUCTO - REGLA + 24}" height="${alto + 32}" rx="9" fill="#171c27" stroke="#05070b" stroke-width="2.5"/>
      <rect x="${REGLA - 16}" y="${MARGEN - 16}" width="${X_DUCTO + DUCTO - REGLA + 24}" height="7" rx="3" fill="#2a3242"/><rect x="${REGLA - 8}" y="${MARGEN + alto + 20}" width="26" height="8" rx="2" fill="#0a0d13"/><rect x="${X_DUCTO + DUCTO - 12}" y="${MARGEN + alto + 20}" width="26" height="8" rx="2" fill="#0a0d13"/>
      <rect x="${REGLA - 6}" y="${MARGEN - 8}" width="${RIEL * 2 + ANCHO_EQ + 12}" height="${alto + 16}" rx="6" fill="url(#rk-metal)" stroke="#0e121a" stroke-width="2"/>
      <rect x="${xEq}" y="${MARGEN}" width="${ANCHO_EQ}" height="${alto}" fill="#0d111a"/>
      <rect x="${X_DUCTO}" y="${MARGEN - 8}" width="${DUCTO - 4}" height="${alto + 16}" rx="5" fill="#0f131b" stroke="#2a3242" stroke-width="1.5"/>`;
    for (let u = 1; u <= r.unidades; u++) {                                                         // the duct: ribs and a D-ring every 2 U
      const y = yDeU(r, u, 1);
      s += `<line x1="${X_DUCTO + 3}" x2="${X_DUCTO + DUCTO - 7}" y1="${y + UH - 1}" y2="${y + UH - 1}" stroke="#1a2130"/>`;
      if (u % 2 === 0) s += `<path d="M${X_DUCTO - 1},${y + 8} h7 v12 h-7" fill="none" stroke="#3a4558" stroke-width="2.2" stroke-linecap="round"/><path d="M${X_DUCTO + DUCTO - 3},${y + 8} h-7 v12 h7" fill="none" stroke="#3a4558" stroke-width="2.2" stroke-linecap="round"/>`;
    }
    for (let u = 1; u <= r.unidades; u++) {                                                         // the U: ruler, rail holes and the slot (hit area, lit while dragging)
      const y = yDeU(r, u, 1);
      s += `<text x="${REGLA - 12}" y="${y + UH / 2 + 4}" text-anchor="end" font-size="11" fill="#64748b">${u}</text>
        <line x1="${xEq}" x2="${xEq + ANCHO_EQ}" y1="${y}" y2="${y}" stroke="#1b2230"/>
        <rect x="${REGLA + 3}" y="${y + UH / 2 - 3}" width="10" height="6" rx="2" fill="#0d111a"/><rect x="${xEq + ANCHO_EQ + 3}" y="${y + UH / 2 - 3}" width="10" height="6" rx="2" fill="#0d111a"/>
        <rect class="rk-casilla" data-rk-u="${u}" x="${xEq}" y="${y}" width="${ANCHO_EQ}" height="${UH}" fill="transparent"/>`;
    }
    r.equipos.forEach((e) => { s += dibujarEquipo(r, e); });
    return s + `<rect id="rk-hueco" x="${xEq}" y="0" width="${ANCHO_EQ}" height="0" rx="3" fill="none" stroke="none" pointer-events="none"/></g>`;
  }

  function dibujarEquipo(r, e) {
    const k = rk.vista.k, y = yDeU(r, e.rack_u, e.alto_u), alto = e.alto_u * UH - 2, sel = rk.sel && rk.sel.tipo === e.tipo && rk.sel.id === e.id;
    const op = { etiqueta: e.nombre.length > 16 ? e.nombre.slice(0, 15) + "…" : e.nombre, bloque: k < K_BLOQUE, numeros: k >= K_NUMEROS, usados: conexiones(e, "frente"), estados: estadosPuertos(e, "frente"), colores: coloresPuertos(e, "frente") };
    return `<g class="rk-equipo${sel ? " sel" : ""}" data-rk-equipo="${e.tipo}:${e.id}" transform="translate(${REGLA + RIEL},${y + 1})">
      <title>${esc(e.nombre)} · ${esc(e.modelo || e.tipo.toUpperCase())} · U${e.rack_u}${e.alto_u > 1 ? `-U${e.rack_u + e.alto_u - 1}` : ""} · ${e.ocupados}/${e.puertos} puertos en uso</title>
      ${placa(e, ANCHO_EQ, alto, op)}
      ${sel ? `<rect x="-3" y="-3" width="${ANCHO_EQ + 6}" height="${alto + 6}" rx="5" fill="none" stroke="#60a5fa" stroke-width="2.5" pointer-events="none"/>` : ""}</g>`;
  }

  /** The rack seen from behind: the same cabinet mirrored (the cable duct, with the cable of the mufa, is at the left now), the equipment with its rear plates. */
  function dibujarRackTras(r) {
    const alto = r.unidades * UH, xEq = xEquipoTras(), m = (x, w = 0) => ANCHO_RACK - x - w, W = X_DUCTO + DUCTO - REGLA + 24;
    let s = `<g class="rk-rack rk-rack-tras" data-rk-rack="${r.id}">
      <text class="rk-titulo" x="${ANCHO_RACK / 2}" y="${MARGEN - 20}" text-anchor="middle" font-size="15" font-weight="700" fill="#cbd5e1">${esc(tituloRack(r))}</text>
      <rect x="${m(REGLA - 16, W)}" y="${MARGEN - 16}" width="${W}" height="${alto + 32}" rx="9" fill="#171c27" stroke="#05070b" stroke-width="2.5"/>
      <rect x="${m(REGLA - 16, W)}" y="${MARGEN - 16}" width="${W}" height="7" rx="3" fill="#2a3242"/>
      <rect x="${m(REGLA - 6, RIEL * 2 + ANCHO_EQ + 12)}" y="${MARGEN - 8}" width="${RIEL * 2 + ANCHO_EQ + 12}" height="${alto + 16}" rx="6" fill="url(#rk-metal)" stroke="#0e121a" stroke-width="2"/>
      <rect x="${xEq}" y="${MARGEN}" width="${ANCHO_EQ}" height="${alto}" fill="#0d111a"/>
      <rect x="${m(X_DUCTO, DUCTO - 4)}" y="${MARGEN - 8}" width="${DUCTO - 4}" height="${alto + 16}" rx="5" fill="#0f131b" stroke="#2a3242" stroke-width="1.5"/>`;
    for (let u = 1; u <= r.unidades; u++) {
      const y = yDeU(r, u, 1);
      s += `<line x1="${m(X_DUCTO + 3)}" x2="${m(X_DUCTO + DUCTO - 7)}" y1="${y + UH - 1}" y2="${y + UH - 1}" stroke="#1a2130"/>
        <text x="${m(REGLA - 12)}" y="${y + UH / 2 + 4}" text-anchor="start" font-size="11" fill="#64748b">${u}</text>
        <line x1="${xEq}" x2="${xEq + ANCHO_EQ}" y1="${y}" y2="${y}" stroke="#1b2230"/>`;
    }
    r.equipos.forEach((e) => { s += dibujarEquipoTras(r, e); });
    return s + `</g>`;
  }

  function dibujarEquipoTras(r, e) {
    const k = rk.vista.k, y = yDeU(r, e.rack_u, e.alto_u), alto = e.alto_u * UH - 2, sel = rk.sel && rk.sel.tipo === e.tipo && rk.sel.id === e.id, x = xEquipoTras();
    const hilos = new Map();
    (rk.datos ? rk.datos.enlaces : []).forEach((q) => { if (e.tipo === "odf" && q.odf_id === e.id && q.hilo_id) hilos.set(q.odf_puerto, tuboDe(q.hilo_numero).hilo_hex); });
    const op = { etiqueta: e.nombre.length > 16 ? e.nombre.slice(0, 15) + "…" : e.nombre, bloque: k < K_BLOQUE, numeros: k >= K_NUMEROS, usados: conexiones(e, "trasera"), hilos };
    return `<g class="rk-equipo rk-equipo-tras${sel ? " sel" : ""}" data-rk-equipo="${e.tipo}:${e.id}" transform="translate(${x},${y + 1})">
      <title>${esc(e.nombre)} (parte trasera) · ${esc(e.modelo || e.tipo.toUpperCase())} · U${e.rack_u}${e.alto_u > 1 ? `-U${e.rack_u + e.alto_u - 1}` : ""}</title>
      ${placaTras(e, ANCHO_EQ, alto, op)}
      ${sel ? `<rect x="-3" y="-3" width="${ANCHO_EQ + 6}" height="${alto + 6}" rx="5" fill="none" stroke="#60a5fa" stroke-width="2.5" pointer-events="none"/>` : ""}</g>`;
  }

  // ------------------------------------------------------------------ los cables del nodo hacia las mufas: un panel de hilos DENTRO del rack, y las conexiones
  /** The cables of the node are not equipment: seen from behind they come in at the top of the duct (left, once the rack is mirrored) and each one opens into its tubes of 12 fibres, one row per tube. */
  const ETQ = 42;                                                                                                // the gutter of the tube labels, at the left of each card
  const nombreMufa = (c) => (c.otro.tipo === "mufa" && !/^mufa/i.test(c.otro.nombre) ? `Mufa ${c.otro.nombre}` : c.otro.nombre);
  const tituloCable = (c) => `Cable ${c.fibras.length}H → ${nombreMufa(c)}`;
  function tarjetasDeCables(r) {
    const d = rk.datos;
    if (!d || !r) return [];
    const COLS = 12, cab = 26, sep = 14, filas = d.cables.map((c) => Math.max(1, Math.ceil(c.fibras.length / COLS))), total = filas.reduce((s, n) => s + n, 0);
    const P = 9, CH = Math.max(16, Math.min(18, (r.unidades * UH - 8 - d.cables.length * (cab + sep)) / Math.max(1, total)))          // rows tall enough for a lane between them;
    const altos = d.cables.map((c, i) => cab + filas[i] * CH + 4 + sep), suma = altos.reduce((s, n) => s + n, 0), alto = r.unidades * UH;
    const tope = Math.max(0, ...r.equipos.map((e) => e.rack_u + e.alto_u - 1));                         // the blocks start at the height of the highest equipment (the cords stay short) and never leave the rack
    let y = Math.max(MARGEN + 18, Math.min(tope ? yDeU(r, tope, 1) : MARGEN + alto - suma, MARGEN + alto - suma));
    return d.cables.map((c, i) => {
      const w = ETQ + COLS * P + 10, h = cab + filas[i] * CH + 4, caja = { cable: c, x: ANCHO_RACK - X_BLOQUES - w, y, w, h, g: { x0: ETQ + 4, y0: cab, columnas: COLS, cw: P, ch: CH } };
      y += h + sep;
      return caja;
    });
  }
  const centroHilo = (caja, numero) => {
    const i = caja.cable.fibras.findIndex((f) => f.numero === numero), g = caja.g;
    return i < 0 ? null : { x: caja.x + g.x0 + (i % g.columnas) * g.cw + g.cw / 2, y: caja.y + g.y0 + Math.floor(i / g.columnas) * g.ch + g.ch / 2 };
  };
  const anchoEscena = () => ANCHO_RACK;
  const colorCable = (id, porOmision) => { const c = rk.datos && rk.datos.tipos_cable.find((x) => x.id === id); return c ? c.color : porOmision; };
  const recortar = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

  function dibujarCables(cajas) {
    const usados = new Set((rk.datos ? rk.datos.enlaces : []).filter((x) => x.hilo_id).map((x) => `${x.cable_id}:${x.hilo_numero}`)), k = rk.vista.k;
    return cajas.map((c) => {
      const r = Math.max(1.6, c.g.cw / 2 - 1.2), tubos = Math.max(1, Math.ceil(c.cable.fibras.length / 12));
      let s = `<g class="rk-tarjeta" data-rk-tarjeta="${c.cable.id}" transform="translate(${c.x},${c.y})"><title>${esc(tituloCable(c.cable))} · ${c.cable.fibras.length} hilos en ${tubos} tubo${tubos === 1 ? "" : "s"} de 12</title>
      <path d="M${c.w / 2},-14 V-5 H-6" fill="none" stroke="#94a3b8" stroke-width="4" stroke-linecap="round"/><path d="M${c.w / 2 - 4},-12 l4,-5 l4,5" fill="none" stroke="#94a3b8" stroke-width="1.6"/>
      <rect width="${c.w}" height="${c.h}" rx="6" fill="#0d3b46" stroke="#14b8a6" stroke-opacity=".55" stroke-width="1.6"/>
      <text class="rk-cable-titulo" x="8" y="11" font-size="8.5" font-weight="700" fill="#99f6e4">${esc(recortar(tituloCable(c.cable), 33))}</text>
      <text x="8" y="21" font-size="7.5" fill="#7dd3c8">${c.cable.fibras.length} hilos · ${tubos} tubo${tubos === 1 ? "" : "s"} de 12 · TIA-598</text>
      <path d="M-6,-5 V${c.g.y0 + (tubos - 0.5) * c.g.ch}" fill="none" stroke="#94a3b8" stroke-width="3" stroke-linecap="round"/>`;
      for (let t = 0; t < tubos; t++) {                                                                       // one row per tube: label and bar in its colour, and the stub that opens the cable into it
        const col = TIA[t % 12], y = c.g.y0 + t * c.g.ch;
        s += `<g class="rk-tubo" data-rk-tubo="${c.cable.id}:${t + 1}"><title>Tubo ${t + 1} · ${TIA_NOM[t % 12]}</title><path d="M-6,${y + c.g.ch / 2} H0" stroke="${col}" stroke-width="3" stroke-linecap="round"/>
          <rect x="0" y="${y}" width="4" height="${c.g.ch - 1}" fill="${col}" stroke="#05070b" stroke-width=".4"/>
          <text x="8" y="${y + c.g.ch / 2 + 2.6}" font-size="7.5" font-weight="700" fill="${col}" stroke="#05070b" stroke-width=".25" paint-order="stroke">T${t + 1} ${TIA_NOM[t % 12].slice(0, 5)}</text></g>`;
      }
      return s + c.cable.fibras.map((f) => { const p = centroHilo({ ...c, x: 0, y: 0 }, f.numero), clave = `${c.cable.id}:${f.numero}`, uso = usados.has(clave), t = tuboDe(f.numero), col = t.hilo_hex;
        return `<g data-rk-hilo="${clave}"><title>Tubo ${t.tubo_color} / Hilo ${t.hilo_color} (hilo ${f.numero} de ${esc(c.cable.nombre)}) · ${uso ? "empalmado" : "sin empalme"}</title><circle cx="${p.x}" cy="${p.y}" r="${r}" fill="${col}" stroke="${uso ? "#60a5fa" : "#0b0f18"}" stroke-width="${uso ? 1.6 : 0.8}"/>
          ${k >= K_NUMEROS && r * k >= 5 ? `<text x="${p.x}" y="${p.y + r * 0.36}" text-anchor="middle" font-size="${Math.min(8, r * 1.1)}" font-weight="700" fill="${["#ffffff", "#f7d117"].includes(col) ? "#111" : "#fff"}" pointer-events="none">${f.numero}</text>` : ""}</g>`; }).join("") + `</g>`;
    }).join("");
  }

  const caja_de = (r, e) => { const y0 = yDeU(r, e.rack_u, e.alto_u); return { y0, y1: y0 + e.alto_u * UH }; };

  /** The ends a link row joins in this rack, as [{id, a, b, color, parte}], with their positions in the scene. Front: only the patch cords OLT↔ODF. Back: only the splices ODF↔fibre. */
  function segmentos(r, cajas, cara = rk.cara) {
    const porCable = new Map(cajas.map((c) => [c.cable.id, { ...c }])), enRack = (tipo, id) => r.equipos.find((e) => e.tipo === tipo && e.id === id);
    const salida = [];
    (rk.datos ? rk.datos.enlaces : []).forEach((x) => {
      const eo = x.olt_id ? enRack("olt", x.olt_id) : null, ed = x.odf_id ? enRack("odf", x.odf_id) : null;
      if (cara === "frente") {
        if (eo && ed) salida.push({ id: x.id, a: centroPuerto(r, eo, x.olt_puerto), b: centroPuerto(r, ed, x.odf_puerto), ea: caja_de(r, eo), eb: caja_de(r, ed), color: colorCable(x.tipo_cable_id, "#94a3b8"), parte: "patch" });
        return;
      }
      const caja = x.hilo_id ? porCable.get(x.cable_id) : null, ph = caja ? centroHilo(caja, x.hilo_numero) : null;
      const i = caja ? caja.cable.fibras.findIndex((f) => f.numero === x.hilo_numero) : -1, gy = i < 0 ? null : caja.y + caja.g.y0 + Math.floor(i / caja.g.columnas) * caja.g.ch + 0.8 + (i % caja.g.columnas % 3) * 1.3;   // the lane over its row: the cord comes down to its fibre from there, never across the other fibres
      if (ed && ph) salida.push({ id: x.id, a: centroPuertoTras(r, ed, x.odf_puerto), b: ph, gy, ea: caja_de(r, ed), color: tuboDe(x.hilo_numero).hilo_hex, parte: "empalme" });
    });
    return salida;
  }

  /** A polyline with its corners rounded (a short radius): the cords look like cables laid in a manager, not like loose loops. */
  function redondeada(pts, radio = 9) {
    let d = `M${pts[0].x},${pts[0].y}`;
    for (let i = 1; i < pts.length - 1; i++) {
      const p = pts[i - 1], c = pts[i], n = pts[i + 1], l1 = Math.hypot(c.x - p.x, c.y - p.y), l2 = Math.hypot(n.x - c.x, n.y - c.y), q = Math.min(radio, l1 / 2, l2 / 2);
      if (q < 0.5) { d += ` L${c.x},${c.y}`; continue; }
      d += ` L${c.x + ((p.x - c.x) / l1) * q},${c.y + ((p.y - c.y) / l1) * q} Q${c.x},${c.y} ${c.x + ((n.x - c.x) / l2) * q},${c.y + ((n.y - c.y) / l2) * q}`;
    }
    return d + ` L${pts[pts.length - 1].x},${pts[pts.length - 1].y}`;
  }

  /** The route of a cord: out of the port to the edge of its equipment (up for the top half, down for the rest), along that edge to its own lane of the duct, down the lane, and into the other port or the fibre. */
  function ruta(sg, atras = false) {
    const carril = sg.id % 7, lx = atras ? ANCHO_RACK - (X_DUCTO + 10 + carril * 5) : X_DUCTO + 10 + carril * 5, margen = (id) => 3 + (id % 3) * 3;
    const salida = (p, caja, id) => { const sube = p.y < (caja.y0 + caja.y1) / 2, y = sube ? caja.y0 + margen(id) : caja.y1 - margen(id); return { y, sube }; };
    const a = sg.a, sa = salida(a, sg.ea, sg.id), pts = [a, { x: a.x, y: sa.y }, { x: lx, y: sa.y }];
    if (sg.eb) {
      const sb = salida(sg.b, sg.eb, sg.id + 1);
      pts.push({ x: lx, y: sb.y }, { x: sg.b.x, y: sb.y }, sg.b);
    } else if (sg.gy != null) pts.push({ x: lx, y: sg.gy }, { x: sg.b.x, y: sg.gy }, sg.b);
    else pts.push({ x: lx, y: sg.b.y }, sg.b);
    return redondeada(pts);
  }

  function dibujarLineas(r, cajas, forzar = false, cara = rk.cara) {
    if (rk.vista.k < K_BLOQUE && !forzar) return "";                                                          // far away the cables would only be noise
    return `<g id="rk-lineas${cara === "trasera" ? "-tras" : ""}">` + segmentos(r, cajas, cara).map((sg) => {
      const sel = rk.sel && rk.sel.tipo === "conexion" && rk.sel.id === sg.id, d = ruta(sg, cara === "trasera");
      return `<g class="rk-linea${sel ? " sel" : ""}" data-rk-conexion="${sg.id}"><path d="${d}" fill="none" stroke="#05070b" stroke-width="${sel ? 7 : 5.4}" stroke-opacity=".5" stroke-linecap="round"/>
        <path class="rk-hilo" d="${d}" fill="none" stroke="${sg.color}" stroke-width="${sel ? 4.2 : 2.8}" stroke-linecap="round"/><path d="${d}" fill="none" stroke="transparent" stroke-width="14" pointer-events="stroke"/>
        ${[sg.a, sg.b].map((p) => `<circle cx="${p.x}" cy="${p.y}" r="3.4" fill="${sg.color}" stroke="#05070b" stroke-width="1"/>`).join("")}</g>`;
    }).join("") + `</g>`;
  }

  // ------------------------------------------------------------------ vista 3D: el rack como una caja de verdad (paredes, fondo, piso) y cada equipo como un bloque con fondo; se gira con el mouse
  const v3 = { on: false, ay: -32, ax: 9, z: 1, base: 0 }, PROF = 440, PROF_EQ = 330;
  const cara = (x, y, w, h, tr, css, html = "") => `<div class="rk3-cara" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px;transform:${tr};${css}">${html}</div>`;
  const svg3 = (w, h, dentro, y0 = 0) => `<svg width="${w}" height="${h}" viewBox="0 ${y0} ${w} ${h}" xmlns="http://www.w3.org/2000/svg">${dentro}</svg>`;

  /** The rails, the numbers of the U and the cable duct seen from the front (the plane z = 0 of the 3D scene). */
  function frente3d(r, W, H, n3) {
    const alto = n3 * UH, xEq = REGLA + RIEL, y3 = MARGEN + (r.unidades - n3) * UH;
    let s = `<rect x="${REGLA - 6}" y="${y3 - 8}" width="${RIEL + 6}" height="${alto + 16}" rx="4" fill="url(#rk-metal)" stroke="#0e121a" stroke-width="2"/>
      <rect x="${xEq + ANCHO_EQ}" y="${y3 - 8}" width="${RIEL + 6}" height="${alto + 16}" rx="4" fill="url(#rk-metal)" stroke="#0e121a" stroke-width="2"/>
      <rect x="${X_DUCTO}" y="${y3 - 8}" width="${DUCTO - 4}" height="${alto + 16}" rx="5" fill="#0f131b" fill-opacity=".72" stroke="#2a3242" stroke-width="1.5"/>
      <text x="${ANCHO_RACK / 2}" y="${y3 - 22}" text-anchor="middle" font-size="15" font-weight="700" fill="#cbd5e1">${esc(r.nombre)} · ${r.unidades} U (se ve hasta la U${n3})</text>`;
    for (let u = 1; u <= n3; u++) {
      const y = yDeU(r, u, 1);
      s += `<text x="${REGLA - 12}" y="${y + UH / 2 + 4}" text-anchor="end" font-size="11" fill="#64748b">${u}</text>
        <rect x="${REGLA + 3}" y="${y + UH / 2 - 3}" width="10" height="6" rx="2" fill="#0d111a"/><rect x="${xEq + ANCHO_EQ + 3}" y="${y + UH / 2 - 3}" width="10" height="6" rx="2" fill="#0d111a"/>`;
      if (u % 2 === 0) s += `<path d="M${X_DUCTO - 1},${y + 8} h7 v12 h-7" fill="none" stroke="#3a4558" stroke-width="2.2" stroke-linecap="round"/><path d="M${X_DUCTO + DUCTO - 3},${y + 8} h-7 v12 h7" fill="none" stroke="#3a4558" stroke-width="2.2" stroke-linecap="round"/>`;
    }
    return s;
  }

  function escena3d() {
    const cont = $("rk-3d-escena"), r = rackActual(), lienzo = $("rk-lienzo");
    if (!cont) return;
    if (!r) { cont.innerHTML = ""; return; }
    const W = ANCHO_RACK, H = MARGEN * 2 + r.unidades * UH, xEq = REGLA + RIEL, alza = Math.max(8, ...r.equipos.map((e) => e.rack_u + e.alto_u - 1), 6) + 3, n3 = Math.min(r.unidades, alza);   // (the cabinet is shown up to a little above the highest equipment)
    const alto = n3 * UH, y3 = MARGEN + (r.unidades - n3) * UH, cx0 = REGLA - 16, cw = X_DUCTO + DUCTO - REGLA + 24, cy0 = y3 - 16, ch = alto + 32, cajas = tarjetasDeCables(r);
    const op = (e) => ({ etiqueta: e.nombre.length > 16 ? e.nombre.slice(0, 15) + "…" : e.nombre, bloque: false, numeros: true, usados: conexiones(e, "frente"), estados: estadosPuertos(e, "frente"), colores: coloresPuertos(e, "frente") });
    const opTras = (e) => ({ etiqueta: e.nombre.length > 16 ? e.nombre.slice(0, 15) + "…" : e.nombre, bloque: false, numeros: true, usados: conexiones(e, "trasera"),
      hilos: new Map((rk.datos ? rk.datos.enlaces : []).filter((q) => e.tipo === "odf" && q.odf_id === e.id && q.hilo_id).map((q) => [q.odf_puerto, tuboDe(q.hilo_numero).hilo_hex])) });
    const mitad = PROF / 2, vis = alto;
    const yc = y3 + alto / 2, cw0 = lienzo.clientWidth || 900, ch0 = lienzo.clientHeight || 600;
    const s = Math.min((ch0 - 30) / (vis + 150), (cw0 - 30) / (W + PROF * 0.55)) * v3.z;
    let h = "";
    h += cara(cx0 - 260, cy0 + ch - PROF / 2 - 140, cw + 520, PROF + 280, `translateZ(-${mitad}px) rotateX(90deg)`, "background:radial-gradient(ellipse at 50% 50%,#1e2638 0%,#0c1019 70%,transparent 100%);");        // the floor
    h += cara(cx0, cy0, cw, ch, `translateZ(-${PROF}px)`, "background:linear-gradient(180deg,rgba(15,19,28,.96),rgba(8,10,16,.96));");                                                                              // the back
    h += cara(cx0 - mitad, cy0, PROF, ch, `translateZ(-${mitad}px) rotateY(90deg)`, "background:linear-gradient(90deg,rgba(16,21,31,.5),rgba(52,64,88,.5));");                                                     // the sides
    h += cara(cx0 + cw - mitad, cy0, PROF, ch, `translateZ(-${mitad}px) rotateY(90deg)`, "background:linear-gradient(90deg,rgba(52,64,88,.5),rgba(16,21,31,.5));");
    h += cara(cx0, cy0 - mitad, cw, PROF, `translateZ(-${mitad}px) rotateX(90deg)`, "background:linear-gradient(180deg,rgba(43,52,70,.75),rgba(23,28,39,.75));");                                                    // the top
    h += cara(cx0, cy0 + ch - mitad, cw, PROF, `translateZ(-${mitad}px) rotateX(90deg)`, "background:rgba(10,13,19,.9);");                                                                               // the bottom
    r.equipos.forEach((e) => {                                                                                                                                                               // each equipment: a block with depth
      const y = yDeU(r, e.rack_u, e.alto_u) + 1, a = e.alto_u * UH - 2, d = PROF_EQ, m = d / 2, claro = e.tipo === "odf";
      const lado = claro ? "linear-gradient(90deg,#aab3c2,#d9dfe8)" : "linear-gradient(90deg,#171b23,#2b323f)", tapa = claro ? "#cfd6e1" : "#2a313e";
      h += cara(xEq, y, ANCHO_EQ, a, `translateZ(-${d}px)`, "background:#0b0e14;");
      h += cara(xEq - m, y, d, a, `translateZ(-${m}px) rotateY(90deg)`, `background:${lado};`);
      h += cara(xEq + ANCHO_EQ - m, y, d, a, `translateZ(-${m}px) rotateY(90deg)`, `background:${lado};`);
      h += cara(xEq, y - m, ANCHO_EQ, d, `translateZ(-${m}px) rotateX(90deg)`, `background:${tapa};`);
      h += cara(xEq, y + a - m, ANCHO_EQ, d, `translateZ(-${m}px) rotateX(90deg)`, "background:#0a0d13;");
      h += cara(xEq, y, ANCHO_EQ, a, "translateZ(0)", "", svg3(ANCHO_EQ, a, placa(e, ANCHO_EQ, a, op(e))));
      h += cara(xEq, y, ANCHO_EQ, a, `translateZ(-${d + 0.5}px) rotateY(180deg)`, "", svg3(ANCHO_EQ, a, placaTras(e, ANCHO_EQ, a, opTras(e))));                                  // the rear plate, readable from behind
    });
    const hv = alto + 70, yv = y3 - 35;                                                                                                                                                     // (only the part that is shown: a huge plane does not get drawn)
    h += cara(0, yv, W, hv, "translateZ(-1px)", "", svg3(W, hv, frente3d(r, W, H, n3), yv));
    h += cara(0, yv, W, hv, "translateZ(14px)", "pointer-events:none;", svg3(W, hv, dibujarLineas(r, cajas, true, "frente"), yv));                                                                           // the patch cords, in front of everything
    h += cara(0, yv, W, hv, `translateZ(-${PROF + 14}px) rotateY(180deg)`, "pointer-events:none;", svg3(W, hv, dibujarCables(cajas) + dibujarLineas(r, cajas, true, "trasera"), yv));                        // behind: the cable of the mufa and its splices (seen from behind)
    cont.style.cssText = `width:${W}px;height:${H}px;left:${cw0 / 2 - W / 2}px;top:${ch0 / 2 - yc}px;transform-origin:${W / 2}px ${yc}px;`;
    cont.dataset.escala = String(s);
    cont.innerHTML = h;
    girar3d();
  }

  function girar3d() {
    const cont = $("rk-3d-escena");
    if (!cont) return;
    const s = Number(cont.dataset.escala || 1);
    cont.style.transform = `scale(${s}) rotateX(${v3.ax}deg) rotateY(${v3.ay + v3.base}deg) translateZ(${PROF / 2}px)`;
  }

  function pintarMundo(cara, r, cajas) {
    const lienzo = $("rk-lienzo");
    if (cara === "frente") lienzo.querySelector("#rk-mundo").innerHTML = r ? dibujarRack(r) + dibujarLineas(r, cajas, false, "frente") : "";
    else lienzo.querySelector("#rk-mundo-tras").innerHTML = r ? dibujarRackTras(r) + dibujarCables(cajas) + dibujarLineas(r, cajas, false, "trasera") : "";
  }

  function pintar() {
    const lienzo = $("rk-lienzo");
    if (!lienzo) return;
    const r = rackActual(), cajas = tarjetasDeCables(r);
    pintarMundo(rk.cara, r, cajas);
    if (rk.otra) pintarMundo(rk.otra, r, cajas);
    else lienzo.querySelector(rk.cara === "frente" ? "#rk-mundo-tras" : "#rk-mundo").innerHTML = "";               // only the face that is shown is drawn (while it turns, both)
    const activa = (c) => rk.cara === c || rk.otra === c;
    $("rk-svg").classList.toggle("rk-inactiva", !activa("frente")); $("rk-svg-tras").classList.toggle("rk-inactiva", !activa("trasera"));
    marcarHover();
    if (v3.on) escena3d();
    $("rk-vacio").hidden = !!r;
    $("rk-zoom").textContent = `${Math.round(rk.vista.k * 100)} %`;
    aplicarVista();
    pintarLado();
    pintarPanel();
    document.querySelectorAll("#nd-nivel-rack [data-nd-edita]").forEach((b) => { b.hidden = !puedeEditar(); });
    botonesCara();
  }

  function botonesCara() {
    $("rk-cara-frente").setAttribute("aria-pressed", String(rk.cara === "frente")); $("rk-cara-trasera").setAttribute("aria-pressed", String(rk.cara === "trasera"));
    $("rk-empalmar").hidden = !(puedeEditar() && rk.cara === "trasera");
    $("rk-empalmar").disabled = rk.animando;
    $("rk-varios").textContent = rk.cara === "trasera" ? "Empalmar varios…" : "Conectar varios…";
  }

  function aplicarVista() {
    const v = rk.vista, t = `translate(${v.x},${v.y}) scale(${v.k})`;
    $("rk-mundo").setAttribute("transform", t); $("rk-mundo-tras").setAttribute("transform", t);
    $("rk-zoom").textContent = `${Math.round(v.k * 100)} %`;
  }

  // ------------------------------------------------------------------ zoom y movimiento de la vista
  let nivel = null;
  const nivelDe = (k) => (k < K_BLOQUE ? 0 : k < K_NUMEROS ? 1 : 2);
  function zoom(factor, cx, cy) {
    const v = rk.vista, caja = $("rk-lienzo").getBoundingClientRect(), px = cx ?? caja.width / 2, py = cy ?? caja.height / 2;
    const k = Math.max(K_MIN, Math.min(K_MAX, v.k * factor));
    v.x = px - ((px - v.x) / v.k) * k; v.y = py - ((py - v.y) / v.k) * k; v.k = k;
    if (nivelDe(k) !== nivel) { nivel = nivelDe(k); pintar(); } else aplicarVista();                  // the equipment is drawn again only when the level of detail changes
  }

  function ajustar() {
    const r = rackActual(), caja = $("rk-lienzo").getBoundingClientRect();
    if (!r || !caja.width) return;
    const calcular = (items) => {
      const ocupadas = items.map((e) => e.rack_u + e.alto_u - 1), arriba = Math.min(r.unidades, Math.max(8, ...ocupadas, 6) + 3);
      return { arriba, k: Math.max(K_MIN, Math.min(1.2, (caja.height - 20) / (arriba * UH + MARGEN * 2), (caja.width - 20) / anchoEscena())) };
    };
    const { arriba, k } = calcular(r.equipos);
    rk.vista = { k, x: (caja.width - anchoEscena() * k) / 2, y: 10 - (r.unidades - arriba) * UH * k };
    nivel = nivelDe(k);
    pintar();
  }

  /** Comes close to an equipment: its faceplate fills the width of the scene (the level of numbered ports). */
  function enfocar(tipo, id) {
    const e = equipoDe(tipo, id), r = rackActual(), caja = $("rk-lienzo").getBoundingClientRect();
    if (!e || !r || e.rack_id !== r.id) return;
    const g = (tras() ? rejillaTras : rejilla)(e, ANCHO_EQ, e.alto_u * UH - 2), celda = Math.min(g.cw, g.ch), y = yDeU(r, e.rack_u, e.alto_u);
    const k = Math.min(K_MAX, Math.max((caja.width - 60) / ANCHO_EQ, 26 / celda));                      // a dense panel comes closer than its width so that its ports are big enough to read; the view is centred on its ports
    const xPuertos = (tras() ? xEquipoTras() : REGLA + RIEL) + g.x0 + (g.cw * g.columnas) / 2;
    rk.vista = { k, x: caja.width / 2 - xPuertos * k, y: caja.height / 2 - (y + (e.alto_u * UH) / 2) * k };
    nivel = nivelDe(k);
    pintar();
  }

  // ------------------------------------------------------------------ arrastrar: del catálogo al rack, dentro del rack y fuera para sacarlo
  /** The scene point under a screen point. */
  function aEscena(clientX, clientY) {
    const caja = $("rk-lienzo").getBoundingClientRect(), v = rk.vista;
    return { x: (clientX - caja.left - v.x) / v.k, y: (clientY - caja.top - v.y) / v.k };
  }

  /** The U (lowest unit) a piece of `alto` U would take if dropped where the pointer is, and whether it fits and is free. */
  function destino(r, alto, excepto, clientX, clientY) {
    const p = aEscena(clientX, clientY), fila = Math.floor((p.y - MARGEN) / UH);
    const dentro = p.x >= REGLA - 6 && p.x <= ANCHO_RACK && p.y >= MARGEN - 20 && p.y <= MARGEN + r.unidades * UH + 20;
    const filaTope = Math.max(0, Math.min(r.unidades - alto, fila)), u = r.unidades - (filaTope + alto - 1);
    const choca = r.equipos.find((e) => !(excepto && e.tipo === excepto.tipo && e.id === excepto.id) && u <= e.rack_u + e.alto_u - 1 && e.rack_u <= u + alto - 1);
    return { u, dentro, libre: dentro && !choca, choca: choca ? choca.nombre : null };
  }

  function mostrarHueco(r, d, alto) {
    const h = $("rk-hueco");
    if (!h) return;
    if (!d || !d.dentro) { h.setAttribute("height", 0); h.setAttribute("stroke", "none"); h.setAttribute("fill", "none"); return; }
    h.setAttribute("y", yDeU(r, d.u, alto)); h.setAttribute("height", alto * UH);
    h.setAttribute("fill", d.libre ? "rgba(34,197,94,.22)" : "rgba(239,68,68,.25)"); h.setAttribute("stroke", d.libre ? "#22c55e" : "#ef4444"); h.setAttribute("stroke-width", 2);
  }

  /** Starts a drag: `info` = {tipo, alto, nombre, modelo_id?, equipo_id?}. The same code serves a model of the catalogue, an equipment «sin colocar» and one of the rack. */
  function iniciarArrastre(info, ev) {
    if (!puedeEditar() || ev.button > 0 || rk.animando) return;
    if (tras()) { estado("Vuelva a la vista frontal para colocar o mover equipos"); return; }
    const r = rackActual();
    if (!r) return;
    const fantasma = document.createElement("div");
    fantasma.className = "rk-fantasma"; fantasma.textContent = info.nombre; fantasma.hidden = true;
    document.body.appendChild(fantasma);
    rk.arrastre = { info, r, x0: ev.clientX, y0: ev.clientY, activo: false, fantasma, d: null };
    ev.preventDefault();
    document.addEventListener("pointermove", moverArrastre);
    document.addEventListener("pointerup", soltarArrastre, { once: true });
    document.addEventListener("pointercancel", cancelarArrastre, { once: true });
  }

  function moverArrastre(ev) {
    const a = rk.arrastre;
    if (!a) return;
    if (!a.activo && Math.hypot(ev.clientX - a.x0, ev.clientY - a.y0) < 5) return;
    a.activo = true;
    a.fantasma.hidden = false; a.fantasma.style.left = `${ev.clientX + 12}px`; a.fantasma.style.top = `${ev.clientY + 8}px`;
    const sobreLado = !!document.elementFromPoint(ev.clientX, ev.clientY)?.closest("#rk-lado");
    a.fuera = sobreLado && !!a.info.equipo_en_rack;
    a.d = destino(a.r, a.info.alto, a.info.equipo_en_rack ? { tipo: a.info.tipo, id: a.info.equipo_id } : null, ev.clientX, ev.clientY);
    mostrarHueco(a.r, a.d, a.info.alto);
    $("rk-lado").classList.toggle("rk-suelta", a.fuera);
    a.fantasma.classList.toggle("mal", !a.fuera && !(a.d && a.d.libre));
    estado(a.fuera ? "Suelte aquí para sacarlo del rack" : a.d && a.d.dentro && !a.d.libre ? (a.d.choca ? `La U${a.d.u} ya la ocupa «${a.d.choca}»` : "No cabe ahí") : "");
  }

  function cancelarArrastre() { limpiarArrastre(); }
  function limpiarArrastre() {
    const a = rk.arrastre;
    document.removeEventListener("pointermove", moverArrastre);
    document.removeEventListener("pointerup", soltarArrastre);
    if (a) a.fantasma.remove();
    rk.arrastre = null;
    $("rk-lado").classList.remove("rk-suelta");
    const r = rackActual(); if (r) mostrarHueco(r, null, 1);
  }

  async function soltarArrastre(ev) {
    const a = rk.arrastre;
    limpiarArrastre();
    if (!a || !a.activo) {                                                                           // a click, not a drag: it is chosen
      if (a && a.info.conexion_id) elegirConexion(a.info.conexion_id);
      else if (a && a.info.equipo_en_rack) elegir(a.info.tipo, a.info.equipo_id);
      return;
    }
    if (a.fuera) { await quitar(a.info.tipo, a.info.equipo_id); return; }
    const d = destino(a.r, a.info.alto, a.info.equipo_en_rack ? { tipo: a.info.tipo, id: a.info.equipo_id } : null, ev.clientX, ev.clientY);
    if (!d.dentro) return;
    if (!d.libre) { estado(d.choca ? `La U${d.u} ya la ocupa «${d.choca}»` : "No cabe ahí", "error"); return; }
    await colocar(a.r.id, d.u, a.info);
  }

  async function colocar(rackId, u, info) {
    const r = await llamar("colocar_equipo", { nodo_id: rk.nodoId, rack_id: rackId, u, tipo: info.tipo, ...(info.equipo_id ? { equipo_id: info.equipo_id } : { modelo_id: info.modelo_id }) });
    if (!r) return null;
    aplicar(r, true);
    return r;
  }

  async function quitar(tipo, id) {
    const r = await llamar("quitar_equipo", { nodo_id: rk.nodoId, tipo, equipo_id: id });
    if (r) aplicar(r, true);
  }

  // ------------------------------------------------------------------ conectar: arrastrar de un puerto (o un hilo) a otro
  const BASE = { clave: (k) => (rk.datos ? rk.datos.tipos_cable.find((c) => c.clave === k) : null) };
  /** The cable the next connection uses: the chosen one, or by default multihilo when a fibre is involved and SC/APC otherwise. */
  function cableParaConectar(conHilo) {
    if (rk.cable) return rk.cable;
    const c = BASE.clave(conHilo ? "multihilo" : "sc_apc");
    return c ? c.id : null;
  }

  /** The end an element of the scene is: {tipo: "olt"|"odf", id, numero} or {tipo: "hilos", cable_id, numero}, with the element and its centre in the scene. */
  function extremoDe(el) {
    if (!el || !el.closest) return null;
    const h = el.closest("[data-rk-hilo]");
    if (h) { const [c, n] = h.dataset.rkHilo.split(":").map(Number); return { tipo: "hilos", cable_id: c, numero: n, el: h }; }
    const p = el.closest("[data-rk-puerto]"), eq = p && p.closest("[data-rk-equipo]");
    if (!p || !eq) return null;
    const [tipo, id] = eq.dataset.rkEquipo.split(":");
    return { tipo, id: Number(id), numero: Number(p.dataset.rkPuerto), el: p };
  }
  const lado = (x, que = "puertos") => (x.tipo === "hilos" ? { tipo: "hilos", cable_id: x.cable_id, hilos: que === "uno" ? String(x.numero) : x.numero } : { tipo: x.tipo, id: x.id, puertos: String(x.numero) });
  const enlaceDe = (x) => (rk.datos ? rk.datos.enlaces.find((e) => (x.tipo === "hilos" ? e.cable_id === x.cable_id && e.hilo_numero === x.numero : x.tipo === "olt" ? e.olt_id === x.id && e.olt_puerto === x.numero : e.odf_id === x.id && e.odf_puerto === x.numero)) || null : null);
  /** The row that takes the face of the current view of that end: an ODF port counts as busy on the front only with a patch cord and on the back only with a splice. */
  const enlaceDeCara = (x) => {
    const e = enlaceDe(x);
    if (!e || x.tipo !== "odf") return e;
    return (tras() ? e.hilo_id : e.olt_id) ? e : null;
  };
  const centroEn = (el) => { const b = el.getBoundingClientRect(); return aEscena(b.left + b.width / 2, b.top + b.height / 2); };

  function iniciarConexion(origen, ev) {
    ev.preventDefault();
    rk.cx = { origen, activo: false, x0: ev.clientX, y0: ev.clientY, desde: centroEn(origen.el), diana: null };
    document.addEventListener("pointermove", moverConexion);
    document.addEventListener("pointerup", soltarConexion, { once: true });
    document.addEventListener("pointercancel", limpiarConexion, { once: true });
  }

  function quitarDiana() { document.querySelectorAll(".rk-diana").forEach((n) => n.classList.remove("rk-diana", "ok", "mal")); }

  function moverConexion(ev) {
    const c = rk.cx;
    if (!c) return;
    if (!c.activo && Math.hypot(ev.clientX - c.x0, ev.clientY - c.y0) < 5) return;
    c.activo = true;
    let previa = $("rk-previa");
    const mundo = $(tras() ? "rk-mundo-tras" : "rk-mundo");
    if (!previa) { previa = document.createElementNS("http://www.w3.org/2000/svg", "path"); previa.id = "rk-previa"; previa.setAttribute("fill", "none"); previa.setAttribute("stroke-width", 3); previa.setAttribute("stroke-dasharray", "7 5"); previa.setAttribute("pointer-events", "none"); mundo.appendChild(previa); }
    const p = aEscena(ev.clientX, ev.clientY), fin = extremoDe(document.elementFromPoint(ev.clientX, ev.clientY));
    quitarDiana();
    let bien = false, texto = "";
    if (fin && fin.el !== c.origen.el) {
      const tipos = [fin.tipo, c.origen.tipo].sort().join("+"), valido = tras() ? tipos === "hilos+odf" : tipos === "odf+olt", previo = enlaceDeCara(fin);
      bien = valido && !previo;
      texto = !valido ? (tras() ? "Atrás solo se empalma un hilo del cable con la parte trasera de un puerto del ODF" : "Adelante solo van los patch cords entre la OLT y el ODF") : previo ? (tras() ? "Ese extremo ya tiene un empalme" : "Ese puerto ya tiene un patch cord") : "";
      fin.el.classList.add("rk-diana", bien ? "ok" : "mal");
    }
    c.destino = bien ? fin : null;
    const col = colorCable(cableParaConectar(c.origen.tipo === "hilos" || (fin && fin.tipo === "hilos")), "#94a3b8");
    previa.setAttribute("stroke", col);
    previa.setAttribute("d", `M${c.desde.x},${c.desde.y} L${p.x},${p.y}`);
    estado(texto, texto ? "error" : "");
  }

  function limpiarConexion() {
    document.removeEventListener("pointermove", moverConexion);
    document.removeEventListener("pointerup", soltarConexion);
    const previa = $("rk-previa"); if (previa) previa.remove();
    quitarDiana();
    rk.cx = null;
  }

  async function soltarConexion() {
    const c = rk.cx;
    limpiarConexion();
    if (!c || !c.activo) return;
    if (c.destino && !rk.animando) await conectarExtremos(c.origen, c.destino);
  }

  async function conectarExtremos(a, b) {
    const conHilo = a.tipo === "hilos" || b.tipo === "hilos", r = await llamar("conectar_rango", { nodo_id: rk.nodoId, a: lado(a), b: lado(b), tipo_cable_id: cableParaConectar(conHilo) });
    if (!r) return null;
    const nuevo = enlaceNuevo(r.enlaces, a, b);
    aplicar(r, true);
    if (nuevo) elegirConexion(nuevo.id);
    return r;
  }
  const enlaceNuevo = (lista, a, b) => lista.find((e) => [a, b].every((x) => (x.tipo === "hilos" ? e.cable_id === x.cable_id && e.hilo_numero === x.numero : x.tipo === "olt" ? e.olt_id === x.id && e.olt_puerto === x.numero : e.odf_id === x.id && e.odf_puerto === x.numero))) || null;

  function elegirConexion(id) { rk.sel = id ? { tipo: "conexion", id } : null; pintar(); }

  /** Takes away the connection of the face that is shown: a link that has both a patch cord and a splice loses only the one of this face; the rest goes whole. */
  async function quitarConexion(id) {
    const e = rk.datos.enlaces.find((x) => x.id === id);
    if (!e) return;
    if (e.odf_id && e.olt_id && e.hilo_id) {
      const r = await llamar("quitar_cara", { nodo_id: rk.nodoId, odf_id: e.odf_id, puerto: e.odf_puerto, cara: tras() ? "trasera" : "frente" });
      if (r) { rk.sel = null; aplicar(r, true); }
      return;
    }
    const l = e.odf_id ? { tipo: "odf", id: e.odf_id, puertos: String(e.odf_puerto) } : e.olt_id ? { tipo: "olt", id: e.olt_id, puertos: String(e.olt_puerto) } : { tipo: "hilos", cable_id: e.cable_id, hilos: String(e.hilo_numero) };
    const r = await llamar("desconectar_rango", { nodo_id: rk.nodoId, lado: l });
    if (r) { rk.sel = null; aplicar(r, true); }
  }

  // The hover: the whole connection lights up (the line, and the ports / fibre it joins).
  function marcarHover() {
    document.querySelectorAll("#rk-lienzo .rk-linea").forEach((g) => g.classList.toggle("hover", rk.hoverCx != null && Number(g.dataset.rkConexion) === rk.hoverCx));
    document.querySelectorAll("#rk-lienzo .rk-extremo").forEach((g) => g.classList.remove("rk-extremo"));
    const e = rk.hoverCx != null && rk.datos ? rk.datos.enlaces.find((x) => x.id === rk.hoverCx) : null;
    if (!e) return;
    const q = [];
    if (e.olt_id) q.push(`[data-rk-equipo="olt:${e.olt_id}"] [data-rk-puerto="${e.olt_puerto}"]`);
    if (e.odf_id) q.push(`[data-rk-equipo="odf:${e.odf_id}"] [data-rk-puerto="${e.odf_puerto}"]`);
    if (e.hilo_id) q.push(`[data-rk-hilo="${e.cable_id}:${e.hilo_numero}"]`);
    q.forEach((s) => { const n = document.querySelector(`#rk-lienzo ${s}`); if (n) n.classList.add("rk-extremo"); });
  }
  /** The whole path of a connection, from the OLT to the mufa, whichever face is shown: «OLT RAMA PON 1 → ODF 1 (frente) → ODF 1 (trasera) → Tubo azul / Hilo azul → Mufa …», and what is missing. */
  function rutaCompleta(x) {
    if (!rk.datos) return null;
    const fila = enlaceDe(x), odf = x.tipo === "odf" ? equipoDe("odf", x.id) : fila && fila.odf_id ? equipoDe("odf", fila.odf_id) : null;
    if (!fila && x.tipo !== "odf") return null;
    const nombreOdf = fila && fila.odf_nombre || (odf && odf.nombre) || "ODF", puerto = fila && fila.odf_puerto || x.numero;
    const parte = (t, falta) => `<span${falta ? ' class="falta"' : ""}>${esc(t)}</span>`;
    const olt = fila && fila.olt_id ? parte(`${fila.olt_nombre || "OLT"} PON ${fila.olt_puerto}`) : parte("sin patch cord", true);
    const tubo = fila && fila.hilo_id ? (() => { const t = tuboDe(fila.hilo_numero); return [parte(`Tubo ${t.tubo_color} / Hilo ${t.hilo_color}`), parte(fila.destino_nombre ? (/^mufa/i.test(fila.destino_nombre) ? fila.destino_nombre : `Mufa ${fila.destino_nombre}`) : fila.cable_nombre)]; })() : [parte("sin empalme", true)];
    if (fila && !fila.odf_id) return [olt, ...tubo].join(" → ");
    return [olt, parte(`${nombreOdf} ${puerto} (frente)`), parte(`${nombreOdf} ${puerto} (trasera)`), ...tubo].join(" → ");
  }
  function mostrarRuta(x, ev) {
    const caja = $("rk-ruta"), lienzo = $("rk-lienzo");
    if (!caja) return;
    const texto = x && !rk.animando && !rk.cx ? rutaCompleta(x) : null;
    if (!texto) { caja.hidden = true; return; }
    caja.innerHTML = texto; caja.hidden = false;
    const b = lienzo.getBoundingClientRect();
    caja.style.left = `${Math.max(4, Math.min(ev.clientX - b.left + 14, b.width - caja.offsetWidth - 4))}px`; caja.style.top = `${Math.max(4, Math.min(ev.clientY - b.top + 16, b.height - caja.offsetHeight - 4))}px`;
  }
  /** What is under the pointer, through the lines: a port or fibre wins over the cords drawn on top of it (they run over the ports of their column), and the first line is kept as well. */
  function bajoPuntero(ev) {
    let extremo = null, linea = null;
    for (const el of document.elementsFromPoint(ev.clientX, ev.clientY)) {
      if (!extremo) { const x = extremoDe(el); if (x) extremo = x; }
      if (linea == null) { const l = el.closest && el.closest("[data-rk-conexion]"); if (l) linea = Number(l.dataset.rkConexion); }
    }
    return { extremo, linea };
  }
  /** A link row seen as one of its ends (for the tooltip of a line): its ODF port, or its OLT port, or its fibre. */
  const enlaceComoExtremo = (id) => {
    const e = rk.datos && rk.datos.enlaces.find((x) => x.id === id);
    return !e ? null : e.odf_id ? { tipo: "odf", id: e.odf_id, numero: e.odf_puerto } : e.olt_id ? { tipo: "olt", id: e.olt_id, numero: e.olt_puerto } : { tipo: "hilos", cable_id: e.cable_id, numero: e.hilo_numero };
  };
  function hoverDe(target) {
    const l = target && target.closest ? target.closest("[data-rk-conexion]") : null;
    if (l) return Number(l.dataset.rkConexion);
    const x = extremoDe(target), e = x ? enlaceDe(x) : null;
    return e ? e.id : null;
  }

  // ------------------------------------------------------------------ vista frontal / trasera: el rack gira 180° alrededor del eje vertical
  /** Eases the angle from `a` to `b` (ease-in-out) in `ms`, calling `paso(angle)` every frame; with 0 ms it jumps. */
  function animar(a, b, ms, paso) {
    return new Promise((fin) => {
      if (!ms) { paso(b); fin(); return; }
      const t0 = performance.now(), cuadro = (t) => {
        const u = Math.min(1, (t - t0) / ms), e = u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
        paso(a + (b - a) * e);
        if (u < 1) requestAnimationFrame(cuadro); else fin();
      };
      requestAnimationFrame(cuadro);
    });
  }

  /** Turns the rack to its «frente» or «trasera» face: the same scene, rotated 180° around the vertical axis in about 700 ms. Nothing can be dragged while it turns. */
  async function cambiarCara(cara) {
    if (rk.animando || !rk.datos || cara === rk.cara || (cara !== "frente" && cara !== "trasera")) return false;
    rk.animando = true;
    limpiarArrastre(); limpiarConexion(); mostrarRuta(null);
    const lienzo = $("rk-lienzo"), desde = rk.cara, a = cara === "trasera" ? 180 : 0, ids = { frente: "rk-svg", trasera: "rk-svg-tras" };
    lienzo.classList.add("rk-girando");
    rk.cara = cara;
    if (v3.on) {                                                                                         // the 3D box: the camera orbits half a turn (the back faces are part of the model)
      botonesCara();
      await animar(v3.base, a, rk.duracion, (g) => { v3.base = g; girar3d(); });
    } else {
      rk.otra = desde; pintar();                                                                         // both faces are drawn while it turns
      const f = $(ids.frente), t = $(ids.trasera);
      await animar(cara === "trasera" ? 0 : 180, a, rk.duracion, (g) => { f.style.transform = `rotateY(${g}deg)`; t.style.transform = `rotateY(${g + 180}deg)`; });
      f.style.transform = ""; t.style.transform = ""; rk.otra = null;
    }
    v3.base = a;
    rk.animando = false; lienzo.classList.remove("rk-girando");
    pintar();
    return true;
  }

  /** «Empalmar 1:1 automáticamente»: port N of the ODF with fibre N of the cable (TIA-598), from the ODF chosen or the first one of the rack and the cable that has as many fibres. */
  async function empalmarAuto() {
    const r = rackActual();
    if (!r || !puedeEditar() || rk.animando) return null;
    const odfs = r.equipos.filter((e) => e.tipo === "odf"), odf = (rk.sel && rk.sel.tipo === "odf" && odfs.find((e) => e.id === rk.sel.id)) || odfs[0], cables = rk.datos.cables;
    if (!odf) { estado("Ponga un ODF en el rack para empalmar", "error"); return null; }
    if (!cables.length) { estado("Este nodo todavía no tiene un cable hacia una mufa", "error"); return null; }
    const cable = cables.find((c) => c.fibras.length === odf.puertos) || cables.reduce((m, c) => (c.fibras.length > m.fibras.length ? c : m), cables[0]);
    const x = await llamar("empalmar_1a1", { nodo_id: rk.nodoId, odf_id: odf.id, cable_id: cable.id });
    if (!x) return null;
    aplicar(x, true);
    estado(`${x.resumen.empalmes} empalmes: puerto N ↔ hilo N de «${cable.nombre}»; edítelos uno por uno si hace falta`);
    return x;
  }

  // ------------------------------------------------------------------ lo elegido
  function elegir(tipo, id) {
    rk.sel = tipo ? { tipo, id } : null;
    pintar();
  }

  // ------------------------------------------------------------------ lado izquierdo: catálogo, sin colocar y cables
  function pintarLado() {
    const d = rk.datos;
    if (!d) return;
    const tarjeta = (m) => `<div class="rk-modelo" data-rk-modelo="${m.id}" data-rk-tipo="${m.tipo}" title="Arrástrelo al rack">${miniatura(m)}<b>${esc(m.nombre)}</b><small>${m.puertos} puertos · ${m.alto_u} U</small></div>`;
    $("rk-catalogo").innerHTML = ["odf", "olt"].map((t) => `<details open><summary>${t === "odf" ? "ODF" : "OLT"}</summary><div class="rk-modelos">${d.modelos.filter((m) => m.tipo === t).map(tarjeta).join("")}</div></details>`).join("");
    const sin = d.sin_colocar;
    $("rk-sin").hidden = !sin.length;
    $("rk-sin-n").textContent = sin.length;
    $("rk-sin-lista").innerHTML = sin.map((e) => `<div class="rk-sin-eq" data-rk-sin="${e.tipo}:${e.id}" title="Arrástrelo al rack"><b>${esc(e.nombre)}</b><small>${e.tipo.toUpperCase()} · ${e.puertos} puertos · ${e.ocupados} en uso</small></div>`).join("");
    $("rk-cables").innerHTML = `<div class="rk-cable rk-cable-auto${rk.cable == null ? " sel" : ""}" data-rk-cable="" title="Multihilo si va a un hilo; SC/APC en lo demás"><i style="background:linear-gradient(90deg,#2e9d4a,#f5a623)"></i><span><b>Automático</b><small>según lo que se conecta</small></span></div>` + d.tipos_cable.map((c) => `<div class="rk-cable${rk.cable === c.id ? " sel" : ""}" data-rk-cable="${c.id}" title="Elegir para conectar: ${esc(c.nombre)}"><i style="background:${esc(c.color)}"></i><span><b>${esc(c.nombre)}</b><small>${esc(c.conector_a)}${c.conector_b && c.conector_b !== c.conector_a ? ` ↔ ${esc(c.conector_b)}` : ""}${c.hilos > 1 ? ` · ${c.hilos} hilos` : ""}</small></span></div>`).join("") + `<p class="rk-leyenda"><i class="rk-punto ok"></i> parpadeo verde: la conexión llega de la OLT al hilo y funciona<br><i class="rk-punto mal"></i> parpadeo rojo: en falla o incompleta</p>`;
  }

  // ------------------------------------------------------------------ lado derecho: el equipo o el rack elegido
  function pintarPanel() {
    const caja = $("rk-prop"), r = rackActual();
    if (!rk.datos) { caja.innerHTML = ""; return; }
    const cx = rk.sel && rk.sel.tipo === "conexion" ? rk.datos.enlaces.find((x) => x.id === rk.sel.id) : null;
    if (cx) {
      const tc = (id) => { const c = rk.datos.tipos_cable.find((x) => x.id === id); return c ? c.nombre : "sin indicar"; };
      const lineas = [cx.olt_id ? ["OLT", `${cx.olt_nombre || ""} · puerto ${cx.olt_puerto}`] : null, cx.odf_id ? ["ODF", `${cx.odf_nombre || ""} · puerto ${cx.odf_puerto}`] : null,
                      cx.hilo_id ? ["Hilo", `${cx.cable_nombre} · hilo ${cx.hilo_numero}${cx.destino_nombre ? ` → ${cx.destino_nombre}` : ""}`] : null].filter(Boolean);
      caja.innerHTML = `<h3>Conexión</h3><dl>${lineas.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}
        ${cx.olt_id && cx.odf_id ? `<dt>Estado</dt><dd><span class="rk-estado-${estadoEnlace(cx)}">${cx.en_falla ? "En falla (marcada)" : estadoEnlace(cx) === "ok" ? "Funciona" : "Incompleta: no llega de la OLT al hilo"}</span></dd>
        <dt>Cable OLT↔ODF</dt><dd>${esc(tc(cx.tipo_cable_id))}</dd>` : ""}${cx.hilo_id ? `<dt>Cable al hilo</dt><dd>${esc(tc(cx.tipo_cable_hilo_id))}</dd>` : ""}</dl>
        ${puedeEditar() ? `<div class="rk-acciones"><button type="button" class="btn btn-chico" data-rk-accion="${cx.en_falla ? "funciona" : "falla"}">${cx.en_falla ? "Marcar que funciona" : "Marcar en falla"}</button><button type="button" class="btn btn-chico peligro" data-rk-accion="quitar-conexion">${cx.olt_id && cx.odf_id && cx.hilo_id ? (tras() ? "Quitar el empalme" : "Quitar el patch cord") : "Quitar conexión"}</button></div>` : ""}`;
      return;
    }
    const e = rk.sel ? equipoDe(rk.sel.tipo, rk.sel.id) : null;
    if (e) {
      const usados = [...conexiones(e).entries()].sort((a, b) => a[0] - b[0]);
      caja.innerHTML = `<h3>${esc(e.nombre)}</h3><p class="nota">${e.tipo.toUpperCase()} · ${esc(e.modelo || "sin modelo")}</p>
        <dl><dt>Lugar</dt><dd>${e.rack_id ? `${esc((rk.datos.racks.find((x) => x.id === e.rack_id) || {}).nombre || "")} · U${e.rack_u}${e.alto_u > 1 ? `-U${e.rack_u + e.alto_u - 1}` : ""}` : "Sin colocar"}</dd>
          <dt>Puertos</dt><dd>${e.puertos} · ${e.ocupados} en uso · ${e.libres} libres</dd>
          <dt>Disposición</dt><dd>${rejillaDe(e).columnas} columnas × ${rejillaDe(e).filas} filas· ${e.alto_u} U</dd></dl>
        ${puedeEditar() ? `<div class="rk-acciones"><button type="button" class="btn btn-chico" data-rk-accion="renombrar" title="También: doble clic en la etiqueta del equipo">Renombrar</button><button type="button" class="btn btn-chico" data-rk-accion="editar">Tamaño y puertos…</button>
          <button type="button" class="btn btn-chico" data-rk-accion="mas-alto" title="Una U más alto: los puertos se separan">＋ U</button><button type="button" class="btn btn-chico" data-rk-accion="menos-alto" title="Una U menos">− U</button>${e.rack_id ? '<button type="button" class="btn btn-chico" data-rk-accion="quitar">Sacar del rack</button>' : ""}
          <button type="button" class="btn btn-chico peligro" data-rk-accion="eliminar">Eliminar equipo</button></div>` : ""}
        <h4>Conexiones</h4>${usados.length ? `<ul class="rk-conex">${usados.map(([n, t]) => `<li><b>${n}</b> ${esc(t)}</li>`).join("")}</ul>` : '<p class="nota">Sin conexiones todavía.</p>'}`;
      return;
    }
    caja.innerHTML = r ? `<h3>${esc(r.nombre)}</h3><p class="nota">${r.unidades} U · ${r.equipos.length} equipos · ${r.libres_u} U libres</p>
      ${puedeEditar() ? `<div class="rk-acciones"><button type="button" class="btn btn-chico" data-rk-accion="rack-editar">Nombre y U…</button><button type="button" class="btn btn-chico" data-rk-accion="rack-mas" title="Agrega 6 U al rack">＋ 6 U</button><button type="button" class="btn btn-chico" data-rk-accion="rack-menos" title="Quita 6 U vacías de arriba">− 6 U</button><button type="button" class="btn btn-chico" data-rk-accion="rack-nuevo">＋ Rack</button>
        ${rk.datos.sin_colocar.length ? '<button type="button" class="btn btn-chico btn-primario" data-rk-accion="acomodar">Acomodar lo que falta</button>' : ""}
        <button type="button" class="btn btn-chico peligro" data-rk-accion="rack-eliminar">Eliminar rack</button></div>` : ""}
      <p class="nota">Arrastre un modelo del catálogo a una U del rack. Para conectar, arrastre de un puerto a otro (o a un hilo de los cables de la derecha) con el cable elegido a la izquierda. Doble clic en un equipo para acercarse a sus puertos; rueda del mouse para acercar o alejar.</p>` : "";
  }

  /** Renames an ODF / OLT on the spot: a small box over its label (Enter saves, Esc cancels). Double click on the label of the equipment. */
  function renombrar(tipo, id, etiqueta) {
    const e = equipoDe(tipo, id);
    if (!e || !puedeEditar() || $("rk-renombrar")) return;
    const b = (etiqueta.closest(".rk-equipo") || etiqueta).getBoundingClientRect(), caja = $("rk-lienzo").getBoundingClientRect(), k = rk.vista.k;
    const campo = document.createElement("input");
    campo.id = "rk-renombrar"; campo.className = "rk-renombrar"; campo.type = "text"; campo.maxLength = 160; campo.value = e.nombre; campo.setAttribute("aria-label", `Nombre del ${tipo === "odf" ? "ODF" : "OLT"}`);
    campo.style.left = `${b.left - caja.left + 24 * k}px`; campo.style.top = `${b.top - caja.top + (e.alto_u * UH * k) / 2 - 14}px`; campo.style.width = `${Math.max(160, 100 * k)}px`;
    $("rk-lienzo").appendChild(campo);
    campo.focus(); campo.select();
    let listo = false;
    const cerrar = async (guardar) => {
      if (listo) return;
      listo = true;
      const nombre = campo.value.trim();
      campo.remove();
      if (!guardar || !nombre || nombre === e.nombre) return;
      const r = await llamar(tipo === "odf" ? "guardar_odf_nodo" : "guardar_olt_nodo", { nodo_id: rk.nodoId, [tipo === "odf" ? "odf_id" : "olt_id"]: id, nombre });
      if (r) { await cargar(); if (window.Nodo && window.Nodo.recargar) window.Nodo.recargar(); estado(`Ahora se llama «${nombre}»`); }
    };
    campo.addEventListener("keydown", (ev) => { ev.stopPropagation(); if (ev.key === "Enter") cerrar(true); else if (ev.key === "Escape") cerrar(false); });
    campo.addEventListener("blur", () => cerrar(true));
  }

  async function accion(nombre) {
    const e = rk.sel ? equipoDe(rk.sel.tipo, rk.sel.id) : null, r = rackActual();
    if ((nombre === "falla" || nombre === "funciona") && rk.sel && rk.sel.tipo === "conexion") {
      const x = await llamar("marcar_enlace", { nodo_id: rk.nodoId, enlace_id: rk.sel.id, en_falla: nombre === "falla" });
      if (x) { await cargar(); if (window.Nodo && window.Nodo.recargar) window.Nodo.recargar(); }
    } else if (nombre === "renombrar" && e) { const g = document.querySelector(`#rk-mundo [data-rk-equipo="${e.tipo}:${e.id}"] .rk-etq`); if (g) renombrar(e.tipo, e.id, g); else estado("Ponga el equipo en el rack para renombrarlo desde su etiqueta, o use «Tamaño y puertos…»"); }
    else if ((nombre === "mas-alto" || nombre === "menos-alto") && e) {
      const x = await llamar("ajustar_equipo", { nodo_id: rk.nodoId, tipo: e.tipo, equipo_id: e.id, alto_u: e.alto_u + (nombre === "mas-alto" ? 1 : -1) });
      if (x) aplicar(x, true);
    } else if (nombre === "quitar-conexion" && rk.sel && rk.sel.tipo === "conexion") await quitarConexion(rk.sel.id);
    else if (nombre === "quitar" && e) await quitar(e.tipo, e.id);
    else if (nombre === "editar" && e && window.Nodo && window.Nodo.editarElemento) window.Nodo.editarElemento(e.tipo, e.id);
    else if (nombre === "eliminar" && e) {
      if (!(await Redes.confirmar(`¿Eliminar ${e.nombre}? Sus conexiones se quitan.`, "Eliminar"))) return;
      const x = await llamar(e.tipo === "odf" ? "guardar_odf_nodo" : "guardar_olt_nodo", { nodo_id: rk.nodoId, [e.tipo === "odf" ? "odf_id" : "olt_id"]: e.id, eliminar: true });
      if (x) { rk.sel = null; await cargar(); if (window.Nodo && window.Nodo.recargar) window.Nodo.recargar(); }
    } else if (nombre === "acomodar") {
      const x = await llamar("colocar_todo_rack", { nodo_id: rk.nodoId, rack_id: r && r.id });
      if (x) { aplicar(x, true); if (x.sin_cupo && x.sin_cupo.length) estado(`No cupieron: ${x.sin_cupo.join(", ")}`, "error"); }
    } else if (nombre === "rack-nuevo") {
      const x = await llamar("guardar_rack", { nodo_id: rk.nodoId });
      if (x) { rk.rackId = x.racks[x.racks.length - 1].id; aplicar(x); ajustar(); }
    } else if (nombre === "rack-editar" && r) {
      const nuevo = window.prompt("Nombre del rack y sus U (por ejemplo «Rack A, 42»)", `${r.nombre}, ${r.unidades}`);
      if (!nuevo) return;
      const [n, u] = nuevo.split(",").map((t) => t.trim());
      const x = await llamar("guardar_rack", { nodo_id: rk.nodoId, rack_id: r.id, nombre: n || undefined, unidades: u || undefined });
      if (x) { aplicar(x); ajustar(); }
    } else if ((nombre === "rack-mas" || nombre === "rack-menos") && r) {
      const x = await llamar("guardar_rack", { nodo_id: rk.nodoId, rack_id: r.id, unidades: Math.max(1, r.unidades + (nombre === "rack-mas" ? 6 : -6)) });
      if (x) { aplicar(x); ajustar(); }
    } else if (nombre === "rack-eliminar" && r) {
      if (!(await Redes.confirmar(`¿Eliminar ${r.nombre}? Sus equipos quedan «sin colocar».`, "Eliminar"))) return;
      const x = await llamar("guardar_rack", { nodo_id: rk.nodoId, rack_id: r.id, eliminar: true });
      if (x) { aplicar(x, true); ajustar(); }
    }
  }


  // ------------------------------------------------------------------ «Conectar varios…»: rangos como «1-12» o «1,3,5-8»
  /** How many numbers a range expression names (the same rules as the server: «1-12», «1,3,5-8», «12-9»); null if it is not valid. */
  function contarRango(texto) {
    const t = String(texto || "").trim().replace(/\s+a\s+/g, "-");
    if (!t) return 0;
    let n = 0;
    for (const parte of t.split(/[,;\s]+/).filter(Boolean)) {
      const m = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(parte);
      if (!m) return null;
      n += m[2] ? Math.abs(Number(m[2]) - Number(m[1])) + 1 : 1;
    }
    return n;
  }
  const opcionesLado = (soloCara = null) => {
    const d = rk.datos, eq = todosLosEquipos().filter((e) => !soloCara || (soloCara === "trasera" ? e.tipo === "odf" : true)).map((e) => `<option value="${e.tipo}:${e.id}">${e.tipo.toUpperCase()} · ${esc(e.nombre)} (${e.puertos})</option>`);
    return eq.join("") + (soloCara === "frente" ? "" : d.cables.map((c) => `<option value="hilos:${c.id}">Cable · ${esc(c.nombre)} (${c.fibras.length} hilos)</option>`).join(""));
  };
  const ladoDe = (valor, rango) => { const [tipo, id] = valor.split(":"); return tipo === "hilos" ? { tipo, cable_id: Number(id), hilos: rango } : { tipo, id: Number(id), puertos: rango }; };

  function abrirVarios() {
    if (!rk.datos || !puedeEditar()) return;
    cerrarVarios();
    const d = document.createElement("div");
    d.id = "rk-dialogo"; d.className = "rk-dialogo"; d.setAttribute("role", "dialog"); d.setAttribute("aria-label", "Conectar varios");
    d.innerHTML = `<form><h3>${tras() ? "Empalmar o quitar varios empalmes" : "Conectar o desconectar varios patch cords"}</h3>
      <p class="nota">${tras() ? "Puerto del ODF ↔ hilo del cable, en continuidad: «1-12» con «1-12» empalma el 1 con el 1, el 2 con el 2… (también «1-12» con «13-24», o «1,3,5-8»)." : "Puerto de la OLT ↔ puerto del ODF, en continuidad: «1-8» con «1-8» une el 1 con el 1, el 2 con el 2…"}</p>
      <div class="rk-modo"><label><input type="radio" name="rk-modo" value="conectar" checked> Conectar</label><label><input type="radio" name="rk-modo" value="desconectar"> Desconectar</label></div>
      <div class="rk-lados"><fieldset><legend>Lado A</legend><select id="rk-a" aria-label="Lado A">${opcionesLado(rk.cara)}</select><input id="rk-ar" type="text" placeholder="1-12" aria-label="Puertos o hilos del lado A" autocomplete="off"></fieldset>
        <fieldset id="rk-lado-b"><legend>Lado B</legend><select id="rk-b" aria-label="Lado B">${opcionesLado(rk.cara)}</select><input id="rk-br" type="text" placeholder="1-12" aria-label="Puertos o hilos del lado B" autocomplete="off"></fieldset></div>
      <label class="rk-cable-sel" id="rk-lado-cable">Cable <select id="rk-tc"><option value="">Automático</option>${rk.datos.tipos_cable.map((c) => `<option value="${c.id}">${esc(c.nombre)}</option>`).join("")}</select></label>
      <p id="rk-cuenta" class="nota"></p><p id="rk-error" class="rk-error" role="alert"></p>
      <div class="rk-acciones"><button type="submit" class="btn btn-primario" id="rk-ok">Conectar</button><button type="button" class="btn" id="rk-cancelar">Cancelar</button></div></form>`;
    $("rk-lienzo").parentNode.appendChild(d);
    const a = $("rk-a"), b = $("rk-b");
    if (b.options.length > 1) b.selectedIndex = b.options.length - 1;
    const elegidoOdf = rk.sel && rk.sel.tipo === "odf" && [...a.options].some((o) => o.value === `odf:${rk.sel.id}`);
    if (tras()) { const o = [...a.options].find((x) => x.value.startsWith("odf:")); a.value = elegidoOdf ? `odf:${rk.sel.id}` : o ? o.value : a.value; const c = [...b.options].find((x) => x.value.startsWith("hilos:")); if (c) b.value = c.value; }       // behind: ODF ↔ cable
    else if (rk.sel && rk.sel.tipo !== "conexion" && [...a.options].some((o) => o.value === `${rk.sel.tipo}:${rk.sel.id}`)) a.value = `${rk.sel.tipo}:${rk.sel.id}`;
    else { const o = [...a.options].find((x) => x.value.startsWith("olt:")), q = [...b.options].find((x) => x.value.startsWith("odf:")); if (o) a.value = o.value; if (q) b.value = q.value; }
    const modo = () => d.querySelector('input[name="rk-modo"]:checked').value;
    const actualizar = () => {
      const desc = modo() === "desconectar", na = contarRango($("rk-ar").value), nb = contarRango($("rk-br").value);
      $("rk-lado-b").hidden = desc; $("rk-lado-cable").hidden = desc; $("rk-ok").textContent = desc ? "Desconectar" : "Conectar";
      $("rk-cuenta").textContent = na === null || (!desc && nb === null) ? "" : desc ? (na ? `${na} por desconectar` : "") : na || nb ? `${na} ↔ ${nb}${na === nb ? "" : " (tienen que ser los mismos)"}` : "";
      $("rk-ok").disabled = na === null || na === 0 || (!desc && (nb === null || nb !== na));
      $("rk-error").textContent = na === null || (!desc && nb === null) ? "Use números, rangos «1-12» o listas «1,3,5-8»" : "";
    };
    d.addEventListener("input", actualizar); d.addEventListener("change", actualizar);
    $("rk-cancelar").addEventListener("click", cerrarVarios);
    d.querySelector("form").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const desc = modo() === "desconectar";
      $("rk-error").textContent = "";
      let r;
      if (desc && a.value.startsWith("odf:")) {                                                          // an ODF port has two faces: only the one that is shown goes
        const [, odfId] = a.value.split(":"), quitados = [];
        let ultimo = null;
        for (const parte of $("rk-ar").value.replace(/\s+a\s+/g, "-").split(/[,;\s]+/).filter(Boolean)) {
          const m = /^(\d+)(?:-(\d+))?$/.exec(parte), i0 = Number(m[1]), i1 = m[2] ? Number(m[2]) : i0;
          for (let n = Math.min(i0, i1); n <= Math.max(i0, i1); n++) { const x = await Redes.llamar("quitar_cara", { nodo_id: rk.nodoId, odf_id: Number(odfId), puerto: n, cara: tras() ? "trasera" : "frente" }); if (x.ok) { ultimo = x; quitados.push(n); } }
        }
        r = ultimo ? { ...ultimo, resumen: { quitados: quitados.length } } : { ok: false, error: tras() ? "Esos puertos no tienen empalme" : "Esos puertos no tienen patch cord" };
      } else r = desc ? await Redes.llamar("desconectar_rango", { nodo_id: rk.nodoId, lado: ladoDe(a.value, $("rk-ar").value) })
        : await Redes.llamar("conectar_rango", { nodo_id: rk.nodoId, a: ladoDe(a.value, $("rk-ar").value), b: ladoDe(b.value, $("rk-br").value), tipo_cable_id: $("rk-tc").value ? Number($("rk-tc").value) : cableParaConectar(a.value.startsWith("hilos") || b.value.startsWith("hilos")) });
      if (!r.ok) { $("rk-error").textContent = errores(r); return; }
      aplicar(r, true);
      cerrarVarios();
      estado(desc ? `${r.resumen.quitados} conexiones quitadas` : `${r.resumen.creados + r.resumen.actualizados} conexiones hechas`);
    });
    actualizar();
    $("rk-ar").focus();
  }
  function cerrarVarios() { const d = $("rk-dialogo"); if (d) d.remove(); }

  // ------------------------------------------------------------------ eventos
  let conectado = false;
  function conectar() {
    if (conectado || !$("rk-lienzo")) return;
    conectado = true;
    $("rk-svg").insertAdjacentHTML("afterbegin", defs);
    const lienzo = $("rk-lienzo");
    lienzo.addEventListener("wheel", (e) => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - lienzo.getBoundingClientRect().left, e.clientY - lienzo.getBoundingClientRect().top); }, { passive: false });
    // A double click is detected here (two presses close in time and place) because the press of a drag cancels the browser's own click / dblclick events.
    let ultimo = { t: 0, x: 0, y: 0 };
    const dobleClic = (e) => {
      const ahora = performance.now(), doble = ahora - ultimo.t < 350 && Math.hypot(e.clientX - ultimo.x, e.clientY - ultimo.y) < 6;
      ultimo = doble ? { t: 0, x: 0, y: 0 } : { t: ahora, x: e.clientX, y: e.clientY };
      return doble;
    };
    lienzo.addEventListener("pointerdown", (e) => {
      if (e.button > 0 || rk.animando) return;
      if (dobleClic(e)) {
        e.preventDefault(); limpiarArrastre(); limpiarConexion();
        const punto = document.elementFromPoint(e.clientX, e.clientY) || e.target, eq = punto.closest("[data-rk-equipo]");                    // (the first click repainted the scene: what is under the pointer now counts)
        if (eq && punto.closest(".rk-etq")) { const [tipo, id] = eq.dataset.rkEquipo.split(":"); renombrar(tipo, Number(id), punto.closest(".rk-etq")); }
        else if (eq) { const [tipo, id] = eq.dataset.rkEquipo.split(":"); enfocar(tipo, Number(id)); }
        else if (!punto.closest("[data-rk-hilo], [data-rk-conexion], [data-rk-tarjeta]")) ajustar();
        return;
      }
      const bajo = bajoPuntero(e), fin = bajo.extremo || extremoDe(e.target), previo = fin ? enlaceDeCara(fin) : null;
      const libre = fin && !previo && puedeEditar() && (fin.tipo === "hilos" || rk.vista.k >= K_NUMEROS);                      // a free port starts a connection even under a cord that runs over it
      if (bajo.linea != null && !libre) { elegirConexion(fin && previo ? previo.id : bajo.linea); return; }
      if (fin && fin.tipo === "hilos") {                                                           // a fibre: free = starts a connection; connected = selects it
        if (previo) elegirConexion(previo.id); else if (puedeEditar()) iniciarConexion(fin, e);
        return;
      }
      if (fin && !previo && puedeEditar() && rk.vista.k >= K_NUMEROS) { iniciarConexion(fin, e); return; }               // close up the ports are for connecting; far away the pointer moves the equipment
      if (e.target.closest("[data-rk-tarjeta]")) return;                                              // the fibres of the cables are not moved: they live in the duct
      const eq = e.target.closest("[data-rk-equipo]");
      if (eq) {
        const [tipo, id] = eq.dataset.rkEquipo.split(":"), eqq = equipoDe(tipo, Number(id));
        if (eqq && !tras()) iniciarArrastre({ tipo, equipo_id: eqq.id, alto: eqq.alto_u, nombre: eqq.nombre, equipo_en_rack: true, conexion_id: previo ? previo.id : null }, e);
        if ((!puedeEditar() || tras()) && eqq) { if (previo) elegirConexion(previo.id); else elegir(tipo, eqq.id); }
        return;
      }
      if (e.button > 0) return;                                                                     // the background: it moves the view
      const v0 = { ...rk.vista }, x0 = e.clientX, y0 = e.clientY;
      let movido = false;
      const mover = (m) => { if (Math.hypot(m.clientX - x0, m.clientY - y0) > 3) movido = true; rk.vista.x = v0.x + m.clientX - x0; rk.vista.y = v0.y + m.clientY - y0; aplicarVista(); };
      const soltar = () => { document.removeEventListener("pointermove", mover); if (!movido) elegir(null); };
      document.addEventListener("pointermove", mover);
      document.addEventListener("pointerup", soltar, { once: true });
    });
    const sobre = (e) => {
      if (rk.cx) return;
      const bajo = bajoPuntero(e), h = bajo.extremo ? (enlaceDe(bajo.extremo) || {}).id ?? null : bajo.linea;
      if (h !== rk.hoverCx) { rk.hoverCx = h; marcarHover(); }
      mostrarRuta(bajo.extremo || (bajo.linea != null ? enlaceComoExtremo(bajo.linea) : null), e);
    };
    lienzo.addEventListener("pointerover", sobre);
    lienzo.addEventListener("pointermove", sobre);
    lienzo.addEventListener("pointerleave", () => { mostrarRuta(null); if (rk.hoverCx != null) { rk.hoverCx = null; marcarHover(); } });
    $("rk-lado").addEventListener("pointerdown", (e) => {
      const m = e.target.closest("[data-rk-modelo]"), s = e.target.closest("[data-rk-sin]");
      if (m) { const mod = rk.datos.modelos.find((x) => x.id === Number(m.dataset.rkModelo)); if (mod) iniciarArrastre({ tipo: mod.tipo, modelo_id: mod.id, alto: mod.alto_u, nombre: mod.nombre }, e); }
      else if (s) { const [tipo, id] = s.dataset.rkSin.split(":"), eq = equipoDe(tipo, Number(id)); if (eq) { iniciarArrastre({ tipo, equipo_id: eq.id, alto: eq.alto_u, nombre: eq.nombre }, e); elegir(tipo, eq.id); } }
    });
    $("rk-prop").addEventListener("click", (e) => { const b = e.target.closest("[data-rk-accion]"); if (b) accion(b.dataset.rkAccion); });
    $("rk-cara-frente").addEventListener("click", () => cambiarCara("frente"));
    $("rk-cara-trasera").addEventListener("click", () => cambiarCara("trasera"));
    $("rk-empalmar").addEventListener("click", () => empalmarAuto());
    $("rk-mas").addEventListener("click", () => zoom(1.25));
    $("rk-menos").addEventListener("click", () => zoom(1 / 1.25));
    $("rk-ajustar").addEventListener("click", ajustar);
    // 3D view: the rack as a real box with depth; drag turns it, the wheel zooms; the editing is off while it is on.
    $("rk-3d").addEventListener("click", () => {
      if (rk.animando) return;
      v3.on = !v3.on; v3.base = tras() ? 180 : 0; if (!v3.on) { v3.ay = -32; v3.ax = 9; v3.z = 1; $("rk-3d-escena").innerHTML = ""; }
      $("rk-3d").setAttribute("aria-pressed", String(v3.on)); $("rk-lienzo").classList.toggle("rk-3d", v3.on);
      if (v3.on) escena3d();
    });
    lienzo.addEventListener("wheel", (e) => { if (!v3.on) return; e.preventDefault(); e.stopImmediatePropagation(); v3.z = Math.max(0.4, Math.min(3, v3.z * (e.deltaY < 0 ? 1.12 : 1 / 1.12))); escena3d(); }, { capture: true, passive: false });
    lienzo.addEventListener("pointerdown", (e) => {
      if (!v3.on || e.button > 0 || rk.animando) return;
      e.stopImmediatePropagation(); e.preventDefault();
      const x0 = e.clientX, y0 = e.clientY, ay = v3.ay, ax = v3.ax;
      const mover = (m) => { v3.ay = Math.max(-85, Math.min(85, ay + (m.clientX - x0) * 0.35)); v3.ax = Math.max(-35, Math.min(45, ax - (m.clientY - y0) * 0.35)); girar3d(); };
      const soltar = () => { window.removeEventListener("pointermove", mover); window.removeEventListener("pointerup", soltar); };
      window.addEventListener("pointermove", mover); window.addEventListener("pointerup", soltar);
    }, true);
    $("rk-racks").addEventListener("change", (e) => { rk.rackId = Number(e.target.value); rk.sel = null; pintar(); ajustar(); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && rk.cx) { limpiarConexion(); e.stopPropagation(); return; }
      if (e.key === "Escape" && rk.arrastre) { limpiarArrastre(); e.stopPropagation(); return; }
      if (e.key === "Delete" && rk.sel && rk.sel.tipo === "conexion" && puedeEditar() && !$("modal-nodo").hidden && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement && document.activeElement.tagName)) quitarConexion(rk.sel.id);
    }, true);
    $("rk-cables").addEventListener("click", (e) => { const c = e.target.closest("[data-rk-cable]"); if (c) { rk.cable = c.dataset.rkCable ? Number(c.dataset.rkCable) : null; pintarLado(); } });
    $("rk-varios").addEventListener("click", () => abrirVarios());
    document.addEventListener("nodo-datos", () => { if (!rk.ocupado && rk.nodoId != null && !$("modal-nodo").hidden) cargar(); });          // the lists changed an ODF or an OLT
  }

  /** Called by the node window when it opens (or when the rack view is chosen). */
  async function abrir(nodoId) {
    conectar();
    if (rk.nodoId !== nodoId) { rk.nodoId = nodoId; rk.rackId = null; rk.sel = null; }
    if (rk.cara !== "frente" && !rk.animando) { rk.cara = "frente"; rk.otra = null; v3.base = 0; }
    if (await cargar()) {
      $("rk-racks").innerHTML = rk.datos.racks.map((r) => `<option value="${r.id}">${esc(r.nombre)}</option>`).join("");
      $("rk-racks").value = String(rk.rackId);
      ajustar();
    }
  }

  window.Rack = { _cara: cambiarCara, _empalmar: empalmarAuto, _tuboDe: tuboDe, _ruta: rutaCompleta, _v3: v3, abrir, _st: rk, _destino: destino, _colocar: colocar, _quitar: quitar, _elegir: elegir, _enfocar: enfocar, _zoom: zoom, _ajustar: ajustar, _cargar: cargar, detalle: (tipo, id) => { const e = equipoDe(tipo, id); return e ? { ...e, ...(({ columnas, filas }) => ({ columnas_ef: columnas, filas_ef: filas }))(rejillaDe(e)) } : null; }, aplicar, _conectar: conectarExtremos, _elegirConexion: elegirConexion, _quitarConexion: quitarConexion, _varios: abrirVarios };
})();
