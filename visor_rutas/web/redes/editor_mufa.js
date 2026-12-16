/* Editor de mufa (fase 4 del módulo de redes): una vista por mufa, solo lo que entra y sale de ella.
 *
 *   - Cada cable es una barra por buffer con sus hilos numerados en colores TIA-598 (1 azul,
 *     2 naranja, 3 verde, 4 café, 5 gris, 6 blanco, 7 rojo, 8 negro, 9 amarillo, 10 violeta,
 *     11 rosa, 12 aqua); con 8 hilos por buffer los colores se repiten cada 8. Los cables que
 *     llegan van a la izquierda y los que salen a la derecha, con el encabezado
 *     "Cable | origen | destino | hilos" y una caja «→ destino» (un clic: va a la mufa del otro extremo).
 *   - Conectar: arrastrar desde un hilo (círculo) o un puerto hasta otro hilo o puerto; la línea
 *     es ortogonal y del color del hilo. Splitters 1x2…1x32 (balanceados o 70/30…), conectores,
 *     estado de cada hilo (activo, fibra oscura, cliente de baja, reservado, dañado), notas.
 *   - Eliminar (Supr), alinear y distribuir (Ctrl+clic para elegir varios), deshacer/rehacer,
 *     zoom (rueda) y desplazamiento (arrastrar el fondo). Aplicar = guardar sin cerrar.
 *   - Migas de pan: Proyecto › Mufa A › Mufa B.
 * Guarda con Redes.llamar("guardar_mufa") (visor_rutas/redes/mufa.py), en una transacción.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => Redes.esc(v);
  const TIA = ["#1f5fd1", "#f28c28", "#2e9d4a", "#8b5a2b", "#8c8c8c", "#ffffff", "#e53935", "#111111", "#f7d117",
               "#7e3fbf", "#f06ba8", "#2ec4d6"];
  const TIA_NOMBRE = ["azul", "naranja", "verde", "café", "gris", "blanco", "rojo", "negro", "amarillo", "violeta", "rosa", "aqua"];
  const OSCUROS = new Set([0, 3, 6, 7, 9]);                   // white number on these colours
  const ESTADO = { activo: "Activo", oscura: "Fibra oscura", baja: "Cliente de baja", reservado: "Reservado", danado: "Dañado" };
  const FILA = 20, CABECERA = 78, SEPARA_BUFFER = 8, ANCHO_ETIQUETA = 200;
  const FILA_PLEGADA = 26;                                    // height of a closed buffer (and of the header row of an open one)
  const COLOR_HOVER = "#ffe14d";
  function leerPref(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function guardarPref(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* not remembered */ } }
  const COL_IZQ = 40, COL_CENTRO = 470, COL_DER = 880;

  const st = {
    datos: null, mufaId: null, migas: [], puedeEditar: false,
    cables: [], splitters: new Map(), conectores: new Map(), conexiones: new Map(), notas: new Map(), hilos: new Map(),
    borrados: { splitters: new Map(), conectores: new Map(), conexiones: new Map(), notas: new Map() },
    sucios: new Set(), temporal: 0, pilas: { deshacer: [], rehacer: [] },
    seleccion: [], stage: null, capa: null, capaLineas: null, puertos: new Map(), arrastre: null, quill: null,
    formulario: null, notaEditando: null, maximizado: false, colorPor: "hilo",
    animar: leerPref("mufa-animar") !== "0",                                                  // the light of the cables moves (green dashes run, red ones throb)
    luces: [], animacion: null,
    vistaHilos: leerPref("mufa-hilos") === "rectos" ? "rectos" : "sueltos",        // how the connections are drawn: «sueltos» (flowing waves, like loose cables; the default) or «rectos» (right-angled lines)
    plegados: new Set(),                                                              // buffers drawn closed («cableId:número de buffer»); remembered for each mufa
    hoverHilo: null,                                                                  // the fibre under the mouse: it and where it goes light up
  };
  const nuevoId = () => `n${++st.temporal}`;
  const esNuevo = (id) => typeof id === "string";
  const mensaje = (t, tipo) => (window.visor && window.visor.mensaje ? window.visor.mensaje(t, tipo) : null);
  const colorHilo = (c, n) => (n - 1) % c.hilos_por_buffer;          // TIA index of fibre n
  const bufferHilo = (c, n) => Math.floor((n - 1) / c.hilos_por_buffer);

  // ------------------------------------------------------------------ estado, deshacer
  function instantanea() {
    return JSON.stringify({
      cables: st.cables.map((c) => ({ id: c.id, x: c.x, y: c.y, movido: c.movido, espejo: !!c.espejo })),
      splitters: [...st.splitters.values()], conectores: [...st.conectores.values()], conexiones: [...st.conexiones.values()],
      notas: [...st.notas.values()], hilos: [...st.hilos.entries()], hiloClientes: [...st.hiloClientes.entries()], hiloSegmento: [...st.hiloSegmento.entries()], puertoClientes: [...st.puertoClientes.entries()], clientesMufa: [...st.clientesMufa.entries()],
      borrados: Object.fromEntries(Object.entries(st.borrados).map(([k, v]) => [k, [...v]])), sucios: [...st.sucios], temporal: st.temporal,
    });
  }
  function restaurar(t) {
    const s = JSON.parse(t);
    s.cables.forEach((p) => { const c = st.cables.find((x) => x.id === p.id); if (c) Object.assign(c, p); });
    st.splitters = new Map(s.splitters.map((x) => [x.id, x]));
    st.conectores = new Map(s.conectores.map((x) => [x.id, x]));
    st.conexiones = new Map(s.conexiones.map((x) => [x.id, x]));
    st.notas = new Map(s.notas.map((x) => [x.id, x]));
    st.hilos = new Map(s.hilos);
    st.hiloClientes = new Map(s.hiloClientes || []);
    st.hiloSegmento = new Map(s.hiloSegmento || []);
    st.puertoClientes = new Map(s.puertoClientes || []);
    st.clientesMufa = new Map(s.clientesMufa || []);
    st.borrados = Object.fromEntries(Object.entries(s.borrados).map(([k, v]) => [k, new Map(v)]));
    st.sucios = new Set(s.sucios);
    st.temporal = s.temporal;
  }
  function antesDeCambiar() {
    st.pilas.deshacer.push(instantanea());
    if (st.pilas.deshacer.length > 200) st.pilas.deshacer.shift();
    st.pilas.rehacer = [];
  }
  function deshacer() { if (!st.pilas.deshacer.length) return; st.pilas.rehacer.push(instantanea()); restaurar(st.pilas.deshacer.pop()); st.seleccion = []; dibujar(); }
  function rehacer() { if (!st.pilas.rehacer.length) return; st.pilas.deshacer.push(instantanea()); restaurar(st.pilas.rehacer.pop()); st.seleccion = []; dibujar(); }
  const nCambios = () => st.sucios.size + st.hilos.size + st.hiloClientes.size + st.hiloSegmento.size + st.puertoClientes.size + st.clientesMufa.size + Object.values(st.borrados).reduce((n, m) => n + m.size, 0)
    + st.cables.filter((c) => c.movido).length;

  /** The client of the fibre chosen (the one at its end, else the one on its segment), or null. */
  function clienteElegido() {
    const s = st.seleccion.length === 1 && st.seleccion[0].tipo === "hilo" ? st.seleccion[0] : null;
    return s ? clienteDeHilo(s.id) || clienteDeSegmento(s.id) : null;
  }
  function alternarBaja(k = clienteElegido()) {
    if (!k || !st.puedeEditar) return;
    antesDeCambiar();
    const baja = !infoCliente(k).baja;
    guardarInfoCliente(k, { baja });
    dibujar();
    mensaje(`${textoCliente(k) || k.id_servicio}: ${baja ? "dado de baja (se ve en celeste)" : "reactivado"}`, "ok");
  }

  function actualizarBarra() {
    const n = nCambios();
    const elegido = clienteElegido();
    if ($("mu-baja")) { $("mu-baja").disabled = !elegido || !st.puedeEditar; $("mu-baja").textContent = elegido && infoCliente(elegido).baja ? "Reactivar" : "Dar de baja"; }
    $("mu-cambios").textContent = n ? `${n} cambio${n === 1 ? "" : "s"} sin guardar` : "Guardado";
    $("mu-cambios").classList.toggle("pendiente", !!n);
    $("mu-aplicar").disabled = !n || !st.puedeEditar;
    $("mu-deshacer").disabled = !st.pilas.deshacer.length;
    $("mu-rehacer").disabled = !st.pilas.rehacer.length;
    const fibra = st.seleccion.length === 1 && st.seleccion[0].tipo === "hilo" ? st.seleccion[0] : null;
    $("mu-estado").disabled = !fibra || !st.puedeEditar;
    $("mu-trazar").disabled = !fibra || !window.Trazado;
    if (fibra) $("mu-estado").value = estadoHilo(fibra.id);
    $("mu-eliminar").disabled = !st.seleccion.some((s) => ["conexion", "splitter", "conector", "nota"].includes(s.tipo));
    const fusion = st.seleccion.length === 1 && st.seleccion[0].tipo === "conexion" && st.conexiones.get(st.seleccion[0].id);
    const esFusion = !!fusion && (fusion.a.hilo != null || fusion.b.hilo != null);
    $("mu-sangria").disabled = !esFusion || !st.puedeEditar;
    $("mu-sangria").classList.toggle("activo", esFusion && !!fusion.sangria);
    $("mu-sangria").textContent = esFusion && fusion.sangria ? "Quitar sangría" : "Sangría";
    const elegidas = st.seleccion.filter((x) => x.tipo === "conexion").map((x) => st.conexiones.get(x.id)).filter(Boolean);
    const sel = $("mu-tipo-conexion");
    if (sel) {
      const automaticas = elegidas.length > 0 && elegidas.every(porSplitter);      // their kind is the one of their splitter: nothing to choose
      sel.disabled = !elegidas.length || !st.puedeEditar || automaticas;
      const tipos = new Set(elegidas.map((x) => tipoDeConexion(x) || "empalme"));
      sel.options[0].textContent = automaticas ? "Automático (splitter)"
        : elegidas.length ? (tipos.size > 1 ? `${elegidas.length} conexiones: tipos distintos` : `${elegidas.length} conexión${elegidas.length === 1 ? "" : "es"} elegida${elegidas.length === 1 ? "" : "s"}`) : "— elija conexiones —";
      sel.value = !automaticas && elegidas.length && tipos.size === 1 ? [...tipos][0] : "";
    }
  }

  /** Sets the kind of a connection (a tap is also kept in its own flag, as before). */
  function ponerTipoConexion(x, tipo) {
    x.tipo = tipo === "empalme" ? null : tipo || null;
    x.sangria = x.tipo === "sangria";
    if (!esNuevo(x.id)) st.sucios.add(`conexiones:${x.id}`);
  }

  /** The kind chosen in «Tipo de conexión» goes to every chosen connection at once. */
  function cambiarTipoElegidas(tipo) {
    if (!tipo || !st.puedeEditar) return;
    const elegidas = st.seleccion.filter((x) => x.tipo === "conexion").map((x) => st.conexiones.get(x.id)).filter(Boolean);
    const validas = tipo === "sangria" ? elegidas.filter((x) => x.a.hilo != null || x.b.hilo != null) : elegidas.filter((x) => !porSplitter(x));
    if (!validas.length) {
      mensaje(tipo === "sangria" ? "La sangría es de un hilo: elija conexiones que tengan un hilo" : "Esas conexiones toman el tipo de su splitter", "error");
      actualizarBarra(); return;
    }
    antesDeCambiar();
    validas.forEach((x) => ponerTipoConexion(x, tipo));
    dibujar();
    actualizarBarra();
    const nombre = tipo === "empalme" ? "empalme normal" : TIPOS_CONEXION[tipo].texto.toLowerCase();
    const resto = elegidas.length - validas.length;
    mensaje(`${validas.length} conexión${validas.length === 1 ? "" : "es"} como ${nombre}${resto ? ` (${resto} se dejaron igual: ${tipo === "sangria" ? "no tienen hilo" : "toman el tipo de su splitter"})` : ""}`, "ok");
  }

  /** Sangría: the chosen fusion is the tap of its fibre (it continues AND feeds a client here); drawn in red. */
  function alternarSangria() {
    const s = st.seleccion[0], x = st.seleccion.length === 1 && s.tipo === "conexion" && st.conexiones.get(s.id);
    if (!x || (x.a.hilo == null && x.b.hilo == null) || !st.puedeEditar) return;
    antesDeCambiar();
    ponerTipoConexion(x, x.sangria ? null : "sangria");
    dibujar();
    mensaje(x.sangria ? "Marcada como sangría: el hilo sigue y además alimenta a un cliente aquí" : "Ya no es sangría", "ok");
  }

  // ------------------------------------------------------------------ datos
  function fibraPorId(id) {
    for (const c of st.cables) { const f = c.fibras.find((x) => x.id === id); if (f) return [c, f]; }
    return [null, null];
  }
  const estadoHilo = (id) => (st.hilos.get(id) || fibraPorId(id)[1] || {}).estado || "activo";
  /** The client that is on this fibre by itself (not through a splitter): what is waiting to be saved, else what is saved; null when there is none. */
  function clienteDeHilo(id) {
    const pendiente = st.hiloClientes.get(id);
    if (pendiente) return pendiente.quitar ? null : pendiente;
    return (fibraPorId(id)[1] || {}).cliente || null;
  }
  /** The client on the SEGMENT of this fibre (as the Visio draws it: an arrow from the client to the fibre number): what waits to be saved, else what is saved. */
  function clienteDeSegmento(id) {
    const pendiente = st.hiloSegmento.get(id);
    if (pendiente) return pendiente.quitar ? null : pendiente;
    return (fibraPorId(id)[1] || {}).cliente_segmento || null;
  }
  const textoCliente = (c) => (c ? [c.codigo_cliente, c.nombre].filter(Boolean).join(" · ") : "");

  function cargar(r) {
    st.datos = r;
    if ($("mu-grupo-nodo")) $("mu-grupo-nodo").hidden = r.mufa.tipo !== "nodo";                    // a node: its ODFs and OLTs
    st.puedeEditar = !!r.mufa.puede_editar;
    st.cables = r.cables.map((c) => ({ ...c, movido: false }));
    st.splitters = new Map(r.splitters.map((s) => [s.id, { ...s }]));
    st.conectores = new Map(r.conectores.map((k) => [k.id, { ...k }]));
    st.conexiones = new Map(r.conexiones.map((x) => [x.id, x]));
    st.notas = new Map(r.notas.map((n) => [n.id, n]));
    st.hilos = new Map();
    st.hiloClientes = new Map();
    st.hiloSegmento = new Map();                      // clients put on the segment of a fibre (key: the fibre) that wait to be saved
    st.puertoClientes = new Map();
    st.clientesMufa = new Map();                      // clients whose fibres / position changed and wait to be saved (key: claveCliente)
    st.borrados = { splitters: new Map(), conectores: new Map(), conexiones: new Map(), notas: new Map() };
    st.sucios = new Set();
    st.pilas = { deshacer: [], rehacer: [] };
    st.seleccion = [];
    distribuirFaltantes();
  }

  // + 36: the cable's destination box goes below its last fibre (each fibre row may carry its own box, 5.3)
  // a migrated cable may have an unknown count (hilos null): it is drawn without fibres
  const altoCable = (c) => {
    const n = c.hilos || 0, por = c.hilos_por_buffer || 1;
    let alto = CABECERA, buffers = 0;
    for (let b = 0; b * por < n; b++) { alto += estaPlegado(c, b) ? FILA_PLEGADA : FILA_PLEGADA + Math.min(por, n - b * por) * FILA; buffers++; }
    return alto + Math.max(0, buffers - 1) * SEPARA_BUFFER + 10 + 36;
  };
  const claveBuffer = (c, b) => `${c.id}:${b}`;
  const estaPlegado = (c, b) => st.plegados.has(claveBuffer(c, b));
  const bufferDe = (c, numero) => Math.floor((numero - 1) / (c.hilos_por_buffer || 1));
  const textoHilos = (c) => (c.hilos == null ? "hilos desconocidos" : `${c.hilos} hilos`);
  const altoSplitter = (s) => Math.max(36, s.salidas * 16 + 4);
  // label under the splitter: name (~17 characters per line), 01xNN, OLT and "depende de" (same estimate as migrar_visio_contenido.py)
  const altoEtiqueta = (s) => { const p = s.propiedades || {};
    return (Math.ceil((s.nombre || "").length / 17) + 1 + (p.olt || p.puerto_olt ? 1 : 0) + (p.depende_de ? 1 : 0)) * 14 + 6; };
  // where a migrated datum comes from (red existente, Visio)
  const FUENTE = { excel_anillos: "Excel de anillos", texto_diagrama: "texto del Visio", geometria_visio: "dibujo del Visio",
                   kmz: "KMZ", estimado: "estimado", usuario: "usuario" };
  const textoServicio = (p) => [p.codigo_cliente, p.nombre].filter(Boolean).join(" ");
  // plan §8: green = verified / Excel, blue = Visio text, orange = Visio drawing, grey dashed = estimated
  const COLOR_FUENTE = { usuario: "#0a9d57", excel_anillos: "#0a9d57", texto_diagrama: "#1f6feb", geometria_visio: "#f08c00",
                         kmz: "#1f6feb", estimado: "#9aa3ad" };

  /** Cables without a saved position: entering ones on the left, leaving ones on the right. */
  function distribuirFaltantes(todo = false) {
    const y = { entrada: 30, salida: 30 };
    st.cables.forEach((c) => {
      if (todo || c.x == null) {
        c.x = c.lado === "entrada" ? COL_IZQ : COL_DER;
        c.y = y[c.lado];
        if (todo) c.movido = true;
      }
      y[c.lado] = Math.max(y[c.lado], c.y + altoCable(c) + 30);
    });
    let ys = 40;
    [...st.splitters.values(), ...st.conectores.values()].forEach((o) => {
      if (todo) { o.x = COL_CENTRO; o.y = ys; st.sucios.add(`${o.salidas ? "splitters" : "conectores"}:${o.id}`); }
      ys = Math.max(ys, o.y + (o.salidas ? altoSplitter(o) + altoEtiqueta(o) + 40 : 60));
    });
  }

  // ------------------------------------------------------------------ dibujo
  function crearStage() {
    if (st.stage) return;
    const caja = $("mu-lienzo");
    st.stage = new Konva.Stage({ container: $("mu-konva"), width: caja.clientWidth, height: caja.clientHeight, draggable: true });
    st.fondo = new Konva.Layer({ listening: false });
    st.capaLineas = new Konva.Layer();
    st.capa = new Konva.Layer();
    st.stage.add(st.fondo, st.capaLineas, st.capa);
    st.stage.on("wheel", (e) => {
      e.evt.preventDefault();
      const viejo = st.stage.scaleX(), p = st.stage.getPointerPosition();
      const punto = { x: (p.x - st.stage.x()) / viejo, y: (p.y - st.stage.y()) / viejo };
      const nuevo = Math.max(0.15, Math.min(4, viejo * (e.evt.deltaY > 0 ? 1 / 1.12 : 1.12)));
      st.stage.scale({ x: nuevo, y: nuevo });
      st.stage.position({ x: p.x - punto.x * nuevo, y: p.y - punto.y * nuevo });
      pintarFondo(); moverNotas();
    });
    st.stage.on("dragmove", () => { pintarFondo(); moverNotas(); });
    st.stage.on("scaleXChange", () => { const k = st.stage.scaleX(); $("mu-zoom").textContent = `${Math.round(k * 100)} %`; });
    st.stage.on("click", (e) => { if (e.target === st.stage) { st.seleccion = []; ocultarMenu(); resaltar(); } });
    st.stage.on("pointermove mousemove touchmove", alMover);
    document.addEventListener("tema-cambiado", () => { if (st.datos && st.stage) { pintarFondo(); dibujar(); } });        // light / dark: the canvas draws again with the colours of the theme
    st.stage.on("pointerup mouseup touchend", alSoltar);
    // with a button held (about to drag something) no tooltip: it would cover where the pointer is going
    st.stage.on("pointerdown mousedown touchstart", () => { st.pulsado = true; tooltip(null); });
    window.addEventListener("mouseup", () => { st.pulsado = false; }, true);
    window.addEventListener("mouseup", cancelarArrastre);                              // released outside the canvas: the dashed line must not stay hanging
    // resized on the next frame, not inside the observer: resizing the canvas there can resize the box again («ResizeObserver loop» in the console)
    let marcoMedida = 0;
    new ResizeObserver(() => { cancelAnimationFrame(marcoMedida); marcoMedida = requestAnimationFrame(() => { medir(); pintarFondo(); }); }).observe(caja);
  }

  /** 20 px grid over the visible part of the canvas (in canvas coordinates). */
  function pintarFondo() {
    const s = st.stage.scaleX(), paso = 20;
    st.fondo.destroyChildren();
    if (paso * s >= 6) {
      const caja = $("mu-lienzo");
      const ancho = Math.max(st.stage.width(), caja.clientWidth), alto = Math.max(st.stage.height(), caja.clientHeight);
      const x0 = -st.stage.x() / s, y0 = -st.stage.y() / s, x1 = x0 + (ancho + 400) / s, y1 = y0 + (alto + 400) / s;
      st.fondo.add(new Konva.Shape({
        sceneFunc: (ctx) => {
          ctx.beginPath();
          for (let x = Math.floor(x0 / paso) * paso; x < x1; x += paso) { ctx.moveTo(x, y0); ctx.lineTo(x, y1); }
          for (let y = Math.floor(y0 / paso) * paso; y < y1; y += paso) { ctx.moveTo(x0, y); ctx.lineTo(x1, y); }
          ctx.strokeStyle = Redes.paleta().rejilla; ctx.lineWidth = 1 / s; ctx.stroke();
        },
      }));
    }
    st.fondo.batchDraw();
  }

  function dibujar() {
    st.capa.destroyChildren();
    st.puertos.clear();
    st.gemelos = Redes.gemelos(st.cables.filter((c) => c.otro && c.clase !== "acometida"), (c) => [st.datos.mufa.id, c.otro.id]);
    st.cables.forEach(dibujarCable);
    st.splitters.forEach(dibujarSplitter);
    st.conectores.forEach(dibujarConector);
    dibujarNodo();
    dibujarClientes();
    dibujarConexiones();
    dibujarNotas();
    resaltar();
    pintarPaleta();
    st.capa.draw();             // synchronous: the hit graph must match the new shapes before the next click
    pintarResumen();
  }

  const seleccionado = (tipo, id) => st.seleccion.some((s) => s.tipo === tipo && s.id === id);
  /** Fibres / connections of the open trace (phase 5), highlighted in yellow. */
  const trazado = () => (window.Trazado && window.Trazado.actual) || null;
  const enTrazado = (tipo, id) => { const t = trazado(); return !!t && t[tipo].includes(id); };

  function registrarPuerto(clave, grupo, dx, dy, ref, salida, color) {
    st.puertos.set(clave, { grupo, dx, dy, ref, salida, color });
  }
  const posicion = (clave) => {
    const p = st.puertos.get(clave);
    return p ? { x: p.grupo.x() + p.dx, y: p.grupo.y() + p.dy, salida: p.salida } : null;
  };

  /** Which side the connection points of the cable are on: by default those of the cables that arrive are on the right of the box and those of the ones that leave
   *  on the left (`izq`: labels on the left, points on the right); the person can pass them to the other side (`espejo`) to connect them with the fibres of other mufas. */
  const izqDe = (c) => (c.lado === "entrada") !== !!c.espejo;
  const ANCHO_ACO = 150;
  const esAco = (c) => c.clase === "acometida";
  const ACORTE = 22;                                                      // the stretch between the numbered circle and the bar «Hilo N» is half as long: the cable is that much narrower
  const anchoMarco = (c) => (esAco(c) ? ANCHO_ACO : ANCHO_ETIQUETA + 74 - ACORTE);

  /** The button of a cable box that passes its connection points to the other side. */
  function botonEspejo(g, c, derecha) {
    const b = new Konva.Group({ x: derecha - 28, y: 8, name: "espejo" });                    // in the coloured band of the head
    b.add(new Konva.Rect({ width: 22, height: 18, fill: "rgba(255,255,255,.22)", stroke: "rgba(255,255,255,.75)", cornerRadius: 4 }));
    b.add(new Konva.Text({ x: 0, y: 2, width: 22, align: "center", text: "⇄", fontSize: 13, fill: "#fff", listening: false }));
    b.on("click tap", (e) => { e.cancelBubble = true; invertirLado(c); });
    b.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; tooltip("Pasar los puntos de conexión de este cable al otro lado de la caja"); });
    b.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    g.add(b);
  }

  function invertirLado(c) {
    if (!st.puedeEditar) return;
    antesDeCambiar();
    c.espejo = !c.espejo;
    c.movido = true;                                                // it is saved with the position of the cable
    dibujar();
    actualizarBarra();
  }

  /** The head of the card of an acometida: its sign (a cable with a plug), «Acometida» and its name. */
  function cabeceraAcometida(g, c, izq) {
    const x0 = izq ? 2 : -6;
    const signo = new Konva.Group({ x: x0 + 14, y: 16, listening: false });
    signo.add(new Konva.Circle({ radius: 13, fill: "#d8f3e0", stroke: "#2e9d4a", strokeWidth: 2 }));
    signo.add(new Konva.Line({ points: [-8, 0, -3, 0], stroke: "#14532d", strokeWidth: 2, lineCap: "round" }));
    signo.add(new Konva.Rect({ x: -3, y: -5, width: 7, height: 10, fill: "#fff", stroke: "#14532d", strokeWidth: 1.5, cornerRadius: 2 }));
    signo.add(new Konva.Line({ points: [4, -2.5, 8, -2.5, 4, 2.5, 8, 2.5], stroke: "#14532d", strokeWidth: 1.5, lineCap: "round" }));
    g.add(signo);
    g.add(new Konva.Text({ x: x0 + 34, y: 2, width: ANCHO_ACO - 50, text: "Acometida", fontSize: 13, fontStyle: "bold", fill: "#14532d", listening: false }));
    g.add(new Konva.Text({ x: x0 + 34, y: 19, width: ANCHO_ACO - 50, text: c.nombre, fontSize: 10.5, fill: Redes.paleta().texto, wrap: "none", ellipsis: true, name: "cabecera" }));
    g.add(new Konva.Text({ x: x0, y: 52, width: ANCHO_ACO - 14, text: `${c.hilos ?? "?"} hilos · ${c.tipo}${st.puedeEditar ? " · doble clic: abrir" : ""}`, fontSize: 10, fill: Redes.paleta().suave, name: "cabecera" }));
  }

  /** «mufa abierta – mufa del otro extremo»: the name of a cable inside the mufa editor (the real name of the cable is in its tooltip and in its settings). */
  /** "open mufa – mufa at the other end"; when two cables join the same two mufas with different sizes the size is added ("· 24 h"); with the same size the colour tells them apart. */
  const gemelo = (c) => (st.gemelos && st.gemelos.get(c.id)) || { indice: 0, juntos: 1, tamanos: false };
  const nombreCorto = (c) => `${st.datos.mufa.nombre} – ${c.otro.nombre}${gemelo(c).juntos > 1 && gemelo(c).tamanos ? ` · ${c.hilos || "?"} h` : ""}`;

  /** The head of a cable card: a band of the colour of the cable with the sign of the mufa (the one of the zone schema) and the short name; under it a divider
   *  line, and then the buffers and fibres on another background. */
  function cabeceraCable(g, c, mx, aw) {
    const P = Redes.paleta();
    g.add(new Konva.Rect({ x: mx, y: -6, width: aw, height: 46, fill: Redes.colorCable(c, gemelo(c).indice), cornerRadius: [6, 6, 0, 0], name: "cabecera" }));
    g.add(new Konva.Rect({ x: mx, y: -6, width: aw, height: 46, fill: "rgba(0,0,0,.18)", cornerRadius: [6, 6, 0, 0], listening: false }));         // darkens the band so the white text reads on any colour
    g.add(new Konva.Path({ x: mx + 10, y: 5, scaleX: 22 / 24, scaleY: 22 / 24, data: Redes.simboloDe(st.datos.mufa), stroke: "#fff", strokeWidth: 1.9, lineCap: "round", lineJoin: "round", listening: false }));
    g.add(new Konva.Text({ x: mx + 40, y: -3, width: aw - 40 - 36, height: 40, text: nombreCorto(c), fontSize: 13, fontStyle: "bold", fill: "#fff", wrap: "word", ellipsis: true,
                           lineHeight: 1.15, verticalAlign: "middle", name: "cabecera" }));
    g.add(new Konva.Line({ points: [mx + 8, 66, mx + aw - 8, 66], stroke: P.divisor, strokeWidth: 1, listening: false }));                       // the divider: head above, buffers below
  }

  function dibujarCable(c) {
    const izq = izqDe(c);
    const g = new Konva.Group({ x: c.x, y: c.y, draggable: st.puedeEditar, name: "cable" });
    g.setAttr("obj", { tipo: "cable", id: c.id });
    const alto = altoCable(c);
    const aco = esAco(c);                                               // an acometida: a small card with its fibres, like a client with several fibres
    const barraX = aco ? (izq ? 70 : 46) : (izq ? ANCHO_ETIQUETA : 46);
    const circuloX = aco ? (izq ? 110 : 8) : (izq ? ANCHO_ETIQUETA + 10 + 30 - ACORTE : 8);
    const etiquetaX = izq ? 0 : aco ? 60 : 60 - ACORTE;
    const P = Redes.paleta();
    g.add(new Konva.Rect({ x: izq ? -6 : -14, y: -6, width: anchoMarco(c), height: alto + 6, fill: aco ? P.acometida : P.tarjeta, stroke: aco ? "#2e9d4a" : P.borde,
                           strokeWidth: aco ? 1.6 : 1, cornerRadius: 6, shadowColor: "#000", shadowOpacity: 0.08, shadowBlur: 6, name: "marco" }));
    if (aco) cabeceraAcometida(g, c, izq);
    if (!aco) cabeceraCable(g, c, izq ? -6 : -14, anchoMarco(c));
    const tipo = (c.hilos == null ? `${c.tipo} · hilos desconocidos` : `${c.tipo} · ${c.hilos} hilos (${c.hilos_por_buffer}/buffer)`)
      + (st.puedeEditar ? "  ✎" : "");
    const lineaTipo = new Konva.Text({ x: etiquetaX, y: 45, width: ANCHO_ETIQUETA - 10, text: tipo, fontSize: 11,
                                       fill: st.puedeEditar ? P.enlace : P.suave, name: st.puedeEditar ? "config-cable" : "cabecera" });
    if (st.puedeEditar) {                              // plan §8: change the configuration (6x4 <-> 12x2…) or set an unknown count
      lineaTipo.on("click", (e) => { e.cancelBubble = true; abrirConfigCable(c); });
      lineaTipo.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; tooltip("Cambiar la configuración del cable"); });
      lineaTipo.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    }
    if (!aco) g.add(lineaTipo);
    if (st.puedeEditar) botonEspejo(g, c, (izq ? -6 : -14) + anchoMarco(c));
    // button under the body of the cable: one click goes to the mufa at its other end (the connection made in the zone schema)
    const caja = new Konva.Group({ x: etiquetaX, y: alto - 34, name: "destino" });
    const flecha = izq ? `← Ir a ${c.otro.nombre}` : `→ Ir a ${c.otro.nombre}`;
    const navegable = ["mufa", "nodo", "odf"].includes(c.otro.tipo);
    if (aco) {                                                          // an acometida: «Abrir» (name, connect to a mufa, delete) instead of «Ir a»
      const ab = new Konva.Group({ x: izq ? 0 : 0, y: alto - 34, name: "destino" });
      ab.add(new Konva.Rect({ width: ANCHO_ACO - 30, height: 26, fill: "#e6f6ea", stroke: "#2e9d4a", cornerRadius: 4 }));
      ab.add(new Konva.Text({ x: 6, y: 7, width: ANCHO_ACO - 42, text: navegable ? `→ ${c.otro.nombre}` : "Abrir la acometida", fontSize: 12, fill: "#14532d", ellipsis: true, wrap: "none" }));
      ab.on("click tap", (e) => { e.cancelBubble = true; if (navegable) navegar(c.otro); else abrirAcometida(c); });
      ab.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; tooltip(navegable ? `Clic: ir a ${esc(c.otro.nombre)}` : "Clic: abrir la acometida (nombre, conectarla a una mufa, eliminarla)"); });
      ab.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
      g.add(ab);
    }
    caja.add(new Konva.Rect({ width: ANCHO_ETIQUETA - 14, height: 26, fill: navegable ? P.boton : P.neutro, stroke: navegable ? P.botonBorde : P.borde,
                              cornerRadius: 4 }));
    caja.add(new Konva.Text({ x: 6, y: 7, width: ANCHO_ETIQUETA - 24, text: flecha, fontSize: 12, fill: navegable ? P.enlace : P.suave,
                              ellipsis: true, wrap: "none" }));
    if (!aco) caja.on("click tap", (e) => { e.cancelBubble = true; if (navegable) navegar(c.otro); else seleccionar({ tipo: "cable", id: c.id }); });
    caja.on("mouseenter", () => { st.stage.container().style.cursor = navegable ? "pointer" : "default";
                                  tooltip(navegable ? `Clic: ir a ${esc(c.otro.nombre)} (${izq ? "desde donde llega este cable" : "hacia donde va este cable"})` : `${esc(c.otro.nombre)} (${esc(c.otro.tipo)})`); });
    caja.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    if (!aco) g.add(caja);
    if (aco) g.on("dblclick dbltap", (e) => { if (e.target.name() !== "puerto" && st.puedeEditar) abrirAcometida(c); });
    // buffers and fibres (a buffer can be closed: one row with its summary; its fibres keep their connections, which end at the circle of that row)
    let y = CABECERA;
    for (let b = 0; b * c.hilos_por_buffer < (c.hilos || 0); b++) {
      const n = Math.min(c.hilos_por_buffer, c.hilos - b * c.hilos_por_buffer);
      const plegado = estaPlegado(c, b);
      const alto = plegado ? FILA_PLEGADA : FILA_PLEGADA + n * FILA;          // the header row (always there) + the fibres of an open buffer
      const fibrasDelBuffer = [];
      for (let i = 0; i < n; i++) {
        const numero = b * c.hilos_por_buffer + i + 1;
        const f = c.fibras.find((x) => x.numero === numero);
        if (f) fibrasDelBuffer.push([f, i]);
      }
      dibujarTubo(g, c, b, n, fibrasDelBuffer.map(([f]) => f), y, alto, plegado, barraX, circuloX, etiquetaX, izq);
      if (plegado) {
        dibujarBufferPlegado(g, c, b, n, fibrasDelBuffer.map(([f]) => f), y, etiquetaX, izq);
      } else {
        fibrasDelBuffer.forEach(([f, i]) => dibujarFibra(g, c, f, barraX, circuloX, y + FILA_PLEGADA + i * FILA + 4, izq));
      }
      y += alto + SEPARA_BUFFER;
    }
    g.on("dragstart", () => antesDeCambiar());
    g.on("dragmove", () => { c.x = g.x(); c.y = g.y(); programarConexiones(); });
    g.on("dragend", () => { c.movido = true; actualizarBarra(); setTimeout(dibujar, 0); });   // the clients without a place of their own go with the cable
    g.on("click", (e) => { if (e.target.name() !== "puerto") seleccionar({ tipo: "cable", id: c.id }, e.evt.ctrlKey); });
    // the cable tooltip (5.1): only over its title (not over the frame or the bars, where the pointer goes to choose a fibre), and after a short pause
    const delCable = (e) => ["cabecera"].includes(e.target.name());
    let espera = 0;
    g.on("mouseover", (e) => { if (delCable(e) && !st.arrastre) { clearTimeout(espera); espera = setTimeout(() => { if (!st.arrastre) tooltip(htmlCable(c)); }, 450); } });
    g.on("mouseout", (e) => { if (delCable(e)) { clearTimeout(espera); tooltip(null); } });
    g.on("dragstart", () => { clearTimeout(espera); tooltip(null); });
    st.capa.add(g);
  }

  /** The client on the SEGMENT of a fibre, as the Visio draws it (an arrow from the client to the number of the fibre): a small house on the line of the fibre with its code
   *  over it. The client at the END of the fibre (where it goes to the client) is the other kind and keeps being drawn after the circle. */
  function marcaDeSegmento(g, f, mx, cy) {
    const k = clienteDeSegmento(f.id);
    if (!k) return;
    const marca = new Konva.Group({ x: mx, y: cy, name: "cliente-segmento" });
    const baja = infoCliente(k).baja;
    marca.add(new Konva.Circle({ radius: 7, fill: baja ? "#d6f0ff" : "#d8f3e0", stroke: baja ? COLOR_BAJA : "#2e9d4a", strokeWidth: 1.5 }));
    marca.add(new Konva.Line({ points: [-3.6, 3.6, -3.6, -0.4, 0, -4, 3.6, -0.4, 3.6, 3.6], closed: true, fill: "#fff", stroke: "#14532d", strokeWidth: 0.9, lineJoin: "round", listening: false }));
    marca.add(new Konva.Text({ x: -22, y: -18, width: 44, align: "center", text: k.codigo_cliente || (k.nombre || k.id_servicio || "").slice(0, 8), fontSize: 8, fontStyle: "bold", fill: "#14532d", listening: false }));
    const lugar = { hilo: f.id, segmento: true };
    marca.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); });
    marca.on("dblclick dbltap", (e) => { e.cancelBubble = true; if (st.puedeEditar) abrirClienteHilo(lugar); });
    marca.on("contextmenu", (e) => { e.evt.preventDefault(); e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); const [c, fb] = fibraPorId(f.id); menuHilo(e.evt, fb); });
    marca.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; tooltip(`<div class="mu-tt-titulo">Cliente en el segmento del hilo</div><div><b>${esc(textoCliente(k))}</b>${k.id_servicio ? ` · ${esc(k.id_servicio)}` : ""}</div>${st.puedeEditar ? '<div class="mu-tt-sec">Doble clic: cambiarlo · clic derecho: quitarlo</div>' : ""}`); });
    marca.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    g.add(marca);
  }

  // ------------------------------------------------------------------ buffer: un tubo con volumen y una cabecera igual abierto o cerrado
  const mezclar = (hex, con, k) => {                                      // hex mixed with `con` («#ffffff» / «#000000») by k (0..1)
    const n = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
    const a = n(hex), b = n(con);
    return "#" + a.map((v, i) => Math.round(v + (b[i] - v) * k).toString(16).padStart(2, "0")).join("");
  };
  const esClaro = (hex) => { const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)); return r * 0.299 + g * 0.587 + b * 0.114 > 150; };
  const CONTORNO = "#262626";

  /** The header of the buffer: a horizontal pill «▾ Buffer 2 · 8 hilos» with the colour of the buffer, open or closed (there is no vertical tube any more: the fibres of an open buffer are
   *  horizontal bars under it, each one «Hilo N»). A click on the pill closes / opens the buffer. */
  function dibujarTubo(g, c, b, n, fibras, y, alto, plegado, barraX, circuloX, etiquetaX, izq) {
    const color = TIA[b % 12];
    const conectados = fibras.filter((f) => ocupado(`h:${f.id}`)).length;
    const alternar = (e) => { e.cancelBubble = true; alternarBuffer(c, b); };
    // the header pill, on the label side
    const largo = ANCHO_ETIQUETA - 22, px = izq ? ANCHO_ETIQUETA - 6 - largo : etiquetaX, py = y - 6 + 3;
    const pastilla = new Konva.Group({ x: px, y: py, name: "cabecera-buffer" });
    pastilla.add(new Konva.Rect({ width: largo, height: FILA_PLEGADA - 6, cornerRadius: 10, fill: plegado ? Redes.paleta().plegada : Redes.paleta().pastilla, stroke: plegado ? Redes.paleta().plegadaBorde : Redes.paleta().pastillaBorde, strokeWidth: 1 }));
    pastilla.add(new Konva.Circle({ x: izq ? largo - 11 : 11, y: (FILA_PLEGADA - 6) / 2, radius: 4.5, fill: color, stroke: CONTORNO, strokeWidth: 1.1, listening: false }));          // the colour of the buffer
    pastilla.add(new Konva.Text({ x: izq ? 8 : 22, y: 4.5, width: largo - 32, align: izq ? "right" : "left", fontSize: 11, fontStyle: "bold", fill: Redes.paleta().enlace, wrap: "none", ellipsis: true,
                                  text: `${plegado ? "▸" : "▾"} Buffer ${b + 1} · ${n} hilos` }));
    pastilla.on("mouseenter", () => tooltip(`<div class="mu-tt-titulo">Buffer ${b + 1}</div><div>${n} hilos · ${conectados} conectados</div><div class="mu-tt-sec">Clic: ${plegado ? "abrir" : "cerrar"} el buffer</div>`));
    pastilla.on("mouseleave", () => tooltip(null));
    pastilla.on("click tap", alternar);
    pastilla.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; });
    pastilla.on("mouseleave", () => { st.stage.container().style.cursor = ""; });
    g.add(pastilla);
  }

  /** The destinations of the connections of a fibre, as keys: the other cable AND buffer when the other end is a fibre («cableId:buffer»), the port itself when it is a splitter or connector. */
  function destinosDe(f) {
    const claves = [];
    st.conexiones.forEach((x) => {
      const otro = x.a.hilo === f.id ? x.b : x.b.hilo === f.id ? x.a : null;
      if (!otro) return;
      if (otro.hilo != null) { const [oc, of] = fibraPorId(otro.hilo); claves.push(oc ? `${oc.id}:${bufferDe(oc, of.numero)}` : `h:${otro.hilo}`); }
      else claves.push(claveDe(otro));
    });
    return claves;
  }

  /** The closed end of a connection between two fibres: «cableId:buffer» of the closed buffer of each end ("" when that end is in an open buffer). */
  function extremoPlegado(ref) {
    if (ref.hilo == null) return "";
    const [c, f] = fibraPorId(ref.hilo);
    return c && f && estaPlegado(c, bufferDe(c, f.numero)) ? `${c.id}:${bufferDe(c, f.numero)}` : "";
  }

  /** A closed buffer is only its header pill («▸ Buffer 1 · 8 hilos»): no tube, no ribbon, no counter. What leaves it is ONE cable (one line, with the colour of the buffer) toward each
   *  buffer it is connected to: eight fibres going to the same buffer are one line, two destinations are two lines. The fibres share the point of their line; they cannot be joined from here:
   *  the buffer is opened (a click on the pill) when a fibre has to be joined. */
  function dibujarBufferPlegado(g, c, b, n, fibras, y, etiquetaX, izq) {
    const largo = ANCHO_ETIQUETA - 22, px = izq ? ANCHO_ETIQUETA - 6 - largo : etiquetaX;
    const borde = izq ? px + largo : px, centro = y - 6 + 3 + (FILA_PLEGADA - 6) / 2;       // the edge of the pill facing the connections, and its middle
    const conectadas = fibras.filter((f) => ocupado(`h:${f.id}`));
    const porDestino = new Map();                                             // destination key -> fibres that go there
    conectadas.forEach((f) => destinosDe(f).forEach((k) => { if (!porDestino.has(k)) porDestino.set(k, []); if (!porDestino.get(k).includes(f)) porDestino.get(k).push(f); }));
    const claves = [...porDestino.keys()];
    const paso = claves.length > 1 ? Math.min(10, (FILA_PLEGADA - 8) / (claves.length - 1)) : 0;
    const salida = izq ? 1 : -1;
    const marcoX = izq ? -6 + anchoMarco(c) : -14;                         // the frame of the cable is drawn over the lines: its last stretch is drawn here, over the frame, up to the pill
    const yDe = (k) => centro + (claves.indexOf(k) - (claves.length - 1) / 2) * paso;
    claves.forEach((k) => {
      const grupo = porDestino.get(k);
      const color = grupo.length > 1 ? TIA[b % 12] : TIA[colorHilo(c, grupo[0].numero)];       // a cable of the buffer, or the colour of its only fibre
      const cola = [marcoX, yDe(k), borde, yDe(k)];
      if (color.toLowerCase() === "#ffffff") g.add(new Konva.Line({ points: cola, stroke: CONTORNO, strokeWidth: 6, opacity: 0.55, lineCap: "round", listening: false, name: "cola-ola" }));
      g.add(new Konva.Line({ points: cola, stroke: color, strokeWidth: grupo.length > 1 ? 4 : 3, lineCap: "round", listening: false, name: "cola-ola" }));
    });
    fibras.forEach((f) => {
      const propios = destinosDe(f), color = TIA[colorHilo(c, f.numero)];
      const y1 = propios.length ? yDe(propios[0]) : centro, y2 = propios.length > 1 ? yDe(propios[1]) : y1;
      registrarPuerto(`h:${f.id}`, g, borde, y1, { hilo: f.id }, salida, color);
      registrarPuerto(`h:${f.id}:2`, g, borde, y2, { hilo: f.id }, salida, color);
    });
  }

  function guardarPlegados() { guardarPref(`mufa-plegados:${st.mufaId}`, JSON.stringify([...st.plegados])); }
  function cargarPlegados() {
    let lista = [];
    try { lista = JSON.parse(leerPref(`mufa-plegados:${st.mufaId}`) || "[]"); } catch (e) { lista = []; }
    st.plegados = new Set(Array.isArray(lista) ? lista.filter((x) => typeof x === "string") : []);
  }
  function alternarBuffer(c, b) {
    const k = claveBuffer(c, b);
    if (st.plegados.has(k)) st.plegados.delete(k); else st.plegados.add(k);
    guardarPlegados();
    dibujar();
  }
  /** Close every buffer of every cable (a mufa with many fibres fits on the screen), or open them all. */
  function plegarTodos(plegar) {
    st.plegados = new Set();
    if (plegar) st.cables.filter((c) => !esAco(c)).forEach((c) => { for (let b = 0; b * c.hilos_por_buffer < (c.hilos || 0); b++) st.plegados.add(claveBuffer(c, b)); });
    guardarPlegados();
    dibujar();
  }
  /** The buffer of a fibre is opened when that fibre is chosen from somewhere else (a search, a trace, a list). */
  function abrirBufferDe(hiloId) {
    const [c, f] = fibraPorId(hiloId);
    if (!c || !f || !estaPlegado(c, bufferDe(c, f.numero))) return false;
    st.plegados.delete(claveBuffer(c, bufferDe(c, f.numero)));
    guardarPlegados();
    return true;
  }

  // ------------------------------------------------------------------ hilos: el que está bajo el mouse y a dónde va se iluminan
  const enHover = (hilo) => hilo != null && st.hoverHilo != null && (hilo === st.hoverHilo || hilosVecinos(st.hoverHilo).has(hilo));
  function hilosVecinos(id) {
    const r = new Set();
    st.conexiones.forEach((x) => { if (x.a.hilo === id && x.b.hilo != null) r.add(x.b.hilo); if (x.b.hilo === id && x.a.hilo != null) r.add(x.a.hilo); });
    return r;
  }
  let hoverPendiente = 0;
  function pasarSobreHilo(id) {
    if (st.hoverHilo === id || st.arrastre) return;                // no highlight changes (and redraws) while dragging a connection
    st.hoverHilo = id;
    if (!hoverPendiente) hoverPendiente = requestAnimationFrame(() => { hoverPendiente = 0; resaltar(); });
  }

  function dibujarFibra(g, c, f, barraX, cx, cy, izq) {
    const idx = colorHilo(c, f.numero);
    const estado = estadoHilo(f.id);
    const desde = izq ? ANCHO_ETIQUETA - 6 : etiquetaDe(c), hasta = izq ? cx - 8 : cx + 8;          // from the edge of the bar «Hilo N» to its circle
    const opacidad = estado === "oscura" ? 0.5 : 1;
    g.add(new Konva.Line({ points: [desde, cy, hasta, cy], stroke: CONTORNO, strokeWidth: 5.2, opacity: 0.4 * opacidad, lineCap: "round", listening: false, name: "fibra-borde" }));      // a white fibre is seen
    const tallo = new Konva.Line({ points: [desde, cy, hasta, cy], stroke: TIA[idx], strokeWidth: 3, dash: estado === "oscura" ? [4, 3] : null, opacity: opacidad, hitStrokeWidth: 8, name: "fibra" });
    tallo.setAttr("hilo", f.id);
    tallo.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; pasarSobreHilo(f.id); tooltip(htmlFibra(c, f)); });
    tallo.on("mouseleave", () => { st.stage.container().style.cursor = ""; pasarSobreHilo(null); tooltip(null); });
    tallo.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); });
    g.add(tallo);
    // free at the tip: not connected here, with no client on it and nothing connected at the far end: a light-blue ring
    const libre = estado === "activo" && !ocupado(`h:${f.id}`) && !clienteDeHilo(f.id) && !clienteDeSegmento(f.id) && !(f.lejos && !/sin conectar/i.test(f.lejos));
    const circulo = new Konva.Circle({
      x: cx, y: cy, radius: 8, fill: estado === "oscura" ? "#d4d7dc" : TIA[idx],
      stroke: estado === "baja" ? "#e53935" : estado === "reservado" ? "#1f6feb" : estado === "danado" ? "#b00020" : libre ? COLOR_LIBRE : "#333",
      strokeWidth: ["baja", "reservado", "danado"].includes(estado) || libre ? 3 : 1, dash: estado === "baja" ? [3, 2] : null, name: "puerto",
    });
    const clave = `h:${f.id}`;
    circulo.setAttr("puerto", clave);
    g.add(circulo);
    marcaDeSegmento(g, f, (desde + hasta) / 2, cy);
    g.add(new Konva.Text({ x: cx - 8, y: cy - 5, width: 16, align: "center", text: String(f.numero), fontSize: 9, listening: false,
                           fill: OSCUROS.has(idx) && estado !== "oscura" ? "#fff" : "#111" }));
    if (estado === "danado") g.add(new Konva.Line({ points: [cx - 5, cy - 5, cx + 5, cy + 5, cx, cy, cx + 5, cy - 5, cx - 5, cy + 5],
                                                     stroke: "#fff", strokeWidth: 2, listening: false }));
    registrarPuerto(clave, g, cx + (izq ? 8 : -8), cy, { hilo: f.id }, izq ? 1 : -1, TIA[idx]);
    eventosPuerto(circulo, clave);
    if (st.conexiones.size && [...st.conexiones.values()].filter((x) => x.a.hilo === f.id || x.b.hilo === f.id).length >= 2) {
      // a tapped fibre (sangría): the same fibre has its second end on the other side of the cable box, with its own circle and number
      const ox = izq ? -6 : ANCHO_ETIQUETA + 60 - ACORTE, clave2 = `${clave}:2`;
      circulo.stroke("#e11d1d"); circulo.strokeWidth(3);
      g.add(new Konva.Line({ points: izq ? [ox, cy, desde - 4, cy] : [ox, cy, desde + 4, cy], stroke: "#e11d1d", strokeWidth: 1.5, dash: [3, 3], listening: false }));
      const segundo = new Konva.Circle({ x: ox, y: cy, radius: 8, fill: TIA[idx], stroke: "#e11d1d", strokeWidth: 3, name: "puerto" });
      segundo.setAttr("puerto", clave2);
      g.add(segundo);
      g.add(new Konva.Text({ x: ox - 8, y: cy - 5, width: 16, align: "center", text: String(f.numero), fontSize: 9, listening: false, fill: OSCUROS.has(idx) ? "#fff" : "#111" }));
      registrarPuerto(clave2, g, ox + (izq ? -8 : 8), cy, { hilo: f.id }, izq ? -1 : 1, TIA[idx]);
      eventosPuerto(segundo, clave2);
      segundo.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); });
      segundo.on("mouseenter", () => tooltip(`<div class="mu-tt-titulo">Hilo ${f.numero}: sangría</div><div>Segunda punta del mismo hilo</div>`));
      segundo.on("mouseleave", () => tooltip(null));
    }
    circulo.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); });
    circulo.on("contextmenu", (e) => { e.evt.preventDefault(); e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); menuHilo(e.evt, f); });
    circulo.on("mouseenter", () => { pasarSobreHilo(f.id); tooltip(htmlFibra(c, f)); });
    circulo.on("mouseleave", () => { pasarSobreHilo(null); tooltip(null); });
    if (!esAco(c)) cajaDestinoHilo(g, c, f, cy, izq, idx, estado);
  }

  // ------------------------------------------------------------------ clientes: tarjetas con sus hilos
  // A client with ONE fibre (the default) is drawn as always: the house icon with its code, joined by a straight line to its fibre or splitter output.
  // A client with several fibres is drawn ONCE as a small card (like a very small mufa): the house icon, its code, and one little circle for each of its fibres. Each fibre of the client is joined by a line to the place where it arrives: a fibre of the mufa's cables or an output of a
  // splitter. So one client can be on different places (its fibre 1 on a fibre of the mufa, its fibre 2 on a splitter output: the tap of a client to another).
  // A card can be dragged anywhere (its position is saved); a circle of it dragged onto another fibre or output moves that fibre of the client there.
  // A single icon only slides along its straight line (to stretch it; the length is saved) and always stays on the side away from the cable box; the ones on neighbouring
  // fibres go in cascade by themselves, each one longer than the one before.
  const TARJ_CAB = 28, TARJ_FILA = 16, TARJ_ANCHO = 86, TARJ_SOLA = 38;
  const LARGO_SOLO = 44, PASO_CASCADA = 34;           // single client: shortest line, and how much longer each neighbour's line is

  /** Every place that has a client: [{k, lugar, clave (key of the port), n (fibre of the client)}]. */
  function lugaresConCliente() {
    const r = [];
    st.cables.forEach((c) => c.fibras.forEach((fb) => {
      const k = clienteDeHilo(fb.id);
      if (k) r.push({ k, lugar: { hilo: fb.id }, clave: `h:${fb.id}`, n: Number(k.hilo_cliente) || 1 });
    }));
    st.splitters.forEach((sp) => {
      for (let n = 1; n <= sp.salidas; n++) {
        const k = clienteEn({ splitter: sp.id, numero: n });
        if (k) r.push({ k, lugar: { splitter: sp.id, numero: n }, clave: `s:${sp.id}:salida:${n}`, n: Number(k.hilo_cliente) || 1 });
      }
    });
    return r;
  }
  const lugaresDeCliente = (k) => lugaresConCliente().filter((x) => claveCliente(x.k) === claveCliente(k)).sort((a, b) => a.n - b.n);

  /** How many fibres a client has, and where its card is (null: automatic): what waits to be saved, else what the mufa has. */
  function infoCliente(k) {
    const clave = claveCliente(k);
    const base = st.clientesMufa.get(clave) || (st.datos.clientes || []).find((c) => claveCliente(c) === clave) || {};
    const usados = lugaresDeCliente(k).reduce((m, x) => Math.max(m, x.n), 1);
    return { hilos: Math.max(Number(base.hilos) || 1, usados), x: base.x ?? null, y: base.y ?? null, largo: base.largo ?? null, baja: !!base.baja };
  }
  function guardarInfoCliente(k, cambios) {
    const info = infoCliente(k);
    st.clientesMufa.set(claveCliente(k), { codigo_cliente: k.codigo_cliente || "", nombre: k.nombre || "", id_servicio: k.id_servicio || "", ...info, ...cambios });
  }
  /** The first fibre of the client (1..hilos) that is not on any place yet; null when all are used. */
  function primerHiloLibre(k, hilos) {
    const usados = new Set(lugaresDeCliente(k).map((x) => x.n));
    for (let n = 1; n <= hilos; n++) if (!usados.has(n)) return n;
    return null;
  }
  const colorLugar = (l) => { if (l.hilo == null) return "#2e9d4a"; const [c, f] = fibraPorId(l.hilo); return c ? TIA[colorHilo(c, f.numero)] : "#2e9d4a"; };

  function dibujarClientes() {
    st.tarjetas = new Map();
    const grupos = new Map();
    lugaresConCliente().forEach((x) => {
      const clave = claveCliente(x.k);
      if (!grupos.has(clave)) grupos.set(clave, { k: x.k, lugares: [] });
      grupos.get(clave).lugares.push(x);
    });
    const lista = [...grupos.entries()].map(([clave, g]) => {
      g.lugares.sort((a, b) => a.n - b.n);
      g.clave = clave;
      g.primero = posicion(g.lugares[0].clave);
      return g;
    }).filter((g) => g.primero).sort((a, b) => a.primero.y - b.primero.y);
    const libre = new Map();                                                      // column -> y from which the next automatic card fits
    const ultimoSolo = new Map();                                                 // side and column of cables -> the last single client drawn there (y, length)
    lista.forEach((g) => {
      const info = infoCliente(g.k), multi = info.hilos > 1, lado = g.primero.salida;      // the card goes to the side the fibre faces
      const ancho = multi ? TARJ_ANCHO : TARJ_SOLA, alto = multi ? TARJ_CAB + info.hilos * TARJ_FILA + 6 : 46;
      const dyPuerto = (n) => (multi ? TARJ_CAB + (n - 1) * TARJ_FILA + 8 : 18);
      let x = info.x, y = info.y;
      if (!multi) {
        // one fibre: always a straight horizontal line that leaves the fibre on the side away from the cable box. Its length is what the user left (stretching the icon),
        // else automatic: the clients of neighbouring fibres go in cascade, each one longer than the one before, so they do not pile up
        const col = `${lado}|${Math.round(g.primero.x / 60)}`, previo = ultimoSolo.get(col);
        let largo = info.largo;
        if (largo == null) largo = previo && Math.abs(g.primero.y - previo.y) < 36 ? Math.max(LARGO_SOLO, previo.largo + PASO_CASCADA) : LARGO_SOLO;
        ultimoSolo.set(col, { y: g.primero.y, largo });
        g.largo = largo;
        x = g.primero.x + lado * largo - ancho / 2;
        y = g.primero.y - 18;
      } else if (x == null || y == null) {
        x = lado > 0 ? g.primero.x + 74 : g.primero.x - 74 - ancho;
        y = g.primero.y - dyPuerto(g.lugares[0].n);
        const col = Math.round(x / 50), minimo = libre.get(col) ?? -Infinity;
        if (y < minimo) y = minimo;
        libre.set(col, y + alto + 8);
      }
      g.x = x; g.y = y;
      dibujarTarjeta(g, { info, multi, lado, ancho, alto, dyPuerto });
    });
  }

  function dibujarTarjeta(gr, { info, multi, lado, ancho, alto, dyPuerto }) {
    const k = gr.k, hilos = info.hilos, dxPuerto = lado > 0 ? 0 : ancho;
    const tarjeta = new Konva.Group({ x: gr.x, y: gr.y, draggable: st.puedeEditar, name: "cliente-hilo" });
    const resumen = () => `<div class="mu-tt-titulo">Cliente ${esc(textoCliente(k))}</div>${k.id_servicio ? `<div>${esc(k.id_servicio)}</div>` : ""}`
      + `<div>${hilos} ${hilos === 1 ? "hilo" : "hilos"}: ${[...Array(hilos).keys()].map((i) => { const x = gr.lugares.find((l) => l.n === i + 1);
        return `H${i + 1} ${x ? `→ ${esc(textoLugar(x.lugar))}` : "libre"}`; }).join(" · ")}</div>`
      + (st.puedeEditar ? '<div class="mu-tt-sec">Arrastrar: moverlo · un círculo a otro hilo o salida: cambiar su conexión · Doble clic: hilos del cliente</div>' : "");
    tarjeta.add(new Konva.Rect({ width: ancho, height: alto, fill: multi ? "#f3fbf5" : "rgba(255,255,255,0)", stroke: multi ? "#2e9d4a" : null, strokeWidth: 1.6, cornerRadius: 6 }));
    if (!multi) tarjeta.setAttr("icono", { x: ancho / 2, y: 18, r: 12.5 });
    // the house icon of the client (the same as always, smaller on a card with several fibres)
    const k2 = multi ? 0.72 : 0.82, cx = multi ? (lado > 0 ? 20 : ancho - 20) : ancho / 2, cy = multi ? 16 : 18;
    const icono = new Konva.Group({ x: cx, y: cy, scaleX: k2, scaleY: k2, listening: false });
    const baja = info.baja;                                                                  // taken off: the same house in light blue
    icono.add(new Konva.Circle({ radius: 15, fill: baja ? "#d6f0ff" : "#d8f3e0", stroke: baja ? COLOR_BAJA : "#2e9d4a", strokeWidth: 2 }));
    icono.add(new Konva.Line({ points: [-8, 8, -8, -1, 0, -9, 8, -1, 8, 8], closed: true, fill: "#ffffff", stroke: baja ? "#0b6a9b" : "#14532d", strokeWidth: 1.6, lineJoin: "round" }));
    icono.add(new Konva.Rect({ x: -2.5, y: 2, width: 5, height: 6, fill: baja ? COLOR_BAJA : "#2e9d4a" }));
    tarjeta.add(icono);
    const texto = (k.codigo_cliente || (k.nombre || k.id_servicio || "").slice(0, 10)) + (info.baja ? " (baja)" : "");
    if (multi) tarjeta.add(new Konva.Text({ x: lado > 0 ? 34 : 4, y: 10, width: ancho - 38, text: texto, fontSize: 9.5, fontStyle: "bold", fill: "#14532d", wrap: "none", ellipsis: true, listening: false,
                                            align: lado > 0 ? "left" : "right" }));
    else tarjeta.add(new Konva.Text({ x: -22, y: 33, width: ancho + 44, text: texto, fontSize: 10, fontStyle: "bold", fill: "#14532d", align: "center", listening: false }));
    const seleccion = gr.lugares[0].lugar.hilo != null ? { tipo: "hilo", id: gr.lugares[0].lugar.hilo } : { tipo: "splitter", id: gr.lugares[0].lugar.splitter };
    tarjeta.on("click", (e) => { e.cancelBubble = true; seleccionar(seleccion); });
    tarjeta.on("dblclick dbltap", (e) => { e.cancelBubble = true; if (st.puedeEditar) abrirClienteHilo(gr.lugares[0].lugar); });
    tarjeta.on("contextmenu", (e) => { e.evt.preventDefault(); e.cancelBubble = true; seleccionar(seleccion); menuCliente(e.evt, gr.lugares[0].lugar); });
    tarjeta.on("mouseenter", () => { st.stage.container().style.cursor = st.puedeEditar ? "grab" : "pointer"; tooltip(resumen()); });
    tarjeta.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    if (st.puedeEditar) {
      tarjeta.on("dragstart", (e) => { e.cancelBubble = true; tooltip(null); st.stage.draggable(false); antesDeCambiar(); });
      tarjeta.on("dragmove", (e) => {                                                          // the lines follow; the cable or splitter must not move with it
        e.cancelBubble = true;
        if (!multi) {                                                                          // one fibre: it only slides along its line (stretching it), always straight and away from the box
          const p0 = posicion(gr.lugares[0].clave);
          if (p0) {
            const cx = lado > 0 ? Math.max(p0.x + 26, tarjeta.x() + ancho / 2) : Math.min(p0.x - 26, tarjeta.x() + ancho / 2);
            tarjeta.position({ x: cx - ancho / 2, y: p0.y - 18 });
          }
        }
        programarConexiones();
      });
      tarjeta.on("dragend", (e) => {
        e.cancelBubble = true;
        st.stage.draggable(true);
        if (multi) guardarInfoCliente(k, { x: Math.round(tarjeta.x()), y: Math.round(tarjeta.y()) });     // a card stays where it was left
        else {
          const p0 = posicion(gr.lugares[0].clave);
          if (p0) guardarInfoCliente(k, { largo: Math.max(10, Math.round(lado * (tarjeta.x() + ancho / 2 - p0.x))) });            // a single icon: the length it was stretched to
        }
        gr.x = tarjeta.x(); gr.y = tarjeta.y();
        actualizarBarra();
      });
    }
    // one circle per fibre of the client; a free one is empty
    for (let n = 1; multi && n <= hilos; n++) {
      const usado = gr.lugares.find((l) => l.n === n);
      const color = usado ? colorLugar(usado.lugar) : "#ffffff";
      const dy = dyPuerto(n);
      const c = new Konva.Circle({ x: dxPuerto, y: dy, radius: multi ? 6.5 : 5, fill: color, stroke: "#14532d", strokeWidth: 1.5, draggable: st.puedeEditar, name: "puerto-cliente" });
      tarjeta.add(c);
      if (multi) tarjeta.add(new Konva.Text({ x: dxPuerto - 6.5, y: dy - 4.5, width: 13, align: "center", text: String(n), fontSize: 8, fill: usado && OSCUROS.has(TIA.indexOf(color)) ? "#fff" : "#111", listening: false }));
      c.on("mouseenter", (e) => { e.cancelBubble = true; st.stage.container().style.cursor = st.puedeEditar ? "pointer" : ""; tooltip(`<div class="mu-tt-titulo">Hilo ${n} del cliente ${esc(texto)}</div><div>${usado ? `Llega a ${esc(textoLugar(usado.lugar))}` : "Libre"}</div>${st.puedeEditar ? '<div class="mu-tt-sec">Arrastre el círculo a un hilo o a una salida de splitter para conectarlo</div>' : ""}`); });
      c.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
      if (st.puedeEditar) {
        c.on("dragstart", (e) => { e.cancelBubble = true; tooltip(null); st.stage.draggable(false); tarjeta.draggable(false); });
        c.on("dragmove", (e) => { e.cancelBubble = true; marcarDestino(puertoClienteCercano(puntoLienzo(), 14)); });
        c.on("dragend", (e) => {
          e.cancelBubble = true;
          const destino = puertoClienteCercano(puntoLienzo(), 14);
          marcarDestino(null);
          st.stage.draggable(true);
          setTimeout(() => {                                                // dropped on a fibre or output: that fibre of the client goes there; anywhere else it goes back
            if (destino && !(usado && mismoLugar(destino.lugar, usado.lugar))) asignarCliente(destino.lugar, k, usado ? usado.lugar : null, n); else dibujar();
          }, 0);
        });
      }
    }
    st.tarjetas.set(gr.clave, { grupo: tarjeta, dx: dxPuerto, dy: dyPuerto, salida: -lado, lugares: gr.lugares, multi });
    st.capa.add(tarjeta);
  }

  /** The lines from each place to the fibre of the client that arrives there (drawn with the connections, so they follow the cables and splitters when these move). */
  function lineasClientes() {
    let i = 0;
    st.tarjetas.forEach((t) => {
      t.lugares.forEach((l) => {
        const p1 = posicion(l.clave);
        if (!p1) return;
        const brillo = st.seleccion.some((s) => (l.lugar.hilo != null ? s.tipo === "hilo" && s.id === l.lugar.hilo : s.tipo === "splitter" && s.id === l.lugar.splitter));
        let puntos;
        if (t.multi) puntos = ruta(p1, { x: t.grupo.x() + t.dx, y: t.grupo.y() + t.dy(l.n), salida: t.salida }, (i++ % 5) - 2);
        else {                                                                                  // one fibre: a straight line to the edge of the icon, as always
          const ic = t.grupo.getAttr("icono"), cx = t.grupo.x() + ic.x, cy = t.grupo.y() + ic.y, d = Math.hypot(p1.x - cx, p1.y - cy) || 1;
          puntos = [p1.x, p1.y, cx + (p1.x - cx) / d * ic.r, cy + (p1.y - cy) / d * ic.r];
        }
        st.capaLineas.add(new Konva.Line({ points: puntos, stroke: colorLugar(l.lugar), strokeWidth: brillo ? 4 : 3, lineJoin: "round", listening: false, name: "hilo-cliente" }));
      });
    });
  }

  /** The fibre circle or splitter output nearest to a point of the canvas (within a few pixels): where a dragged client would be dropped. */
  function puertoClienteCercano(p, radio = 24) {
    let mejor = null;
    st.puertos.forEach((info, clave) => {
      const r = info.ref;
      const lugar = /^h:\d+$/.test(clave) ? { hilo: r.hilo } : (r.splitter != null && r.lado === "salida" ? { splitter: r.splitter, numero: r.numero } : null);
      if (!lugar) return;
      const q = posicion(clave), d = Math.hypot(q.x - p.x, q.y - p.y);
      if (d <= radio && (!mejor || d < mejor.d)) mejor = { clave, lugar, d, x: q.x, y: q.y };
    });
    return mejor;
  }

  /** A ring on the fibre where the client dragged would land. */
  function marcarDestino(d) {
    if (st.anillo) { st.anillo.destroy(); st.anillo = null; }
    if (d) {
      st.anillo = new Konva.Circle({ x: d.x, y: d.y, radius: 13, stroke: "#2e9d4a", strokeWidth: 3, dash: [4, 3], listening: false });
      st.capaLineas.add(st.anillo);
    }
    st.capaLineas.batchDraw();
  }

  /** 5.3: a box with the destination at the end of every fibre in use (connected here or at the
   *  other end), as in reference image 08. Double click (or the fibre selected + Enter) opens
   *  the mufa at the other end. */
  const etiquetaDe = (c) => (esAco(c) ? 60 : 60 - ACORTE);                                         // where the label column starts on the side of the cable that has its points on the left
  /** The fibre as a horizontal bar of its own colour: «Hilo 3», and when the fibre goes somewhere («Hilo 3 · → MF Otra · sin conectar allá»), under the pill of its buffer. */
  function cajaDestinoHilo(g, c, f, cy, izq, idx, estado) {
    const aqui = !!ocupado(`h:${f.id}`);
    const navegable = ["mufa", "nodo", "odf"].includes(c.otro.tipo);
    const alla = navegable ? (f.lejos || "sin conectar allá") : c.otro.tipo === "cliente" ? "cliente" : c.otro.tipo;
    const destino = aqui || f.lejos ? `${izq ? "←" : "→"} ${c.otro.nombre} · ${alla}` : "";
    const largo = ANCHO_ETIQUETA - 22, color = estado === "oscura" ? "#d4d7dc" : TIA[idx];
    const caja = new Konva.Group({ x: izq ? ANCHO_ETIQUETA - 6 - largo : etiquetaDe(c), y: cy - 8, name: "destino-hilo", opacity: estado === "oscura" ? 0.6 : 1 });
    caja.add(new Konva.Rect({ width: largo, height: 16, cornerRadius: 8, fill: color, stroke: CONTORNO, strokeWidth: 1, name: "barra-hilo" }));
    caja.add(new Konva.Text({ x: 9, y: 3, width: largo - 18, align: izq ? "right" : "left", fontSize: 10.5, fontStyle: "bold", wrap: "none", ellipsis: true, listening: false,
                              fill: esClaro(color) ? "#111" : "#fff", text: `Hilo ${f.numero}${destino ? ` · ${destino}` : ""}` }));
    caja.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "hilo", id: f.id }); });
    caja.on("dblclick dbltap", (e) => { e.cancelBubble = true; if (navegable && destino) navegar(c.otro); });
    caja.on("mouseenter", () => { st.stage.container().style.cursor = navegable && destino ? "pointer" : "default";
                                  tooltip(htmlFibra(c, f) + (navegable && destino ? `<div class="mu-tt-sec">Doble clic: abrir ${esc(c.otro.nombre)}</div>` : "")); });
    caja.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
    g.add(caja);
  }

  /** The colour of a splitter by what it is: primary (gold), secondary (purple), any other (slate blue). */
  function colorSplitter(s) {
    const clase = claseDeSplitter(s);
    return clase === "secundario" ? "#8e24aa" : clase === "primario" ? "#c99a06" : "#4f6d8f";
  }
  const conAlfa = (hex, a) => `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${a})`;

  /** A splitter: a card with a band of its colour (symbol + name) on top, the triangle of the splitter in it (the input on the left, a numbered circle for each output on
   *  the right) and its ratio / OLT under it. The ports keep their place (input at x 0, outputs at x 106) so every connection stays as it was. */
  function dibujarSplitter(s) {
    const g = new Konva.Group({ x: s.x, y: s.y, draggable: st.puedeEditar, name: "splitter" });
    const alto = altoSplitter(s), P = Redes.paleta(), color = colorSplitter(s);
    g.add(new Konva.Rect({ x: 6, y: -28, width: 100, height: alto + 32, fill: P.tarjeta, stroke: color, strokeWidth: 1.5, cornerRadius: 8, name: "cuerpo" }));
    g.add(new Konva.Rect({ x: 6, y: -28, width: 100, height: 24, fill: color, cornerRadius: [8, 8, 0, 0], name: "cuerpo" }));
    g.add(new Konva.Rect({ x: 6, y: -28, width: 100, height: 24, fill: "rgba(0,0,0,.18)", cornerRadius: [8, 8, 0, 0], listening: false }));
    g.add(new Konva.Text({ x: 11, y: -28, width: 92, height: 24, text: s.nombre, fontSize: 10.5, fontStyle: "bold", fill: "#fff", verticalAlign: "middle", wrap: "none", ellipsis: true, name: "cuerpo" }));
    g.add(new Konva.Line({ points: [6, -4, 106, -4], stroke: P.divisor, strokeWidth: 1, listening: false }));
    g.add(new Konva.Line({ points: [16, alto / 2, 76, 2, 76, alto - 2], closed: true, fillLinearGradientStartPoint: { x: 16, y: 0 }, fillLinearGradientEndPoint: { x: 76, y: 0 },
                           fillLinearGradientColorStops: [0, conAlfa(color, 0.85), 1, conAlfa(color, 0.25)], stroke: color, strokeWidth: 1.2, lineJoin: "round", name: "cuerpo" }));
    g.add(new Konva.Line({ points: [12, alto / 2, 16, alto / 2], stroke: color, strokeWidth: 1.5, listening: false }));
    const entrada = new Konva.Circle({ x: 6, y: alto / 2, radius: 6, fill: P.pastilla, stroke: color, strokeWidth: 2, name: "puerto" });
    const ce = `s:${s.id}:entrada:1`;
    entrada.setAttr("puerto", ce);
    g.add(entrada);
    registrarPuerto(ce, g, 0, alto / 2, { splitter: s.id, lado: "entrada", numero: 1 }, -1, null);
    eventosPuerto(entrada, ce);
    for (let n = 1; n <= s.salidas; n++) {
      const y = 2 + (n - 1) * ((alto - 4) / s.salidas) + (alto - 4) / s.salidas / 2;
      g.add(new Konva.Line({ points: [76, y, 92, y], stroke: color, strokeWidth: 1, listening: false }));
      const r = new Konva.Circle({ x: 99, y, radius: 7, fill: color, stroke: "#fff", strokeWidth: 1, name: "puerto" });
      const cs = `s:${s.id}:salida:${n}`;
      r.setAttr("puerto", cs);
      g.add(r);
      g.add(new Konva.Text({ x: 92, y: y - 4, width: 14, align: "center", text: String(n), fontSize: 8, fontStyle: "bold", fill: "#fff", listening: false }));
      registrarPuerto(cs, g, 106, y, { splitter: s.id, lado: "salida", numero: n }, 1, null);
      eventosPuerto(r, cs);
      r.on("contextmenu", (e) => { e.evt.preventDefault(); e.cancelBubble = true; menuSalida(e.evt, { splitter: s.id, numero: n }); });
    }
    const p = s.propiedades || {};
    const olt = [p.olt ? `OLT ${p.olt}` : "", p.puerto_olt || ""].filter(Boolean).join(" ");
    const etiqueta = `(01x${String(s.salidas).padStart(2, "0")}${s.relacion ? ` ${s.relacion}` : ""}${s.conector ? ` ${s.conector}` : ""})`
      + (olt ? `\n${olt}` : "") + (p.depende_de ? `\nDepende de ${p.depende_de}` : "");
    g.add(new Konva.Text({ x: 2, y: alto + 8, width: 108, align: "center", text: etiqueta, fontSize: 11, fill: P.suave, name: "cuerpo" }));
    objetoMovible(g, s, "splitters");
    st.capa.add(g);
  }

  function dibujarConector(k) {
    const g = new Konva.Group({ x: k.x, y: k.y, draggable: st.puedeEditar, name: "conector" });
    g.add(new Konva.Rect({ x: 8, y: 0, width: 36, height: 16, fill: "#5b6270", stroke: "#1a1a1a", cornerRadius: 6, name: "cuerpo" }));
    g.add(new Konva.Rect({ x: 22, y: -2, width: 8, height: 20, fill: "#2b2f36", name: "cuerpo" }));
    [["entrada", 2, -1], ["salida", 50, 1]].forEach(([lado, x, dir]) => {
      const p = new Konva.Circle({ x, y: 8, radius: 5, fill: "#111", stroke: "#fff", strokeWidth: 1, name: "puerto" });
      const clave = `k:${k.id}:${lado}`;
      p.setAttr("puerto", clave);
      g.add(p);
      registrarPuerto(clave, g, x + dir * 5, 8, { conector: k.id, lado }, dir, null);
      eventosPuerto(p, clave);
    });
    g.add(new Konva.Text({ x: -30, y: 22, width: 112, align: "center", text: `${k.nombre}${k.tipo ? `\n${k.tipo}` : ""}`, fontSize: 11,
                           fill: Redes.paleta().texto, name: "cuerpo" }));
    objetoMovible(g, k, "conectores");
    st.capa.add(g);
  }

  function objetoMovible(g, o, tabla) {
    const tipo = tabla === "splitters" ? "splitter" : "conector";
    g.setAttr("obj", { tipo, id: o.id });
    g.on("dragstart", () => antesDeCambiar());
    g.on("dragmove", () => { o.x = g.x(); o.y = g.y(); programarConexiones(); });
    g.on("dragend", () => { st.sucios.add(`${tabla}:${o.id}`); actualizarBarra(); setTimeout(dibujar, 0); });
    g.on("click", (e) => { if (e.target.name() === "cuerpo") seleccionar({ tipo, id: o.id }, e.evt.ctrlKey); });
    g.on("dblclick", (e) => { if (e.target.name() === "cuerpo" && st.puedeEditar) abrirObjeto(tipo, o); });
  }

  // ------------------------------------------------------------------ conexiones
  const COLOR_SANGRIA = "#e11d1d";
  const COLOR_LIBRE = "#29b6f6", COLOR_BAJA = "#29b6f6", COLOR_SECUNDARIO = "#8e24aa", COLOR_PRIMARIO = "#d4a017", COLOR_CONTINUIDAD = "#2e9e44";
  /** The kinds of connection: the colour of the band (casing) under the line of the fibre, the name and what it means. The line itself keeps the colour of the fibre. */
  const TIPOS_CONEXION = {
    continuidad: { color: COLOR_CONTINUIDAD, texto: "Continuidad", ayuda: "el hilo pasa de un cable al otro (mufa de corte)" },
    sangria: { color: COLOR_SANGRIA, texto: "Sangría", ayuda: "el hilo sigue su camino y además alimenta a un cliente aquí" },
    punta: { color: COLOR_LIBRE, texto: "En punta", ayuda: "el hilo termina en esta mufa (punta)" },
    primario: { color: COLOR_PRIMARIO, texto: "Splitter primario", ayuda: "alimenta un splitter primario" },
    secundario: { color: COLOR_SECUNDARIO, texto: "Splitter secundario", ayuda: "alimenta un splitter secundario" },
  };
  const esSangria = (x) => !!x.sangria || x.tipo === "sangria";
  /** A connection whose kind is set by its splitter (not a tap): «Tipo de conexión» does not change it. */
  const porSplitter = (x) => !esSangria(x) && !!tipoPorSplitter(x);
  /** The kind a connection is drawn as: a tap is always red; one that touches a splitter of a known class takes the kind of that splitter (whatever was saved in
   *  it and whichever end it was drawn from); any other, the one saved in it; null: a plain splice. */
  const tipoDeConexion = (x) => (esSangria(x) ? "sangria" : tipoPorSplitter(x) || x.tipo || null);

  /** The class of a splitter: the one chosen for it, else the one its name says («SPL 1/8 SECUNDARIO»): «primario», «secundario» or null. */
  function claseDeSplitter(s) {
    if (!s) return null;
    if (s.clase === "primario" || s.clase === "secundario") return s.clase;
    const texto = `${s.nombre || ""} ${(s.propiedades || {}).texto_visio || ""}`;
    return /SECUNDARI/i.test(texto) ? "secundario" : /PRIMARI|PRINCIPAL/i.test(texto) ? "primario" : null;
  }

  /** The kind a connection gets from the splitter it touches: an output gives the class of its splitter (gold out of a primary, purple out of a secondary); an input is
   *  always fed by a primary, so it is gold. Touching two splitters the output wins (the light comes from it). null: no splitter of a known class. */
  function tipoPorSplitter(x) {
    let entrada = null;
    for (const ref of [x.a, x.b]) {
      if (ref.splitter == null) continue;
      const clase = claseDeSplitter(st.splitters.get(ref.splitter));
      if (!clase) continue;
      if (ref.lado === "salida") return clase;
      entrada = "primario";
    }
    return entrada;
  }

  /** A secondary must be fed by a primary: the input of a secondary joined straight to the output of another secondary breaks that rule (it is allowed, with a warning). */
  function secundarioMalAlimentado(x) {
    const clase = (ref) => (ref.splitter != null ? claseDeSplitter(st.splitters.get(ref.splitter)) : null);
    return [[x.a, x.b], [x.b, x.a]].some(([e, s]) => e.lado === "entrada" && s.lado === "salida" && clase(e) === "secundario" && clase(s) === "secundario");
  }
  const claveDe = (ref) => (ref.hilo != null ? `h:${ref.hilo}` : ref.splitter != null ? `s:${ref.splitter}:${ref.lado}:${ref.numero || 1}`
    : `k:${ref.conector}:${ref.lado}`);

  /** Colour of a connection: the fibre at one of its ends, or the fibre feeding the splitter. */
  function colorConexion(x, profundidad = 0) {
    for (const ref of [x.a, x.b]) if (ref.hilo != null) { const [c, f] = fibraPorId(ref.hilo); if (f) return TIA[colorHilo(c, f.numero)]; }
    if (profundidad > 3) return "#6b7280";
    for (const ref of [x.a, x.b]) {
      if (ref.splitter != null && ref.lado === "salida") {
        const entrada = [...st.conexiones.values()].find((y) => [y.a, y.b].some((r) => r.splitter === ref.splitter && r.lado === "entrada"));
        if (entrada) return colorConexion(entrada, profundidad + 1);
      }
    }
    return "#6b7280";
  }

  /** The frames of the cables as they are now ([x0, y0, x1, y1]): a line must not go through them (it would disappear behind the box). */
  function marcosDeCables() {
    return st.cables.map((c) => { const x0 = c.x + (izqDe(c) ? -6 : -14); return [x0, c.y - 6, x0 + anchoMarco(c), c.y + altoCable(c)]; });
  }

  /** Orthogonal path; `carril` shifts the vertical segment so parallel connections do not overlap. The vertical segment is kept out of the frames of the cables:
   *  when the middle falls inside one it goes round, at the side of the frame that is nearer. */
  /** «Sueltos»: the connection as a flowing wave (a Bézier curve that leaves each port in the direction it faces), like a loose cable, instead of the right-angled path. */
  function rutaOla(p1, p2, carril = 0) {
    if (p1.salida === p2.salida) {
      // both ports face the same side (cards one above the other): a «C» that goes round outside the cards between them, wider the further apart they are, and comes
      // into each port flat. Both control points at the same x: the curve reaches 3/4 of the way to them, so they are put where that lands clear of the cards.
      const lado = p1.salida, borde = exterior(p1, p2) + lado * Math.abs(carril) * 6;
      const hasta = borde + lado * (12 + Math.min(90, Math.abs(p2.y - p1.y) * 0.12));
      const cx = (hasta - 0.25 * (p1.x + p2.x) / 2) / 0.75;
      return [p1.x, p1.y, cx, p1.y, cx, p2.y, p2.x, p2.y];
    }
    const alcance = Math.max(70, Math.min(280, Math.abs(p2.x - p1.x) * 0.55)) + Math.abs(carril) * 5;
    const casiRecta = Math.abs(p2.y - p1.y) < 40, onda = casiRecta ? 12 * (carril % 2 ? -1 : 1) : 0;         // at almost the same height a straight line would be drawn: it is bent into a gentle S so it still looks like a wave
    return [p1.x, p1.y, p1.x + p1.salida * alcance, p1.y - onda, p2.x + p2.salida * alcance, p2.y + onda, p2.x, p2.y];
  }
  const enOla = () => st.vistaHilos === "sueltos";

  /** For two ports facing the same side: the x, on that side, that is clear of every card frame between their heights (22 px past the further port at least). */
  function exterior(p1, p2) {
    const lado = p1.salida, y0 = Math.min(p1.y, p2.y), y1 = Math.max(p1.y, p2.y);
    let x = lado > 0 ? Math.max(p1.x, p2.x) + 22 : Math.min(p1.x, p2.x) - 22;
    const marcos = (st.marcos || []).filter((m) => m[1] < y1 + 6 && m[3] > y0 - 6);
    for (let vuelta = 0; vuelta < 8; vuelta++) {
      const dentro = marcos.find((m) => x > m[0] - 14 && x < m[2] + 14);
      if (!dentro) break;
      x = lado > 0 ? dentro[2] + 14 : dentro[0] - 14;
    }
    return x;
  }

  function ruta(p1, p2, carril = 0) {
    const a = { x: p1.x + p1.salida * 22, y: p1.y }, b = { x: p2.x + p2.salida * 22, y: p2.y };
    if (p1.salida === p2.salida) {                              // ports facing the same side: the vertical segment goes outside every card between them
      const mx = exterior(p1, p2) + p1.salida * (10 + Math.abs(carril) * 7);
      return [p1.x, p1.y, mx, a.y, mx, a.y, mx, b.y, mx, b.y, p2.x, p2.y];
    }
    let mx = (a.x + b.x) / 2 + carril * 7;                       // otherwise turn halfway
    const y0 = Math.min(a.y, b.y), y1 = Math.max(a.y, b.y), marcos = (st.marcos || []).filter((m) => m[1] < y1 && m[3] > y0);
    for (let vuelta = 0; vuelta < 6; vuelta++) {
      const dentro = marcos.find((m) => mx > m[0] - 6 && mx < m[2] + 6);
      if (!dentro) break;
      mx = Math.abs(mx - (dentro[0] - 14)) <= Math.abs(mx - (dentro[2] + 14)) ? dentro[0] - 14 - Math.abs(carril) * 3 : dentro[2] + 14 + Math.abs(carril) * 3;
    }
    return [p1.x, p1.y, a.x, a.y, mx, a.y, mx, b.y, b.x, b.y, p2.x, p2.y];
  }

  /** Where a tapped fibre (sangría) leaves from for its 2nd, 4th… end: the OPPOSITE side of its cable box, so the ends do not pile up on the same side. */
  function posicionOpuesta(clave) {
    const segundo = st.puertos.get(`${clave}:2`);
    if (segundo) return { x: segundo.grupo.x() + segundo.dx, y: segundo.grupo.y() + segundo.dy, salida: segundo.salida };       // its own circle on the other side
    const p = st.puertos.get(clave);
    if (!p) return null;
    const izq = p.salida === 1;                                  // cable that arrives: its port faces right; the frame ends at -6 on the left
    return { x: p.grupo.x() + (izq ? -6 : ANCHO_ETIQUETA + 60 - ACORTE), y: p.grupo.y() + p.dy, salida: izq ? -1 : 1 };
  }

  // ------------------------------------------------------------------ luz de los cables
  const LUZ_CON = "#3dff7c", LUZ_SIN = "#ff2d2d", MAX_LUCES = 150;
  const menosMovimiento = () => { try { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };

  /** The light over a connection: green dashes that run along it when the light of the node reaches it, a red glow that throbs slowly when it does not. */
  function luzDeConexion(x, puntos, grosor, opaca) {
    if (!st.animar || x.luz === undefined || st.conexiones.size > MAX_LUCES) return;
    const ok = !!x.luz, color = ok ? LUZ_CON : LUZ_SIN;
    const forma = new Konva.Line({ points: puntos, bezier: enOla(), stroke: color, strokeWidth: grosor + (ok ? 1 : 3), lineJoin: "round", lineCap: "round", dash: ok ? [3, 13] : null,
                                   opacity: ok ? opaca : 0.55 * opaca, shadowColor: color, shadowBlur: ok ? 8 : 12, shadowOpacity: 0.9, listening: false, name: "luz" });
    st.capaLineas.add(forma);
    st.luces.push({ forma, ok, base: opaca });
  }

  /** Starts or stops the one animation of the lights: only while there are lights to move, the window is seen and the user did not ask for less movement. */
  function ajustarAnimacion() {
    const mover = st.luces.length > 0 && !menosMovimiento() && !document.hidden && !$("modal-mufa").hidden;
    if (mover && !st.animacion) {
      st.animacion = new Konva.Animation((marco) => {
        const t = marco.time / 1000;
        st.luces.forEach((l) => { if (l.ok) l.forma.dashOffset(-((t * 45) % 16)); else l.forma.opacity(l.base * (0.15 + 0.75 * (0.5 + 0.5 * Math.sin((t * 2 * Math.PI) / 2.8)))); });
      }, st.capaLineas);
      st.animacion.start();
    } else if (!mover && st.animacion) { st.animacion.stop(); st.animacion = null; }
  }
  document.addEventListener("visibilitychange", () => { if (st.datos && st.stage) ajustarAnimacion(); });

  /** While something is dragged the lines are redrawn at most once per frame (the mouse sends many more events than the screen shows). */
  let conexionesPendientes = 0;
  function programarConexiones() {
    if (!conexionesPendientes) conexionesPendientes = requestAnimationFrame(() => { conexionesPendientes = 0; dibujarConexiones(); });
  }

  function dibujarConexiones() {
    if (st.arrastre) st.arrastre.linea.remove();                  // the dashed line of a drag in progress survives the redraw
    st.capaLineas.destroyChildren();
    st.luces = [];
    if (st.arrastre) st.capaLineas.add(st.arrastre.linea);
    st.marcos = marcosDeCables();
    let i = 0;
    const usos = new Map();                                      // fibre key -> ends already drawn
    const punta = (ref) => {
      const clave = claveDe(ref);
      if (ref.hilo == null) return posicion(clave);
      const n = usos.get(clave) || 0;
      usos.set(clave, n + 1);
      return n % 2 === 1 ? posicionOpuesta(clave) : posicion(clave);
    };
    const hechas = new Set();                                    // pairs of closed buffers already joined by a line: their other fibres are that same cable
    const cuentaPar = new Map();
    st.conexiones.forEach((x) => { const ea = extremoPlegado(x.a), eb = extremoPlegado(x.b); if (ea && eb) { const par = [ea, eb].sort().join("|"); cuentaPar.set(par, (cuentaPar.get(par) || 0) + 1); } });
    st.conexiones.forEach((x) => {
      const p1 = punta(x.a), p2 = punta(x.b);
      if (!p1 || !p2) return;
      const ea = extremoPlegado(x.a), eb = extremoPlegado(x.b);
      let colorCable = null;                                      // the cable of a closed buffer to another closed buffer: the colour of the buffer
      if (ea && eb) { const par = [ea, eb].sort().join("|"); if (hechas.has(par)) return; hechas.add(par); if (cuentaPar.get(par) > 1) colorCable = TIA[Number(ea.split(":")[1]) % 12]; }
      const carril = ((i++ % 9) - 4);
      const sel = seleccionado("conexion", x.id);
      const traza = enTrazado("conexiones", x.id);
      const oscura = [x.a, x.b].some((r) => r.hilo != null && estadoHilo(r.hilo) !== "activo");
      const delHover = st.hoverHilo != null && (x.a.hilo === st.hoverHilo || x.b.hilo === st.hoverHilo);
      const brillo = sel ? "#1f6feb" : traza ? "#ffd400" : delHover ? COLOR_HOVER : null;
      const porFuente = st.colorPor === "fuente", fuente = x.fuente || "usuario";      // no source: drawn in the editor before the migration
      const tipo = porFuente ? null : tipoDeConexion(x), banda = tipo ? TIPOS_CONEXION[tipo].color : null;
      const grosor = sel || traza || delHover ? 5 : 3, opaca = (trazado() && !traza && !sel) || (st.hoverHilo != null && !delHover && !sel) ? 0.25 : 1;
      const ptsLinea = enOla() ? rutaOla(p1, p2, carril) : ruta(p1, p2, carril);
      if (banda) st.capaLineas.add(new Konva.Line({ points: ptsLinea, bezier: enOla(), stroke: banda, strokeWidth: grosor + 6, lineJoin: "round", lineCap: "round", opacity: 0.85 * opaca, listening: false, name: "banda" }));
      const linea = new Konva.Line({ points: ptsLinea, bezier: enOla(), stroke: porFuente ? COLOR_FUENTE[fuente] || COLOR_FUENTE.estimado : colorCable || colorConexion(x),
                                     strokeWidth: grosor, lineJoin: "round", hitStrokeWidth: 14,
                                     dash: oscura ? [8, 5] : porFuente && fuente === "estimado" ? [5, 4] : null, shadowColor: brillo, shadowBlur: brillo ? 10 : 0,
                                     shadowOpacity: brillo ? 1 : 0, opacity: opaca });
      if (String(linea.stroke()).toLowerCase() === "#ffffff" && !banda) {          // a white fibre (with a band under it it is seen by itself): a dark contour under its line so it is seen on the white canvas
        st.capaLineas.add(new Konva.Line({ points: linea.points(), bezier: enOla(), stroke: CONTORNO, strokeWidth: linea.strokeWidth() + 3, opacity: 0.55 * linea.opacity(), lineJoin: "round", listening: false }));
      }
      linea.on("click", (e) => { e.cancelBubble = true; seleccionar({ tipo: "conexion", id: x.id }, e.evt.ctrlKey); });
      const origen = (FUENTE[x.fuente] ? `<div class="nota">Dato: ${FUENTE[x.fuente]}${x.confianza ? ` · confianza ${esc(x.confianza)}` : ""}</div>` : "")
        + (x.bandeja ? `<div class="nota">Bandeja ${x.bandeja} · posición ${x.posicion}${x.posicion_estimada ? " (estimada)" : ""}</div>` : "");
      linea.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; tooltip(`${esc(describir(x.a))} ↔ ${esc(describir(x.b))}${tipo ? `<div class="nota"><b>${TIPOS_CONEXION[tipo].texto}</b>: ${TIPOS_CONEXION[tipo].ayuda}</div>` : ""}${origen}`); });
      linea.on("mouseleave", () => { st.stage.container().style.cursor = ""; tooltip(null); });
      st.capaLineas.add(linea);
      luzDeConexion(x, ptsLinea, grosor, opaca);                                  // above its line: the light runs over the fibre
    });
    ajustarAnimacion();
    lineasClientes();
    lineasNodo();
    st.capaLineas.batchDraw();
  }

  function describir(ref) {
    if (ref.hilo != null) { const [c, f] = fibraPorId(ref.hilo); return c ? `${c.nombre} hilo ${f.numero}` : "hilo"; }
    if (ref.splitter != null) { const s = st.splitters.get(ref.splitter); return `${s ? s.nombre : "splitter"} ${ref.lado === "entrada" ? "entrada" : `salida ${ref.numero}`}`; }
    const k = st.conectores.get(ref.conector);
    return `${k ? k.nombre : "conector"} (${ref.lado})`;
  }

  const ocupado = (clave) => [...st.conexiones.values()].find((x) => claveDe(x.a) === clave || claveDe(x.b) === clave);

  function eventosPuerto(forma, clave) {
    const borde = forma.strokeWidth();
    const dePuerto = !clave.startsWith("h:");                // fibres have their own tooltip
    forma.on("mouseenter", () => { st.stage.container().style.cursor = st.puedeEditar ? "crosshair" : "default"; forma.strokeWidth(borde + 1.5);
                                   st.capa.batchDraw(); if (dePuerto && !st.arrastre) tooltip(htmlPuerto(clave)); });
    forma.on("mouseleave", () => { st.stage.container().style.cursor = ""; forma.strokeWidth(borde); st.capa.batchDraw(); if (dePuerto) tooltip(null); });
    forma.on("pointerdown mousedown touchstart", (e) => {
      e.cancelBubble = true;                                   // the block / stage must not start dragging
      if (!st.puedeEditar || e.evt.button === 2) return;
      cancelarArrastre();                                       // a drag left over (released out of the canvas) does not block the next one
      const p = posicion(clave);
      st.arrastre = { desde: clave, linea: new Konva.Line({ points: [p.x, p.y, p.x, p.y, p.x, p.y, p.x, p.y], bezier: enOla(), stroke: st.puertos.get(clave).color || "#1f6feb",
                                                           strokeWidth: 3, dash: [6, 4], listening: false }) };
      st.capaLineas.add(st.arrastre.linea);
      st.stage.draggable(false);
      tooltip(null);
    });
  }

  function puntoLienzo() {
    const p = st.stage.getPointerPosition();
    return { x: (p.x - st.stage.x()) / st.stage.scaleX(), y: (p.y - st.stage.y()) / st.stage.scaleY() };
  }

  function alMover() {
    if (!st.arrastre) return;
    const p1 = posicion(st.arrastre.desde), p = puntoLienzo();
    const destino = { ...p, salida: p.x < p1.x ? 1 : -1 };
    st.arrastre.linea.points(enOla() ? rutaOla(p1, destino) : ruta(p1, destino));
    st.capaLineas.batchDraw();
  }

  function cancelarArrastre() {
    if (!st.arrastre) return;
    st.arrastre.linea.destroy();
    st.arrastre = null;
    st.stage.draggable(true);
    st.capaLineas.batchDraw();
  }

  function alSoltar() {
    if (!st.arrastre) return;
    const { desde, linea } = st.arrastre;
    st.arrastre = null;
    linea.destroy();
    st.stage.draggable(true);
    const forma = st.stage.getIntersection(st.stage.getPointerPosition());
    const hasta = forma && forma.getAttr("puerto");
    if (!hasta || hasta === desde) { dibujarConexiones(); return; }
    unirPuertos(desde, hasta);
  }

  /** Joins two ports (by key) with the rules of the editor: a fibre may take more ends (sangría), a splitter or connector port only one. */
  function unirPuertos(desde, hasta) {
    const a = st.puertos.get(desde).ref, b = st.puertos.get(hasta).ref;
    const mismoObjeto = (a.splitter != null && a.splitter === b.splitter) || (a.conector != null && a.conector === b.conector);
    if (mismoObjeto) { mensaje("No se puede conectar un splitter o conector consigo mismo", "error"); dibujarConexiones(); return; }
    if (a.hilo != null && b.hilo != null && fibraPorId(a.hilo)[0] === fibraPorId(b.hilo)[0]) {
      mensaje("Una fusión une hilos de cables distintos", "error"); dibujarConexiones(); return;
    }
    for (const clave of [desde, hasta]) {                   // a fibre takes more ends (sangría); a splitter or connector port only one
      if (!clave.startsWith("h:") && ocupado(clave)) { mensaje(`${describir(st.puertos.get(clave).ref)} ya está conectado: quite primero esa conexión`, "error"); dibujarConexiones(); return; }
    }
    if (a.hilo != null && b.hilo != null && [...st.conexiones.values()].some((y) => (y.a.hilo === a.hilo && y.b.hilo === b.hilo) || (y.a.hilo === b.hilo && y.b.hilo === a.hilo))) {
      mensaje("Esos dos hilos ya están conectados entre sí", "error"); dibujarConexiones(); return;
    }
    antesDeCambiar();
    const tomados = [a, b].filter((r) => r.hilo != null && ocupado(`h:${r.hilo}`)).map((r) => r.hilo);
    tomados.forEach((h) => st.conexiones.forEach((y) => {   // the fibre was already connected here: now it has two ends, a tap (sangría): all of them red
      if ((y.a.hilo === h || y.b.hilo === h) && !y.sangria) { ponerTipoConexion(y, "sangria"); }
    }));
    const x = { id: nuevoId(), version: null, a, b, sangria: tomados.length > 0, tipo: tomados.length > 0 ? "sangria" : null };
    st.conexiones.set(x.id, x);
    st.sucios.add(`conexiones:${x.id}`);
    st.seleccion = [{ tipo: "conexion", id: x.id }];
    dibujar();
    if (secundarioMalAlimentado(x)) mensaje(`Conectado: ${describir(a)} ↔ ${describir(b)} · Aviso: un splitter secundario debe alimentarse de un primario`, "aviso");
    else mensaje(`Conectado: ${describir(a)} ↔ ${describir(b)}${x.sangria ? " · el hilo ya estaba conectado aquí: queda como sangría (rojo)" : ""}`, "ok");
  }

  // ------------------------------------------------------------------ selección, tooltip, menú
  function seleccionar(s, sumar = false) {
    if (s.tipo === "hilo" && abrirBufferDe(s.id)) { st.seleccion = [s]; dibujar(); return; }       // a fibre of a closed buffer: the buffer opens
    st.seleccion = sumar ? (seleccionado(s.tipo, s.id) ? st.seleccion.filter((x) => !(x.tipo === s.tipo && x.id === s.id)) : [...st.seleccion, s]) : [s];
    ocultarMenu();
    resaltar();
  }

  function resaltar() {
    st.capa.find("Group").forEach((g) => {
      const o = g.getAttr("obj");
      if (!o) return;
      const sel = seleccionado(o.tipo, o.id);
      g.find(".marco, .cuerpo").forEach((n) => { if (n.getClassName() !== "Text") { n.shadowColor(sel ? "#1f6feb" : "#000"); n.shadowBlur(sel ? 14 : 6); n.shadowOpacity(sel ? 0.9 : 0.08); } });
    });
    st.capa.find(".puerto").forEach((p) => {
      const k = p.getAttr("puerto");
      const hilo = k.startsWith("h:") ? Number(k.slice(2)) : null;
      const brillo = hilo == null ? null : seleccionado("hilo", hilo) ? "#1f6feb" : enTrazado("hilos", hilo) ? "#ffd400" : enHover(hilo) ? COLOR_HOVER : null;
      p.shadowColor(brillo); p.shadowBlur(brillo ? 14 : 0); p.shadowOpacity(brillo ? 1 : 0);
    });
    st.capa.find(".fibra").forEach((l) => {                       // the stem / loose cable of the fibre under the mouse (and of the ones it is joined to) lights up
      const hilo = l.getAttr("hilo"), luz = enHover(hilo) ? COLOR_HOVER : seleccionado("hilo", hilo) ? "#1f6feb" : null;
      l.shadowColor(luz); l.shadowBlur(luz ? 12 : 0); l.shadowOpacity(luz ? 1 : 0); l.strokeWidth(luz ? 4.5 : 3);
    });
    st.capa.batchDraw();
    dibujarConexiones();
    moverNotas();
    actualizarBarra();
  }

  function tooltip(html) {
    const caja = $("mu-tooltip");
    if (!html || st.arrastre || st.pulsado) { caja.hidden = true; return; }          // none while a connection is being dragged: it would cover the fibre where it is dropped
    caja.innerHTML = html;
    caja.hidden = false;
    // next to the pointer, kept inside the canvas (above the pointer when it does not fit below)
    const p = st.stage.getPointerPosition() || { x: 0, y: 0 };
    const lienzo = $("mu-lienzo");
    caja.style.left = `${Math.max(4, Math.min(p.x + 16, lienzo.clientWidth - caja.offsetWidth - 8))}px`;
    const abajo = p.y + 16 + caja.offsetHeight <= lienzo.clientHeight - 4;
    caja.style.top = `${abajo ? p.y + 16 : Math.max(4, p.y - 12 - caja.offsetHeight)}px`;
  }

  // ------------------------------------------------------------------ tooltips (5.1): cable and fibre
  const CLASE = { troncal: "Troncal", distribucion: "Distribución", acometida: "Acometida" };
  const num = (v) => (v == null || isNaN(v) ? "?" : Number(v).toLocaleString("es-NI", { maximumFractionDigits: 1 }));

  /** "METRAJE = 317 m" and its detail, as in the reference image 06. */
  function htmlMetraje(m) {
    if (!m || m.metraje_m == null) return `<div class="mu-met-total">METRAJE: sin calcular</div>`;
    const reserva = (o, unidad) => (o ? `${num(o.cantidad)} (und × ${num(unidad)} m) = ${num(o.total_m)} m` : "—");
    const t = m.reservas_tendido;
    const filas = [
      ["Distancia lineal", `${num(m.distancia_lineal_m)} m`],
      ["Contingencia", `${num(m.contingencia_m)} m`],
      ["Salida de nodo", `${num(m.salida_nodo_m)} m`],
      ["N° de reservas × mufa", reserva(m.reservas_mufa, m.reservas_mufa && m.reservas_mufa.unidad_m)],
      ["N° de reservas × tendido", reserva(t, t ? t.intervalo_m * t.porcentaje : 0)],
      ["N° de reservas × cruce", reserva(m.reservas_cruce, m.reservas_cruce && m.reservas_cruce.unidad_m)],
    ];
    if (m.reservas_cliente && m.reservas_cliente.total_m) {
      filas.push(["N° de reservas × cliente", reserva(m.reservas_cliente, m.reservas_cliente.unidad_m)]);
    }
    return `<div class="mu-met-total">METRAJE = ${num(m.metraje_m)} m</div><div class="mu-met-sub">Detalles del metraje:</div>
      <table class="mu-met">${filas.map(([k, v]) => `<tr><td>› ${k}</td><td>${v}</td></tr>`).join("")}</table>`;
  }

  const datosCable = (c) => `${esc(CLASE[c.clase] || c.clase)} · ${esc(c.tipo)} · ${textoHilos(c)} `
    + (c.hilos == null ? "(edite el cable en el mapa para indicarlos)"
      : `(${c.hilos_por_buffer} por buffer, ${Math.ceil(c.hilos / c.hilos_por_buffer)} buffer${c.hilos > c.hilos_por_buffer ? "s" : ""})`);

  function htmlFibra(c, f) {
    const idx = colorHilo(c, f.numero), buffer = bufferHilo(c, f.numero);
    const aqui = ocupado(`h:${f.id}`);
    const otro = aqui ? (claveDe(aqui.a) === `h:${f.id}` ? aqui.b : aqui.a) : null;
    const lejos = ["mufa", "nodo", "odf"].includes(c.otro.tipo) ? esc(f.lejos || "sin conectar")
      : c.otro.tipo === "cliente" ? `llega al cliente ${esc(c.otro.nombre)}` : esc(c.otro.tipo);
    return `<div class="mu-tt-titulo"><span class="mu-tt-punto" style="background:${TIA[idx]}"></span>${esc(c.nombre)} · hilo ${f.numero}</div>
      <div>Color <b>${TIA_NOMBRE[idx]}</b> · buffer ${buffer + 1} (${TIA_NOMBRE[buffer % 12]})</div>
      <div>Estado: <b>${esc(ESTADO[estadoHilo(f.id)])}</b>${f.observacion ? ` · ${esc(f.observacion)}` : ""}</div>
      ${clienteDeSegmento(f.id) ? `<div>Cliente en el segmento: <b>${esc(textoCliente(clienteDeSegmento(f.id)))}</b>${clienteDeSegmento(f.id).id_servicio ? ` · ${esc(clienteDeSegmento(f.id).id_servicio)}` : ""}</div>` : ""}
      ${clienteDeHilo(f.id) ? `<div>Cliente: <b>${esc(textoCliente(clienteDeHilo(f.id)))}</b>${clienteDeHilo(f.id).id_servicio ? ` · ${esc(clienteDeHilo(f.id).id_servicio)}` : ""}</div>` : ""}
      <div class="mu-tt-sec">Conectado en cada extremo:</div>
      <div>› Aquí (${esc(st.datos.mufa.nombre)}): ${otro ? esc(describir(otro)) : "sin conectar"}</div>
      <div>› En ${esc(c.otro.nombre)}: ${lejos}</div>
      <div class="mu-tt-sec">${esc(c.nombre)}: ${datosCable(c)}</div>
      ${htmlMetraje(c.metraje)}`;
  }

  /** Splitter / connector port: what it is connected to and, through a fibre, where it goes (5.3). */
  function htmlPuerto(clave) {
    const p = st.puertos.get(clave);
    if (!p) return null;
    const ref = p.ref;
    let titulo = describir(ref);
    let servicio = "";
    if (ref.splitter != null) {
      const s = st.splitters.get(ref.splitter);
      if (s) titulo += ` · 1x${s.salidas}${s.relacion ? ` ${s.relacion}` : ""}`;
      const sv = s && ref.lado === "salida" && (s.servicios || {})[ref.numero];
      if (sv) {
        servicio = `<div>Cliente: <b>${esc(textoServicio(sv) || "—")}</b>${sv.id_servicio ? ` · ${esc(sv.id_servicio)}` : ""}</div>`
          + `<div class="nota">Dato: ${FUENTE[sv.fuente] || "usuario"}${sv.elemento_id ? " · está en el mapa" : ""}</div>`;
      }
    }
    const x = ocupado(clave);
    if (!x) return `<div class="mu-tt-titulo">${esc(titulo)}</div>${servicio}<div>Libre${st.puedeEditar ? ": arrastre desde aquí para conectar" : ""}</div>`;
    const otro = claveDe(x.a) === clave ? x.b : x.a;
    let sigue = "";
    if (otro.hilo != null) {
      const [c, f] = fibraPorId(otro.hilo);
      if (c) {
        const alla = ["mufa", "nodo", "odf"].includes(c.otro.tipo) ? (f.lejos || "sin conectar allá") : c.otro.tipo;
        sigue = `<div>› Sigue ${c.lado === "salida" ? "hacia" : "desde"} <b>${esc(c.otro.nombre)}</b> · ${esc(alla)}</div>`;
      }
    }
    return `<div class="mu-tt-titulo">${esc(titulo)}</div>${servicio}<div>Conectado a: <b>${esc(describir(otro))}</b></div>${sigue}`;
  }

  function htmlCable(c) {
    const estados = {};
    c.fibras.forEach((f) => { const e = estadoHilo(f.id); estados[e] = (estados[e] || 0) + 1; });
    const PLURAL = { activo: ["activo", "activos"], oscura: ["en fibra oscura", "en fibra oscura"], baja: ["de cliente de baja", "de clientes de baja"],
                     reservado: ["reservado", "reservados"], danado: ["dañado", "dañados"] };
    const resumenEstados = Object.keys(ESTADO).filter((k) => estados[k]).map((k) => `${estados[k]} ${PLURAL[k][estados[k] === 1 ? 0 : 1]}`).join(" · ");
    const aqui = c.fibras.filter((f) => ocupado(`h:${f.id}`)).length;
    const lejos = ["mufa", "nodo", "odf"].includes(c.otro.tipo) ? `${c.fibras.filter((f) => f.lejos).length} de ${c.hilos ?? "?"} hilos conectados`
      : c.otro.tipo === "cliente" ? `es el cliente ${esc(c.otro.nombre)}` : esc(c.otro.tipo);
    return `<div class="mu-tt-titulo">${esc(c.nombre)}</div>
      <div>${datosCable(c)}</div>
      <div>${esc(c.origen.nombre)} → ${esc(c.destino.nombre)} · ${c.lado === "entrada" ? "llega a" : "sale de"} esta mufa</div>
      <div>Estado de los hilos: ${resumenEstados || "—"}</div>
      <div class="mu-tt-sec">Conectado en cada extremo:</div>
      <div>› Aquí (${esc(st.datos.mufa.nombre)}): ${aqui} de ${c.hilos ?? "?"} hilos conectados</div>
      <div>› En ${esc(c.otro.nombre)}: ${lejos}</div>
      ${htmlMetraje(c.metraje)}`;
  }

  function menuHilo(evt, f) {
    const menu = $("mu-menu");
    const conectado = ocupado(`h:${f.id}`);
    const cliente = clienteDeHilo(f.id), segmento = clienteDeSegmento(f.id);
    menu.innerHTML = (window.Trazado ? `<li data-mu-trazar="${f.id}">Trazar este hilo (T)</li>` : "")
      + (st.puedeEditar ? `<li data-mu-cliente="${f.id}" class="${window.Trazado ? "menu-sep" : ""}">${cliente ? "Cambiar el cliente del extremo de este hilo…" : "Asignar un cliente al extremo de este hilo…"}</li>`
        + (cliente ? `<li data-mu-cliente-ruta="${f.id}">Ruta de fusión de este cliente…</li><li data-mu-cliente-quitar="${f.id}">Quitar el cliente (${esc(cliente.codigo_cliente || cliente.nombre || "")})</li>` : "") : "")
      + (st.puedeEditar ? `<li data-mu-segmento="${f.id}">${segmento ? "Cambiar el cliente del segmento del hilo…" : "Asignar un cliente al segmento del hilo…"}</li>`
        + (segmento ? `<li data-mu-segmento-quitar="${f.id}">Quitar el cliente del segmento (${esc(segmento.codigo_cliente || segmento.nombre || "")})</li>` : "") : "")
      + (st.puedeEditar ? Object.entries(ESTADO).map(([k, v]) => `<li data-mu-estado="${k}" class="${k === "activo" && window.Trazado ? "menu-sep" : ""}">`
          + `${estadoHilo(f.id) === k ? "✓ " : ""}${v}</li>`).join("")
        + (conectado ? `<li data-mu-quitar="${conectado.id}" class="menu-titulo-sep">Quitar su conexión</li>` : "") : "");
    if (!menu.innerHTML) return;
    menu.dataset.hilo = f.id;
    menu.style.left = `${evt.clientX}px`;
    menu.style.top = `${evt.clientY}px`;
    menu.hidden = false;
  }
  function ocultarMenu() { $("mu-menu").hidden = true; }

  function cambiarEstado(hiloId, estado) {
    const [, f] = fibraPorId(hiloId);
    if (!f || estadoHilo(hiloId) === estado) return;
    antesDeCambiar();
    if (estado === f.estado) st.hilos.delete(hiloId);
    else st.hilos.set(hiloId, { id: hiloId, version: f.version, estado, observacion: f.observacion });
    dibujar();
  }

  // ------------------------------------------------------------------ objetos: crear, editar, eliminar
  function centroVista() {
    const s = st.stage.scaleX();
    return { x: (st.stage.width() / 2 - st.stage.x()) / s, y: (st.stage.height() / 2 - st.stage.y()) / s };
  }

  function abrirObjeto(tipo, objeto) {
    st.formulario = { tipo, objeto };
    const esSplitter = tipo === "splitter";
    $("mu-ob-titulo").textContent = objeto ? `${esSplitter ? "Splitter" : "Conector"}: ${objeto.nombre}` : `Nuevo ${esSplitter ? "splitter" : "conector"}`;
    $("mu-ob-splitter").hidden = !esSplitter;
    $("mu-ob-tipo-campo").hidden = esSplitter;
    const n = (esSplitter ? st.splitters : st.conectores).size + 1;
    $("mu-ob-nombre").value = objeto ? objeto.nombre : `${esSplitter ? "Splitter" : "Conector"} ${n}`;
    const [salidas, relacion] = String($("mu-tipo-splitter").value).split(":");
    $("mu-ob-salidas").value = String(objeto && objeto.salidas ? objeto.salidas : salidas);
    $("mu-ob-relacion").value = objeto ? objeto.relacion || "" : relacion || "";
    $("mu-ob-conector").value = objeto ? objeto.conector || "" : "RC";
    $("mu-ob-clase").value = objeto ? objeto.clase || "" : "";
    $("mu-ob-tipo").value = objeto ? objeto.tipo || "" : "SC/APC";
    Redes.estadoEn($("mu-ob-estado"), "");
    $("modal-mu-objeto").hidden = false;
    $("mu-ob-nombre").focus();
    $("mu-ob-nombre").select();
  }

  function aceptarObjeto(ev) {
    ev.preventDefault();
    const f = st.formulario;
    const nombre = $("mu-ob-nombre").value.trim();
    if (!nombre) { Redes.estadoEn($("mu-ob-estado"), "El nombre es obligatorio", "error"); return; }
    const salidas = Number($("mu-ob-salidas").value);
    const relacion = $("mu-ob-relacion").value || null;
    if (f.tipo === "splitter" && relacion && salidas !== 2) { Redes.estadoEn($("mu-ob-estado"), "La relación desbalanceada es solo para 1x2", "error"); return; }
    if (f.tipo === "splitter" && f.objeto && salidas < f.objeto.salidas) {
      const usadas = [...st.conexiones.values()].flatMap((x) => [x.a, x.b]).filter((r) => r.splitter === f.objeto.id && r.lado === "salida" && r.numero > salidas);
      if (usadas.length) { Redes.estadoEn($("mu-ob-estado"), `Tiene conectadas salidas mayores a ${salidas}: quítelas primero`, "error"); return; }
    }
    antesDeCambiar();
    const tabla = f.tipo === "splitter" ? "splitters" : "conectores";
    const datos = f.tipo === "splitter" ? { nombre, salidas, relacion, conector: $("mu-ob-conector").value.trim() || null, clase: $("mu-ob-clase").value || null }
      : { nombre, tipo: $("mu-ob-tipo").value.trim() || null };
    let o = f.objeto;
    if (o) Object.assign(o, datos);
    else {
      // middle column (between the cables that arrive and the ones that leave), below what is already there
      const centro = [...st.splitters.values(), ...st.conectores.values()].filter((x) => Math.abs(x.x - COL_CENTRO) < 150);
      const y = centro.reduce((m, x) => Math.max(m, x.y + (x.salidas ? altoSplitter(x) + 50 : 60)), 40);
      o = { id: nuevoId(), version: null, x: COL_CENTRO, y, ...datos };
      st[tabla].set(o.id, o);
    }
    st.sucios.add(`${tabla}:${o.id}`);
    $("modal-mu-objeto").hidden = true;
    st.seleccion = [{ tipo: f.tipo, id: o.id }];
    dibujar();
  }

  function eliminarSeleccion() {
    const quitar = st.seleccion.filter((s) => ["conexion", "splitter", "conector", "nota"].includes(s.tipo));
    if (!quitar.length || !st.puedeEditar) return;
    antesDeCambiar();
    const borrar = (tabla, id) => {
      const o = st[tabla].get(id);
      if (!o) return;
      st[tabla].delete(id);
      st.sucios.delete(`${tabla}:${id}`);
      if (!esNuevo(id)) st.borrados[tabla].set(id, o.version);
    };
    quitar.forEach((s) => {
      if (s.tipo === "conexion") borrar("conexiones", s.id);
      else if (s.tipo === "nota") borrar("notas", s.id);
      else {
        const tabla = s.tipo === "splitter" ? "splitters" : "conectores";
        [...st.conexiones.values()].filter((x) => [x.a, x.b].some((r) => (s.tipo === "splitter" ? r.splitter : r.conector) === s.id))
          .forEach((x) => borrar("conexiones", x.id));
        borrar(tabla, s.id);
      }
    });
    st.seleccion = [];
    dibujar();
  }

  function alinear(modo) {
    const objs = st.seleccion.map((s) => (s.tipo === "cable" ? st.cables.find((c) => c.id === s.id)
      : s.tipo === "splitter" ? st.splitters.get(s.id) : s.tipo === "conector" ? st.conectores.get(s.id) : null)).filter(Boolean);
    if (objs.length < 2) { mensaje("Elija dos o más elementos con Ctrl+clic para alinear o distribuir", "error"); return; }
    antesDeCambiar();
    const xs = objs.map((o) => o.x), ys = objs.map((o) => o.y);
    if (modo === "izquierda") objs.forEach((o) => { o.x = Math.min(...xs); });
    if (modo === "derecha") objs.forEach((o) => { o.x = Math.max(...xs); });
    if (modo === "arriba") objs.forEach((o) => { o.y = Math.min(...ys); });
    if (modo === "abajo") objs.forEach((o) => { o.y = Math.max(...ys); });
    if (modo === "vertical" || modo === "horizontal") {
      const eje = modo === "vertical" ? "y" : "x";
      const orden = [...objs].sort((a, b) => a[eje] - b[eje]);
      const ini = orden[0][eje], fin = orden[orden.length - 1][eje];
      orden.forEach((o, i) => { o[eje] = ini + ((fin - ini) * i) / (orden.length - 1); });
    }
    objs.forEach((o) => {
      if (st.cables.includes(o)) o.movido = true;
      else st.sucios.add(`${o.salidas ? "splitters" : "conectores"}:${o.id}`);
    });
    dibujar();
  }

  // ------------------------------------------------------------------ notas (HTML sobre el lienzo)
  function dibujarNotas() {
    const caja = $("mu-notas");
    caja.innerHTML = "";
    st.notas.forEach((n) => {
      const div = document.createElement("div");
      div.className = `mu-nota er-nota-cuerpo ql-editor${seleccionado("nota", n.id) ? " sel" : ""}`;
      div.style.width = `${n.ancho || 220}px`;
      div.innerHTML = n.html;
      if (n.color_fondo) div.style.background = n.color_fondo;                       // the colours chosen for this note
      if (n.color_texto) { div.style.color = n.color_texto; div.classList.add("con-color-texto"); }
      div.dataset.nota = n.id;
      caja.appendChild(div);
    });
    moverNotas();
  }
  function moverNotas() {
    if (!st.stage) return;
    const s = st.stage.scaleX();
    document.querySelectorAll("#mu-notas .mu-nota").forEach((div) => {
      const n = st.notas.get(/^n\d+$/.test(div.dataset.nota) ? div.dataset.nota : Number(div.dataset.nota));
      if (!n) return;
      div.style.transform = `translate(${st.stage.x() + n.x * s}px, ${st.stage.y() + n.y * s}px) scale(${s})`;
      div.classList.toggle("sel", seleccionado("nota", n.id));
    });
  }
  function conectarNotas() {
    const caja = $("mu-notas");
    let arrastre = null;
    caja.addEventListener("pointerdown", (e) => {
      const div = e.target.closest(".mu-nota");
      if (!div) return;
      const id = /^n\d+$/.test(div.dataset.nota) ? div.dataset.nota : Number(div.dataset.nota);
      seleccionar({ tipo: "nota", id }, e.ctrlKey);
      if (!st.puedeEditar) return;
      const n = st.notas.get(id);
      arrastre = { n, x: e.clientX, y: e.clientY, ox: n.x, oy: n.y, movida: false };
      div.setPointerCapture(e.pointerId);
    });
    caja.addEventListener("pointermove", (e) => {
      if (!arrastre) return;
      const s = st.stage.scaleX();
      if (!arrastre.movida) { antesDeCambiar(); arrastre.movida = true; }
      arrastre.n.x = arrastre.ox + (e.clientX - arrastre.x) / s;
      arrastre.n.y = arrastre.oy + (e.clientY - arrastre.y) / s;
      moverNotas();
    });
    caja.addEventListener("pointerup", () => {
      if (arrastre && arrastre.movida) { st.sucios.add(`notas:${arrastre.n.id}`); actualizarBarra(); }
      arrastre = null;
    });
    caja.addEventListener("dblclick", (e) => {
      const div = e.target.closest(".mu-nota");
      if (div && st.puedeEditar) abrirNota(st.notas.get(/^n\d+$/.test(div.dataset.nota) ? div.dataset.nota : Number(div.dataset.nota)));
    });
  }
  function abrirNota(nota) {
    if (!st.quill && window.Quill) {
      st.quill = new Quill("#mu-quill", { theme: "snow", placeholder: "Escriba la nota…",
        modules: { toolbar: [[{ font: [] }, { size: ["small", false, "large", "huge"] }], ["bold", "italic", "underline", "strike"],
                             [{ color: [] }, { background: [] }], [{ list: "ordered" }, { list: "bullet" }], ["clean"]] } });
    }
    if (!st.quill) { mensaje("No se pudo cargar el editor de texto (lib/quill)", "error"); return; }
    st.notaEditando = nota || null;
    st.quill.setContents([]);
    if (nota) st.quill.clipboard.dangerouslyPasteHTML(nota.html);
    st.colorNota = { fondo: nota ? nota.color_fondo || null : null, texto: nota ? nota.color_texto || null : null };
    $("mu-no-fondo").value = st.colorNota.fondo || "#fff8c6";
    $("mu-no-texto").value = st.colorNota.texto || "#222222";
    Redes.estadoEn($("mu-no-estado"), "");
    $("modal-mu-nota").hidden = false;
    st.quill.focus();
  }
  function aceptarNota() {
    if (!st.quill.getText().trim()) { Redes.estadoEn($("mu-no-estado"), "La nota está vacía", "error"); return; }
    antesDeCambiar();
    let n = st.notaEditando;
    if (n) n.html = st.quill.root.innerHTML;
    else {
      const c = centroVista();
      n = { id: nuevoId(), version: null, html: st.quill.root.innerHTML, x: c.x, y: c.y, ancho: 220 };
      st.notas.set(n.id, n);
    }
    n.color_fondo = st.colorNota.fondo; n.color_texto = st.colorNota.texto;
    st.sucios.add(`notas:${n.id}`);
    $("modal-mu-nota").hidden = true;
    dibujar();
  }

  // ------------------------------------------------------------------ abrir, navegar, guardar
  function medir() {
    const caja = $("mu-lienzo");
    if (caja.clientWidth && (caja.clientWidth !== st.stage.width() || caja.clientHeight !== st.stage.height())) {
      st.stage.size({ width: caja.clientWidth, height: caja.clientHeight });
    }
  }

  function ajustar() {
    medir();
    const caja = st.capa.getClientRect({ relativeTo: st.stage });
    if (!caja.width || !caja.height) return;
    const s = Math.max(0.15, Math.min(1.5, Math.min((st.stage.width() - 60) / caja.width, (st.stage.height() - 60) / caja.height)));
    st.stage.scale({ x: s, y: s });
    st.stage.position({ x: 30 - caja.x * s, y: 30 - caja.y * s });
    pintarFondo();
    moverNotas();
  }

  /** The header: only the name of the mufa that is open (the other mufas are reached with «← Ir a …» on each cable, or a double click). */
  function pintarMigas() {
    $("mu-titulo").textContent = st.datos.mufa.nombre;
    $("mu-titulo").title = `${st.datos.proyecto.nombre} › ${st.datos.mufa.nombre}`;
    const mu = st.datos.mufa;
    $("mu-visio").disabled = !window.visor || !window.visor.verVisioAlLado;
    $("mu-asignar-visio").hidden = !st.puedeEditar || !window.visor || !window.visor.buscarMufasVisio;
    $("mu-validar").hidden = !mu.estado_migracion || !st.puedeEditar;
    $("mu-validar").textContent = mu.estado_migracion === "validada" ? "Quitar validación" : "Marcar como validada";
  }

  /** "Ver Visio original": the Visio diagram of this mufa at the right of the editor. */
  async function verVisio() {
    const mu = st.datos.mufa;
    // the exact mufa (its Visio node and its place), not just the name: several mufas share one
    if (mu.sin_visio) { mensaje(`${mu.nombre} está marcada como sin diagrama Visio${st.puedeEditar ? " (en «Asignar Visio…» se puede quitar la marca)" : ""}`); return; }
    const quien = { nombre: mu.nombre_visio || mu.nombre, nodo_id: mu.nodo_visio || null, lat: mu.lat ?? null, lon: mu.lon ?? null };
    if (await window.visor.verVisioAlLado(quien)) return;
    mensaje(`${mu.nombre}: no se encontró su diagrama Visio${st.puedeEditar ? ": elija cuál es" : ""}`, "error");
    if (st.puedeEditar && window.visor.buscarMufasVisio) asignarVisio();
  }

  // ------------------------------------------------------------------ asignar la mufa del Visio a mano
  const kilometros = (m) => (m == null ? "—" : m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(1)} km`);
  function metros(a, b) {
    if (a.lat == null || a.lon == null || b.lat == null || b.lon == null) return null;
    const r = Math.PI / 180, dx = (b.lon - a.lon) * r * Math.cos(a.lat * r), dy = (b.lat - a.lat) * r;
    return Math.hypot(dx, dy) * 6371000;
  }

  async function buscarVisio(texto) {
    const lista = $("mu-visio-lista"), mu = st.datos.mufa;
    if (String(texto).trim().length < 2) { lista.innerHTML = ""; return; }
    const [r, cerca] = await Promise.all([window.visor.buscarMufasVisio(texto),
      mu.lat != null && window.visor.buscarMufasVisioCerca ? window.visor.buscarMufasVisioCerca(mu.lat, mu.lon, 500) : { ok: true, resultados: [] }]);
    if (String($("mu-visio-buscar").value).trim() !== String(texto).trim()) return;          // another search was typed meanwhile
    if (!r.ok) { $("mu-visio-error").textContent = r.error; return; }
    $("mu-visio-error").textContent = "";
    const vistos = new Set(r.resultados.map((x) => x.id));
    const todas = [...r.resultados, ...(cerca.ok ? cerca.resultados.filter((x) => !vistos.has(x.id)) : [])];          // by name, and the ones around this mufa whatever their name
    const filas = todas.map((x) => ({ ...x, d: metros(mu, x) })).sort((a, b) => (a.d ?? Infinity) - (b.d ?? Infinity));
    lista.innerHTML = filas.length ? filas.map((x) => `<tr><td>${esc(x.nombre)}</td><td>${esc(x.zona || "")}</td>
      <td class="lz-coord">${x.lat != null && x.lon != null ? `${Number(x.lat).toFixed(6)}, ${Number(x.lon).toFixed(6)}` : `<span class="nota">sin coordenada</span>`}</td><td>${x.diagramas}</td><td>${kilometros(x.d)}</td>
      <td><button type="button" class="btn btn-chico" data-mu-visio="${x.id}" data-nombre="${esc(x.nombre)}" ${x.diagramas ? "" : "disabled"} title="${x.diagramas ? "Usar esta mufa del Visio" : "No tiene diagrama"}">Asignar</button></td></tr>`).join("")
      : `<tr><td colspan="6" class="nota">No hay mufas con ese nombre en el Visio</td></tr>`;
  }

  function asignarVisio() {
    if (!st.puedeEditar || !window.visor || !window.visor.buscarMufasVisio) return;
    const mu = st.datos.mufa, caja = $("mu-visio-buscar");
    $("mu-visio-titulo").textContent = `Asignar la mufa del Visio a ${mu.nombre}`;
    $("mu-visio-actual").textContent = mu.sin_visio ? "Está marcada como sin diagrama Visio: «Ver Visio original» no le busca ninguno."
      : mu.nodo_visio ? `Ahora está asignada a «${mu.nombre_visio || mu.nodo_visio}».` : "Todavía no tiene una mufa del Visio asignada.";
    $("mu-visio-quitar").hidden = !mu.nodo_visio && !mu.sin_visio;
    $("mu-visio-quitar").textContent = mu.sin_visio ? "Quitar la marca" : "Quitar la asignación";
    $("mu-visio-ninguno").hidden = !!mu.sin_visio;
    $("mu-visio-subir").hidden = !(window.MigracionVisio && Redes.estado && Redes.estado.puede && Redes.estado.puede.administrar);          // administrators only
    $("mu-visio-error").textContent = "";
    $("mu-visio-lista").innerHTML = "";
    caja.value = mu.nombre_visio || mu.nombre;
    $("modal-mu-visio").hidden = false;
    caja.focus(); caja.select();
    buscarVisio(caja.value);
  }

  async function guardarVisio(nodoId, nombre, sinVisio = false, forzar = false) {
    const r = await Redes.llamar("asignar_visio", { mufa_id: st.mufaId, nodo_id: nodoId, nombre_visio: nombre, sin_visio: sinVisio, forzar });
    if (!r.ok && r.errores && r.errores.visio_ocupado) {            // another mufa already uses that Visio mufa (several share a name and a pole): ask before using it twice
      if (await Redes.confirmar(`${r.errores.visio_ocupado}. ¿Asignarla igual?`, "Asignar igual")) await guardarVisio(nodoId, nombre, sinVisio, true);
      return;
    }
    if (!r.ok) { $("mu-visio-error").textContent = (r.errores ? Object.values(r.errores).join(" · ") : r.error); return; }
    $("modal-mu-visio").hidden = true;
    recargar(r);
    mensaje(nodoId ? `${r.mufa.nombre}: asignada a la mufa «${nombre}» del Visio` : sinVisio ? `${r.mufa.nombre}: marcada como sin diagrama Visio` : `${r.mufa.nombre}: se quitó la asignación del Visio`, "ok");
    if (nodoId) verVisio();
  }

  function conectarAsignarVisio() {
    let espera = null;
    $("mu-asignar-visio").addEventListener("click", asignarVisio);
    $("mu-visio-buscar").addEventListener("input", (e) => { clearTimeout(espera); const t = e.target.value; espera = setTimeout(() => buscarVisio(t), 250); });
    $("mu-visio-cerrar").addEventListener("click", () => { $("modal-mu-visio").hidden = true; });
    $("mu-visio-quitar").addEventListener("click", () => guardarVisio(null, ""));
    $("mu-visio-ninguno").addEventListener("click", () => guardarVisio(null, "", true));
    $("mu-visio-subir").addEventListener("click", () => { if (window.MigracionVisio) window.MigracionVisio.abrir(); });
    $("mu-visio-lista").addEventListener("click", (e) => {
      const b = e.target.closest("[data-mu-visio]");
      if (b) guardarVisio(Number(b.dataset.muVisio), b.dataset.nombre);
    });
  }

  async function validar() {
    if (nCambios()) { mensaje("Aplique (guarde) los cambios antes de validar la mufa", "error"); return; }
    const validada = st.datos.mufa.estado_migracion !== "validada";
    if (validada && !(await Redes.confirmar(`¿Marcar ${st.datos.mufa.nombre} como validada? Su contenido queda como verificado `
      + "y una reimportación del Visio no lo cambiará.", "Marcar como validada"))) return;
    const r = await Redes.llamar("validar_mufa", { mufa_id: st.mufaId, validada });
    if (!r.ok) { mensaje(r.error, "error"); return; }
    recargar(r);
    mensaje(validada ? `${r.mufa.nombre}: validada` : `${r.mufa.nombre}: se quitó la validación`, "ok");
  }

  // ------------------------------------------------------------------ configuración de un cable (plan §8)
  let cableEnConfig = null;
  function abrirConfigCable(c) {
    if (!st.puedeEditar) return;
    if (nCambios()) { mensaje("Aplique (guarde) los cambios antes de cambiar la configuración de un cable", "error"); return; }
    cableEnConfig = c;
    $("mu-cb-titulo").textContent = `Configuración de ${c.nombre}`;
    $("mu-cb-hilos").value = c.hilos == null ? "" : String(c.hilos);
    $("mu-cb-hilos").querySelector('option[value=""]').disabled = c.hilos != null;
    $("mu-cb-buffer").value = String(c.hilos_por_buffer);
    mostrarConfig();
    Redes.estadoEn($("mu-cb-estado"), "");
    $("modal-mu-cable").hidden = false;
  }
  function mostrarConfig() {
    const h = Number($("mu-cb-hilos").value), pb = Number($("mu-cb-buffer").value);
    $("mu-cb-config").textContent = h ? `Quedaría ${Math.ceil(h / pb)}x${Math.min(h, pb)} (${Math.ceil(h / pb)} buffer${h > pb ? "s" : ""} de ${Math.min(h, pb)} hilos)` : "Hilos desconocidos";
  }
  async function guardarConfigCable(ev) {
    ev.preventDefault();
    const c = cableEnConfig;
    const r = await Redes.llamar("configurar_cable", { cable_id: c.id, mufa_id: st.mufaId, hilos: $("mu-cb-hilos").value || null,
                                                       hilos_por_buffer: Number($("mu-cb-buffer").value), version: c.version });
    if (!r.ok) { Redes.estadoEn($("mu-cb-estado"), r.error, "error"); return; }
    $("modal-mu-cable").hidden = true;
    recargar(r);
  }

  // ------------------------------------------------------------------ cliente en un hilo (de manera individual)
  /** The identified clients OF THIS MUFA, the only ones that can be put on one of its fibres from the list (no clients of other mufas or zones, so nobody is put on a
   *  fibre by mistake): the ones the diagram lists in it and the ones on the output of its splitters; no repeats. Another client has to be typed on purpose. */
  function clientesConocidos() {
    const vistos = new Map();
    const agregar = (c) => {
      if (!c || !(c.codigo_cliente || c.nombre || c.id_servicio)) return;
      const clave = `${c.codigo_cliente || ""}|${c.nombre || ""}|${c.id_servicio || ""}`.toLowerCase();
      if (!vistos.has(clave)) vistos.set(clave, { codigo_cliente: c.codigo_cliente || "", nombre: c.nombre || "", id_servicio: c.id_servicio || "", elemento_id: c.elemento_id || null });
    };
    (st.datos.clientes || []).forEach(agregar);
    st.splitters.forEach((s) => Object.values(s.servicios || {}).forEach(agregar));
    return [...vistos.values()].sort((a, b) => (a.codigo_cliente || a.nombre).localeCompare(b.codigo_cliente || b.nombre));
  }

  // where a client can be: on a fibre ({hilo}) or on an output of a splitter ({splitter, numero})
  const clavePuerto = (sid, n) => `${sid}:${n}`;
  const mismoLugar = (a, b) => !!a && !!b && (a.hilo != null ? a.hilo === b.hilo : (a.hilo == null && b.hilo == null && a.splitter === b.splitter && a.numero === b.numero));
  // who a client is: its code and then its service ID (the same code and name with another ID is another service: both can be in the mufa); without a code, its name
  const claveCliente = (k) => (k.codigo_cliente ? `${String(k.codigo_cliente).toUpperCase()}|${String(k.id_servicio || "").replace(/\s+/g, "").toUpperCase()}`
    : `|${String(k.nombre || k.id_servicio || "").toLowerCase()}`);
  const lugarDe = (arg) => (arg !== null && typeof arg === "object" ? arg : { hilo: arg });

  /** What is saved at a place (a client with its version), or null. */
  function guardadoEn(l) {
    if (l.hilo != null && l.segmento) return (fibraPorId(l.hilo)[1] || {}).cliente_segmento || null;
    if (l.hilo != null) return (fibraPorId(l.hilo)[1] || {}).cliente || null;
    return ((st.splitters.get(l.splitter) || {}).servicios || {})[l.numero] || null;
  }
  /** The client that is at a place now: what is waiting to be saved, else what is saved; null when there is none. */
  function clienteEn(l) {
    if (l.hilo != null && l.segmento) return clienteDeSegmento(l.hilo);
    if (l.hilo != null) return clienteDeHilo(l.hilo);
    const pendiente = st.puertoClientes.get(clavePuerto(l.splitter, l.numero));
    if (pendiente) return pendiente.quitar ? null : pendiente;
    return guardadoEn(l);
  }
  function textoLugar(l) {
    if (l.hilo != null && l.segmento) { const [c, f] = fibraPorId(l.hilo); return f ? `segmento del hilo ${f.numero} de ${c.nombre}` : "el segmento de un hilo"; }
    if (l.hilo != null) { const [c, f] = fibraPorId(l.hilo); return f ? `hilo ${f.numero} de ${c.nombre}` : "un hilo"; }
    const sp = st.splitters.get(l.splitter);
    return `salida ${l.numero} de ${sp ? sp.nombre : "un splitter"}`;
  }
  function fijarCliente(l, k, n = 1) {
    const g = guardadoEn(l), version = g && g.version != null ? g.version : undefined;
    const datos = { codigo_cliente: k.codigo_cliente || "", nombre: k.nombre || "", id_servicio: k.id_servicio || "", elemento_id: k.elemento_id || null, hilo_cliente: n, version };
    if (l.hilo != null && l.segmento) st.hiloSegmento.set(l.hilo, { hilo_id: l.hilo, ...datos });
    else if (l.hilo != null) st.hiloClientes.set(l.hilo, { hilo_id: l.hilo, ...datos });
    else st.puertoClientes.set(clavePuerto(l.splitter, l.numero), { splitter: l.splitter, numero: l.numero, ...datos });
  }
  function retirarCliente(l) {
    const g = guardadoEn(l);
    const mapa = l.hilo != null ? (l.segmento ? st.hiloSegmento : st.hiloClientes) : st.puertoClientes, clave = l.hilo != null ? l.hilo : clavePuerto(l.splitter, l.numero);
    if (g) mapa.set(clave, l.hilo != null ? { hilo_id: l.hilo, quitar: true, version: g.version } : { splitter: l.splitter, numero: l.numero, quitar: true, version: g.version });
    else mapa.delete(clave);                                        // it was only waiting to be saved
  }
  /** Where a client of this mufa is now (the first of its places: a fibre or a splitter output), or null. */
  function lugarDeCliente(k) { const l = lugaresDeCliente(k)[0]; return l ? l.lugar : null; }

  function abrirClienteHilo(arg) {
    if (!st.puedeEditar) return;
    const lugar = lugarDe(arg);
    if (lugar.hilo != null ? !fibraPorId(lugar.hilo)[1] : !st.splitters.has(lugar.splitter)) return;
    const actual = clienteEn(lugar), conocidos = clientesConocidos(), form = $("mu-hc-form");
    st.hiloCliente = { lugar, conocidos };
    // where each known client already is (the fibres and splitter outputs of this mufa), so a client is not put twice by mistake
    const donde = (k) => { const l = lugarDeCliente(k); return l ? textoLugar(l) : null; };
    $("mu-hc-titulo").textContent = `Cliente del ${textoLugar(lugar)}`;
    form.querySelector(".vp-fila").hidden = !!lugar.segmento;                         // a client on the segment of a fibre has no fibres of its own to count
    form.elements.conocido.innerHTML = (conocidos.length ? `<option value="">— Elija un cliente de ${esc(st.datos.mufa.nombre)} —</option>` : `<option value="">Esta mufa no tiene clientes en su lista</option>`)
      + conocidos.map((k, i) => `<option value="${i}">${esc(textoCliente(k) || k.id_servicio)}${k.id_servicio ? ` · ${esc(k.id_servicio)}` : ""}${donde(k) ? ` — ya está en ${esc(donde(k))}` : ""}</option>`).join("");
    const indice = actual ? conocidos.findIndex((k) => claveCliente(k) === claveCliente(actual)) : -1;
    form.elements.conocido.value = indice >= 0 ? String(indice) : "";
    form.elements.manual.checked = !!actual && indice < 0;                          // a client that is not in the list stays editable
    form.elements.codigo.value = actual ? actual.codigo_cliente || "" : "";
    form.elements.nombre.value = actual ? actual.nombre || "" : "";
    form.elements.servicio.value = actual ? actual.id_servicio || "" : "";
    st.hiloCliente.elemento = actual ? actual.elemento_id || null : null;
    st.hiloCliente.buscado = false;
    form.elements.hilos.value = actual ? infoCliente(actual).hilos : 1;
    form.elements.hilocliente.value = actual ? actual.hilo_cliente || 1 : 1;
    form.elements.buscar.value = "";
    form.elements.encontrado.innerHTML = "";
    form.elements.encontrado.hidden = true;
    modoManualCliente();
    $("mu-hc-error").textContent = "";
    $("modal-mu-hcliente").hidden = false;
    (form.elements.manual.checked ? form.elements.codigo : form.elements.conocido).focus();
  }

  /** A client chosen in the dialog: its number of fibres, and the first of them that is still free (the one to put here). */
  function sugerirHilos(k) {
    const f = $("mu-hc-form"), hilos = k ? infoCliente(k).hilos : 1;
    f.elements.hilos.value = hilos;
    f.elements.hilocliente.value = (k && primerHiloLibre(k, hilos)) || 1;
  }

  /** The three boxes can only be typed in when «Escribir otro cliente» is ticked; otherwise they show the client chosen from the list. */
  function modoManualCliente() {
    const f = $("mu-hc-form"), manual = f.elements.manual.checked;
    ["codigo", "nombre", "servicio"].forEach((n) => { f.elements[n].readOnly = !manual; });
    f.elements.conocido.disabled = manual;
    if (manual) { f.elements.conocido.value = ""; st.hiloCliente.elemento = null; }
  }

  function guardarClienteHilo(ev) {
    ev.preventDefault();
    const form = $("mu-hc-form"), { lugar } = st.hiloCliente;
    const codigo = form.elements.codigo.value.trim().toUpperCase(), nombre = form.elements.nombre.value.trim(), servicio = form.elements.servicio.value.trim();
    if (!form.elements.manual.checked && form.elements.conocido.value === "" && !st.hiloCliente.buscado) { $("mu-hc-error").textContent = "Elija un cliente de la lista de esta mufa, búsquelo en toda la red o marque «Crear un cliente nuevo»"; return; }
    if (!(codigo || nombre || servicio)) { $("mu-hc-error").textContent = "Escriba el código, el nombre o el ID de servicio del cliente"; return; }
    if (codigo && !/^C\d{3,7}$/.test(codigo)) { $("mu-hc-error").textContent = "El código es una C seguida de números (por ejemplo C23839)"; return; }
    if (lugar.segmento) {                                                              // on the segment of the fibre: the client as it is, no fibres to count
      antesDeCambiar();
      fijarCliente(lugar, { codigo_cliente: codigo, nombre, id_servicio: servicio, elemento_id: st.hiloCliente.elemento || null }, 1);
      $("modal-mu-hcliente").hidden = true;
      dibujar();
      return;
    }
    const hilos = Number(form.elements.hilos.value), hilo = Number(form.elements.hilocliente.value);
    if (!Number.isInteger(hilos) || hilos < 1 || hilos > 48) { $("mu-hc-error").textContent = "Los hilos del cliente van de 1 a 48"; return; }
    if (!Number.isInteger(hilo) || hilo < 1 || hilo > hilos) { $("mu-hc-error").textContent = `El hilo del cliente en este lugar va de 1 a ${hilos}`; return; }
    const k = { codigo_cliente: codigo, nombre, id_servicio: servicio, elemento_id: st.hiloCliente.elemento || null };
    const otros = lugaresDeCliente(k).filter((x) => !mismoLugar(x.lugar, lugar));
    if (otros.some((x) => x.n === hilo)) { $("mu-hc-error").textContent = `El hilo ${hilo} de este cliente ya llega a ${textoLugar(otros.find((x) => x.n === hilo).lugar)}`; return; }
    const masAlto = Math.max(hilo, ...otros.map((x) => x.n));
    if (hilos < masAlto) { $("mu-hc-error").textContent = `El cliente ya usa su hilo ${masAlto}: no puede tener menos de ${masAlto} hilos`; return; }
    antesDeCambiar();
    fijarCliente(lugar, k, hilo);
    if (hilos !== infoCliente(k).hilos) guardarInfoCliente(k, { hilos });
    $("modal-mu-hcliente").hidden = true;
    dibujar();
  }

  function quitarClienteHilo(arg) {
    const lugar = lugarDe(arg);
    if (!clienteEn(lugar)) return;
    antesDeCambiar();
    retirarCliente(lugar);
    dibujar();
  }

  /** Put a fibre of a client at a place: dragged from the palette (the first free fibre of the client), or moved from where it was (`origen`), or the fibre `n` of the
   *  client taken from its card. A client with one fibre is in one place (it moves); one with several can be in as many places as fibres, each with its own. */
  function asignarCliente(destino, k, origen = null, n = null) {
    if (!st.puedeEditar) return false;
    const actual = clienteEn(destino), nombre = textoCliente(k) || k.id_servicio;
    if (actual && claveCliente(actual) === claveCliente(k) && (!origen || mismoLugar(origen, destino))) { dibujar(); return false; }
    if (actual) { mensaje(`En ${textoLugar(destino)} ya está ${claveCliente(actual) === claveCliente(k) ? "otro hilo de este cliente" : `el cliente ${textoCliente(actual) || actual.id_servicio}`}: quítelo antes`, "error"); dibujar(); return false; }
    const hilos = infoCliente(k).hilos, lugares = lugaresDeCliente(k);
    const antes = origen || (hilos <= 1 && lugares.length ? lugares[0].lugar : null);          // one fibre: it moves, it is not left in two places
    const hecho = antes ? lugares.find((x) => mismoLugar(x.lugar, antes)) : null;
    const hilo = n ?? (hecho ? hecho.n : primerHiloLibre(k, hilos));
    if (hilo == null) { mensaje(`Todos los hilos de ${nombre} ya están conectados: aumente sus hilos (doble clic en el cliente)`, "error"); dibujar(); return false; }
    if (lugares.some((x) => x.n === hilo && !(antes && mismoLugar(x.lugar, antes)))) { mensaje(`El hilo ${hilo} de ${nombre} ya está conectado a otro lugar`, "error"); dibujar(); return false; }
    antesDeCambiar();
    if (antes) retirarCliente(antes);
    fijarCliente(destino, k, hilo);
    st.seleccion = [destino.hilo != null ? { tipo: "hilo", id: destino.hilo } : { tipo: "splitter", id: destino.splitter }];
    dibujar();
    mensaje(`${nombre}${hilos > 1 ? ` (hilo ${hilo})` : ""} ${antes ? "movido" : "asignado"} a ${textoLugar(destino)}`, "ok");
    return true;
  }

  /** Right click on an output of a splitter: put a client on it (one of the mufa, one found in the whole network, or a new one typed in the same window), change or take it off. */
  function menuSalida(evt, lugar) {
    if (!st.puedeEditar) return;
    const menu = $("mu-menu"), cl = clienteEn(lugar);
    menu.innerHTML = `<li data-mu-cl-editar="1">${cl ? "Cambiar el cliente de esta salida…" : "Asignar un cliente a esta salida…"}</li>`
      + (cl ? `<li data-mu-cl-ruta="1">Ruta de fusión de este cliente…</li><li data-mu-cl-baja="1">${infoCliente(cl).baja ? "Reactivar al cliente" : "Dar de baja al cliente"}</li><li data-mu-cl-quitar="1">Quitar ${infoCliente(cl).hilos > 1 ? `este hilo del cliente (${esc(cl.codigo_cliente || cl.nombre || "")}, H${cl.hilo_cliente || 1})` : `el cliente (${esc(cl.codigo_cliente || cl.nombre || "")})`}</li>` : "");
    menu.dataset.lugar = JSON.stringify(lugar);
    menu.style.left = `${evt.clientX}px`;
    menu.style.top = `${evt.clientY}px`;
    menu.hidden = false;
  }

  /** Right click on a client object: change it or take it off. */
  function menuCliente(evt, lugar) {
    if (!st.puedeEditar) return;
    const menu = $("mu-menu"), cl = clienteEn(lugar);
    if (!cl) return;
    menu.innerHTML = `<li data-mu-cl-editar="1">Cambiar el cliente o sus hilos…</li><li data-mu-cl-ruta="1">Ruta de fusión de este cliente…</li><li data-mu-cl-quitar="1">Quitar ${infoCliente(cl).hilos > 1 ? `este hilo del cliente (${esc(cl.codigo_cliente || cl.nombre || "")}, H${cl.hilo_cliente || 1})` : `el cliente (${esc(cl.codigo_cliente || cl.nombre || "")})`}</li>`;
    menu.dataset.lugar = JSON.stringify(lugar);
    menu.style.left = `${evt.clientX}px`;
    menu.style.top = `${evt.clientY}px`;
    menu.hidden = false;
  }

  /** The fusion route of a client according to the diagrams (what is saved): from its H1, mufa by mufa, up to the splitter it is connected to; the node when it
   *  is at the tip of the mufa and there is no splitter on the way. */
  async function abrirRutaFusion(lugar) {
    if (nCambios()) { mensaje("Guarde los cambios de la mufa primero: la ruta de fusión se arma con lo guardado", "error"); return; }
    const pedido = lugar.hilo != null ? { mufa_id: st.mufaId, hilo_id: lugar.hilo } : { mufa_id: st.mufaId, splitter_id: lugar.splitter, numero: lugar.numero };
    if ((lugar.hilo != null ? lugar.hilo : lugar.splitter) == null || typeof (lugar.hilo != null ? lugar.hilo : lugar.splitter) !== "number") { mensaje("Guarde la mufa primero", "error"); return; }
    const k = clienteEn(lugar);
    const r = await Redes.llamar("ruta_fusion_cliente", pedido);
    if (!r.ok) { mensaje(r.error, "error"); return; }
    $("mu-rf-titulo").textContent = `Ruta de fusión${k ? ` de ${textoCliente(k)}` : ""}`;
    $("mu-rf-nota").textContent = {
      splitter: "Del H1 del cliente, siguiendo la fusión hasta el splitter al que está conectado.",
      nodo: "El cliente está en punta con la mufa y no hay splitter en su camino: la fusión sigue hasta el nodo.",
      sin_continuidad: "La fusión no llega a un splitter ni a un nodo con lo que hay en los diagramas.",
    }[r.fin] || "";
    $("mu-rf-lista").innerHTML = r.plan.lineas.map((t) => `<li>${esc(t)}</li>`).join("");
    $("mu-rf-avisos").innerHTML = (r.avisos || []).map((a) => `<div>${esc(a)}</div>`).join("");
    $("modal-mu-rf").hidden = false;
  }

  // the palette: the clients of this mufa as objects to drag onto a fibre
  function pintarPaleta() {
    const lista = $("mu-paleta-lista");
    if (!lista) return;
    const conocidos = clientesConocidos();
    $("mu-clientes").textContent = conocidos.length ? `Clientes (${conocidos.length})` : "Clientes";
    $("mu-clientes").disabled = !conocidos.length;
    if (!conocidos.length) $("mu-paleta").hidden = true;
    st.paleta = conocidos;
    lista.innerHTML = conocidos.map((k, i) => {
      const lg = lugarDeCliente(k);
      return `<div class="mu-pal-item${lg ? " puesto" : ""}" draggable="${st.puedeEditar}" data-i="${i}" title="${esc(textoCliente(k))}">`
        + `<svg viewBox="0 0 32 32" width="28" height="28" aria-hidden="true"><circle cx="16" cy="16" r="14" fill="#d8f3e0" stroke="#2e9d4a" stroke-width="2"/>`
        + `<path d="M8 17V15L16 7l8 8v2h-2v7H10v-7z" fill="#fff" stroke="#14532d" stroke-width="1.6" stroke-linejoin="round"/><rect x="14" y="18" width="4" height="6" fill="#2e9d4a"/></svg>`
        + `<span class="mu-pal-texto"><b>${esc(k.codigo_cliente || k.id_servicio || "—")}</b><small>${esc(k.nombre || "")}${lg ? ` · en ${esc(textoLugar(lg))}` : ""}</small></span></div>`;
    }).join("");
  }

  function iniciarPaleta() {
    const lista = $("mu-paleta-lista"), konva = $("mu-konva");
    lista.addEventListener("dragstart", (e) => {
      const it = e.target.closest(".mu-pal-item");
      if (!it || !st.puedeEditar) { e.preventDefault(); return; }
      st.clienteArrastrado = st.paleta[Number(it.dataset.i)];
      e.dataTransfer.setData("text/plain", textoCliente(st.clienteArrastrado));
      e.dataTransfer.effectAllowed = "move";
      tooltip(null);
    });
    lista.addEventListener("dragend", () => { st.clienteArrastrado = null; marcarDestino(null); });
    const sobre = (e) => { st.stage.setPointersPositions(e); return puertoClienteCercano(puntoLienzo()); };
    konva.addEventListener("dragover", (e) => {
      if (!st.clienteArrastrado) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      marcarDestino(sobre(e));
    });
    konva.addEventListener("dragleave", () => { if (st.clienteArrastrado) marcarDestino(null); });
    konva.addEventListener("drop", (e) => {
      if (!st.clienteArrastrado) return;
      e.preventDefault();
      const d = sobre(e), k = st.clienteArrastrado;
      st.clienteArrastrado = null;
      marcarDestino(null);
      if (!d) { mensaje("Suelte el cliente sobre el círculo de un hilo o sobre una salida de splitter", "error"); return; }
      asignarCliente(d.lugar, k);
    });
    $("mu-clientes").addEventListener("click", () => { $("mu-paleta").hidden = !$("mu-paleta").hidden; });
    $("mu-paleta-cerrar").addEventListener("click", () => { $("mu-paleta").hidden = true; });
  }

  async function cargarMufa(id) {
    const r = await Redes.llamar("mufa", { mufa_id: id });
    if (!r.ok) { mensaje(r.error, "error"); return false; }
    cargar(r);
    st.mufaId = id;
    cargarPlegados();
    st.nodo = null;
    document.querySelectorAll("#modal-mufa .mu-edicion").forEach((g) => { g.hidden = !st.puedeEditar; });
    pintarMigas();
    dibujar();
    ajustar();
    if (window.BandejasMufa) window.BandejasMufa.pintar();
    cargarNodo();
    return true;
  }

  /** The server already saved (tray view: model, move a splice…): show what it returned. */
  function recargar(r) {
    cargar(r);
    pintarMigas();
    dibujar();
    if (window.BandejasMufa) window.BandejasMufa.pintar();
  }

  // ------------------------------------------------------------------ resumen (sección 8 del plan de migración)
  const NOMBRE_FORMATO = { domo: "domo", horizontal: "cierre horizontal", desconocido: "formato desconocido" };
  const NOMBRE_MIGRACION = { automatica: "migrada (automática)", en_revision: "migrada · en revisión", validada: "validada", editada: "migrada · editada" };

  /** Model, fibres spliced / free / on a splitter, trays used and the migration state of the mufa. */
  function pintarResumen() {
    const r = st.datos;
    if (!r) return;
    const m = r.modelo;
    const enSplitter = new Set(), empalmados = new Set();
    st.conexiones.forEach((x) => {
      const hilos = [x.a, x.b].filter((e) => e.hilo != null).map((e) => e.hilo);
      const aSplitter = [x.a, x.b].some((e) => e.splitter != null);
      hilos.forEach((h) => (aSplitter ? enSplitter : empalmados).add(h));
    });
    const total = st.cables.reduce((n, c) => n + c.fibras.length, 0);
    const libres = total - enSplitter.size - empalmados.size;
    const usadas = m ? new Set([...st.conexiones.values()].filter((x) => x.bandeja).map((x) => x.bandeja)
      .concat((r.bandejas || []).filter((b) => b.splitter_id).map((b) => b.numero))).size : 0;
    const est = (v) => (v ? ` <span class="mu-insignia estimado" title="${esc(m.motivo || "")}">estimado</span>` : "");
    const partes = [
      m ? `<b>Mufa de ${m.capacidad}</b> · ${NOMBRE_FORMATO[m.formato] || m.formato} · ${m.bandejas} bandejas de ${m.empalmes_por_bandeja}${est(m.modelo_estimado)}`
        : (["mufa"].includes(r.mufa.tipo) && r.mufa.subtipo !== "reserva" ? "Sin modelo de mufa" : ""),
      `Hilos: <b>${empalmados.size}</b> empalmados · <b>${enSplitter.size}</b> en splitter · <b>${libres}</b> libres`
        + (r.mufa.estado_migracion && !st.conexiones.size && total ? ' · <span class="mu-insignia sin-diagramar">sin diagramar</span>' : ""),
      m ? `Bandejas usadas: <b>${usadas}</b> de ${m.bandejas}` : "",
      r.mufa.estado_migracion ? `<span class="mu-insignia ${r.mufa.estado_migracion}">${NOMBRE_MIGRACION[r.mufa.estado_migracion] || r.mufa.estado_migracion}</span>` : "",
      m && (m.avisos || []).length ? `<span class="mu-insignia aviso" title="${esc(m.avisos.join("\n"))}">⚠ ${m.avisos.length} aviso${m.avisos.length > 1 ? "s" : ""}</span>` : "",
      r.mufa.estado_migracion && !st.conexiones.size && total && st.puedeEditar
        ? '<button type="button" class="btn btn-chico" data-mu-diagramar="1" title="Dibujar las fusiones de esta mufa a mano">Diagramar ahora</button>' : "",
      st.colorPor === "fuente" ? '<span class="mu-leyenda"><i style="border-color:#0a9d57"></i>verificado / Excel<i style="border-color:#1f6feb"></i>texto Visio'
        + '<i style="border-color:#f08c00"></i>dibujo Visio<i class="punteada" style="border-color:#9aa3ad"></i>estimado</span>' : "",
    ].filter(Boolean);
    $("mu-resumen").innerHTML = partes.join('<span class="mu-sep">|</span>');
  }

  /** Opens the editor of a project mufa (from the map editor: Enter / double click). */
  async function abrir(mufaId, nombre) {
    $("modal-mufa").hidden = false;
    crearStage();
    st.migas = [{ id: mufaId, nombre: nombre || "Mufa" }];
    if (!(await cargarMufa(mufaId))) { $("modal-mufa").hidden = true; return; }
    st.migas[0].nombre = st.datos.mufa.nombre;
    pintarMigas();
    ajustarAnimacion();
  }

  async function confirmarSalida(destino) {
    if (!nCambios()) return true;
    if (!st.puedeEditar) return true;
    const guardarAntes = await Redes.confirmar(`Hay ${nCambios()} cambio(s) sin guardar en ${st.datos.mufa.nombre}. `
      + `¿Guardarlos antes de ${destino}? (Cancelar: se queda aquí)`, "Guardar y seguir");
    return guardarAntes ? aplicar() : false;
  }

  async function navegar(otro) {
    if (!["mufa", "nodo", "odf"].includes(otro.tipo)) { mensaje(`${otro.nombre} es un ${otro.tipo}: no tiene editor de mufa`, "error"); return; }
    if (!(await confirmarSalida(`abrir ${otro.nombre}`))) return;
    const i = st.migas.findIndex((m) => m.id === otro.id);
    st.migas = i >= 0 ? st.migas.slice(0, i + 1) : [...st.migas, { id: otro.id, nombre: otro.nombre }];
    await cargarMufa(otro.id);
  }

  // ------------------------------------------------------------------ el nodo en su lienzo: sus ODF, sus OLT y la mufa donde se conectará
  // The node is the physical place: when it is opened its ODFs (a tile for each port) and its OLTs (a circle for each fibre, the free ones in light blue) are drawn at the left, in
  // the order of the chain OLT → ODF → cable → mufa; the lines are the links already made. While the node has no cable to a mufa the nearest one is drawn dashed, with the button
  // that connects it. A click on any of them opens «ODF y OLT» (redes/nodo.js), where they are edited.
  const NODO_X_OLT = -780, NODO_X_ODF = -330, NODO_TILE = 20, NODO_PASO = 23;

  async function cargarNodo() {
    st.nodo = null;
    if (!st.datos || st.datos.mufa.tipo !== "nodo") return;
    const id = st.mufaId, r = await Redes.llamar("nodo", { nodo_id: id });
    if (!r.ok || st.mufaId !== id) return;
    st.nodo = r;
    dibujar();
    ajustar();
  }

  function marcoNodo(g, ancho, alto, color, discontinuo = false) {
    g.add(new Konva.Rect({ width: ancho, height: alto, fill: "#fff", stroke: color, strokeWidth: 1.6, cornerRadius: 8, dash: discontinuo ? [7, 5] : null, shadowColor: "#000", shadowOpacity: 0.08, shadowBlur: 6, name: "marco" }));
  }
  const abrirNodoModal = () => { if (window.Nodo) window.Nodo.abrir(st.mufaId); };

  function tarjetaOdf(o, x, y) {
    const cols = o.columnas, filas = Math.ceil(o.puertos / cols), ancho = Math.max(170, cols * NODO_PASO + 20), alto = 48 + filas * NODO_PASO + 10;
    const g = new Konva.Group({ x, y, name: "nodo-odf" });
    marcoNodo(g, ancho, alto, "#2e9d4a");
    g.add(new Konva.Text({ x: 10, y: 7, width: ancho - 20, text: o.nombre, fontSize: 13, fontStyle: "bold", fill: "#14532d", wrap: "none", ellipsis: true, listening: false }));
    g.add(new Konva.Text({ x: 10, y: 24, width: ancho - 20, text: `ODF · ${o.puertos} puertos · ${o.libres} libres`, fontSize: 10.5, fill: "#5b6270", listening: false }));
    for (let i = 0; i < o.puertos; i++) {
      const n = i + 1, e = st.nodo.enlaces.find((q) => q.odf_id === o.id && q.odf_puerto === n);
      const tx = 10 + (i % cols) * NODO_PASO, ty = 44 + Math.floor(i / cols) * NODO_PASO;
      const baldosa = new Konva.Group({ x: tx, y: ty });
      baldosa.add(new Konva.Rect({ width: NODO_TILE, height: NODO_TILE, cornerRadius: 4, fill: e ? "#dbe8ff" : "#dff5e5", stroke: e ? "#1f6feb" : "#2e9d4a", strokeWidth: 1.5 }));
      baldosa.add(new Konva.Text({ width: NODO_TILE, y: 6, align: "center", text: String(n), fontSize: 8, fontStyle: "bold", fill: e ? "#1e3a8a" : "#14532d", listening: false }));
      baldosa.on("mouseenter", () => tooltip(`<div class="mu-tt-titulo">${esc(o.nombre)} · puerto ${n}</div><div>${e ? `Ocupado: ${esc(e.olt_nombre)} (hilo ${e.olt_puerto})${e.hilo_numero ? ` · ${esc(e.cable_nombre)} hilo ${e.hilo_numero}${e.destino_nombre ? ` → ${esc(e.destino_nombre)}` : ""}` : ""}` : "Libre"}</div><div class="mu-tt-sec">Clic: abrir ODF y OLT</div>`));
      baldosa.on("mouseleave", () => tooltip(null));
      g.add(baldosa);
      st.nodoPuertos.set(`odf:${o.id}:${n}`, { x: x + tx + NODO_TILE / 2, y: y + ty + NODO_TILE / 2, lado: 1, izq: x + tx, der: x + tx + NODO_TILE });
    }
    g.on("click tap", abrirNodoModal);
    g.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; });
    g.on("mouseleave", () => { st.stage.container().style.cursor = ""; });
    st.capa.add(g);
    return y + alto;
  }

  function tarjetaOlt(o, x, y) {
    const cols = Math.min(o.puertos, 8), filas = Math.ceil(o.puertos / cols), paso = 24, ancho = Math.max(190, cols * paso + 24), alto = 60 + filas * paso + 8;
    const g = new Konva.Group({ x, y, name: "nodo-olt" });
    marcoNodo(g, ancho, alto, "#1f6feb");
    g.add(new Konva.Text({ x: 10, y: 7, width: ancho - 20, text: o.nombre, fontSize: 13, fontStyle: "bold", fill: "#1e3a8a", wrap: "none", ellipsis: true, listening: false }));
    g.add(new Konva.Text({ x: 10, y: 24, width: ancho - 20, text: `OLT · ${o.puertos} hilos · ${o.libres} libres`, fontSize: 10.5, fill: "#5b6270", listening: false }));
    g.add(new Konva.Text({ x: 10, y: 38, width: ancho - 20, text: "celeste = hilo libre · azul = en uso", fontSize: 9, fill: "#8a93a1", listening: false }));
    for (let i = 0; i < o.puertos; i++) {
      const n = i + 1, e = st.nodo.enlaces.find((q) => q.olt_id === o.id && q.olt_puerto === n);
      const cx = 20 + (i % cols) * paso, cy = 64 + Math.floor(i / cols) * paso;
      const c = new Konva.Circle({ x: cx, y: cy, radius: 9, fill: e ? "#1f6feb" : "#ffffff", stroke: e ? "#0b3d91" : COLOR_LIBRE, strokeWidth: e ? 1.5 : 2.5 });
      c.on("mouseenter", () => tooltip(`<div class="mu-tt-titulo">${esc(o.nombre)} · hilo ${n}</div><div>${e ? `En uso${e.odf_nombre ? `: ${esc(e.odf_nombre)} puerto ${e.odf_puerto}` : ""}${e.hilo_numero ? ` · ${esc(e.cable_nombre)} hilo ${e.hilo_numero}${e.destino_nombre ? ` → ${esc(e.destino_nombre)}` : ""}` : ""}` : "Libre: sin ODF ni mufa"}</div><div class="mu-tt-sec">Clic: abrir ODF y OLT</div>`));
      c.on("mouseleave", () => tooltip(null));
      g.add(c);
      if (o.puertos <= 64) g.add(new Konva.Text({ x: cx - 9, y: cy - 4.5, width: 18, align: "center", text: String(n), fontSize: 8, fill: e ? "#fff" : "#0b6a9b", listening: false }));
      st.nodoPuertos.set(`olt:${o.id}:${n}`, { x: x + cx, y: y + cy, lado: 1, der: x + cx + 9 });
    }
    g.on("click tap", abrirNodoModal);
    g.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; });
    g.on("mouseleave", () => { st.stage.container().style.cursor = ""; });
    st.capa.add(g);
    return y + alto;
  }

  /** The nearest mufa, dashed: «the mufa where the connection will be made», with the button that makes the cable. */
  function tarjetaMufaNodo(m, x, y) {
    const g = new Konva.Group({ x, y, name: "nodo-mufa" });
    marcoNodo(g, 250, 124, "#6b7280", true);
    g.add(new Konva.Text({ x: 12, y: 8, width: 226, text: "Mufa donde se conectará", fontSize: 11, fill: "#6b7280", listening: false }));
    g.add(new Konva.Text({ x: 12, y: 26, width: 226, text: m.nombre, fontSize: 14, fontStyle: "bold", fill: "#b91c1c", wrap: "none", ellipsis: true, listening: false }));
    g.add(new Konva.Text({ x: 12, y: 46, width: 226, text: `la más cercana al nodo (${m.distancia_m < 1000 ? `${Math.round(m.distancia_m)} m` : `${(m.distancia_m / 1000).toFixed(1)} km`}) · sin cable todavía`, fontSize: 10.5, fill: "#5b6270", listening: false }));
    if (st.puedeEditar) {
      const b = new Konva.Group({ x: 12, y: 78 });
      b.add(new Konva.Rect({ width: 226, height: 30, fill: "#e7f0ff", stroke: "#1f6feb", cornerRadius: 5 }));
      b.add(new Konva.Text({ x: 0, y: 9, width: 226, align: "center", text: "Conectar el nodo con un cable…", fontSize: 12, fill: "#1e429f", listening: false }));
      b.on("click tap", (e) => { e.cancelBubble = true; pedirConexionNodo(m); });
      b.on("mouseenter", () => { st.stage.container().style.cursor = "pointer"; });
      b.on("mouseleave", () => { st.stage.container().style.cursor = ""; });
      g.add(b);
    }
    st.capa.add(g);
  }

  function dibujarNodo() {
    st.nodoPuertos = new Map();
    const d = st.nodo;
    if (!d || st.datos.mufa.tipo !== "nodo") return;
    let yOdf = 30, yOlt = 30;
    d.odfs.forEach((o) => { yOdf = tarjetaOdf(o, NODO_X_ODF, yOdf) + 24; });
    d.olts.forEach((o) => { yOlt = tarjetaOlt(o, NODO_X_OLT, yOlt) + 24; });
    if (!d.odfs.length && !d.olts.length) {
      const g = new Konva.Group({ x: NODO_X_OLT, y: 30, name: "nodo-vacio" });
      marcoNodo(g, 690, 70, "#9aa3ad", true);
      g.add(new Konva.Text({ x: 14, y: 12, width: 662, text: "Este nodo todavía no tiene ODF ni OLT. Ábralos en «ODF y OLT» (pestaña Inicio) para agregarlos: aquí se verán con sus puertos y sus hilos libres.", fontSize: 12, fill: "#5b6270", lineHeight: 1.3, listening: false }));
      g.on("click tap", abrirNodoModal);
      st.capa.add(g);
    }
    if (d.mufa_cercana && !st.cables.some((c) => c.otro.tipo === "mufa")) {
      const yCables = Math.max(30, ...st.cables.filter((c) => c.lado === "salida").map((c) => c.y + altoCable(c) + 30));
      tarjetaMufaNodo(d.mufa_cercana, COL_DER, yCables);
    }
  }

  /** The links of the node as lines: OLT fibre → ODF port → fibre of the cable that goes to a mufa (drawn with the connections, so they follow the cables). */
  function lineasNodo() {
    const d = st.nodo;
    if (!d || !st.nodoPuertos) return;
    let k = 0;
    const poli = (a, b, color, ancho = 2.5) => {
      const mx = (a.x + b.x) / 2;
      if (enOla()) {                                                       // «sueltos»: the links of the node flow as waves too (a gentle S when both ends are at about the same height)
        const alcance = Math.max(50, Math.min(260, Math.abs(b.x - a.x) * 0.5)), onda = Math.abs(b.y - a.y) < 40 ? 10 * (k++ % 2 ? -1 : 1) : 0;
        st.capaLineas.add(new Konva.Line({ points: [a.x, a.y, a.x + alcance, a.y - onda, b.x - alcance, b.y + onda, b.x, b.y], bezier: true, stroke: color, strokeWidth: ancho, lineCap: "round", listening: false, name: "enlace-nodo" }));
        return;
      }
      st.capaLineas.add(new Konva.Line({ points: [a.x, a.y, mx, a.y, mx, b.y, b.x, b.y], stroke: color, strokeWidth: ancho, lineJoin: "round", listening: false, name: "enlace-nodo" }));
    };
    const media = (l) => l.reduce((m, q) => m + q, 0) / l.length;
    const patch = new Map(), plegados = new Map();                          // OLT↔ODF links per pair of cards, and the fibres of a CLOSED buffer per ODF: each group is drawn as ONE line (the ports are seen opening the buffer)
    d.enlaces.forEach((e) => {
      const o = st.nodoPuertos.get(`olt:${e.olt_id}:${e.olt_puerto}`), f = e.odf_id ? st.nodoPuertos.get(`odf:${e.odf_id}:${e.odf_puerto}`) : null, c = e.hilo_id ? posicion(`h:${e.hilo_id}`) : null;
      if (o && f) { const k2 = `${e.olt_id}:${e.odf_id}`; if (!patch.has(k2)) patch.set(k2, []); patch.get(k2).push({ o, f }); }
      const desde = f ? { x: f.der, y: f.y } : o ? { x: o.der, y: o.y } : null;
      if (!desde || !c) return;
      const [cab, fib] = e.hilo_id ? fibraPorId(e.hilo_id) : [];
      if (cab && fib && estaPlegado(cab, bufferDe(cab, fib.numero))) {
        const k2 = `${e.odf_id || `o${e.olt_id}`}:${cab.id}:${bufferDe(cab, fib.numero)}`;
        if (!plegados.has(k2)) plegados.set(k2, []);
        plegados.get(k2).push({ desde, c });
      } else poli(desde, c, "#2e9d4a");
    });
    patch.forEach((l) => {
      if (l.length === 1) { poli({ x: l[0].o.der, y: l[0].o.y }, { x: l[0].f.izq, y: l[0].f.y }, "#1f6feb"); return; }
      poli({ x: Math.max(...l.map((q) => q.o.der)), y: media(l.map((q) => q.o.y)) }, { x: Math.min(...l.map((q) => q.f.izq)), y: media(l.map((q) => q.f.y)) }, "#1f6feb", 4.5);
    });
    plegados.forEach((l) => {
      if (l.length === 1) { poli(l[0].desde, l[0].c, "#2e9d4a"); return; }
      poli({ x: Math.max(...l.map((q) => q.desde.x)), y: media(l.map((q) => q.desde.y)) }, { x: l[0].c.x, y: media(l.map((q) => q.c.y)), salida: l[0].c.salida }, "#2e9d4a", 4.5);
    });
  }

  function pedirConexionNodo(m) {
    st.conexionNodo = m;
    $("mu-nc-info").textContent = `Se conectará ${st.datos.mufa.nombre} con ${m.nombre}.`;
    $("mu-nc-error").textContent = "";
    $("modal-mu-nodo-cable").hidden = false;
  }

  async function conectarNodo(ev) {
    ev.preventDefault();
    const m = st.conexionNodo;
    if (nCambios() && !(await aplicar())) return;
    const r = await Redes.llamar("conectar_nodo_mufa", { nodo_id: st.mufaId, mufa_id: m.id, hilos: Number($("mu-nc-form").elements.hilos.value) });
    if (!r.ok) { $("mu-nc-error").textContent = (r.errores ? Object.values(r.errores).join(" · ") : r.error); return; }
    $("modal-mu-nodo-cable").hidden = true;
    await cargarMufa(st.mufaId);
    mensaje(`Nodo conectado a ${m.nombre}: asigne los hilos del cable a los de la OLT en «ODF y OLT»`, "ok");
  }

  // ------------------------------------------------------------------ acometidas (cables nuevos que salen de la mufa)
  async function abrirAcometidaNueva() {
    if (!st.puedeEditar) return;
    if (nCambios() && !(await aplicar())) return;                                  // the acometida is made on what is saved
    const f = $("mu-an-form");
    f.elements.nombre.value = "";
    f.elements.hilos.value = "2";
    $("mu-an-error").textContent = "";
    $("modal-mu-aco-nueva").hidden = false;
    f.elements.nombre.focus();
  }

  async function crearAcometida(ev) {
    ev.preventDefault();
    const f = $("mu-an-form");
    const r = await Redes.llamar("crear_acometida", { mufa_id: st.mufaId, nombre: f.elements.nombre.value, hilos: Number(f.elements.hilos.value) });
    if (!r.ok) { $("mu-an-error").textContent = (r.errores ? Object.values(r.errores).join(" · ") : r.error); return; }
    $("modal-mu-aco-nueva").hidden = true;
    recargar(r);
    mensaje(`${r.acometida.nombre}: acometida de ${r.acometida.hilos} hilos creada. Clic derecho en un hilo para asignarle un cliente; arrastre de un hilo a otro para conectarlo`, "ok");
  }

  async function abrirAcometida(c) {
    if (!st.puedeEditar) return;
    if (nCambios() && !(await aplicar())) return;
    const cable = st.cables.find((x) => x.id === c.id) || c, f = $("mu-ac-form");
    st.acometida = cable;
    $("mu-ac-titulo").textContent = `Acometida ${cable.nombre}`;
    $("mu-ac-info").textContent = `${cable.hilos ?? "?"} hilos · ${cable.tipo} · el otro extremo ${["mufa", "nodo", "odf"].includes(cable.otro.tipo) ? `está conectado a ${cable.otro.nombre}` : "todavía no está conectado a una mufa"}.`;
    f.elements.nombre.value = cable.nombre;
    f.elements.destino.innerHTML = `<option value="">${["mufa", "nodo", "odf"].includes(cable.otro.tipo) ? "— Dejarlo como está —" : "— Sin conectar —"}</option>`;
    $("mu-ac-error").textContent = "";
    $("modal-mu-aco").hidden = false;
    const r = await Redes.llamar("acometida_mufas", { mufa_id: st.mufaId });
    if (r.ok) f.elements.destino.innerHTML += r.mufas.map((m) => `<option value="${m.id}">${esc(m.nombre)}${m.distancia_m != null ? ` · a ${m.distancia_m < 1000 ? `${Math.round(m.distancia_m)} m` : `${(m.distancia_m / 1000).toFixed(1)} km`}` : ""}</option>`).join("");
  }

  async function guardarAcometida(ev) {
    ev.preventDefault();
    const f = $("mu-ac-form"), c = st.acometida;
    const r = await Redes.llamar("actualizar_acometida", { mufa_id: st.mufaId, cable_id: c.id, nombre: f.elements.nombre.value, destino_mufa_id: f.elements.destino.value || null });
    if (!r.ok) { $("mu-ac-error").textContent = (r.errores ? Object.values(r.errores).join(" · ") : r.error); return; }
    $("modal-mu-aco").hidden = true;
    recargar(r);
    mensaje(f.elements.destino.value ? "Acometida conectada a la mufa elegida" : "Acometida guardada", "ok");
  }

  async function eliminarAcometida() {
    const c = st.acometida;
    if (!c || !(await Redes.confirmar(`¿Eliminar la acometida «${c.nombre}»? Se borran sus conexiones y los clientes que tiene en sus hilos.`, "Eliminar"))) return;
    const r = await Redes.llamar("eliminar_acometida", { mufa_id: st.mufaId, cable_id: c.id });
    if (!r.ok) { $("mu-ac-error").textContent = (r.errores ? Object.values(r.errores).join(" · ") : r.error); return; }
    $("modal-mu-aco").hidden = true;
    recargar(r);
    mensaje("Acometida eliminada", "ok");
  }

  // ------------------------------------------------------------------ mufa en continuidad (mufas de corte)
  /** The fibres written («1-12, 15») go from one cable to the other with the same number: the mufa makes those fusions and the rest are left alone. */
  async function abrirContinuidad() {
    const f = $("mu-ct-form"), error = $("mu-ct-error");
    // the window always opens: what stops it is said inside it (a message outside could go unseen)
    if (st.puedeEditar && nCambios() && !(await aplicar())) return;                  // what is pending is saved first: the continuity is made on what is saved
    const props = st.datos.mufa.propiedades || {};
    const entradas = Array.isArray(props.continuidades) ? props.continuidades : (props.continuidad && props.continuidad.conexiones ? [props.continuidad] : []);
    const previa = entradas.length ? entradas[entradas.length - 1] : null;                     // the pair of the last application is offered again; what is written is a NEW application (it adds)
    let problema = "";
    if (!st.puedeEditar) problema = "No tiene permiso para editar esta mufa: la continuidad solo la puede poner quien edita el proyecto.";
    else if (st.cables.length < 2) problema = `Esta mufa tiene ${st.cables.length} cable${st.cables.length === 1 ? "" : "s"}: necesita dos cables (el que llega y el que sale) para poner hilos en continuidad.`;
    const opciones = st.cables.map((c) => `<option value="${c.id}">${esc(c.nombre)} (${c.hilos == null ? "?" : c.hilos} hilos)</option>`).join("");
    f.elements.a.innerHTML = f.elements.b.innerHTML = opciones;
    if (st.cables.length >= 2) {
      const [a, b] = previa && previa.cables ? previa.cables : [st.cables[0].id, st.cables[1].id];
      f.elements.a.value = String(a); f.elements.b.value = String(b);
    }
    f.elements.hilos.value = "";
    f.elements.tipo.value = "continuidad";
    const nombreCable = (id) => (st.cables.find((c) => c.id === id) || {}).nombre || `cable ${id}`;
    $("mu-ct-actual").hidden = !entradas.length;
    $("mu-ct-actual").innerHTML = entradas.length ? `<b>Ya empalmados:</b> ${entradas.map((e) => `${esc(nombreCable(e.cables[0]))} ↔ ${esc(nombreCable(e.cables[1]))}: hilos ${esc(e.hilos || "—")}`).join(" · ")}` : "";
    [...f.elements].forEach((x) => { if (x.name) x.disabled = !!problema; });
    f.querySelector("[type=submit]").disabled = !!problema;
    $("mu-ct-quitar").hidden = !entradas.length || !!problema;
    error.textContent = problema;
    $("modal-mu-cont").hidden = false;
    if (!problema) f.elements.hilos.focus();
  }

  async function aplicarContinuidad(ev, quitar = false) {
    if (ev) ev.preventDefault();
    const f = $("mu-ct-form");
    const r = await Redes.llamar("continuidad_mufa", { mufa_id: st.mufaId, cable_a: Number(f.elements.a.value), cable_b: Number(f.elements.b.value), hilos: f.elements.hilos.value, quitar, tipo: f.elements.tipo.value });
    if (!r.ok) { $("mu-ct-error").textContent = r.error; return; }
    $("modal-mu-cont").hidden = true;
    recargar(r);
    const c = r.continuidad || { hilos: [], saltados: [], texto: "" };
    mensaje(quitar ? "Hilos desempalmados" : `Empalmados (${f.elements.tipo.selectedOptions[0].textContent.replace(/ \(.*\)$/, "").toLowerCase()}): hilos ${c.texto || "—"}${c.saltados.length ? ` · ya tenían conexión y se respetaron: ${c.saltados.join(", ")}` : ""}`, "ok");
  }

  // ------------------------------------------------------------------ exportar (PNG / PDF)
  /** The whole mufa as it is drawn (cables, splitters, clients, connections) on white, without the grid, at up to 2x. Returns a PNG data URL, or null when it is empty. */
  function imagenMufa() {
    const rects = [st.capa, st.capaLineas].map((c) => c.getClientRect({ relativeTo: st.stage })).filter((r) => r.width > 0 || r.height > 0);
    if (!rects.length) return null;
    const x0 = Math.min(...rects.map((r) => r.x)), y0 = Math.min(...rects.map((r) => r.y));
    const x1 = Math.max(...rects.map((r) => r.x + r.width)), y1 = Math.max(...rects.map((r) => r.y + r.height));
    const margen = 30, ancho = x1 - x0 + 2 * margen, alto = y1 - y0 + 2 * margen;
    const ratio = Math.max(0.5, Math.min(2, 14000 / Math.max(ancho, alto)));
    const antes = { s: st.stage.scaleX(), x: st.stage.x(), y: st.stage.y(), w: st.stage.width(), h: st.stage.height() };
    try {
      st.stage.scale({ x: 1, y: 1 });
      st.stage.position({ x: margen - x0, y: margen - y0 });
      st.stage.size({ width: ancho, height: alto });
      st.fondo.destroyChildren();                                                // no grid: white paper
      st.fondo.add(new Konva.Rect({ x: x0 - margen, y: y0 - margen, width: ancho, height: alto, fill: "#ffffff", listening: false }));
      st.stage.draw();
      return st.stage.toDataURL({ pixelRatio: ratio, mimeType: "image/png" });
    } finally {
      st.stage.size({ width: antes.w, height: antes.h });
      st.stage.scale({ x: antes.s, y: antes.s });
      st.stage.position({ x: antes.x, y: antes.y });
      pintarFondo();
      st.stage.draw();
      moverNotas();
    }
  }

  async function exportar(tipo) {
    if (!st.datos) return;
    if (!Redes.api || !Redes.api.guardar_imagen) { mensaje("Exportar no está disponible aquí", "error"); return; }
    const url = imagenMufa();
    if (!url) { mensaje("La mufa está vacía: no hay qué exportar", "error"); return; }
    mensaje(`Preparando el ${tipo.toUpperCase()}…`, "cargando");
    let r;
    try { r = await Redes.api.guardar_imagen(st.datos.mufa.nombre || "Mufa", url, tipo); } catch (e) { r = { ok: false, error: `No se pudo exportar: ${e}` }; }       // the notice never stays «preparing»
    if (r && r.ok) mensaje(`Mufa guardada en ${r.ruta}`, "ok");
    else mensaje(r && r.cancelado ? "" : (r && r.error) || "No se pudo exportar", r && r.cancelado ? "" : "error");
  }

  function cambiosParaGuardar() {
    const salida = { posiciones: st.cables.filter((c) => c.movido).map((c) => ({ cable_id: c.id, x: Math.round(c.x), y: Math.round(c.y),
                                                                                  version: c.pos_version ?? null, espejo: !!c.espejo })),
                     splitters: [], conectores: [], conexiones: [], hilos: [...st.hilos.values()], hilo_clientes: [...st.hiloClientes.values(), ...[...st.hiloSegmento.values()].map((x) => ({ ...x, segmento: true }))], clientes_mufa: [...st.clientesMufa.values()],
                     puerto_clientes: [...st.puertoClientes.values()].filter((x) => x.quitar ? st.splitters.has(x.splitter) : (st.splitters.get(x.splitter) || { salidas: 0 }).salidas >= x.numero), notas: [] };
    st.sucios.forEach((k) => {
      const [tabla, ...resto] = k.split(":");
      const id = resto.join(":");
      const o = st[tabla].get(/^n\d+$/.test(id) ? id : Number(id));
      if (o) salida[tabla].push({ ...o, x: Math.round(o.x ?? 0), y: Math.round(o.y ?? 0) });
    });
    Object.entries(st.borrados).forEach(([tabla, m]) => m.forEach((version, id) => salida[tabla].push({ id, version, eliminar: true })));
    return salida;
  }

  async function aplicar() {
    if (!st.puedeEditar) return false;
    if (!nCambios()) return true;
    $("mu-aplicar").disabled = $("mu-guardar").disabled = true;
    const r = await Redes.llamar("guardar_mufa", { mufa_id: st.mufaId, cambios: cambiosParaGuardar() });
    $("mu-guardar").disabled = false;
    if (!r.ok) {
      actualizarBarra();
      if (r.conflicto && await Redes.confirmar(`${r.error}\n\n¿Recargar la mufa? Sus cambios sin guardar se pierden.`, "Recargar")) {
        await cargarMufa(st.mufaId);
      } else if (!r.conflicto) mensaje(r.error, "error");
      return false;
    }
    const vista = { x: st.stage.x(), y: st.stage.y(), s: st.stage.scaleX() };
    cargar(r);
    dibujar();
    st.stage.scale({ x: vista.s, y: vista.s });
    st.stage.position({ x: vista.x, y: vista.y });
    pintarFondo(); moverNotas();
    mensaje(`Mufa ${st.datos.mufa.nombre} guardada`, "ok");
    if (window.Trazado) window.Trazado.refrescar();          // the open trace may have changed
    return true;
  }

  /** Phase 5: traces the selected fibre (the trace reads what is saved: apply first if needed). */
  async function trazarHilo(hiloId) {
    if (!window.Trazado || hiloId == null) return;
    if (nCambios() && st.puedeEditar) {
      if (!(await Redes.confirmar(`El trazado usa lo guardado y hay ${nCambios()} cambio(s) sin guardar. ¿Aplicarlos y trazar?`, "Aplicar y trazar"))) return;
      if (!(await aplicar())) return;
    }
    await window.Trazado.abrir({ hilo_id: hiloId });
  }

  async function cerrar(guardarAntes) {
    if (guardarAntes) { if (!(await aplicar())) return; }
    else if (nCambios() && st.puedeEditar
             && !(await Redes.confirmar(`Hay ${nCambios()} cambio(s) sin guardar en ${st.datos.mufa.nombre}. ¿Cerrar sin guardar?`, "Cerrar sin guardar"))) return;
    $("modal-mufa").hidden = true;
    ajustarAnimacion();                                                              // nothing moves behind a closed editor
    ocultarMenu();
    tooltip(null);
    if (window.visor && window.visor.aparte === "mufa") window.visor.cerrarVentana();      // in its own window, closing the editor closes the window
  }

  /** «Ventana aparte»: the mufa being edited moves to a window of its own (it can go out of the program, beside the Visio diagram).
   *  Unsaved changes are asked about first; the in-program editor closes. */
  async function abrirAparte() {
    if (!window.visor || !window.visor.abrirVentana) return;
    if (!(await confirmarSalida("abrirla en una ventana aparte"))) return;
    const r = await window.visor.abrirVentana("mufa", { id: st.mufaId, nombre: st.datos.mufa.nombre });
    if (!r.ok) return;
    $("modal-mufa").hidden = true;
    ocultarMenu();
    tooltip(null);
  }

  // ------------------------------------------------------------------ eventos
  function teclado(e) {
    if ($("modal-mufa").hidden || !$("modal-mu-objeto").hidden || !$("modal-mu-nota").hidden || !$("modal-confirmar").hidden) return;
    const encima = ["modal-mu-modelo", "modal-mu-cable", "modal-mu-hcliente", "modal-mu-rf", "modal-mu-cont", "modal-mu-aco-nueva", "modal-mu-aco", "modal-mu-nodo-cable"].filter((id) => !$(id).hidden);
    if (encima.length) {
      if (e.key === "Escape") encima.forEach((id) => { $(id).hidden = true; });
      return;
    }
    if (document.body.classList.contains("visio-al-lado") && e.key === "Escape") return;    // Escape closes the Visio beside it first
    if (e.target.closest && e.target.closest("input, textarea, select")) return;
    const ctrl = e.ctrlKey || e.metaKey;
    if (e.key === "Escape") { e.stopPropagation(); if (!$("mu-menu").hidden) ocultarMenu(); else cerrar(false); }
    else if (ctrl && e.key.toLowerCase() === "z") { e.preventDefault(); deshacer(); }
    else if (ctrl && e.key.toLowerCase() === "y") { e.preventDefault(); rehacer(); }
    else if (ctrl && e.key.toLowerCase() === "s") { e.preventDefault(); aplicar(); }
    else if (e.key === "Delete" || e.key === "Supr") { e.preventDefault(); eliminarSeleccion(); }
    else if (!ctrl && e.key.toLowerCase() === "t" && st.seleccion.length === 1 && st.seleccion[0].tipo === "hilo") {
      e.preventDefault(); trazarHilo(st.seleccion[0].id);
    }
    else if (e.key === "Enter") {
      const s = st.seleccion[0];
      if (s && s.tipo === "cable") { e.preventDefault(); navegar(st.cables.find((c) => c.id === s.id).otro); }
      else if (s && s.tipo === "hilo") { e.preventDefault(); navegar(fibraPorId(s.id)[0].otro); }
      else if (s && (s.tipo === "splitter" || s.tipo === "conector") && st.puedeEditar) {
        e.preventDefault(); abrirObjeto(s.tipo, (s.tipo === "splitter" ? st.splitters : st.conectores).get(s.id));
      }
    }
    e.stopImmediatePropagation();
  }

  function conectar() {
    $("mu-cerrar").addEventListener("click", () => cerrar(false));
    $("mu-guardar").addEventListener("click", () => cerrar(true));
    $("mu-aplicar").addEventListener("click", aplicar);
    $("mu-aparte").addEventListener("click", abrirAparte);
    $("mu-max").addEventListener("click", () => { st.maximizado = !st.maximizado; $("modal-mufa").classList.toggle("maximizado", st.maximizado); });
    $("mu-splitter").addEventListener("click", () => abrirObjeto("splitter", null));
    $("mu-conector").addEventListener("click", () => abrirObjeto("conector", null));
    $("mu-nota").addEventListener("click", () => abrirNota(null));
    $("mu-ob-form").addEventListener("submit", aceptarObjeto);
    $("mu-no-aceptar").addEventListener("click", aceptarNota);
    $("mu-eliminar").addEventListener("click", eliminarSeleccion);
    $("mu-deshacer").addEventListener("click", deshacer);
    $("mu-rehacer").addEventListener("click", rehacer);
    $("mu-ordenar").addEventListener("click", () => { antesDeCambiar(); distribuirFaltantes(true); dibujar(); ajustar(); });
    const zoom = (factor, fijo) => {                             // from the centre of the canvas
      const viejo = st.stage.scaleX(), nuevo = Math.max(0.15, Math.min(4, fijo || viejo * factor)), cx = st.stage.width() / 2, cy = st.stage.height() / 2;
      const punto = { x: (cx - st.stage.x()) / viejo, y: (cy - st.stage.y()) / viejo };
      st.stage.scale({ x: nuevo, y: nuevo });
      st.stage.position({ x: cx - punto.x * nuevo, y: cy - punto.y * nuevo });
      pintarFondo(); moverNotas();
    };
    $("mu-acercar").addEventListener("click", () => zoom(1.25));
    $("mu-alejar").addEventListener("click", () => zoom(1 / 1.25));
    $("mu-zoom").addEventListener("click", () => zoom(1, 1));
    $("mu-ajustar").addEventListener("click", ajustar);
    $("mu-estado").addEventListener("change", (e) => { const s = st.seleccion[0]; if (s && s.tipo === "hilo") cambiarEstado(s.id, e.target.value); });
    $("mu-diagrama").addEventListener("click", async () => {         // phase 6: the logical diagram from this mufa
      if (!window.DiagramaLogico || !st.datos) return;
      const proyecto = st.datos.proyecto.id, inicio = `e:${st.mufaId}`;
      await cerrar(false);
      if ($("modal-mufa").hidden) window.DiagramaLogico.abrir(proyecto, { inicio });
    });
    $("mu-sangria").addEventListener("click", alternarSangria);
    $("mu-tipo-conexion").addEventListener("change", (e) => cambiarTipoElegidas(e.target.value));
    $("mu-trazar").addEventListener("click", () => { const s = st.seleccion[0]; if (s && s.tipo === "hilo") trazarHilo(s.id); });
    iniciarPaleta();
    $("mu-hc-form").addEventListener("submit", guardarClienteHilo);
    $("mu-hc-cancelar").addEventListener("click", () => { $("modal-mu-hcliente").hidden = true; });
    ["mu-rf-x", "mu-rf-cerrar"].forEach((id) => $(id).addEventListener("click", () => { $("modal-mu-rf").hidden = true; }));
    $("mu-rf-copiar").addEventListener("click", async () => {
      const texto = [...$("mu-rf-lista").children].map((li, i) => `${i + 1}. ${li.textContent}`).join("\n");
      try { await navigator.clipboard.writeText(texto); mensaje("Ruta de fusión copiada", "ok"); } catch (e) { mensaje("No se pudo copiar: seleccione el texto y cópielo", "error"); }
    });
    $("mu-hc-form").elements.manual.addEventListener("change", () => { modoManualCliente(); if ($("mu-hc-form").elements.manual.checked) $("mu-hc-form").elements.codigo.focus(); });
    $("mu-hc-form").elements.conocido.addEventListener("change", (e) => {          // a client of the list fills the three boxes
      const k = e.target.value === "" ? null : st.hiloCliente.conocidos[Number(e.target.value)];
      if (!k) { st.hiloCliente.elemento = null; ["codigo", "nombre", "servicio"].forEach((n) => { $("mu-hc-form").elements[n].value = ""; }); sugerirHilos(null); return; }
      const f = $("mu-hc-form");
      f.elements.codigo.value = k.codigo_cliente; f.elements.nombre.value = k.nombre; f.elements.servicio.value = k.id_servicio;
      st.hiloCliente.elemento = k.elemento_id;
      st.hiloCliente.buscado = false;
      sugerirHilos(k);
    });
    // search of a client in the whole network: the one picked fills the three boxes, as one of the list does
    let esperaBusqueda = null;
    $("mu-hc-form").elements.buscar.addEventListener("input", (e) => {
      clearTimeout(esperaBusqueda);
      const texto = e.target.value.trim(), lista = $("mu-hc-form").elements.encontrado;
      if (texto.length < 2) { lista.hidden = true; lista.innerHTML = ""; return; }
      esperaBusqueda = setTimeout(async () => {
        const r = await Redes.llamar("buscar_clientes", { texto });
        if (e.target.value.trim() !== texto) return;                              // they kept typing: this answer is old
        const clientes = r && r.ok ? r.clientes || [] : [];
        st.hiloCliente.encontrados = clientes;
        lista.innerHTML = clientes.length
          ? clientes.map((k, i) => `<option value="${i}">${esc([k.codigo_cliente, k.nombre, k.id_servicio].filter(Boolean).join(" · "))}${k.mufa ? ` — en ${esc(k.mufa)}` : ""}</option>`).join("")
          : `<option disabled>Ningún cliente coincide</option>`;
        lista.hidden = false;
      }, 250);
    });
    $("mu-hc-form").elements.encontrado.addEventListener("change", (e) => {
      const k = (st.hiloCliente.encontrados || [])[Number(e.target.value)];
      if (!k) return;
      const f = $("mu-hc-form");
      f.elements.manual.checked = false; modoManualCliente();
      f.elements.conocido.value = "";
      f.elements.codigo.value = k.codigo_cliente; f.elements.nombre.value = k.nombre; f.elements.servicio.value = k.id_servicio;
      st.hiloCliente.elemento = k.elemento_id || null;
      st.hiloCliente.buscado = true;
      sugerirHilos(k);
      $("mu-hc-error").textContent = "";
    });
    $("mu-no-fondo").addEventListener("input", (e) => { st.colorNota.fondo = e.target.value; });
    $("mu-no-texto").addEventListener("input", (e) => { st.colorNota.texto = e.target.value; });
    $("mu-no-colores-quitar").addEventListener("click", () => { st.colorNota = { fondo: null, texto: null }; $("mu-no-fondo").value = "#fff8c6"; $("mu-no-texto").value = "#222222"; });
    $("mu-continuidad").addEventListener("click", () => { abrirContinuidad(); });
    $("mu-nodo").addEventListener("click", () => { if (window.Nodo) window.Nodo.abrir(st.mufaId); });
    $("mu-nc-form").addEventListener("submit", conectarNodo);
    ["mu-nc-x", "mu-nc-cancelar"].forEach((id) => $(id).addEventListener("click", () => { $("modal-mu-nodo-cable").hidden = true; }));
    document.addEventListener("nodo-datos", (e) => { if (st.datos && st.datos.mufa.tipo === "nodo" && e.detail && e.detail.nodo.id === st.mufaId && !$("modal-mufa").hidden) { st.nodo = e.detail; dibujar(); } });
    $("mu-acometida").addEventListener("click", () => { abrirAcometidaNueva(); });
    $("mu-an-form").addEventListener("submit", crearAcometida);
    ["mu-an-x", "mu-an-cancelar"].forEach((id) => $(id).addEventListener("click", () => { $("modal-mu-aco-nueva").hidden = true; }));
    $("mu-ac-form").addEventListener("submit", guardarAcometida);
    $("mu-ac-eliminar").addEventListener("click", eliminarAcometida);
    ["mu-ac-x", "mu-ac-cerrar"].forEach((id) => $(id).addEventListener("click", () => { $("modal-mu-aco").hidden = true; }));
    $("mu-baja").addEventListener("click", () => alternarBaja());
    // the ribbon: the tab chosen shows its panel (and is remembered)
    const ribbon = $("modal-mufa");
    const verPestana = (k) => {
      ribbon.querySelectorAll("[data-rb-pestana]").forEach((x) => { const on = x.dataset.rbPestana === k; x.classList.toggle("activa", on); x.setAttribute("aria-selected", on ? "true" : "false"); });
      ribbon.querySelectorAll("[data-rb-panel]").forEach((x) => { x.hidden = x.dataset.rbPanel !== k; });
      try { localStorage.setItem("mufa-pestana", k); } catch (e) { /* not remembered */ }
    };
    ribbon.querySelectorAll("[data-rb-pestana]").forEach((x) => x.addEventListener("click", () => verPestana(x.dataset.rbPestana)));
    try { const k = localStorage.getItem("mufa-pestana"); if (k && ribbon.querySelector(`[data-rb-panel="${k}"]`)) verPestana(k); } catch (e) { /* the first tab */ }
    $("mu-ct-form").addEventListener("submit", aplicarContinuidad);
    $("mu-ct-quitar").addEventListener("click", () => aplicarContinuidad(null, true));
    ["mu-ct-x", "mu-ct-cancelar"].forEach((id) => $(id).addEventListener("click", () => { $("modal-mu-cont").hidden = true; }));
    $("mu-png").addEventListener("click", () => exportar("png"));
    $("mu-pdf").addEventListener("click", () => exportar("pdf"));
    $("mu-visio").addEventListener("click", verVisio);
    $("mu-validar").addEventListener("click", validar);
    conectarAsignarVisio();
    $("mu-colores").addEventListener("change", (e) => { st.colorPor = e.target.value; dibujarConexiones(); pintarResumen(); });
    $("mu-animar").value = st.animar ? "1" : "0";
    $("mu-animar").addEventListener("change", (e) => { st.animar = e.target.value !== "0"; guardarPref("mufa-animar", st.animar ? "1" : "0"); dibujarConexiones(); });
    $("mu-hilos-vista").value = st.vistaHilos;
    $("mu-hilos-vista").addEventListener("change", (e) => { st.vistaHilos = e.target.value === "sueltos" ? "sueltos" : "rectos"; guardarPref("mufa-hilos", st.vistaHilos); dibujar(); });
    $("mu-plegar").addEventListener("click", () => plegarTodos(true));
    $("mu-desplegar").addEventListener("click", () => plegarTodos(false));
    $("mu-cb-form").addEventListener("submit", guardarConfigCable);
    $("mu-cb-hilos").addEventListener("change", mostrarConfig);
    $("mu-cb-buffer").addEventListener("change", mostrarConfig);
    $("mu-resumen").addEventListener("click", (e) => {
      if (!e.target.closest("[data-mu-diagramar]")) return;
      if (window.BandejasMufa && window.BandejasMufa.visible) window.BandejasMufa.alternar();
      if (window.RedMufas) window.RedMufas.ocultar();
      mensaje("Arrastre desde un hilo hasta otro hilo o un puerto de splitter para dibujar cada fusión; lo que dibuje queda como verificado (usuario)", "ok");
    });
    document.addEventListener("trazado", () => { if (st.stage && st.datos && !$("modal-mufa").hidden) dibujar(); });
    document.querySelectorAll("[data-mu-alinear]").forEach((b) => b.addEventListener("click", () => alinear(b.dataset.muAlinear)));
    $("mu-menu").addEventListener("click", (e) => {
      const li = e.target.closest("li");
      if (!li) return;
      if (li.dataset.muClBaja) { alternarBaja(clienteEn(JSON.parse($("mu-menu").dataset.lugar))); ocultarMenu(); return; }
      if (li.dataset.muClEditar || li.dataset.muClQuitar || li.dataset.muClRuta) {
        const lugar = JSON.parse($("mu-menu").dataset.lugar);
        if (li.dataset.muClRuta) abrirRutaFusion(lugar); else if (li.dataset.muClEditar) abrirClienteHilo(lugar); else quitarClienteHilo(lugar);
        ocultarMenu();
        return;
      }
      const hilo = Number($("mu-menu").dataset.hilo);
      if (li.dataset.muTrazar) trazarHilo(hilo);
      if (li.dataset.muEstado) cambiarEstado(hilo, li.dataset.muEstado);
      if (li.dataset.muCliente) abrirClienteHilo(hilo);
      if (li.dataset.muSegmento) abrirClienteHilo({ hilo, segmento: true });
      if (li.dataset.muSegmentoQuitar) quitarClienteHilo({ hilo, segmento: true });
      if (li.dataset.muClienteRuta) abrirRutaFusion({ hilo });
      if (li.dataset.muClienteQuitar) quitarClienteHilo(hilo);
      if (li.dataset.muQuitar) { st.seleccion = [{ tipo: "conexion", id: /^n\d+$/.test(li.dataset.muQuitar) ? li.dataset.muQuitar : Number(li.dataset.muQuitar) }]; eliminarSeleccion(); }
      ocultarMenu();
    });
    // «Leyenda»: what each colour means, in a panel that floats under the ribbon (the ribbon keeps its height)
    const leyenda = (abrir) => {
      if (abrir) $("mu-leyenda-panel").style.left = `${Math.max(8, $("mu-leyenda").getBoundingClientRect().left - $("mu-leyenda-panel").parentElement.getBoundingClientRect().left)}px`;
      $("mu-leyenda-panel").hidden = !abrir; $("mu-leyenda").setAttribute("aria-expanded", abrir ? "true" : "false"); $("mu-leyenda").classList.toggle("activo", abrir); };
    $("mu-leyenda").addEventListener("click", (e) => { e.stopPropagation(); leyenda($("mu-leyenda-panel").hidden); });
    document.addEventListener("click", (e) => { if (!$("mu-leyenda-panel").hidden && !e.target.closest("#mu-leyenda-panel")) leyenda(false); });
    ribbon.querySelectorAll("[data-rb-pestana]").forEach((x) => x.addEventListener("click", () => leyenda(false)));
    document.addEventListener("keydown", teclado, true);
    conectarNotas();
  }

  document.addEventListener("DOMContentLoaded", conectar);
  if (document.readyState !== "loading") conectar();

  window.EditorMufa = { abrir, cerrar, aplicar, abrirAparte, trazarHilo, _st: st, _ruta: ruta, _seleccionar: seleccionar,
    /** automated checks: connect two port keys as if dragged with the mouse */
    _conectar(desde, hasta) {
      if (!st.puertos.get(desde) || !st.puertos.get(hasta)) return false;
      unirPuertos(desde, hasta);
      return true;
    },
    _navegar: navegar, _abrirObjeto: abrirObjeto, _ajustar: ajustar,
    /** for the tray view (bandejas.js): pending changes, and redraw with what the server returned */
    cambios: nCambios, recargar, fibraPorId, describir };
})();
