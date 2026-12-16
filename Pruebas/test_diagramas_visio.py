"""Images of the diagrams exported by Visio itself (visor_rutas/diagramas_visio.py): more faithful than the LibreOffice conversion.

They are made on a PC with Visio (herramientas/exportar_svg_visio.py), uploaded as a .zip of <md5>.svg and preferred by the viewer; the data (texts, mufas,
anchors) still comes from the .odg, so an image is only accepted when its page measures the same as the .odg's."""
import gzip
import io
import zipfile

import pytest

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from test_almacen_archivos import almacen_pruebas  # noqa: F401  (fixture)
from visor_rutas import almacen_archivos as alm
from visor_rutas import diagramas_visio as dv
from visor_rutas import fusion, subidas
from visor_rutas.redes import db, usuarios
from visor_rutas.redes.api import METODOS

MD5_A, MD5_B, MD5_C = "a" * 32, "b" * 32, "c" * 32


def svg(ancho="11.6929in", alto="8.26772in", cuerpo="<rect/>"):
    """An SVG as Visio writes it (inches); 11.6929 x 8.26772 in = 29.7 x 21 cm."""
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n<!-- Generado por Microsoft Visio, SVG Export x.svg Page-1 -->\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{ancho}" height="{alto}" viewBox="0 0 841.89 595.276">{cuerpo}</svg>').encode()


def odg(carpeta, md5, ancho_cm=29.7, alto_cm=21.0):
    carpeta.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(carpeta / f"{md5}.odg", "w") as z:
        z.writestr("styles.xml", f'<s fo:page-width="{ancho_cm}cm" fo:page-height="{alto_cm}cm"/>')


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(dv, "CACHE_VISIO", tmp_path / "diagramas_visio")
    monkeypatch.setattr(fusion, "CACHE_ODG", tmp_path / "odg")
    monkeypatch.setattr(fusion, "CACHE_DIAGRAMAS", tmp_path / "diagramas")
    return tmp_path


def test_page_size_of_an_svg_in_any_unit():
    assert dv.tamano_svg_cm(svg()) == pytest.approx((29.7, 21.0), abs=0.01)
    assert dv.tamano_svg_cm(svg("3140mm", "999.2mm")) == pytest.approx((314.0, 99.92))
    assert dv.tamano_svg_cm(svg("29.7cm", "21cm")) == pytest.approx((29.7, 21.0))
    assert dv.tamano_svg_cm(svg("72pt", "144pt")) == pytest.approx((2.54, 5.08))
    assert dv.tamano_svg_cm(svg("96", "192px")) == pytest.approx((2.54, 5.08))
    assert dv.tamano_svg_cm(svg("100%", "100%")) is None
    assert dv.tamano_svg_cm(b"<html></html>") is None


def test_what_is_not_a_clean_svg_is_refused():
    assert dv.motivo_rechazo(svg()) is None
    assert dv.motivo_rechazo(b"\xef\xbb\xbf" + svg()) is None                                   # with a BOM
    assert "vacío" in dv.motivo_rechazo(b"")
    assert "no es una imagen SVG" in dv.motivo_rechazo(b"PK\x03\x04 a zip")
    assert "script" in dv.motivo_rechazo(svg(cuerpo="<script>alert(1)</script>"))
    assert "script" in dv.motivo_rechazo(svg(cuerpo='<a href="javascript:x()">x</a>'))
    assert "tamaño de página" in dv.motivo_rechazo(svg("100%", "100%"))


def test_the_page_must_measure_like_the_odg():
    assert dv.coincide_pagina(svg(), 29.7, 21.0)
    assert dv.coincide_pagina(svg(), 29.75, 21.02)                                               # rounding of inches
    assert not dv.coincide_pagina(svg(), 42.0, 29.7)
    assert not dv.coincide_pagina(svg(), 21.0, 29.7)                                             # turned


def test_saved_image_is_kept_locally_and_in_the_store_compressed(cache, almacen_pruebas):
    dv.guardar(MD5_A, svg())
    assert dv.ruta(MD5_A).read_bytes() == svg()
    guardado = alm.leer(dv.ESPACIO, f"{MD5_A}.svg.gz")
    assert gzip.decompress(guardado) == svg() and len(guardado) < len(svg()) + 40
    dv.ruta(MD5_A).unlink()                                                                     # the local copy is disposable
    assert dv.imagen(MD5_A).read_bytes() == svg()
    assert dv.imagen(MD5_B) is None
    assert dv.hay_imagen(MD5_A) and not dv.hay_imagen(MD5_B)
    with pytest.raises(ValueError):
        dv.guardar("../x", svg())


def test_the_viewer_prefers_the_visio_image_and_says_where_it_comes_from(cache, monkeypatch):
    llamadas = []
    monkeypatch.setattr(fusion, "_convertir", lambda md5, *a: llamadas.append(md5) or (cache / "lo.svg"))
    dv.guardar(MD5_A, svg())
    assert fusion.diagrama_mejor(MD5_A) == (dv.ruta(MD5_A), "svg") and llamadas == []           # Visio: LibreOffice is not even called
    assert fusion.diagrama_mejor(MD5_B) == (cache / "lo.svg", "svg") and llamadas == [MD5_B]    # none from Visio: LibreOffice as before
    assert fusion.origen_imagen(dv.ruta(MD5_A)) == "visio" and fusion.origen_imagen(cache / "lo.svg") == "libreoffice"
    from visor_rutas import ventana_web
    (cache / "lo.svg").write_bytes(svg())
    api = ventana_web.Api()
    assert api.diagrama(MD5_A)["origen"] == "visio" and api.diagrama(MD5_B)["origen"] == "libreoffice"


# --------------------------------------------------------------------------- the .zip exported on the PC with Visio, uploaded by an administrator

def _zip(miembros):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in miembros:
            z.writestr(nombre, datos)
    return b.getvalue()


def _subir(nombre, datos):
    id_ = subidas.almacen.iniciar(nombre, len(datos))
    subidas.almacen.parte(id_, 0, datos)
    subidas.almacen.terminar(id_)
    return id_


@pytest.fixture
def admin(con_redes):
    return con_redes, usuarios.identificar(con_redes, usuario_windows="jgutierrez")


def test_upload_zip_takes_only_images_that_fit_their_diagram(cache, admin):
    con, actor = admin
    odg(cache / "odg", MD5_A)
    odg(cache / "odg", MD5_B, 42.0, 29.7)
    datos = _zip([(f"svg_visio/{MD5_A}.svg", svg()), (f"{MD5_B}.svg", svg()), (f"{MD5_C}.svg", svg()), ("leeme.txt", b"x"),
                  ("Mufa Banco.svg", svg()), (f"{'d' * 32}.svg", b"no svg")])
    odg(cache / "odg", "d" * 32)
    r = dv.subir_zip(con, actor, subida_id=_subir("svg_visio_1.zip", datos))
    assert r["agregados"] == [MD5_A] and r["reemplazados"] == []
    motivos = {x["nombre"]: x["motivo"] for x in r["rechazados"]}
    assert "no mide lo mismo" in motivos[f"{MD5_B}.svg"]
    assert "no está en la base de diagramas" in motivos[f"{MD5_C}.svg"]
    assert "md5" in motivos["Mufa Banco.svg"] and "no es una imagen SVG" in motivos[f"{'d' * 32}.svg"]
    assert "leeme.txt" not in motivos                                                            # other files of the zip are just ignored
    assert dv.ruta(MD5_A).read_bytes() == svg()
    r = dv.subir_zip(con, actor, subida_id=_subir("otra.zip", _zip([(f"{MD5_A}.svg", svg(cuerpo="<circle/>"))])))
    assert r["reemplazados"] == [MD5_A] and dv.ruta(MD5_A).read_bytes() == svg(cuerpo="<circle/>")
    r = dv.subir_zip(con, actor, subida_id=_subir("otra.zip", _zip([(f"{MD5_A}.svg", svg(cuerpo="<circle/>"))])))
    assert r["reemplazados"] == [] and "idéntica" in r["rechazados"][0]["motivo"]


def test_upload_zip_needs_an_administrator_and_a_real_zip(cache, admin):
    con, actor = admin
    ana = usuarios.identificar(con, persona_visor="ana")
    with pytest.raises(db.SinPermiso):
        dv.subir_zip(con, ana, subida_id="x")
    with pytest.raises(db.DatosInvalidos):
        dv.subir_zip(con, actor, subida_id=_subir("roto.zip", b"no es un zip"))
    with pytest.raises(db.DatosInvalidos):
        dv.subir_zip(con, actor, subida_id=_subir("x.svg", svg()))
    assert "visio_subir_svg" in METODOS


def test_the_panel_says_how_many_diagrams_have_a_visio_image(cache, admin, monkeypatch, tmp_path):
    from visor_rutas.redes import actualizar_visio
    con, actor = admin
    monkeypatch.setenv("VISIO_ORIGEN", str(tmp_path / "visio"))
    dv.guardar(MD5_A, svg())
    dv.guardar(MD5_B, svg())
    assert actualizar_visio.estado(con, actor)["imagenes_visio"] == 2
