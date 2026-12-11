"""Coordenadas de clientes: el extremo libre de cada línea con código de cliente, por ciudad."""
import zipfile

from visor_rutas import coordenadas_clientes as cc


def _linea(nombre, coords):
    return {"type": "Feature", "properties": {"n": nombre, "d": ""}, "geometry": {"type": "LineString", "coordinates": coords}}


def _arbol():
    arbol = {"carpetas": {
        "r": {"ruta": "RED/MANAGUA/TIPITAPA/TRONCAL"},
        "f": {"ruta": "RED/MANAGUA/TIPITAPA/FIBRA OPTICA"},
        "b": {"ruta": "RED/MANAGUA/TIPITAPA/FIBRA OPTICA DE BAJA"},
        "g": {"ruta": "RED/MASAYA/MASAYA/FIBRA OPTICA"},
    }}
    capas = {
        "r": {"features": [_linea("troncal", [[-86.0, 12.0], [-86.001, 12.0], [-86.002, 12.0]])]},
        # dibujada de la red al cliente
        "f": {"features": [_linea("C100 Uno SA", [[-86.001, 12.0], [-86.001, 12.001]]),
                           # dibujada del cliente a la red
                           _linea("C200 Dos SA", [[-86.002, 12.002], [-86.002, 12.0]]),
                           # mismo cliente, otro lugar
                           _linea("C100 Uno SA", [[-86.0, 12.0], [-86.0, 12.003]]),
                           # duplicada exacta
                           _linea("C100 Uno SA", [[-86.0, 12.0], [-86.0, 12.003]]),
                           _linea("sin codigo", [[-86.0, 12.0], [-86.0, 12.5]])]},
        "b": {"features": [_linea("C300 Baja", [[-86.0, 12.0], [-86.0, 12.004]])]},
        "g": {"features": [_linea("C400 Masaya", [[-86.1, 11.9], [-86.1, 11.901]])]},
    }
    return arbol, lambda cid: capas[cid]


def test_extremo_libre_en_ambos_sentidos():
    r = cc.extraer(*_arbol())
    por = {(c["codigo"], round(c["lat"], 3)): c for c in r["clientes"]}
    assert (("C100", 12.001) in por) and (("C200", 12.002) in por)
    assert por[("C200", 12.002)]["certeza"] == "alta"


def test_mismo_cliente_distinta_coordenada_y_sin_duplicados():
    r = cc.extraer(*_arbol())
    assert sorted(c["lat"] for c in r["clientes"] if c["codigo"] == "C100") == [12.001, 12.003]


def test_ciudad_es_la_carpeta_de_fibra_optica():
    r = cc.extraer(*_arbol())
    assert {c["ciudad"] for c in r["clientes"]} == {"TIPITAPA", "MASAYA"}


def test_baja_solo_si_se_pide():
    assert "C300" not in {c["codigo"] for c in cc.extraer(*_arbol())["clientes"]}
    assert "C300" in {c["codigo"] for c in cc.extraer(*_arbol(), incluir_baja=True)["clientes"]}


def test_kml_y_archivos(tmp_path):
    r = cc.extraer(*_arbol())
    texto = cc.kml(r["clientes"])
    assert "COORDENADA CLIENTES" in texto and "TIPITAPA" in texto and "C200 Dos SA" in texto
    kmz, csv_ = cc.escribir(r, tmp_path)
    assert "doc.kml" in zipfile.ZipFile(kmz).namelist()
    assert csv_.read_text(encoding="utf-8-sig").startswith("codigo")
