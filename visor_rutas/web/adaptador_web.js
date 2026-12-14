/* Adaptador de la versión web: ofrece `window.pywebview.api.<método>(...)` (lo que el visor de escritorio llama) y manda cada llamada a POST /api/<método>.
 * Lo que en el escritorio era un diálogo de Windows o una ventana nativa lo resuelve aquí el navegador: descarga, pestañas, portapapeles y eventos del servidor.
 * Solo lo carga la página que sirve el servidor (visor_rutas/api_web.py); el visor de escritorio no lo usa. */
(function () {
  "use strict";
  window.FiberWeb = true;

  // ---------------------------------------------------------------- llamada al servidor
  function irAEntrar() { location.href = "/login?next=" + encodeURIComponent(location.pathname + location.search + location.hash); }

  const CUENTAN = new Set(["calcular", "calcular_con_ruta", "estimar_presupuesto", "generar_presupuesto", "masivas_iniciar"]);      // the calls that use the hourly queries to Google: the bar is refreshed after them

  async function llamar(metodo, args) {
    let r;
    try {
      r = await fetch("/api/" + encodeURIComponent(metodo), { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify({ args }) });
    } catch (e) {
      return { ok: false, error: "No se pudo conectar con el servidor" };
    }
    if (CUENTAN.has(metodo)) setTimeout(() => window.dispatchEvent(new Event("fb-consulta")), 300);
    if (r.status === 401) { irAEntrar(); return { ok: false, error: "Su sesión terminó: inicie sesión de nuevo" }; }
    let datos = null;
    try { datos = await r.json(); } catch (e) { /* not JSON */ }
    if (r.status === 403 && datos && datos.error === "cambiar_password") { location.href = "/cuenta"; return datos; }
    if (!datos || typeof datos !== "object") return { ok: false, error: "Respuesta no válida del servidor (" + r.status + ")" };
    if (!r.ok && datos.ok === undefined) datos.ok = false;
    return datos;
  }

  // ---------------------------------------------------------------- descargas (en lugar de «Guardar como…»)
  // El servidor guarda el archivo unos minutos y lo sirve en /descargas/<clave> como una descarga normal (Content-Disposition: attachment): el navegador la
  // pone en su lista de descargas. (Un archivo armado en la página con un blob no siempre llegaba a las descargas con una dirección http sin cifrar.)
  function irADescarga(url, nombre) {
    const a = document.createElement("a");
    a.href = url; a.download = nombre; a.style.display = "none";
    document.body.appendChild(a); a.click(); a.remove();
  }
  /** The answer of a server call that carries a file: the browser downloads it and the page gets {ok, ruta: name}. */
  function conDescarga(r) {
    if (r && r.ok && r.descarga) { irADescarga(r.descarga.url, r.descarga.nombre); return { ok: true, ruta: r.descarga.nombre }; }
    return r;
  }

  // ---------------------------------------------------------------- portapapeles: navigator.clipboard solo existe con HTTPS o localhost; si no, un textarea oculto y execCommand
  async function copiar(texto) {
    texto = String(texto);
    try {
      if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(texto); return { ok: true }; }
    } catch (e) { /* denied: the fallback below */ }
    try {
      const ta = document.createElement("textarea");
      ta.value = texto; ta.setAttribute("readonly", ""); ta.setAttribute("aria-hidden", "true");
      ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;padding:0;border:0;opacity:0;pointer-events:none";
      (document.activeElement && document.activeElement.closest && document.activeElement.closest("dialog,[role=dialog],.modal") || document.body).appendChild(ta);
      const antes = document.activeElement;
      ta.focus(); ta.select(); ta.setSelectionRange(0, texto.length);
      const ok = document.execCommand("copy");
      ta.remove();
      if (antes && antes.focus) antes.focus();
      return ok ? { ok: true } : { ok: false, error: "No se pudo copiar: el navegador no lo permite" };
    } catch (e) {
      return { ok: false, error: "No se pudo copiar: " + e };
    }
  }

  // ---------------------------------------------------------------- eventos de campo en tiempo real (en lugar de que Python los empuje a la ventana)
  let eventosCampo = null;
  function campoEscuchar() {
    if (eventosCampo) return Promise.resolve({ ok: true });
    eventosCampo = new EventSource("/visor/campo/eventos", { withCredentials: true });
    eventosCampo.onmessage = (e) => {
      try { if (window.CampoVisor && window.CampoVisor.evento) window.CampoVisor.evento(JSON.parse(e.data)); } catch (err) { /* ignore a bad notice */ }
    };
    eventosCampo.onerror = () => { if (eventosCampo && eventosCampo.readyState === 2) { eventosCampo = null; } };      // CLOSED: no permission or server down; the page can ask again
    return Promise.resolve({ ok: true });
  }
  function campoDetener() {
    if (eventosCampo) { eventosCampo.close(); eventosCampo = null; }
    return Promise.resolve({ ok: true });
  }

  // ---------------------------------------------------------------- ventanas aparte = pestañas del navegador
  const VENTANAS = { diagrama: "Diagrama Visio", mufa: "Mufa", esquema: "Esquema de zona" };
  function abrirVentana(tipo, p) {
    if (!VENTANAS[tipo]) return Promise.resolve({ ok: false, error: "Ventana desconocida" });
    p = p || {};
    const nombre = String(p.nombre || "").trim().slice(0, 200);
    if (!nombre) return Promise.resolve({ ok: false, error: "Falta el nombre de la mufa" });
    const q = new URLSearchParams({ ventana: tipo, nombre });
    let sufijo = "";
    if (tipo === "mufa" || tipo === "esquema") {
      const id = parseInt(p.id, 10);
      if (!Number.isFinite(id)) return Promise.resolve({ ok: false, error: tipo === "mufa" ? "Mufa no válida" : "Zona no válida" });
      q.set("id", String(id));
      if (tipo === "mufa") sufijo = " #" + id;
    } else {
      q.set("indice", /^\d+$/.test(String(p.indice || "0")) ? String(p.indice || "0") : "0");
      if (/^\d+$/.test(String(p.nodo_id || ""))) { q.set("nodo", String(parseInt(p.nodo_id, 10))); sufijo = " #" + parseInt(p.nodo_id, 10); }
    }
    if (tipo === "diagrama" && Array.isArray(p.archivos) && p.archivos.length) {              // the files of the diagram travel with the window: it shows them without searching the mufa by name again
      const simple = (v) => ["string", "number", "boolean"].includes(typeof v);                // only plain values (name, md5, page, path...), the long texts cut
      const ancla = (a) => (a && typeof a === "object" && ["x_cm", "y_cm", "ancho_cm", "alto_cm"].every((k) => Number.isFinite(a[k])) ? { x_cm: a.x_cm, y_cm: a.y_cm, ancho_cm: a.ancho_cm, alto_cm: a.alto_cm } : null);   // where the mufa is on the page: the ring of the diagram needs it
      q.set("archivos", JSON.stringify(p.archivos.slice(0, 30).map((f) => ({ ...Object.fromEntries(Object.entries(f).filter(([c, v]) => c !== "ancla" && simple(v)).map(([c, v]) => [c, typeof v === "string" ? v.slice(0, 200) : v])), ancla: ancla(f.ancla) }))));
    }
    const titulo = `${VENTANAS[tipo]} · ${nombre}${sufijo} – Fiber Budget`;
    q.set("t", titulo);
    const w = window.open("/#" + q.toString(), "fiber_" + titulo, "popup=yes,width=1100,height=820");
    if (!w) return Promise.resolve({ ok: false, error: "El navegador bloqueó la ventana: permita las ventanas emergentes de este sitio" });
    return Promise.resolve({ ok: true, ya_abierta: false });
  }

  const SOLO_ESCRITORIO = { ok: false, error: "En la versión web use «Descargar»: los archivos se bajan con el navegador" };

  // ---------------------------------------------------------------- el objeto api
  const propios = {
    copiar,
    campo_escuchar: campoEscuchar,
    campo_detener: campoDetener,
    abrir_ventana: abrirVentana,
    cerrar_ventana: () => { window.close(); return Promise.resolve({ ok: true }); },
    guardar_archivo: async (nombre, datos, tipo) => conDescarga(await llamar("preparar_descarga", [nombre, datos, tipo])),
    guardar_como: async (archivo, tipo) => conDescarga(await llamar("guardar_como", [archivo, tipo || "xlsx"])),
    abrir_excel: async (archivo) => { const r = conDescarga(await llamar("guardar_como", [archivo, "xlsx"])); return r.ok ? { ok: true } : r; },
    ticket_adjunto: async (kayakoId, adjuntoId) => conDescarga(await llamar("ticket_adjunto", [kayakoId, adjuntoId])),      // a file of a ticket of Kayako: the browser downloads it
    guardar_imagen: async (nombre, datos, tipo) => conDescarga(await llamar("guardar_imagen", [nombre, datos, tipo || "png"])),
    abrir_carpeta: () => Promise.resolve(SOLO_ESCRITORIO),
    pdf_abrir_carpeta: () => Promise.resolve(SOLO_ESCRITORIO),
    masivas_abrir_carpeta: () => Promise.resolve(SOLO_ESCRITORIO),
    pdf_elegir: () => Promise.resolve({ ok: false, error: "Con la versión web solo se pueden elegir los presupuestos de la lista" }),
  };

  window.pywebview = { api: new Proxy({}, { get: (_, nombre) => (typeof nombre !== "string" || nombre === "then" ? undefined : (propios[nombre] || ((...args) => llamar(nombre, args)))) }) };

  // ---------------------------------------------------------------- la página: lo que no aplica en la web, y la sesión
  function ajustarPagina() {
    const estilo = document.createElement("style");
    estilo.textContent = '[data-vista="configuracion"].menu-item, #vista-configuracion, [data-solo-escritorio], #vp-abrir-carpeta, [data-pdfx="elegir_archivos"], [data-pdfx="elegir_carpeta"], [data-pdfx="carpeta"] { display: none !important; }'
      + " .menu-sesion { display:flex; flex-direction:column; gap:4px; padding:6px 8px; font-size:12px; }"
      + " .menu-sesion a, .menu-sesion button { all: unset; cursor:pointer; padding:5px 8px; border-radius:6px; color: inherit; opacity:.85; }"
      + " .menu-sesion a, .menu-sesion button { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }"
      + " .menu-lateral.contraido .menu-sesion { display:none; }"
      + " .menu-lateral.contraido:hover .menu-sesion { display:flex; }"
      + " .menu-consumo { padding:4px 8px 6px; font-size:11px; opacity:.85; } .menu-consumo .barra { height:6px; border-radius:99px; background:rgba(127,127,127,.25); overflow:hidden; margin-top:4px; }"
      + " .menu-consumo .barra i { display:block; height:100%; width:0; background:#5fd38d; transition:width .4s; } .menu-consumo .barra i.alto { background:#e0b341; } .menu-consumo .barra i.lleno { background:#ff7b7b; }"
      + " .menu-lateral.contraido .menu-consumo { display:none; } .menu-lateral.contraido:hover .menu-consumo { display:block; }"
      + " .menu-sesion a:hover, .menu-sesion button:hover { background: rgba(127,127,127,.2); opacity:1; }";
    document.head.appendChild(estilo);
    const abrir = document.getElementById("vp-abrir-excel");                  // in the browser «open in Excel» is a download: edit it on the PC and upload it again
    if (abrir) { abrir.textContent = "Descargar para editar"; abrir.title = "Descarga el Excel. Edítelo en su PC y súbalo con «Subir Excel editado» para que el PDF salga con sus cambios"; }
    const pie = document.querySelector(".menu-pie");
    if (pie && !document.querySelector(".menu-sesion")) {
      const caja = document.createElement("div");
      caja.className = "menu-sesion";
      caja.innerHTML = '<div class="menu-consumo" id="menu-consumo" hidden title="Consultas a Google usadas en la última hora"><span id="menu-consumo-texto"></span><div class="barra"><i id="menu-consumo-relleno"></i></div></div>'
        + '<a href="/cuenta" data-navegar title="Mi contraseña y la verificación en dos pasos">Mi cuenta</a><button type="button" id="menu-salir" title="Cerrar la sesión">Cerrar sesión</button>';
      pie.appendChild(caja);
      caja.querySelector("#menu-salir").addEventListener("click", async () => {
        try { await fetch("/auth/logout", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: "{}" }); } catch (e) { /* the cookie dies anyway */ }
        location.href = "/login";
      });
    }
  }

  /** The bar of the queries to Google used in the last hour (menu): the server says how many it has counted; it is refreshed every half minute and when the window is back. */
  async function pintarConsumo() {
    const caja = document.getElementById("menu-consumo");
    if (!caja) return;
    let d = null;
    try { d = await (await fetch("/auth/consultas", { credentials: "same-origin" })).json(); } catch (e) { return; }
    if (!d || !d.ok || d.sin_limite) { caja.hidden = true; return; }
    const pct = Math.min(100, Math.round((d.usadas / d.limite) * 100));
    caja.hidden = false;
    document.getElementById("menu-consumo-texto").textContent = `Consultas ${d.usadas}/${d.limite} por hora`;
    const relleno = document.getElementById("menu-consumo-relleno");
    relleno.style.width = pct + "%"; relleno.className = pct >= 100 ? "lleno" : pct >= 80 ? "alto" : "";
  }

  document.addEventListener("DOMContentLoaded", () => {
    ajustarPagina();
    pintarConsumo(); setInterval(pintarConsumo, 30000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) pintarConsumo(); });
    window.addEventListener("fb-consulta", pintarConsumo);
    setTimeout(() => window.dispatchEvent(new Event("pywebviewready")), 0);
  });
})();
