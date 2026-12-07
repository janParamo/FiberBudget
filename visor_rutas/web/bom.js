/* Formato BOM del presupuesto de fibra (pestaña «Formato BOM» del resultado del presupuesto; servidor: visor_rutas/bom.py).
 *
 * Es el mismo presupuesto en el formato nuevo: cabecera, dos capítulos (materiales y mano de obra, con el desplazamiento), totales y anexo técnico con el mapa. Sale solo del
 * Excel; aquí se puede corregir a mano (cualquier dato, cambiar o borrar una línea, agregar otra) y «Guardar cambios» lo deja en la base. Si el Excel cambia y se vuelve a
 * subir, el formato se rehace desde el Excel (y se avisa que se reemplazó lo corregido a mano). Los totales se calculan siempre de las líneas.
 *
 *   Bom.mostrar({ api, aviso, caja, archivo, version, alCambiar })   dibuja el formato del presupuesto `archivo` en `caja`
 *   Bom.sucio()                                                      hay cambios sin guardar
 */
(function () {
  "use strict";

  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const CAB = [["fecha", "Fecha", "date"], ["depto", "Depto."], ["moneda", "Moneda"], ["empresa", "Empresa"], ["tarifario", "Tarifario"], ["codigo_cliente", "Código cliente"],
               ["ticket", "Ticket"], ["ejecutivo", "Ejecutivo de ventas"], ["cliente", "Cliente"], ["proyecto", "Proyecto"], ["direccion", "Dirección"]];
  const ANEXO = [["origen_mf", "Origen de tráfico (MF)"], ["origen_nodo", "Origen de tráfico (Nodo)"], ["punto_conexion", "Punto de conexión"], ["coordenada_cliente", "Coordenada cliente"],
                 ["elaborado_por", "Elaborado por"], ["contacto", "Contactos"], ["telefono", "Teléfono contacto"]];
  const APROBACION = [["equipos_nombre", "Aprueba Equipos y Sistemas"], ["equipos_cargo", "Cargo"], ["cliente_nombre", "Aprueba el cliente"], ["cliente_cargo", "Cargo del cliente"]];
  const st = { ctx: null, archivo: null, version: null, bom: null, datos: null, sucio: false, guardando: false, mapa: null, nota: "" };

  const copia = (o) => JSON.parse(JSON.stringify(o));
  const centavos = (x) => Math.round((Number(x) || 0) * 100 + 1e-7) / 100;
  const dinero = (n) => `${st.datos.simbolo} ${(Number(n) || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const num = (v) => { const n = parseFloat(String(v).replace(/,/g, "")); return Number.isFinite(n) && n >= 0 ? n : 0; };

  /** The same arithmetic as bom.totales (the server recalculates it on saving). */
  function calcular() {
    const lineas = st.datos.capitulos.map((c) => c.lineas.map((l) => centavos(num(l.cantidad) * num(l.precio))));
    const capitulos = lineas.map((ls) => centavos(ls.reduce((a, b) => a + b, 0)));
    const directo = centavos(capitulos.reduce((a, b) => a + b, 0));
    const pct = Math.min(100, num(st.datos.imprevistos_pct));          // 0 unless the Excel itself charges it
    const imprevistos = centavos(directo * pct / 100);
    return { lineas, capitulos, directo, pct, imprevistos, total: centavos(directo + imprevistos) };
  }

  const campo = (seccion, [clave, etiqueta, tipo]) => `<label class="bom-campo"><span>${esc(etiqueta)}</span>
    <input type="${tipo === "date" ? "date" : "text"}" data-s="${seccion}" data-k="${clave}" maxlength="200" value="${esc(st.datos[seccion][clave])}" ${editable() ? "" : "disabled"}></label>`;

  const editable = () => st.bom && st.bom.persistido && !st.guardando;

  function filaLinea(i, j, l) {
    const dis = editable() ? "" : "disabled";
    return `<tr data-c="${i}" data-l="${j}"><td><input class="bom-cod" data-k="codigo" maxlength="30" value="${esc(l.codigo)}" ${dis}></td>
      <td><input data-k="descripcion" maxlength="300" value="${esc(l.descripcion)}" ${dis}></td>
      <td><input class="bom-um" data-k="unidad" maxlength="20" value="${esc(l.unidad)}" ${dis}></td>
      <td><input class="bom-num" data-k="cantidad" inputmode="decimal" value="${esc(l.cantidad)}" ${dis}></td>
      <td><input class="bom-num" data-k="precio" inputmode="decimal" value="${esc(l.precio)}" ${dis}></td>
      <td class="bom-sub" data-sub="${i}-${j}"></td>
      <td>${editable() ? `<button type="button" class="bom-x" data-quitar title="Quitar esta línea">✕</button>` : ""}</td></tr>`;
  }

  function capitulo(i, c) {
    return `<section class="bom-cap"><h4>CAPÍTULO ${i + 1}: ${esc(c.titulo)}</h4>
      <table><thead><tr><th>Código</th><th>Descripción</th><th>U.M.</th><th>Cant.</th><th>Precio unit.</th><th>Subtotal</th><th></th></tr></thead>
      <tbody>${c.lineas.map((l, j) => filaLinea(i, j, l)).join("") || `<tr><td colspan="7" class="bom-vacio">Sin líneas</td></tr>`}</tbody>
      <tfoot><tr><td colspan="5">${editable() ? `<button type="button" class="btn btn-chico" data-agregar="${i}">＋ Agregar línea</button>` : ""}</td>
        <td class="bom-sub" data-capsub="${i}"></td><td></td></tr></tfoot></table></section>`;
  }

  function pintar() {
    const b = st.bom, caja = st.ctx.caja, datos = st.datos;
    const estado = b.editado ? `<span class="bom-etiqueta editado">Corregido a mano</span>` : `<span class="bom-etiqueta">Hecho desde el Excel</span>`;
    const avisos = [...(b.avisos || []), ...(st.nota ? [st.nota] : [])];
    caja.innerHTML = `<div class="bom">
      <div class="bom-barra"><b>${esc(b.numero || "BOM")}</b> ${estado}
        <span class="bom-fecha">${b.modificado ? `Guardado ${esc(new Date(b.modificado).toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" }))}` : ""}</span>
        <span class="bom-acciones">
          <button type="button" class="btn btn-chico btn-primario" data-bom="guardar" ${st.sucio && editable() ? "" : "disabled"}>Guardar cambios</button>
          <button type="button" class="btn btn-chico" data-bom="descartar" ${st.sucio ? "" : "disabled"}>Descartar</button>
          <button type="button" class="btn btn-chico" data-bom="rehacer" ${b.persistido ? "" : "disabled"} title="Vuelve a llenar el formato con los datos del Excel (se pierde lo corregido a mano)">Rehacer desde el Excel</button>
        </span></div>
      ${b.persistido ? "" : `<p class="bom-aviso">No hay base de datos: el formato se ve, pero no se puede corregir ni guardar.</p>`}
      ${avisos.map((a) => `<p class="bom-aviso">${esc(a)}</p>`).join("")}
      <details open><summary>Cabecera</summary><div class="bom-rejilla">${CAB.map((c) => campo("cabecera", c)).join("")}</div></details>
      ${datos.capitulos.map((c, i) => capitulo(i, c)).join("")}
      <section class="bom-totales"><div class="bom-notas"><label><span>Notas y condiciones comerciales</span>
          <textarea data-raiz="notas" rows="4" maxlength="2000" ${editable() ? "" : "disabled"}>${esc(datos.notas)}</textarea></label></div>
        <table class="bom-resumen"><tbody>
          ${datos.capitulos.map((c, i) => `<tr><td>${esc(c.titulo.charAt(0) + c.titulo.slice(1).toLowerCase().replace(" / materia prima", ""))}</td><td data-capsub="${i}"></td></tr>`).join("")}
          <tr class="bom-directo"><td>Subtotal directo</td><td data-directo></td></tr>
          ${num(datos.imprevistos_pct) > 0 ? `<tr><td>Imprevistos / Admin <input class="bom-pct" data-raiz="imprevistos_pct" inputmode="decimal" value="${esc(datos.imprevistos_pct)}" ${editable() ? "" : "disabled"}> %</td><td data-imprevistos></td></tr>` : ""}
          <tr class="bom-total"><td>TOTAL GENERAL</td><td data-total></td></tr></tbody></table></section>
      <details><summary>Anexo técnico y firmas</summary><div class="bom-rejilla">${ANEXO.map((c) => campo("anexo", c)).join("")}${APROBACION.map((c) => campo("aprobacion", c)).join("")}</div>
        <div class="bom-mapa">${st.mapa === null ? (b.tiene_mapa ? `<span class="nota">Cargando el mapa…</span>` : `<span class="nota">Este Excel no trae el mapa de la ruta.</span>`)
          : st.mapa ? `<img alt="Esquema de ruta proyectada" src="data:image/png;base64,${st.mapa}">` : `<span class="nota">Este Excel no trae el mapa de la ruta.</span>`}</div></details>
    </div>`;
    totales();
  }

  /** Writes the subtotals and the total without drawing the form again (the person keeps the cursor where it was). */
  function totales() {
    const t = calcular(), caja = st.ctx.caja;
    t.lineas.forEach((ls, i) => ls.forEach((v, j) => { const e = caja.querySelector(`[data-sub="${i}-${j}"]`); if (e) e.textContent = dinero(v); }));
    caja.querySelectorAll("[data-capsub]").forEach((e) => { e.textContent = dinero(t.capitulos[+e.dataset.capsub]); });
    const poner = (sel, v) => { const e = caja.querySelector(sel); if (e) e.textContent = dinero(v); };
    poner("[data-directo]", t.directo); poner("[data-imprevistos]", t.imprevistos); poner("[data-total]", t.total);
    const guardar = caja.querySelector('[data-bom="guardar"]'), descartar = caja.querySelector('[data-bom="descartar"]');
    if (guardar) guardar.disabled = !(st.sucio && editable());
    if (descartar) descartar.disabled = !st.sucio;
  }

  function alEscribir(e) {
    const el = e.target;
    if (!el.closest(".bom") || !el.matches("input, textarea") || !st.datos) return;
    const fila = el.closest("tr[data-c]");
    if (fila) st.datos.capitulos[+fila.dataset.c].lineas[+fila.dataset.l][el.dataset.k] = el.value;
    else if (el.dataset.s) st.datos[el.dataset.s][el.dataset.k] = el.value;
    else if (el.dataset.raiz) st.datos[el.dataset.raiz] = el.value;
    else return;
    st.sucio = true;
    totales();
  }

  async function alPulsar(e) {
    const b = e.target.closest("button");
    if (!b || !b.closest(".bom") || !st.datos) return;
    if (b.dataset.agregar !== undefined) {
      st.datos.capitulos[+b.dataset.agregar].lineas.push({ codigo: "", descripcion: "", unidad: "und", cantidad: 1, precio: 0 });
      st.sucio = true; pintar();
      const filas = st.ctx.caja.querySelectorAll(`tr[data-c="${b.dataset.agregar}"] [data-k="descripcion"]`);
      if (filas.length) filas[filas.length - 1].focus();
    } else if (b.hasAttribute("data-quitar")) {
      const fila = b.closest("tr[data-c]");
      st.datos.capitulos[+fila.dataset.c].lineas.splice(+fila.dataset.l, 1);
      st.sucio = true; pintar();
    } else if (b.dataset.bom === "guardar") await guardar();
    else if (b.dataset.bom === "descartar") { st.datos = copia(st.bom.datos); st.sucio = false; st.nota = ""; pintar(); }
    else if (b.dataset.bom === "rehacer") await rehacer();
  }

  async function guardar() {
    st.guardando = true; totales();
    let r;
    try { r = await st.ctx.api().bom_guardar(st.archivo, st.datos); } catch (e) { r = { ok: false, error: String(e) }; }
    st.guardando = false;
    if (!r.ok) { st.ctx.aviso(r.error || "No se pudo guardar el formato BOM", "error"); pintar(); return; }
    st.bom = r.bom; st.datos = copia(r.bom.datos); st.sucio = false; st.nota = "";
    st.ctx.alCambiar();
    st.ctx.aviso("Formato BOM guardado", "ok");
    pintar();
  }

  async function rehacer() {
    if ((st.bom.editado || st.sucio) && !window.confirm("Se vuelve a llenar el formato con los datos del Excel: las correcciones hechas a mano se pierden. ¿Continuar?")) return;
    await cargar(true);
    st.ctx.alCambiar();
    st.ctx.aviso("Formato BOM rehecho desde el Excel", "ok");
  }

  async function cargar(forzar) {
    const archivo = st.archivo;
    st.ctx.caja.innerHTML = `<p class="vacio"><span class="spinner"></span> Preparando el formato BOM…</p>`;
    let r;
    try { r = await st.ctx.api().bom_abrir(st.archivo, !!forzar); } catch (e) { r = { ok: false, error: String(e) }; }
    if (st.archivo !== archivo) return;                                // another budget was opened meanwhile
    if (!r.ok) { st.ctx.caja.innerHTML = `<p class="vacio error">${esc(r.error)}</p>`; st.datos = null; return; }
    st.bom = r.bom; st.datos = copia(r.bom.datos); st.sucio = false; st.mapa = null;
    st.nota = r.bom.reemplazo_ediciones ? "El Excel cambió desde que se corrigió este formato: se rehizo con el Excel nuevo y se reemplazó lo corregido a mano." : "";
    pintar();
    if (r.bom.tiene_mapa) cargarMapa(st.archivo);
  }

  async function cargarMapa(archivo) {
    let r;
    try { r = await st.ctx.api().bom_mapa(archivo); } catch (e) { r = { ok: false }; }
    if (st.archivo !== archivo || !st.datos) return;
    st.mapa = r.ok ? r.base64 : "";
    const caja = st.ctx.caja.querySelector(".bom-mapa");
    if (caja) caja.innerHTML = st.mapa ? `<img alt="Esquema de ruta proyectada" src="data:image/png;base64,${st.mapa}">` : `<span class="nota">No se pudo leer el mapa.</span>`;
  }

  async function mostrar(ctx) {
    const mismo = st.ctx && st.archivo === ctx.archivo && st.version === ctx.version && st.datos;
    st.ctx = ctx;
    if (!ctx.caja.dataset.bomEscucha) {
      ctx.caja.dataset.bomEscucha = "1";
      ctx.caja.addEventListener("input", alEscribir);
      ctx.caja.addEventListener("click", alPulsar);
    }
    if (mismo) { pintar(); return; }                                  // the same budget as before (the person came back from another tab): the form as they left it
    Object.assign(st, { archivo: ctx.archivo, version: ctx.version, datos: null, sucio: false });
    await cargar(false);
  }

  window.addEventListener("beforeunload", (e) => { if (st.sucio) { e.preventDefault(); e.returnValue = ""; } });
  window.Bom = { mostrar, sucio: () => st.sucio && !!st.datos, archivo: () => st.archivo };
})();
