/* Herramientas del mapa (paso 2 de la mejora visual, maqueta «C»): una columna flotante junto al borde derecho del mapa, en vez de la franja de abajo.
 *
 *   Mano · Medir · Mis lugares ▸ (marca, ruta) · Red ▸ (chips en el panel: nodo, mufa, poste, cliente, ODF e Importar KMZ)
 *   · Presupuesto ▸ (ruta a mano, coordenadas masivas, recientes, quitar ruta) · | · Más ▸ (captura, borrar medidas, ocultar postes)
 *   (Sin «Cable»: se quitó a pedido de Jan; una Ruta de Mis lugares se aplica a la red con «Aplicar a la red de IDEAY…».)
 *
 * Los botones de la franja vieja (#medir, #nueva-medida, #borrar-medidas, #limpiar, #captura, #hist-btn, #ruta-mano) siguen en la página, escondidos en
 * #acciones-mapa, con sus funciones de siempre (visor.js, editar_ruta.js): la columna solo los acciona y copia su estado (activo, deshabilitado).
 * Las herramientas que dibujan llevan la clase bh-dibujo: un guest y el editor de red no las ven (lo mismo que hoy pasaba con la barra de herramientas).
 *
 * El panel de la herramienta activa (#panel-herramienta, abajo al centro, maqueta «2»):
 *   BarraHerramientas.panel({total, final, acciones: [{id, titulo, icono, alClic}], ayuda, chips: [{id, texto, color}]} | null)
 *
 *   BarraHerramientas.iconos (the drawings of the buttons, for the panel's own buttons)
 *   BarraHerramientas.iniciar({accion(id), mensaje})    BarraHerramientas.marcarActivo(id | null)    BarraHerramientas.activo
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const svg = (d, t = 19) => `<svg width="${t}" height="${t}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const POSTE = '<path d="M12 3v18M7 7h10M8 11h8"/>';
  const POSTE_OCULTO = '<path d="M12 3v18M7 7h10M8 11h8" opacity=".45"/><path d="M4 4l16 16" stroke-width="2.4"/>';
  const I = {
    mano: '<path d="M18 11V6a2 2 0 0 0-4 0M14 10V4a2 2 0 0 0-4 0v2M10 10.5V6a2 2 0 0 0-4 0v8a8 8 0 0 0 16 0v-2a2 2 0 0 0-4 0"/>',
    medir: '<path d="m3 16 13-13 5 5L8 21z"/><path d="m7 12 2 2M10 9l2 2M13 6l2 2"/>',
    lugares: '<path d="M3 7.5A1.5 1.5 0 0 1 4.5 6H9l2 2h8.5A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z"/>',
    red: '<circle cx="6" cy="6" r="2.2"/><circle cx="18" cy="7" r="2.2"/><circle cx="12" cy="18" r="2.2"/><path d="M8 6.6l7.8.4M7.2 7.9l3.7 8.2M16.9 9l-3.8 7.2"/>',
    presupuesto: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    rutaMano: '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>',
    mas: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    marca: '<path d="M12 21s-6-5.6-6-10a6 6 0 0 1 12 0c0 4.4-6 10-6 10z"/><circle cx="12" cy="11" r="2"/>',
    ruta: '<path d="M4 18 9 9l5 6 6-10"/><circle cx="4" cy="18" r="1.4"/><circle cx="20" cy="5" r="1.4"/>',
    mufa: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.5"/>',
    cliente: '<path d="M4 11 12 4l8 7v9H4z"/><path d="M10 20v-5h4v5"/>',
    nodo: '<path d="M12 4 21 19H3z"/>',
    odf: '<rect x="4" y="6" width="16" height="12" rx="1.5"/><path d="M8 10h8M8 14h8"/>',
    importar: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    masivas: '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16M10 10v9"/>',
    recientes: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    captura: '<rect x="3" y="6" width="18" height="13" rx="2"/><circle cx="12" cy="12.5" r="3.5"/><path d="M8 6l1.5-2h5L16 6"/>',
    borrar: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
    limpiar: '<path d="M4 18 9 9l5 6 6-10"/><path d="M15 15l6 6M21 15l-6 6"/>',
    deshacer: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    nueva: '<path d="M12 5v14M5 12h14"/>',
  };
  // `cmd`: a tool the command palette (Ctrl+K) lists; `dibujo`: hidden for a guest and while the network is edited
  const COLUMNA = [
    { id: "mano", texto: "Mano", titulo: "Mano: mirar el mapa (sale de la herramienta que esté en uso, como Esc)", icono: I.mano },
    { id: "medir", texto: "Medir", titulo: "Medir: clic para cada punto, Enter termina", icono: I.medir, cmd: true, dibujo: true },
    { id: "lugares", texto: "Mis lugares", titulo: "Mis lugares: marca de posición o ruta", icono: I.lugares, menu: "lugares", dibujo: true },
    { id: "red", texto: "Red", titulo: "Red: agregar un nodo, mufa, poste, cliente u ODF, o importar un KMZ a la red", icono: I.red, chips: true, dibujo: true },
    { id: "presupuesto", texto: "Presupuesto", titulo: "Presupuesto: ruta a mano, coordenadas masivas, recientes y quitar la ruta", icono: I.presupuesto, menu: "presupuesto" },
    null,
    { id: "mas", texto: "Más", titulo: "Más herramientas", icono: I.mas, menu: "mas" },
  ];
  const MENUS = {
    lugares: [
      { id: "marca", texto: "Marca de posición", titulo: "Marca de posición: clic en el mapa donde va", icono: I.marca, cmd: true, dibujo: true },
      { id: "ruta", texto: "Ruta", titulo: "Ruta: clic para cada punto, Enter termina (luego se puede aplicar a la red)", icono: I.ruta, cmd: true, dibujo: true },
    ],
    presupuesto: [
      { id: "ruta-mano", texto: "Ruta a mano (estimado)", titulo: "Ruta a mano: un estimado sin coordenada del cliente; clic para cada punto, Enter termina", icono: I.rutaMano, cmd: true },
      { id: "masivas", texto: "Coordenadas masivas", titulo: "Coordenadas masivas: un presupuesto por cada coordenada de un Excel, CSV, Word o texto", icono: I.masivas, cmd: true, dibujo: true },
      { id: "recientes", texto: "Recientes", titulo: "Recientes: las últimas coordenadas; clic en una para generar su ruta de nuevo", icono: I.recientes },
      { id: "limpiar", texto: "Quitar ruta", titulo: "Quitar ruta: quita la ruta generada y su presupuesto del mapa", icono: I.limpiar },
    ],
    mas: [
      { id: "captura", texto: "Captura del mapa", titulo: "Captura: oculta todo menos el mapa para tomar una imagen (Esc para volver)", icono: I.captura },
      { id: "borrar-medidas", texto: "Borrar medidas", titulo: "Borrar medidas: quita las medidas hechas sobre el mapa", icono: I.borrar },
      { id: "postes", texto: "Ocultar postes", titulo: "Postes: ocultar los postes del mapa (los de la ruta, los de la red del KMZ y los de Mis lugares) para ver mejor la ruta", icono: POSTE, cmd: true, dibujo: true },
    ],
    // «Red» shows these as chips in the panel; this hidden list is what the command palette finds
    red: [
      { id: "nodo", texto: "Nodo / OLT", titulo: "Nodo / OLT: clic en el mapa donde va (se guarda en una carpeta de Mis lugares)", icono: I.nodo, color: "#8f7bff", cmd: true, dibujo: true },
      { id: "mufa", texto: "Mufa", titulo: "Mufa: clic en el mapa donde va (se guarda en una carpeta de Mis lugares)", icono: I.mufa, color: "#19b5ff", cmd: true, dibujo: true },
      { id: "poste", texto: "Poste", titulo: "Poste: clic en el mapa donde va (se guarda en una carpeta de Mis lugares)", icono: POSTE, color: "#5fe0a0", cmd: true, dibujo: true },
      { id: "cliente", texto: "Cliente", titulo: "Cliente: clic en el mapa donde va (se guarda en una carpeta de Mis lugares)", icono: I.cliente, color: "#f2d98b", cmd: true, dibujo: true },
      { id: "odf", texto: "ODF", titulo: "ODF: clic en el mapa donde va (se guarda en una carpeta de Mis lugares)", icono: I.odf, color: "#9fb6e6", cmd: true, dibujo: true },
      { id: "importar", texto: "Importar KMZ", titulo: "Importar KMZ a la red: nueva ruta o actualización (para una carpeta de Mis lugares: clic derecho en la carpeta)", icono: I.importar, cmd: true, dibujo: true },
    ],
  };
  const GRUPO_DE = {};                                      // a tool of a menu or of the chips lights its button in the column
  Object.entries(MENUS).forEach(([g, items]) => items.forEach((i) => { GRUPO_DE[i.id] = g === "mas" ? "mas" : g; }));
  const OCULTOS = { "ruta-mano": "ruta-mano", recientes: "hist-btn", captura: "captura", "borrar-medidas": "borrar-medidas", limpiar: "limpiar" };    // the buttons of the old strip

  let ctx = null, activo = null, panelDe = null;

  const boton = (b, clase) => `<button type="button" class="${clase}${b.dibujo ? " bh-dibujo" : ""}" data-bh="${b.id}"${b.cmd ? " data-cmd" : ""}${b.menu ? ` data-menu="${b.menu}" aria-haspopup="true" aria-expanded="false"` : ""}`
    + ` title="${esc(b.titulo)}" aria-label="${esc(b.texto)}">${svg(b.icono, clase === "bh-boton" ? 19 : 16)}${clase === "bh-item" ? `<span>${esc(b.texto)}</span>` : ""}${b.menu || b.chips ? '<span class="bh-flecha" aria-hidden="true"></span>' : ""}</button>`;

  function iniciar(contexto) {
    ctx = contexto;
    const caja = $("herramientas");
    caja.insertAdjacentHTML("afterbegin", `<nav id="barra-herramientas" class="barra-herramientas" aria-label="Herramientas del mapa">${
      COLUMNA.map((b) => (b === null ? '<span class="bh-sep" role="separator"></span>' : boton(b, "bh-boton"))).join("")}</nav>${
      Object.entries(MENUS).map(([g, items]) => `<div id="bh-menu-${g}" class="bh-menu" role="menu" hidden>${items.map((i) => boton(i, "bh-item")).join("")}</div>`).join("")}`);
    caja.addEventListener("click", alClic);
    $("panel-herramienta").addEventListener("click", alClicPanel);
    L.DomEvent.disableClickPropagation(caja);
    L.DomEvent.disableScrollPropagation(caja);
    L.DomEvent.disableClickPropagation($("panel-herramienta"));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && menuAbierto()) { cerrarMenus(); e.stopPropagation(); } }, true);
    document.addEventListener("mousedown", (e) => { if (menuAbierto() && !e.target.closest("#herramientas")) cerrarMenus(); });
    if (window.Postes) { window.Postes.alCambiar(marcarPostes); marcarPostes(window.Postes.ocultos); }
    // the state of the hidden buttons: measuring lights «Medir»; «Borrar medidas» without measures is greyed out
    const medir = $("medir");
    if (medir) new MutationObserver(() => marcarActivo(medir.classList.contains("activo") ? "medir" : (activo === "medir" ? null : activo))).observe(medir, { attributes: true, attributeFilter: ["class"] });
    const borrar = $("borrar-medidas");
    if (borrar) {
      const copiar = () => document.querySelector('#herramientas [data-bh="borrar-medidas"]').setAttribute("aria-disabled", borrar.disabled ? "true" : "false");
      new MutationObserver(copiar).observe(borrar, { attributes: true, attributeFilter: ["disabled"] });
      copiar();
    }
  }

  const menuAbierto = () => !!document.querySelector("#herramientas .bh-menu:not([hidden])");
  function cerrarMenus() {
    document.querySelectorAll("#herramientas .bh-menu").forEach((m) => { m.hidden = true; });
    document.querySelectorAll("#barra-herramientas [data-menu]").forEach((b) => b.setAttribute("aria-expanded", "false"));
  }

  function abrirMenu(b) {
    const menu = $(`bh-menu-${b.dataset.menu}`);
    const abrir = menu.hidden;
    cerrarMenus();
    if (!abrir) return;
    menu.hidden = false;
    b.setAttribute("aria-expanded", "true");
    const caja = $("herramientas").getBoundingClientRect(), r = b.getBoundingClientRect();
    menu.style.top = `${Math.max(0, Math.min(r.top - caja.top - 6, caja.height - menu.offsetHeight))}px`;
  }

  function alClic(e) {
    const b = e.target.closest("[data-bh]");
    if (!b) return;
    if (b.dataset.menu) { abrirMenu(b); return; }
    cerrarMenus();
    if (b.getAttribute("aria-disabled") === "true") { if (ctx.mensaje) ctx.mensaje(b.title); return; }
    accion(b.dataset.bh);
  }

  /** What a button does: the hidden buttons of the old strip, «Agregar a la red» (its chips), Mano (Esc), or the viewer's action. */
  function accion(id) {
    if (id === "mano") { document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); if (panelDe === "red") panel(null); marcarActivo(null); return; }
    if (id === "red") { if (panelDe === "red") { panel(null); marcarActivo(null); } else mostrarChips(null); return; }
    if (OCULTOS[id]) {
      const oculto = $(OCULTOS[id]);
      if (!oculto || oculto.disabled) return;
      if (id === "recientes") { $("historial").classList.add("junto-columna"); }
      oculto.click();
      if (id === "ruta-mano") marcarActivo(window.EditarRuta && window.EditarRuta.modo === "dibujar" ? "ruta-mano" : null);
      return;
    }
    if (MENUS.red.some((t) => t.id === id && t.color)) mostrarChips(id);
    ctx.accion(id);
  }

  function mostrarChips(elegido) {
    panel({ chips: MENUS.red.map((t) => ({ id: t.id, texto: t.texto, color: t.color, icono: t.icono, activo: t.id === elegido })),
            ayuda: "Elija el tipo y toque el mapa para colocarlo." }, "red");
    if (!elegido) marcarActivo("red");
  }

  function alClicPanel(e) {
    const chip = e.target.closest("[data-chip]");
    if (chip) { accion(chip.dataset.chip); return; }
    const b = e.target.closest("[data-ph]");
    if (b && panelActual && panelActual.acciones) {
      const a = panelActual.acciones.find((x) => x.id === b.dataset.ph);
      if (a && a.alClic && b.getAttribute("aria-disabled") !== "true") a.alClic();
    }
  }

  // ------------------------------------------------------------------ panel de la herramienta activa (abajo, al centro)
  let panelActual = null;
  /** Shows the panel of the tool in use, or hides it (null). `de`: who owns it, so another tool does not hide a panel it did not open. */
  function panel(datos, de = "herramienta") {
    const caja = $("panel-herramienta");
    if (!datos) { if (!de || de === "herramienta" || de === panelDe) { caja.hidden = true; caja.innerHTML = ""; panelActual = null; panelDe = null; } return; }
    panelActual = datos;
    panelDe = de;
    const fila = [];
    if (datos.total != null) fila.push(`<span id="ph-total" class="ph-total">${esc(datos.total)}</span>`);
    if (datos.total != null) fila.push(`<span id="ph-final" class="ph-final"${datos.final ? "" : " hidden"}>${esc(datos.final || "")}</span>`);
    if (datos.chips) fila.push(`<span class="ph-chips">${datos.chips.map((c) => `${c.color ? "" : '<span class="ph-sep" aria-hidden="true"></span>'}<button type="button" class="ph-chip${c.activo ? " activo" : ""}" data-chip="${c.id}">${c.color ? `<i style="background:${c.color}"></i>` : svg(c.icono, 14)}${esc(c.texto)}</button>`).join("")}</span>`);
    if (datos.acciones && datos.acciones.length) fila.push(`<span id="ph-acciones" class="ph-acciones">${datos.acciones.map((a) => `<button type="button" class="ph-accion" data-ph="${a.id}" title="${esc(a.titulo)}" aria-label="${esc(a.titulo)}"${a.deshabilitado ? ' aria-disabled="true"' : ""}>${svg(a.icono, 17)}</button>`).join("")}</span>`);
    caja.innerHTML = (fila.length ? `<div class="ph-caja">${fila.join("")}</div>` : "") + (datos.ayuda ? `<div id="ph-ayuda" class="ph-ayuda">${esc(datos.ayuda)}</div>` : "");
    caja.hidden = false;
  }

  /** One line of help for a tool with no numbers (a place, a route of Mis lugares); "" hides it. It never covers the chips of «Red»,
   *  which say what to do themselves. */
  function ayuda(texto) {
    if (!texto) { panel(null, "ayuda"); return; }
    if (panelDe === "red") return;
    panel({ ayuda: texto }, "ayuda");
  }

  /** Only the numbers (while measuring they change at every mouse move: the buttons are not drawn again). */
  function panelCifras(total, final) {
    const t = $("ph-total"), f = $("ph-final");
    if (!t) return;
    t.textContent = total;
    f.textContent = final || "";
    f.hidden = !final;
  }

  /** The poles button: red with a slash while the poles are hidden. */
  function marcarPostes(ocultos) {
    const b = document.querySelector('#herramientas [data-bh="postes"]');
    if (!b) return;
    b.classList.toggle("apagado", !!ocultos);
    b.setAttribute("aria-pressed", ocultos ? "true" : "false");
    b.innerHTML = `${svg(ocultos ? POSTE_OCULTO : POSTE, 16)}<span>${ocultos ? "Mostrar postes" : "Ocultar postes"}</span>`;
    b.title = ocultos ? "Postes ocultos: clic para mostrarlos" : MENUS.mas.find((i) => i.id === "postes").titulo;
  }

  function marcarActivo(id) {
    activo = id;
    const grupo = id ? (GRUPO_DE[id] || id) : null;
    document.querySelectorAll("#barra-herramientas > [data-bh]").forEach((b) => b.classList.toggle("activo", b.dataset.bh === grupo && grupo !== "mas"));
    document.querySelectorAll("#herramientas .bh-menu [data-bh]").forEach((b) => b.classList.toggle("activo", b.dataset.bh === id));
    if (!id && panelDe === "red") panel(null, "red");
    else if (panelDe === "red" && GRUPO_DE[id] === "red") document.querySelectorAll("#panel-herramienta [data-chip]").forEach((c) => c.classList.toggle("activo", c.dataset.chip === id));
  }

  window.BarraHerramientas = { iniciar, marcarActivo, panel, panelCifras, ayuda, iconos: I, get activo() { return activo; } };
})();
