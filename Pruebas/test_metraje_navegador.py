"""El metraje final (distancia + reservas, redondeado) también en el navegador, para verlo mientras se mide: la misma regla que
presupuesto.calcular_metraje_final, con los números de business_rules.yaml que da Api.reglas_metraje (mapa/metraje.js)."""
import asyncio
import json

import pytest

import main
from arnes_pagina import crear_api_prueba, hay_edge, pagina_edge
from presupuesto import calcular_metraje_final

CLAVES = ["safety_margin", "reserve_interval_m", "reserve_percent", "connection_reserve_m", "slack_per_endpoint_m", "metraje_multiplo_m"]
DISTANCIAS = [0, 1, 16.4, 67, 145, 299.9, 300, 300.1, 410.5, 1234.56, 5000]


def _reglas():
    return main.load_rules(main.settings.rules_path)


def test_reglas_metraje_gives_the_route_numbers_of_the_rules():
    r = crear_api_prueba().reglas_metraje()
    ruta = _reglas()["route"]
    assert r["ok"] is True and sorted(r["route"]) == sorted(CLAVES)
    assert r["route"] == {k: float(ruta.get(k) or 0) for k in CLAVES}


@pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")
def test_the_browser_final_length_matches_python():
    reglas = _reglas()
    esperado = [calcular_metraje_final(d, reglas) for d in DISTANCIAS]

    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar("window.Metraje && window.pywebview && window.pywebview.api", 20)
            await p.evaluar("Metraje.cargar(window.pywebview.api).then(() => { window.__listo = true; }); true")
            await p.esperar("window.__listo", 10)
            obtenido = await p.evaluar(f"{json.dumps(DISTANCIAS)}.map((d) => Metraje.final(d))")
            assert obtenido == esperado
            assert await p.errores() == []

    asyncio.run(recorrido())


@pytest.mark.skipif(not hay_edge(), reason="necesita Edge y la librería websockets")
def test_without_rules_the_final_length_is_null():
    async def recorrido():
        async with pagina_edge(1366, 768) as p:
            await p.esperar("window.Metraje && window.pywebview && window.pywebview.api", 20)
            await p.evaluar("window.__stubs.reglas_metraje = () => ({ok: false, error: 'x'}); "
                            "Metraje.cargar(window.pywebview.api).then(() => { window.__listo = true; }); true")
            await p.esperar("window.__listo", 10)
            assert await p.evaluar("Metraje.final(100)") is None
            assert await p.errores() == []

    asyncio.run(recorrido())
