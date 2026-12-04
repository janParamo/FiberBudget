/* El nodo como lugar físico (redes/nodo.js): la ventana del nodo muestra el rack (redes/rack.js) y aquí quedan el encabezado, «Traer del Visio» y el cuadro para cambiar el nombre,
 * los puertos y la disposición de un ODF / OLT (Nodo.editarElemento, que usa el rack). Las listas de ODF / OLT con sus baldosas se quitaron: el rack las reemplaza.
 * Datos: Redes.llamar("nodo" | "guardar_odf_nodo" | "guardar_olt_nodo"), visor_rutas/redes/nodo.py.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nd = { datos: null, nodoId: null, elem: null, imagenes: new Map() };
  const puedeEditar = () => !!(nd.datos && nd.datos.nodo.puede_editar);
  const mensaje = (t, tipo) => { const e = $("nd-estado"); if (e) { e.textContent = t || ""; e.className = `vp-estado${tipo === "error" ? " error" : ""}`; } };
  const errores = (r) => (r.errores ? Object.values(r.errores).join(" · ") : r.error);
  const esAdmin = () => !!(window.Redes && Redes.estado && Redes.estado.puede && Redes.estado.puede.administrar);

  // ------------------------------------------------------------------ abrir y leer
  async function abrir(nodoId) {
    nd.nodoId = nodoId;
    mensaje("");
    if (!(await cargar())) return;
    $("modal-nodo").hidden = false;
    if (window.Rack) window.Rack.abrir(nodoId);                                                          // the rack is the view of the node
  }

  async function cargar() {
    const r = await Redes.llamar("nodo", { nodo_id: nd.nodoId });
    if (!r.ok) { if (window.visor && window.visor.mensaje) window.visor.mensaje(r.error, "error"); else mensaje(r.error, "error"); return false; }
    nd.datos = r;
    avisar();
    pintar();
    return true;
  }

  /** The node changed (an ODF, an OLT, a link): the drawing of the node in the mufa editor follows. */
  function avisar() { document.dispatchEvent(new CustomEvent("nodo-datos", { detail: nd.datos })); }

  function aplicar(r) {
    nd.datos = r;
    avisar();
    pintar();
  }

  // ------------------------------------------------------------------ dibujar
  function pintar() {
    const d = nd.datos;
    $("nd-migas").innerHTML = `<b title="El nodo no es un equipo: es el lugar de donde sale la señal. Los equipos son sus ODF y OLT.">${esc(d.nodo.nombre)}</b> <span class="nota">· punto de salida de la señal</span>`;
    $("nd-resumen").textContent = `${d.odfs.length} ODF · ${d.olts.length} OLT · ${d.enlaces.length} enlace${d.enlaces.length === 1 ? "" : "s"}`;
    document.querySelectorAll("#modal-nodo [data-nd-edita]").forEach((b) => { b.hidden = !puedeEditar(); });
    $("nd-visio-nodo").hidden = $("nd-visio-todos").hidden = !esAdmin();
  }

  // ------------------------------------------------------------------ la foto del ODF real
  /** The photo of an ODF (apart from the node: it is big), kept by version so it is read once. */
  async function foto(odf) {
    const clave = `${odf.id}:${odf.imagen_version}`;
    if (!nd.imagenes.has(clave)) {
      const r = await Redes.llamar("nodo_imagen", { odf_id: odf.id });
      nd.imagenes.set(clave, r.ok ? r.imagen : null);
    }
    return nd.imagenes.get(clave);
  }

  /** The layout the person is writing: columns × rows must cover the ports with no empty row. */
  function textoDisposicion() {
    const f = $("nd-elem-form"), n = Number(f.elements.puertos.value), c = Number(f.elements.columnas.value), r = Number(f.elements.filas.value);
    const t = $("nd-elem-disp");
    if (!n || !c || !r) { t.textContent = ""; return true; }
    if (c * r < n) { t.textContent = `${c} × ${r} son ${c * r} lugares: no alcanzan para los ${n} puertos`; t.className = "nota error"; return false; }
    if ((r - 1) * c >= n) { t.textContent = `${c} × ${r} deja una fila vacía: con ${c} columnas los ${n} puertos caben en ${Math.ceil(n / c)} filas`; t.className = "nota error"; return false; }
    t.textContent = `✓ ${c} × ${r} = ${c * r} lugares para ${n} puertos`; t.className = "nota";
    return true;
  }

  // ------------------------------------------------------------------ ODF / OLT: crear, cambiar, eliminar
  function pedirElemento(tipo, id) {
    if (!puedeEditar()) return;
    const d = nd.datos, base = id ? (tipo === "odf" ? d.odfs : d.olts).find((x) => x.id === id) : null, det = id && window.Rack ? window.Rack.detalle(tipo, id) : null;
    const actual = base && det ? { ...base, alto_u: det.alto_u, columnas: det.disp_manual ? det.columnas : det.columnas_ef, filas: det.disp_manual ? det.filas : det.filas_ef, manual: !!det.disp_manual } : base;
    nd.elem = { tipo, id: actual ? actual.id : null, auto: false, imagen: null, quitarImagen: false, actual };
    const f = $("nd-elem-form");
    $("nd-elem-titulo").textContent = actual ? `${tipo === "odf" ? "ODF" : "OLT"} ${actual.nombre}` : tipo === "odf" ? "Nuevo ODF" : "Nueva OLT";
    f.elements.nombre.value = actual ? actual.nombre : "";
    f.elements.nombre.placeholder = tipo === "odf" ? `ODF ${d.odfs.length + 1}` : `OLT ${d.olts.length + 1}`;
    f.elements.puertos.value = actual ? actual.puertos : tipo === "odf" ? 24 : 16;
    $("nd-elem-etiqueta").textContent = tipo === "odf" ? "Puertos del ODF" : "Hilos de la OLT";
    $("nd-elem-odf").hidden = !actual;                                                                // the layout of the ports (ODF and OLT) is set on an equipment that exists
    $("nd-elem-alto-caja").hidden = !actual || actual.alto_u == null;
    f.elements.alto.value = actual && actual.alto_u != null ? actual.alto_u : "";
    if (actual) {
      const n = Number(f.elements.puertos.value), c = actual.columnas || Math.min(n, 12);
      f.elements.columnas.value = c;
      f.elements.filas.value = actual.filas || Math.ceil(n / c);
      $("nd-elem-foto-grupo").hidden = !(tipo === "odf" && actual.tiene_imagen);
      $("nd-elem-foto-vista").hidden = true;
      if (tipo === "odf" && actual.tiene_imagen) foto(actual).then((url) => { if (url && nd.elem && nd.elem.id === actual.id && !nd.elem.quitarImagen && !nd.elem.imagen) { $("nd-elem-foto-vista").querySelector("img").src = url; $("nd-elem-foto-vista").hidden = false; } });
      textoDisposicion();
    }
    $("nd-elem-eliminar").hidden = !actual;
    $("nd-elem-error").textContent = "";
    $("modal-nd-elem").hidden = false;
    f.elements.nombre.focus();
  }

  async function guardarElemento(ev) {
    ev.preventDefault();
    const f = $("nd-elem-form"), e = nd.elem, a = e.actual;
    const pedido = { nodo_id: nd.nodoId, nombre: f.elements.nombre.value, puertos: Number(f.elements.puertos.value) };
    if (e.tipo === "odf" && e.quitarImagen) pedido.quitar_imagen = true;
    // the layout of the ports and the height in U only when the person changed them (or asked for the automatic layout): they are saved by the rack
    let ajuste = null;
    if (a) {
      const c = Number(f.elements.columnas.value), fi = Number(f.elements.filas.value), alto = Number(f.elements.alto.value);
      const cambioLayout = e.auto ? !!a.manual : (c !== a.columnas || fi !== a.filas || (a.manual && pedido.puertos !== a.puertos));
      ajuste = {};
      if (e.auto) { if (a.manual) ajuste.automatica = true; }
      else if (cambioLayout) {
        if (!textoDisposicion()) { $("nd-elem-error").textContent = $("nd-elem-disp").textContent; return; }
        ajuste.columnas = c; ajuste.filas = fi;
      }
      if (alto && a.alto_u != null && alto !== a.alto_u) ajuste.alto_u = alto;
      if (!Object.keys(ajuste).length) ajuste = null;
    }
    const r = await Redes.llamar(e.tipo === "odf" ? "guardar_odf_nodo" : "guardar_olt_nodo", { ...pedido, ...(e.id ? { [e.tipo === "odf" ? "odf_id" : "olt_id"]: e.id } : {}) });
    if (!r.ok) { $("nd-elem-error").textContent = errores(r); return; }
    if (ajuste) {
      const x = await Redes.llamar("ajustar_equipo", { nodo_id: nd.nodoId, tipo: e.tipo, equipo_id: e.id, ...ajuste });
      if (!x.ok) { $("nd-elem-error").textContent = errores(x); aplicar(r); return; }
      if (window.Rack) window.Rack.aplicar(x);
    }
    $("modal-nd-elem").hidden = true;
    aplicar(r);
    mensaje(e.id ? "Cambios guardados" : `${e.tipo === "odf" ? "ODF" : "OLT"} creado`);
  }

  async function eliminarElemento() {
    const e = nd.elem;
    if (!e || !e.id) return;
    const nombre = (e.tipo === "odf" ? nd.datos.odfs : nd.datos.olts).find((x) => x.id === e.id).nombre;
    if (!(await Redes.confirmar(e.tipo === "olt" ? `¿Eliminar la OLT «${nombre}»? Se borran los enlaces de sus hilos.` : `¿Eliminar el ODF «${nombre}»? Sus puertos quedan libres (los hilos asignados se conservan).`, "Eliminar"))) return;
    const r = await Redes.llamar(e.tipo === "odf" ? "guardar_odf_nodo" : "guardar_olt_nodo", { nodo_id: nd.nodoId, [e.tipo === "odf" ? "odf_id" : "olt_id"]: e.id, eliminar: true });
    if (!r.ok) { $("nd-elem-error").textContent = errores(r); return; }
    $("modal-nd-elem").hidden = true;
    aplicar(r);
    mensaje(`${e.tipo === "odf" ? "ODF" : "OLT"} eliminado`);
  }

  // ------------------------------------------------------------------ traer del Visio (administradores)
  async function traerDelVisio(todos) {
    const pedido = todos ? {} : { nodo_id: nd.nodoId };
    const sim = await Redes.llamar("convertir_visio_nodo", { ...pedido, simular: true });
    if (!sim.ok) { mensaje(errores(sim), "error"); return; }
    if (!sim.odfs_nuevos && !sim.olts_nuevas) {
      mensaje(`Nada nuevo que traer: ${sim.odfs_ya_estaban} ODF y ${sim.olts_ya_estaban} OLT del Visio ya están en ${todos ? "sus nodos" : "este nodo"}${todos && sim.sin_nodo.length ? ` (${sim.sin_nodo.length} ODF del Visio no pertenecen a ningún nodo)` : ""}`);
      return;
    }
    const texto = `Se traerían ${sim.odfs_nuevos} ODF y ${sim.olts_nuevas} OLT${todos ? ` a ${sim.nodos} nodo${sim.nodos === 1 ? "" : "s"}` : " a este nodo"}`
      + `${sim.estimados ? `; ${sim.estimados} ODF con los puertos estimados (quedan marcados para revisarlos)` : ""}.`
      + `${todos && sim.sin_nodo.length ? ` ${sim.sin_nodo.length} ODF del Visio no están en ningún nodo (son de mufas o de clientes) y se dejan como están.` : ""} No se borra ni se cambia nada de la red. ¿Traerlos?`;
    if (!(await Redes.confirmar(texto, "Traer"))) return;
    const r = await Redes.llamar("convertir_visio_nodo", { ...pedido, simular: false });
    if (!r.ok) { mensaje(errores(r), "error"); return; }
    await cargar();
    mensaje(`Traídos del Visio: ${r.odfs_nuevos} ODF y ${r.olts_nuevas} OLT`);
  }

  // ------------------------------------------------------------------ eventos
  function conectar() {
    $("nd-visio-nodo").addEventListener("click", () => traerDelVisio(false));
    $("nd-visio-todos").addEventListener("click", () => traerDelVisio(true));
    $("nd-cerrar").addEventListener("click", () => { $("modal-nodo").hidden = true; });
    $("nd-max").addEventListener("click", () => $("modal-nodo").classList.toggle("maximizado"));
    $("nd-elem-form").addEventListener("submit", guardarElemento);
    // the layout: columns and rows follow each other so that they cover the ports; the automatic one is a button
    const f0 = $("nd-elem-form");
    f0.elements.columnas.addEventListener("input", () => { const n = Number(f0.elements.puertos.value), c = Number(f0.elements.columnas.value); if (n && c) f0.elements.filas.value = Math.ceil(n / c); if (nd.elem) nd.elem.auto = false; textoDisposicion(); });
    f0.elements.filas.addEventListener("input", () => { const n = Number(f0.elements.puertos.value), r = Number(f0.elements.filas.value); if (n && r) f0.elements.columnas.value = Math.ceil(n / r); if (nd.elem) nd.elem.auto = false; textoDisposicion(); });
    f0.elements.puertos.addEventListener("input", () => { if (nd.elem) { const n = Number(f0.elements.puertos.value), c = Number(f0.elements.columnas.value); if (n && c) f0.elements.filas.value = Math.ceil(n / c); textoDisposicion(); } });
    $("nd-elem-auto").addEventListener("click", () => { const n = Number(f0.elements.puertos.value), c = Math.min(n || 12, 12); f0.elements.columnas.value = c; f0.elements.filas.value = Math.ceil((n || 12) / c); if (nd.elem) nd.elem.auto = true; textoDisposicion(); });
    $("nd-elem-foto-quitar").addEventListener("click", () => { if (!nd.elem) return; nd.elem.imagen = null; nd.elem.quitarImagen = !!(nd.elem.actual && nd.elem.actual.tiene_imagen); $("nd-elem-foto-vista").hidden = true; });
    $("nd-elem-eliminar").addEventListener("click", eliminarElemento);
    $("nd-elem-cancelar").addEventListener("click", () => { $("modal-nd-elem").hidden = true; });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || $("modal-nodo").hidden) return;
      e.stopPropagation();
      if (!$("modal-nd-elem").hidden) $("modal-nd-elem").hidden = true; else $("modal-nodo").hidden = true;
    }, true);
  }

  window.Nodo = { abrir, recargar: cargar, editarElemento: pedirElemento, _st: nd };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", conectar); else conectar();
})();
