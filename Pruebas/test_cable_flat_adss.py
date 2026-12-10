"""Cable choice (rule of 2026-12-09): up to 200 m of final fibre the Flat 6H-12H cable (the template's ADSS rows are renamed to the Flat ones, S staples), above 200 m or
above 100 Mbps the ADSS 24H-48H (no S staples). The metres are round tens."""
import tempfile
from pathlib import Path

from openpyxl import load_workbook

import main
from excel_generator import generar_excel
from presupuesto import calcular_materiales, calcular_metraje_final, calcular_presupuesto

RAIZ = Path(__file__).resolve().parent.parent
RUTA = [(12.13, -86.25), (12.14, -86.25)]
FLAT_MO = "Instalacion de Fibra Optica Aerea ADSS-FLAT/FTTH (6H - 12H)"
FLAT_MAT = "FIBRA OPTICA 12 Hilos ADSS Flat SingleMode Span 100 m"
ADSS_MO = "Instalacion de Fibra Optica Area ADSS (24H - 48H)"
ADSS_MAT = "FIBRA OPTICA 24 Hilos ADSS SingleMode Span 150 m"


def _excel(distancia_m, ancho="10 Mbps"):
    reglas = main.load_rules(RAIZ / "business_rules.yaml")
    cant = calcular_presupuesto(distancia_m, RUTA, reglas, bandwidth=ancho, existing_poles=2)
    final = calcular_metraje_final(distancia_m, reglas)
    cable = calcular_materiales(final, 2, reglas, existing_poles=2, bandwidth=ancho)["cable_key"]
    datos = {"budget_id": "a", "ticket_id": "T", "client_name": "X", "raw_comment": "", "quantities": cant, "materials": {}, "route_fields": {},
             "hardware": main.hardware_fibra(reglas, cable, False), "relabel": main.relabel_fibra(reglas, cable)}
    hoja = load_workbook(generar_excel(datos, reglas, RAIZ / "templates" / "Plantilla.xlsx", Path(tempfile.mkdtemp())).path)["Presupuesto"]
    return cable, final, hoja


def _fila(hoja, etiqueta):
    return next(r for r in range(1, hoja.max_row + 1) if hoja.cell(r, 5).value == etiqueta)


def test_short_route_is_flat_with_s_staples_and_the_same_hardware_as_adss():
    cable, final, hoja = _excel(100)
    assert cable == "flat" and final == 200                                    # 100 m + 60 m of reserve + 35 m = 195 -> 200 (200 is still Flat)
    assert hoja["E12"].value == FLAT_MO and hoja["G12"].value == 200 and hoja["E34"].value == FLAT_MAT
    etiquetas = {hoja.cell(r, 5).value for r in range(1, hoja.max_row + 1)}
    assert ADSS_MO not in etiquetas and ADSS_MAT not in etiquetas
    assert hoja[f"G{_fila(hoja, 'Grapa Metalica en S')}"].value == "=(G19+G20+G21)*2"            # twice the poles used
    for etiqueta in ("Clevis tipo D Chico", 'Cinta Band It 3/4" (50mts)', "Hebilla Band It 3/4", "Preformada Punto Verde ADSS 11.7 mm / 12.8 mm"):
        assert str(hoja[f"G{_fila(hoja, etiqueta)}"].value).startswith("="), etiqueta           # like ADSS: the template's own formulas stay


def test_long_route_is_adss_without_s_staples():
    cable, final, hoja = _excel(1000)
    assert cable == "adss" and final % 10 == 0
    assert hoja["E12"].value == ADSS_MO and hoja["G12"].value == int(final) and hoja["E34"].value == ADSS_MAT
    assert hoja[f"G{_fila(hoja, 'Grapa Metalica en S')}"].value == 0
    assert str(hoja[f"G{_fila(hoja, 'Hebilla Band It 3/4')}"].value).startswith("=")           # the template's own formula stays


def test_more_than_100_mbps_is_adss_even_on_a_short_route():
    cable, _, hoja = _excel(100, "150 Mbps")
    assert cable == "adss" and hoja["E12"].value == ADSS_MO
    assert _excel(100, "100 Mbps")[0] == "flat"
