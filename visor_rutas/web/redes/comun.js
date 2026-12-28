/* Módulo de redes (página): utilidades comunes de sus vistas.
 *
 * Redes.llamar(metodo, args) -> api.redes(...) de pywebview, igual en modo local y remoto
 * (en remoto el servidor identifica al usuario por su X-Visor-Key). Las vistas del módulo se
 * registran en window.RedesVistas[nombre] = {mostrar()} y visor.js las abre desde el menú.
 */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ROLES = { super_administrador: "Super administrador", administrador: "Administrador", editor: "Editor", lector: "Consulta", tecnico: "Técnico de campo", guest: "Guest", prueba: "Prueba (solo lectura)" };
  const ACCIONES = { crear: "Creó", editar: "Editó", eliminar: "Eliminó / desactivó", restaurar: "Restauró / reactivó",
                     duplicar: "Duplicó", identificar: "Primer ingreso" };

  const Redes = {
    api: null, estado: null, esc, ROLES,
    disponible: false,

    async llamar(metodo, args) {
      if (!this.api) return { ok: false, error: "El visor todavía no está listo" };
      try {
        const r = await this.api.redes(metodo, args || {});
        return r || { ok: false, error: "Sin respuesta" };
      } catch (e) {
        return { ok: false, error: "Error al comunicarse con Python: " + e };
      }
    },

    /** Enter / double click on an existing mufa of the map (KMZ, Visio nodes): its migrated editor
     *  (migración Visio, fase 5); if it was not migrated (or the module is off), its Visio diagram. */
    async abrirMufaExistente(nombre, lat, lon, descripcion) {
      if (this.disponible && window.EditorMufa) {
        const r = await this.llamar("mufa_existente", { nombre, lat: lat ?? null, lon: lon ?? null });
        if (r.ok && r.mufa) { window.EditorMufa.abrir(r.mufa.id, r.mufa.nombre); return true; }
      }
      if (window.visor) window.visor.abrirDiagramaPorNombre(nombre, lat ?? null, lon ?? null, descripcion);
      return false;
    },

    /** "Entrar a la mufa" (popup, double click or Enter on a mufa of the KMZ): its editor; when the migration does not have it,
     *  offers to create an empty mufa at that point (linked to it by name and position); declining shows its Visio diagram. */
    async entrarMufa(nombre, lat, lon, descripcion) {
      if (this.disponible && window.EditorMufa) {
        const r = await this.llamar("mufa_existente", { nombre, lat: lat ?? null, lon: lon ?? null });
        if (r.ok && r.mufa) { window.EditorMufa.abrir(r.mufa.id, r.mufa.nombre); return true; }
        const puede = this.estado && this.estado.puede && this.estado.puede.editar && lat != null;
        if (puede && await this.confirmar(`«${nombre}» no está en la red del módulo de redes. ¿Crear una mufa vacía en este punto para armar sus bandejas y empalmes?`, "Crear mufa vacía")) {
          const c = await this.llamar("crear_mufa_kmz", { nombre, lat, lon });
          if (c.ok) { window.EditorMufa.abrir(c.mufa.id, c.mufa.nombre); return true; }
          if (window.visor) window.visor.mensaje(c.error, "error");
          return false;
        }
      }
      if (window.visor) window.visor.abrirDiagramaPorNombre(nombre, lat ?? null, lon ?? null, descripcion);
      return false;
    },

    /** Identifies the user (and applies the missing migrations) when the viewer opens. */
    /** Runs `fn` once the module has answered (available or not): Mis lugares loads its data then. */
    cuandoListo(fn) {
      if (this.iniciado) fn(); else (this._espera = this._espera || []).push(fn);
    },

    async iniciar(api) {
      this.api = api;
      const r = await this.llamar("estado");
      this.disponible = !!r.ok;
      if (r.ok && window.Buscador) {          // search box: what was created in the tool (and the clients), not the migrated mufas
        window.Buscador.registrarFuente({
          id: "base", titulo: "Red base (módulo de redes)",
          buscar: async (texto) => {
            const x = await this.llamar("buscar_elementos", { texto });
            if (!x.ok) throw new Error(x.error);
            return x.elementos.map((e) => ({ titulo: e.nombre, sinCoord: e.lat === null, dato: e,
              detalle: `${e.tipo}${e.subtipo ? " " + e.subtipo : ""}${e.proyecto ? " · " + e.proyecto : ""}` }));
          },
          elegir: (item) => {
            const e = item.dato;
            if (e.lat === null || !window.visor) { if (window.visor) window.visor.mensaje(`${e.nombre}: sin coordenadas, no se puede ubicar en el mapa`, "error"); return; }
            window.visor.marcarBuscada(e.lat, e.lon, e.nombre, e.tipo);
          },
        });
      }
      if (r.ok) {
        this.estado = r;
        const u = r.usuario;
        this.rol = u.rol;                                       // «guest» has no network module: the parts that load its data skip it
        if (window.Menu) {
          Menu.moduloRedes(true);
          Menu.usuario(`<b>${esc(u.nombre)}</b> · ${esc(ROLES[u.rol] || u.rol)}`,
                       `Usuario del módulo de redes: ${u.nombre} (${ROLES[u.rol] || u.rol})`);
          Menu.aplicarRol(u.rol);
        }
      } else if (window.Menu) {
        Menu.moduloRedes(false, r.error || "Base de redes no disponible");
        Menu.usuario("Redes no disponible", r.error || "");
      }
      this.iniciado = true;
      (this._espera || []).splice(0).forEach((f) => { try { f(); } catch (e) { console.error(e); } });
      return r;
    },

    fecha(iso) {
      if (!iso) return "";
      const d = new Date(iso);
      return isNaN(d) ? String(iso) : d.toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short" });
    },

    /** Confirmation dialog; resolves true/false. */
    confirmar(texto, aceptar = "Aceptar") {
      return new Promise((resolver) => {
        const modal = $("modal-confirmar");
        $("conf-texto").textContent = texto;
        $("conf-si").textContent = aceptar;
        modal.hidden = false;
        $("conf-si").focus();
        const fin = (valor) => {
          modal.hidden = true;
          $("conf-si").onclick = $("conf-no").onclick = modal.onkeydown = null;
          resolver(valor);
        };
        $("conf-si").onclick = () => fin(true);
        $("conf-no").onclick = () => fin(false);
        modal.onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); fin(false); } };
      });
    },

    /** History window: [{fecha, accion, usuario, cambio}]. */
    mostrarHistorial(titulo, filas) {
      $("hist-titulo").textContent = titulo;
      const valor = (v) => (v === null || v === undefined || v === "" ? "—" : esc(typeof v === "object" ? JSON.stringify(v) : v));
      $("hist-cuerpo").innerHTML = filas.length ? `<ol class="hist-lista">${filas.map((f) => {
        const cambios = f.cambio && typeof f.cambio === "object"
          ? Object.entries(f.cambio).map(([k, v]) => Array.isArray(v) && v.length === 2
            ? `<li><b>${esc(k)}</b>: ${valor(v[0])} → ${valor(v[1])}</li>` : `<li><b>${esc(k)}</b>: ${valor(v)}</li>`).join("")
          : "";
        return `<li><div class="hist-cabeza"><b>${esc(ACCIONES[f.accion] || f.accion)}</b> · ${esc(f.usuario || "sistema")}
          <span class="nota">${esc(this.fecha(f.fecha))}</span></div>${cambios ? `<ul>${cambios}</ul>` : ""}</li>`;
      }).join("")}</ol>` : `<p class="vacio">Sin cambios registrados.</p>`;
      $("modal-historial").hidden = false;
    },

    estadoEn(caja, texto, tipo = "") {
      caja.className = caja.className.replace(/\s*\b(error|ok|cargando)\b/g, "") + (tipo ? " " + tipo : "");
      caja.innerHTML = (tipo === "cargando" ? `<span class="spinner"></span> ` : "") + esc(texto || "");
    },

    // ---- shared by Problemas, Pendientes and Backup (phase 7)
    _proyectos: null,

    /** Projects the user can see (cached; recargar=true asks again). */
    async proyectosVisibles(recargar = false) {
      if (!this._proyectos || recargar) {
        const r = await this.llamar("proyectos", {});
        this._proyectos = r.ok ? r.proyectos.filter((p) => !p.eliminado) : [];
      }
      return this._proyectos;
    },

    /** Fills a <select> with the projects; keeps `valor` selected. */
    async llenarProyectos(select, valor, primera = null) {
      const lista = await this.proyectosVisibles();
      select.innerHTML = (primera ? `<option value="">${esc(primera)}</option>` : "")
        + lista.map((p) => `<option value="${p.id}">${esc(p.nombre)} (${esc(p.codigo)})</option>`).join("");
      if (valor != null) select.value = String(valor);
    },

    /** Options "e:ID" (elements, grouped by type) and "c:ID" (cables) of a project. */
    opcionesVinculo(ref, primera) {
      const grupos = { nodo: "Nodos / OLT", mufa: "Mufas", poste: "Postes", cliente: "Clientes" };
      let html = primera ? `<option value="">${esc(primera)}</option>` : "";
      Object.entries(grupos).forEach(([tipo, titulo]) => {
        const lista = ref.elementos.filter((e) => e.tipo === tipo);
        if (lista.length) html += `<optgroup label="${titulo}">${lista.map((e) => `<option value="e:${e.id}">${esc(e.nombre)}</option>`).join("")}</optgroup>`;
      });
      if (ref.cables.length) html += `<optgroup label="Cables">${ref.cables.map((c) => `<option value="c:${c.id}">${esc(c.nombre)} (${c.hilos == null ? "hilos desconocidos" : `${c.hilos} hilos`})</option>`).join("")}</optgroup>`;
      return html;
    },

    leerArchivo(archivo) {
      return new Promise((resolver, rechazar) => {
        const lector = new FileReader();
        lector.onload = () => resolver(lector.result);
        lector.onerror = () => rechazar(lector.error);
        lector.readAsDataURL(archivo);
      });
    },

    /** Saves base64 data with the Windows save dialog (api.guardar_archivo). */
    /** Uploads a big file by parts (1.5 MB each; a whole KMZ weighs 20 MB) to the viewer's API, local or remote: {ok, id} to hand over to the method that
     *  uses it (`subida_id`). `progreso(porcentaje)` is called after each part. */
    async subirArchivo(archivo, progreso) {
      if (!this.api || !this.api.subir_iniciar) return { ok: false, error: "No disponible" };
      try {
        const inicio = await this.api.subir_iniciar(archivo.name, archivo.size);
        if (!inicio.ok) return inicio;
        const PARTE = 1.5 * 1024 * 1024;
        for (let i = 0, n = 0; i < archivo.size; i += PARTE, n++) {
          const bytes = new Uint8Array(await archivo.slice(i, i + PARTE).arrayBuffer());
          let texto = "";
          for (let j = 0; j < bytes.length; j += 0x8000) texto += String.fromCharCode.apply(null, bytes.subarray(j, j + 0x8000));
          const r = await this.api.subir_parte(inicio.id, n, btoa(texto));
          if (!r.ok) return r;
          if (progreso) progreso(Math.min(100, Math.round(((i + PARTE) * 100) / archivo.size)));
        }
        const fin = await this.api.subir_fin(inicio.id);
        return fin.ok ? { ok: true, id: inicio.id } : fin;
      } catch (e) {
        return { ok: false, error: "Error al subir el archivo: " + e };
      }
    },

    async guardarArchivo(nombre, datos, tipo) {
      if (!this.api || !this.api.guardar_archivo) return { ok: false, error: "No disponible" };
      try {
        return (await this.api.guardar_archivo(nombre, datos, tipo)) || { ok: false, error: "Sin respuesta" };
      } catch (e) {
        return { ok: false, error: "Error al guardar: " + e };
      }
    },

    marcarErrores(prefijo, campos, errores) {
      campos.forEach((k) => {
        const campo = $(prefijo + k);
        if (!campo) return;
        const caja = campo.closest(".vp-campo");
        caja.classList.toggle("invalido", !!(errores && errores[k]));
        caja.querySelector("small").textContent = (errores && errores[k]) || "";
      });
    },
  };

  document.addEventListener("click", (e) => { if (e.target.closest("#hist-cerrar")) $("modal-historial").hidden = true; });
  // phase 7 dialogs: [data-tk-cerrar="modal-id"] closes, and Escape closes the topmost one
  const MODALES_TK = ["modal-foto", "modal-restaurar", "modal-problema", "modal-pendiente"];
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-tk-cerrar]");
    if (b) $(b.dataset.tkCerrar).hidden = true;
    else if (e.target.id === "modal-foto") $("modal-foto").hidden = true;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !$("modal-confirmar").hidden || !$("modal-historial").hidden) return;
    const abierto = MODALES_TK.find((id) => $(id) && !$(id).hidden);
    if (abierto) { e.stopPropagation(); $(abierto).hidden = true; }
  }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("modal-historial").hidden) { e.stopPropagation(); $("modal-historial").hidden = true; }
  }, true);

  // The symbol of each kind of box (24 x 24, drawn in white over a colour): shared by the zone schema and the mufa editor.
  Redes.SIMBOLO = {
    empalme: "M2 12h3M19 12h3M7 8h10a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2zM9.5 8v8M14.5 8v8",
    distribucion: "M2 12h7M9 12l8-6M9 12h8M9 12l8 6M17 6h4M17 12h4M17 18h4",
    terminal: "M2 12h5M7 6h12a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H7zM11.5 10v4M15.5 10v4",
    reserva: "M2 17h6M12 19a7 7 0 1 1 7-7M12 15.5a3.5 3.5 0 1 1 3.5-3.5M19 12v5h3",
    nodo: "M4 4h16v6H4zM4 14h16v6H4zM8 7h.01M8 17h.01M12 7h4M12 17h4M12 10v4",
    odf: "M4 4h16v16H4zM4 9.3h16M4 14.7h16M8 6.7h.01M12 6.7h.01M16 6.7h.01M8 12h.01M12 12h.01M16 12h.01M8 17.3h.01M12 17.3h.01M16 17.3h.01",
  };
  Redes.simboloDe = (e) => Redes.SIMBOLO[e.tipo === "mufa" ? (e.subtipo || "empalme") : e.tipo] || Redes.SIMBOLO.empalme;
  // The colours of the canvases (zone schema and mufa editor) in each theme: light (white paper) or dark (the navy of the visor); the fibres keep their TIA colours.
  const PALETA = {
    claro: { fondo: "#ffffff", rejilla: "#e6e9ee", tarjeta: "#ffffff", acometida: "#f3fbf5", borde: "#cfd6e0", divisor: "#dfe3ea", texto: "#1d2128", suave: "#5b6270", enlace: "#1e429f",
             boton: "#e7f0ff", botonBorde: "#1f6feb", neutro: "#f1f3f6", pastilla: "#f4f7fc", pastillaBorde: "#c5d0e2", plegada: "#e9f0ff", plegadaBorde: "#6f9be0", etiqueta: "#222222" },
    // dark: the navy of the visor and the login (tema.css), no longer the teal one
    oscuro: { fondo: "#071330", rejilla: "#132a5a", tarjeta: "#0f2250", acometida: "#0e2d48", borde: "#2b4685", divisor: "#2b4685", texto: "#eaf1ff", suave: "#9fb6e6", enlace: "#8fc1ff",
              boton: "#163a7a", botonBorde: "#2f80ff", neutro: "#10214a", pastilla: "#13285a", pastillaBorde: "#2b4685", plegada: "#173a7a", plegadaBorde: "#5598ff", etiqueta: "#eaf1ff" },
  };
  Redes.temaOscuro = () => document.body.classList.contains("tema-oscuro");
  Redes.paleta = () => (Redes.temaOscuro() ? PALETA.oscuro : PALETA.claro);

  // The colour of a cable (zone schema and mufa editor draw it the same way): the one saved in it, else the one of its size. Two cables between the same two mufas
  // with the same size would look alike: the 2nd, 3rd... of them take another colour, in the order of their id (`indice`), so they can be told apart.
  const COLOR_HILOS = { 144: "#e53935", 96: "#fb8c00", 72: "#1e88e5", 48: "#8e24aa", 24: "#43a047", 12: "#00acc1" };
  const COLORES_DISTINTOS = ["#e53935", "#fb8c00", "#8e24aa", "#00acc1", "#6d4c41", "#d81b60", "#546e7a", "#c0ca33"];
  Redes.colorCable = (c, indice = 0) => {
    const propio = /^#[0-9a-f]{6}$/i.test(c.color || "") && !/^#1f6feb$/i.test(c.color) ? c.color : null;
    const base = propio || COLOR_HILOS[c.hilos] || "#1f6feb";
    if (!indice) return base;
    const otros = COLORES_DISTINTOS.filter((x) => x.toLowerCase() !== base.toLowerCase());
    return otros[(indice - 1) % otros.length];
  };
  /** Of cables {id, hilos, a, b} (a, b: the ids of its two ends): for each one, its place among the ones with the same ends and size, and whether the ends have several sizes. */
  Redes.gemelos = (cables, extremos) => {
    const grupos = new Map(), pares = new Map(), salida = new Map();
    cables.slice().sort((x, y) => x.id - y.id).forEach((c) => {
      const [a, b] = extremos(c), par = a < b ? `${a}-${b}` : `${b}-${a}`;
      const n = (grupos.get(`${par}|${c.hilos}`) || 0);
      grupos.set(`${par}|${c.hilos}`, n + 1);
      if (!pares.has(par)) pares.set(par, []);
      pares.get(par).push(c);
      salida.set(c.id, { indice: n, par, juntos: 0, tamanos: false, posicion: pares.get(par).length - 1 });
    });
    salida.forEach((g) => { const l = pares.get(g.par); g.juntos = l.length; g.tamanos = new Set(l.map((x) => x.hilos)).size > 1; });
    return salida;
  };

  window.Redes = Redes;
  window.RedesVistas = window.RedesVistas || {};
})();
