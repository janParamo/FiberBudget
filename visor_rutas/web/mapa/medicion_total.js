/* Metraje final de las medidas del mapa, con las reglas de negocio (Python: visor_rutas/medicion.py).
 *
 * Al terminar una medida se pide api.medir_ruta(puntos, false): al instante, el metraje final con sus reservas, para la etiqueta de la medida en el mapa
 * («Medida 1: 410.5 m · final 520 m»). Ya no se pide el total del presupuesto (la llamada pesada): la medida muestra solo metros.
 * Cada medida lleva su estado en medida.calc = { medicion, error }. Este archivo no conoce visor.js: recibe lo que necesita en MedicionTotal.iniciar({...}).
 */
(function () {
  "use strict";
  let ctx = null;

  /** ctx: { api(): Api, metros(v, dec), cambio(medida) } */
  function iniciar(contexto) { ctx = contexto; }

  /** Pide el metraje final de la medida; la respuesta avisa con ctx.cambio(medida). */
  async function pedir(medida) {
    if (!ctx || !ctx.api()) return;
    const calc = medida.calc = { medicion: null, error: null };
    let r;
    try {
      r = await ctx.api().medir_ruta(medida.puntos.map((p) => [p.lat, p.lng]), false);
    } catch (e) {
      r = { ok: false, error: "Error al comunicarse con Python: " + e };
    }
    if (medida.calc !== calc) return;                     // the measure was recalculated or removed meanwhile
    if (r && r.ok) calc.medicion = r.medicion; else calc.error = (r && r.error) || "sin respuesta";
    ctx.cambio(medida);
  }

  /** Short text for the end-of-line label: " · final 523 m" (nothing until it arrives). */
  function textoCorto(medida) {
    const c = medida.calc;
    return c && c.medicion ? ` · final ${ctx.metros(c.medicion.metraje_final_m, 0)}` : "";
  }

  window.MedicionTotal = { iniciar, pedir, textoCorto };
})();
