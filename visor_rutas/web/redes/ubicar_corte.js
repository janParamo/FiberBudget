/* Vista «Ubicar corte» (antes «Problemas»): con la coordenada o el código del cliente y el metraje de la traza OTDR, el posible corte sobre la fibra del cliente
 * (servidor: visor_rutas/redes/ubicar_corte.py) y la captura como la que se manda a las cuadrillas.
 *
 * Pestañas: «Ubicar corte» (aquí), «Enlace con el KMZ» (redes/enlace_kmz.js, si está) y «Registros anteriores» (redes/problemas.js, solo para ver).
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
  const FUENTE = { kmz: "KMZ", a_mano: "a mano", recta: "línea recta" };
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
    if (nombre === "enlace" && window.EnlaceKmz) window.EnlaceKmz.abrir();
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
    pintarResultado(r);
    return r;
  }

  function pintarOpciones(r) {
    estado(`${r.cliente.codigo} está en ${r.opciones.length} lugares del esquema: elija por cuál va la fibra medida`);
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
    const tramos = r.tramos.map((t) => `<li>${esc(t.cable ? `${t.cable.nombre}${t.hilo ? " H" + t.hilo : ""}` : "Acometida")}: ${esc(t.desde)} → ${esc(t.hasta)}`
      + ` · ${m(t.longitud_m)} m · <span class="uc-fuente uc-${t.fuente}">${FUENTE[t.fuente] || t.fuente}</span></li>`).join("");
    $("uc-detalle").innerHTML = `<dl>${filas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`
      + `<div class="uc-tramos"><b>Recorrido</b> (de la casa al nodo)<ol>${tramos}</ol></div>`;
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
    document.querySelectorAll("#vista-problemas [data-uc-pestana]").forEach((b) => b.addEventListener("click", () => mostrarPestana(b.dataset.ucPestana)));
  }

  document.addEventListener("DOMContentLoaded", conectar);
  if (document.readyState !== "loading") conectar();

  window.UbicarCorte = { abrir: () => { conectar(); mostrarPestana("corte"); }, ubicar: (datos) => { conectar(); return ubicar(datos); }, _st: st };
  window.RedesVistas = window.RedesVistas || {};
  window.RedesVistas.problemas = { mostrar() { conectar(); mostrarPestana(st.pestana); } };
})();
