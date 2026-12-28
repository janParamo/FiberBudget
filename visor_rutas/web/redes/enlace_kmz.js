/* Pestaña «Enlace con el KMZ» de «Ubicar corte»: cuántos cables del esquema tienen su trazo del KMZ (la calle) y la revisión de los que no se enlazaron solos
 * (servidor: visor_rutas/redes/enlace_kmz.py — estado_enlace_kmz, corregir_enlace_kmz, enlazar_kmz).
 *
 * Al abrir un cable se ven en el mapita su trazo a mano (gris punteado) y el del KMZ (azul). Acciones: aceptar el del KMZ, usar el hecho a mano, o elegir otro
 * camino con clics sobre las líneas por donde va (clic pone un punto, Ctrl+clic no, Enter termina, Esc cancela). «Enlazar con el KMZ» es solo de administradores.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => Redes.esc(v);
  const ESTADOS = { enlazado: "Enlazados", revisar: "Por revisar", sin_trazo: "Sin trazo", manual: "Corregidos a mano" };
  const UNO = { enlazado: "Enlazado", revisar: "Por revisar", sin_trazo: "Sin trazo", manual: "Corregido a mano" };
  const GRIS = "#9aa3ad", AZUL = "#1a1aff";
  const st = { conectado: false, pendientes: [], actual: null, mapa: null, capa: null, lineas: [], camino: null };
  const estado = (t, tipo) => Redes.estadoEn($("ek-estado"), t, tipo);
  const esAdmin = () => !!(window.Redes && Redes.estado && Redes.estado.puede && Redes.estado.puede.administrar);
  const m = (n) => String(Math.round(Number(n))).replace(/\B(?=(\d{3})+(?!\d))/g, ".");

  // ------------------------------------------------------------------ lista
  async function cargar() {
    $("ek-enlazar").hidden = !esAdmin();
    estado("Leyendo el enlace…", "cargando");
    const r = await Redes.llamar("estado_enlace_kmz", {});
    if (!r.ok) { estado(r.error, "error"); return; }
    estado("");
    st.pendientes = r.pendientes || [];
    const conteo = r.conteo || {};
    $("ek-conteo").textContent = Object.keys(ESTADOS).map((k) => `${ESTADOS[k]}: ${conteo[k] || 0}`).join(" · ");
    $("ek-lista").innerHTML = st.pendientes.length
      ? st.pendientes.map((x) => `<li><button type="button" class="ek-fila${st.actual && st.actual.cable_id === x.cable_id ? " activa" : ""}" data-ek-cable="${x.cable_id}">`
          + `<b>${esc(x.nombre)}</b> <span class="ek-chip ek-${x.estado}">${UNO[x.estado] || x.estado}</span><br><span class="nota">${esc(x.proyecto)}`
          + `${x.motivo ? " · " + esc(x.motivo) : ""}</span></button></li>`).join("")
      : `<li class="nota">No hay cables por revisar.</li>`;
    if (st.actual && !st.pendientes.some((x) => x.cable_id === st.actual.cable_id)) cerrarCable();
  }

  // ------------------------------------------------------------------ mapita
  function crearMapa() {
    if (st.mapa) { st.mapa.invalidateSize(); return; }
    const cfg = Redes.cfg || {};
    const op = { maxZoom: 20, maxNativeZoom: 19 };
    st.mapa = L.map("ek-mapa", { zoomControl: true, maxZoom: 20, doubleClickZoom: false }).setView(cfg.inicio || [12.13, -86.25], 13);
    st.mapa.attributionControl.setPrefix(false);
    L.layerGroup([L.tileLayer(cfg.imagery_url || "", { ...op, attribution: "Imágenes © Esri" }), L.tileLayer(cfg.labels_url || "", op)]).addTo(st.mapa);
    st.capa = L.layerGroup().addTo(st.mapa);
    st.mapa.on("click", clicMapa);
  }

  function linea(tipo, puntos) {
    if (!puntos || puntos.length < 2) return;
    const dash = tipo === "a_mano" ? "6 6" : null, color = tipo === "a_mano" ? GRIS : AZUL;
    const l = L.polyline(puntos.map((p) => [p[0], p[1]]), { color, weight: tipo === "a_mano" ? 3 : 4, dashArray: dash, opacity: 0.95 }).addTo(st.capa);
    st.lineas.push({ tipo, l, color, dash, n: puntos.length });
  }

  function abrirCable(id) {
    const x = st.pendientes.find((p) => p.cable_id === id);
    if (!x) return;
    salirCamino();
    st.actual = x;
    crearMapa();
    st.capa.clearLayers(); st.lineas = [];
    linea("a_mano", x.a_mano);
    linea("kmz", x.kmz);
    const limites = L.latLngBounds([...(x.a_mano || []), ...(x.kmz || [])].map((p) => [p[0], p[1]]));
    if (limites.isValid()) st.mapa.fitBounds(limites, { padding: [30, 30], maxZoom: 19 });
    $("ek-detalle").innerHTML = `<b>${esc(x.nombre)}</b> (${esc(x.proyecto)}) · ${UNO[x.estado] || x.estado}${x.motivo ? ": " + esc(x.motivo) : ""}`
      + (x.longitud_m ? ` · trazo del KMZ de ${m(x.longitud_m)} m` : "")
      + `<br><span class="ek-ley"><i class="ek-mano"></i> a mano <i class="ek-kmz"></i> KMZ</span>`;
    $("ek-acciones").hidden = false;
    document.querySelector('[data-ek-accion="aceptar"]').disabled = !(x.kmz && x.kmz.length > 1);
    document.querySelectorAll("#ek-lista [data-ek-cable]").forEach((b) => b.classList.toggle("activa", Number(b.dataset.ekCable) === id));
  }

  function cerrarCable() {
    salirCamino();
    st.actual = null;
    if (st.capa) st.capa.clearLayers();
    st.lineas = [];
    $("ek-acciones").hidden = true;
    $("ek-detalle").textContent = "Elija un cable de la lista para ver su trazo a mano (gris punteado) y el del KMZ (azul).";
  }

  // ------------------------------------------------------------------ acciones
  async function corregir(accion, puntos) {
    const x = st.actual;
    if (!x) return;
    const args = { cable_id: x.cable_id, accion, version: x.version };
    if (puntos) args.puntos = puntos;
    $("ek-acciones").hidden = true;
    estado("Guardando…", "cargando");
    const r = await Redes.llamar("corregir_enlace_kmz", args);
    if (!r.ok) { estado(r.error, "error"); $("ek-acciones").hidden = false; return; }
    estado(`${x.nombre}: ${accion === "a_mano" ? "se medirá por su trazo a mano" : "se medirá por el trazo del KMZ"}`, "ok");
    st.actual = null;
    await cargar();
    if (!st.actual) cerrarCable();
  }

  function entrarCamino() {
    if (!st.actual) return;
    st.camino = { puntos: [], marcas: L.layerGroup().addTo(st.mapa) };
    $("ek-acciones").hidden = true;
    estado("Clic sobre las líneas por donde va el cable · Ctrl+clic mueve el mapa · Enter termina · Esc cancela");
    $("ek-mapa").classList.add("ek-marcando");
  }

  function salirCamino() {
    if (!st.camino) return;
    st.mapa.removeLayer(st.camino.marcas);
    st.camino = null;
    $("ek-mapa").classList.remove("ek-marcando");
    if (st.actual) $("ek-acciones").hidden = false;
  }

  function clicMapa(ev) {
    if (!st.camino || ev.originalEvent.ctrlKey) return;
    st.camino.puntos.push([ev.latlng.lat, ev.latlng.lng]);
    L.circleMarker(ev.latlng, { radius: 6, color: "#111", weight: 2, fillColor: "#ffd400", fillOpacity: 1 }).addTo(st.camino.marcas);
    estado(`${st.camino.puntos.length} punto(s) · Enter termina · Esc cancela`);
  }

  function teclas(ev) {
    if (!st.camino) return;
    if (ev.key === "Escape") { ev.preventDefault(); salirCamino(); estado(""); }
    if (ev.key === "Enter") {
      ev.preventDefault();
      const puntos = st.camino.puntos;
      salirCamino();
      if (!puntos.length) { estado("Marque al menos una línea por donde va el cable", "error"); return; }
      corregir("camino", puntos);
    }
  }

  async function enlazarTodo() {
    if (!(await Redes.confirmar("Se busca otra vez el trazo del KMZ de todos los cables (los corregidos a mano se respetan). Puede tardar un poco. ¿Seguir?", "Enlazar"))) return;
    $("ek-enlazar").disabled = true;
    estado("Enlazando los cables con el KMZ…", "cargando");
    const r = await Redes.llamar("enlazar_kmz", {});
    $("ek-enlazar").disabled = false;
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    estado("Enlace terminado", "ok");
  }

  // ------------------------------------------------------------------ eventos
  function conectar() {
    if (st.conectado) return;
    st.conectado = true;
    $("ek-lista").addEventListener("click", (e) => {
      const b = e.target.closest("[data-ek-cable]");
      if (b) abrirCable(Number(b.dataset.ekCable));
    });
    $("ek-acciones").addEventListener("click", (e) => {
      const b = e.target.closest("[data-ek-accion]");
      if (!b) return;
      if (b.dataset.ekAccion === "camino") entrarCamino(); else corregir(b.dataset.ekAccion);
    });
    $("ek-enlazar").addEventListener("click", enlazarTodo);
    document.addEventListener("keydown", teclas);
  }

  window.EnlaceKmz = {
    abrir() { conectar(); if (st.mapa) st.mapa.invalidateSize(); return cargar(); },
    _st: st,
    _lineas: () => st.lineas.map((x) => ({ tipo: x.tipo, puntos: x.n, color: x.color, dash: x.dash })),
  };
})();
