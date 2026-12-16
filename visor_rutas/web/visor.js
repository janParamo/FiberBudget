/* Visor de rutas – Fiber Budget.
 * Toda la lógica de negocio está en Python (visor_rutas/calculo.py), que se llama con
 * window.pywebview.api.calcular(texto). Este archivo solo dibuja y maneja la interfaz.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const MAX_HISTORIAL = 10;
  const IMAN_PX = 12;               // a measurement click this close to a route point or marker snaps to it
  const COLORES = {
    ruta: "#FFD400", rutaBorde: "#1a1a1a", aproximada: "#FF8C00", acometida: "#00E65A",
    conexion: "#00C846", cliente: "#E61E1E", mufa: "#FF8C00", mufaBorde: "#5A2600",
    nodo: "#2878FF", poste: "#FFFFFF", posteNuevo: "#9A9A9A", medida: "#00E5FF", fibra: "#7B2FBE",
    buscada: "#E01B84", posteMarcado: "#00A651",
  };

  let api = null;
  let cfg = null;
  let mapa = null;
  let datos = null;                 // last calcular_ruta result
  let calculando = false;
  let iniciado = false;
  const historial = [];
  const capas = {};
  let puntosIman = [];              // L.LatLng the measuring tool snaps to
  const postesMarcados = new Set(); // indexes of datos.postes_nuevos marked as existing (clicked on the map)

  // ------------------------------------------------------------------ utilidades
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, dec = 1) => Number(v).toLocaleString("en-US",
    { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const metros = (v, dec = 1) => `${num(v, dec)} m`;
  const coordTexto = (lat, lon) => `${Number(lat).toFixed(6)}, ${Number(lon).toFixed(6)}`;
  const mismoPunto = (a, b) => Math.abs(a.lat - b.lat) < 1e-9 && Math.abs(a.lon - b.lon) < 1e-9;

  // «Ventana aparte»: el diagrama Visio o el editor de una mufa en su propia ventana de Windows (visor.html?ventana=diagrama|mufa&nombre=…).
  const VENTANA = (() => {
    // the parameters travel after «#»: WebView2 turns a «?» of a file URL into part of the file name (ERR_FILE_NOT_FOUND)
    const q = new URLSearchParams(location.hash.replace(/^#/, "")), tipo = q.get("ventana");
    if (tipo !== "diagrama" && tipo !== "mufa" && tipo !== "esquema") return null;
    let archivos = [];                                              // the diagram files the opener sent (a fusion-route stop has no node to search by)
    try { const crudo = JSON.parse(q.get("archivos") || "[]"); archivos = Array.isArray(crudo) ? crudo.filter((f) => f && /^[0-9a-f]{32}$/i.test(String(f.md5 || ""))) : []; } catch (e) { archivos = []; }
    return { tipo, nombre: q.get("nombre") || "", id: Number(q.get("id")) || null, indice: Number(q.get("indice")) || 0, nodo_id: Number(q.get("nodo")) || null,
             titulo: q.get("t") || document.title, archivos };
  })();
  if (VENTANA) { document.body.classList.add("ventana-aparte"); document.title = VENTANA.titulo; }

  let relojMensaje = null;
  /** Aviso flotante sobre la barra inferior. «cargando» se queda hasta el siguiente mensaje; los demás se van solos (en una ventana aparte se quedan). */
  function mensaje(texto, tipo = "") {
    const caja = $("mensaje");
    caja.className = "mensaje" + (tipo && tipo !== "cargando" ? " " + tipo : "");
    $("spinner").hidden = tipo !== "cargando";
    $("mensaje-texto").textContent = texto;
    $("mensaje-texto").title = texto;
    clearTimeout(relojMensaje);
    // A «cargando» notice has no end of its own (whoever asked for it replaces it when the work ends), but one that was never replaced (an error in between, a request that
    // never answers) must not stay on screen for ever: it goes away after a while (the notice that replaces it, if any, is a new call and restarts the clock).
    // (a window of its own — mufa editor, schema — also lets its notices go; only an error of a diagram window stays: the window has nothing else to show)
    if (!(VENTANA && tipo === "error")) relojMensaje = setTimeout(() => caja.classList.add("oculto"), tipo === "cargando" ? 45000 : tipo === "error" ? 12000 : 7000);
  }

  async function copiar(texto, avisoOk) {
    if (!api) return;
    try {
      const r = await api.copiar(texto);
      if (r && r.ok) mensaje(avisoOk, "ok");
      else mensaje((r && r.error) || "No se pudo copiar", "error");
    } catch (e) {
      mensaje("No se pudo copiar: " + e, "error");
    }
  }

  // ------------------------------------------------------------------ íconos SVG
  function pin(color, ancho, alto) {
    const html = `<svg width="${ancho}" height="${alto}" viewBox="0 0 30 42">
      <path d="M15 41C15 41 2 24.5 2 15a13 13 0 0 1 26 0c0 9.5-13 26-13 26z"
            fill="${color}" stroke="#1a1a1a" stroke-width="2"/>
      <circle cx="15" cy="15" r="5.5" fill="#fff" stroke="#1a1a1a" stroke-width="1.5"/></svg>`;
    return L.divIcon({ className: "icono", html, iconSize: [ancho, alto], iconAnchor: [ancho / 2, alto - 1],
                       popupAnchor: [0, -alto + 4], tooltipAnchor: [0, -alto + 2] });
  }
  function circulo(color, diametro, borde = "#1a1a1a", grosor = 2) {
    const r = diametro / 2;
    const html = `<svg width="${diametro}" height="${diametro}">
      <circle cx="${r}" cy="${r}" r="${r - grosor / 2}" fill="${color}" stroke="${borde}" stroke-width="${grosor}"/></svg>`;
    return L.divIcon({ className: "icono", html, iconSize: [diametro, diametro], iconAnchor: [r, r],
                       popupAnchor: [0, -r], tooltipAnchor: [0, -r] });
  }
  function rombo(color, lado) {
    const h = lado / 2;
    const html = `<svg width="${lado}" height="${lado}">
      <path d="M${h} 1 L${lado - 1} ${h} L${h} ${lado - 1} L1 ${h} Z" fill="${color}" stroke="#0b1f4d" stroke-width="2"/></svg>`;
    return L.divIcon({ className: "icono", html, iconSize: [lado, lado], iconAnchor: [h, h],
                       popupAnchor: [0, -h], tooltipAnchor: [0, -h] });
  }
  const iconoVacio = () => L.divIcon({ className: "icono", html: "", iconSize: [0, 0] });
  const ICONOS = {};
  function crearIconos() {
    ICONOS.conexion = pin(COLORES.conexion, 34, 48);
    ICONOS.cliente = pin(COLORES.cliente, 34, 48);
    ICONOS.buscada = pin(COLORES.buscada, 34, 48);
    ICONOS.mufaRuta = circulo(COLORES.mufa, 16);
    ICONOS.mufaIntervenida = circulo(COLORES.mufa, 20, COLORES.mufaBorde, 5);
    ICONOS.nodo = rombo(COLORES.nodo, 18);
    ICONOS.poste = circulo(COLORES.poste, 11);
    ICONOS.posteNuevo = circulo(COLORES.posteNuevo, 11);
    ICONOS.posteMarcado = circulo(COLORES.poste, 13, COLORES.posteMarcado, 3.5);
    Object.entries(personalizados).forEach(([id, icono]) => { ICONOS[id] = window.Iconos.leaflet(icono); });      // the ones changed for everyone
  }

  // Icons of what the viewer itself draws that can be changed for everyone (mapa/iconos_visor.js; saved in the database with the KMZ styles).
  // `defecto`: the icon of Iconos that looks most like the original, to start from in the picker.
  const CATALOGO_ICONOS = [
    { id: "conexion", texto: "Punto de conexión", defecto: { tipo: "pushpin", id: "pushpin", color: COLORES.conexion, escala: 1.3, opacidad: 1 } },
    { id: "cliente", texto: "Cliente", defecto: { tipo: "pushpin", id: "pushpin", color: COLORES.cliente, escala: 1.3, opacidad: 1 } },
    { id: "buscada", texto: "Mufa buscada", defecto: { tipo: "pushpin", id: "pushpin", color: COLORES.buscada, escala: 1.3, opacidad: 1 } },
    { id: "mufaIntervenida", texto: "Mufa intervenida", defecto: { tipo: "figura", id: "circulo", color: COLORES.mufa, escala: 0.9, opacidad: 1 } },
    { id: "mufaRuta", texto: "Mufa en ruta", defecto: { tipo: "figura", id: "circulo", color: COLORES.mufa, escala: 0.7, opacidad: 1 } },
    { id: "nodo", texto: "Nodo Visio cercano", defecto: { tipo: "figura", id: "rombo", color: COLORES.nodo, escala: 0.8, opacidad: 1 } },
    { id: "poste", texto: "Poste existente", defecto: { tipo: "figura", id: "circulo", color: COLORES.poste, escala: 0.5, opacidad: 1 } },
    { id: "posteNuevo", texto: "Poste nuevo", defecto: { tipo: "figura", id: "circulo", color: COLORES.posteNuevo, escala: 0.5, opacidad: 1 } },
    { id: "posteMarcado", texto: "Poste nuevo marcado como existente", defecto: { tipo: "figura", id: "anillo", color: COLORES.posteMarcado, escala: 0.6, opacidad: 1 } },
  ];
  const personalizados = {};

  /** The icons changed for everyone ({id: icon}) replace the originals on the map, the searched pin and the legend. */
  function aplicarIconosVisor(nuevos) {
    Object.keys(personalizados).forEach((id) => delete personalizados[id]);
    CATALOGO_ICONOS.forEach(({ id }) => { if (nuevos && nuevos[id]) personalizados[id] = nuevos[id]; });
    crearIconos();
    if (!mapa) return;
    if (datos) dibujar(datos, { sinEncuadre: true });
    capas.busqueda.eachLayer((l) => { if (l.setIcon) l.setIcon(ICONOS.buscada); });
    refrescarLeyenda();
  }

  // ------------------------------------------------------------------ mapa
  function grupoPostes(clase) {
    return L.markerClusterGroup({
      maxClusterRadius: 35, disableClusteringAtZoom: 1, showCoverageOnHover: false,         // 1: never grouped (the numbered circles hid the map); each pole is drawn
      spiderfyOnMaxZoom: false,
      iconCreateFunction: (c) => L.divIcon({
        className: "icono", iconSize: [28, 28],
        html: `<div class="cluster-postes ${clase}" style="width:28px;height:28px">${c.getChildCount()}</div>`,
      }),
    });
  }

  const ZOOM_MAXIMO = 20;                 // of the map, for every base map
  /** Esri's imagery has level 19 in Managua but not in the rest of the country: there it answers with a grey tile («Map data not yet available», always the same
   *  2521 bytes) instead of an error, so Leaflet cannot know. This layer asks for the tiles of the last level itself and, when the grey one comes (or nothing),
   *  draws that piece of the tile of the level before, enlarged. */
  const CapaConRespaldo = L.TileLayer.extend({
    options: { tamanosSinDatos: [2521] },
    createTile(coords, done) {
      if (coords.z < this.options.maxNativeZoom) return L.TileLayer.prototype.createTile.call(this, coords, done);
      const lienzo = document.createElement("canvas");
      lienzo.width = lienzo.height = 256;
      const pintar = (img, sx, sy, lado) => { try { lienzo.getContext("2d").drawImage(img, sx, sy, lado, lado, 0, 0, 256, 256); done(null, lienzo); } catch (e) { done(e, lienzo); } };
      const deAntes = () => {
        const img = new Image();
        img.onload = () => pintar(img, (coords.x % 2) * 128, (coords.y % 2) * 128, 128);
        img.onerror = () => done(new Error("sin imagen"), lienzo);
        img.src = L.Util.template(this._url, { ...this.options, x: coords.x >> 1, y: coords.y >> 1, z: coords.z - 1 });
      };
      fetch(L.Util.template(this._url, { ...this.options, x: coords.x, y: coords.y, z: coords.z }))
        .then((r) => (r.ok ? r.blob() : Promise.reject(new Error(r.status))))
        .then((b) => {
          if (this.options.tamanosSinDatos.includes(b.size)) { deAntes(); return; }
          const img = new Image(), url = URL.createObjectURL(b);
          img.onload = () => { pintar(img, 0, 0, img.naturalWidth); URL.revokeObjectURL(url); };
          img.onerror = () => { URL.revokeObjectURL(url); deAntes(); };
          img.src = url;
        })
        .catch(deAntes);
      return lienzo;
    },
  });

  function crearMapa() {
    crearIconos();
    // Zoom +/- at the bottom right (shifted by the summary panel, see visor.css): nothing covers the Lugares tab.
    // The zoom never goes past the limit, not even while pinching (bounceAtZoomLimits: Leaflet let the gesture overshoot and the map went grey until it came back),
    // and one gesture of the touchpad is one level (it sends many wheel events at once: with the default 60 px per level they added up to two).
    mapa = L.map("mapa", { zoomControl: false, maxZoom: ZOOM_MAXIMO, worldCopyJump: false, bounceAtZoomLimits: false, wheelPxPerZoomLevel: 120, wheelDebounceTime: 60 })
      .setView(cfg.inicio, cfg.zoom_inicial);
    L.control.zoom({ position: "bottomright", zoomInTitle: "Acercar", zoomOutTitle: "Alejar" }).addTo(mapa);
    mapa.attributionControl.setPrefix(false);

    // Each base map has tiles up to a level (maxNativeZoom); from there to the limit of the map the last ones are enlarged, never a grey map.
    const opciones = { maxZoom: ZOOM_MAXIMO, maxNativeZoom: 19 };
    // Satellite only: the Esri street layer (highlighted roads and names) is not drawn on top, it crowded the map.
    const satelite = L.layerGroup([
      new CapaConRespaldo(cfg.imagery_url, { ...opciones, attribution: "Imágenes © Esri, Maxar, Earthstar Geographics" }),
    ]).addTo(mapa);
    const calles = L.tileLayer(cfg.streets_url, { ...opciones, attribution: cfg.streets_attribution });

    // Light map without labels (CARTO «Positron no labels»): clean background to draw the diagrams on. Public tiles, no key; {r} = retina.
    const diagrama = L.tileLayer(cfg.diagram_url || "https://basemaps.cartocdn.com/light_nolabels/{z}/{x}/{y}{r}.png",
      { ...opciones, subdomains: "abcd", attribution: cfg.diagram_attribution || "© OpenStreetMap, © CARTO" });

    // Whole network (like the KMZ in Google Earth): one canvas in its own pane under the route and
    // markers; the layers start OFF and load only the visible area when turned on (see cargarRed).
    mapa.createPane("red").style.zIndex = 350;
    mapa.createPane("buscada").style.zIndex = 585;       // searched mufa / coordinate: UNDER the KMZ points (590), so the mufa's own marker stays clickable
    lienzoRed = L.canvas({ pane: "red", padding: 0.12 });
    Object.keys(CAPAS_RED).forEach((nombre) => { capas[nombre] = L.layerGroup(); });   // not added: off
    capas.caminoFibra = L.layerGroup().addTo(mapa);     // logical fibre path (fusion route), under the new route
    capas.ruta = L.layerGroup().addTo(mapa);
    capas.postesExistentes = grupoPostes("").addTo(mapa);
    capas.postesNuevos = grupoPostes("nuevos").addTo(mapa);
    capas.mufasRuta = L.layerGroup().addTo(mapa);
    capas.mufasIntervenidas = L.layerGroup().addTo(mapa);
    capas.nodosVisio = L.layerGroup().addTo(mapa);
    capas.extremos = L.layerGroup().addTo(mapa);         // connection point and client, always on top
    capas.medidas = L.layerGroup().addTo(mapa);
    capas.busqueda = L.layerGroup().addTo(mapa);       // mufa chosen in the search box
    capas.coordenada = L.layerGroup().addTo(mapa);     // pin of a searched coordinate (mapa/pin.js)

    baseMapa = { satelite, calles, diagrama };     // the layer switches live in the Lugares panel (mapa/capas_visor.js)
    crearEstadoRed();
    mapa.on("moveend", () => {
      clearTimeout(temporizadorRed);
      temporizadorRed = setTimeout(() => capasRedActivas().forEach(cargarRed), 350);
    });

    crearLeyenda();
    mapa.on("contextmenu", alClicDerecho);
    mapa.on("click", alClicMapa);
    mapa.on("mousemove", alMoverMouse);
    // While measuring the double click does NOT end the measurement (Enter, right click or «Terminar medida» do): it zooms the map as always.
    // Its first click put a point a moment ago: that one goes.
    mapa.on("dblclick", () => { if (med.activo && Date.now() - (med.agregado || 0) < 700) { med.agregado = 0; quitarUltimoPunto(); } });
    mapa.on("movestart zoomstart", ocultarMenu);
  }

  let controlLeyenda = null;
  function refrescarLeyenda() {
    if (!controlLeyenda) return;
    const plegada = controlLeyenda.getContainer() && controlLeyenda.getContainer().classList.contains("leyenda-plegada");
    mapa.removeControl(controlLeyenda);
    crearLeyenda();
    if (plegada) controlLeyenda.getContainer().classList.add("leyenda-plegada");
  }

  function crearLeyenda() {
    const fila = (muestra, texto) =>
      `<div class="fila"><span class="muestra">${muestra}</span><span>${texto}</span></div>`;
    const linea = (css) => `<span class="linea" style="${css}"></span>`;
    const icono = (ic, id) => (id && personalizados[id] ? window.Iconos.svg({ ...personalizados[id], escala: 1, opacidad: 1 }, 22) : ic.options.html);
    const control = L.control({ position: "bottomleft" });
    controlLeyenda = control;
    control.onAdd = () => {
      const div = L.DomUtil.create("div", "leyenda");
      div.innerHTML = `<h4>Leyenda</h4><div class="cuerpo">
        ${fila(linea(`border-top:7px solid ${COLORES.ruta};box-shadow:0 0 0 2px ${COLORES.rutaBorde}`), "Ruta (flechas hacia el cliente)")}
        ${fila(linea(`border-top:4px dashed ${COLORES.aproximada}`), "Ruta aproximada (sin Google)")}
        ${fila(linea(`border-top:4px dashed ${COLORES.acometida}`), "Acometida al cliente")}
        ${fila(linea(`border-top:4px dotted ${COLORES.fibra}`), "Camino de la fibra (fusión)")}
        ${fila(linea(`border-top:4px solid ${COLORES.medida}`), "Mis medidas")}
        ${fila(icono(pin(COLORES.conexion, 17, 24), "conexion"), "Punto de conexión")}
        ${fila(icono(pin(COLORES.cliente, 17, 24), "cliente"), "Cliente")}
        ${fila(icono(pin(COLORES.buscada, 17, 24), "buscada"), "Mufa buscada")}
        ${fila(icono(ICONOS.mufaIntervenida, "mufaIntervenida"), "Mufa intervenida")}
        ${fila(icono(ICONOS.mufaRuta, "mufaRuta"), "Mufa en ruta")}
        ${fila(icono(ICONOS.nodo, "nodo"), "Nodo Visio cercano")}
        ${fila(icono(ICONOS.poste, "poste"), "Poste existente")}
        ${fila(icono(ICONOS.posteNuevo, "posteNuevo"), "Poste nuevo (aprox.; clic: ya existe)")}
        ${fila(icono(ICONOS.posteMarcado, "posteMarcado"), "Poste nuevo marcado como existente")}
        ${fila(linea(`border-top:3px dashed ${COLORES.nodo}`), "Red Visio: enlace entre nodos")}
        <div class="nota">Red KMZ: panel <b>Lugares</b> (izquierda), con los estilos del KMZ</div>
      </div>`;
      L.DomEvent.disableClickPropagation(div);
      L.DomEvent.disableScrollPropagation(div);
      div.querySelector("h4").addEventListener("click", () => div.classList.toggle("leyenda-plegada"));
      if (window.innerHeight < 820) div.classList.add("leyenda-plegada");   // would cover the layer checkboxes
      return div;
    };
    control.addTo(mapa);
  }

  function limpiarCapas() {
    ["ruta", "postesExistentes", "postesNuevos", "mufasRuta", "mufasIntervenidas", "nodosVisio", "extremos", "caminoFibra"]
      .forEach((nombre) => capas[nombre].clearLayers());
    puntosIman = [];
  }

  // ------------------------------------------------------------------ marcadores y popups
  function popupHtml(info, latlng) {
    const filas = (info.filas || []).filter(([, v]) => v !== null && v !== undefined && v !== "")
      .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
    const coord = coordTexto(latlng.lat, latlng.lng);
    return `<div class="popup"><h3>${esc(info.nombre)}</h3>
      <div class="tipo">${esc(info.tipo)}</div>
      <dl>${filas}<dt>Coordenada</dt><dd>${coord}</dd></dl>
      <div class="acciones"><button type="button" class="btn btn-chico" data-copiar="${coord}">Copiar coordenada</button></div>
    </div>`;
  }

  function marcador(lat, lon, icono, info, capa, tooltip = {}) {
    const latlng = L.latLng(lat, lon);
    const mk = L.marker(latlng, { icon: icono, riseOnHover: true, zIndexOffset: tooltip.zIndex || 0 });
    if (tooltip.permanente) {
      mk.bindTooltip(esc(info.nombre), { permanent: true, direction: "top", className: `etiqueta ${tooltip.clase || ""}` });
    } else {
      mk.bindTooltip(esc(info.nombre), { direction: "top", className: "hover" });
    }
    mk.bindPopup(() => popupHtml(info, latlng), { maxWidth: 340 });
    mk.on("click", () => {                 // while measuring, a marker click adds a point instead
      if (med.activo) { mk.closePopup(); agregarPunto(latlng); }
    });
    capa.addLayer(mk);
    puntosIman.push(latlng);
    return mk;
  }

  // ------------------------------------------------------------------ postes nuevos que ya existen
  // A click on a new pole marks it as existing (and back). The budget then charges it as an
  // existing pole instead of a new 8 m pole: the marks travel as route metres (postes_nuevos.metros).
  const postesMarcables = (d) => !!d && Array.isArray(d.postes_nuevos.metros)
    && d.postes_nuevos.metros.length === d.postes_nuevos.posiciones.length;
  const metrosMarcados = () => (postesMarcables(datos)
    ? [...postesMarcados].map((i) => datos.postes_nuevos.metros[i]).sort((a, b) => a - b) : []);
  const textoPosteNuevo = (d, i) => (postesMarcados.has(i)
    ? `Poste ${i + 1}: marcado como existente (clic para volver a nuevo)`
    : `Poste nuevo ${i + 1} (aprox., cada ${d.postes_nuevos.spacing_m} m) · clic si ya existe`);

  function marcadorPosteNuevo(d, i) {
    const [lat, lon] = d.postes_nuevos.posiciones[i];
    const latlng = L.latLng(lat, lon);
    const mk = L.marker(latlng, { icon: postesMarcados.has(i) ? ICONOS.posteMarcado : ICONOS.posteNuevo,
                                  riseOnHover: true });
    mk.bindTooltip(esc(textoPosteNuevo(d, i)), { direction: "top", className: "hover" });
    mk.on("click", () => {
      if (window.EditarRuta && window.EditarRuta.modo === "dibujar") { window.EditarRuta.clic(latlng); return; }   // drawing a route: a point of it
      if (window.EditarRuta && window.EditarRuta.activo) return;
      if (med.activo) { agregarPunto(latlng); return; }   // while measuring, a click adds a point instead
      alternarPoste(i, mk);
    });
    (postesMarcados.has(i) ? capas.postesExistentes : capas.postesNuevos).addLayer(mk);
    puntosIman.push(latlng);
    return mk;
  }

  function alternarPoste(i, mk) {
    if (!datos) return;
    const marcado = !postesMarcados.has(i);
    if (marcado) postesMarcados.add(i); else postesMarcados.delete(i);
    // A marked pole moves to the existing poles layer (and its clusters), with its own icon.
    (marcado ? capas.postesNuevos : capas.postesExistentes).removeLayer(mk);
    mk.setIcon(marcado ? ICONOS.posteMarcado : ICONOS.posteNuevo);
    (marcado ? capas.postesExistentes : capas.postesNuevos).addLayer(mk);
    mk.setTooltipContent(esc(textoPosteNuevo(datos, i)));
    renderPanel();
    mensaje(`Poste ${i + 1} ${marcado ? "marcado como existente" : "vuelve a ser nuevo"}: ` +
            `${datos.postes_existentes.length + postesMarcados.size} existentes, ` +
            `${datos.postes_nuevos.cantidad - postesMarcados.size} nuevos. Recalculando el presupuesto aproximado…`, "ok");
    programarEstimacion();
  }

  /** The poles button hides the poles of the route (existing and new) and puts them back as they were (the box of each one in the Lugares panel still commands its own). */
  const postesRecordados = new Set();
  function aplicarPostes() {
    const ocultos = !!(window.Postes && window.Postes.ocultos);
    ["postesExistentes", "postesNuevos"].forEach((nombre) => {
      const capa = capas[nombre];
      if (!capa) return;
      if (ocultos) { if (mapa.hasLayer(capa)) { postesRecordados.add(nombre); mapa.removeLayer(capa); } }
      else if (postesRecordados.has(nombre)) { postesRecordados.delete(nombre); if (!mapa.hasLayer(capa)) mapa.addLayer(capa); }
    });
    if (window.CapasVisor) window.CapasVisor.refrescar();
  }

  function desmarcarPostes() {
    if (!datos || !postesMarcados.size) return;
    postesMarcados.clear();
    capas.postesNuevos.clearLayers();
    capas.postesExistentes.clearLayers();
    // Redraw only the poles; the rest of the map (and the view) stays as it is.
    datos.postes_existentes.forEach(([id, lat, lon]) =>
      marcador(lat, lon, ICONOS.poste, { nombre: `Poste ${id}`, tipo: "Poste existente" }, capas.postesExistentes));
    datos.postes_nuevos.posiciones.forEach((_, i) => marcadorPosteNuevo(datos, i));
    renderPanel();
    mensaje("Postes desmarcados: todos los postes nuevos se cobran como nuevos. Recalculando el presupuesto aproximado…", "ok");
    programarEstimacion();
  }

  // ------------------------------------------------------------------ red Visio completa
  // Off at start-up. Turning a layer on (layer control) loads only the visible area of the map,
  // again after every move; below each layer's minimum zoom nothing is loaded (see visor_rutas/red.py).
  // The KMZ network is in the "Lugares" panel (lugares.js), with the KMZ's own folders and styles.
  const CAPAS_RED = {
    visio_nodos:   { etiqueta: "Red Visio · nodos", tipo: "punto", relleno: "#2878FF", radio: 5, zoomMin: 12 },
    visio_enlaces: { etiqueta: "Red Visio · enlaces", tipo: "linea", zoomMin: 12 },     // zoomMin: as visor_rutas/red.py
  };
  const PALETA_LINEAS = ["#00C2FF", "#FF4FD8", "#7CFC00", "#FFB000", "#B388FF", "#00E6A8", "#FF6B6B", "#4DD0E1",
                         "#F4FF81", "#FF9E80"];
  let lienzoRed = null, temporizadorRed = null, controlEstadoRed = null, baseMapa = null;
  const refrescarCapas = () => { if (window.CapasVisor) window.CapasVisor.refrescar(); };   // a layer can be enabled / disabled
  const estadoRed = {};               // layer -> { pedido, texto, error, puntos }

  const colorTipo = (tipo) => {       // one stable colour per KMZ line type
    let h = 0;
    for (const c of String(tipo || "")) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return PALETA_LINEAS[h % PALETA_LINEAS.length];
  };
  const esTroncal = (texto) => /troncal|backbone|principal|trunk/i.test(texto || "");
  const nombreCapaRed = (capa) => Object.keys(CAPAS_RED).find((n) => capas[n] === capa);
  const capasRedActivas = () => Object.keys(CAPAS_RED).filter((n) => mapa.hasLayer(capas[n]));

  function popupRed(e, html) {
    if (med.activo) return;                       // while measuring, the click adds a point instead
    L.popup({ maxWidth: 340 }).setLatLng(e.latlng).setContent(html).openOn(mapa);
  }

  async function cargarRed(nombre) {
    const est = estadoRed[nombre] || (estadoRed[nombre] = { pedido: 0, texto: "", error: false, puntos: [] });
    const pedido = ++est.pedido;                  // an older answer (previous map position) is dropped
    const b = mapa.getBounds().pad(0.15);
    est.texto = "cargando…";
    est.error = false;
    pintarEstadoRed();
    let res;
    try { res = await api.red(nombre, b.getWest(), b.getSouth(), b.getEast(), b.getNorth(), mapa.getZoom()); }
    catch (e) { res = { ok: false, error: String(e) }; }
    if (pedido !== est.pedido || !mapa.hasLayer(capas[nombre])) return;
    capas[nombre].clearLayers();
    est.puntos = [];
    if (!res.ok) {
      est.texto = res.error;
      est.error = true;
    } else if (res.debajo_del_zoom) {
      est.texto = `acerque el mapa para verla (zoom ${res.zoom_min} o más)`;
    } else {
      dibujarRed(nombre, res.elementos);
      est.texto = `${res.elementos.length.toLocaleString("en-US")}` +
        (res.truncado ? " (máximo por vista: acerque el mapa para ver todo)" : "");
    }
    pintarEstadoRed();
  }

  function quitarRed(nombre) {
    if (estadoRed[nombre]) estadoRed[nombre].pedido++;
    delete estadoRed[nombre];
    capas[nombre].clearLayers();
    pintarEstadoRed();
  }

  function dibujarRed(nombre, elementos) {
    const conf = CAPAS_RED[nombre], capa = capas[nombre], est = estadoRed[nombre];
    elementos.forEach((x) => {
      const titulo = x.nombre || x.tipo || conf.etiqueta;
      const filas = [["Tipo", x.tipo], ["Descripción", x.descripcion], ["Fuente", x.fuente], ["Confianza", x.confianza],
                     ["Hilos del cable", x.hilos],
                     ["Estado", x.excluida ? "excluida en business_rules (mal estado / deshabilitado / sin info)" : null],
                     ["Coordenada", x.estimada ? "estimada con sus vecinos" : null]];
      if (conf.tipo === "linea") {
        const troncal = esTroncal(`${x.tipo || ""} ${x.nombre || ""}`);
        const enlace = nombre === "visio_enlaces";
        const color = enlace ? COLORES.nodo : (x.excluida ? "#9A9A9A" : (troncal ? "#FF3B30" : colorTipo(x.tipo)));
        x.lineas.forEach((linea) => {
          const pl = L.polyline(linea, { renderer: lienzoRed, pane: "red", color, weight: troncal ? 4 : 2.5,
                                         opacity: enlace && x.confianza === "baja" ? 0.5 : 0.9,
                                         dashArray: enlace ? "6 6" : (x.excluida ? "4 6" : null) });
          pl.bindTooltip(esc(titulo), { sticky: true, className: "hover" });
          pl.on("click", (e) => popupRed(e, popupHtml({ nombre: titulo, tipo: conf.etiqueta, filas }, e.latlng)));
          capa.addLayer(pl);
        });
      } else {
        const ll = L.latLng(x.lat, x.lon);
        const relleno = x.excluida ? "#9A9A9A"
          : (nombre === "visio_nodos" && x.tipo !== "MUFA" ? COLORES.fibra : conf.relleno);
        const m = L.circleMarker(ll, { renderer: lienzoRed, pane: "red", radius: conf.radio, color: "#1a1a1a",
                                       weight: 1.5, fillColor: relleno, fillOpacity: 1,
                                       dashArray: x.estimada ? "2 2" : null });
        m.bindTooltip(esc(titulo), { direction: "top", className: "hover" });
        m.on("click", (e) => {
          if (nombre === "visio_nodos") window.__mufaExistente = { nombre: x.nombre, lat: x.lat, lon: x.lon };   // Enter: its editor / Visio
          popupRed(e, popupHtml({ nombre: titulo, tipo: conf.etiqueta, filas }, ll));
        });
        if (nombre === "visio_nodos") m.on("dblclick", (e) => {
          L.DomEvent.stop(e);
          if (window.Redes) window.Redes.abrirMufaExistente(x.nombre, x.lat, x.lon); else abrirDiagramaPorNombre(x.nombre, x.lat, x.lon);
        });
        capa.addLayer(m);
        if (nombre !== "kmz_postes") est.puntos.push(ll);       // the measuring tool snaps to them
      }
    });
  }

  function crearEstadoRed() {
    controlEstadoRed = L.control({ position: "bottomleft" });
    controlEstadoRed.onAdd = () => {
      const div = L.DomUtil.create("div", "estado-red");
      div.hidden = true;
      L.DomEvent.disableClickPropagation(div);
      return div;
    };
    controlEstadoRed.addTo(mapa);
  }

  function pintarEstadoRed() {
    if (!controlEstadoRed) return;
    const div = controlEstadoRed.getContainer();
    const activas = Object.keys(estadoRed).filter((n) => mapa.hasLayer(capas[n]));
    div.hidden = !activas.length;
    div.innerHTML = `<b>Red completa</b>` + activas.map((n) =>
      `<div class="${estadoRed[n].error ? "error" : ""}">${esc(CAPAS_RED[n].etiqueta)}: ${esc(estadoRed[n].texto)}</div>`).join("");
  }

  // ------------------------------------------------------------------ dibujo de la ruta
  function dibujar(d, opciones = {}) {
    limpiarCapas();
    const r = d.ruta, c = d.conexion, cli = d.cliente;
    const pts = r.puntos.map((p) => L.latLng(p[0], p[1]));
    const limites = L.latLngBounds(pts);
    pts.forEach((p) => puntosIman.push(p));

    // Ruta: borde oscuro + línea amarilla; punteada naranja si es aproximada. Flechas hacia el cliente.
    let principal;
    if (r.aproximada) {
      L.polyline(pts, { color: COLORES.rutaBorde, weight: 9, opacity: 0.6, interactive: false }).addTo(capas.ruta);
      principal = L.polyline(pts, { color: COLORES.aproximada, weight: 5, dashArray: "12 10", lineCap: "butt" });
    } else {
      L.polyline(pts, { color: COLORES.rutaBorde, weight: 11, opacity: 0.85, lineJoin: "round", interactive: false })
        .addTo(capas.ruta);
      principal = L.polyline(pts, { color: COLORES.ruta, weight: 7, lineJoin: "round" });
    }
    principal.bindTooltip(`Ruta: ${metros(r.distancia_m)}${r.aproximada ? " (línea recta)" : ""}`, { sticky: true })
      .addTo(capas.ruta);
    L.polylineDecorator(principal, {
      patterns: [{
        offset: 45, repeat: 120,
        symbol: L.Symbol.arrowHead({
          pixelSize: 11, polygon: true,
          pathOptions: { stroke: true, color: "#1a1a1a", weight: 1, fillColor: "#1a1a1a", fillOpacity: 1, interactive: false },
        }),
      }],
    }).addTo(capas.ruta);

    // Acometida: del fin de la ruta (donde Google la deja en la calle) al cliente.
    if (r.acometida_m >= cfg.drop_min_m) {
      const tramo = [pts[pts.length - 1], L.latLng(cli.lat, cli.lon)];
      L.polyline(tramo, { color: COLORES.rutaBorde, weight: 8, opacity: 0.75, interactive: false }).addTo(capas.ruta);
      L.polyline(tramo, { color: COLORES.acometida, weight: 4, dashArray: "6 7", lineCap: "butt" })
        .bindTooltip(`Acometida al cliente: ${metros(r.acometida_m, 0)}`, { sticky: true }).addTo(capas.ruta);
    }

    // Postes
    d.postes_existentes.forEach(([id, lat, lon]) => {
      marcador(lat, lon, ICONOS.poste, { nombre: `Poste ${id}`, tipo: "Poste existente" }, capas.postesExistentes);
      limites.extend([lat, lon]);
    });
    d.postes_nuevos.posiciones.forEach(([lat, lon], i) => {
      if (postesMarcables(d)) marcadorPosteNuevo(d, i);
      else marcador(lat, lon, ICONOS.posteNuevo, {
        nombre: `Poste nuevo ${i + 1}`, tipo: `Posición aproximada (cada ${d.postes_nuevos.spacing_m} m)`,
      }, capas.postesNuevos);
      limites.extend([lat, lon]);
    });

    // Mufas: las intervenidas con borde grueso; las de la ruta que no lo son, normales.
    const enConexion = (p) => mismoPunto(p, c);
    const idsIntervenidas = new Set(d.mufas_intervenidas.map((m) => String(m.id)));
    d.mufas_intervenidas.filter((m) => m.lat !== null && m.lon !== null && !enConexion(m)).forEach((m) => {
      marcador(m.lat, m.lon, ICONOS.mufaIntervenida, {
        nombre: m.nombre, tipo: "Mufa intervenida",
        filas: [["Fuente", d.mufas_intervenidas_fuente]],
      }, capas.mufasIntervenidas);
      limites.extend([m.lat, m.lon]);
    });
    d.mufas_en_ruta.filter((m) => !idsIntervenidas.has(String(m.id)) && !enConexion(m)).forEach((m) => {
      marcador(m.lat, m.lon, ICONOS.mufaRuta, {
        nombre: m.nombre, tipo: "Mufa en ruta" + (m.troncal ? " · troncal" : ""),
        filas: [["Distancia a la ruta", metros(m.distancia_m)], ["Tipo", m.tipo]],
      }, capas.mufasRuta);
      limites.extend([m.lat, m.lon]);
    });

    // Nodos Visio cercanos
    d.nodos_visio_cercanos.forEach((n) => {
      marcador(n.lat, n.lon, ICONOS.nodo, {
        nombre: n.nombre, tipo: `Nodo Visio · ${n.tipo}`,
        filas: [["Distancia al cliente", metros(n.distancia_m, 0)], ["Notas", n.notas]],
      }, capas.nodosVisio);
      limites.extend([n.lat, n.lon]);
    });

    dibujarCaminoFibra(d);     // not included in the zoom: the path to the OLT can be kilometres long

    // Punto de conexión y cliente, con su nombre siempre visible (como en el mapa del Excel).
    marcador(c.lat, c.lon, ICONOS.conexion, {
      nombre: c.nombre, tipo: `Punto de conexión · ${c.tipo}`,
      filas: [["Fuente", c.fuente], ["Línea recta al cliente", metros(c.distancia_lineal_m)],
              ["Revisión", c.requiere_revision ? "Validar en campo" : null], ["Notas", c.notas]],
    }, capas.extremos, { permanente: true, clase: "conexion", zIndex: 1000 });
    marcador(cli.lat, cli.lon, ICONOS.cliente, {
      nombre: "Cliente", tipo: "Coordenada del cliente",
      filas: [["Distancia por ruta", metros(r.distancia_m)]],
    }, capas.extremos, { permanente: true, clase: "cliente", zIndex: 1100 });
    limites.extend([c.lat, c.lon]).extend([cli.lat, cli.lon]);

    // The map starts to the right of the Lugares panel; leave room only for the summary panel (right) when open.
    const derecha = $("panel").hidden ? 40 : $("panel").offsetWidth + 30;
    if (!opciones.sinEncuadre) mapa.fitBounds(limites, { paddingTopLeft: [40, 50], paddingBottomRight: [derecha, 50], maxZoom: 19 });
  }

  /** A route recalculated by editar_ruta.js: it replaces the result without moving the map. */
  function aplicarRutaEditada(nuevos, coordenada) {
    datos = nuevos;
    postesMarcados.clear();           // the marks are of the previous poles
    if (coordenada) $("coord").value = coordenada;
    mostrarPestana("resumen");
    dibujar(datos, { sinEncuadre: true });
    renderPanel();
    iniciarEstimacion();
  }

  // ------------------------------------------------------------------ panel de resumen
  function tarjeta(titulo, cuerpo, clase = "") {
    return `<section class="tarjeta ${clase}"><h2>${esc(titulo)}</h2>${cuerpo}</section>`;
  }
  function filas(pares) {
    return "<dl>" + pares.filter(([, v]) => v !== null && v !== undefined && v !== "")
      .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("") + "</dl>";
  }

  function renderPanel() {
    const html = [];
    if (datos) {
      const d = datos, c = d.conexion, r = d.ruta, o = d.origen_trafico;
      if (d.avisos.length) {
        html.push(tarjeta("Avisos", "<ul>" + d.avisos.map((a) => `<li>${esc(a)}</li>`).join("") + "</ul>", "avisos"));
      }
      html.push(tarjeta("Punto de conexión",
        `<div class="principal">${esc(c.nombre)}</div>` +
        filas([["Tipo", esc(c.tipo + (c.tipo_detalle && c.tipo_detalle !== c.tipo ? ` (${c.tipo_detalle})` : ""))],
               ["Fuente", esc(c.fuente)], ["Línea recta", metros(c.distancia_lineal_m)],
               ["Coordenada", coordTexto(c.lat, c.lon)]]) +
        (c.requiere_revision ? `<span class="etiqueta-revision">Validar en campo</span>` : "") +
        (c.notas ? `<div class="nota">${esc(c.notas)}</div>` : "")));
      html.push(tarjeta("Ruta", filas([
        ["Distancia por ruta", metros(r.distancia_m) + (r.aproximada ? " (línea recta)" : "")],
        ["Acometida al cliente", r.acometida_m >= cfg.drop_min_m ? metros(r.acometida_m, 0) : null],
        ["Reserva", metros(r.reserva_m)],
        ["Metraje final", `<b>${metros(r.metraje_final_m)}</b>`],
        ["Tipo de cable", esc(r.tipo_cable)],
      ]) + (window.EditarRuta ? window.EditarRuta.htmlRuta() : "")));
      const marcados = postesMarcados.size;
      html.push(tarjeta("Postes", filas([
        ["Existentes", String(d.postes_existentes.length + marcados) +
          (marcados ? ` <span class="nota">(${marcados} marcado${marcados === 1 ? "" : "s"} en el mapa)</span>` : "")],
        ["Nuevos", `${d.postes_nuevos.cantidad - marcados} (cada ${esc(d.postes_nuevos.spacing_m)} m)`],
      ]) + (postesMarcables(d) && d.postes_nuevos.posiciones.length
        ? `<div class="nota">Clic en un poste nuevo (gris) del mapa si ya existe: se cobra como existente y el presupuesto baja.` +
          (marcados ? ` <button type="button" class="btn btn-chico" data-desmarcar-postes>Desmarcar todos</button>` : "") + `</div>`
        : "")));
      html.push(tarjeta(`Mufas intervenidas (${d.mufas_intervenidas.length})`,
        (d.mufas_intervenidas_fuente ? `<div class="nota">Fuente: ${esc(d.mufas_intervenidas_fuente)}</div>` : "") +
        "<ul>" + d.mufas_intervenidas.map((m) => `<li>${esc(m.nombre)}</li>`).join("") + "</ul>"));
      html.push(tarjeta("Origen de tráfico", filas([
        ["Nodo OLT", esc(o.nodo || "Pendiente de validar")],
        ["MF", esc(o.mf || "—")],
        ["Confianza", o.confianza ? `<span class="confianza ${esc(o.confianza)}">${esc(o.confianza)}</span>` : "—"],
      ]) + (porNombre(o) ? `<div class="fila-insignias"><span class="insignia por-nombre">Por nombre – validar</span></div>` : "")
         + (o.camino.length ? `<div class="nota">Camino: ${o.camino.map(esc).join(" → ")}</div>` : "")
         + (o.motivo && !(o.diagnostico && o.motivo === o.diagnostico.detalle) ? `<div class="nota">${esc(o.motivo)}</div>` : "")
         + htmlDiagnostico(o)));
      if (d.nodos_visio_cercanos.length) {
        html.push(tarjeta("Nodos Visio cercanos", "<ul>" + d.nodos_visio_cercanos.map((n) =>
          `<li>${esc(n.nombre)} <span class="nota">(${esc(n.tipo)}, ${metros(n.distancia_m, 0)})</span></li>`).join("") + "</ul>"));
      }
    } else {
      html.push(`<p class="vacio">Busque la coordenada del cliente arriba y presione <b>Generar ruta</b> en su pincho (o clic derecho en el mapa).<br>
        Clic derecho en el mapa para usar o copiar una coordenada, o para medir desde ahí.</p>`);
    }
    if (medidas.length) {
      const total = medidas.reduce((s, m) => s + m.total, 0);
      html.push(tarjeta(`Mis medidas (${medidas.length})`, "<ul class=\"medidas\">" + medidas.map((m) =>
        `<li><span><span class="muestra-medida" style="background:${esc(m.color || COLORES.medida)}"></span>${esc(m.nombre)}: <b>${metros(m.total)}</b> <span class="nota">(${m.puntos.length - 1} tramo${m.puntos.length > 2 ? "s" : ""})</span></span>
         <button type="button" class="quitar" data-quitar-medida="${m.id}" title="Borrar esta medida">✕</button>
         <div class="medida-detalle">${MedicionTotal.htmlDetalle(m)}</div></li>`).join("") +
        "</ul>" + (medidas.length > 1 ? filas([["Suma", `<b>${metros(total)}</b>`]]) : "")));
    }
    $("tarjetas").innerHTML = html.join("");
    $("copiar-resumen").disabled = !datos && !medidas.length;
    renderFusion();
    refrescarCapas();             // route / measures decide which layers can be switched on
  }

  function resumenTexto() {
    const l = ["Visor de rutas – Fiber Budget"];
    if (datos) {
      const d = datos, c = d.conexion, r = d.ruta, o = d.origen_trafico;
      l.push(`Cliente: ${coordTexto(d.cliente.lat, d.cliente.lon)}`, "");
      l.push(`Punto de conexión: ${c.nombre}`,
             `  Tipo: ${c.tipo}${c.tipo_detalle && c.tipo_detalle !== c.tipo ? ` (${c.tipo_detalle})` : ""}`,
             `  Fuente: ${c.fuente}`, `  Coordenada: ${coordTexto(c.lat, c.lon)}`,
             `  Distancia en línea recta: ${metros(c.distancia_lineal_m)}`);
      if (c.requiere_revision) l.push("  VALIDAR EN CAMPO");
      if (c.notas) l.push(`  Notas: ${c.notas}`);
      l.push("", "Ruta", `  Distancia por ruta: ${metros(r.distancia_m)}${r.aproximada ? " (línea recta, sin Google)" : ""}`);
      if (r.acometida_m >= cfg.drop_min_m) l.push(`  Acometida al cliente: ${metros(r.acometida_m, 0)}`);
      l.push(`  Reserva: ${metros(r.reserva_m)}`, `  Metraje final: ${metros(r.metraje_final_m)}`,
             `  Tipo de cable: ${r.tipo_cable}`);
      l.push("", "Postes", `  Existentes: ${d.postes_existentes.length + postesMarcados.size}` +
             (postesMarcados.size ? ` (${postesMarcados.size} marcados en el mapa)` : ""),
             `  Nuevos: ${d.postes_nuevos.cantidad - postesMarcados.size} (cada ${d.postes_nuevos.spacing_m} m)`);
      l.push("", `Mufas intervenidas: ${d.mufas_intervenidas.length}` +
             (d.mufas_intervenidas_fuente ? ` (fuente: ${d.mufas_intervenidas_fuente})` : ""));
      d.mufas_intervenidas.forEach((m) => l.push(`  - ${m.nombre}`));
      l.push("", "Origen de tráfico", `  Nodo OLT: ${o.nodo || "Pendiente de validar"}`,
             `  MF: ${o.mf || "—"}`, `  Confianza: ${o.confianza || "—"}`);
      if (o.camino.length) l.push(`  Camino: ${o.camino.join(" → ")}`);
      if (porNombre(o)) l.push("  Mufa de conexión emparejada por nombre: VALIDAR");
      if (o.diagnostico) l.push(`  Diagnóstico: ${o.diagnostico.detalle}`);
      if (d.nodos_visio_cercanos.length) {
        l.push("", "Nodos Visio cercanos");
        d.nodos_visio_cercanos.forEach((n) => l.push(`  - ${n.nombre} (${n.tipo}, ${metros(n.distancia_m, 0)})`));
      }
      if (d.avisos.length) {
        l.push("", "Avisos");
        d.avisos.forEach((a) => l.push(`  - ${a}`));
      }
    }
    if (medidas.length) {
      l.push("", "Mis medidas");
      medidas.forEach((m) => {
        const t = MedicionTotal.totalDe(m);
        l.push(`  - ${m.nombre}: ${metros(m.total)} (${m.puntos.length - 1} tramos)`
          + (m.calc && m.calc.medicion ? ` · metraje final ${metros(m.calc.medicion.metraje_final_m)}` : "")
          + (t !== null && t !== undefined ? ` · total ${dinero(t)}` : ""));
      });
    }
    return l.join("\r\n");
  }

  // ------------------------------------------------------------------ ruta de fusión
  const FUENTE_HILOS = {
    excel: ["excel", "Excel anillos"],
    texto_diagrama: ["texto", "Texto del diagrama"],
    sin_dato: ["sin-dato", "Sin dato de hilos"],
  };
  const IDENTIFICACION = {
    por_enlace: "nombre repetido: elegido por el cable a la mufa anterior",
    por_cercania: "elegido por cercanía (validar)",
    no_encontrada: "no se encontró en la base de diagramas",
    por_nombre: "emparejada por nombre con el punto de conexión del KMZ (sin mufa Visio por coordenada): validar",
  };
  // Why the connection mufa was not found by coordinate (origen.py "diagnostico").
  const CASOS_DIAGNOSTICO = {
    a_mayor_distancia: "Mufa parecida a mayor distancia",
    sin_coordenada_en_visio: "Sin coordenada en Visio",
    marcada_validar: "Marcada VALIDAR en el diagrama",
    no_diagramada: "No diagramada",
    es_reserva: "Es reserva (mufa nueva)",
  };
  const porNombre = (o) => !!o && (o.metodo === "c" || o.metodo === "d");

  function htmlDiagnostico(o) {
    const dg = o && o.diagnostico;
    if (!dg) return "";
    const casos = (dg.casos || [dg.caso]).map((c) =>
      `<span class="insignia diagnostico">${esc(CASOS_DIAGNOSTICO[c] || c)}</span>`).join("");
    return `<div class="diagnostico"><div class="fila-insignias">${casos}</div>` +
      `<div class="nota">${esc(dg.detalle)}</div></div>`;
  }
  let paradaActiva = null;
  let mostrarPiloto = false;        // "Mostrar fusiones detectadas (piloto)": off by default

  const tieneCoord = (p) => p && p.lat !== null && p.lat !== undefined && p.lon !== null && p.lon !== undefined;

  function dibujarCaminoFibra(d) {
    const tocadas = window.EditarFusion ? window.EditarFusion.nombresTocados() : null;      // after editing the fusion route: only the mufas that are touched
    const paradas = (d.ruta_fusion || []).filter((p) => tieneCoord(p) && (!tocadas || tocadas.has(p.nombre)));
    if (!paradas.length) return;
    const puntos = paradas.map((p) => L.latLng(p.lat, p.lon));
    puntos.push(L.latLng(d.conexion.lat, d.conexion.lon));       // last Visio mufa -> KMZ connection point
    L.polyline(puntos, { color: "#1a1a1a", weight: 7, opacity: 0.35, interactive: false }).addTo(capas.caminoFibra);
    L.polyline(puntos, { color: COLORES.fibra, weight: 4, dashArray: "2 9", lineCap: "round" })
      .bindTooltip("Camino lógico de la fibra (ruta de fusión)", { sticky: true }).addTo(capas.caminoFibra);
    paradas.forEach((p) => {
      L.circleMarker([p.lat, p.lon], { radius: 7, color: "#fff", weight: 2, fillColor: COLORES.fibra, fillOpacity: 1 })
        .bindTooltip(`${p.orden}. ${esc(p.nombre)}`, { direction: "top", className: "hover" })
        .on("click", () => { if (!med.activo) { mostrarPestana("fusion"); marcarParada(p.orden); } })
        .addTo(capas.caminoFibra);
    });
  }

  function insignias(p) {
    const [clase, texto] = FUENTE_HILOS[p.fuente_hilos] || FUENTE_HILOS.sin_dato;
    let html = `<span class="insignia ${clase}">${texto}</span>`;
    if (p.identificacion === "por_nombre") {
      html += `<span class="insignia por-nombre" title="${esc(IDENTIFICACION.por_nombre)}">Por nombre – validar</span>`;
    } else if (p.identificacion && p.identificacion !== "exacta") {
      html += `<span class="insignia alerta" title="${esc(IDENTIFICACION[p.identificacion] || p.identificacion)}">${
        p.identificacion === "no_encontrada" ? "No encontrada" : "Validar mufa"}</span>`;
    }
    (p.notas || []).slice(0, 4).forEach((n) => { html += `<span class="insignia nota">${esc(n)}</span>`; });
    return `<div class="fila-insignias">${html}</div>`;
  }

  function htmlParada(p) {
    const clases = ["parada", p.es_conexion ? "conexion" : ""].join(" ");
    const hilos = (p.hilos_anillo || []).map((h) =>
      `<li>${esc(h.de_mufa || "?")} <b>${esc(h.hilo_entrante || "?")}</b> → ${esc(h.hacia_mufa || "?")} <b>${esc(h.hilo_saliente || "?")}</b>` +
      `${h.enlace ? ` <span class="nota">(${esc(h.enlace)})</span>` : ""}</li>`).join("");
    const textos = p.splitters_y_puertos || [];
    const visibles = textos.slice(0, 4).map((t) => `<li>${esc(t.texto)}</li>`).join("");
    const resto = textos.slice(4).map((t) => `<li>${esc(t.texto)}</li>`).join("");
    const clientes = (p.clientes || []).map((c) => `<li>${esc(c.descripcion)}</li>`).join("");
    const diagramas = (p.archivos || []).filter((a) => a.diagrama);
    const sub = [p.tipo, p.propietario, p.zona].filter(Boolean).map(esc).join(" · ");
    // Pilot fusions: their own block and badge, never mixed with the Excel / diagram-text data.
    let piloto = "";
    if (mostrarPiloto && Array.isArray(p.fusiones_piloto)) {
      const item = (f) => `<li><span class="muestra-color" style="background:${esc(f.color)}"></span>` +
        `${esc(f.entrada)} → ${esc(f.salida)} <span class="nota">(${esc(f.color_tia)} · confianza ${Number(f.confianza).toFixed(2)})</span></li>`;
      const lista = p.fusiones_piloto;
      piloto = `<div class="bloque-piloto"><span class="insignia piloto">Piloto – validar</span>` + (lista.length
        ? `<ul class="lista-textos">${lista.slice(0, 5).map(item).join("")}</ul>` +
          (lista.length > 5 ? `<details><summary>${lista.length - 5} fusión(es) más</summary><ul class="lista-textos">${lista.slice(5).map(item).join("")}</ul></details>` : "")
        : `<div class="nota">Sin fusiones detectadas por el piloto en esta mufa</div>`) + `</div>`;
    }
    return `<li class="${clases}" data-orden="${p.orden}"><span class="punto"></span><div class="caja">
      <button type="button" class="titulo-parada" data-centrar="${p.orden}" ${tieneCoord(p) ? "" : "disabled"}
        title="${tieneCoord(p) ? "Centrar el mapa en esta mufa" : "Sin coordenadas"}">${p.orden}. ${esc(p.nombre)}</button>
      ${sub ? `<div class="sub">${sub}${p.es_conexion ? " · punto de conexión" : ""}</div>`
            : (p.es_conexion ? `<div class="sub">punto de conexión</div>` : "")}
      ${insignias(p)}
      ${hilos ? `<ul class="hilos">${hilos}</ul>` : ""}
      ${visibles ? `<ul class="lista-textos">${visibles}</ul>` : ""}
      ${resto ? `<details><summary>${textos.length - 4} texto(s) más del diagrama</summary><ul class="lista-textos">${resto}</ul></details>` : ""}
      ${clientes ? `<details><summary>${p.clientes.length} cliente(s) fusionado(s) en esta mufa</summary><ul class="lista-textos">${clientes}</ul></details>` : ""}
      ${piloto}
      ${window.SplitterPuertos ? window.SplitterPuertos.html(p) : ""}
      <div class="acciones-parada">
        ${diagramas.length ? `<button type="button" class="btn btn-chico" data-diagrama="${p.orden}">Ver diagrama${diagramas.length > 1 ? ` (${diagramas.length})` : ""}</button>` : `<span class="nota">Sin diagrama</span>`}
      </div>
    </div></li>`;
  }

  function renderFusion() {
    const caja = $("fusion");
    const paradas = (datos && datos.ruta_fusion) || [];
    $("copiar-fusion").disabled = !paradas.length;
    if (!datos) {
      caja.innerHTML = `<p class="vacio">Genere una ruta para ver cómo llega el servicio desde el OLT hasta el punto de conexión.</p>`;
      return;
    }
    const o = datos.origen_trafico, c = datos.conexion;
    if (!paradas.length) {
      caja.innerHTML = o.diagnostico
        ? `<p class="vacio">Sin ruta de fusión: la mufa de conexión no se pudo seguir en los diagramas Visio.</p>${htmlDiagnostico(o)}`
        : `<p class="vacio">Sin ruta de fusión: no se encontró la mufa de conexión en los diagramas Visio.` +
          (o.motivo ? `<br><span class="nota">${esc(o.motivo)}</span>` : "") + `</p>`;
      if (window.EditarFusion) caja.insertAdjacentHTML("beforeend", window.EditarFusion.html());
      return;
    }
    const olt = `<li class="parada olt"><span class="punto"></span><div class="caja">
        <div class="titulo-parada">${esc(o.nodo || "Nodo / OLT pendiente de validar")}</div>
        <div class="sub">Origen de tráfico${o.confianza ? ` · confianza <span class="confianza ${esc(o.confianza)}">${esc(o.confianza)}</span>` : ""}</div>
        ${o.etiqueta ? `<ul class="lista-textos"><li>${esc(o.etiqueta)}</li></ul>` : ""}
      </div></li>`;
    const ultima = paradas[paradas.length - 1];
    const conexionKmz = c.fuente === "kmz" && c.nombre !== ultima.nombre
      ? `<div class="sub">En el KMZ: ${esc(c.nombre)} (${metros(c.distancia_lineal_m)} del cliente en línea recta)</div>` : "";
    const cliente = `<li class="parada cliente"><span class="punto"></span><div class="caja">
        <div class="titulo-parada">Cliente</div>
        <div class="sub">${coordTexto(datos.cliente.lat, datos.cliente.lon)} · ${metros(datos.ruta.distancia_m)} de ruta nueva</div>
        ${conexionKmz}
      </div></li>`;
    // The pilot checkbox exists only when the fusiones_piloto table exists (fusiones_piloto is a list).
    const conPiloto = paradas.filter((p) => Array.isArray(p.fusiones_piloto));
    const totalPiloto = conPiloto.reduce((s, p) => s + p.fusiones_piloto.length, 0);
    const casilla = conPiloto.length ? `<label class="casilla-piloto">
        <input type="checkbox" id="ver-piloto" ${mostrarPiloto ? "checked" : ""}>
        Mostrar fusiones detectadas (piloto) <span class="nota">· ${totalPiloto} en estas mufas, sin validar</span></label>` : "";
    caja.innerHTML = `<p class="encabezado-fusion">Del OLT al punto de conexión, mufa por mufa, según los diagramas Visio y el Excel de anillos.
        Clic en una mufa para centrarla en el mapa.</p>${casilla}${porNombre(o) ? htmlDiagnostico(o) : ""}
      <ol class="metro">${olt}${paradas.map(htmlParada).join("")}${cliente}</ol>` + (window.EditarFusion ? window.EditarFusion.html() : "");
    if (paradaActiva) marcarParada(paradaActiva, false);
  }

  function marcarParada(orden, desplazar = true) {
    paradaActiva = orden;
    document.querySelectorAll("#fusion .parada").forEach((li) =>
      li.classList.toggle("activa", Number(li.dataset.orden) === Number(orden)));
    const li = document.querySelector(`#fusion .parada[data-orden="${orden}"]`);
    if (li && desplazar) li.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function centrarParada(orden) {
    const p = ((datos && datos.ruta_fusion) || []).find((x) => x.orden === Number(orden));
    if (!tieneCoord(p)) return;
    marcarParada(orden, false);
    if (!mapa.hasLayer(capas.caminoFibra)) capas.caminoFibra.addTo(mapa);
    mapa.setView([p.lat, p.lon], Math.max(mapa.getZoom(), 18));
    mensaje(`${p.orden}. ${p.nombre}`, "ok");
  }

  function fusionTexto() {
    const paradas = (datos && datos.ruta_fusion) || [];
    const o = datos.origen_trafico;
    const l = [`Ruta de fusión – cliente ${coordTexto(datos.cliente.lat, datos.cliente.lon)}`,
               `OLT / nodo: ${o.nodo || "Pendiente de validar"}${o.confianza ? ` (confianza ${o.confianza})` : ""}` +
               (o.etiqueta ? ` – ${o.etiqueta}` : "")];
    if (o.diagnostico) l.push(`Diagnóstico: ${o.diagnostico.detalle}`);
    paradas.forEach((p) => {
      const partes = [`${p.orden}. ${p.nombre}${p.es_conexion ? " [punto de conexión]" : ""}`];
      const hilos = (p.hilos_anillo || []).map((h) => `${h.de_mufa || "?"} ${h.hilo_entrante || "?"} -> ${h.hacia_mufa || "?"} ${h.hilo_saliente || "?"}`);
      partes.push(hilos.length ? `hilos: ${hilos.join("; ")}` : "hilos: sin dato");
      const spl = (p.splitters_y_puertos || []).map((t) => t.texto);
      if (spl.length) partes.push(`splitter/puerto: ${spl.slice(0, 4).join(" | ")}`);
      partes.push(`fuente: ${(FUENTE_HILOS[p.fuente_hilos] || FUENTE_HILOS.sin_dato)[1]}`);
      if (p.identificacion !== "exacta") partes.push(`validar: ${IDENTIFICACION[p.identificacion] || p.identificacion}`);
      if ((p.notas || []).length) partes.push(`notas: ${p.notas.join(", ")}`);
      l.push(partes.join(" – "));
      if (mostrarPiloto && Array.isArray(p.fusiones_piloto) && p.fusiones_piloto.length) {
        l.push(`   PILOTO – VALIDAR: ` + p.fusiones_piloto.slice(0, 5).map((f) =>
          `${f.entrada} -> ${f.salida} (${f.color_tia}, ${Number(f.confianza).toFixed(2)})`).join(" | "));
      }
    });
    l.push(`Cliente: ${coordTexto(datos.cliente.lat, datos.cliente.lon)} (${metros(datos.ruta.distancia_m)} de ruta nueva desde ${datos.conexion.nombre})`);
    return l.join("\r\n");
  }

  function mostrarPestana(nombre) {
    document.querySelectorAll(".pestana").forEach((b) => {
      const activa = b.dataset.pestana === nombre;
      b.classList.toggle("activa", activa);
      b.setAttribute("aria-selected", String(activa));
    });
    $("tarjetas").hidden = nombre !== "resumen";
    $("fusion").hidden = nombre !== "fusion";
    $("panel-diagrama").hidden = nombre !== "diagrama";
    $("presupuesto-aprox").hidden = nombre !== "presupuesto";
    $("copiar-resumen").hidden = nombre !== "resumen";
    $("copiar-fusion").hidden = nombre !== "fusion";
    document.querySelector(".panel-acciones").hidden = nombre === "diagrama" || nombre === "presupuesto";
    $("panel").classList.toggle("ancho", nombre === "diagrama");      // diagrams are wide: the panel widens
    if ($("panel").hidden) { $("panel").hidden = false; $("abrir-panel").hidden = true; }
    actualizarOcupado();
    if (nombre === "diagrama" && visorPanel) visorPanel.alMostrar();
  }

  /** Width the panel covers, for the CSS that centres the search box in the visible map. */
  function actualizarOcupado() {
    const panel = $("panel");
    const ocupado = panel.hidden ? 0 : panel.offsetWidth + 20;
    document.documentElement.style.setProperty("--ocupado-derecha", `${ocupado}px`);
  }

  // ------------------------------------------------------------------ visor de diagramas (panel y pantalla completa)
  // Zoom resizes the image (width/height) instead of a CSS scale, so the SVG is drawn again at every
  // zoom and stays sharp. The mufa's label position (archivo.ancla, in cm of the page) is circled.
  const cacheDiagramas = new Map();   // md5 -> {url: data URL, origen: "visio" | "libreoffice"}, shared by both viewers
  const ZOOM_MAXIMO_PX = 60000;       // largest drawn width: enough to read the smallest hilo number
  const CM_ALREDEDOR = 30;            // "Ubicar mufa" shows about this much of the drawing around the mufa
  let visorPanel = null, visorModal = null;
  let diagramaActual = null;          // { titulo, archivos, indice } shown in the panel

  // «Círculo»: show or hide the ring that marks the mufa (and what a search in the diagram found); remembered on this PC.
  const prefDiagrama = { circulo: (() => { try { return localStorage.getItem("visor.circulo_diagrama") !== "0"; } catch (e) { return true; } })() };

  function crearVisor(ids) {
    const lienzo = $(ids.lienzo), img = $(ids.img), anillo = $(ids.anillo), estado = $(ids.estado);
    const v = { escala: 1, x: 0, y: 0, base: { w: 1, h: 1 }, arrastre: null, pedido: 0, archivo: null,
                cargado: false, pendiente: false, resultado: null, alCargar: null };
    const resalte = document.createElement("div");                    // the ring of what the diagram search found (another colour than the mufa's)
    resalte.className = "anillo-mufa anillo-busqueda";
    resalte.hidden = true;
    lienzo.appendChild(resalte);
    const sello = document.createElement("div");                      // where the image comes from: Visio itself (faithful) or LibreOffice's conversion
    sello.className = "diagrama-sello";
    sello.hidden = true;
    lienzo.appendChild(sello);

    function aplicar() {
      Object.assign(img.style, { left: `${v.x}px`, top: `${v.y}px`,
                                 width: `${v.base.w * v.escala}px`, height: `${v.base.h * v.escala}px` });
      const a = v.archivo && v.archivo.ancla;
      anillo.hidden = !(a && v.cargado && prefDiagrama.circulo);
      if (!anillo.hidden) {
        anillo.style.left = `${v.x + (a.x_cm / a.ancho_cm) * v.base.w * v.escala}px`;
        anillo.style.top = `${v.y + (a.y_cm / a.alto_cm) * v.base.h * v.escala}px`;
      }
      const r = v.resultado;
      resalte.hidden = !(r && v.cargado && prefDiagrama.circulo);
      if (!resalte.hidden) {
        resalte.style.left = `${v.x + (r.x_cm / r.ancho_cm) * v.base.w * v.escala}px`;
        resalte.style.top = `${v.y + (r.y_cm / r.alto_cm) * v.base.h * v.escala}px`;
      }
    }
    v.refrescar = aplicar;
    /** Zoom to a text found by the diagram search ({x_cm, y_cm, ancho_cm, alto_cm}) and mark it with the ring. */
    v.irA = (r) => {
      if (!v.cargado || !r) return false;
      v.resultado = r;
      const w = lienzo.clientWidth, h = lienzo.clientHeight;
      const pxPorCm = v.base.w / r.ancho_cm;
      v.escala = Math.min(Math.min(w, h) / (CM_ALREDEDOR * pxPorCm), ZOOM_MAXIMO_PX / v.base.w);
      v.x = w / 2 - (r.x_cm / r.ancho_cm) * v.base.w * v.escala;
      v.y = h / 2 - (r.y_cm / r.alto_cm) * v.base.h * v.escala;
      aplicar();
      return true;
    };
    v.quitarResalte = () => { v.resultado = null; resalte.hidden = true; };
    v.ajustar = () => {
      const w = lienzo.clientWidth, h = lienzo.clientHeight;
      v.escala = Math.min(w / v.base.w, h / v.base.h) * 0.97;
      v.x = (w - v.base.w * v.escala) / 2;
      v.y = (h - v.base.h * v.escala) / 2;
      aplicar();
    };
    /** Zoom to the mufa and circle it; false (and the whole diagram) when its position is unknown. */
    v.ubicar = () => {
      const a = v.archivo && v.archivo.ancla;
      if (!a || !v.cargado) { v.ajustar(); return false; }
      const w = lienzo.clientWidth, h = lienzo.clientHeight;
      const pxPorCm = v.base.w / a.ancho_cm;
      v.escala = Math.min(Math.min(w, h) / (CM_ALREDEDOR * pxPorCm), ZOOM_MAXIMO_PX / v.base.w);
      v.x = w / 2 - (a.x_cm / a.ancho_cm) * v.base.w * v.escala;
      v.y = h / 2 - (a.y_cm / a.alto_cm) * v.base.h * v.escala;
      aplicar();
      return true;
    };
    v.zoom = (factor, cx, cy) => {
      if (!v.cargado) return;
      if (cx === undefined) { cx = lienzo.clientWidth / 2; cy = lienzo.clientHeight / 2; }
      const minimo = Math.min(lienzo.clientWidth / v.base.w, lienzo.clientHeight / v.base.h) * 0.3;
      const nueva = Math.min(Math.max(v.escala * factor, minimo), ZOOM_MAXIMO_PX / v.base.w);
      v.x = cx - (cx - v.x) * (nueva / v.escala);
      v.y = cy - (cy - v.y) * (nueva / v.escala);
      v.escala = nueva;
      aplicar();
    };
    const colocar = () => {               // first view of a diagram: on the mufa when known
      if (!lienzo.clientWidth) { v.pendiente = true; return; }     // hidden: place it when shown
      v.pendiente = false;
      if (!v.ubicar() && v.archivo) mensaje("No se encontró la mufa dentro de este diagrama: se muestra completo");
    };
    v.alMostrar = () => { if (v.pendiente && v.cargado) colocar(); };
    v.limpiar = (texto = "") => {
      v.pedido++;
      v.archivo = null;
      v.cargado = false;
      v.resultado = null;
      img.hidden = true;
      anillo.hidden = true;
      resalte.hidden = true;
      sello.hidden = true;
      estado.className = "diagrama-estado";
      estado.textContent = texto;
    };
    v.cargar = async (archivo) => {
      const pedido = ++v.pedido;          // ignore answers for a diagram that is no longer selected
      v.archivo = archivo;
      v.cargado = false;
      v.resultado = null;
      img.hidden = true;
      anillo.hidden = true;
      resalte.hidden = true;
      sello.hidden = true;
      if (ids.ruta) $(ids.ruta).textContent = archivo.ruta_relativa;
      const origenImagen = (origen) => {               // where the image comes from: Visio itself (faithful) or LibreOffice's conversion
        const deVisio = origen === "visio";
        sello.textContent = deVisio ? "Visio" : "LibreOffice";
        sello.className = "diagrama-sello " + (deVisio ? "visio" : "libreoffice");
        sello.title = deVisio ? "Imagen exportada por el propio Visio: igual al original"
          : "Conversión de LibreOffice: algunos textos o figuras pueden verse descolocados. Se corrige exportando el diagrama con Visio (herramientas\\exportar_svg_visio.py)";
        sello.hidden = false;
        if (!ids.ruta) return;
        const nota = document.createElement("span");
        nota.className = "diagrama-origen " + (origen === "visio" ? "visio" : "libreoffice");
        nota.textContent = origen === "visio" ? " · Imagen: Visio" : " · Imagen: conversión LibreOffice (puede verse descolocada)";
        $(ids.ruta).append(nota);
      };
      estado.className = "diagrama-estado";
      estado.innerHTML = `<span class="spinner"></span> Generando el diagrama… la primera vez tarda unos segundos`;
      let { url, origen } = cacheDiagramas.get(archivo.md5) || {};
      if (!url) {
        let res;
        try { res = await api.diagrama(archivo.md5, 0); } catch (e) { res = { ok: false, error: String(e) }; }
        if (pedido !== v.pedido) return;
        if (!res.ok) {
          estado.className = "diagrama-estado error";
          estado.textContent = res.error;
          return;
        }
        url = res.data_url;
        origen = res.origen;
        cacheDiagramas.set(archivo.md5, { url, origen });
      }
      origenImagen(origen);
      img.onload = () => {
        if (pedido !== v.pedido) return;
        v.base = { w: img.naturalWidth || 1600, h: img.naturalHeight || 1000 };
        v.cargado = true;
        estado.innerHTML = "";
        img.hidden = false;
        colocar();
        if (v.alCargar) v.alCargar();                      // the diagram search looks again in this one if something is typed
      };
      img.src = url;
    };

    lienzo.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = lienzo.getBoundingClientRect();
      v.zoom(e.deltaY < 0 ? 1.18 : 1 / 1.18, e.clientX - r.left, e.clientY - r.top);
    }, { passive: false });
    lienzo.addEventListener("dblclick", (e) => {
      const r = lienzo.getBoundingClientRect();
      v.zoom(2, e.clientX - r.left, e.clientY - r.top);
    });
    lienzo.addEventListener("pointerdown", (e) => {
      v.arrastre = { x: e.clientX - v.x, y: e.clientY - v.y };
      lienzo.setPointerCapture(e.pointerId);
      lienzo.classList.add("arrastrando");
    });
    lienzo.addEventListener("pointermove", (e) => {
      if (!v.arrastre) return;
      v.x = e.clientX - v.arrastre.x;
      v.y = e.clientY - v.arrastre.y;
      aplicar();
    });
    const soltar = () => { v.arrastre = null; lienzo.classList.remove("arrastrando"); };
    lienzo.addEventListener("pointerup", soltar);
    lienzo.addEventListener("pointercancel", soltar);
    return v;
  }

  const ROLES = { principal: "diagrama de la mufa", vecino: "como vecina", red: "en diagrama de red",
                  por_nombre: "nombre encontrado aquí, sin coordenada" };
  const opcionesArchivos = (archivos) => archivos.map((a, i) =>
    `<option value="${i}">${esc(a.nombre)} (${esc(ROLES[a.rol] || a.rol)}${a.tipo_diagrama ? ", " + esc(a.tipo_diagrama) : ""}` +
    `${a.ancla ? "" : " · sin ubicar"})</option>`).join("");

  function htmlInfoMufa(m, titulo) {
    const coord = tieneCoord(m) ? coordTexto(m.lat, m.lon) : `<span class="sin-coord">sin coordenadas</span>`;
    const sub = [m.tipo, m.propietario, m.zona].filter(Boolean).map(esc).join(" · ");
    const hilos = (m.hilos_anillo || []).map((h) =>
      `<li>${esc(h.de_mufa || "?")} <b>${esc(h.hilo_entrante || "?")}</b> → ${esc(h.hacia_mufa || "?")} <b>${esc(h.hilo_saliente || "?")}</b></li>`).join("");
    const textos = (m.splitters_y_puertos || []).slice(0, 4).map((t) => `<li>${esc(t.texto)}</li>`).join("");
    const diagramas = (m.archivos || []).filter((a) => a.diagrama).length;
    return `<h3>${esc(titulo || m.nombre)}</h3>
      <div class="sub">${sub ? sub + " · " : ""}${coord} · ${diagramas} diagrama(s)</div>
      ${insignias(m)}
      ${hilos ? `<ul class="lista-textos">${hilos}</ul>` : ""}
      ${textos ? `<ul class="lista-textos">${textos}</ul>` : ""}`;
  }

  /** Show a mufa's diagrams in the panel's "Diagrama" tab (the panel widens). */
  function mostrarDiagrama(titulo, infoHtml, archivos, indice = 0, nombre = titulo, nodoId = null) {
    diagramaActual = { titulo, archivos, indice, nombre, nodo_id: nodoId };
    $("pd-info").innerHTML = infoHtml;
    $("pd-archivo").innerHTML = archivos.length ? opcionesArchivos(archivos) : `<option>Sin diagrama Visio</option>`;
    $("pd-archivo").disabled = archivos.length < 2;
    $("pd-archivo").value = String(indice);
    ["pd-menos", "pd-mas", "pd-ubicar", "pd-ajustar", "pd-pantalla", "pd-aparte"].forEach((id) => { $(id).disabled = !archivos.length; });
    mostrarPestana("diagrama");
    if (archivos.length) visorPanel.cargar(archivos[indice]);
    else visorPanel.limpiar("Esta mufa no aparece en ningún diagrama Visio");
  }

  function abrirDiagrama(orden) {             // "Ver diagrama" of a fusion-route stop
    const p = ((datos && datos.ruta_fusion) || []).find((x) => x.orden === Number(orden));
    if (!p) return;
    marcarParada(p.orden, false);
    mostrarDiagrama(`${p.orden}. ${p.nombre}`, htmlInfoMufa(p, `${p.orden}. ${p.nombre}`),
                    (p.archivos || []).filter((a) => a.diagrama), 0, p.nombre);
  }

  function abrirPantallaCompleta() {
    if (!diagramaActual || !diagramaActual.archivos.length) return;
    const { titulo, archivos, indice } = diagramaActual;
    $("diagrama-titulo").textContent = titulo;
    $("diagrama-archivo").innerHTML = opcionesArchivos(archivos);
    $("diagrama-archivo").disabled = archivos.length < 2;
    $("diagrama-archivo").value = String(indice);
    $("modal-diagrama").hidden = false;
    visorModal.cargar(archivos[indice]);
  }

  function cerrarDiagrama() {
    if (VENTANA && VENTANA.tipo === "diagrama") { cerrarVentana(); return; }       // a window of its own: closing it closes the window
    $("modal-diagrama").hidden = true;
    document.body.classList.remove("visio-al-lado");
    visorModal.limpiar();
  }

  /** Opens `tipo` ('diagrama' | 'mufa') in its own window of Windows; the window can be moved out of the program. */
  async function abrirVentana(tipo, parametros) {
    if (!api || !api.abrir_ventana) return { ok: false, error: "Esta versión no puede abrir ventanas aparte" };
    let r;
    try { r = await api.abrir_ventana(tipo, parametros); } catch (e) { r = { ok: false, error: String(e) }; }
    if (!r.ok) mensaje(r.error, "error");
    return r;
  }

  function cerrarVentana() {
    if (VENTANA && api) api.cerrar_ventana(VENTANA.titulo);
  }

  /** The diagram of the mufa now shown, in a window of its own (the in-program viewer closes). */
  async function diagramaAparte() {
    if (!diagramaActual || !diagramaActual.archivos.length) return;
    const r = await abrirVentana("diagrama", { nombre: diagramaActual.nombre, indice: diagramaActual.indice, nodo_id: diagramaActual.nodo_id || null, archivos: diagramaActual.archivos });
    if (r.ok && !$("modal-diagrama").hidden) cerrarDiagrama();
  }

  /** The mufa's Visio diagram in the modal viewer: `alLado` = right half of the screen beside the editor; else it fills the window. */
  /** The Visio mufa of that name that has a diagram, or null (the reason goes to the message). */
  /** `quien`: a name, or {nombre, nodo_id?, lat?, lon?}. Several mufas share a name, so the one meant is chosen by its Visio node, else by the nearest
   *  one to its coordinate, and only then by the first with that name. */
  async function mufaConDiagrama(quien) {
    const q = typeof quien === "object" && quien ? quien : { nombre: quien };
    const limpio = String(q.nombre || "").trim();
    let res;
    try { res = await api.buscar_mufa(limpio); } catch (e) { res = { ok: false, error: String(e) }; }
    if (!res.ok) { mensaje(res.error, "error"); return null; }
    const normal = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
    const m = await elegirMufa(res.resultados, q, normal);
    if (!m || !m.diagramas) { mensaje(`${limpio}: no tiene diagrama Visio`, "error"); return null; }
    return m;
  }

  const MAX_MISMO_NOMBRE_M = 1500;      // a Visio mufa with the same name farther than this is another mufa
  const RADIO_POR_COORDENADA_M = 30;    // the Visio and the KMZ agree on the place to a few metres: a Visio mufa this close is the one, whatever its name (the next mufa on the street is not)
  /** MF, MC and MUFA(S) are one word for a mufa (as the importer reads them): «MF EL BALCON» is «MUFA EL BALCON». */
  const canonico = (t) => String(t || "").replace(/[^a-z0-9 ]+/g, " ").replace(/\b(mf|mc|mufas?)\b/g, "mufa").replace(/\s+/g, " ").trim();
  const metrosEntre = (a, b) => (a.lat == null || b.lat == null ? Infinity : Math.hypot((a.lat - b.lat) * 111320, (a.lon - b.lon) * 111320 * Math.cos((a.lat * Math.PI) / 180)));

  /** The Visio mufa meant by `q` ({nombre, nodo_id?, lat?, lon?}), among the name search `resultados`. Its Visio node if it has one; else the nearest of the same name (not if
   *  it is far: it is another mufa); else the Visio mufa that is at its coordinate. Never a mufa that only shares some words («LOS POLLOS» is not «POLLOS NARCY'S»).
   *  Without a coordinate there is nothing to check against, so the first of the same name (or of the list) is kept. */
  async function elegirMufa(resultados, q, normal) {
    // the saved node counts only while it is still that mufa: a new import of the diagrams renumbers the nodes, and an old number may now be another mufa
    const mismo = (a, b) => canonico(normal(a)) === canonico(normal(b));
    if (q.nodo_id) {
      const exacta = resultados.find((x) => x.id === Number(q.nodo_id));
      if (exacta && (mismo(exacta.nombre, q.nombre) || metrosEntre(q, exacta) <= RADIO_POR_COORDENADA_M)) return exacta;
    }
    const iguales = resultados.filter((x) => mismo(x.nombre, q.nombre));
    if (q.lat == null || q.lon == null) return (iguales.length ? iguales : resultados)[0];
    const cerca = [...iguales].sort((a, b) => metrosEntre(q, a) - metrosEntre(q, b)).filter((x) => metrosEntre(q, x) <= MAX_MISMO_NOMBRE_M);
    if (cerca.length) return cerca[0];
    const sinCoordenada = iguales.filter((x) => x.lat == null || x.lon == null);          // a mufa the diagram draws with only its name: there is no place to compare, the name is all there is
    if (sinCoordenada.length === 1) return sinCoordenada[0];
    let res;
    try { res = await api.buscar_mufa_cerca(q.lat, q.lon, RADIO_POR_COORDENADA_M); } catch (e) { res = { ok: false }; }
    const delLugar = res && res.ok ? res.resultados.filter((x) => x.diagramas) : [];
    return delLugar[0] || null;
  }

  /** The place of the mufa asked for (when it has one), for a Visio node that has none. */
  const q_lugar = (quien) => (quien && typeof quien === "object" && quien.lat != null && quien.lon != null ? { lat: quien.lat, lon: quien.lon } : null);

  async function mostrarDiagramaDeMufa(quien, { alLado = false, indice = 0 } = {}) {
    const m = await mufaConDiagrama(quien);
    if (!m) return false;
    await seleccionarMufa(m, q_lugar(quien));
    if (!diagramaActual || !diagramaActual.archivos.length) return false;
    diagramaActual.indice = Math.min(indice, diagramaActual.archivos.length - 1);
    if (alLado) document.body.classList.add("visio-al-lado");
    abrirPantallaCompleta();
    return true;
  }

  /** "Ver Visio original" of the mufa editor (migración Visio, fase 5): the mufa's Visio diagram in
   *  the full viewer, on the right half of the screen, next to the editor. In the editor's own window it opens
   *  the diagram in another window of its own instead, so both can be placed anywhere. */
  async function verVisioAlLado(quien) {
    if (VENTANA && VENTANA.tipo === "mufa") {
      const m = await mufaConDiagrama(quien);
      return !!m && !!(await abrirVentana("diagrama", { nombre: m.nombre, nodo_id: m.id })).ok;
    }
    return mostrarDiagramaDeMufa(quien, { alLado: true });
  }

  function conectarDiagrama() {
    visorPanel = crearVisor({ lienzo: "pd-lienzo", img: "pd-img", anillo: "pd-anillo", estado: "pd-estado" });
    visorModal = crearVisor({ lienzo: "diagrama-lienzo", img: "diagrama-img", anillo: "diagrama-anillo",
                              estado: "diagrama-estado", ruta: "diagrama-ruta" });
    $("pd-mas").addEventListener("click", () => visorPanel.zoom(1.4));
    $("pd-menos").addEventListener("click", () => visorPanel.zoom(1 / 1.4));
    $("pd-ajustar").addEventListener("click", () => visorPanel.ajustar());
    $("pd-ubicar").addEventListener("click", () => {
      if (!visorPanel.ubicar()) mensaje("No se encontró la mufa dentro de este diagrama");
    });
    const circulo = {
      leer: () => prefDiagrama.circulo,
      poner: (on) => {
        prefDiagrama.circulo = !!on;
        try { localStorage.setItem("visor.circulo_diagrama", on ? "1" : "0"); } catch (e) { /* not saved: it works for this session */ }
        [visorPanel, visorModal].forEach((x) => x.refrescar());
        busquedas.forEach((b) => b.sincronizarCirculo());
      },
    };
    const busquedas = [[$("pd-busqueda"), visorPanel], [$("diagrama-busqueda"), visorModal]].map(([caja, visor]) => {
      const b = window.BusquedaDiagrama.montar(caja, { visor: () => visor, api: () => api, circulo, mensaje });
      visor.alCargar = () => b.alCargar();
      return b;
    });
    $("pd-pantalla").addEventListener("click", abrirPantallaCompleta);
    $("pd-aparte").addEventListener("click", diagramaAparte);
    $("diagrama-aparte").addEventListener("click", diagramaAparte);
    $("pd-archivo").addEventListener("change", (e) => {
      diagramaActual.indice = Number(e.target.value);
      visorPanel.cargar(diagramaActual.archivos[diagramaActual.indice]);
    });
    $("diagrama-cerrar").addEventListener("click", cerrarDiagrama);
    $("diagrama-mas").addEventListener("click", () => visorModal.zoom(1.4));
    $("diagrama-menos").addEventListener("click", () => visorModal.zoom(1 / 1.4));
    $("diagrama-ajustar").addEventListener("click", () => visorModal.ajustar());
    $("diagrama-ubicar").addEventListener("click", () => {
      if (!visorModal.ubicar()) mensaje("No se encontró la mufa dentro de este diagrama");
    });
    $("diagrama-archivo").addEventListener("change", (e) => {
      visorModal.cargar(diagramaActual.archivos[Number(e.target.value)]);
    });
    $("modal-diagrama").addEventListener("click", (e) => { if (e.target === $("modal-diagrama")) cerrarDiagrama(); });
    conectarTirador();
  }

  /** Drag the panel's left edge to change its width (one width for the diagram, one for the rest). */
  function conectarTirador() {
    const tirador = $("panel-tirador");
    let activo = false;
    tirador.addEventListener("pointerdown", (e) => {
      activo = true;
      tirador.setPointerCapture(e.pointerId);
      tirador.classList.add("activo");
    });
    tirador.addEventListener("pointermove", (e) => {
      if (!activo) return;
      const ancho = Math.round(Math.min(Math.max(window.innerWidth - e.clientX - 10, 260), window.innerWidth * 0.85));
      const variable = $("panel").classList.contains("ancho") ? "--ancho-panel-diagrama" : "--ancho-panel";
      document.documentElement.style.setProperty(variable, `${ancho}px`);
      actualizarOcupado();
    });
    const soltar = () => { activo = false; tirador.classList.remove("activo"); };
    tirador.addEventListener("pointerup", soltar);
    tirador.addEventListener("pointercancel", soltar);
  }

  // ------------------------------------------------------------------ buscador de mufas
  /** The search box is mapa/buscador.js; the viewer only closes its list and registers its own source (conectarBuscador). */
  const ocultarResultados = () => { if (window.Buscador) window.Buscador.ocultar(); };
  async function seleccionarMufa(m, lugar = null) {
    ocultarResultados();
    $("buscar-mufa").value = m.nombre;
    $("buscar-mufa").blur();
    mensaje(`Cargando ${m.nombre}…`, "cargando");
    let res;
    try { res = await api.mufa(m.id); } catch (e) { res = { ok: false, error: String(e) }; }
    if (!res.ok) { mensaje(res.error, "error"); return; }
    let d = res.mufa;
    const prestada = !tieneCoord(d) && lugar && lugar.lat != null && lugar.lon != null;       // the diagram has no coordinate for it: the one of the mufa it was assigned to is used
    if (prestada) d = { ...d, lat: lugar.lat, lon: lugar.lon };
    mostrarDiagrama(d.nombre, htmlInfoMufa(d), (d.archivos || []).filter((a) => a.diagrama), 0, d.nombre, d.nodo_id || m.id);
    capas.busqueda.clearLayers();
    if (tieneCoord(d)) {
      L.marker([d.lat, d.lon], { icon: ICONOS.buscada, zIndexOffset: 1200, pane: "buscada" })
        .bindTooltip(esc(d.nombre), { permanent: true, direction: "top", className: "etiqueta buscada" })
        .bindPopup(() => popupHtml({ nombre: d.nombre, tipo: `Mufa buscada · ${d.tipo || ""}`,
                                     filas: [["Zona", d.zona], ["Propietario", d.propietario]] }, L.latLng(d.lat, d.lon)))
        .addTo(capas.busqueda);
      refrescarCapas();
      // centre it in the part of the map the (now wider) panel does not cover
      mapa.setView([d.lat, d.lon], Math.max(mapa.getZoom(), 18), { animate: false });
      mapa.panBy([($("panel").offsetWidth + 20) / 2, 0], { animate: false });
      mensaje(`${d.nombre} · ${coordTexto(d.lat, d.lon)}${prestada ? " (la posición es la de la mufa asignada: el diagrama no trae coordenada)" : ""}`, "ok");
    } else {
      mensaje(`${d.nombre}: sin coordenadas en la base, no se puede ubicar en el mapa`, "error");
    }
  }

  /** Enter / double click on an EXISTING mufa of the network (KMZ "Lugares" or Visio nodes):
   *  its Visio diagram in the panel, with the same viewer as the search box (selector if several). */
  async function abrirDiagramaPorNombre(nombre, lat, lon, descripcion) {
    const limpio = String(nombre || "").trim();
    if (!limpio) return;
    mensaje(`Buscando el diagrama de ${limpio}…`, "cargando");
    let buscado = limpio, nodoId = null;
    if (window.Redes && window.Redes.disponible && lat != null && lon != null) {
      try {
        const r = await window.Redes.llamar("mufa_existente", { nombre: limpio, lat, lon });
        if (r.ok && r.mufa && r.mufa.nodo_visio) { nodoId = r.mufa.nodo_visio; buscado = r.mufa.nombre_visio || limpio; }          // the mufa of the network has its Visio mufa assigned: that is the one
      } catch (e) { /* without the network module the search goes by name and place */ }
    }
    let res;
    try { res = await api.buscar_mufa(buscado); } catch (e) { res = { ok: false, error: String(e) }; }
    if (!res.ok) { mensaje(res.error, "error"); return; }
    const normal = (t) => String(t || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();
    let m = await elegirMufa(res.resultados, { nombre: buscado, nodo_id: nodoId, lat: lat ?? null, lon: lon ?? null }, normal);
    if (!m && window.Redes && window.Redes.disponible) {          // the KMZ writes «MF X» and the Visio «MUFA X IDEAY»: by the words of the name, the comment («aparece en diagrama…») and the texts of the diagrams
      try {
        const r = await window.Redes.llamar("mufa_visio_kmz", { nombre: limpio, descripcion: descripcion || null, lat: lat ?? null, lon: lon ?? null });
        if (r.ok && r.nodo) m = r.nodo;
      } catch (e) { /* without the network module there is no second try */ }
    }
    if (!m) { mensaje(`${limpio}: no está en los diagramas Visio`, "error"); return; }
    if (!m.diagramas) { mensaje(`${m.nombre}: no tiene diagrama Visio`, "error"); return; }
    seleccionarMufa(m, lat != null && lon != null ? { lat, lon } : null);
  }

  function conectarBuscador() {
    window.Pin.iniciar({ mapa, capa: capas.coordenada, copiar, mensaje, usarParaRuta, alCambiar: refrescarCapas });
    window.Buscador.iniciar({ mapa, irACoordenada: (lat, lon) => window.Pin.poner(lat, lon) });
    window.Buscador.registrarFuente({          // the other sources register themselves (lugares.js, redes/comun.js)
      id: "visio", titulo: "Mufas y nodos (diagramas Visio)",
      async buscar(texto) {
        const res = await api.buscar_mufa(texto);
        if (!res.ok) throw new Error(res.error);
        return res.resultados.map((m) => ({ titulo: m.nombre, sinCoord: m.lat === null, dato: m,
          detalle: `${m.tipo}${m.zona ? " · " + m.zona : ""} · ${m.diagramas} diagrama(s)` }));
      },
      elegir: (item) => seleccionarMufa(item.dato),
    });
    window.Buscador.registrarFuente({          // a text written INSIDE the diagrams (a client, a splitter, a port, a note...)
      id: "texto_visio", titulo: "Texto dentro de los diagramas Visio",
      async buscar(texto) {
        const res = await api.buscar_texto_diagramas(texto);
        if (!res.ok) throw new Error(res.error);
        return res.resultados.map((d) => ({ titulo: d.nombre, dato: d, consulta: texto,
          detalle: `${d.coincidencias} coincidencia(s) · ${d.texto}` }));
      },
      elegir: (item) => abrirDiagramaConTexto(item.dato, item.consulta),
    });
  }

  /** A diagram found by its text: opened in the panel with the same text typed in its search box (it goes to the first match). */
  function abrirDiagramaConTexto(d, texto) {
    const campo = $("pd-busqueda").querySelector(".dg-bus-texto");
    if (campo) campo.value = texto;
    const archivo = { md5: d.md5, nombre: d.nombre, ruta_relativa: d.ruta_relativa, tipo_diagrama: d.tipo_diagrama, rol: "encontrado", diagrama: true, ancla: true };
    mostrarDiagrama(d.nombre, `<div class="nota">${esc(d.ruta_relativa)}<br>${esc(d.coincidencias)} coincidencia(s) de «${esc(texto)}»</div>`, [archivo], 0, d.nombre);
  }

  /** "Generar ruta" of the pin (and of the right-click menu and the recent coordinates): the route and its budget, at once. */
  function usarParaRuta(lat, lon) {
    if (calculando) { mensaje("Ya se está calculando una ruta: espere a que termine", "error"); return; }
    $("coord").value = coordTexto(lat, lon);
    generar();
  }

  /** A searched element of the network base: fly there and mark it like a searched mufa. */
  function marcarBuscada(lat, lon, nombre, tipo) {
    capas.busqueda.clearLayers();
    L.marker([lat, lon], { icon: ICONOS.buscada, zIndexOffset: 1200, pane: "buscada" })
      .bindTooltip(esc(nombre), { permanent: true, direction: "top", className: "etiqueta buscada" })
      .bindPopup(() => popupHtml({ nombre, tipo: `Buscado · ${tipo || ""}`, filas: [] }, L.latLng(lat, lon))).addTo(capas.busqueda);
    refrescarCapas();
    mapa.flyTo([lat, lon], Math.max(mapa.getZoom(), 18), { duration: 0.8 });
    mensaje(`${nombre} · ${coordTexto(lat, lon)}`, "ok");
  }
  // ------------------------------------------------------------------ cálculo
  async function generar() {
    if (calculando || !api) return;
    ocultarHistorial();
    const texto = $("coord").value.trim();
    if (!texto) {
      mensaje("Busque una coordenada arriba (latitud, longitud; ejemplo: 12.153328, -86.263438) y presione Generar ruta en su pincho", "error");
      return;
    }
    calculando = true;
    $("generar").disabled = true;
    mensaje("Calculando…", "cargando");
    let res;
    try {
      res = await api.calcular(texto);
    } catch (e) {
      res = { ok: false, error: "Error al comunicarse con Python: " + e };
    } finally {
      calculando = false;
      $("generar").disabled = false;
    }
    if (res.coordenada) {
      agregarHistorial(res.coordenada);
      $("coord").value = res.coordenada;
    }
    if (!res.ok) {
      mensaje(res.error, "error");
      return;
    }
    if (window.EditarRuta) window.EditarRuta.reiniciar();       // a new route: the edits and the poles by hand belong to the previous one
    datos = res.datos;
    postesMarcados.clear();       // marks belong to the previous route
    paradaActiva = null;
    mostrarPestana("resumen");    // the panel opens with the result (before drawing: the map fits around it)
    try {
      dibujar(datos);
      renderPanel();
      mensaje(datos.ruta.aproximada ? "Ruta aproximada (sin Google)" : "Ruta generada",
              datos.ruta.aproximada ? "error" : "ok");
    } catch (e) {
      console.error(e);
      mensaje("No se pudo dibujar la ruta: " + e.message, "error");
    }
    iniciarEstimacion();          // after drawing: the map never waits for the Excel
  }

  function limpiar() {
    if (med.activo) cancelarMedicion();
    if (window.EditarRuta) window.EditarRuta.reiniciar();
    limpiarCapas();
    datos = null;
    postesMarcados.clear();
    reiniciarEstimacion();
    paradaActiva = null;
    $("coord").value = "";
    renderPanel();
    if (!medidas.length) {        // nothing left to show: the panel closes (and its side tab too)
      $("panel").hidden = true;
      $("abrir-panel").hidden = true;
      actualizarOcupado();
    }
    mensaje("Busque una coordenada arriba y presione Generar ruta en su pincho");
  }

  // ------------------------------------------------------------------ historial
  let marcadoHist = -1;
  function agregarHistorial(texto) {
    const i = historial.indexOf(texto);
    if (i >= 0) historial.splice(i, 1);
    historial.unshift(texto);
    historial.length = Math.min(historial.length, MAX_HISTORIAL);
  }
  function mostrarHistorial() {
    const lista = $("historial");
    lista.innerHTML = historial.length
      ? historial.map((h, i) => `<li data-i="${i}" class="${i === marcadoHist ? "marcado" : ""}">${esc(h)}</li>`).join("")
      : `<li class="vacio">Sin coordenadas todavía</li>`;
    lista.hidden = false;
  }
  function ocultarHistorial() { $("historial").hidden = true; marcadoHist = -1; }
  function elegirHistorial(i) {
    if (i < 0 || i >= historial.length) return;
    if (calculando) { mensaje("Ya se está calculando una ruta: espere a que termine", "error"); return; }
    $("coord").value = historial[i];
    ocultarHistorial();
    generar();
  }

  // ------------------------------------------------------------------ menú de clic derecho
  let latlngMenu = null;
  function alClicDerecho(e) {
    if (med.activo) { terminarMedicion(); return; }
    latlngMenu = e.latlng;
    const menu = $("menu");
    menu.querySelectorAll(".menu-titulo").forEach((n) => n.remove());
    menu.insertAdjacentHTML("afterbegin",
      `<li class="menu-titulo">${coordTexto(e.latlng.lat, e.latlng.lng)}</li>`);
    menu.hidden = false;
    const { clientX: x, clientY: y } = e.originalEvent;
    menu.style.left = Math.min(x, window.innerWidth - menu.offsetWidth - 4) + "px";
    menu.style.top = Math.min(y, window.innerHeight - menu.offsetHeight - 4) + "px";
  }
  function ocultarMenu() { $("menu").hidden = true; }
  function accionMenu(accion) {
    if (!latlngMenu) return;
    const texto = coordTexto(latlngMenu.lat, latlngMenu.lng);
    if (accion === "usar") {
      usarParaRuta(latlngMenu.lat, latlngMenu.lng);
    } else if (accion === "copiar") {
      copiar(texto, `Coordenada copiada: ${texto}`);
    } else if (accion === "medir") {
      iniciarMedicion(latlngMenu);
    }
    ocultarMenu();
  }

  // ------------------------------------------------------------------ medición
  const med = { activo: false, puntos: [], capa: null, linea: null, guia: null, iman: null, color: COLORES.medida };
  const medidas = [];
  let siguienteMedida = 1;
  // Each new measurement takes the next color (readable on the satellite imagery), so several
  // measurements can be told apart; "＋ Nueva medida" (or N) saves the current one and starts another.
  const COLORES_MEDIDA = [COLORES.medida, "#FF4FD8", "#B6FF00", "#FFB000", "#9D8CFF", "#00FF9C", "#FF6B4A", "#FFFFFF"];
  let siguienteColor = 0;

  function distanciaTotal(puntos) {
    let total = 0;
    for (let i = 1; i < puntos.length; i++) total += puntos[i - 1].distanceTo(puntos[i]);
    return total;
  }

  function imantar(latlng) {
    const p = mapa.latLngToContainerPoint(latlng);
    let mejor = null, mejorPx = IMAN_PX;
    const candidatos = puntosIman.concat(...medidas.map((m) => m.puntos),
                                         ...Object.values(estadoRed).map((e) => e.puntos));
    for (const q of candidatos) {
      const px = p.distanceTo(mapa.latLngToContainerPoint(q));
      if (px < mejorPx) { mejor = q; mejorPx = px; }
    }
    return mejor ? L.latLng(mejor.lat, mejor.lng) : latlng;
  }

  function iniciarMedicion(desde) {
    if (med.activo) return;
    ocultarMenu();
    med.activo = true;
    med.puntos = [];
    med.color = COLORES_MEDIDA[siguienteColor++ % COLORES_MEDIDA.length];
    $("medir").classList.add("activo");
    $("medir").textContent = "✔ Terminar medida";
    $("nueva-medida").hidden = false;
    $("medir-ayuda").style.borderLeftColor = med.color;
    mapa.getContainer().classList.add("midiendo");
    $("medir-ayuda").hidden = false;
    med.capa = L.layerGroup().addTo(mapa);
    med.linea = L.polyline([], { color: med.color, weight: 4, interactive: false }).addTo(med.capa);
    med.guia = L.polyline([], { color: med.color, weight: 2, dashArray: "5 6", interactive: false }).addTo(med.capa);
    med.iman = L.circleMarker([0, 0], { radius: 9, color: med.color, weight: 2, fillOpacity: 0.25, interactive: false });
    if (desde) agregarPunto(imantar(desde));
    actualizarAyuda(null);
  }

  function agregarPunto(latlng) {
    if (!med.activo) return;
    const ultimo = med.puntos[med.puntos.length - 1];
    // The two clicks of a double click land on the same spot: ignore the repeat.
    if (ultimo && mapa.latLngToContainerPoint(ultimo).distanceTo(mapa.latLngToContainerPoint(latlng)) < 4) return;
    med.puntos.push(latlng);
    med.agregado = Date.now();                   // (a double click takes back the point of its first click: see iniciarMapa)
    med.linea.setLatLngs(med.puntos);
    L.circleMarker(latlng, { radius: 4, color: "#003a40", weight: 2, fillColor: med.color, fillOpacity: 1,
                             interactive: false }).addTo(med.capa);
    actualizarAyuda(null);
  }

  function quitarUltimoPunto() {
    if (!med.puntos.length) return;
    med.puntos.pop();
    const vertices = [];
    med.capa.eachLayer((l) => { if (l instanceof L.CircleMarker && l !== med.iman) vertices.push(l); });
    if (vertices.length) med.capa.removeLayer(vertices[vertices.length - 1]);
    med.linea.setLatLngs(med.puntos);
    med.guia.setLatLngs([]);
    actualizarAyuda(null);
  }

  function actualizarAyuda(cursor) {
    const total = distanciaTotal(med.puntos);
    let texto = med.puntos.length ? `Total: ${metros(total)}` : "Haga clic en el primer punto";
    if (cursor && med.puntos.length) {
      const tramo = med.puntos[med.puntos.length - 1].distanceTo(cursor);
      texto = `Tramo: ${metros(tramo)} · Total: ${metros(total + tramo)}`;
    }
    $("medir-total").textContent = texto;
  }

  function alMoverMouse(e) {
    if (!med.activo) return;
    const punto = imantar(e.latlng);
    if (punto !== e.latlng) { med.iman.setLatLng(punto); if (!med.capa.hasLayer(med.iman)) med.iman.addTo(med.capa); }
    else if (med.capa.hasLayer(med.iman)) med.capa.removeLayer(med.iman);
    if (med.puntos.length) med.guia.setLatLngs([med.puntos[med.puntos.length - 1], punto]);
    actualizarAyuda(punto);
  }

  function alClicMapa(e) {
    ocultarMenu();
    ocultarHistorial();
    if (med.activo) agregarPunto(imantar(e.latlng));
  }

  function salirModoMedicion() {
    med.activo = false;
    if (med.capa) mapa.removeLayer(med.capa);
    med.capa = med.linea = med.guia = med.iman = null;
    med.puntos = [];
    $("medir").classList.remove("activo");
    $("medir").innerHTML = "&#x1F4CF; Medir";
    $("nueva-medida").hidden = true;
    mapa.getContainer().classList.remove("midiendo");
    $("medir-ayuda").hidden = true;
  }

  function cancelarMedicion() {
    salirModoMedicion();
    mensaje("Medición cancelada");
  }

  function terminarMedicion() {
    if (!med.activo) return;
    const puntos = med.puntos.slice(), color = med.color;
    salirModoMedicion();
    if (puntos.length < 2) { mensaje("Medición cancelada: se necesitan al menos dos puntos"); return; }
    const medida = crearMedida(puntos, color);
    mensaje(`${medida.nombre}: ${metros(medida.total)}`, "ok");
  }

  /** "＋ Nueva medida" / N: keep the measurement in progress (if it has 2+ points) and start the next one
   *  right away, in the next color; the earlier measurements stay on the map. */
  function nuevaMedida() {
    if (!med.activo) { iniciarMedicion(null); return; }
    const puntos = med.puntos.slice(), color = med.color;
    salirModoMedicion();
    const medida = puntos.length >= 2 ? crearMedida(puntos, color) : null;
    iniciarMedicion(null);
    mensaje(medida ? `${medida.nombre}: ${metros(medida.total)} guardada · nueva medida en curso`
                   : "Nueva medida en curso", "ok");
  }

  function crearMedida(puntos, color = COLORES.medida) {
    const id = siguienteMedida++;
    const medida = { id, nombre: `Medida ${id}`, puntos, color, total: distanciaTotal(puntos), capa: L.featureGroup() };
    L.polyline(puntos, { color: "#003a40", weight: 7, opacity: 0.7, interactive: false }).addTo(medida.capa);
    const linea = L.polyline(puntos, { color, weight: 4 }).addTo(medida.capa);
    puntos.forEach((p) => L.circleMarker(p, { radius: 4, color: "#003a40", weight: 2, fillColor: color,
                                              fillOpacity: 1, interactive: false }).addTo(medida.capa));
    if (puntos.length > 2) {                                    // length of every segment
      for (let i = 1; i < puntos.length; i++) {
        const medio = L.latLng((puntos[i - 1].lat + puntos[i].lat) / 2, (puntos[i - 1].lng + puntos[i].lng) / 2);
        L.marker(medio, { icon: iconoVacio(), interactive: false, keyboard: false })
          .bindTooltip(metros(puntos[i - 1].distanceTo(puntos[i])),
                       { permanent: true, direction: "center", className: "tooltip-tramo" })
          .addTo(medida.capa);
      }
    }
    medida.etiqueta = L.marker(puntos[puntos.length - 1], { icon: iconoVacio(), interactive: false, keyboard: false })
      .bindTooltip(textoEtiqueta(medida), { permanent: true, direction: "right", offset: [8, 0], className: "tooltip-medida" })
      .addTo(medida.capa);
    linea.on("click", (e) => {
      if (med.activo) return;
      L.DomEvent.stopPropagation(e);
      const tramos = puntos.slice(1).map((p, i) => `<dt>Tramo ${i + 1}</dt><dd>${metros(puntos[i].distanceTo(p))}</dd>`).join("");
      L.popup({ maxWidth: 300 }).setLatLng(e.latlng).setContent(
        `<div class="popup"><h3>${esc(medida.nombre)}</h3><div class="tipo">Medida propia</div>
         <dl><dt>Distancia</dt><dd><b>${metros(medida.total)}</b></dd>${tramos}</dl>
         <div class="medida-detalle">${MedicionTotal.htmlDetalle(medida)}</div>
         <div class="acciones">
           <button type="button" class="btn btn-chico" data-copiar-medida="${id}">Copiar medida</button>
           <button type="button" class="btn btn-chico" data-quitar-medida="${id}">Borrar</button>
         </div></div>`).openOn(mapa);
    });
    medida.capa.addTo(capas.medidas);
    medidas.push(medida);
    $("borrar-medidas").disabled = false;
    renderPanel();
    if ($("panel").hidden) mostrarPestana("resumen");     // "Mis medidas" lives in the summary
    MedicionTotal.pedir(medida);                          // metraje final now, the total a few seconds later
    return medida;
  }

  const textoEtiqueta = (medida) => `<span class="muestra-medida" style="background:${medida.color}"></span>${esc(medida.nombre)}: ${metros(medida.total)}${esc(MedicionTotal.textoCorto(medida))}`;

  /** The numbers of a measure changed (metraje final, total): card, end-of-line label and an open popup. */
  function medidaCambio(medida) {
    if (!medidas.includes(medida)) return;
    if (medida.etiqueta) medida.etiqueta.setTooltipContent(textoEtiqueta(medida));
    renderPanel();
    const abierto = document.querySelector(".leaflet-popup .medida-detalle");
    if (abierto && abierto.closest(".popup").querySelector(`[data-quitar-medida="${medida.id}"]`)) {
      abierto.innerHTML = MedicionTotal.htmlDetalle(medida);
    }
  }

  function quitarMedida(id) {
    const i = medidas.findIndex((m) => m.id === id);
    if (i < 0) return;
    medidas[i].calc = null;                                 // an answer still on its way is dropped
    capas.medidas.removeLayer(medidas[i].capa);
    medidas.splice(i, 1);
    mapa.closePopup();
    $("borrar-medidas").disabled = !medidas.length;
    renderPanel();
  }

  function borrarMedidas() {
    medidas.forEach((m) => { m.calc = null; });
    capas.medidas.clearLayers();
    medidas.length = 0;
    siguienteMedida = 1;
    siguienteColor = med.activo ? 1 : 0;        // the one in progress keeps the first color
    $("borrar-medidas").disabled = true;
    renderPanel();
    mensaje("Medidas borradas");
  }

  // ------------------------------------------------------------------ presupuestos
  // Same budget generation as POST /presupuesto (Python: visor_rutas/presupuesto_visor.py), saved
  // in output/visor and never sent. Amounts come from the workbook as LibreOffice computed it.
  const MONEDA = "C$";                // the template's currency (number format _-"C$"* #,##0.00_-)
  const dinero = (v) => (v === null || v === undefined ? "—" : `${MONEDA} ${num(v, 2)}`);
  const cantidad = (v) => (v === null || v === undefined ? "—"
    : Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 }));
  const CAMPOS_FORM = ["ticket_id", "coordenada", "client_name", "client_code", "sales_exec", "contact_name",
                       "contact_phone", "service_type", "medium", "bandwidth", "technology", "node_name", "odf_rack_ports", "raw_comment"];
  const pres = { bomRev: 0, config: null, cargaConfig: null, actual: null, hoja: "Presupuesto", html: new Map(), pdfUrl: null,
                 pdfDe: null, zoom: 1, generando: false };
  const estim = { token: 0, estado: "vacio", datos: null, error: null };
  const totalDe = (resultado) => ((resultado.resumen.totales || []).find((t) => t.clave === "total") || {}).valor;

  // --- vistas (menú lateral: menu.js)
  // "mapa" is the map itself; the other views (class "vista", data-vista) cover it. The network
  // module's views are in redes/*.js (window.RedesVistas).
  function mostrarVista(nombre) {
    if (nombre === "configuracion") { abrirConfiguracion(false); return; }
    document.querySelectorAll(".vista").forEach((v) => { v.hidden = v.dataset.vista !== nombre; });
    if (window.Menu) Menu.marcarActivo(nombre);
    if (nombre !== "mapa") {
      if (med.activo) terminarMedicion();
      ocultarMenu();
    }
    if (nombre === "presupuesto") {
      cargarConfigPresupuesto();
      if (!$("f-coordenada").value) usarCoordenadaMapa(false);
    } else if (nombre === "mapa" && mapa) {
      mapa.invalidateSize();
    }
    if (nombre === "planificacion") cargarPlanificacion(false);
    if (nombre === "tickets" && window.Tickets) window.Tickets.mostrar();
    if (window.RedesVistas && window.RedesVistas[nombre]) window.RedesVistas[nombre].mostrar();
  }

  // --- vista "Planificación": la app /planificacion/ del servicio, dentro del visor (la clave va en la dirección y la app la guarda y la borra de ahí)
  const plan = { url: null };
  async function cargarPlanificacion(forzar) {
    const marco = $("plan-marco"), error = $("plan-error");
    if (plan.url && !forzar) return;
    error.hidden = false; error.innerHTML = '<span class="spinner"></span> Abriendo la planificación…'; marco.hidden = true;
    let r;
    try { r = await api.planificacion_acceso(); } catch (e) { r = { ok: false, error: "No se pudo abrir la planificación: " + e }; }
    if (!r.ok) { plan.url = null; error.textContent = r.error; $("plan-nota").textContent = ""; return; }
    plan.url = r.url;
    error.hidden = true; marco.hidden = false;
    $("plan-nota").textContent = r.url;
    marco.src = `${r.url}/planificacion/${r.clave ? "#clave=" + encodeURIComponent(r.clave) : ""}`;
  }
  $("plan-recargar").addEventListener("click", () => { plan.url = null; cargarPlanificacion(true); });

  // --- formulario "Generar presupuesto"
  function cargarConfigPresupuesto() {
    // One request shared by every caller: the options must be in place before a form is filled.
    if (!pres.cargaConfig && api) {
      pres.cargaConfig = (async () => {
        try {
          const r = await api.presupuesto_config();
          if (r && r.ok) {
            pres.config = r;
            $("f-service_type").innerHTML = r.servicios.map((s) => `<option>${esc(s)}</option>`).join("");
            $("f-medium").innerHTML = r.medios.map((m) => `<option>${esc(m)}</option>`).join("");
            if (!$("f-bandwidth").value) $("f-bandwidth").value = r.estimacion.bandwidth;
            if (!r.libreoffice) vpEstado("LibreOffice no está disponible: el Excel se genera igual y los totales se ven al abrirlo en Excel.", "error");
          } else {
            pres.cargaConfig = null;
          }
        } catch (e) {
          pres.cargaConfig = null;
          vpEstado("No se pudo leer la configuración: " + e, "error");
        }
        return pres.config;
      })();
    }
    return pres.cargaConfig || Promise.resolve(pres.config);
  }
  function usarCoordenadaMapa(avisar = true) {
    const texto = datos ? coordTexto(datos.cliente.lat, datos.cliente.lon) : $("coord").value.trim();
    if (texto) $("f-coordenada").value = texto;
    else if (avisar) vpEstado("No hay coordenada en el mapa todavía", "error");
  }
  function leerFormulario() {
    const campos = {};
    CAMPOS_FORM.forEach((k) => { campos[k] = $("f-" + k).value; });
    return campos;
  }
  function llenarFormulario(campos) {
    CAMPOS_FORM.forEach((k) => {
      if (campos[k] === undefined || campos[k] === null) return;
      const campo = $("f-" + k);
      if (campo.tagName === "SELECT" && ![...campo.options].some((o) => o.value === String(campos[k]))) {
        campo.insertAdjacentHTML("beforeend", `<option>${esc(campos[k])}</option>`);
      }
      campo.value = campos[k];
    });
    mostrarCampoNodo();
  }
  /** The node of the route is asked only for Metro (the other technologies go to the nearest mufa). */
  function mostrarCampoNodo() {
    const metro = $("f-technology").value === "metro";
    $("vp-campo-nodo").hidden = !metro;
    if (metro && !nodosCargados) cargarNodos();
  }
  let nodosCargados = false;
  async function cargarNodos() {
    nodosCargados = true;                        // the list of names helps to type; typing any name still works without it
    try {
      const r = await api.nodos_lista();
      if (r && r.ok) $("lista-nodos").innerHTML = r.nodos.map((n) => `<option value="${esc(n)}"></option>`).join("");
    } catch (e) { /* free text */ }
  }
  function marcarErrores(errores) {
    CAMPOS_FORM.forEach((k) => {
      const caja = $("f-" + k).closest(".vp-campo");
      const texto = errores && errores[k];
      caja.classList.toggle("invalido", !!texto);
      caja.querySelector("small").textContent = texto || "";
    });
    const primero = errores && CAMPOS_FORM.find((k) => errores[k]);
    if (primero) $("f-" + primero).focus();
  }
  function vpEstado(texto, tipo = "") {
    const caja = $("vp-estado");
    caja.className = "vp-estado" + (tipo ? " " + tipo : "");
    caja.innerHTML = (tipo === "cargando" ? `<span class="spinner"></span> ` : "") + esc(texto);
  }
  function aviso(texto, tipo) {
    if (!$("vista-presupuesto").hidden) vpEstado(texto, tipo); else mensaje(texto, tipo);
  }

  // The poles marked on the map apply only to a budget of the same client coordinate as the map's route.
  function marcasParaFormulario(coordenada) {
    if (!datos || !postesMarcados.size) return [];
    const partes = String(coordenada || "").trim().replace(/^[([]|[)\]]$/g, "").split(/[,;\s]+/).filter(Boolean);
    if (partes.length !== 2) return [];
    const [lat, lon] = partes.map(Number);
    const igual = (a, b) => Math.abs(a - b) < 5e-7;
    return igual(lat, datos.cliente.lat) && igual(lon, datos.cliente.lon) ? metrosMarcados() : [];
  }

  function marcasParaCliente(coordenada) {         // is the budget form for the client of the route on the map?
    const partes = String(coordenada || "").trim().replace(/^[([]|[)\]]$/g, "").split(/[,;\s]+/).filter(Boolean).map(Number);
    return partes.length === 2 && Math.abs(partes[0] - datos.cliente.lat) < 5e-7 && Math.abs(partes[1] - datos.cliente.lon) < 5e-7;
  }

  async function generarPresupuesto(ev) {
    if (ev) ev.preventDefault();
    if (pres.generando || !api) return;
    await cargarConfigPresupuesto();
    marcarErrores(null);
    pres.generando = true;
    $("vp-generar").disabled = true;
    const campos = leerFormulario();
    const marcas = marcasParaFormulario(campos.coordenada);
    if (marcas.length) campos.postes_existentes_m = marcas;
    if (window.EditarRuta) Object.assign(campos, window.EditarRuta.paramsFormulario(campos.coordenada));
    if (window.EditarFusion && window.EditarFusion.mufasTocadas() !== null && datos && marcasParaCliente(campos.coordenada)) campos.mufas_tocadas = window.EditarFusion.mufasTocadas();      // the route edited on the map, if it is for this client
    vpEstado("Generando presupuesto… (ruta, mapa y LibreOffice: puede tardar 10–40 s)" +
             (marcas.length ? ` con ${marcas.length} poste(s) nuevo(s) marcados como existentes` : ""), "cargando");
    let r;
    try {
      r = await api.generar_presupuesto(campos);
    } catch (e) {
      r = { ok: false, error: "Error al comunicarse con Python: " + e };
    } finally {
      pres.generando = false;
      $("vp-generar").disabled = false;
    }
    if (!r.ok) { marcarErrores(r.errores); vpEstado(r.error, "error"); return; }
    const lg = r.resultado.en_lugares;                       // the route also goes to Mis lugares (folder «Presupuestos»)
    vpEstado(`Presupuesto generado: ${r.resultado.nombre} (no enviado)` +
             (lg && lg.ok ? ` · ruta guardada en Mis lugares › Presupuestos › ${lg.nombre}` : "") +
             (lg && !lg.ok ? ` · la ruta NO se guardó en Mis lugares (${lg.error})` : ""), lg && !lg.ok ? "error" : "ok");
    if (lg && lg.ok && window.MisLugares && window.MisLugares.cargar) window.MisLugares.cargar();         // the new route shows in the panel
    hist.cargado = false;                    // the history reads the folder again next time
    mostrarResultado(r.resultado);
  }

  /** The route of a budget edited in Mis lugares: the budget is made again from it (same form data, the edited route instead of Google's): new Excel, PDF and map picture,
   *  and the new poles every 50 m again in its folder. */
  async function rehacerPresupuestoDeRuta(solicitud, puntos) {
    if (pres.generando || !api) { mensaje("Ya se está generando un presupuesto: espere a que termine", "error"); return; }
    pres.generando = true;
    mensaje("Generando el presupuesto de nuevo con la ruta editada… (mapa, postes y LibreOffice: 10–40 s)", "cargando");
    let r;
    try {
      r = await api.generar_presupuesto({ ...solicitud, ruta_editada: puntos });
    } catch (e) {
      r = { ok: false, error: "Error al comunicarse con Python: " + e };
    } finally {
      pres.generando = false;
    }
    if (!r.ok) { mensaje(r.error || "No se pudo generar el presupuesto", "error"); return; }
    const lg = r.resultado.en_lugares;
    mensaje(`Presupuesto generado de nuevo: ${r.resultado.nombre}` + (lg && !lg.ok ? ` · la ruta NO se guardó en Mis lugares (${lg.error})` : ""), lg && !lg.ok ? "error" : "ok");
    if (window.MisLugares && window.MisLugares.cargar) window.MisLugares.cargar();
    hist.cargado = false;
    mostrarVista("presupuesto");
    mostrarResultado(r.resultado);
  }

  // --- historial: presupuestos guardados por el visor (output/visor; en remoto, los del servidor)
  const hist = { lista: [], cargado: false, seleccionado: null };

  /** «Hacer presupuesto» of a Kayako ticket: opens «Nuevo presupuesto» with the form filled with what the ticket says (the ticket's comment is not copied into it). */
  async function rellenarPresupuestoDeTicket(s) {
    mostrarVista("presupuesto");
    mostrarPestanaVp("nuevo");
    await cargarConfigPresupuesto();
    const poner = (id, valor) => { const e = $(id); if (e && valor) e.value = valor; };
    $("vp-form").reset();
    poner("f-ticket_id", s.ticket_id); poner("f-client_name", s.client_name); poner("f-client_code", s.client_code); poner("f-sales_exec", s.sales_exec);
    poner("f-contact_name", s.contact_name); poner("f-contact_phone", s.contact_phone); poner("f-coordenada", s.coordenada);
    const elegir = (id, texto) => {                                            // the option of the list that the ticket's text names (the list is the program's own)
      const sel = $(id), t = String(texto || "").toLowerCase();
      const op = t && [...sel.options].find((o) => o.value.toLowerCase() === t || t.includes(o.value.toLowerCase()));
      if (op) sel.value = op.value;
    };
    elegir("f-service_type", s.servicio); elegir("f-medium", s.medium);
    if (s.bandwidth) $("f-bandwidth").value = s.bandwidth;
    else if (pres.config) $("f-bandwidth").value = pres.config.estimacion.bandwidth;
    vpEstado(s.coordenada ? `Formulario llenado con el ticket ${s.ticket_id}: revíselo y presione «Generar presupuesto»` : `Formulario llenado con el ticket ${s.ticket_id}. Falta la coordenada del cliente: escríbala.`, s.coordenada ? "ok" : "error");
    $("f-coordenada").focus();
  }

  function mostrarPestanaVp(nombre) {
    document.querySelectorAll(".vp-tab").forEach((b) => b.classList.toggle("activa", b.dataset.vpTab === nombre));
    $("vp-form").hidden = nombre !== "nuevo";
    $("vp-historial").hidden = nombre !== "historial";
    if (nombre === "historial" && !hist.cargado) cargarHistorial();
  }

  async function cargarHistorial() {
    $("vp-hist-lista").innerHTML = `<li class="vacio"><span class="spinner"></span> Leyendo los presupuestos…</li>`;
    let r;
    try { r = await api.historial_presupuestos(); } catch (e) { r = { ok: false, error: String(e) }; }
    if (!r.ok) { $("vp-hist-lista").innerHTML = `<li class="vacio error">${esc(r.error)}</li>`; return; }
    hist.lista = r.presupuestos;
    hist.cargado = true;
    pintarHistorial();
  }

  function fechaCortaHora(iso) {
    const d = new Date(iso);
    return isNaN(d) ? String(iso || "") : d.toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" });
  }

  function pintarHistorial() {
    const filtro = $("vp-hist-filtro").value.trim().toLowerCase();
    const conAprox = $("vp-hist-estimaciones").checked;
    const visibles = hist.lista.filter((p) => (conAprox || !p.estimacion)
      && (!filtro || `${p.cliente} ${p.coordenada || ""} ${fechaCortaHora(p.fecha)} ${p.nombre}`.toLowerCase().includes(filtro)));
    $("vp-hist-lista").innerHTML = visibles.length ? visibles.map((p) => `<li data-hist="${esc(p.archivo)}"
        class="${hist.seleccionado === p.archivo ? "sel" : ""}" title="${esc(p.nombre)}">
        <b>${esc(p.cliente)}${p.estimacion ? `<span class="vp-hist-etiqueta">Aproximado</span>` : ""}</b>
        <span>${esc(fechaCortaHora(p.fecha))}${p.coordenada ? ` · ${esc(p.coordenada)}` : ""}</span></li>`).join("")
      : `<li class="vacio">${hist.lista.length ? "Ningún presupuesto coincide con el filtro" : "Todavía no hay presupuestos guardados por el visor"}</li>`;
  }

  async function abrirDelHistorial(archivo) {
    if (window.Bom && window.Bom.sucio() && !window.confirm("Hay cambios sin guardar en el formato BOM: se perderán. ¿Abrir otro presupuesto?")) return;
    hist.seleccionado = archivo;
    pintarHistorial();
    vpEstado("Abriendo el presupuesto guardado…", "cargando");
    let r;
    try { r = await api.abrir_presupuesto_guardado(archivo); } catch (e) { r = { ok: false, error: String(e) }; }
    if (!r.ok) { vpEstado(r.error, "error"); return; }
    mostrarResultado(r.resultado);
    vpEstado(`Presupuesto guardado: ${r.resultado.nombre}`, "ok");
  }

  // --- resultado: hojas del Excel, PDF y botones
  // The Excel is edited outside the program (Excel / LibreOffice): when the window gets the focus back, the budget is read again; if it changed (its
  // "version"), the sheets, the totals and the PDF shown are the ones of the edited file (the PDF is made again from it when its tab is opened).
  let refrescando = false;
  async function refrescarPresupuesto() {
    const actual = pres.actual;
    if (!actual || !actual.archivo || refrescando || $("vp-contenido").hidden) return;
    refrescando = true;
    try {
      const r = await api.abrir_presupuesto_guardado(actual.archivo);
      if (pres.actual !== actual || !r.ok || !r.resultado.version || r.resultado.version === actual.version) return;
      const hoja = pres.hoja;
      mostrarResultado({ ...actual, calculado: r.resultado.calculado, resumen: r.resultado.resumen, version: r.resultado.version });
      if (hoja && hoja !== "Presupuesto") mostrarHoja(hoja);
      aviso("El Excel cambió: se actualizó lo que se ve y el PDF saldrá con esos cambios", "ok");
    } catch (e) { /* the file may be busy: the next focus tries again */ } finally { refrescando = false; }
  }
  window.addEventListener("focus", refrescarPresupuesto);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refrescarPresupuesto(); });

  function mostrarResultado(resultado) {
    pres.actual = resultado;
    pres.html.clear();
    liberarPdf();
    $("vp-vacio").hidden = true;
    $("vp-contenido").hidden = false;
    const detalles = [resultado.calculado ? `TOTAL ${dinero(totalDe(resultado))}` : "Totales al abrir en Excel (falta LibreOffice)",
                      resultado.tecnologia ? String(resultado.tecnologia).toUpperCase() : null, resultado.tipo_cable,
                      resultado.metraje_final_m != null ? `${metros(resultado.metraje_final_m, 0)} de cable` : null,
                      resultado.postes_marcados ? `${resultado.postes_marcados} poste(s) marcado(s) como existente(s)` : null]
      .filter(Boolean).map(esc).join(" · ");
    $("vp-titulo").innerHTML = `<b>${esc(resultado.nombre)}</b><span class="nota">${detalles}</span>`;
    const conPdf = !pres.config || pres.config.libreoffice;
    $("vp-pestana-pdf").disabled = !conPdf;
    $("vp-guardar-pdf").disabled = !conPdf;
    $("vp-avisos").innerHTML = htmlAvisos(resultado);
    mostrarHoja("Presupuesto");
  }

  function htmlAvisos(r) {
    const avisos = r.avisos || [], p = r.pendientes || {};
    const pendientes = [...(p.campos || []).map((c) => `Campo a validar: ${c}`),
                        ...(p.items || []).map((i) => `Partida manual (queda en ${i.quantity}): ${i.item}`),
                        ...(p.postes ? [`${p.postes} poste(s) existente(s) a validar en campo`] : [])];
    if (!avisos.length && !pendientes.length) return "";
    return `<details ${avisos.length ? "open" : ""}><summary>Avisos (${avisos.length}) y pendientes de validación (${pendientes.length})</summary>` +
      (avisos.length ? `<ul class="vp-lista-avisos">${avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : "") +
      (pendientes.length ? `<ul class="vp-lista-pendientes">${pendientes.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : "") +
      `</details>`;
  }

  async function mostrarHoja(hoja) {
    const actual = pres.actual;
    if (!actual) return;
    pres.hoja = hoja;
    document.querySelectorAll(".vp-pestana").forEach((b) => b.classList.toggle("activa", b.dataset.hoja === hoja));
    const caja = $("vp-hoja"), marco = $("vp-pdf");
    if (hoja === "PDF" || hoja === "BOM PDF") { caja.hidden = true; marco.hidden = false; await mostrarPdf(hoja === "BOM PDF"); return; }
    marco.hidden = true;
    caja.hidden = false;
    if (hoja === "BOM") {                                                      // the same budget in the new format (editable): visor_rutas/web/bom.js
      await window.Bom.mostrar({ api: () => api, aviso, caja, archivo: actual.archivo, version: actual.version,
                                 alCambiar: () => { pres.bomRev++; if (pres.pdfDe && pres.pdfDe.startsWith("bom|")) pres.pdfDe = null; } });
      aplicarZoom();
      return;
    }
    const clave = `${actual.archivo}|${hoja}`;
    if (!pres.html.has(clave)) {
      caja.innerHTML = `<p class="vacio"><span class="spinner"></span> Cargando la hoja…</p>`;
      let r;
      try {
        r = await api.hoja_excel(actual.archivo, hoja, actual.calculado);
      } catch (e) {
        r = { ok: false, error: String(e) };
      }
      if (pres.actual !== actual || pres.hoja !== hoja) return;
      if (!r.ok) { caja.innerHTML = `<p class="vacio error">${esc(r.error)}</p>`; return; }
      pres.html.set(clave, r.html);
    }
    caja.innerHTML = pres.html.get(clave);
    aplicarZoom();
  }
  function aplicarZoom() {
    const hoja = $("vp-hoja").querySelector(".hoja-excel, .bom");
    if (hoja) hoja.style.zoom = pres.zoom;
    $("vp-zoom-valor").textContent = `${Math.round(pres.zoom * 100)}%`;
  }

  function liberarPdf() {
    if (pres.pdfUrl) URL.revokeObjectURL(pres.pdfUrl);
    pres.pdfUrl = pres.pdfDe = null;
    $("vp-pdf").removeAttribute("src");
  }
  async function mostrarPdf(deBom = false) {
    const actual = pres.actual, marco = $("vp-pdf");
    const clave = deBom ? `bom|${actual.archivo}|${pres.bomRev}` : actual.archivo;
    if (pres.pdfDe === clave) return;
    if (deBom && window.Bom.sucio() && window.Bom.archivo() === actual.archivo) {         // the PDF is made from what is saved
      marco.srcdoc = `<p style="font-family:Segoe UI,sans-serif;padding:16px;color:#6b4a00">Hay cambios sin guardar en el formato BOM: guárdelos (pestaña «Formato BOM») y vuelva a abrir esta pestaña.</p>`;
      pres.pdfDe = null;
      return;
    }
    const nota = (texto, color = "#5b6270") =>
      `<p style="font-family:Segoe UI,sans-serif;padding:16px;color:${color}">${esc(texto)}</p>`;
    marco.srcdoc = nota("Generando el PDF con LibreOffice…");
    let r;
    try {
      r = await (deBom ? api.bom_pdf(actual.archivo) : api.pdf_presupuesto(actual.archivo));
    } catch (e) {
      r = { ok: false, error: String(e) };
    }
    if (pres.actual !== actual) return;
    if (!r.ok) { marco.srcdoc = nota(r.error, "#b00020"); return; }
    const bytes = Uint8Array.from(atob(r.base64), (c) => c.charCodeAt(0));
    liberarPdf();
    pres.pdfUrl = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
    pres.pdfDe = clave;
    marco.removeAttribute("srcdoc");
    marco.src = pres.pdfUrl;
  }

  async function guardarComo(archivo, tipo) {
    if (!archivo) return;
    aviso(tipo === "pdf" ? "Preparando el PDF…" : "Elija dónde guardar el Excel…", "cargando");
    let r;
    try {
      r = await api.guardar_como(archivo, tipo);
    } catch (e) {
      r = { ok: false, error: String(e) };
    }
    if (r.ok) aviso(`Guardado en ${r.ruta}`, "ok");
    else if (r.cancelado) aviso("Guardado cancelado");
    else aviso(r.error || "No se pudo guardar", "error");
  }
  async function abrirEnExcel(archivo) {
    const r = await api.abrir_excel(archivo);
    if (!r.ok) aviso(r.error, "error");
  }
  /** Key (relative to output/visor) of a budget of the history: «remoto:<id>» (server) or the path of this computer. */
  const claveDeArchivo = (a) => (String(a).startsWith("remoto:") ? String(a).slice(7) + ".xlsx" : String(a).split(/[\\/]/).pop());

  /** «Llevar a planificación»: the activity of this budget (client, ticket, contact, coordinate and total are read from its Excel). */
  async function llevarAPlanificacion(archivo) {
    aviso("Llevando el presupuesto a planificación…", "cargando");
    const r = await api.redes("plan_llevar", { archivos: [claveDeArchivo(archivo)], carpetas: [] }).catch((e) => ({ ok: false, error: String(e) }));
    if (!r.ok) { aviso(r.error || "No se pudo llevar a planificación", "error"); return; }
    const x = r.resultados[0];
    if (x.ok) aviso("Listo: la actividad está en Planificación (inactiva, falta asignarla a una cuadrilla)", "ok");
    else aviso(x.repetida ? "Ese presupuesto ya está en planificación" : x.error, "error");
  }

  async function abrirCarpeta(archivo) {
    const r = await api.abrir_carpeta(archivo || "");
    if (!r.ok) aviso(r.error, "error");
  }

  // --- presupuesto aproximado (pestaña "Presupuesto" del panel)
  let temporizadorEstim = null;
  function reiniciarEstimacion() {
    clearTimeout(temporizadorEstim);
    estim.token++;
    Object.assign(estim, { estado: "vacio", datos: null, error: null });
    renderEstimacion();
  }
  // After marking poles: wait for the clicks to stop, then one recalculation with all the marks.
  function programarEstimacion() {
    clearTimeout(temporizadorEstim);
    if (!datos || datos.ruta.aproximada) return;
    estim.token++;                                  // an estimate still on its way is dropped
    Object.assign(estim, { estado: "calculando", datos: null, error: null });
    renderEstimacion();
    temporizadorEstim = setTimeout(iniciarEstimacion, 900);
  }
  async function iniciarEstimacion() {
    clearTimeout(temporizadorEstim);
    const token = ++estim.token;
    if (!datos || !api) return;
    if (datos.ruta.aproximada) {
      Object.assign(estim, { estado: "error", datos: null,
                             error: "Sin ruta de Google no hay presupuesto aproximado: el presupuesto necesita la ruta por calle." });
      renderEstimacion();
      return;
    }
    Object.assign(estim, { estado: "calculando", datos: null, error: null });
    renderEstimacion();
    let r;
    try {
      const marcas = metrosMarcados();
      const [rutaEditada, postesExtra] = window.EditarRuta ? window.EditarRuta.paramsEstimacion() : [null, 0];
      const mufas = window.EditarFusion ? window.EditarFusion.mufasTocadas() : null;      // null: the computed count
      r = await api.estimar_presupuesto(datos.cliente.lat, datos.cliente.lon, datos.ruta.metraje_final_m,
                                        marcas.length ? marcas : null, rutaEditada, postesExtra, mufas);
    } catch (e) {
      r = { ok: false, error: "Error al comunicarse con Python: " + e };
    }
    if (token !== estim.token) return;              // a newer route was generated (or cleared) meanwhile
    if (r.ok) {
      Object.assign(estim, { estado: "listo", datos: r });
      if (!calculando) mensaje(r.resultado.calculado
        ? `Presupuesto aproximado: ${dinero(totalDe(r.resultado))} (pestaña Presupuesto)`
        : "Presupuesto aproximado listo (montos al abrir en Excel)", "ok");
    } else {
      Object.assign(estim, { estado: "error", error: r.error });
    }
    renderEstimacion();
  }

  function htmlSeccion(seccion) {
    const lineas = seccion.lineas.map((l) => `<tr><td>${esc(l.descripcion)}</td>
        <td class="num">${cantidad(l.cantidad)}${l.unidad ? ` <span class="nota">${esc(l.unidad)}</span>` : ""}</td>
        <td class="num">${dinero(l.total)}</td></tr>`).join("");
    return `<details class="pres-seccion"><summary><span>${esc(seccion.nombre)}
        <span class="nota">(${seccion.lineas.length} línea${seccion.lineas.length === 1 ? "" : "s"})</span></span>
        <b>${dinero(seccion.total)}</b></summary>
      <table class="pres-lineas"><thead><tr><th>Descripción</th><th>Cant.</th><th>Total</th></tr></thead>
        <tbody>${lineas || `<tr><td colspan="3" class="nota">Sin líneas con cantidad</td></tr>`}</tbody></table>
      ${seccion.por_formula ? `<div class="nota">${seccion.por_formula} cantidad(es) las calcula la plantilla: se ven al abrir en Excel.</div>` : ""}
      </details>`;
  }

  function renderEstimacion() {
    $("pestana-pres-spinner").hidden = estim.estado !== "calculando";
    const caja = $("presupuesto-aprox");
    if (estim.estado === "vacio") {
      caja.innerHTML = `<p class="vacio">Genere una ruta: el presupuesto aproximado se calcula solo, con valores por defecto
        (solo la coordenada).<br>Para un presupuesto con los datos del cliente use ☰ → <b>Generar presupuesto</b>.</p>`;
      return;
    }
    if (estim.estado === "calculando") {
      caja.innerHTML = `<p class="vacio cargando"><span class="spinner"></span> Calculando presupuesto aproximado…
        <span class="nota">(mapa del Excel y LibreOffice: 10–30 s; el mapa ya se puede usar)</span></p>`;
      return;
    }
    if (estim.estado === "error") {
      caja.innerHTML = tarjeta("Presupuesto aproximado", `<span class="etiqueta-aprox">Aproximado – no enviado</span>
        <div class="nota error">${esc(estim.error)}</div>
        <div class="acciones-pres"><button type="button" class="btn btn-chico" data-pres="ajustar">Ajustar datos</button></div>`);
      return;
    }
    const { supuestos: s, resultado: r } = estim.datos;
    const totales = filas((r.resumen.totales || []).map((t) =>
      [t.etiqueta, t.clave === "total" ? `<b>${dinero(t.valor)}</b>` : dinero(t.valor)]));
    caja.innerHTML = tarjeta("Presupuesto aproximado",
      `<span class="etiqueta-aprox">Aproximado – no enviado</span>
       <div class="pres-total">${r.calculado ? dinero(totalDe(r)) : "Montos: al abrir en Excel"}</div>` +
      filas([["Servicio", esc(s.service_type)], ["Velocidad", esc(s.bandwidth)],
             ["Tecnología", esc(String(s.technology || "").toUpperCase())], ["Cable", esc(s.cable)],
             ["Metraje final", `${metros(s.metraje_final_m, 0)} <span class="nota">(${s.metraje_final_m <= s.umbral_m ? "≤" : ">"} ${metros(s.umbral_m, 0)})</span>`],
             ["Postes marcados", s.postes_marcados ? `${s.postes_marcados} <span class="nota">(cobrados como existentes)</span>` : null]]) +
      (r.calculado ? "" : `<div class="nota aviso-pres">LibreOffice no está disponible: se muestran las cantidades;
         los montos requieren LibreOffice (o abrir el Excel).</div>`) +
      `<div class="pres-secciones">${r.resumen.secciones.map(htmlSeccion).join("")}</div>` +
      (r.calculado ? `<div class="pres-totales">${totales}</div>` : "") +
      `<div class="acciones-pres">
         <button type="button" class="btn btn-chico" data-pres="descargar">Descargar Excel</button>
         <button type="button" class="btn btn-chico" data-pres="detalle">Ver detalle</button>
         <button type="button" class="btn btn-chico" data-pres="ajustar">Ajustar datos</button>
       </div>` +
      (r.avisos.length ? `<details class="pres-avisos"><summary>Avisos (${r.avisos.length})</summary><ul>${
        r.avisos.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></details>` : ""), "presupuesto");
  }

  async function accionEstimacion(e) {
    const boton = e.target.closest("[data-pres]");
    if (!boton) return;
    const accion = boton.dataset.pres, d = estim.datos;
    if (accion === "descargar" && d) {
      guardarComo(d.resultado.archivo, "xlsx");
    } else if (accion === "detalle" && d) {
      mostrarVista("presupuesto");
      mostrarPestanaVp("nuevo");
      await cargarConfigPresupuesto();
      llenarFormulario({ ...d.campos, ticket_id: "" });
      mostrarResultado(d.resultado);
      vpEstado("Presupuesto aproximado (no enviado). Ajuste los datos y genere uno completo si lo necesita.");
    } else if (accion === "ajustar") {
      mostrarVista("presupuesto");
      mostrarPestanaVp("nuevo");
      await cargarConfigPresupuesto();
      const base = d ? d.campos : { coordenada: datos ? coordTexto(datos.cliente.lat, datos.cliente.lon) : "" };
      llenarFormulario({ ...base, ticket_id: "" });
      vpEstado("Datos de la estimación cargados: cámbielos y presione Generar presupuesto.");
      $("f-client_name").focus();
      $("f-client_name").select();
    }
  }

  // --- configuración: modo local / remoto, servidor y clave (Python: config_visor.py)
  const fechaCorta = (iso) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? `${m[3]}/${m[2]}/${m[1]}` : String(iso || "");
  };
  const modoElegido = () => (document.querySelector('input[name="config-modo"]:checked') || {}).value || "remoto";

  function configEstado(texto, tipo = "") {
    const caja = $("config-estado");
    caja.className = "vp-estado" + (tipo ? " " + tipo : "");
    caja.innerHTML = (tipo === "cargando" ? `<span class="spinner"></span> ` : "") + esc(texto);
  }
  function actualizarCamposConfig() {
    const remoto = modoElegido() === "remoto";
    $("config-url").disabled = $("config-clave").disabled = $("config-probar").disabled = !remoto;
  }
  async function abrirConfiguracion(primeraVez) {
    let c;
    try {
      c = await api.configuracion_visor();
    } catch (e) {
      mensaje("No se pudo leer la configuración: " + e, "error");
      return;
    }
    $("config-modos").hidden = !c.local_disponible;
    document.querySelectorAll('input[name="config-modo"]').forEach((r) => { r.checked = r.value === c.modo; });
    $("config-url").value = c.url || "";
    $("config-clave").value = "";
    $("config-clave").placeholder = c.clave_guardada ? "•••••••• guardada (escriba otra para cambiarla)" : "";
    $("config-archivo").textContent = c.archivo;
    actualizarCamposConfig();
    configEstado(primeraVez ? "Escriba la URL del servidor de presupuestos y su clave, pruebe la conexión y guarde." : "");
    $("modal-config").hidden = false;
    (c.modo === "remoto" && !c.url ? $("config-url") : $("config-guardar")).focus();
  }
  function cerrarConfiguracion() { $("modal-config").hidden = true; }

  async function probarConexion() {
    configEstado("Probando la conexión…", "cargando");
    let r;
    try {
      r = await api.probar_conexion($("config-url").value, $("config-clave").value);
    } catch (e) {
      r = { ok: false, error: String(e) };
    }
    if (r.ok) {
      configEstado(`Conexión correcta: ${r.servidor} · usuario ${r.persona} · API ${r.version_api}` +
                   (r.fecha_red ? ` · red Visio ${fechaCorta(r.fecha_red)}` : ""), "ok");
    } else {
      configEstado(r.error, "error");
    }
  }
  async function guardarConfiguracion() {
    configEstado("Guardando…", "cargando");
    let r;
    try {
      r = await api.guardar_configuracion(modoElegido(), $("config-url").value, $("config-clave").value);
    } catch (e) {
      r = { ok: false, error: String(e) };
    }
    if (!r.ok) { configEstado(r.error, "error"); return; }
    cerrarConfiguracion();
    if (!window.__sinRecargarAlGuardar) {                  // the network, the KMZ, the menu and the roles load when the viewer opens: with another server (or the first one) they load again
      mensaje("Configuración guardada: cargando el visor con el servidor…", "ok");
      setTimeout(() => window.location.reload(), 500);
      return;
    }
    pres.config = null;                 // the budget form options may come from another server now
    pres.cargaConfig = null;
    try { cfg = { ...cfg, ...(await api.configuracion()) }; } catch (e) { /* keep the current map */ }
    await actualizarEstadoModo();
    mensaje(r.modo === "remoto" ? `Modo remoto: ${r.url}` : "Modo local", "ok");
  }

  /** Status bar: mode, server and date of the Visio network. */
  async function actualizarEstadoModo() {
    const caja = $("estado-modo");
    let e;
    try {
      e = await api.estado();
    } catch (err) {
      return;
    }
    const fecha = e.fecha_red ? ` · red Visio ${fechaCorta(e.fecha_red)}` : "";
    if (e.modo === "local") caja.textContent = `Local${fecha}`;
    else if (e.sin_configurar) caja.textContent = "Remoto · sin configurar";
    else if (!e.ok) caja.textContent = `Remoto · ${e.servidor || "?"} · sin conexión`;
    else caja.textContent = `Remoto · ${e.servidor}${fecha}`;
    caja.className = "estado-modo " + (e.ok ? e.modo : "error");
    caja.title = (e.error ? e.error + " · " : "") + "Clic: configuración";
  }

  function conectarConfiguracion() {
    $("config-cerrar").addEventListener("click", cerrarConfiguracion);
    $("config-probar").addEventListener("click", probarConexion);
    $("config-guardar").addEventListener("click", guardarConfiguracion);
    document.querySelectorAll('input[name="config-modo"]').forEach((r) => r.addEventListener("change", actualizarCamposConfig));
    $("config-clave").addEventListener("keydown", (e) => { if (e.key === "Enter") guardarConfiguracion(); });
    $("estado-modo").addEventListener("click", () => abrirConfiguracion(false));
  }

  function conectarPresupuesto() {
    conectarConfiguracion();
    $("vp-volver").addEventListener("click", () => mostrarVista("mapa"));
    document.querySelectorAll(".vp-tab").forEach((b) => b.addEventListener("click", () => mostrarPestanaVp(b.dataset.vpTab)));
    $("vp-hist-filtro").addEventListener("input", pintarHistorial);
    $("vp-hist-estimaciones").addEventListener("change", pintarHistorial);
    $("vp-hist-recargar").addEventListener("click", cargarHistorial);
    $("vp-hist-pdf").addEventListener("click", () => { if (window.PdfExistentes) window.PdfExistentes.abrir({ api: () => api, aviso }); });
    $("vp-hist-lista").addEventListener("click", (e) => {
      const item = e.target.closest("[data-hist]");
      if (item) abrirDelHistorial(item.dataset.hist);
    });
    $("vp-form").addEventListener("submit", generarPresupuesto);
    $("f-technology").addEventListener("change", mostrarCampoNodo);
    $("vp-desde-mapa").addEventListener("click", () => usarCoordenadaMapa(true));
    document.querySelectorAll(".vp-pestana").forEach((b) =>
      b.addEventListener("click", () => { if (!b.disabled) mostrarHoja(b.dataset.hoja); }));
    $("vp-zoom-menos").addEventListener("click", () => { pres.zoom = Math.max(0.4, +(pres.zoom - 0.1).toFixed(2)); aplicarZoom(); });
    $("vp-zoom-mas").addEventListener("click", () => { pres.zoom = Math.min(2, +(pres.zoom + 0.1).toFixed(2)); aplicarZoom(); });
    document.querySelectorAll("[data-guardar]").forEach((b) =>
      b.addEventListener("click", () => pres.actual && guardarComo(pres.actual.archivo, b.dataset.guardar)));
    $("vp-abrir-excel").addEventListener("click", () => pres.actual && abrirEnExcel(pres.actual.archivo));
    $("vp-llevar-plan").addEventListener("click", () => pres.actual && llevarAPlanificacion(pres.actual.archivo));
    $("vp-abrir-carpeta").addEventListener("click", () => abrirCarpeta(pres.actual ? pres.actual.archivo : ""));
    $("presupuesto-aprox").addEventListener("click", accionEstimacion);
    renderEstimacion();
  }

  // Web version: the Excel is edited on the person's PC, where the server cannot see it. «Subir Excel editado» sends it back and replaces the one of the budget, so the sheets
  // shown and the PDF (made on the server) come out with the changes.
  function conectarSubirExcel() {
    if (!window.FiberWeb) return;
    const boton = $("vp-subir-excel"), entrada = $("vp-excel-archivo");
    boton.hidden = false;
    boton.addEventListener("click", () => { if (pres.actual) entrada.click(); });
    entrada.addEventListener("change", async () => {
      const archivo = entrada.files[0];
      entrada.value = "";
      if (!archivo || !pres.actual) return;
      const destino = pres.actual.archivo;
      aviso(`Subiendo ${archivo.name}…`, "cargando");
      const subida = await Redes.subirArchivo(archivo, (p) => aviso(`Subiendo ${archivo.name}… ${p} %`, "cargando"));
      if (!subida.ok) { aviso(subida.error, "error"); return; }
      let r;
      try { r = await api.subir_excel_editado(destino, subida.id); } catch (e) { r = { ok: false, error: String(e) }; }
      if (!r.ok) { aviso(r.error, "error"); return; }
      await refrescarPresupuesto();                                  // the server has a new version: the sheets, the totals and the PDF are redrawn
      aviso("Excel actualizado: las hojas y el PDF salen con sus cambios", "ok");
    });
  }

  // ------------------------------------------------------------------ eventos de la interfaz
  function conectarEventos() {
    $("generar").addEventListener("click", generar);
    $("limpiar").addEventListener("click", limpiar);
    $("medir").addEventListener("click", () => (med.activo ? terminarMedicion() : iniciarMedicion(null)));
    $("nueva-medida").addEventListener("click", nuevaMedida);
    $("borrar-medidas").addEventListener("click", borrarMedidas);
    $("captura").addEventListener("click", () => modoCaptura(true));
    conectarPresupuesto();
    $("copiar-resumen").addEventListener("click", () => copiar(resumenTexto(), "Resumen copiado al portapapeles"));
    $("copiar-fusion").addEventListener("click", () => copiar(fusionTexto(), "Ruta de fusión copiada al portapapeles"));
    document.querySelectorAll(".pestana").forEach((b) => b.addEventListener("click", () => mostrarPestana(b.dataset.pestana)));
    $("fusion").addEventListener("change", (e) => {
      if (e.target.id === "ver-piloto") { mostrarPiloto = e.target.checked; renderFusion(); }
    });
    $("fusion").addEventListener("click", (e) => {
      const centrar = e.target.closest("[data-centrar]");
      if (centrar && !centrar.disabled) centrarParada(centrar.dataset.centrar);
      const ver = e.target.closest("[data-diagrama]");
      if (ver) abrirDiagrama(ver.dataset.diagrama);
      const spl = e.target.closest("[data-splitter]");
      if (spl && window.SplitterPuertos) {
        const [orden, i] = spl.dataset.splitter.split(":").map(Number);
        const parada = ((datos && datos.ruta_fusion) || []).find((x) => x.orden === orden);
        const s = parada && (parada.splitters_diagrama || [])[i];
        if (s) window.SplitterPuertos.abrir(s, (r) => { window.SplitterPuertos.aplicar(s, r); renderFusion(); mensaje("Splitter guardado", "ok"); });
      }
    });
    conectarDiagrama();
    conectarBuscador();
    $("cerrar-panel").addEventListener("click", () => { $("panel").hidden = true; $("abrir-panel").hidden = false; actualizarOcupado(); });
    $("abrir-panel").addEventListener("click", () => { $("panel").hidden = false; $("abrir-panel").hidden = true; actualizarOcupado(); });
    window.addEventListener("resize", actualizarOcupado);
    actualizarOcupado();

    const coord = $("coord");
    coord.addEventListener("keydown", (e) => {
      const lista = $("historial");
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (lista.hidden) { marcadoHist = -1; mostrarHistorial(); }
        if (!historial.length) return;
        marcadoHist = (marcadoHist + (e.key === "ArrowDown" ? 1 : -1) + historial.length) % historial.length;
        mostrarHistorial();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (!lista.hidden && marcadoHist >= 0) elegirHistorial(marcadoHist);
        else generar();
      } else if (e.key === "Escape") {
        ocultarHistorial();
      }
    });
    $("hist-btn").addEventListener("click", (e) => {
      e.stopPropagation();
      if ($("historial").hidden) mostrarHistorial(); else ocultarHistorial();
    });
    $("historial").addEventListener("mousedown", (e) => {
      const li = e.target.closest("li[data-i]");
      if (li) { e.preventDefault(); elegirHistorial(Number(li.dataset.i)); }
    });

    $("menu").addEventListener("click", (e) => {
      const li = e.target.closest("li[data-accion]");
      if (li) accionMenu(li.dataset.accion);
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest("#menu")) ocultarMenu();
      if (!e.target.closest("#campo")) ocultarHistorial();
      const copiarBtn = e.target.closest("[data-copiar]");
      if (copiarBtn) copiar(copiarBtn.dataset.copiar, `Coordenada copiada: ${copiarBtn.dataset.copiar}`);
      const copiarMedida = e.target.closest("[data-copiar-medida]");
      if (copiarMedida) {
        const m = medidas.find((x) => x.id === Number(copiarMedida.dataset.copiarMedida));
        if (m) copiar(`${m.nombre}: ${metros(m.total)}`, `${m.nombre} copiada`);
      }
      const quitar = e.target.closest("[data-quitar-medida]");
      if (quitar) quitarMedida(Number(quitar.dataset.quitarMedida));
      if (e.target.closest("[data-desmarcar-postes]")) desmarcarPostes();
      if (e.target.closest("a[href]:not([download]):not([data-navegar])")) e.preventDefault();     // never navigate away from the viewer (a link with «download» only saves a file, and one with «data-navegar» is a page of the app, like «Mi cuenta»: the web version uses both)
    }, true);   // capture: Leaflet stops click propagation inside popups and controls
    // Our own right-click menu replaces the browser's (except in text fields, to paste).
    document.addEventListener("contextmenu", (e) => {
      if (!e.target.closest("input, textarea")) e.preventDefault();
    });
    document.addEventListener("keydown", (e) => {
      if (!$("modal-config").hidden) {
        if (e.key === "Escape") { e.preventDefault(); cerrarConfiguracion(); }
        return;                                            // typing the URL / key never reaches the map
      }
      if (!$("modal-diagrama").hidden) {
        if (e.key === "Escape") cerrarDiagrama();
        else if (e.key === "+" || e.key === "=") visorModal.zoom(1.4);
        else if (e.key === "-") visorModal.zoom(1 / 1.4);
        return;                                            // the map does not react behind the viewer
      }
      if (e.key === "Escape") ocultarMenu();
      if (!med.activo || document.querySelector(".vista:not([hidden])")) return;   // a view covers the map
      const enCampo = e.target.closest && e.target.closest("input, textarea");
      if (e.key === "Escape") { e.preventDefault(); cancelarMedicion(); }
      else if (e.key === "Enter" && !enCampo) { e.preventDefault(); terminarMedicion(); }
      else if ((e.key === "n" || e.key === "N") && !enCampo) { e.preventDefault(); nuevaMedida(); }
      else if ((e.key === "Backspace" || e.key === "Delete") && !enCampo) { e.preventDefault(); quitarUltimoPunto(); }
    });
  }

  // ------------------------------------------------------------------ ventana aparte
  async function arrancarVentanaAparte() {
    if (VENTANA.tipo === "diagrama") {
      if (VENTANA.archivos.length) {                                // the diagram files came with the window: shown as they are, with no search by name
        const indice = Math.min(VENTANA.indice, VENTANA.archivos.length - 1);
        mostrarDiagrama(VENTANA.nombre, `<p>${esc(VENTANA.nombre)}</p>`, VENTANA.archivos, indice, VENTANA.nombre, VENTANA.nodo_id);
        diagramaActual.indice = indice;
        abrirPantallaCompleta();
        return;
      }
      const ok = await mostrarDiagramaDeMufa({ nombre: VENTANA.nombre, nodo_id: VENTANA.nodo_id }, { indice: VENTANA.indice });
      if (!ok) $("mensaje").classList.remove("oculto");            // the reason stays on screen: the window has nothing else to show
      return;
    }
    if (VENTANA.tipo === "esquema") {
      if (!window.Redes || !window.Esquema || !VENTANA.id) { mensaje("El esquema de zona no está disponible en esta ventana", "error"); return; }
      window.Redes.cuandoListo(() => {
        if (!window.Redes.disponible) { mensaje("El módulo de redes no está disponible: no se puede abrir el esquema", "error"); return; }
        window.Esquema.abrir(VENTANA.id);
      });
      return;
    }
    if (!window.Redes || !window.EditorMufa || !VENTANA.id) { mensaje("El editor de mufas no está disponible en esta ventana", "error"); return; }
    window.Redes.cuandoListo(() => {
      if (!window.Redes.disponible) { mensaje("El módulo de redes no está disponible: no se puede abrir la mufa", "error"); return; }
      window.EditorMufa.abrir(VENTANA.id, VENTANA.nombre);
    });
  }

  // ------------------------------------------------------------------ arranque
  async function iniciar() {
    if (iniciado || !window.pywebview || !window.pywebview.api) return;
    iniciado = true;
    api = window.pywebview.api;
    conectarSubirExcel();
    if (window.Tema) window.Tema.iniciar(api);              // dark or light, as chosen in Configuración (tema.js)
    if (window.EditarRuta) {
      window.EditarRuta.iniciar({
        get mapa() { return mapa; }, api: () => api, datos: () => datos, ICONOS, mensaje, imantar, ocupado: () => med.activo,
        aplicar: aplicarRutaEditada, repintar: renderPanel, generarDeNuevo: generar,
        guardarEnMisLugares: (pts) => (window.MisLugares ? window.MisLugares.nuevo("ruta", null, { latlngs: pts.map((p) => L.latLng(p[0], p[1])), nombre: "Ruta editada" }) : null),
      });
    }
    if (window.EditarFusion) {
      window.EditarFusion.iniciar({
        datos: () => datos, api: () => api, mensaje, repintar: renderFusion,
        // the name of the client of the budget form, when the form is for the client of the route on the map: the strip of the workbook is filled with it
        cliente: () => { const n = ($("f-client_name") || {}).value || ""; return datos && n.trim() && marcasParaCliente(($("f-coordenada") || {}).value) ? n.trim() : ""; },
        alCambiar: () => { capas.caminoFibra.clearLayers(); if (datos) dibujarCaminoFibra(datos); if (datos && !datos.ruta.aproximada) programarEstimacion(); },
      });
    }
    MedicionTotal.iniciar({
      api: () => api, medidas: () => medidas, dinero, metros, cambio: medidaCambio, totalDe,
      descargar: (archivo) => guardarComo(archivo, "xlsx"),
      detalle: async (resultado) => {
        mostrarVista("presupuesto");
        mostrarPestanaVp("nuevo");
        await cargarConfigPresupuesto();
        mostrarResultado(resultado);
        vpEstado("Total de una medida (aproximado, no enviado).");
      },
    });
    try {
      cfg = await api.configuracion();
      crearMapa();
      if (window.Postes) {                  // poles shown or hidden (the button of the toolbar): read before anything is drawn
        window.Postes.alCambiar(aplicarPostes);
        await window.Postes.iniciar(api);
      }
      conectarEventos();
      renderPanel();
      if (window.Menu) {               // side menu (menu.js) and the network module's user (redes/comun.js)
        window.Menu.iniciar({ api, mostrarVista, mensaje }).catch((e) => console.error("Menu", e));
        if (window.Paleta) window.Paleta.iniciar();          // Ctrl+K: views, tools and actions by name (paleta.js)
        if (window.Redes) {
          window.Redes.cfg = cfg;      // base map (tiles) for the module's small maps
          window.Redes.iniciar(api).catch((e) => console.error("Redes", e));
        }
      }
      if (window.Tickets && !VENTANA) window.Tickets.iniciar({ api: () => api, rellenar: (s) => rellenarPresupuestoDeTicket(s), masivas: (d) => { mostrarVista("mapa"); if (window.Masivas) window.Masivas.abrirConPuntos(d); } });     // the Kayako tickets that wait for a budget
      if (VENTANA) {                   // a window of its own: only the diagram or the editor, no KMZ network, no saved layer state
        await arrancarVentanaAparte();
        return;
      }
      if (window.Lugares) {            // KMZ network panel (lugares.js); never blocks the map
        window.Lugares.iniciar({
          mapa, api, esc, copiar, coordTexto, mensaje,
          midiendo: () => med.activo, agregarPunto: (ll) => agregarPunto(imantar(ll)),
        }).catch((e) => console.error("Lugares", e));
        if (window.IconosVisor) window.IconosVisor.iniciar({ aviso: mensaje });      // icons of the poles, mufas, nodes… changed for everyone
        if (window.CapasVisor) {       // "Mapa base" and "Capas del visor": sections of the same tree
          window.CapasVisor.iniciar({ mapa, capas, base: baseMapa, redes: CAPAS_RED, cargarRed, quitarRed, hayRuta: () => !!datos });
        }
        if (window.CampoVisor) {       // field survey in real time, for who reviews (mapa/campo_visor.js)
          window.CampoVisor.iniciar({ mapa, api, mensaje, mostrarVista });
        }
        if (window.MisLugares) {       // "Mis lugares": folders and places of the user (lugares/mis_lugares.js)
          window.MisLugares.iniciar({ mapa, api, mensaje, copiar, rehacerPresupuesto: rehacerPresupuestoDeRuta, midiendo: () => med.activo, agregarPunto: (ll) => agregarPunto(imantar(ll)) })
            .catch((e) => console.error("MisLugares", e));
        }
        if (window.BarraHerramientas) {   // toolbar above the map (mapa/barra_herramientas.js)
          window.BarraHerramientas.iniciar({ mensaje, accion: (id) => {
            if (id === "medir") $("medir").click();
            else if (id === "importar") { if (window.ImportarKmz) window.ImportarKmz.abrir(); }
            else if (id === "masivas") { if (window.Masivas) window.Masivas.abrir(); }
            else if (id === "postes") { window.Postes.alternar(); mensaje(window.Postes.ocultos ? "Postes ocultos: vuelva a pulsar el botón para mostrarlos" : "Postes visibles", "ok"); }
            else if (window.MisLugares) window.MisLugares.nuevo(id);
          } });
        }
      }
      mensaje("Busque una coordenada arriba y presione Generar ruta en su pincho");
      actualizarEstadoModo();
      if (cfg.sin_configurar) abrirConfiguracion(true);   // remote mode, first time: URL and key
    } catch (e) {
      console.error(e);
      mensaje("No se pudo iniciar el mapa: " + e, "error");
    }
  }

  // ------------------------------------------------------------------ modo captura
  // «Captura»: se esconde todo menos el mapa (menús, paneles, barras, controles, leyendas, ventanas) para tomar la imagen de la ruta; Esc vuelve.
  let avisoCaptura = null;
  function modoCaptura(activar) {
    if (activar && document.body.classList.contains("modo-captura")) return;
    if (activar) {
      if (med.activo) cancelarMedicion();
      ocultarMenu();
      mapa.closePopup();
    }
    document.body.classList.toggle("modo-captura", !!activar);
    mapa.invalidateSize({ pan: false });                       // the map takes the whole window
    clearTimeout(avisoCaptura);
    const nota = $("aviso-captura");
    nota.hidden = !activar;
    if (activar) avisoCaptura = setTimeout(() => { nota.hidden = true; }, 2500);       // gone before the picture
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.body.classList.contains("modo-captura")) { e.preventDefault(); e.stopPropagation(); modoCaptura(false); }
  }, true);

  // Read-only handle for automated checks (pywebview evaluate_js) and troubleshooting.
  window.visor = {
    get mapa() { return mapa; }, get datos() { return datos; }, get medidas() { return medidas.length; },
    get estimacion() { return estim.estado; }, mostrarVista: (nombre) => mostrarVista(nombre),
    get midiendo() { return med.activo; }, abrirDiagramaPorNombre: (nombre, lat, lon, descripcion) => abrirDiagramaPorNombre(nombre, lat, lon, descripcion),
    rellenarPresupuestoDeTicket: (s) => rellenarPresupuestoDeTicket(s),
    iconosVisor: { catalogo: CATALOGO_ICONOS, personalizados: () => ({ ...personalizados }), aplicar: (m) => aplicarIconosVisor(m),
                   html: (id) => (personalizados[id] ? window.Iconos.svg({ ...personalizados[id], escala: 1, opacidad: 1 }, 26) : ICONOS[id].options.html) },
    buscarMufasVisioCerca: async (lat, lon, radio) => { try { return await api.buscar_mufa_cerca(lat, lon, radio); } catch (e) { return { ok: false, error: String(e) }; } },
    buscarMufasVisio: async (texto) => { try { return await api.buscar_mufa(String(texto || "").trim()); } catch (e) { return { ok: false, error: String(e) }; } },
    verVisioAlLado: (quien) => verVisioAlLado(quien), abrirVentana: (tipo, parametros) => abrirVentana(tipo, parametros),
    cerrarVentana: () => cerrarVentana(), get aparte() { return VENTANA ? VENTANA.tipo : null; }, marcarBuscada: (lat, lon, nombre, tipo) => marcarBuscada(lat, lon, nombre, tipo),
    mensaje: (texto, tipo) => mensaje(texto, tipo), modoCaptura: (activar) => modoCaptura(activar), get _capas() { return capas; },
    abrirDiagrama: (orden) => abrirDiagrama(orden), mostrarPestana: (nombre) => mostrarPestana(nombre),
  };

  window.addEventListener("pywebviewready", iniciar);
  iniciar();
  setTimeout(() => {
    if (!iniciado) mensaje("No se pudo conectar con Python (pywebview). Cierre y vuelva a abrir el visor.", "error");
  }, 10000);
})();
