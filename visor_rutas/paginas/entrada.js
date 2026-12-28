/* Lo común de las pantallas de entrada de Fiber Budget (login, olvido, verificación en dos pasos, Mi cuenta).
   Público: se sirve en /auth/entrada.js y cada pantalla lo carga con defer. Expone window.Entrada:
   - ponerOjos(raiz): un botón «ojo» en cada campo de contraseña para verla u ocultarla (no en los de código, que se ven con asteriscos a propósito);
   - ocultar(input): vuelve a esconder la contraseña (y su ojo), p. ej. después de un intento fallido;
   - textoPie(protocolo, mfa): el pie de seguridad, que dice la verdad: «Conexión cifrada» solo por https, y la verificación en dos pasos solo si está
     encendida en el servidor (data-mfa del <body>, que pone web_auth.py). */
(function () {
  "use strict";
  const SVG = (trazos) => `<svg class="fb-ico" viewBox="0 0 24 24" aria-hidden="true">${trazos}</svg>`;
  const OJO = SVG('<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>');
  const OJO_TACHADO = SVG('<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/>'
    + '<path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>');
  const ESCUDO = '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>';
  const ESCUDO_OK = SVG(ESCUDO + '<path d="m9 12 2 2 4-4"/>');
  const ESCUDO_AVISO = SVG(ESCUDO + '<path d="M12 8v4"/><path d="M12 16h.01"/>');

  function textoPie(protocolo, mfa) {
    const cifrada = protocolo === "https:";
    const texto = (cifrada ? "Conexión cifrada" : "Red interna de IDEAY") + (mfa ? " · Verificación en dos pasos activa" : "");
    return { texto, cifrada };
  }

  function ponerOjo(campo, input) {
    const boton = document.createElement("button");
    boton.type = "button";
    boton.className = "ojo";
    const pintar = () => {
      const visible = input.type === "text";
      boton.title = visible ? "Ocultar contraseña" : "Mostrar contraseña";
      boton.setAttribute("aria-label", boton.title);
      boton.innerHTML = visible ? OJO_TACHADO : OJO;
    };
    boton.addEventListener("click", () => { input.type = input.type === "password" ? "text" : "password"; pintar(); input.focus(); });
    pintar();
    input._pintarOjo = pintar;
    // a field inside its <label> would take the eye's text as its name for a screen reader: it is named by what it asks for
    if (campo.tagName === "LABEL" && !input.hasAttribute("aria-label") && input.placeholder) input.setAttribute("aria-label", input.placeholder);
    campo.appendChild(boton);
  }

  function ponerOjos(raiz) {
    (raiz || document).querySelectorAll(".campo").forEach((campo) => {
      const input = campo.querySelector("input[type=password]:not(.codigo)");
      if (input && !campo.querySelector(".ojo")) ponerOjo(campo, input);
    });
  }

  function pintarPies() {
    const { texto, cifrada } = textoPie(location.protocol, document.body.dataset.mfa === "1");
    document.querySelectorAll(".pie-seguridad").forEach((pie) => {
      pie.classList.toggle("abierta", !cifrada);
      pie.innerHTML = (cifrada ? ESCUDO_OK : ESCUDO_AVISO) + "<span></span>";
      pie.querySelector("span").textContent = texto;
    });
  }

  function ocultar(input) {
    if (!input) return;
    if (input.type === "text" && input._pintarOjo) { input.type = "password"; input._pintarOjo(); }
  }

  window.Entrada = { textoPie, ponerOjos, ocultar };
  const arrancar = () => { ponerOjos(); pintarPies(); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", arrancar); else arrancar();
})();
