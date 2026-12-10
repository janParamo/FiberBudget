import pytest
import yaml
from pathlib import Path

from presupuesto import (calcular_equipos, calcular_materiales, calcular_metraje_final, redondear_metraje,
                         calcular_presupuesto, count_new_poles_by_gaps, count_turns,
                         seleccionar_tecnologia)

ROUTE_LABEL = "Instalacion de Fibra Optica Aerea ADSS-FLAT/FTTH (6H - 12H)"
NEW_POLE_LABEL = "Instalacion de poste metalico tipo tuvo 8 mt."
EXISTING_POLE_LABEL = "Instalacion de herraje en poste existente"
ACCESS_SPLICE_LABEL = "Empalme de Fibra Optica Red de Acceso, Ultima Milla"
ODF_LABEL = "Instalacion de Caja Terminal / ODF"
VISIT_LABEL = "Visita Técnica (Certificación de FO existente cuantificación de obra)"
MANUAL_LABEL = "Sangria de Cable o Buffer"

RULES = {
    "route": {"aerial_install_row_label": ROUTE_LABEL, "safety_margin": 0.10,
              "slack_per_endpoint_m": 10},
    "poles": {"new_pole_row_label": NEW_POLE_LABEL, "existing_pole_row_label": EXISTING_POLE_LABEL,
              "spacing_m": 40, "corner_angle_deg": 35, "extra_poles_per_corner": 1,
              "existing_pole_search_buffer_m": 15},
    "splice": {"backbone_splice_row_label": "Backbone", "access_splice_row_label": ACCESS_SPLICE_LABEL,
                "mufa_intervention_row_label": "Mufa existente", "new_mufa_row_label": "Mufa nueva"},
    "odf": {"odf_row_label": ODF_LABEL, "corporate_service_values": ["corporativo", "corporate"],
            "corporate_bandwidth_threshold": 10},
    "technical_visit": {"visit_row_label": VISIT_LABEL},
    "manual_zero_row_labels": [MANUAL_LABEL],
}
STRAIGHT = [(12.0, -86.0), (12.001, -86.0), (12.002, -86.0)]
L_SHAPE = [(12.0, -86.0), (12.001, -86.0), (12.001, -85.999)]   # 90-degree corner


def test_quantities_are_keyed_by_template_labels():
    quantities = calcular_presupuesto(100, STRAIGHT, RULES, existing_poles=1)
    assert quantities[ROUTE_LABEL] == 130
    assert quantities[EXISTING_POLE_LABEL] == 1
    assert quantities[NEW_POLE_LABEL] == 2   # 100 m route / 40 m spacing = 3 poles, 1 exists
    assert quantities[ACCESS_SPLICE_LABEL] == 1
    assert quantities[VISIT_LABEL] == 0   # technical visit is not budgeted


def test_new_mufa_gets_two_sangrias_and_no_intervention():
    rules = {**RULES, "splice": {**RULES["splice"], "sangria_row_label": MANUAL_LABEL,
                                 "sangrias_per_new_mufa": 2}}
    reserve = calcular_presupuesto(100, STRAIGHT, rules, connection_is_reserve=True, mufa_count=0)
    mufa = calcular_presupuesto(100, STRAIGHT, rules, connection_is_mufa=True)
    assert (reserve["Mufa nueva"], reserve["Mufa existente"], reserve[MANUAL_LABEL]) == (1, 0, 2)
    assert (mufa["Mufa nueva"], mufa["Mufa existente"], mufa[MANUAL_LABEL]) == (0, 1, 0)


def test_short_route_reserve_matches_business_rules():
    """55 m from Directions + 35 m connection reserve + 20% of one full 300 m block."""
    rules = {"route": {"reserve_interval_m": 300, "reserve_percent": 0.20, "connection_reserve_m": 35}}
    assert calcular_metraje_final(55, rules) == 150


def test_corner_adds_pole():
    quantities = calcular_presupuesto(100, L_SHAPE, RULES, existing_poles=1)
    assert quantities[NEW_POLE_LABEL] == 3


def test_float_noise_does_not_add_extra_meter():
    assert calcular_presupuesto(1850, STRAIGHT, RULES)[ROUTE_LABEL] == 2055   # not 2056


def test_odf_is_corporate_for_matching_service_or_high_bandwidth():
    residential_high_bandwidth = calcular_presupuesto(
        100, STRAIGHT, RULES, service_type="residencial", bandwidth="100 Mbps")
    residential_low_bandwidth = calcular_presupuesto(
        100, STRAIGHT, RULES, service_type="residencial", bandwidth="10 Mbps")
    corporate_service = calcular_presupuesto(
        100, STRAIGHT, RULES, service_type="Corporativo", bandwidth="1 Mbps")
    assert residential_high_bandwidth[ODF_LABEL] == 1
    assert residential_low_bandwidth[ODF_LABEL] == 0
    assert corporate_service[ODF_LABEL] == 1


def test_manual_rows_are_explicitly_zero():
    quantities = calcular_presupuesto(100, STRAIGHT, RULES)
    assert MANUAL_LABEL in quantities
    assert quantities[MANUAL_LABEL] == 0


def test_production_rule_uses_50m_spacing_and_existing_poles_are_not_new():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    quantities = calcular_presupuesto(100, STRAIGHT, production_rules, existing_poles=1)
    assert production_rules["poles"]["spacing_m"] == 50
    assert quantities[production_rules["poles"]["existing_pole_row_label"]] == 1
    assert quantities[production_rules["poles"]["new_pole_row_label"]] == 1


def test_poles_ignore_coiled_reserve():
    """UHM-782-84959: 55 m route (150 m with reserves) already covered by poles at 0, 16.7 and 45.6 m."""
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    quantities = calcular_presupuesto(55, STRAIGHT, production_rules,
                                      existing_pole_positions_m=[0.0, 16.72, 45.56])
    assert quantities[production_rules["route"]["aerial_install_row_label"]] == 150      # up to 200 m: Flat 6H-12H (the template row is renamed in main.py)
    assert production_rules["route"]["adss_install_row_label"] not in quantities
    assert quantities[production_rules["poles"]["new_pole_row_label"]] == 0
    assert quantities[production_rules["poles"]["existing_pole_row_label"]] == 3


def test_reserve_is_added_every_300m():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    quantities = calcular_presupuesto(18000, STRAIGHT, production_rules)
    assert ROUTE_LABEL not in quantities
    assert quantities[production_rules["route"]["adss_install_row_label"]] == 21640      # the final metres go up to a multiple of 10


def test_reserve_uses_ceil_at_boundary_and_partial_segment():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    assert calcular_metraje_final(300, production_rules) == 400
    assert calcular_metraje_final(301, production_rules) == 460


def test_materials_use_adss_hardware_for_long_routes():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    materials = calcular_materiales(18000, 20, production_rules)
    assert materials["cable_type"] == "ADSS 24 hilos"
    assert materials["quantities"]["Clevis tipo D Chico"] == 20
    assert materials["quantities"]['Cinta Band It 3/4" (50mts)'] == 20
    assert materials["quantities"]["Hebilla Band It 3/4"] == 20
    assert materials["quantities"]["Grapa Metalica en S"] == 0       # the ADSS cable has no S staples
    assert materials["quantities"]["Grapa p/ cable fibra FTTH"] == 0
    assert materials["quantities"]["Preformada Punto Verde ADSS 11.7 mm / 12.8 mm"] == 40      # twice the buckles


def test_hardware_internal_count_is_per_pole_and_the_green_preformed_is_twice_the_buckle():
    """2026-10-23: clevis, band and buckle = one per pole of the route (cable.hardware_poles: all, as the template's own formulas do); the green
    preformed = twice the buckle. "existing" counts only the poles that already stand."""
    production_rules = _production_rules()
    materials = calcular_materiales(500, 18, production_rules, existing_poles=10)          # 10 existing + 8 new
    q = materials["quantities"]
    assert (q["Clevis tipo D Chico"], q['Cinta Band It 3/4" (50mts)'], q["Hebilla Band It 3/4"]) == (18, 18, 18)
    assert q["Preformada Punto Verde ADSS 11.7 mm / 12.8 mm"] == 36 and q["Grapa Metalica en S"] == 0
    assert materials["cable_type"] == "ADSS 24 hilos"                                      # above 200 m
    production_rules["cable"]["hardware_poles"] = "existing"
    assert calcular_materiales(500, 18, production_rules, existing_poles=10)["quantities"]["Hebilla Band It 3/4"] == 10


def test_only_gpon_and_only_adss_can_be_switched_off():
    rules = _production_rules()
    assert seleccionar_tecnologia("500 Mbps", "gpon", "", rules) == ("gpon", "request")                          # Fibra Metro is back (2026-11-17)
    rules["equipment"]["solo_gpon"] = True                                                                        # the old switch still forces GPON
    assert seleccionar_tecnologia("500 Mbps", "metro", "Instalar por Metro", rules) == ("gpon", "solo_gpon")
    rules["cable"]["solo_adss"] = True
    assert calcular_materiales(100, 5, rules)["cable_key"] == "adss"                       # solo_adss: always ADSS
    rules["equipment"]["solo_gpon"] = False
    rules["cable"]["solo_adss"] = False
    assert seleccionar_tecnologia("500 Mbps", None, "", rules) == ("metro", "bandwidth")
    assert calcular_materiales(100, 5, rules)["cable_key"] == "flat" and calcular_materiales(1000, 5, rules)["cable_key"] == "adss"
    assert calcular_materiales(200, 5, rules)["cable_key"] == "flat" and calcular_materiales(210, 5, rules)["cable_key"] == "adss"
    assert calcular_materiales(100, 5, rules, bandwidth="100 Mbps")["cable_key"] == "flat"       # above 100 Mbps it is ADSS, not at 100
    assert calcular_materiales(100, 5, rules, bandwidth="150 Mbps")["cable_key"] == "adss"


def test_final_metres_are_round_tens_never_decimals():
    rules = _production_rules()
    assert [redondear_metraje(m, rules) for m in (16, 17.2, 19, 20, 67, 145, 150.1, 0)] == [20, 20, 20, 20, 70, 150, 160, 0]
    rules["route"]["metraje_multiplo_m"] = 0
    assert redondear_metraje(67.5, rules) == 67.5                                          # without the rule they are left as they are


def test_materials_use_flat_grasps_for_short_routes():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    materials = calcular_materiales(150, 8, production_rules)
    assert materials["cable_type"] == "Flat"
    # Flat: the S staples (twice per pole) and, like ADSS, the clevis, band, buckle and green preformed.
    assert materials["quantities"]["Grapa Metalica en S"] == 16
    assert materials["quantities"]["Hebilla Band It 3/4"] == 8
    assert materials["quantities"]["Preformada Punto Verde ADSS 11.7 mm / 12.8 mm"] == 16


def test_fixed_events_scale_by_route_mufas_and_new_connection():
    rules_path = Path(__file__).parents[1] / "business_rules.yaml"
    production_rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    quantities = calcular_presupuesto(
        150,
        STRAIGHT,
        production_rules,
        mufa_count=3,
        new_connections=1,
    )
    # Matches the manual budget for UHM-782-84959 (MUFA REBECA -> KAREN BERMUDEZ -> CACIQUE).
    assert quantities["Intervencion de Mufa Existente"] == 3
    assert quantities["Empalme de fibra optica cables de Red Backbone (core/troncal)"] == 3
    assert quantities["Empalme de Fibra Optica Red de Acceso, Ultima Milla"] == 1
    assert quantities["Instalacion de Caja Terminal / ODF"] == 1
    assert quantities["Rotulacion de Cable de fibra en mufas y ODF"] == 3
    assert quantities["Caracterizacion de la fibra optica  - Pruebas de OTDR y VFL"] == 1


def _production_rules():
    return yaml.safe_load((Path(__file__).parents[1] / "business_rules.yaml").read_text(encoding="utf-8"))


def _reglas_con_eleccion_de_tecnologia():
    """The production rules with the choice of technology on (equipment.solo_gpon off): the mechanism of the tests below."""
    reglas = _production_rules()
    reglas["equipment"]["solo_gpon"] = False
    return reglas


@pytest.mark.parametrize("bandwidth, technology, comment, expected", [
    ("100 Mbps", None, "", ("gpon", "bandwidth")),             # 100 is not above 100
    ("200 Mbps", None, "", ("metro", "bandwidth")),
    ("200 Mbps", None, "Cliente corporativo pide GPON", ("gpon", "comment")),
    ("50 Mbps", None, "Instalar por Metro Ethernet", ("metro", "comment")),
    ("200 Mbps", None, "Cotizar gpon y metro", ("metro", "bandwidth")),   # ambiguous comment
    ("50 Mbps", None, "Reserva a 120 metros del poste", ("gpon", "bandwidth")),  # "metros" is distance
    ("50 Mbps", "metro", "pide gpon", ("metro", "request")),   # request field wins
])
def test_technology_selection(bandwidth, technology, comment, expected):
    assert seleccionar_tecnologia(bandwidth, technology, comment, _reglas_con_eleccion_de_tecnologia()) == expected


def test_equipment_kits_and_odf():
    rules = _production_rules()
    gpon = calcular_equipos("gpon", None, rules)
    metro = calcular_equipos("metro", 24, rules)
    assert gpon == {"Huawei HG8310M Gpon": 1, "PATCH CORD SC-SC SM (SINGLE MODE) UPC SIMPLEX 3MTS": 1,
                    "PATCH CORD CAT6 7FT": 1, "HAP AC³ WITH ROUTER/RBD53IG-5HACD2HND": 1, "ODF 2 Hilos": 1}
    assert metro == {"SFS-7020-WA-SC-DD": 1, "SFS-7020-WB-SC-DD": 1, "FMC-1001S": 2,
                     "HAP AC³ WITH ROUTER/RBD53IG-5HACD2HND": 1, "ODF 2 Hilos": 1,
                     "Odf Rack 24 Acopladores": 1}


def test_new_poles_fill_gaps_from_existing_pole_positions():
    assert count_new_poles_by_gaps(100, 50, []) == 2
    assert count_new_poles_by_gaps(100, 50, [30]) == 1
    assert count_new_poles_by_gaps(100, 50, [20, 80]) == 1
    assert count_new_poles_by_gaps(100, 50, [0, 50, 100]) == 0


def test_spans_up_to_max_span_need_no_new_pole():
    """QQC-588-10739 (Shoeless): a 53.4 m span is accepted in the field, no new pole."""
    shoeless = [0.0, 53.4, 62.0, 88.8, 118.1, 149.9]
    assert count_new_poles_by_gaps(150, 50, shoeless) == 1                  # strict 50 m
    assert count_new_poles_by_gaps(150, 50, shoeless, max_span_m=60) == 0
    assert count_new_poles_by_gaps(60, 50, [], max_span_m=60) == 0          # exactly 60 m: ok
    assert count_new_poles_by_gaps(61, 50, [], max_span_m=60) == 1          # longer: pole every 50 m
    assert count_new_poles_by_gaps(200, 50, [0, 130], max_span_m=60) == 3   # gaps 130 and 70


def test_poles_that_already_stand_are_used_even_if_far_apart():
    """Between two existing poles the field's span is accepted (up to the longer limit): no new pole in between."""
    existentes = [40.0, 130.0, 215.0]                                         # spans of 90 and 85 m
    assert count_new_poles_by_gaps(250, 50, existentes, max_span_m=60) == 2   # old rule: a pole inside each gap
    assert count_new_poles_by_gaps(215, 50, existentes, max_span_m=60, max_span_between_existing_m=100) == 0
    # before the first / after the last existing pole the normal limit still applies
    assert count_new_poles_by_gaps(400, 50, existentes, max_span_m=60, max_span_between_existing_m=100) == 3   # 215 -> 400
    assert count_new_poles_by_gaps(130, 50, [130], max_span_m=60, max_span_between_existing_m=100) == 2        # 0 -> 130: 50, 100
    assert count_new_poles_by_gaps(260, 50, [0, 130, 260], max_span_m=60, max_span_between_existing_m=100) == 4   # 130 m spans are too long


def test_count_turns():
    assert count_turns(STRAIGHT, 35) == 0
    assert count_turns(L_SHAPE, 35) == 1


def test_negative_distance_rejected():
    with pytest.raises(ValueError):
        calcular_presupuesto(-1, STRAIGHT, RULES)


def test_the_new_poles_of_the_map_are_the_counted_ones_placed_along_the_route():
    from presupuesto import new_pole_points
    reglas = _production_rules()
    ruta = [(12.1300, -86.2500), (12.1300, -86.2400)]                          # a straight line of about 1085 m
    from presupuesto import _metros
    largo = _metros(ruta[0], ruta[1])
    puntos = new_pole_points(ruta, largo, reglas, [])
    cuenta = calcular_presupuesto(largo, ruta, reglas, existing_pole_positions_m=[])[reglas["poles"]["new_pole_row_label"]]
    assert len(puntos) == cuenta and cuenta > 3                                   # the same poles that are charged
    assert all(12.1300 - 1e-9 <= la <= 12.1300 + 1e-9 and -86.2500 < lo < -86.2400 for la, lo in puntos) and puntos == sorted(puntos, key=lambda p: p[1])
    # an existing pole in the middle: fewer new ones, and none of them where the existing one stands
    medio = largo / 2
    con_existente = new_pole_points(ruta, largo, reglas, [medio])
    assert len(con_existente) < len(puntos)
    assert len(con_existente) == calcular_presupuesto(largo, ruta, reglas, existing_poles=1, existing_pole_positions_m=[medio])[reglas["poles"]["new_pole_row_label"]]
    # a corner gets its extra pole at the vertex only when the rules ask for it (extra_poles_per_corner; 0 today)
    esquina = [(12.1300, -86.2500), (12.1300, -86.2490), (12.1310, -86.2490)]
    largo2 = _metros(esquina[0], esquina[1]) + _metros(esquina[1], esquina[2])
    assert (12.1300, -86.2490) not in new_pole_points(esquina, largo2, reglas, [])
    reglas["poles"]["extra_poles_per_corner"] = 1
    assert (12.1300, -86.2490) in new_pole_points(esquina, largo2, reglas, [])
    assert new_pole_points([], 100, reglas, []) == [] and new_pole_points(ruta, 0, reglas, []) == []


def test_new_poles_are_always_placed_every_50_m_from_the_last_pole():
    """Every new pole is exactly spacing_m (50 m) after the pole before it (origin, existing pole or the previous new one); no span is longer than 50 m
    except the ones the rules accept without new poles (<=60 m, <=100 m between existing poles)."""
    import itertools
    from presupuesto import new_pole_positions_by_gaps
    import random
    random.seed(7)
    casos = [(d, sorted(random.sample(range(0, d + 1), k))) for d in (40, 61, 130, 500, 1234) for k in (0, 1, 3, 6)]
    for distancia, existentes in itertools.chain(casos, [(500, [0, 101]), (500, [120, 300])]):
        nuevos = new_pole_positions_by_gaps(distancia, 50, existentes, 60, 100)
        previos = sorted({0.0, *map(float, existentes)})
        for i, p in enumerate(nuevos):
            antes = max([q for q in previos + nuevos[:i] if q < p])
            assert abs(p - antes - 50) < 1e-6, (distancia, existentes, p, antes)        # exactly 50 m from the pole before it
        todos = sorted({0.0, float(distancia), *nuevos, *map(float, existentes)})
        for a, b in zip(todos, todos[1:]):
            largo = b - a
            if largo > 50 + 1e-6:                                                         # only the spans accepted by the rules stay longer than 50 m
                assert largo <= 100 + 1e-6 and (largo <= 60 + 1e-6 or (a in existentes and b in existentes)), (distancia, existentes, a, b)
