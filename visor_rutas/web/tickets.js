/* Tickets pendientes de presupuesto (menú «Tickets»): los tickets abiertos de Kayako que piden un presupuesto, con lo que el programa lee de cada uno para hacerlo.
 *
 * Lista a la izquierda (los que todavía no tienen presupuesto; los que ya tienen se pueden mostrar) y, al abrir uno, a la derecha todo lo que se extrajo (cliente,
 * código, contacto, teléfono, coordenadas, servicio, velocidad, medio, ejecutivo…) junto con el texto del ticket. «Hacer presupuesto» abre «Nuevo presupuesto» con el
 * formulario ya llenado. Kayako solo se lee. Un presupuesto «ya hecho» es un Excel de output/visor cuyo nombre empieza con el número del ticket.
 *
 *   Tickets.iniciar({api, aviso, rellenar})   Tickets.mostrar()
 *
 * Tres carpetas: «Presupuesto» (lo de arriba, tal cual), «Incidencias masivas» (todos los tickets de ese departamento de Kayako menos los cerrados) e «Instalaciones» (los de cinco estados),
 * de cualquier fecha y tipo; se ven igual que los de presupuesto, sin los botones del presupuesto y con el historial de comentarios y notas de cada ticket (api.ticket_historial, se pide al
 * abrirlo). Se leen al abrir la carpeta (api.tickets_carpeta).
 * Pestañas como de navegador: la principal es la lista (con las carpetas); doble clic en un ticket, o «Abrir en pestaña», lo abre en la suya, solo ese ticket y con todo el espacio.
 * La barra bajo la lista se arrastra para cambiar el alto de la lista y del detalle.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const st = { ctx: null, tickets: [], error: "", elegido: null, coordenada: 0, cargado: 0, cargando: false, plazo: 20, textoBusqueda: "", filtro: {}, contador: 0, estados: [], estadosPedidos: false, panel: { datos: null, error: "", cargado: 0, cargando: false }, adjuntos: {},
               carpeta: "presupuesto", listas: {},                          // listas: the other folders {tickets, error, cargado, cargando}
               pestanas: [], pestana: "lista", historiales: {}, firma: "" };  // pestanas: the tickets opened in their own tab {clave, carpeta, ticket, copia}; historiales: {kayakoId: {datos, error, cargado, cargando}}
  const PESTANAS_MAX = 12, HISTORIAL_FRESCO_MS = 60000;
  const CARPETAS = {
    presupuesto: { titulo: "Tickets pendientes de presupuesto", corto: "Presup.", nota: "Tickets de Kayako que piden un presupuesto de FO.", vacio: "No hay tickets pendientes de presupuesto" },
    incidencias_masivas: { titulo: "Incidencias masivas", corto: "Incid.", nota: "Tickets de Incidencias Masivas, con sus comentarios y notas.", vacio: "No hay incidencias masivas en ese estado" },
    instalaciones: { titulo: "Instalaciones", corto: "Instal.", nota: "Tickets de Instalaciones, con sus comentarios y notas.", vacio: "No hay instalaciones en ese estado" },
    indicadores: { titulo: "Indicadores de presupuestos", corto: "Panel", nota: "Los números de presupuestos de Fibra Óptica (como el tablero de Grafana) y lo que se hace con este programa.", vacio: "" },
    busqueda: { titulo: "Resultado de la búsqueda", corto: "Busq.", nota: "Los tickets que coinciden con ese número, sea cual sea su estado (también los cerrados).", vacio: "Ningún ticket coincide con ese número" },
  };
  const DEFECTO = "Abierto";                                                          // every folder opens on the open tickets; the person picks another status in the «Estado» column
  const textoPlazo = () => (st.plazo ? ` Solo los que tuvieron actividad en los últimos ${st.plazo} días, sea cual sea su estado (los más viejos se buscan por su número).` : "");
  const esPresupuesto = () => st.carpeta === "presupuesto";
  const esBusqueda = () => st.carpeta === "busqueda";
  const esIndicadores = () => st.carpeta === "indicadores";
  const estadoElegido = (carpeta) => st.filtro[carpeta || st.carpeta] || DEFECTO;           // «*» = every status
  const actual = () => (esPresupuesto() ? st : st.listas[st.carpeta] || { tickets: [], error: "", cargado: 0, cargando: false });
  const fechaHora = (iso) => (iso ? new Date(iso).toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" }) : "—");

  async function cargar() {
    if (st.cargando) return;
    st.cargando = true; pintar();
    let r;
    try { r = await st.ctx.api().tickets_pendientes(estadoElegido("presupuesto")); } catch (e) { r = { ok: false, error: `Los tickets no están disponibles: cierre el visor y ábralo de nuevo (${e})` }; }
    st.cargando = false;
    if (r.ok) { st.tickets = r.tickets; st.error = ""; st.cargado = Date.now(); if (r.plazo_max_dias != null) st.plazo = r.plazo_max_dias; if (estadoElegido("presupuesto") === DEFECTO) st.contador = r.tickets.filter((t) => t.pendiente).length; } else { st.error = r.error; st.tickets = []; }
    pintar();
  }

  /** Looks a ticket up by its number: any status (closed ones too), any date. Its results are a folder of their own while the search is on. */
  async function buscar(texto) {
    texto = String(texto || "").trim();
    if (!texto) { quitarBusqueda(); return; }
    const lista = st.listas.busqueda || (st.listas.busqueda = { tickets: [], error: "", cargado: 0, cargando: false });
    st.textoBusqueda = texto; st.carpeta = "busqueda"; st.elegido = null; st.coordenada = 0; st.pestana = "lista";
    lista.cargando = true; lista.error = ""; lista.tickets = []; pintar();
    let r;
    try { r = await st.ctx.api().ticket_buscar(texto); } catch (e) { r = { ok: false, error: `La búsqueda no está disponible: cierre el visor y ábralo de nuevo (${e})` }; }
    lista.cargando = false;
    if (r.ok) { lista.tickets = r.tickets; lista.error = ""; lista.cargado = Date.now(); } else { lista.error = r.error; lista.tickets = []; }
    pintar();
    if (r.ok && r.tickets.length === 1) { st.elegido = r.tickets[0].ticket; pintar(); }                 // a single answer opens by itself
  }

  function quitarBusqueda() {
    $("tk-buscar").value = ""; st.textoBusqueda = "";
    if (esBusqueda()) { st.carpeta = "presupuesto"; st.elegido = null; st.coordenada = 0; st.pestana = "lista"; }
    pintar();
  }

  /** The tickets of another folder (incidencias masivas, instalaciones): every ticket of that department except the closed ones. */
  async function cargarCarpeta(clave) {
    const lista = st.listas[clave] || (st.listas[clave] = { tickets: [], error: "", cargado: 0, cargando: false });
    if (lista.cargando) return;
    lista.cargando = true; pintar();
    let r;
    try { r = await st.ctx.api().tickets_carpeta(clave, estadoElegido(clave)); } catch (e) { r = { ok: false, error: `Los tickets no están disponibles: cierre el visor y ábralo de nuevo (${e})` }; }
    lista.cargando = false;
    if (r.ok) { lista.tickets = r.tickets; lista.error = ""; lista.cargado = Date.now(); } else { lista.error = r.error; lista.tickets = []; }
    pintar();
  }

  /** Reads the folder that is open (the budget one has its own read, which also feeds the badge of the menu). */
  function recargar() {
    if (esPresupuesto()) cargar(); else if (esBusqueda()) buscar(st.textoBusqueda); else if (esIndicadores()) cargarPanel(); else cargarCarpeta(st.carpeta);
  }

  /** The statuses of Kayako for the filter (read once, when the view is first opened). */
  async function cargarEstados() {
    if (st.estadosPedidos) return;
    st.estadosPedidos = true;
    let r;
    try { r = await st.ctx.api().ticket_estados(); } catch (e) { r = { ok: false }; }
    if (r && r.ok) { st.estados = r.estados; pintarFiltro(); } else { st.estadosPedidos = false; }
  }

  /** The «Estado» column header is the filter: its button names the status chosen and opens the list of the statuses of Kayako (and «Todos los estados»). */
  function pintarFiltro() {
    const elegido = estadoElegido(), btn = $("tk-estado-btn");
    $("tk-estado-actual").textContent = esBusqueda() || esIndicadores() ? "" : `· ${elegido === "*" ? "Todos" : elegido}`;
    btn.disabled = esBusqueda() || esIndicadores();
    const opciones = ["*", ...(st.estados.length ? st.estados : [DEFECTO])];
    $("tk-estado-menu").innerHTML = opciones.map((e) => `<button type="button" role="option" class="${e === elegido ? "sel" : ""}" data-estado="${esc(e)}" aria-selected="${e === elegido}">${e === "*" ? "Todos los estados" : esc(e)}</button>`).join("");
  }

  function abrirMenuEstado() {
    const btn = $("tk-estado-btn"), menu = $("tk-estado-menu");
    if (btn.disabled) return;
    const r = btn.getBoundingClientRect();
    menu.style.top = `${Math.round(r.bottom + 4)}px`; menu.style.left = `${Math.round(Math.max(8, Math.min(r.left, window.innerWidth - 230)))}px`;
    menu.hidden = false; btn.setAttribute("aria-expanded", "true");
  }
  function cerrarMenuEstado() { $("tk-estado-menu").hidden = true; $("tk-estado-btn").setAttribute("aria-expanded", "false"); }

  /** Filter the open folder by one status of Kayako (the closed ones too) or by all of them. */
  function filtrarPorEstado(valor) {
    st.filtro[st.carpeta] = valor || DEFECTO; st.elegido = null; st.coordenada = 0; st.firmaDetalle = "";
    recargar();
  }

  // ------------------------------------------------------------------ indicadores: los números del tablero de presupuestos (Grafana) y lo que se hace con este programa
  async function cargarPanel() {
    const p = st.panel;
    if (p.cargando) return;
    p.cargando = true; pintar();
    let r;
    try { r = await st.ctx.api().ticket_indicadores(); } catch (e) { r = { ok: false, error: `Los indicadores no están disponibles: cierre el visor y ábralo de nuevo (${e})` }; }
    p.cargando = false;
    if (r.ok) { p.datos = r; p.error = ""; p.cargado = Date.now(); } else { p.error = r.error; p.datos = null; }
    pintar();
  }

  const hms = (s) => { s = Math.round(Number(s) || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60); return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };
  /** One tile like Grafana's: a title, a big number (green; red for what failed) and, if that number could not be read, why. */
  function ficha(titulo, m, opciones) {
    const o = opciones || {}, ok = m && m.error == null && m.valor != null;
    const valor = ok ? (o.formato ? o.formato(m.valor) : m.valor) : "—";
    return `<div class="tk-ficha ${o.clase || ""}" title="${esc(o.ayuda || "")}"><h4>${esc(titulo)}</h4><div class="num ${o.mal && ok && Number(m.valor) > 0 ? "mal" : ""} ${o.grande ? "grande" : ""}">${esc(valor)}</div>${!ok && m && m.error ? `<p class="err">${esc(m.error)}</p>` : ""}</div>`;
  }

  function htmlPanel() {
    const p = st.panel, d = p.datos;
    if (p.error) return `<p class="error" style="padding:20px">${esc(p.error)}</p>`;
    if (!d) return `<p class="nota" style="padding:24px;text-align:center">${p.cargando ? "Leyendo…" : "Sin datos"}</p>`;
    const k = d.kayako, w = d.web, dias = k ? k.ventana_dias : 30;
    const aviso = d.kayako_error ? `<div class="vp-avisos tk-ancho4"><b>Kayako no se pudo leer:</b> ${esc(d.kayako_error)}. Las cifras de Kayako salen vacías; lo hecho con este programa sí se muestra abajo.</div>` : "";
    const f = (titulo, clave, o) => ficha(titulo, k ? k[clave] : { valor: null, error: null }, o);
    const porEstado = k && k.por_estado && k.por_estado.error == null && Array.isArray(k.por_estado.valor) ? k.por_estado.valor : null;
    const maximo = porEstado ? Math.max(1, ...porEstado.map((x) => x.n)) : 1;
    const espec = k && k.por_especialista && k.por_especialista.error == null && Array.isArray(k.por_especialista.valor) ? k.por_especialista.valor : null;
    const personas = w ? w.presupuestos.por_persona : [];
    return `${aviso}
      ${f("Presupuestos pendientes", "pendientes", { ayuda: "Tickets del departamento en estado «Abierto» (business_rules.yaml: indicadores.pendientes_estados)." })}
      ${f("Pasados a planificación hoy", "planificacion_hoy", { ayuda: "Aproximado: tickets en estado «Planificación» con actividad hoy. Abajo, las actividades de planificación creadas desde un ticket en este programa." })}
      ${f("Presupuestos abiertos hoy", "abiertos_hoy", { ayuda: "Tickets del departamento creados hoy." })}
      ${f("Presupuestos atendidos hoy", "atendidos_hoy", { ayuda: "Tickets cerrados hoy (por su fecha de resolución)." })}
      ${f("SLA aprobado", "sla_aprobado", { ayuda: `Tickets cerrados en los últimos ${dias} días que se resolvieron dentro de su vencimiento.` })}
      ${f("SLA reprobado", "sla_reprobado", { mal: true, ayuda: `Tickets cerrados en los últimos ${dias} días que se resolvieron después de su vencimiento.` })}
      ${f("Presupuestos abiertos ayer", "abiertos_ayer")}
      ${f("Presupuestos atendidos ayer", "atendidos_ayer")}
      ${f("MTTR", "mttr_s", { formato: hms, grande: true, clase: "tk-ancho2", ayuda: `Tiempo medio de resolución (desde que se abrió hasta que se cerró) de los cerrados en los últimos ${dias} días, en horas:minutos:segundos.` })}
      <div class="tk-ficha tk-ancho2"><h4>Presupuestos por estado (creados en los últimos ${dias} días)</h4>${porEstado
        ? (porEstado.length ? porEstado.map((x) => `<div class="tk-barra"><span>${esc(x.estado)}</span><div><i style="width:${Math.round((x.n / maximo) * 100)}%"></i></div><b>${x.n}</b></div>`).join("") : '<p class="nota">Sin tickets</p>')
        : `<p class="err">${esc(k && k.por_estado && k.por_estado.error || "—")}</p>`}</div>
      <div class="tk-ficha tk-ancho4"><h4>Presupuestos atendidos por especialista (hoy)</h4>${espec
        ? (espec.length ? `<div class="tk-espec">${espec.map((x) => `<div><span>${esc(x.nombre)}</span><div class="num">${x.n}</div></div>`).join("")}</div>` : '<p class="nota" style="text-align:center">Nadie ha cerrado un presupuesto hoy</p>')
        : `<p class="err">${esc(k && k.por_especialista && k.por_especialista.error || "—")}</p>`}</div>
      <div class="tk-ficha tk-ancho4"><h4>Hecho con este programa (web) — presupuestos generados por persona</h4>${w ? `
        <div class="tk-resumen-web"><div><span>Hoy</span><div class="num">${w.presupuestos.hoy}</div></div><div><span>Ayer</span><div class="num">${w.presupuestos.ayer}</div></div>
          <div><span>Últimos ${w.ventana_dias} días</span><div class="num">${w.presupuestos.ventana}</div></div><div title="Actividades de planificación creadas desde un ticket"><span>A planificación hoy</span><div class="num">${w.planificacion.hoy}</div></div></div>
        ${personas.length ? `<table class="tk-tabla-web"><thead><tr><th>Persona</th><th>Hoy</th><th>Ayer</th><th>${w.ventana_dias} días</th></tr></thead><tbody>${personas.map((x) => `<tr><td>${esc(x.nombre)}</td><td>${x.hoy}</td><td>${x.ayer}</td><td>${x.ventana}</td></tr>`).join("")}</tbody></table>` : '<p class="nota">Todavía no se generó ningún presupuesto en la web.</p>'}`
        : '<p class="err">No se pudo leer lo hecho con este programa.</p>'}</div>`;
  }

  function pintarPanel() {
    $("tk-panel").innerHTML = htmlPanel();
    $("tk-estado").textContent = st.panel.cargando ? "Leyendo…" : st.panel.cargado ? `Actualizado ${new Date(st.panel.cargado).toLocaleTimeString("es-NI", { timeStyle: "short" })}` : "";
  }

  function elegirCarpeta(clave) {
    if (!CARPETAS[clave] || clave === st.carpeta) return;
    if (clave === "busqueda") return;                                                   // only the search form goes there
    st.carpeta = clave; st.elegido = null; st.coordenada = 0; st.pestana = "lista";
    if (esIndicadores()) { if (!st.panel.cargado) cargarPanel(); else pintar(); return; }
    const lista = esPresupuesto() ? null : st.listas[clave];
    if (!esPresupuesto() && (!lista || !lista.cargado)) cargarCarpeta(clave); else pintar();
  }

  /** «22m 24s», «19h 39m 19s», «2d 3h»: how long ago, as Kayako writes it. */
  function haceCuanto(iso) {
    if (!iso) return "—";
    let s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
    const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    s %= 60;
    return d ? `${d}d ${h}h` : h ? `${h}h ${m}m ${s}s` : m ? `${m}m ${s}s` : `${s}s`;
  }

  /** The list as Kayako's own: ticket, priority (high one in red, «Nivel» in green), organization, status (yellow), subject, last activity (orange and a pink row when its due time passed),
   *  who answered last, replies and owner; the most recent activity first. */
  function pintar() {
    const pendientes = st.contador;                                                 // only the budget folder, without a status chosen: the menu badge
    const insignia = $("tickets-contador");
    if (insignia) { insignia.hidden = !pendientes; insignia.textContent = pendientes; }
    const lista = $("tk-lista");
    if (!lista) return;
    const c = actual(), info = CARPETAS[st.carpeta];
    $("tk-titulo").textContent = esBusqueda() ? `${info.titulo}: «${st.textoBusqueda}»` : info.titulo; $("tk-nota").textContent = esIndicadores() || esBusqueda() ? info.nota : `${info.nota} Estado: ${estadoElegido() === "*" ? "todos" : `«${estadoElegido()}»`}.${textoPlazo()}`;
    $("tk-buscar-quitar").hidden = !esBusqueda();
    pintarFiltro();
    document.querySelectorAll(".tk-carpeta").forEach((b) => { const activa = b.dataset.carpeta === st.carpeta; b.classList.toggle("activa", activa); b.setAttribute("aria-selected", activa ? "true" : "false"); });
    if (esIndicadores()) { pintarPestanas(); pintarPanel(); return; }
    Object.entries(st.listas).forEach(([clave, l]) => { const n = $(`tk-n-${clave}`); if (n && l.cargado) { n.hidden = false; n.textContent = l.tickets.length; } });
    const nP = $("tk-n-presupuesto"); if (nP && st.cargado) { nP.hidden = !pendientes; nP.textContent = pendientes; }
    $("tk-estado").textContent = c.cargando ? "Leyendo Kayako…" : c.cargado ? `Actualizado ${new Date(c.cargado).toLocaleTimeString("es-NI", { timeStyle: "short" })}` : "";
    const vistos = esPresupuesto() && estadoElegido() === DEFECTO ? c.tickets.filter((t) => t.pendiente) : c.tickets;      // the ones that already have a budget are found by their number (the search) or by their status
    const cuerpo = lista.querySelector("tbody");
    cuerpo.innerHTML = c.error ? `<tr><td colspan="9" class="error" style="padding:20px">${esc(c.error)}</td></tr>`
      : vistos.length ? vistos.map((t) => {
        const p = String(t.prioridad || "").toLowerCase();
        return `<tr data-ticket="${esc(t.ticket)}" class="${t.vencido ? "vencido" : ""} ${st.elegido === t.ticket ? "sel" : ""}"><td class="id">${esc(t.ticket)}</td>
          <td class="prioridad ${p.includes("alta") ? "alta" : p.includes("nivel") ? "nivel" : ""}">${esc(t.prioridad)}</td><td class="org" title="${esc(t.organizacion)}">${esc(t.organizacion)}</td>
          <td class="estado">${esc(t.estado)}</td><td class="asunto">${esc(t.asunto)}${esPresupuesto() ? (t.pendiente ? "" : ' <span class="vp-hist-etiqueta">Con presupuesto</span>') : (t.tipo ? ` <span class="tk-tipo">${esc(t.tipo)}</span>` : "")}${esBusqueda() ? `${t.departamento ? ` <span class="tk-tipo">${esc(t.departamento)}</span>` : ""}${t.pendiente ? "" : ' <span class="vp-hist-etiqueta">Con presupuesto</span>'}` : ""}</td>
          <td class="actividad">${esc(haceCuanto(t.ultima_actividad))}</td><td>${esc(t.ultimo_respondedor)}</td><td class="n">${t.respuestas}</td><td>${esc(t.owner || "")}</td></tr>`;
      }).join("")
        : `<tr><td colspan="9" class="nota" style="text-align:center;padding:24px">${c.cargando ? "Leyendo…" : esc(info.vacio)}</td></tr>`;
    pintarPestanas();
    if (st.pestana === "lista") pintarDetalle(); else pintarPagina();
  }

  // ------------------------------------------------------------------ pestañas: la principal es la lista; cada ticket abierto tiene la suya
  /** The ticket of a tab: from the list of its folder (live), else the copy kept when it was opened (it was closed or changed status since). */
  function ticketDePestana(p) {
    const lista = p.carpeta === "presupuesto" ? st.tickets : (st.listas[p.carpeta] || { tickets: [] }).tickets;
    return lista.find((x) => x.ticket === p.ticket) || p.copia;
  }

  function pintarPestanas() {
    const enLista = st.pestana === "lista";
    $("tk-pestanas").innerHTML = `<button type="button" role="tab" class="tk-pest ${enLista ? "activa" : ""}" data-pestana="lista" aria-selected="${enLista}">Tickets</button>`
      + st.pestanas.map((p) => {
        const t = ticketDePestana(p), activa = st.pestana === p.clave;
        return `<span class="tk-pest-caja ${activa ? "activa" : ""}"><button type="button" role="tab" class="tk-pest" data-pestana="${esc(p.clave)}" aria-selected="${activa}" title="${esc(t.asunto)}">${esc(p.ticket)}<small>${esc(CARPETAS[p.carpeta].corto)}</small></button>`
          + `<button type="button" class="tk-pest-x" data-cerrar="${esc(p.clave)}" aria-label="Cerrar la pestaña de ${esc(p.ticket)}" title="Cerrar">✕</button></span>`;
      }).join("");
    document.querySelector(".tk-carpetas").hidden = !enLista;
    document.querySelector(".tk-cuerpo").hidden = !enLista || esIndicadores();
    $("tk-panel").hidden = !enLista || !esIndicadores();
    $("tk-pagina").hidden = enLista;
  }

  function abrirPestana(ticket) {
    const t = actual().tickets.find((x) => x.ticket === ticket);
    if (!t) return;
    const clave = `${st.carpeta}:${ticket}`;
    if (!st.pestanas.some((p) => p.clave === clave)) {
      if (st.pestanas.length >= PESTANAS_MAX) st.pestanas.shift();                  // the oldest one makes room
      st.pestanas.push({ clave, carpeta: st.carpeta, ticket, copia: t });
    }
    activarPestana(clave);
  }

  function activarPestana(clave) {
    st.firma = "";
    if (clave === "lista") { st.pestana = "lista"; pintar(); return; }
    const p = st.pestanas.find((x) => x.clave === clave);
    if (!p) return;
    st.pestana = clave; st.carpeta = p.carpeta; st.elegido = p.ticket; st.coordenada = 0;
    pintar();
  }

  function cerrarPestana(clave) {
    const i = st.pestanas.findIndex((p) => p.clave === clave);
    if (i < 0) return;
    st.pestanas.splice(i, 1);
    if (st.pestana === clave) activarPestana(st.pestanas[i] ? st.pestanas[i].clave : st.pestanas[i - 1] ? st.pestanas[i - 1].clave : "lista"); else pintar();
  }

  /** The page of a ticket (its tab): only that ticket, with all the room. It is drawn again only when the ticket changes, so what is being read does not jump. */
  function pintarPagina() {
    const p = st.pestanas.find((x) => x.clave === st.pestana);
    if (!p) return;
    const t = ticketDePestana(p), enLista = actual().tickets.some((x) => x.ticket === p.ticket);
    const firma = `${p.clave}|${t.estado}|${t.ultima_actividad}|${t.respuestas}|${t.pendiente}|${(t.presupuestos || []).length}|${enLista}|${st.coordenada}`;
    if (firma === st.firma) return;
    st.firma = firma;
    const caja = $("tk-pagina");
    caja.innerHTML = `<div class="tk-pagina-barra"><button type="button" class="btn btn-chico" data-tk="volver">← Volver a la lista</button>`
      + `${enLista ? "" : '<span class="nota">Este ticket ya no está en la lista (se cerró o cambió de estado): se muestra como estaba.</span>'}</div><div class="tk-pagina-cuerpo">${htmlDetalle(t, true)}</div>`;
    pedirHistoriales(caja);
  }

  function fila(etiqueta, valor) {
    return valor ? `<dt>${esc(etiqueta)}</dt><dd>${esc(valor)}</dd>` : `<dt>${esc(etiqueta)}</dt><dd class="nota">el ticket no lo dice</dd>`;
  }

  const botonPestana = (enPagina) => (enPagina ? "" : '<button type="button" class="btn btn-chico" data-tk="pestana" title="Abrir este ticket en su propia pestaña">↗ Abrir en pestaña</button>');

  /** The detail of a ticket of the other folders: what Kayako has of it and what could be read from its text (no budget buttons), then its whole history. */
  function htmlGeneral(t, enPagina) {
    const s = t.sugerencia || {}, lugares = s.coordenadas || [];
    const dato = (etiqueta, valor) => (valor ? `<dt>${esc(etiqueta)}</dt><dd>${esc(valor)}</dd>` : "");
    return `<div class="tk-titulo-fila"><div style="min-width:0"><h2>${esc(t.asunto || t.ticket)}</h2><p class="nota">${esc(t.ticket)}${t.tipo ? ` · ${esc(t.tipo)}` : ""}</p></div>${botonPestana(enPagina)}</div>
      <dl class="tk-datos">${dato("Ticket", t.ticket)}${dato("Departamento", t.departamento)}${dato("Tipo", t.tipo)}${dato("Estado en Kayako", t.estado)}${dato("Prioridad", t.prioridad)}
        ${dato("Organización", t.organizacion)}${dato("Cliente", s.client_name || t.cliente)}${dato("Código de cliente", s.client_code)}${dato("Contacto", s.contact_name)}${dato("Teléfono", s.contact_phone)}
        ${dato("Correo", s.correo)}${dato("Dirección", s.direccion)}${dato("Sucursal", s.sucursal)}${dato("Servicio", s.servicio)}${dato("Velocidad", s.bandwidth)}${dato("Medio", s.medium)}
        ${dato("Ejecutivo", t.ejecutivo)}${dato("Dueño", t.owner)}${dato("Creado", fechaHora(t.creado))}${dato("Última actividad", fechaHora(t.ultima_actividad))}
        ${dato("Último en responder", t.ultimo_respondedor)}${dato("Respuestas", String(t.respuestas ?? ""))}${t.vence ? dato("Vence", fechaHora(t.vence)) : ""}
        ${lugares.length ? `<dt>Coordenadas</dt><dd>${lugares.map((c) => esc(c)).join("<br>")}</dd>` : ""}</dl>
      ${htmlPresupuestosApp(t)}
      ${htmlAdjuntos(t)}
      <section class="tk-historial" data-hist="${esc(t.kayako_id)}"><h3>Historial de comentarios y notas</h3><div class="tk-hist-cuerpo"></div></section>`;
  }

  // ------------------------------------------------------------------ historial: los comentarios y las notas de un ticket (se piden al abrirlo)
  /** Reads the history of the tickets shown in `caja` (once; kept for a minute) and draws it where it goes. */
  function pedirHistoriales(caja) {
    caja.querySelectorAll("[data-hist]").forEach((s) => pedirHistorial(Number(s.dataset.hist)));
    caja.querySelectorAll("[data-adj]").forEach((s) => pedirAdjuntos(Number(s.dataset.adj)));
  }

  async function pedirHistorial(id) {
    const h = st.historiales[id] || (st.historiales[id] = { datos: null, error: "", cargado: 0, cargando: false });
    if (h.cargando || (h.cargado && Date.now() - h.cargado < HISTORIAL_FRESCO_MS)) { pintarHistorial(id); return; }
    h.cargando = true; pintarHistorial(id);
    let r;
    try { r = await st.ctx.api().ticket_historial(id); } catch (e) { r = { ok: false, error: `El historial no está disponible: cierre el visor y ábralo de nuevo (${e})` }; }
    h.cargando = false;
    if (r.ok) { h.datos = r; h.error = ""; h.cargado = Date.now(); } else { h.error = r.error; }
    pintarHistorial(id);
  }

  function ticketPorKayako(id) {
    for (const lista of Object.values(st.listas)) { const t = lista.tickets.find((x) => String(x.kayako_id) === String(id)); if (t) return t; }
    return null;
  }

  /** Comments and notes in the order they were written; a note is the yellow one staff leave in Kayako. */
  function htmlHistorial(id) {
    const h = st.historiales[id];
    if (!h || (h.cargando && !h.datos)) return '<p class="nota">Leyendo el historial…</p>';
    if (!h.datos) {
      const t = ticketPorKayako(id);
      return `<p class="error">${esc(h.error)}</p>${t ? `<pre class="tk-texto">${esc(t.comentario || "(sin comentario)")}${t.ultimo_comentario ? "\n\n--- último comentario ---\n" + esc(t.ultimo_comentario) : ""}</pre>` : ""}`;
    }
    const { comentarios, notas } = h.datos;
    const orden = [...comentarios.map((c) => ({ tipo: "c", ...c })), ...notas.map((n) => ({ tipo: "n", ...n }))].sort((a, b) => String(a.fecha).localeCompare(String(b.fecha)) || (a.tipo === "c" ? -1 : 1));
    const resumen = `<p class="tk-hist-resumen">${comentarios.length} comentario${comentarios.length === 1 ? "" : "s"} · ${notas.length} nota${notas.length === 1 ? "" : "s"}${h.cargando ? " · actualizando…" : ""}</p>`;
    return resumen + (orden.length ? orden.map((x) => (x.tipo === "n"
      ? `<article class="tk-nota-k"><header><span>📝 Nota de</span> <b>${esc(x.autor)}</b>${x.editada ? '<span class="tk-etiqueta">editada</span>' : ""}<time>${esc(fechaHora(x.fecha))}</time></header><pre class="tk-msg-texto">${esc(x.texto)}</pre></article>`
      : `<article class="tk-msg ${esc(x.origen)} ${x.privado ? "privado" : ""}"><header><b>${esc(x.autor || "—")}</b><span class="tk-etiqueta ${x.origen === "personal" ? "personal" : ""}">${x.origen === "cliente" ? "Cliente" : x.origen === "personal" ? "Personal" : "Otro"}</span>`
        + `${x.privado ? '<span class="tk-etiqueta">Privado</span>' : ""}${x.adjuntos ? '<span class="tk-etiqueta">Adjuntos</span>' : ""}<time>${esc(fechaHora(x.fecha))}</time></header><pre class="tk-msg-texto">${esc(x.texto || "(sin texto)")}</pre></article>`)).join("")
      : '<p class="nota">Este ticket no tiene comentarios.</p>');
  }

  function pintarHistorial(id) {
    document.querySelectorAll(`[data-hist="${id}"] .tk-hist-cuerpo`).forEach((c) => { c.innerHTML = htmlHistorial(id); });
  }

  /** The budgets this program made for the ticket (Excel files named after it), each one to download as Excel or PDF: how a closed ticket is tied to its budget. */
  const htmlPresupuestosApp = (t) => ((t.presupuestos || []).length
    ? `<div class="vp-avisos"><b>Presupuestos hechos con este programa para este ticket:</b><ul class="tk-lista-pres">${t.presupuestos.map((p) => `<li><span>${esc(String(p).split("/").pop())}</span>
        <button type="button" class="btn btn-chico" data-tk="bajar" data-clave="${esc(p)}" data-tipo="xlsx">Excel</button> <button type="button" class="btn btn-chico" data-tk="bajar" data-clave="${esc(p)}" data-tipo="pdf">PDF</button></li>`).join("")}</ul></div>` : "");

  /** The files attached to the ticket in Kayako (the PDF of a closed budget...): the list is read when the ticket is opened and each file is downloaded on demand. */
  const htmlAdjuntos = (t) => `<section class="tk-adjuntos" data-adj="${esc(t.kayako_id)}"><h3>Archivos adjuntos en Kayako</h3><div class="tk-adj-cuerpo"></div></section>`;
  const tamano = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
  const esPdf = (nombre) => /[.]pdf$/i.test(String(nombre));

  function htmlAdjuntosLista(id) {
    const a = st.adjuntos[id];
    if (!a || (a.cargando && !a.datos)) return '<p class="nota">Leyendo…</p>';
    if (a.error) return `<p class="nota">${esc(a.error)}</p>`;
    if (!a.datos.length) return '<p class="nota">Este ticket no tiene archivos adjuntos.</p>';
    const orden = [...a.datos].sort((x, y) => Number(esPdf(y.nombre)) - Number(esPdf(x.nombre)));            // the PDFs first: that is the budget
    return `<ul class="tk-lista-pres">${orden.map((f) => `<li><span>${esPdf(f.nombre) ? '<span class="vp-hist-etiqueta">PDF</span> ' : ""}${esc(f.nombre)} <small class="nota">${esc(tamano(f.tamano))}${f.fecha ? ` · ${esc(fechaHora(f.fecha))}` : ""}</small></span>
      ${f.en_base ? `<button type="button" class="btn btn-chico" data-tk="adjunto" data-ticket-id="${esc(id)}" data-adjunto-id="${esc(f.id)}">Descargar</button>` : '<small class="nota">está en el disco de Kayako</small>'}</li>`).join("")}</ul>`;
  }

  function pintarAdjuntos(id) {
    document.querySelectorAll(`[data-adj="${id}"] .tk-adj-cuerpo`).forEach((c) => { c.innerHTML = htmlAdjuntosLista(id); });
  }

  async function pedirAdjuntos(id) {
    const a = st.adjuntos[id] || (st.adjuntos[id] = { datos: null, error: "", cargado: 0, cargando: false });
    if (a.cargando || (a.cargado && Date.now() - a.cargado < HISTORIAL_FRESCO_MS)) { pintarAdjuntos(id); return; }
    a.cargando = true; pintarAdjuntos(id);
    let r;
    try { r = await st.ctx.api().ticket_adjuntos(id); } catch (e) { r = { ok: false, error: `Los archivos no están disponibles: cierre el visor y ábralo de nuevo (${e})` }; }
    a.cargando = false;
    if (r.ok) { a.datos = r.adjuntos; a.error = ""; a.cargado = Date.now(); } else { a.error = r.error; }
    pintarAdjuntos(id);
  }

  /** The detail of a ticket of the budget folder (as it always was), with the button to open it in its tab. */
  function htmlPresupuesto(t, enPagina) {
    const s = t.sugerencia, lugares = s.coordenadas || [];
    return `<div class="tk-titulo-fila"><div style="min-width:0"><h2>${esc(s.client_name || t.ticket)}</h2><p class="nota">${esc(t.asunto)}</p></div>${botonPestana(enPagina)}</div>
      <dl class="tk-datos">${fila("Ticket", t.ticket)}${fila("Estado en Kayako", t.estado)}${fila("Última actividad", fechaHora(t.ultima_actividad))}${fila("Cliente", s.client_name)}${fila("Código de cliente", s.client_code)}
        ${fila("Ejecutivo de ventas", s.sales_exec)}${fila("Contacto", s.contact_name)}${fila("Teléfono", s.contact_phone)}${fila("Correo", s.correo)}${fila("Dirección", s.direccion)}
        ${fila("Servicio", s.servicio)}${fila("Velocidad", s.bandwidth)}${fila("Medio", s.medium)}
        <dt>Coordenada</dt><dd>${lugares.length > 1 ? `<select id="tk-coordenada" aria-label="Coordenada">${lugares.map((c, i) => `<option value="${i}" ${i === st.coordenada ? "selected" : ""}>${esc(c)}</option>`).join("")}</select> <span class="nota">el ticket trae ${lugares.length}</span>`
          : lugares.length ? esc(lugares[0]) : '<span class="nota">el ticket no la dice: se escribe al hacer el presupuesto</span>'}</dd></dl>
      ${htmlPresupuestosApp(t)}
      <div class="tk-acciones"><button type="button" class="btn btn-primario" data-tk="hacer">Hacer presupuesto</button>${lugares.length > 1
        ? ` <button type="button" class="btn" data-tk="todas" title="Un presupuesto por cada coordenada del ticket, como en «Coordenadas masivas»">Presupuesto de las ${lugares.length} coordenadas</button>` : ""}</div>
      <details><summary>Texto del ticket</summary><pre class="tk-texto">${esc(t.comentario || "(sin comentario)")}${t.ultimo_comentario ? "\\n\\n--- último comentario ---\\n" + esc(t.ultimo_comentario) : ""}</pre></details>
      ${htmlAdjuntos(t)}
      <section class="tk-historial" data-hist="${esc(t.kayako_id)}"><h3>Historial de comentarios y notas</h3><div class="tk-hist-cuerpo"></div></section>`;
  }

  /** A ticket of the Fibra Óptica department (the budget ones, found by the search whatever their status) keeps the budget detail; any other one shows the general detail with its history. */
  const conDetallePresupuesto = (t) => esPresupuesto() || (esBusqueda() && /fibra\s*[oó]ptica/i.test(String(t.departamento || "")));
  const htmlDetalle = (t, enPagina) => (conDetallePresupuesto(t) ? htmlPresupuesto(t, enPagina) : htmlGeneral(t, enPagina));

  /** The detail under the list (the ticket chosen); it is drawn again only when the ticket or what is shown of it changes. */
  function pintarDetalle() {
    const caja = $("tk-detalle");
    const t = actual().tickets.find((x) => x.ticket === st.elegido);
    const firma = t ? `${st.carpeta}|${t.ticket}|${t.estado}|${t.ultima_actividad}|${t.respuestas}|${t.pendiente}|${(t.presupuestos || []).length}|${st.coordenada}` : `${st.carpeta}|nada`;
    if (firma === st.firmaDetalle && caja.innerHTML) return;
    st.firmaDetalle = firma;
    if (!t) { caja.innerHTML = esPresupuesto() ? '<p class="vacio">Elija un ticket de la lista para ver lo que el programa lee de él y hacer su presupuesto.</p>' : '<p class="vacio">Elija un ticket de la lista para ver lo que dice, con sus comentarios y notas. Doble clic: abrirlo en su pestaña.</p>'; return; }
    caja.innerHTML = htmlDetalle(t, false);
    pedirHistoriales(caja);
  }

  /** The ticket brings several coordinates: one budget for each, in the window of «Coordenadas masivas» with the ticket, the client and the comment already in it. */
  function todasLasCoordenadas() {
    const t = st.tickets.find((x) => x.ticket === st.elegido);
    if (!t || !st.ctx.masivas) return;
    const s = t.sugerencia, lugares = s.coordenadas || [];
    const cliente = (s.client_name || "").trim();
    const puntos = lugares.map((c, i) => {
      const [lat, lon] = String(c).split(",").map((x) => Number(x.trim()));
      return { n: i + 1, ticket: t.ticket, nombre: cliente ? `${cliente} ${i + 1}` : `Punto ${i + 1}`, codigo: s.client_code || "", texto: String(c), lat, lon, estado: "ok", motivo: "", sugerencia: null, incluir: true };
    });
    st.ctx.masivas({ nombre: `${t.ticket}_${(cliente || "ticket").replace(/[^\p{L}\p{N} _-]/gu, "").trim()}.txt`, puntos, comentario: t.comentario || "" });
  }

  function conectar() {
    $("tk-lista").addEventListener("click", (e) => {
      const fila = e.target.closest("[data-ticket]");
      if (!fila) return;
      st.elegido = fila.dataset.ticket; st.coordenada = 0; pintar();
    });
    $("tk-lista").addEventListener("dblclick", (e) => { const fila = e.target.closest("[data-ticket]"); if (fila) abrirPestana(fila.dataset.ticket); });     // the ticket in its own tab
    const alCambiar = (e) => { if (e.target.id === "tk-coordenada") st.coordenada = Number(e.target.value); };
    const alPulsar = (e) => {
      if (e.target.closest("[data-tk=pestana]")) { abrirPestana(st.elegido); return; }
      if (e.target.closest("[data-tk=volver]")) { activarPestana("lista"); return; }
      if (e.target.closest("[data-tk=todas]")) { todasLasCoordenadas(); return; }
      const bajar = e.target.closest("[data-tk=bajar]"), adjunto = e.target.closest("[data-tk=adjunto]");
      if (bajar || adjunto) {                                                           // a budget of this program (Excel / PDF) or a file of the ticket: the browser downloads it
        const boton = bajar || adjunto;
        boton.disabled = true;
        Promise.resolve(bajar ? st.ctx.api().guardar_como(bajar.dataset.clave, bajar.dataset.tipo) : st.ctx.api().ticket_adjunto(Number(adjunto.dataset.ticketId), Number(adjunto.dataset.adjuntoId)))
          .then((r) => { if (r && r.ok === false) st.ctx.aviso(r.error || "No se pudo bajar el archivo", "error"); })
          .catch((er) => st.ctx.aviso(`No se pudo bajar el archivo (${er})`, "error"))
          .finally(() => { boton.disabled = false; });
        return;
      }
      if (!e.target.closest("[data-tk=hacer]")) return;
      const t = st.tickets.find((x) => x.ticket === st.elegido);
      if (!t) return;
      const s = t.sugerencia;
      st.ctx.rellenar({ ...s, coordenada: (s.coordenadas || [])[st.coordenada] || "" });
    };
    ["tk-detalle", "tk-pagina"].forEach((id) => { $(id).addEventListener("change", alCambiar); $(id).addEventListener("click", alPulsar); });
    $("tk-pestanas").addEventListener("click", (e) => {
      const x = e.target.closest("[data-cerrar]"), p = e.target.closest("[data-pestana]");
      if (x) cerrarPestana(x.dataset.cerrar); else if (p) activarPestana(p.dataset.pestana);
    });
    $("tk-pestanas").addEventListener("auxclick", (e) => { const p = e.target.closest("[data-pestana]"); if (e.button === 1 && p && p.dataset.pestana !== "lista") { e.preventDefault(); cerrarPestana(p.dataset.pestana); } });   // middle click closes
    conectarDivisor();
    $("tk-recargar").addEventListener("click", recargar);
    document.querySelector(".tk-carpetas").addEventListener("click", (e) => { const b = e.target.closest("[data-carpeta]"); if (b) elegirCarpeta(b.dataset.carpeta); });
    $("tk-buscar-form").addEventListener("submit", (e) => { e.preventDefault(); buscar($("tk-buscar").value); });
    $("tk-estado-btn").addEventListener("click", (e) => { e.stopPropagation(); if ($("tk-estado-menu").hidden) abrirMenuEstado(); else cerrarMenuEstado(); });
    $("tk-estado-menu").addEventListener("click", (e) => { const o = e.target.closest("[data-estado]"); if (o) { cerrarMenuEstado(); filtrarPorEstado(o.dataset.estado); } });
    document.addEventListener("click", (e) => { if (!$("tk-estado-menu").hidden && !e.target.closest("#tk-estado-menu, #tk-estado-btn")) cerrarMenuEstado(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("tk-estado-menu").hidden) { cerrarMenuEstado(); $("tk-estado-btn").focus(); } });
    $("tk-buscar-quitar").addEventListener("click", quitarBusqueda);
  }

  /** The height of the list is changed by dragging the bar under it (or with the arrows); a double click puts it back. It is remembered. */
  function conectarDivisor() {
    const div = $("tk-divisor"), cuerpo = document.querySelector(".tk-cuerpo"), caja = document.querySelector(".tk-tabla-caja");
    const poner = (px) => {
      const v = Math.round(Math.max(90, Math.min(Math.max(90, cuerpo.clientHeight - 140), px)));
      cuerpo.style.setProperty("--tk-alto", `${v}px`);
      try { localStorage.setItem("tk_alto", String(v)); } catch (e) { /* without storage it is not remembered */ }
    };
    try { const guardado = Number(localStorage.getItem("tk_alto")); if (guardado >= 90) cuerpo.style.setProperty("--tk-alto", `${guardado}px`); } catch (e) { /* nothing saved */ }
    div.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      div.setPointerCapture(e.pointerId);
      const y0 = e.clientY, h0 = caja.getBoundingClientRect().height;
      div.classList.add("activo");
      const mover = (ev) => poner(h0 + ev.clientY - y0);
      const soltar = () => { div.classList.remove("activo"); div.removeEventListener("pointermove", mover); div.removeEventListener("pointerup", soltar); div.removeEventListener("pointercancel", soltar); };
      div.addEventListener("pointermove", mover); div.addEventListener("pointerup", soltar); div.addEventListener("pointercancel", soltar);
    });
    div.addEventListener("dblclick", () => { cuerpo.style.removeProperty("--tk-alto"); try { localStorage.removeItem("tk_alto"); } catch (e) { /* nothing saved */ } });
    div.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      e.preventDefault();
      poner(caja.getBoundingClientRect().height + (e.key === "ArrowDown" ? 24 : -24));
    });
  }

  let listo = false;
  function iniciar(ctx) {
    st.ctx = ctx;
    if (!listo) { listo = true; conectar(); }
    cargar();                                                                  // the badge of the menu counts the pending ones from the start
    setInterval(() => { if (!document.hidden) { cargar(); if (!esPresupuesto() && !esBusqueda() && !esIndicadores() && $("vista-tickets") && !$("vista-tickets").hidden) cargarCarpeta(st.carpeta);
      if (esIndicadores() && $("vista-tickets") && !$("vista-tickets").hidden) cargarPanel(); } }, 120000);
    setInterval(() => { if (!document.hidden && $("vista-tickets") && !$("vista-tickets").hidden) pintar(); }, 30000);          // «hace cuánto» keeps counting
  }

  window.Tickets = { iniciar, mostrar: () => {
    cargarEstados();
    const c = actual();
    if (!c.cargado || Date.now() - c.cargado > 30000) recargar(); else pintar();
  }, elegirCarpeta, _st: st,
  // opens a ticket by its number in this view (from «Ubicar corte → En vivo»: the Kayako ticket that confirms a cut)
  abrir: (numero) => {
    if (window.visor && window.visor.mostrarVista) window.visor.mostrarVista("tickets");
    if ($("tk-buscar")) $("tk-buscar").value = String(numero || "");
    buscar(numero);
  } };
})();
