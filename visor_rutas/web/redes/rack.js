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
  const ANCHO_RACK = REGLA + RIEL + ANCHO_EQ + RIEL + 10;
  const K_MIN = 0.12, K_MAX = 6, K_BLOQUE = 0.5, K_NUMEROS = 1.35;               // zoom limits and the levels of detail (block / faceplate / numbered ports)
  const rk = { datos: null, nodoId: null, rackId: null, sel: null, vista: { x: 20, y: 10, k: 0.55 }, arrastre: null, ocupado: false, panel: null };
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
    if (rk.sel && !equipoDe(rk.sel.tipo, rk.sel.id)) rk.sel = null;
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

  /** What is connected to each port of an equipment: Map(port → text). */
  function conexiones(e) {
    const mapa = new Map();
    (rk.datos ? rk.datos.enlaces : []).forEach((x) => {
      const hilo = x.hilo_numero ? `${x.cable_nombre} hilo ${x.hilo_numero}${x.destino_nombre ? ` → ${x.destino_nombre}` : ""}` : "";
      if (e.tipo === "odf" && x.odf_id === e.id) mapa.set(x.odf_puerto, [x.olt_nombre ? `${x.olt_nombre} puerto ${x.olt_puerto}` : "", hilo].filter(Boolean).join(" · ") || "conectado");
      if (e.tipo === "olt" && x.olt_id === e.id) mapa.set(x.olt_puerto, [x.odf_nombre ? `${x.odf_nombre} puerto ${x.odf_puerto}` : "", hilo].filter(Boolean).join(" · ") || "conectado");
    });
    return mapa;
  }

  // ------------------------------------------------------------------ placas frontales en SVG (las mismas para el rack y para las miniaturas del catálogo)
  const COL = { libre: "#35b36a", ocupado: "#3b82f6", ledOff: "#2a3340" };

  /** The faceplate of an ODF `ancho` × `alto` (scene units): a light panel with rack ears and a grid of SC adapters (blue = in use, green = free). */
  function placaOdf(e, ancho, alto, op) {
    const { columnas, filas } = disposicion(e), usados = op.usados || new Map();
    const x0 = 86, x1 = ancho - 26, y0 = 7, y1 = alto - 7, cw = (x1 - x0) / columnas, ch = (y1 - y0) / filas;
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-odf)" stroke="#7b8797" stroke-width="1.2"/>
      <rect width="18" height="${alto}" rx="3" fill="#a9b2bf"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#a9b2bf"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#6b7686"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#6b7686"/>`).join("")}
      <rect x="24" y="${alto / 2 - 11}" width="54" height="22" rx="3" fill="#eef1f5" stroke="#9aa4b2"/>`;
    s += `<text x="51" y="${alto / 2 + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="#1f2937">${esc(op.etiqueta || "ODF")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 + 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#374151">${usados.size}/${e.puertos} puertos</text>`;
    for (let i = 0; i < e.puertos; i++) {
      const c = i % columnas, f = Math.floor(i / columnas), x = x0 + c * cw, y = y0 + f * ch, w = Math.max(3, cw - 3), h = Math.max(3, ch - 3), n = i + 1, ocupado = usados.has(n);
      s += `<g data-rk-puerto="${n}"><title>Puerto ${n} · ${ocupado ? esc(usados.get(n)) : "libre"}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="${ocupado ? "#dbe7ff" : "#f8fafc"}" stroke="${ocupado ? COL.ocupado : "#8a96a6"}" stroke-width="${ocupado ? 1.6 : 1}"/>
        <rect x="${x + w * 0.22}" y="${y + h * 0.2}" width="${w * 0.56}" height="${h * 0.6}" rx="1.5" fill="${ocupado ? COL.ocupado : "#2b6cb0"}" opacity="${ocupado ? 1 : 0.55}"/>
        ${op.numeros && w >= 15 ? `<text x="${x + w / 2}" y="${y + h * 0.5 + Math.min(9, h * 0.42) * 0.36}" text-anchor="middle" font-size="${Math.min(9, h * 0.42, w * 0.4)}" font-weight="700" fill="#fff">${n}</text>` : ""}</g>`;
    }
    return s;
  }

  /** The faceplate of an OLT: a dark chassis with status LEDs, management ports, the PON ports as SFP cages (LED blue = in use, green = free) and two power supplies. */
  function placaOlt(e, ancho, alto, op) {
    const { columnas, filas } = disposicion(e), usados = op.usados || new Map();
    const x0 = 120, x1 = ancho - 112, y0 = 7, y1 = alto - 7, cw = (x1 - x0) / columnas, ch = (y1 - y0) / filas;
    let s = `<rect width="${ancho}" height="${alto}" rx="3" fill="url(#rk-olt)" stroke="#0a0c10" stroke-width="1.4"/>
      <rect width="18" height="${alto}" rx="3" fill="#10131a"/><rect x="${ancho - 18}" width="18" height="${alto}" rx="3" fill="#10131a"/>
      ${[0.3, 0.7].map((f) => `<circle cx="9" cy="${alto * f}" r="3" fill="#586174"/><circle cx="${ancho - 9}" cy="${alto * f}" r="3" fill="#586174"/>`).join("")}
      <rect x="24" y="${alto / 2 - 11}" width="86" height="22" rx="3" fill="#0f141c" stroke="#3a4558"/>
      <text x="67" y="${alto / 2 + 4}" text-anchor="middle" font-size="11" font-weight="700" fill="#93c5fd">${esc(op.etiqueta || "OLT")}</text>`;
    if (op.bloque) return s + `<text x="${ancho / 2 + 20}" y="${alto / 2 + 5}" text-anchor="middle" font-size="14" fill="#cbd5e1">${usados.size}/${e.puertos} puertos PON</text>`;
    if (alto >= UH * 1.5) s += ["#22c55e", "#3b82f6", "#475569"].map((c, i) => `<circle cx="${34 + i * 16}" cy="12" r="3" fill="${c}"/>`).join("");              // status LEDs (power, running, alarm)
    for (let i = 0; i < e.puertos; i++) {
      const c = i % columnas, f = Math.floor(i / columnas), x = x0 + c * cw, y = y0 + f * ch, w = Math.max(3, cw - 4), h = Math.max(3, ch - 3), n = i + 1, ocupado = usados.has(n);
      s += `<g data-rk-puerto="${n}"><title>Puerto PON ${n} · ${ocupado ? esc(usados.get(n)) : "libre"}</title>
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="2" fill="#0b0e14" stroke="${ocupado ? COL.ocupado : "#5b6678"}" stroke-width="${ocupado ? 1.5 : 1}"/>
        <rect x="${x + w * 0.12}" y="${y + h * 0.45}" width="${w * 0.76}" height="${h * 0.42}" rx="1" fill="#1a2230"/>
        <circle cx="${x + w / 2}" cy="${y + h * 0.24}" r="${Math.max(1.4, Math.min(3, h * 0.12))}" fill="${ocupado ? COL.ocupado : COL.libre}"/>
        ${op.numeros && w >= 15 ? `<text x="${x + w / 2}" y="${y + h * 0.78}" text-anchor="middle" font-size="${Math.min(9, w * 0.38)}" font-weight="700" fill="#cbd5e1">${n}</text>` : ""}</g>`;
    }
    for (let i = 0; i < 2; i++) {                                                                   // the two power supplies
      const px = ancho - 104 + i * 42;
      s += `<rect x="${px}" y="7" width="38" height="${alto - 14}" rx="3" fill="#2b3342" stroke="#475569"/><circle cx="${px + 19}" cy="${alto / 2}" r="${Math.min(9, (alto - 14) / 3)}" fill="#0b0e14" stroke="#64748b"/>
        <text x="${px + 19}" y="${alto - 11}" text-anchor="middle" font-size="7" fill="#94a3b8">PWR</text>`;
    }
    if (alto >= UH * 1.5) s += `${[0, 1, 2, 3].map((i) => `<rect x="${28 + (i % 2) * 20}" y="${alto / 2 + 18 + Math.floor(i / 2) * 11}" width="16" height="9" rx="1.5" fill="#0b0e14" stroke="#64748b"/>`).join("")}`;
    return s;
  }

  const placa = (e, ancho, alto, op) => (e.tipo === "olt" ? placaOlt(e, ancho, alto, op) : placaOdf(e, ancho, alto, op));
  const defs = `<defs>
    <linearGradient id="rk-odf" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e6ebf1"/><stop offset="1" stop-color="#c3cad5"/></linearGradient>
    <linearGradient id="rk-olt" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2b323f"/><stop offset="1" stop-color="#171b23"/></linearGradient>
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

  function dibujarRack(r) {
    const alto = r.unidades * UH, xEq = REGLA + RIEL;
    let s = `<g class="rk-rack" data-rk-rack="${r.id}">
      <text x="${ANCHO_RACK / 2}" y="${MARGEN - 12}" text-anchor="middle" font-size="15" font-weight="700" fill="#cbd5e1">${esc(r.nombre)} · ${r.unidades} U</text>
      <rect x="${REGLA - 6}" y="${MARGEN - 8}" width="${RIEL * 2 + ANCHO_EQ + 12}" height="${alto + 16}" rx="6" fill="url(#rk-metal)" stroke="#0e121a" stroke-width="2"/>
      <rect x="${xEq}" y="${MARGEN}" width="${ANCHO_EQ}" height="${alto}" fill="#0d111a"/>`;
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
    const op = { etiqueta: e.nombre.length > 9 ? e.nombre.slice(0, 8) + "…" : e.nombre, bloque: k < K_BLOQUE, numeros: k >= K_NUMEROS, usados: conexiones(e) };
    return `<g class="rk-equipo${sel ? " sel" : ""}" data-rk-equipo="${e.tipo}:${e.id}" transform="translate(${REGLA + RIEL},${y + 1})">
      <title>${esc(e.nombre)} · ${esc(e.modelo || e.tipo.toUpperCase())} · U${e.rack_u}${e.alto_u > 1 ? `-U${e.rack_u + e.alto_u - 1}` : ""} · ${e.ocupados}/${e.puertos} puertos en uso</title>
      ${placa(e, ANCHO_EQ, alto, op)}
      ${sel ? `<rect x="-3" y="-3" width="${ANCHO_EQ + 6}" height="${alto + 6}" rx="5" fill="none" stroke="#60a5fa" stroke-width="2.5" pointer-events="none"/>` : ""}</g>`;
  }

  function pintar() {
    const lienzo = $("rk-lienzo");
    if (!lienzo) return;
    const r = rackActual();
    lienzo.querySelector("#rk-mundo").innerHTML = r ? dibujarRack(r) : "";
    $("rk-vacio").hidden = !!r;
    $("rk-zoom").textContent = `${Math.round(rk.vista.k * 100)} %`;
    aplicarVista();
    pintarLado();
    pintarPanel();
    document.querySelectorAll("#nd-nivel-rack [data-nd-edita]").forEach((b) => { b.hidden = !puedeEditar(); });
  }

  function aplicarVista() {
    const v = rk.vista;
    $("rk-mundo").setAttribute("transform", `translate(${v.x},${v.y}) scale(${v.k})`);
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
    const ocupadas = r.equipos.map((e) => e.rack_u + e.alto_u - 1), arriba = Math.min(r.unidades, Math.max(8, ...ocupadas, 6) + 3);
    const alto = (arriba * UH + MARGEN * 2), k = Math.max(K_MIN, Math.min(1.2, (caja.height - 20) / alto, (caja.width - 20) / ANCHO_RACK));
    rk.vista = { k, x: (caja.width - ANCHO_RACK * k) / 2, y: 10 - (r.unidades - arriba) * UH * k };
    nivel = nivelDe(k);
    pintar();
  }

  /** Comes close to an equipment: its faceplate fills the width of the scene (the level of numbered ports). */
  function enfocar(tipo, id) {
    const e = equipoDe(tipo, id), r = rackActual(), caja = $("rk-lienzo").getBoundingClientRect();
    if (!e || !r || e.rack_id !== r.id) return;
    const k = Math.min(K_MAX, (caja.width - 60) / ANCHO_EQ), y = yDeU(r, e.rack_u, e.alto_u);
    rk.vista = { k, x: (caja.width - ANCHO_EQ * k) / 2 - (REGLA + RIEL) * k, y: caja.height / 2 - (y + (e.alto_u * UH) / 2) * k };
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
    if (!puedeEditar() || ev.button > 0) return;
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
      if (a && a.info.equipo_en_rack) elegir(a.info.tipo, a.info.equipo_id);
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
    $("rk-cables").innerHTML = d.tipos_cable.map((c) => `<div class="rk-cable" title="${esc(c.nombre)}"><i style="background:${esc(c.color)}"></i><span><b>${esc(c.nombre)}</b><small>${esc(c.conector_a)}${c.conector_b && c.conector_b !== c.conector_a ? ` ↔ ${esc(c.conector_b)}` : ""}${c.hilos > 1 ? ` · ${c.hilos} hilos` : ""}</small></span></div>`).join("");
  }

  // ------------------------------------------------------------------ lado derecho: el equipo o el rack elegido
  function pintarPanel() {
    const caja = $("rk-prop"), r = rackActual();
    if (!rk.datos) { caja.innerHTML = ""; return; }
    const e = rk.sel ? equipoDe(rk.sel.tipo, rk.sel.id) : null;
    if (e) {
      const usados = [...conexiones(e).entries()].sort((a, b) => a[0] - b[0]);
      caja.innerHTML = `<h3>${esc(e.nombre)}</h3><p class="nota">${e.tipo.toUpperCase()} · ${esc(e.modelo || "sin modelo")}</p>
        <dl><dt>Lugar</dt><dd>${e.rack_id ? `${esc((rk.datos.racks.find((x) => x.id === e.rack_id) || {}).nombre || "")} · U${e.rack_u}${e.alto_u > 1 ? `-U${e.rack_u + e.alto_u - 1}` : ""}` : "Sin colocar"}</dd>
          <dt>Puertos</dt><dd>${e.puertos} · ${e.ocupados} en uso · ${e.libres} libres</dd></dl>
        ${puedeEditar() ? `<div class="rk-acciones"><button type="button" class="btn btn-chico" data-rk-accion="editar">Nombre y puertos…</button>${e.rack_id ? '<button type="button" class="btn btn-chico" data-rk-accion="quitar">Sacar del rack</button>' : ""}
          <button type="button" class="btn btn-chico peligro" data-rk-accion="eliminar">Eliminar equipo</button></div>` : ""}
        <h4>Conexiones</h4>${usados.length ? `<ul class="rk-conex">${usados.map(([n, t]) => `<li><b>${n}</b> ${esc(t)}</li>`).join("")}</ul>` : '<p class="nota">Sin conexiones todavía.</p>'}`;
      return;
    }
    caja.innerHTML = r ? `<h3>${esc(r.nombre)}</h3><p class="nota">${r.unidades} U · ${r.equipos.length} equipos · ${r.libres_u} U libres</p>
      ${puedeEditar() ? `<div class="rk-acciones"><button type="button" class="btn btn-chico" data-rk-accion="rack-editar">Nombre y U…</button><button type="button" class="btn btn-chico" data-rk-accion="rack-nuevo">＋ Rack</button>
        ${rk.datos.sin_colocar.length ? '<button type="button" class="btn btn-chico btn-primario" data-rk-accion="acomodar">Acomodar lo que falta</button>' : ""}
        <button type="button" class="btn btn-chico peligro" data-rk-accion="rack-eliminar">Eliminar rack</button></div>` : ""}
      <p class="nota">Arrastre un modelo del catálogo a una U del rack. Doble clic en un equipo para acercarse a sus puertos; rueda del mouse para acercar o alejar.</p>` : "";
  }

  async function accion(nombre) {
    const e = rk.sel ? equipoDe(rk.sel.tipo, rk.sel.id) : null, r = rackActual();
    if (nombre === "quitar" && e) await quitar(e.tipo, e.id);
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
    } else if (nombre === "rack-eliminar" && r) {
      if (!(await Redes.confirmar(`¿Eliminar ${r.nombre}? Sus equipos quedan «sin colocar».`, "Eliminar"))) return;
      const x = await llamar("guardar_rack", { nodo_id: rk.nodoId, rack_id: r.id, eliminar: true });
      if (x) { aplicar(x, true); ajustar(); }
    }
  }

  // ------------------------------------------------------------------ eventos
  let conectado = false;
  function conectar() {
    if (conectado || !$("rk-lienzo")) return;
    conectado = true;
    $("rk-svg").insertAdjacentHTML("afterbegin", defs);
    const lienzo = $("rk-lienzo");
    lienzo.addEventListener("wheel", (e) => { e.preventDefault(); zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - lienzo.getBoundingClientRect().left, e.clientY - lienzo.getBoundingClientRect().top); }, { passive: false });
    lienzo.addEventListener("pointerdown", (e) => {
      const eq = e.target.closest("[data-rk-equipo]");
      if (eq) {
        const [tipo, id] = eq.dataset.rkEquipo.split(":"), eqq = equipoDe(tipo, Number(id));
        if (eqq) iniciarArrastre({ tipo, equipo_id: eqq.id, alto: eqq.alto_u, nombre: eqq.nombre, equipo_en_rack: true }, e);
        if (!puedeEditar() && eqq) elegir(tipo, eqq.id);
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
    lienzo.addEventListener("dblclick", (e) => { const eq = e.target.closest("[data-rk-equipo]"); if (eq) { const [tipo, id] = eq.dataset.rkEquipo.split(":"); enfocar(tipo, Number(id)); } else ajustar(); });
    $("rk-lado").addEventListener("pointerdown", (e) => {
      const m = e.target.closest("[data-rk-modelo]"), s = e.target.closest("[data-rk-sin]");
      if (m) { const mod = rk.datos.modelos.find((x) => x.id === Number(m.dataset.rkModelo)); if (mod) iniciarArrastre({ tipo: mod.tipo, modelo_id: mod.id, alto: mod.alto_u, nombre: mod.nombre }, e); }
      else if (s) { const [tipo, id] = s.dataset.rkSin.split(":"), eq = equipoDe(tipo, Number(id)); if (eq) { iniciarArrastre({ tipo, equipo_id: eq.id, alto: eq.alto_u, nombre: eq.nombre }, e); elegir(tipo, eq.id); } }
    });
    $("rk-prop").addEventListener("click", (e) => { const b = e.target.closest("[data-rk-accion]"); if (b) accion(b.dataset.rkAccion); });
    $("rk-mas").addEventListener("click", () => zoom(1.25));
    $("rk-menos").addEventListener("click", () => zoom(1 / 1.25));
    $("rk-ajustar").addEventListener("click", ajustar);
    $("rk-racks").addEventListener("change", (e) => { rk.rackId = Number(e.target.value); rk.sel = null; pintar(); ajustar(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && rk.arrastre) { limpiarArrastre(); e.stopPropagation(); } }, true);
    document.addEventListener("nodo-datos", () => { if (!rk.ocupado && rk.nodoId != null && !$("modal-nodo").hidden) cargar(); });          // the lists changed an ODF or an OLT
  }

  /** Called by the node window when it opens (or when the rack view is chosen). */
  async function abrir(nodoId) {
    conectar();
    if (rk.nodoId !== nodoId) { rk.nodoId = nodoId; rk.rackId = null; rk.sel = null; }
    if (await cargar()) {
      $("rk-racks").innerHTML = rk.datos.racks.map((r) => `<option value="${r.id}">${esc(r.nombre)}</option>`).join("");
      $("rk-racks").value = String(rk.rackId);
      ajustar();
    }
  }

  window.Rack = { abrir, _st: rk, _destino: destino, _colocar: colocar, _quitar: quitar, _elegir: elegir, _enfocar: enfocar, _zoom: zoom, _ajustar: ajustar, _cargar: cargar };
})();
