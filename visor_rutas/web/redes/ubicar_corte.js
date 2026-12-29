/* Vista «Ubicar corte» (antes «Problemas»): con la coordenada o el código del cliente y el metraje de la traza OTDR, el posible corte sobre la fibra del cliente
 * (servidor: visor_rutas/redes/ubicar_corte.py) y la captura como la que se manda a las cuadrillas.
 *
 * Pestañas: «Ubicar corte» (aquí) y «Registros anteriores» (redes/problemas.js, solo para ver).
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => Redes.esc(v);
  const PUNTAS = {
    cliente: "Desde el cliente (hacia el nodo)",
    splitter_cliente: "Desde el splitter del cliente, hacia el cliente",
    splitter_nodo: "Desde el splitter del cliente, hacia la alimentación",
    nodo: "Desde el nodo (hacia el cliente)",
  };
  // the second trace looks at the same stretch from its other end
  const OPUESTAS = { cliente: ["splitter_cliente", "nodo"], splitter_cliente: ["cliente"], splitter_nodo: ["nodo"], nodo: ["cliente", "splitter_nodo"] };
  const st = { conectado: false, pestana: "corte", ultimo: null, resultado: null };
  const estado = (t, tipo) => Redes.estadoEn($("uc-estado"), t, tipo);
  const m = (n) => String(Math.round(Number(n) * 10) / 10).replace(".", ",");

  function opciones(select, claves, valor) {
    select.innerHTML = claves.map((k) => `<option value="${k}">${esc(PUNTAS[k])}</option>`).join("");
    if (valor && claves.includes(valor)) select.value = valor;
  }

  function pintarSegunda() {
    opciones($("uc-desde2"), OPUESTAS[$("uc-desde1").value] || [], $("uc-desde2").value);
  }

  // ------------------------------------------------------------------ pestañas
  function mostrarPestana(nombre) {
    st.pestana = nombre;
    document.querySelectorAll("#vista-problemas [data-uc-pestana]").forEach((b) => b.classList.toggle("activa", b.dataset.ucPestana === nombre));
    document.querySelectorAll("#vista-problemas [data-uc-panel]").forEach((p) => { p.hidden = p.dataset.ucPanel !== nombre; });
    if (nombre === "registros" && window.Problemas) window.Problemas.mostrarRegistros();
    if (nombre === "guardados") cargarGuardados();
    if (nombre === "caidas") cargarCaidas();
    if (nombre === "vivo") pintarVivoPanel();
    if (nombre === "corte") $("uc-cliente").focus();
  }

  // ------------------------------------------------------------------ cálculo
  function datosFormulario() {
    const trazas = [{ desde: $("uc-desde1").value, metros: $("uc-metros1").value.trim() }];
    if (!$("uc-traza2").hidden) trazas.push({ desde: $("uc-desde2").value, metros: $("uc-metros2").value.trim() });
    return { coordenada: $("uc-cliente").value.trim(), trazas };
  }

  async function ubicar(datos) {
    st.ultimo = datos;
    $("uc-opciones").hidden = true;
    $("uc-resultado").hidden = true;
    estado("Ubicando el corte…", "cargando");
    $("uc-ubicar").disabled = true;
    const r = await Redes.llamar("ubicar_corte", datos);
    $("uc-ubicar").disabled = false;
    if (!r.ok) { estado(r.error, "error"); return r; }
    if (r.opciones) { pintarOpciones(r); return r; }
    estado("");
    $("uc-guardado-nota").hidden = true;
    pintarResultado(r);
    return r;
  }

  function pintarOpciones(r) {
    estado(`No se pudo decidir solo: ${r.cliente.codigo} sale de ${r.opciones.length} lugares del esquema igual de cercanos. Elija por cuál va la fibra medida`);
    $("uc-opciones").innerHTML = r.opciones.map((o) => `<button type="button" class="btn uc-opcion" data-uc-ubicacion="${o.id}">${esc(o.texto)}</button>`).join("");
    $("uc-opciones").hidden = false;
  }

  function nombreArchivo(r) {
    const d = new Date();
    const fecha = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, "0")}${String(d.getDate()).padStart(2, "0")}`;
    return `corte_${r.cliente.codigo}_${fecha}.png`;
  }

  function pintarResultado(r) {
    st.resultado = r;
    const figura = $("uc-imagen").closest("figure");
    figura.hidden = !r.imagen;
    $("uc-imagen").src = r.imagen || "";
    $("uc-descargar").hidden = $("uc-copiar-imagen").hidden = !r.imagen;
    $("uc-descargar").href = r.imagen || "#";
    $("uc-descargar").setAttribute("download", nombreArchivo(r));
    $("uc-coordenada").textContent = r.corte.texto;
    $("uc-eleccion").textContent = (r.cliente && r.cliente.eleccion) || "";
    $("uc-eleccion").hidden = !$("uc-eleccion").textContent;
    $("uc-avisos").innerHTML = (r.avisos || []).map((a) => `<li>${esc(a)}</li>`).join("");
    $("uc-avisos").hidden = !(r.avisos || []).length;

    const cables = r.tramos.filter((t) => t.tipo === "cable");
    const hiloCliente = cables[0] ? `${cables[0].cable.nombre} H${cables[0].hilo}` : "—";
    const spl = (r.splitters || [])[0];
    const alim = r.splitter_indice != null && r.tramos[r.splitter_indice] && r.tramos[r.splitter_indice].cable
      ? `${r.tramos[r.splitter_indice].cable.nombre} H${r.tramos[r.splitter_indice].hilo}` : null;
    const filas = [
      ["Cliente", `${r.cliente.codigo}${r.cliente.nombre ? " " + r.cliente.nombre : ""}${r.cliente.lugar ? " · " + r.cliente.lugar : ""}`],
      ["Hilo del cliente", hiloCliente],
      ["Splitter", spl ? `${spl.nombre} salida ${spl.salida} en ${spl.mufa}` : "sin splitter en el camino"],
    ];
    if (alim) filas.push(["Alimentación", alim]);
    r.puntos.forEach((p) => {
      filas.push([`Traza ${p.traza}`, `${m(p.metros)} m ${PUNTAS[p.desde].charAt(0).toLowerCase() + PUNTAS[p.desde].slice(1)}: cae en ${p.cable}${p.hilo ? " H" + p.hilo : ""}, `
        + `a ${m(p.a_m)} m de ${p.desde_mufa}`]);
    });
    if (r.suma_vs_recorrido) filas.push(["Dos trazas", `suman ${m(r.suma_vs_recorrido.suma_m)} m; el tramo entre sus puntas mide ${m(r.suma_vs_recorrido.recorrido_m)} m`]);
    if (r.poste_cercano) filas.push(["Poste más cercano", `${r.poste_cercano.nombre}, a ${m(r.poste_cercano.distancia_m)} m (el punto no se mueve al poste)`]);
    const rf = r.ruta_fusion, NOTA = {
      splitter: "Del H1 del cliente, siguiendo la fusión hasta el splitter al que está conectado.",
      nodo: "El cliente está en punta con la mufa y no hay splitter en su camino: la fusión sigue hasta el nodo.",
      sin_continuidad: "La fusión no llega a un splitter ni a un nodo con lo que hay en los diagramas.",
    };
    const fusion = rf && rf.lineas && rf.lineas.length
      ? `<div class="uc-fusion"><b>Ruta de fusión</b><p class="nota">${esc(NOTA[rf.fin] || "")}</p><ol>${rf.lineas.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>`
        + `${(rf.avisos || []).map((a) => `<div class="uc-fusion-aviso">${esc(a)}</div>`).join("")}</div>`
      : `<p class="nota">No se pudo armar la ruta de fusión de este cliente.</p>`;
    $("uc-detalle").innerHTML = `<dl>${filas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` + fusion;
    $("uc-resultado").hidden = false;
  }

  async function copiarTexto() {
    try {
      await navigator.clipboard.writeText($("uc-coordenada").textContent);
      if (window.visor) window.visor.mensaje("Coordenada copiada", "ok");
    } catch (e) {
      if (window.visor) window.visor.mensaje("No se pudo copiar: selecciónela y cópiela a mano", "error");
    }
  }

  async function copiarImagen() {
    try {
      const blob = await (await fetch(st.resultado.imagen)).blob();
      await navigator.clipboard.write([new ClipboardItem({ [blob.type]: blob })]);
      if (window.visor) window.visor.mensaje("Imagen copiada: péguela en el chat de la cuadrilla", "ok");
    } catch (e) {
      if (window.visor) window.visor.mensaje("Este navegador no deja copiar la imagen: use «Descargar PNG»", "error");
    }
  }

  // ------------------------------------------------------------------ cortes guardados
  // Cada corte que se ubica queda guardado (servidor: redes.cortes); aquí se buscan y se vuelven a abrir tal como salieron.
  let buscarTimer = null;
  const fecha = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" }); };
  const textoTraza = (t) => `${m(t.metros)} m ${{ cliente: "desde el cliente", splitter_cliente: "desde el splitter hacia el cliente",
    splitter_nodo: "desde el splitter hacia la alimentación", nodo: "desde el nodo" }[t.desde] || ""}`;

  async function cargarGuardados() {
    const texto = $("uc-guardados-buscar").value.trim();
    Redes.estadoEn($("uc-guardados-estado"), "Buscando…", "cargando");
    const r = await Redes.llamar("cortes_guardados", texto ? { texto } : {});
    if (!r.ok) { Redes.estadoEn($("uc-guardados-estado"), r.error, "error"); return; }
    Redes.estadoEn($("uc-guardados-estado"), r.cortes.length ? `${r.cortes.length} corte(s)` : "No hay cortes guardados" + (texto ? " con esa búsqueda" : ""));
    $("uc-guardados-filas").innerHTML = r.cortes.map((c) => `<tr data-uc-guardado="${c.id}" tabindex="0" title="Abrir este corte otra vez">`
      + `<td>${esc(fecha(c.creado_en))}</td><td><b>${esc(c.codigo_cliente)}</b> ${esc(c.nombre_cliente || "")}</td>`
      + `<td>${(c.trazas || []).map((t) => esc(textoTraza(t))).join("<br>")}</td><td class="uc-num">${esc(c.coordenada)}</td>`
      + `<td>${esc(c.proyecto || "")}</td><td>${esc(c.usuario || "")}</td></tr>`).join("");
  }

  async function abrirGuardado(id) {
    estado("Abriendo el corte guardado…", "cargando");
    mostrarPestana("corte");
    const r = await Redes.llamar("corte_guardado", { id });
    if (!r.ok) { estado(r.error, "error"); return; }
    estado("");
    $("uc-opciones").hidden = true;
    pintarResultado(r);
    const g = r.guardado || {};
    $("uc-guardado-nota").textContent = `Guardado el ${fecha(g.creado_en)}${g.usuario ? ` por ${g.usuario}` : ""}: es el resultado de ese momento.`;
    $("uc-guardado-nota").hidden = false;
  }

  // ------------------------------------------------------------------ caídas masivas
  // The NOC's list of down clients -> where they converge (caidas.py): the mufa and splitter for the crew, one per group when they do not converge.
  const estadoCaidas = (t, tipo) => Redes.estadoEn($("uc-caidas-estado"), t, tipo);
  const TIPO_SOSPECHA = { splitter: "Splitter", fibra: "Fibra", cable: "Cable", lugar: "Lugar del cliente" };

  async function triangular() {
    const lista = $("uc-caidas-lista").value;
    if (!lista.trim()) { estadoCaidas("Pegue la lista de clientes caídos", "error"); return null; }
    $("uc-triangular").disabled = true;
    estadoCaidas("Triangulando…", "cargando");
    const r = await Redes.llamar("triangular_caidas", { lista });
    $("uc-triangular").disabled = false;
    if (!r.ok) { estadoCaidas(r.error, "error"); return r; }
    estadoCaidas("");
    $("uc-caidas-nota").hidden = true;
    pintarCaidas(r);
    cargarCaidas();
    return r;
  }

  function pintarCaidas(r) {
    st.caida = r;
    $("uc-caidas-resumen").textContent = `${r.resumen} · ${r.sospechosos.length === 1 ? "convergen en un punto" : `${r.sospechosos.length} puntos sospechosos`}`;
    const porCodigo = Object.fromEntries((r.clientes || []).map((c) => [c.codigo, c]));
    $("uc-caidas-sospechosos").innerHTML = r.sospechosos.map((s, i) => `<div class="uc-sospechoso">`
      + `<div class="uc-sospechoso-cab"><b>${esc(s.mufa)}</b>${s.splitter ? ` · ${esc(s.splitter)}` : s.cable ? ` · ${esc(s.cable)}` : ""}`
      + ` <span class="uc-chip">${esc(TIPO_SOSPECHA[s.tipo] || s.tipo)}</span></div>`
      + `<div class="uc-coord"><span class="nota">Mandar la cuadrilla a</span><b>${esc(s.coordenada)}</b>`
      + ` <button type="button" class="btn btn-chico" data-uc-copiar-sospecha="${i}">Copiar</button></div>`
      + `<ul class="uc-sospechoso-clientes">${s.clientes.map((c) => { const x = porCodigo[c] || {};
        return `<li><b>${esc(c)}</b> ${esc(x.nombre || "")}${x.puerto ? ` · ${esc(x.puerto)}` : ""}${x.lugar ? ` · <span class="nota">${esc(x.lugar)}</span>` : ""}</li>`; }).join("")}</ul></div>`).join("")
      || `<p class="nota">No se pudo ubicar a ningún cliente de la lista en el esquema.</p>`;
    const fuera = r.no_ubicados || [];
    $("uc-caidas-fuera").innerHTML = fuera.length ? `<b>No ubicados (${fuera.length})</b><ul>${fuera.map((n) =>
      `<li><b>${esc(n.codigo || "")}</b> ${esc(n.nombre || "")}: ${esc(n.motivo)}</li>`).join("")}</ul>` : "";
    $("uc-caidas-fuera").hidden = !fuera.length;
    $("uc-caidas-mapa").disabled = !(r.clientes || []).length;
    $("uc-caidas-resultado").hidden = false;
  }

  async function cargarCaidas() {
    const r = await Redes.llamar("caidas_guardadas", {});
    if (!r.ok) return;
    $("uc-caidas-filas").innerHTML = r.caidas.map((c) => `<tr data-uc-caida="${c.id}" tabindex="0" title="Abrir esta caída otra vez">`
      + `<td>${esc(fecha(c.creado_en))}</td><td>${esc(c.resumen)}</td><td>${(c.sospechosos || []).map(esc).join("<br>")}</td><td>${esc(c.usuario || "")}</td></tr>`).join("");
  }

  async function abrirCaida(id) {
    estadoCaidas("Abriendo…", "cargando");
    const r = await Redes.llamar("caida_guardada", { id });
    if (!r.ok) { estadoCaidas(r.error, "error"); return; }
    estadoCaidas("");
    $("uc-caidas-lista").value = r.lista || "";
    pintarCaidas(r);
    const g = r.guardado || {};
    $("uc-caidas-nota").textContent = `Guardada el ${fecha(g.creado_en)}${g.usuario ? ` por ${g.usuario}` : ""}: es el resultado de ese momento.`;
    $("uc-caidas-nota").hidden = false;
  }

  function verCaidasEnMapa() {
    const r = st.caida, mapa = window.visor && window.visor.mapa;
    if (!r || !mapa) return;
    quitarDelMapa();
    if (window.visor.mostrarVista) window.visor.mostrarVista("mapa");
    if (!mapa.getPane("ucCorte")) mapa.createPane("ucCorte").style.zIndex = 580;
    const capa = L.layerGroup().addTo(mapa), limites = L.latLngBounds([]);
    (r.clientes || []).forEach((c) => {
      const ruta = c.ruta_mapa || { sin_servicio: [], con_servicio: [] };
      ruta.sin_servicio.forEach((p) => { lineaQueLate(capa, p, "uc-luz-sin", "#ff3b3b", `${c.codigo}: sin servicio hasta el punto sospechoso`); p.forEach((q) => limites.extend(q)); });
      if (c.casa) {
        L.marker(c.casa, { pane: "ucCorte", icon: L.divIcon({ className: "uc-pin-caido", html: "<i></i>", iconSize: [22, 22], iconAnchor: [11, 22] }) })
          .bindTooltip(`<b>${esc(c.codigo)}</b> ${esc(c.nombre || "")}${c.puerto ? `<br>${esc(c.puerto)}` : ""}`, { direction: "top", offset: [0, -20] }).addTo(capa);
        limites.extend(c.casa);
      }
    });
    r.sospechosos.forEach((s) => {
      const gm = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${s.lat},${s.lon}`)}`;
      L.marker([s.lat, s.lon], { pane: "ucCorte", icon: L.divIcon({ className: "uc-marca-sospecha", html: "<i></i>", iconSize: [34, 34] }) })
        .bindTooltip(esc(s.texto), { permanent: true, direction: "right", offset: [18, 0], className: "uc-etiqueta-sospecha" })
        .bindPopup(`<b>Punto sospechoso</b><br>${esc(s.texto)} · ${s.clientes.length} cliente(s)<br><span class="uc-pop-coord">${esc(s.coordenada)}</span><br>`
          + `<button type="button" class="btn btn-chico" data-uc-pop="copiar">Copiar coordenada</button> <a class="btn btn-chico" target="_blank" rel="noopener" href="${gm}">Google Maps</a>`)
        .on("popupopen", (e) => {
          const b = e.popup.getElement().querySelector('[data-uc-pop="copiar"]');
          if (b) b.onclick = () => navigator.clipboard.writeText(s.coordenada).then(() => window.visor.mensaje("Coordenada copiada", "ok"), () => {});
        }).addTo(capa);
      limites.extend([s.lat, s.lon]);
    });
    const Aviso = L.Control.extend({
      options: { position: "topright" },
      onAdd() {
        const d = L.DomUtil.create("div", "uc-mapa-aviso");
        d.innerHTML = `<b>Caída masiva</b> ${esc(r.resumen)} <span class="uc-ley-sin"></span> sin servicio `
          + `<button type="button" class="btn btn-chico uc-mapa-volver">Resultado</button> <button type="button" class="btn btn-chico uc-mapa-quitar" title="Quitar del mapa">✕</button>`;
        L.DomEvent.disableClickPropagation(d);
        d.querySelector(".uc-mapa-quitar").onclick = quitarDelMapa;
        d.querySelector(".uc-mapa-volver").onclick = () => { if (window.visor.mostrarVista) window.visor.mostrarVista("problemas"); };
        return d;
      },
    });
    enMapa = { capa, control: new Aviso().addTo(mapa) };
    if (limites.isValid()) setTimeout(() => { mapa.invalidateSize(); mapa.fitBounds(limites, { padding: [60, 60], maxZoom: 19 }); }, 0);
  }

  // ------------------------------------------------------------------ caídas en vivo (Zabbix, fase 1)
  // What Zabbix reports is drawn on the map by itself, with no tab open: red where 2+ converge (probable cut), orange alone (not confirmed).
  // Its own layer: «Ver en el mapa» of a cut or a list does not clear it, and it never moves the map.
  const VIVO_MS = 30000;
  const vivo = { capa: null, contador: null, datos: null, version: null, timer: null };
  const horaCorta = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : d.toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" }); };

  async function cargarVivo() {
    clearTimeout(vivo.timer);
    vivo.timer = setTimeout(cargarVivo, VIVO_MS);
    if (!window.Redes || !Redes.disponible) return null;
    const r = await Redes.llamar("caidas_en_vivo", {});
    if (!r || !r.ok) return r;
    const version = `${r.actualizado_en}|${r.error}|${r.ultima_consulta_ok}`;
    if (version === vivo.version) return r;
    vivo.version = version;
    vivo.datos = r;
    pintarVivoMapa(r);
    if (!$("uc-panel-vivo").hidden) pintarVivoPanel();
    return r;
  }

  // the levels of a live outage: confirmed by a Kayako cut ticket (magenta), probable cut (red: 2+ down together on one point), not confirmed (orange)
  const NIVELES = {
    confirmado: { color: "#ff2bd6", luz: "uc-luz-confirmado", pin: " uc-pin-confirmado", texto: "corte confirmado", chip: "Corte confirmado", caja: "uc-sospechoso-confirmado" },
    rojo: { color: "#ff3b3b", luz: "uc-luz-sin", pin: "", texto: "corte probable", chip: "Corte probable", caja: "" },
    naranja: { color: "#ff9f1a", luz: "uc-luz-naranja", pin: " uc-pin-naranja", texto: "caído, sin confirmar", chip: "Sin confirmar", caja: "uc-sospechoso-naranja" },
  };

  function textoTickets(tickets, separador) {
    return (tickets || []).length ? `${separador || " · "}Ticket ${tickets.map((t) => esc(t.ticket)).join(", ")}` : "";
  }

  function htmlTickets(tickets) {
    return (tickets || []).map((t) => `<div class="uc-ticket"><button type="button" class="btn-sec" data-uc-ticket="${esc(t.ticket)}">Abrir ticket</button>`
      + ` <b>${esc(t.ticket)}</b> ${esc(t.asunto || "")} <span class="nota">· ${esc(t.carpeta || "")} · ${esc(t.estado || "")} · por ${esc(t.por || "")}</span></div>`).join("");
  }

  function pintarVivoMapa(r) {
    const mapa = window.visor && window.visor.mapa;
    if (!mapa) return;
    if (vivo.capa) { vivo.capa.remove(); vivo.capa = null; }
    if (!mapa.getPane("ucVivo")) mapa.createPane("ucVivo").style.zIndex = 570;
    const capa = L.layerGroup().addTo(mapa);
    (r.clientes || []).forEach((c) => {
      const n = NIVELES[c.nivel] || NIVELES.naranja;
      ((c.ruta_mapa || {}).sin_servicio || []).forEach((p) => {
        const brillo = L.polyline(p, { pane: "ucVivo", color: n.color, weight: 12, opacity: 1, interactive: false, className: `uc-luz ${n.luz}` });
        brillo.addTo(capa);
        L.polyline(p, { pane: "ucVivo", color: n.color, weight: 4, opacity: 0.95 })
          .bindTooltip(`${esc(c.codigo)}: ${n.texto}${textoTickets(c.tickets)}`, { sticky: true }).addTo(capa);
      });
      if (c.casa) {
        L.marker(c.casa, { pane: "ucVivo", icon: L.divIcon({ className: `uc-pin-caido${n.pin}`, html: "<i></i>", iconSize: [22, 22], iconAnchor: [11, 22] }) })
          .bindTooltip(`<b>${esc(c.codigo)}</b> ${esc(c.nombre || "")}<br>Caído desde ${esc(horaCorta(c.desde))}${textoTickets(c.tickets, "<br>")}`,
            { direction: "top", offset: [0, -20] }).addTo(capa);
      }
    });
    (r.sospechosos || []).filter((s) => s.nivel === "rojo" || s.nivel === "confirmado").forEach((s) => {
      L.marker([s.lat, s.lon], { pane: "ucVivo", icon: L.divIcon({ className: "uc-marca-sospecha", html: "<i></i>", iconSize: [34, 34] }) })
        .bindTooltip(`${esc(s.texto)} · ${s.clientes.length} caídos`, { permanent: true, direction: "right", offset: [18, 0], className: "uc-etiqueta-sospecha" })
        .addTo(capa);
    });
    vivo.capa = capa;
    pintarContador(mapa, r);
    pintarGrises(mapa, r);
  }

  // Jan: the down clients that could not be placed in a zone schema, at their saved house («COORDENADA CLIENTES») as a grey pin: no route and no
  // suspect, only to see whether several are together. Less sure information, so it can be hidden; the choice is remembered in this browser.
  function verGrises() {
    try { return localStorage.getItem("uc.vivo.grises") !== "0"; } catch (e) { return !vivo.grisesSinGuardar; }
  }

  function pintarGrises(mapa, r) {
    if (vivo.capaGris) { vivo.capaGris.remove(); vivo.capaGris = null; }
    const grises = (r.no_ubicados || []).filter((n) => Array.isArray(n.casa));
    const capa = L.layerGroup();
    grises.forEach((n) => {
      L.marker(n.casa, { pane: "ucVivo", icon: L.divIcon({ className: "uc-pin-gris", html: "<i></i>", iconSize: [18, 18], iconAnchor: [9, 18] }) })
        .bindTooltip(`<b>${esc(n.codigo || "")}</b> ${esc(n.host || n.nombre || "")}<br>No ubicado: ${esc(n.motivo || "")}`
          + (n.desde ? `<br>Caído desde ${esc(horaCorta(n.desde))}` : ""), { direction: "top", offset: [0, -16] })
        .addTo(capa);
    });
    vivo.capaGris = capa;
    if (verGrises()) capa.addTo(mapa);
    if (!vivo.botonGrises) {
      const Boton = L.Control.extend({
        options: { position: "topright" },
        onAdd() {
          const b = L.DomUtil.create("button", "uc-vivo-grises");
          b.type = "button";
          L.DomEvent.disableClickPropagation(b);
          b.onclick = () => {
            const ver = !verGrises();
            try { localStorage.setItem("uc.vivo.grises", ver ? "1" : "0"); } catch (e) { /* private mode: only for this page */ }
            vivo.grisesSinGuardar = !ver;
            if (vivo.capaGris) { if (ver) vivo.capaGris.addTo(mapa); else vivo.capaGris.remove(); }
            textoGrises();
          };
          return b;
        },
      });
      vivo.botonGrises = new Boton().addTo(mapa);
    }
    vivo.nGrises = grises.length;
    textoGrises();
  }

  function textoGrises() {
    const b = vivo.botonGrises && vivo.botonGrises.getContainer();
    if (!b) return;
    const n = vivo.nGrises || 0;
    b.textContent = `${verGrises() ? "Ocultar" : "Mostrar"} ${n} no ubicado${n === 1 ? "" : "s"}`;
    b.title = "Clientes caídos que no están en el esquema de una zona, en su coordenada de COORDENADA CLIENTES (información no confirmada)";
    b.classList.toggle("oculto", !verGrises());
    b.hidden = !n;
  }

  function pintarContador(mapa, r) {
    const n = (r.clientes || []).length + (r.no_ubicados || []).length;
    const rojos = (r.sospechosos || []).filter((s) => s.nivel === "rojo").length;
    const confirmados = (r.sospechosos || []).filter((s) => s.nivel === "confirmado").length;
    if (!vivo.contador) {
      const Contador = L.Control.extend({
        options: { position: "topright" },
        onAdd() {
          const d = L.DomUtil.create("button", "uc-vivo-contador");
          d.type = "button";
          L.DomEvent.disableClickPropagation(d);
          d.onclick = () => { if (window.visor.mostrarVista) window.visor.mostrarVista("problemas"); conectar(); mostrarPestana("vivo"); };
          return d;
        },
      });
      vivo.contador = new Contador().addTo(mapa);
    }
    const boton = vivo.contador.getContainer();
    const sinDatos = r.error ? ` · sin datos de Zabbix desde ${horaCorta(r.ultima_consulta_ok) || "el inicio"}` : "";
    boton.textContent = `${n} caídos · ${rojos} corte probable${confirmados ? ` · ${confirmados} confirmado${confirmados === 1 ? "" : "s"}` : ""}${sinDatos}`;
    boton.classList.toggle("confirmado", confirmados > 0);
    boton.classList.toggle("hay", n > 0);
    boton.classList.toggle("con-error", !!r.error);
    boton.hidden = !n && !r.error;
  }

  function pintarVivoPanel() {
    const r = vivo.datos;
    if (!r) { $("uc-vivo-estado").textContent = "Consultando…"; cargarVivo(); return; }
    if (!r.activo && !(r.clientes || []).length) {
      $("uc-vivo-estado").textContent = "La conexión con Zabbix está apagada (ZABBIX_ACTIVO).";
    } else {
      $("uc-vivo-estado").textContent = `${(r.clientes || []).length} clientes caídos ubicados${r.ultima_consulta_ok ? ` · última consulta ${horaCorta(r.ultima_consulta_ok)}` : ""}`
        + (r.antiguos ? ` · ${r.antiguos} caídos desde hace más de ${r.max_dias} días no se muestran (ZABBIX_MAX_DIAS)` : "")
        + (r.error ? ` · ${r.error}` : "")
        + (r.tickets_error ? ` · ${r.tickets_error} (se usan los tickets leídos ${horaCorta(r.tickets_en) || "antes"})` : "");
    }
    const porCodigo = {};
    (r.clientes || []).forEach((c) => { (porCodigo[c.codigo] = porCodigo[c.codigo] || []).push(c); });
    $("uc-vivo-sospechosos").innerHTML = (r.sospechosos || []).map((s) => `<div class="uc-sospechoso ${(NIVELES[s.nivel] || NIVELES.naranja).caja}">`
      + `<div class="uc-sospechoso-cab"><b>${esc(s.mufa)}</b>${s.splitter ? ` · ${esc(s.splitter)}` : s.cable ? ` · ${esc(s.cable)}` : ""}`
      + ` <span class="uc-chip">${(NIVELES[s.nivel] || NIVELES.naranja).chip}</span></div>` + htmlTickets(s.tickets)
      + `<div class="uc-coord"><span class="nota">Mandar la cuadrilla a</span><b>${esc(s.coordenada)}</b></div>`
      + `<ul class="uc-sospechoso-clientes">${s.clientes.map((codigo) => (porCodigo[codigo] || [{ codigo }]).map((x) =>
        `<li><b>${esc(codigo)}</b> ${esc(x.nombre || "")}${x.desde ? ` · desde ${esc(horaCorta(x.desde))}` : ""}${x.lugar ? ` · <span class="nota">${esc(x.lugar)}</span>` : ""}</li>`).join("")).join("")}</ul></div>`).join("")
      || `<p class="nota">No hay clientes caídos.</p>`;
    const fuera = r.no_ubicados || [];
    $("uc-vivo-fuera").innerHTML = fuera.length ? `<b>No ubicados (${fuera.length})</b><ul>${fuera.map((n) =>
      `<li><b>${esc(n.codigo || "")}</b> ${esc(n.host || n.nombre || "")}: ${esc(n.motivo)}${htmlTickets(n.tickets)}</li>`).join("")}</ul>` : "";
    $("uc-vivo-fuera").hidden = !fuera.length;
    document.querySelectorAll("#uc-panel-vivo [data-uc-ticket]").forEach((b) => {
      b.onclick = () => { if (window.Tickets && window.Tickets.abrir) window.Tickets.abrir(b.dataset.ucTicket); };
    });
    $("uc-vivo-mapa").disabled = !(r.clientes || []).length;
  }

  function verVivoEnMapa() {
    const mapa = window.visor && window.visor.mapa, r = vivo.datos;
    if (!mapa || !r) return;
    if (window.visor.mostrarVista) window.visor.mostrarVista("mapa");
    const limites = L.latLngBounds([]);
    (r.clientes || []).forEach((c) => { if (c.casa) limites.extend(c.casa); ((c.ruta_mapa || {}).sin_servicio || []).forEach((p) => p.forEach((q) => limites.extend(q))); });
    if (limites.isValid()) setTimeout(() => { mapa.invalidateSize(); mapa.fitBounds(limites, { padding: [60, 60], maxZoom: 18 }); }, 0);
  }

  // ------------------------------------------------------------------ en el mapa del visor
  // La ruta del cliente sobre el mapa, encendida como en el esquema de zona: verde palpitante donde debería haber servicio (del corte al nodo) y rojo
  // palpitante donde no (de la casa al corte); las mufas por donde pasa, la marca del corte (con su coordenada para copiar o abrir en Google Maps) y
  // un aviso arriba para quitarla o volver al resultado.
  let enMapa = null;

  function quitarDelMapa() {
    if (!enMapa) return;
    enMapa.capa.remove();
    enMapa.control.remove();
    enMapa = null;
  }

  function lineaQueLate(capa, pieza, clase, color, texto) {
    const pts = pieza.map((p) => [p[0], p[1]]);
    L.polyline(pts, { pane: "ucCorte", color, weight: 12, opacity: 0.55, className: `uc-luz ${clase}`, interactive: false }).addTo(capa);
    L.polyline(pts, { pane: "ucCorte", color, weight: 4, opacity: 1, className: `uc-nucleo ${clase}-nucleo` }).bindTooltip(texto, { sticky: true }).addTo(capa);
  }

  function verEnMapa() {
    const r = st.resultado, mapa = window.visor && window.visor.mapa;
    if (!r || !mapa) return;
    quitarDelMapa();
    if (window.visor.mostrarVista) window.visor.mostrarVista("mapa");
    if (!mapa.getPane("ucCorte")) mapa.createPane("ucCorte").style.zIndex = 580;
    const capa = L.layerGroup().addTo(mapa), ruta = r.ruta_mapa || { sin_servicio: [], con_servicio: [] };
    ruta.con_servicio.forEach((p) => lineaQueLate(capa, p, "uc-luz-con", "#2bff6a", "Debería tener servicio (del corte hacia el nodo)"));
    ruta.sin_servicio.forEach((p) => lineaQueLate(capa, p, "uc-luz-sin", "#ff3b3b", "Sin servicio (del corte hacia el cliente)"));
    (r.mufas || []).forEach((m) => L.marker([m.lat, m.lon], { pane: "ucCorte", icon: L.divIcon({ className: "uc-marca-mufa", html: "<i></i>", iconSize: [16, 16] }) })
      .bindTooltip(esc(m.nombre), { direction: "top", offset: [0, -8] }).addTo(capa));
    const c = r.corte, texto = c.texto;
    const gm = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${c.lat},${c.lon}`)}`;
    L.marker([c.lat, c.lon], { pane: "ucCorte", icon: L.divIcon({ className: "uc-marca-corte", html: "<i></i>", iconSize: [34, 34] }) })
      .bindPopup(`<b>Posible corte</b> · ${esc(r.cliente.codigo)}<br><span class="uc-pop-coord">${esc(texto)}</span><br>`
        + `<button type="button" class="btn btn-chico" data-uc-pop="copiar">Copiar coordenada</button> <a class="btn btn-chico" target="_blank" rel="noopener" href="${gm}">Google Maps</a>`)
      .on("popupopen", (e) => {
        const b = e.popup.getElement().querySelector('[data-uc-pop="copiar"]');
        if (b) b.onclick = () => navigator.clipboard.writeText(texto).then(() => window.visor.mensaje("Coordenada copiada", "ok"), () => {});
      }).addTo(capa);
    const Aviso = L.Control.extend({
      options: { position: "topright" },
      onAdd() {
        const d = L.DomUtil.create("div", "uc-mapa-aviso");
        d.innerHTML = `<b>Corte ${esc(r.cliente.codigo)}</b> <span class="uc-ley-sin"></span> sin servicio <span class="uc-ley-con"></span> con servicio `
          + `<button type="button" class="btn btn-chico uc-mapa-volver">Resultado</button> <button type="button" class="btn btn-chico uc-mapa-quitar" title="Quitar la ruta del mapa">✕</button>`;
        L.DomEvent.disableClickPropagation(d);
        d.querySelector(".uc-mapa-quitar").onclick = quitarDelMapa;
        d.querySelector(".uc-mapa-volver").onclick = () => { if (window.visor.mostrarVista) window.visor.mostrarVista("problemas"); };
        return d;
      },
    });
    const control = new Aviso().addTo(mapa);
    enMapa = { capa, control };
    const limites = L.latLngBounds([[c.lat, c.lon]]);
    [...ruta.sin_servicio, ...ruta.con_servicio].forEach((p) => p.forEach((q) => limites.extend([q[0], q[1]])));
    (r.mufas || []).forEach((m) => limites.extend([m.lat, m.lon]));
    setTimeout(() => { mapa.invalidateSize(); mapa.fitBounds(limites, { padding: [60, 60], maxZoom: 19 }); }, 0);
  }

  // ------------------------------------------------------------------ eventos
  function conectar() {
    if (st.conectado) return;
    st.conectado = true;
    opciones($("uc-desde1"), Object.keys(PUNTAS), "cliente");
    pintarSegunda();
    $("uc-desde1").addEventListener("change", pintarSegunda);
    $("uc-agregar").addEventListener("click", () => { $("uc-traza2").hidden = false; $("uc-agregar").hidden = true; pintarSegunda(); $("uc-metros2").focus(); });
    $("uc-quitar2").addEventListener("click", () => { $("uc-traza2").hidden = true; $("uc-agregar").hidden = false; $("uc-metros2").value = ""; });
    $("uc-form").addEventListener("submit", (e) => { e.preventDefault(); ubicar(datosFormulario()); });
    $("uc-opciones").addEventListener("click", (e) => {
      const b = e.target.closest("[data-uc-ubicacion]");
      if (b && st.ultimo) ubicar({ ...st.ultimo, ubicacion: Number(b.dataset.ucUbicacion) });
    });
    $("uc-copiar").addEventListener("click", copiarTexto);
    $("uc-copiar-imagen").addEventListener("click", copiarImagen);
    $("uc-ver-mapa").addEventListener("click", verEnMapa);
    $("uc-guardados-buscar").addEventListener("input", () => { clearTimeout(buscarTimer); buscarTimer = setTimeout(cargarGuardados, 300); });
    $("uc-guardados-filas").addEventListener("click", (e) => { const f = e.target.closest("[data-uc-guardado]"); if (f) abrirGuardado(Number(f.dataset.ucGuardado)); });
    $("uc-guardados-filas").addEventListener("keydown", (e) => {
      const f = e.target.closest("[data-uc-guardado]");
      if (f && e.key === "Enter") abrirGuardado(Number(f.dataset.ucGuardado));
    });
    $("uc-triangular").addEventListener("click", triangular);
    $("uc-vivo-mapa").addEventListener("click", verVivoEnMapa);
    $("uc-caidas-mapa").addEventListener("click", verCaidasEnMapa);
    $("uc-caidas-sospechosos").addEventListener("click", (e) => {
      const b = e.target.closest("[data-uc-copiar-sospecha]");
      const s = b && st.caida && st.caida.sospechosos[Number(b.dataset.ucCopiarSospecha)];
      if (s) navigator.clipboard.writeText(`${s.texto}\n${s.coordenada}`).then(() => window.visor.mensaje("Copiado", "ok"), () => {});
    });
    $("uc-caidas-filas").addEventListener("click", (e) => { const f = e.target.closest("[data-uc-caida]"); if (f) abrirCaida(Number(f.dataset.ucCaida)); });
    $("uc-caidas-filas").addEventListener("keydown", (e) => {
      const f = e.target.closest("[data-uc-caida]");
      if (f && e.key === "Enter") abrirCaida(Number(f.dataset.ucCaida));
    });
    document.querySelectorAll("#vista-problemas [data-uc-pestana]").forEach((b) => b.addEventListener("click", () => mostrarPestana(b.dataset.ucPestana)));
  }

  document.addEventListener("DOMContentLoaded", () => { conectar(); vivo.timer = setTimeout(cargarVivo, 1500); });
  if (document.readyState !== "loading") { conectar(); vivo.timer = setTimeout(cargarVivo, 1500); }

  window.UbicarCorte = { abrir: () => { conectar(); mostrarPestana("corte"); }, ubicar: (datos) => { conectar(); return ubicar(datos); }, verEnMapa, quitarDelMapa, triangular, verCaidasEnMapa,
    vivo: () => { vivo.version = null; return cargarVivo(); }, _st: st };
  window.RedesVistas = window.RedesVistas || {};
  window.RedesVistas.problemas = { mostrar() { conectar(); mostrarPestana(st.pestana); } };
})();
