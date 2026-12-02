/* Vista "Usuarios" del módulo de redes: lista, alta/edición con usuario y contraseña (administradores), resetear contraseña, desbloquear, desactivar /
 * reactivar (borrado lógico), historial de cada usuario y la auditoría (quién hizo qué y cuándo). */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const CAMPOS = ["nombre", "usuario", "password", "correo", "rol", "limite_consultas_hora", "persona_visor", "usuario_windows"];
  let limiteDefecto = 60, rolesConLimite = ["administrador", "editor", "lector", "guest", "prueba"];       // the server says (VISOR_RATE_LIMIT_PER_HOUR; the roles that have the limit)
  let lista = [];
  let puedeAdministrar = false;
  let esSuper = false;                  // the super administrator is the only one who creates, changes or deactivates administrators
  const ADMINISTRADORES = ["administrador", "super_administrador"];
  const puedeSobre = (u) => puedeAdministrar && (esSuper || !ADMINISTRADORES.includes(u.rol));
  let editando = null;              // user being edited (null = new)
  let conectado = false;

  const esc = (v) => Redes.esc(v);
  const estado = (texto, tipo) => Redes.estadoEn($("us-estado"), texto, tipo);

  async function cargar() {
    estado("Cargando usuarios…", "cargando");
    const r = await Redes.llamar("usuarios");
    if (!r.ok) { estado(r.error, "error"); $("us-filas").innerHTML = ""; return; }
    lista = r.usuarios;
    puedeAdministrar = !!r.puede_administrar;
    esSuper = !!r.es_super;
    limiteDefecto = r.limite_defecto || limiteDefecto;
    rolesConLimite = r.roles_con_limite || rolesConLimite;
    $("us-nuevo").hidden = !puedeAdministrar;
    $("us-auditoria").hidden = !puedeAdministrar;
    const yo = Redes.estado && Redes.estado.usuario;
    $("us-yo").textContent = yo ? `Usted: ${yo.nombre} (${Redes.ROLES[yo.rol] || yo.rol})` +
      (puedeAdministrar ? (esSuper ? "" : " · los administradores los gestiona el super administrador") : " · solo un administrador puede cambiar usuarios") : "";
    estado(`${lista.length} usuario${lista.length === 1 ? "" : "s"}`);
    pintar();
  }

  // the avatar: the initials over a colour that is always the same for the same name
  const iniciales = (nombre) => String(nombre || "?").trim().split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join("").toUpperCase() || "?";
  const tono = (nombre) => [...String(nombre || "")].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7);

  /** The queries-per-hour column: the person's own limit, the general one, or «sin límite» (the super administrator) / «—» (a role that does not make those queries). */
  function celdaLimite(u) {
    if (u.rol === "super_administrador") return '<span class="nota">sin límite</span>';
    if (!rolesConLimite.includes(u.rol)) return '<span class="nota">—</span>';
    return u.limite_consultas_hora ? `<b>${esc(u.limite_consultas_hora)}</b>` : `<span class="nota" title="El límite general">${esc(limiteDefecto)} (general)</span>`;
  }
  /** The limit field of the form only shows for the roles that have a limit. */
  function mostrarCampoLimite() {
    const aplica = rolesConLimite.includes($("us-rol").value);
    $("us-campo-limite").hidden = !aplica;
    $("us-limite_consultas_hora").placeholder = `general (${limiteDefecto})`;
    if (!aplica) $("us-limite_consultas_hora").value = "";
  }

  /** The MFA column: «activo», «pendiente» (its role requires it, not active yet), «no aplica», «requiere reenrolar» (the key changed) or «apagado» (MFA_HABILITADO=0). */
  function pastillaMfa(estado) {
    const texto = { activo: ["ok", "Activo", "Verificación en dos pasos activa"], pendiente: ["apagada", "Pendiente", "Su rol la exige y aún no la activa: la activará en su próximo ingreso"],
                    "requiere reenrolar": ["apagada", "Requiere reenrolar", "No se puede leer su secreto (cambió la clave de cifrado): use «Resetear MFA»"],
                    "no aplica": ["", "No aplica", "Su rol no la exige y no la activó"], apagado: ["", "Apagado", "MFA_HABILITADO=0 en este servidor"] }[estado];
    return texto ? `<span class="pastilla ${texto[0]}" title="${esc(texto[2])}">${esc(texto[1])}</span>` : "";
  }

  function pintar() {
    $("us-filas").innerHTML = lista.map((u) => `<tr class="${u.activo ? "" : "inactivo"}">
      <td><span class="us-persona"><span class="avatar" style="--tono:${tono(u.nombre)}" aria-hidden="true">${esc(iniciales(u.nombre))}</span><b>${esc(u.nombre)}</b></span></td>
      <td>${u.usuario ? esc(u.usuario) : '<span class="nota">sin acceso web</span>'}</td>
      <td><span class="rol rol-${esc(u.rol)}">${esc(Redes.ROLES[u.rol] || u.rol)}</span></td>
      <td>${esc(u.correo || "")}</td><td>${esc(u.persona_visor || "")}</td><td>${esc(u.usuario_windows || "")}</td>
      <td>${u.ultimo_acceso ? esc(Redes.fecha(u.ultimo_acceso)) : '<span class="nota">nunca</span>'}</td>
      <td>${celdaLimite(u)}</td>
      <td>${pastillaMfa(u.mfa)}</td>
      <td>${u.activo ? '<span class="pastilla ok">Activo</span>' : `<span class="pastilla apagada">Desactivado</span> <span class="nota">${esc(Redes.fecha(u.borrado_en))}</span>`}
        ${u.bloqueado ? '<span class="pastilla apagada" title="Demasiados intentos con contraseña mala">Bloqueado</span>' : ""}${u.cambiar_password ? ' <span class="nota" title="Debe elegir una contraseña nueva al entrar">cambiar contraseña</span>' : ""}</td>
      <td class="acciones">${puedeSobre(u) ? `
        <button type="button" class="btn-icono" data-us-editar="${u.id}" title="Editar datos"><svg><use href="#i-lapiz"/></svg></button>
        <button type="button" class="btn-icono" data-us-historial="${u.id}" title="Historial de cambios"><svg><use href="#i-reloj"/></svg></button>
        ${u.usuario && u.activo ? `<button type="button" class="btn btn-chico" data-us-reset="${u.id}" title="Pone una contraseña temporal: la persona la cambia al entrar">Resetear contraseña</button>` : ""}
        ${u.bloqueado ? `<button type="button" class="btn btn-chico" data-us-desbloquear="${u.id}">Desbloquear</button>` : ""}
        ${u.usuario && (u.mfa === "activo" || u.mfa === "requiere reenrolar") ? `<button type="button" class="btn btn-chico" data-us-resetmfa="${u.id}" title="Borra su secreto y sus códigos de recuperación: tendrá que activar MFA de nuevo">Resetear MFA</button>` : ""}
        <button type="button" class="btn btn-chico" data-us-estado="${u.id}">${u.activo ? "Desactivar" : "Reactivar"}</button>
        ${u.activo ? "" : `<button type="button" class="btn btn-chico peligro" data-us-eliminar="${u.id}" title="Borra a la persona para siempre (solo si no tiene registros propios)">Eliminar</button>`}` : ""}</td>
    </tr>`).join("") || `<tr><td colspan="11" class="vacio">Sin usuarios</td></tr>`;
  }

  function abrirFormulario(usuario) {
    editando = usuario || null;
    $("us-modal-titulo").textContent = usuario ? `Editar usuario: ${usuario.nombre}` : "Nuevo usuario";
    CAMPOS.forEach((k) => { $("us-" + k).value = (usuario && usuario[k]) || (k === "rol" ? "lector" : ""); });
    $("us-campo-password").hidden = !!usuario;                      // the first password is given when the person is created; later, «Resetear contraseña»
    mostrarCampoLimite();
    [...$("us-rol").options].forEach((o) => { o.disabled = !esSuper && ADMINISTRADORES.includes(o.value); });          // an administrator cannot make administrators
    Redes.marcarErrores("us-", CAMPOS, null);
    Redes.estadoEn($("us-form-estado"), "");
    $("modal-usuario").hidden = false;
    $("us-nombre").focus();
  }
  function cerrarFormulario() { $("modal-usuario").hidden = true; editando = null; }

  async function guardar(ev) {
    ev.preventDefault();
    const datos = {};
    CAMPOS.forEach((k) => { datos[k] = $("us-" + k).value; });
    if (editando) { delete datos.password; Object.assign(datos, { id: editando.id, version: editando.version }); }
    else if (!datos.password) delete datos.password;
    Redes.marcarErrores("us-", CAMPOS, null);
    Redes.estadoEn($("us-form-estado"), "Guardando…", "cargando");
    $("us-guardar").disabled = true;
    const r = await Redes.llamar("guardar_usuario", { datos });
    $("us-guardar").disabled = false;
    if (!r.ok) {
      Redes.marcarErrores("us-", CAMPOS, r.errores);
      Redes.estadoEn($("us-form-estado"), r.conflicto ? `${r.error} Cierre y presione Recargar.` : r.error, "error");
      return;
    }
    cerrarFormulario();
    await cargar();
    estado(`Usuario ${r.usuario.nombre} guardado`, "ok");
    if (Redes.estado && r.usuario.id === Redes.estado.usuario.id) Redes.iniciar(Redes.api);   // my own role changed
  }

  async function cambiarEstado(usuario) {
    const activar = !usuario.activo;
    const ok = await Redes.confirmar(activar ? `¿Reactivar a ${usuario.nombre}?`
      : `¿Desactivar a ${usuario.nombre}? No podrá usar el módulo de redes hasta que lo reactive (no se borra nada).`,
    activar ? "Reactivar" : "Desactivar");
    if (!ok) return;
    const r = await Redes.llamar("estado_usuario", { id: usuario.id, version: usuario.version, activo: activar });
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    estado(`${usuario.nombre} ${activar ? "reactivado" : "desactivado"}`, "ok");
  }

  async function resetear(usuario) {
    const ok = await Redes.confirmar(`¿Resetear la contraseña de ${usuario.nombre}? Se le pone una contraseña temporal, se cierran sus sesiones y deberá elegir una nueva al entrar.`, "Resetear");
    if (!ok) return;
    const r = await Redes.llamar("resetear_password_usuario", { id: usuario.id });
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    // shown once: the administrator gives it to the person
    window.prompt(`Contraseña temporal de ${usuario.nombre} (cópiela y entréguela; no se vuelve a mostrar):`, r.password_temporal || "");
    estado(`Contraseña de ${usuario.nombre} reseteada`, "ok");
  }

  async function eliminar(usuario) {
    const ok = await Redes.confirmar(`¿Eliminar a ${usuario.nombre}? Deja de aparecer en la lista y no podrá entrar. Lo que hizo (proyectos, cambios, puntos de campo…) se conserva con su nombre. No se puede deshacer.`, "Eliminar");
    if (!ok) return;
    const r = await Redes.llamar("eliminar_usuario", { id: usuario.id });
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    estado(r.conserva_registros ? `${usuario.nombre} eliminado: sus registros conservan su nombre` : `${usuario.nombre} eliminado`, "ok");
  }

  async function resetearMfa(usuario) {
    const ok = await Redes.confirmar(`¿Resetear el MFA de ${usuario.nombre}? Se borran su secreto y sus códigos de recuperación y se cierran sus sesiones. Si su rol lo exige, deberá activarlo de nuevo en su próximo ingreso.`, "Resetear MFA");
    if (!ok) return;
    const r = await Redes.llamar("resetear_mfa_usuario", { id: usuario.id });
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    estado(`MFA de ${usuario.nombre} reseteado`, "ok");
  }

  async function desbloquear(usuario) {
    const r = await Redes.llamar("desbloquear_usuario", { id: usuario.id });
    if (!r.ok) { estado(r.error, "error"); return; }
    await cargar();
    estado(`${usuario.nombre} desbloqueado`, "ok");
  }

  const aud = { filas: [] };
  async function auditoria() {
    $("modal-auditoria").hidden = false;
    Redes.estadoEn($("aud-estado"), "Cargando…", "cargando");
    const r = await Redes.llamar("auditoria", { limite: 300, accion: $("aud-accion").value || null, usuario_id: Number($("aud-usuario").value) || null });
    if (!r.ok) { Redes.estadoEn($("aud-estado"), r.error, "error"); return; }
    const accion = $("aud-accion").value, quien = $("aud-usuario").value;
    $("aud-accion").innerHTML = '<option value="">Todo</option>' + r.acciones.map((a) => `<option value="${esc(a)}" ${a === accion ? "selected" : ""}>${esc(a.replace(/_/g, " "))}</option>`).join("");
    $("aud-usuario").innerHTML = '<option value="">Todos</option>' + lista.filter((u) => u.usuario).map((u) => `<option value="${u.id}" ${String(u.id) === quien ? "selected" : ""}>${esc(u.usuario)}</option>`).join("");
    const detalle = (d) => esc(Object.entries(d || {}).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · "));
    $("aud-filas").innerHTML = r.auditoria.map((f) => `<tr><td>${esc(Redes.fecha(f.creado_en))}</td><td>${esc(f.usuario || "—")}</td><td>${esc(String(f.accion).replace(/_/g, " "))}</td><td>${detalle(f.detalle)}</td><td>${esc(f.ip || "")}</td></tr>`).join("")
      || '<tr><td colspan="5" class="vacio">Sin registros</td></tr>';
    Redes.estadoEn($("aud-estado"), `${r.auditoria.length} registro${r.auditoria.length === 1 ? "" : "s"} (los más recientes primero)`);
  }

  async function historial(usuario) {
    const r = await Redes.llamar("historial_usuario", { id: usuario.id });
    if (!r.ok) { estado(r.error, "error"); return; }
    Redes.mostrarHistorial(`Historial: ${usuario.nombre}`, r.historial);
  }

  function conectar() {
    if (conectado) return;
    conectado = true;
    $("us-recargar").addEventListener("click", cargar);
    $("us-nuevo").addEventListener("click", () => abrirFormulario(null));
    $("us-form").addEventListener("submit", guardar);
    $("us-rol").addEventListener("change", mostrarCampoLimite);
    $("us-auditoria").addEventListener("click", auditoria);
    $("aud-accion").addEventListener("change", auditoria);
    $("aud-usuario").addEventListener("change", auditoria);
    $("aud-cerrar").addEventListener("click", () => { $("modal-auditoria").hidden = true; });
    $("modal-auditoria").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); $("modal-auditoria").hidden = true; } });
    $("us-cancelar").addEventListener("click", cerrarFormulario);
    $("us-cerrar").addEventListener("click", cerrarFormulario);
    $("modal-usuario").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); cerrarFormulario(); } });
    $("us-filas").addEventListener("click", (e) => {
      const boton = e.target.closest("[data-us-editar], [data-us-historial], [data-us-estado], [data-us-reset], [data-us-desbloquear], [data-us-resetmfa], [data-us-eliminar]");
      if (!boton) return;
      const id = Number(boton.dataset.usEditar || boton.dataset.usHistorial || boton.dataset.usEstado || boton.dataset.usReset || boton.dataset.usDesbloquear || boton.dataset.usResetmfa || boton.dataset.usEliminar);
      const usuario = lista.find((u) => u.id === id);
      if (!usuario) return;
      if (boton.dataset.usEditar) abrirFormulario(usuario);
      else if (boton.dataset.usHistorial) historial(usuario);
      else if (boton.dataset.usReset) resetear(usuario);
      else if (boton.dataset.usDesbloquear) desbloquear(usuario);
      else if (boton.dataset.usResetmfa) resetearMfa(usuario);
      else if (boton.dataset.usEliminar) eliminar(usuario);
      else cambiarEstado(usuario);
    });
  }

  window.RedesVistas = window.RedesVistas || {};
  window.RedesVistas.usuarios = { mostrar() { conectar(); cargar(); } };
})();
