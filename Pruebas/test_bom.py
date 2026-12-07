"""Formato BOM del presupuesto (visor_rutas/bom.py, bom_pdf.py, migración 045): lo que sale del Excel, el número, lo que se corrige a mano, lo que pasa cuando el
Excel cambia y el PDF. El Excel de las pruebas se arma aquí, con los mismos rótulos de la plantilla real y valores ya calculados."""
import importlib
import os
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from redes_base import base_redes, con_redes  # noqa: F401  (fixtures)
from visor_rutas import almacen_archivos as alm
from visor_rutas.redes import db


@pytest.fixture
def entorno(tmp_path, monkeypatch, con_redes, base_redes):
    """`bom` pointed at a folder of its own and at the throw-away database (the conftest switches the real store off)."""
    env = {"DB_HOST": "x", "DB_PORT": "5432", "DB_NAME": "x", "DB_USER": "x", "DB_PASSWORD": "x", "GOOGLE_API_KEY": "x", "SERVICE_API_KEY": "secret",
           "OUTPUT_DIR": str(tmp_path / "out"), "LOG_FILE": str(tmp_path / "log.txt"), "VISIO_DB_NAME": "",
           "RULES_PATH": os.path.join(os.path.dirname(__file__), "..", "business_rules.yaml")}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import config
    config.get_settings.cache_clear()
    import main
    importlib.reload(main)
    from visor_rutas import bom, presupuesto_visor
    carpeta = tmp_path / "visor"
    carpeta.mkdir()
    monkeypatch.setattr(presupuesto_visor, "carpeta_visor", lambda: carpeta)
    _, params = base_redes
    con_redes.execute("TRUNCATE redes.presupuesto_bom")
    monkeypatch.setattr(alm, "ACTIVO", True)
    monkeypatch.setattr(alm, "habilitado", lambda: True)
    monkeypatch.setattr(alm, "_abrir", lambda: db.conectar(params=params))
    return bom, carpeta, con_redes


def hacer_excel(carpeta: Path, nombre: str = "T-1_Casa_Perez.xlsx", cantidad_fibra: float = 650, con_mapa: bool = True, alcaldia: bool = False) -> Path:
    """A budget Excel with the labels of the real template and the values LibreOffice would have left in it."""
    libro = Workbook()
    pres = libro.active
    pres.title = "Presupuesto"
    pres["F4"] = '=CONCATENATE("PRESUPUESTO DE OBRA"," - ",G77)'
    pres["G77"] = "Casa Perez"
    pres["E7"] = "Departamento:Managua"
    pres["C10"], pres["D10"], pres["E10"] = "ITEM", "CODIGO", "Descripción de materiales"
    pres["C11"] = "MANO DE OBRA"
    mano = [("PC301", "Instalacion de Fibra Optica Area ADSS (24H - 48H)", "und", cantidad_fibra, 11.72),
            ("PC306", "Empalme de fibra optica cables de Red Backbone (core/troncal)", "und", 5, 258.20),
            ("PC337", "Desplazamiento a Masaya / 54 km", "und", 1, 1098.73),
            ("PC999", "Una que no se usa", "und", 0, 100)]
    for i, (cod, desc, un, cant, precio) in enumerate(mano, start=12):
        pres.cell(i, 4, cod), pres.cell(i, 5, desc), pres.cell(i, 6, un), pres.cell(i, 7, cant), pres.cell(i, 8, precio), pres.cell(i, 9, cant * precio)
    pres["C33"] = "MATERIALES"
    mats = [("PC04628", "FIBRA OPTICA 24 Hilos ADSS SingleMode Span 150 m", "mts", cantidad_fibra, 14.46), ("Verificar", "Por utilizacion de Postes de UF (Por primera Vez)", "und", 6, 645.62)]
    for i, (cod, desc, un, cant, precio) in enumerate(mats, start=34):
        pres.cell(i, 4, cod), pres.cell(i, 5, desc), pres.cell(i, 6, un), pres.cell(i, 7, cant), pres.cell(i, 8, precio)
    subtotal = sum(c * p for _, _, _, c, p in mano + mats)
    pres["C53"], pres["I53"] = "ALCALDIA", subtotal * 0.1 if alcaldia else 0                              # what the template charges (10 % of the subtotal) or 0
    pres["F54"], pres["I54"] = "SUBTOTAL", subtotal
    pres["F57"], pres["I57"] = "TOTAL", subtotal * 1.1 if alcaldia else subtotal
    pres["C59"] = "Comentarios:   "
    pres.merge_cells("C60:I69")                                                                            # the comment box of the template is a merged range
    pres["C60"] = "Código cliente: C26786\nDirección: Las colinas, Managua\nTeléfono: 8876 4532"
    ruta = libro.create_sheet("Ruta proyectada")
    for fila, texto in enumerate(["Origen de trafico (MF): MF AHORRA MAS", "Origen de Tráfico (Nodo): OTL - LAS COLINAS", "Punto de conexión: 12.0974, -86.2324",
                                  "Ticket: GWN-693-46893", "Coordenada Cliente: 12.0972, -86.2339", "Elaborado por: Javier Gomez", "Ejecutivo de ventas: Faviola Garcia",
                                  "Código cliente: C26786", "Contactos: Carla Perez", "Teléfono contacto: 88764532"], start=11):
        ruta.cell(fila, 3, texto)
    destino = carpeta / nombre
    libro.save(destino)
    if con_mapa:
        _poner_mapa(destino)
    return destino


def _poner_mapa(xlsx: Path) -> None:
    """The route map the Excel carries: a picture in the package, as the generator puts it."""
    import io
    from PIL import Image
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XlImage
    imagen = io.BytesIO()
    Image.new("RGB", (800, 500), (20, 90, 40)).save(imagen, "PNG")
    imagen.seek(0)
    libro = load_workbook(xlsx)
    libro["Ruta proyectada"].add_image(XlImage(imagen), "C18")
    libro.save(xlsx)


def test_reads_the_three_chapters_with_the_values_of_the_excel(entorno):
    bom, carpeta, _ = entorno
    datos, mapa, avisos = bom.leer_excel(hacer_excel(carpeta))
    materiales, mano = (c["lineas"] for c in datos["capitulos"])
    assert [l["descripcion"] for l in materiales] == ["FIBRA OPTICA 24 Hilos ADSS SingleMode Span 150 m", "Por utilizacion de Postes de UF (Por primera Vez)"]
    assert [l["descripcion"] for l in mano] == ["Instalacion de Fibra Optica Area ADSS (24H - 48H)", "Empalme de fibra optica cables de Red Backbone (core/troncal)",
                                                 "Desplazamiento a Masaya / 54 km"]                                    # the travel is one more line of the labour chapter; the one with 0 is left out
    assert materiales[1]["codigo"] == "PC0000"                                                         # the catalogue has no code: the placeholder of the format
    assert materiales[0]["codigo"] == "PC04628" and materiales[0]["unidad"] == "mts" and materiales[0]["cantidad"] == 650 and materiales[0]["precio"] == 14.46
    c = datos["cabecera"]
    assert (c["codigo_cliente"], c["ticket"], c["ejecutivo"], c["cliente"], c["depto"], c["direccion"]) == ("C26786", "GWN-693-46893", "Faviola Garcia", "Casa Perez", "Managua", "Las colinas, Managua")
    assert (c["empresa"], c["tarifario"], c["proyecto"]) == ("IDEAY", "PRECIARIO PAGO FIJO", "Instalacion de UM a cliente final")
    a = datos["anexo"]
    assert (a["origen_mf"], a["origen_nodo"], a["elaborado_por"], a["contacto"], a["telefono"]) == ("MF AHORRA MAS", "OTL - LAS COLINAS", "Javier Gomez", "Carla Perez", "88764532")
    assert datos["aprobacion"]["cliente_nombre"] == "C26786 Casa Perez" and mapa and mapa.startswith(b"\x89PNG") and avisos == []


def test_totals_match_the_format_of_the_example(entorno):
    """650 m x C$14.46 = 9,399.00 and the rest of the example PDF: the lines add up; the Excel charges no «Alcaldía», so no imprevistos are added."""
    bom, carpeta, _ = entorno
    datos = bom.normalizar(bom.leer_excel(hacer_excel(carpeta))[0])
    t = bom.totales(datos)
    assert t["lineas"][0] == [9399.0, 3873.72] and t["capitulos"] == [13272.72, 7618.0 + 1291.0 + 1098.73]
    assert t["subtotal_directo"] == 13272.72 + 8909.0 + 1098.73 
    assert t["imprevistos_pct"] == 0 and t["imprevistos"] == 0 and t["total"] == t["subtotal_directo"]


def test_the_imprevistos_are_the_alcaldia_of_the_excel_so_the_total_is_the_total_of_the_excel(entorno):
    """The Excel charges 10 % («Alcaldía») only when the template applies it: the BOM charges exactly that, never one of its own."""
    from openpyxl import load_workbook
    bom, carpeta, _ = entorno
    con, sin = hacer_excel(carpeta, "con.xlsx", alcaldia=True), hacer_excel(carpeta, "sin.xlsx")
    for xlsx, pct in ((con, 10), (sin, 0)):
        r = bom.obtener(xlsx)
        excel_total = load_workbook(xlsx, data_only=True)["Presupuesto"]["I57"].value
        assert r["datos"]["imprevistos_pct"] == pct and abs(r["totales"]["total"] - excel_total) < 0.01, (xlsx.name, r["totales"], excel_total)
    textos = {n: "".join(_textos(bom.pdf(x)[0])) for n, x in (("con", con), ("sin", sin))}
    assert "Imprevistos / Admin (10%)" in textos["con"] and "Imprevistos" not in textos["sin"]


def test_the_bom_is_saved_numbered_and_reused(entorno):
    bom, carpeta, con = entorno
    a, b = hacer_excel(carpeta, "A.xlsx"), hacer_excel(carpeta, "B.xlsx")
    r1, r2 = bom.obtener(a), bom.obtener(b)
    anio = datetime.now().year
    assert (r1["numero"], r2["numero"]) == (f"PRES-{anio}-001", f"PRES-{anio}-002") and r1["persistido"] and not r1["regenerado"] and r1["tiene_mapa"]
    otra_vez = bom.obtener(a)
    assert otra_vez["numero"] == r1["numero"] and not otra_vez["regenerado"]                               # nothing changed: the saved one, with the same number
    assert con.execute("SELECT count(*) AS n FROM redes.presupuesto_bom").fetchone()["n"] == 2
    assert bom.mapa(a).startswith(b"\x89PNG")


def test_manual_corrections_are_kept_until_the_excel_changes(entorno):
    bom, carpeta, _ = entorno
    xlsx = hacer_excel(carpeta)
    inicial = bom.obtener(xlsx)
    datos = inicial["datos"]
    datos["cabecera"]["direccion"] = "Otra dirección"                                                      # fix a wrong data
    datos["capitulos"][0]["lineas"][0]["precio"] = "15"                                                    # a price as the page sends it: text
    datos["capitulos"][0]["lineas"].append({"codigo": "PC1", "descripcion": "Caja de empalme extra", "unidad": "und", "cantidad": 2, "precio": 100})      # another material
    del datos["capitulos"][1]["lineas"][1]                                                                 # a line that is not used
    guardado = bom.guardar_edicion(xlsx, datos, "7")
    assert guardado["editado"] and guardado["editado_por"] == "7" and guardado["numero"] == inicial["numero"]
    assert guardado["totales"]["lineas"][0] == [9750.0, 3873.72, 200.0] and len(guardado["datos"]["capitulos"][1]["lineas"]) == 2
    releido = bom.obtener(xlsx)                                                                            # same Excel: the corrections are still there
    assert releido["datos"]["cabecera"]["direccion"] == "Otra dirección" and releido["editado"] and not releido["regenerado"]
    hacer_excel(carpeta, cantidad_fibra=700)                                                               # the Excel changed and was uploaded again
    nuevo = bom.obtener(xlsx)
    assert nuevo["regenerado"] and nuevo["reemplazo_ediciones"] and not nuevo["editado"] and nuevo["numero"] == inicial["numero"]
    assert nuevo["datos"]["cabecera"]["direccion"] == "Las colinas, Managua" and nuevo["datos"]["capitulos"][0]["lineas"][0]["cantidad"] == 700
    assert bom.obtener(xlsx, forzar=True)["regenerado"]                                                    # "Rehacer desde el Excel"


def test_what_does_not_make_sense_is_refused_with_a_sentence(entorno):
    bom, carpeta, _ = entorno
    xlsx = hacer_excel(carpeta)
    datos = bom.obtener(xlsx)["datos"]

    def probar(cambio, frase):
        malo = bom.normalizar(datos)
        cambio(malo)
        with pytest.raises(bom.BomError, match=frase):
            bom.guardar_edicion(xlsx, malo)
    probar(lambda d: d["capitulos"][0]["lineas"].append({"descripcion": "  ", "cantidad": 1, "precio": 1}), "no tiene descripción")
    probar(lambda d: d["capitulos"][0]["lineas"][0].update(cantidad="-3"), "número válido")
    probar(lambda d: d["capitulos"][0]["lineas"][0].update(precio="abc"), "número válido")
    probar(lambda d: d["capitulos"].pop(), "dos capítulos")
    probar(lambda d: d["capitulos"][1]["lineas"].extend({"descripcion": "x", "cantidad": 1, "precio": 1} for _ in range(201)), "hasta 200")
    with pytest.raises(bom.BomError, match="ábralo primero"):
        bom.guardar_edicion(carpeta / "no_existe.xlsx", datos)
    assert bom.obtener(xlsx)["datos"]["capitulos"][0]["lineas"][0]["cantidad"] == 650               # nothing refused changed anything


def test_a_bom_saved_with_three_chapters_is_read_with_two(entorno):
    """The BOM made when there was a chapter 3 (logistics): its lines go to the end of the labour chapter, and the totals do not change."""
    from psycopg.types.json import Jsonb
    bom, carpeta, con = entorno
    xlsx = hacer_excel(carpeta)
    inicial = bom.obtener(xlsx)
    viejo = bom.normalizar(inicial["datos"])
    viejo["capitulos"] = [viejo["capitulos"][0], {"titulo": "MANO DE OBRA E INSTALACIÓN", "lineas": viejo["capitulos"][1]["lineas"][:2]},
                          {"titulo": "LOGÍSTICA Y DESPLAZAMIENTOS", "lineas": viejo["capitulos"][1]["lineas"][2:]}]
    con.execute("UPDATE redes.presupuesto_bom SET datos = %s WHERE archivo = %s", (Jsonb(viejo), inicial["archivo"]))
    leido = bom.obtener(xlsx)
    assert len(leido["datos"]["capitulos"]) == 2 and leido["datos"]["capitulos"][1]["lineas"][2]["descripcion"] == "Desplazamiento a Masaya / 54 km"
    assert leido["totales"]["total"] == inicial["totales"]["total"]
    assert len(bom.guardar_edicion(xlsx, viejo)["datos"]["capitulos"]) == 2                                # and saving the old shape also works


def test_a_budget_without_database_is_still_shown_but_cannot_be_saved(entorno, monkeypatch):
    bom, carpeta, _ = entorno
    monkeypatch.setattr(alm, "habilitado", lambda: False)
    r = bom.obtener(hacer_excel(carpeta))
    assert r["persistido"] is False and r["numero"] is None and r["totales"]["total"] > 0
    with pytest.raises(bom.BomError, match="base de datos"):
        bom.guardar_edicion(carpeta / "T-1_Casa_Perez.xlsx", r["datos"])


def test_old_bom_rows_are_removed_with_their_budgets(entorno):
    bom, carpeta, con = entorno
    bom.obtener(hacer_excel(carpeta, "viejo.xlsx"))
    bom.obtener(hacer_excel(carpeta, "nuevo.xlsx"))
    con.execute("UPDATE redes.presupuesto_bom SET creado_en = now() - interval '40 days' WHERE archivo = 'viejo.xlsx'")
    assert bom.borrar_viejos(30) == 1
    assert [f["archivo"] for f in con.execute("SELECT archivo FROM redes.presupuesto_bom").fetchall()] == ["nuevo.xlsx"]


def _textos(contenido: bytes) -> list[str]:
    import io
    from pypdf import PdfReader
    return [p.extract_text() for p in PdfReader(io.BytesIO(contenido)).pages]


def test_the_pdf_has_the_content_of_the_format_and_is_kept_until_something_changes(entorno, monkeypatch):
    from visor_rutas import bom_pdf
    bom, carpeta, _ = entorno
    xlsx = hacer_excel(carpeta)
    contenido, nombre = bom.pdf(xlsx)
    paginas = _textos(contenido)
    assert len(paginas) == 2 and nombre.startswith("PRES-") and nombre.endswith("_T-1_Casa_Perez.pdf")
    assert "PRESUPUESTO DE OBRA & BOM" in paginas[0] and "CAPÍTULO 2: MANO DE OBRA E INSTALACIÓN" in paginas[0] and "CAPÍTULO 3" not in paginas[0] and "Desplazamiento a Masaya" in paginas[0]
    assert "TOTAL GENERAL" in paginas[0] and "Página 1 de 2" in paginas[0] and "Página 2 de 2" in paginas[1]
    assert "Instalacion de UM a cliente final" in paginas[1] and "ANEXO TÉCNICO Y RUTA PROYECTADA" in paginas[1] and "Faviola Garcia" in paginas[1] and "Ing. Otto Shaffer Díaz" in paginas[1]
    hechos = []
    real = bom_pdf.construir_pdf
    monkeypatch.setattr(bom_pdf, "construir_pdf", lambda *a, **k: hechos.append(1) or real(*a, **k))
    assert bom.pdf(xlsx)[0] == contenido and hechos == []                                                  # kept in the database: not drawn again
    datos = bom.obtener(xlsx)["datos"]
    datos["capitulos"][0]["lineas"][0]["cantidad"] = 1
    bom.guardar_edicion(xlsx, datos)
    assert bom.pdf(xlsx)[0] != contenido and hechos == [1]                                                 # a correction drops the old PDF


def test_the_closing_block_never_splits_between_pages(entorno):
    """With many lines the notes and the single box of totals do not fit under chapter 3: they go whole to the next page."""
    bom, carpeta, _ = entorno
    xlsx = hacer_excel(carpeta)
    datos = bom.obtener(xlsx)["datos"]
    for i in range(40):
        datos["capitulos"][0]["lineas"].append({"codigo": f"PC{i}", "descripcion": f"Material extra número {i}", "unidad": "und", "cantidad": 1, "precio": 10})
    bom.guardar_edicion(xlsx, datos)
    paginas = _textos(bom.pdf(xlsx)[0])
    assert len(paginas) >= 3
    dueña = [p for p in paginas if "TOTAL GENERAL" in p]
    assert len(dueña) == 1 and "NOTAS Y CONDICIONES COMERCIALES" in dueña[0] and "Subtotal Directo" in dueña[0] and "Imprevistos" not in dueña[0]
    assert "Material extra número 39" in "".join(paginas) and "continúa" in "".join(paginas)               # the chapter went on to another page with its header again
