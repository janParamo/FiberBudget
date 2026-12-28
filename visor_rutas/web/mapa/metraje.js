/* Metraje final en el navegador: la misma regla que presupuesto.calcular_metraje_final (y redondear_metraje), para verlo mientras se mide sin esperar
 * a Python. Los números (route de business_rules.yaml) los da api.reglas_metraje() una vez; sin ellos, final() da null y el visor muestra solo el total.
 *
 *   Metraje.cargar(api) -> Promise      Metraje.final(distanciaM) -> metros | null
 */
(function () {
  "use strict";

  let reglas = null;

  async function cargar(api) {
    try {
      const r = api && api.reglas_metraje ? await api.reglas_metraje() : null;
      reglas = r && r.ok && r.route ? r.route : null;
    } catch (e) { reglas = null; }
  }

  const redondear6 = (x) => Math.round(x * 1e6) / 1e6;

  function final(distancia) {
    if (!reglas || !Number.isFinite(distancia)) return null;
    const d = Math.max(0, distancia);
    const intervalo = reglas.reserve_interval_m, porcentaje = reglas.reserve_percent;
    const periodica = intervalo > 0 && porcentaje > 0 ? Math.ceil(d / intervalo) * intervalo * porcentaje : 0;
    const total = redondear6(d * (1 + reglas.safety_margin) + periodica + reglas.connection_reserve_m + 2 * reglas.slack_per_endpoint_m);
    const multiplo = reglas.metraje_multiplo_m;
    return multiplo > 0 ? Math.ceil(redondear6(total / multiplo)) * multiplo : total;
  }

  window.Metraje = { cargar, final };
})();
