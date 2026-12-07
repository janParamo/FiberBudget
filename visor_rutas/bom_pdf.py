"""El BOM como Excel de dos hojas («Presupuesto» y «Ruta proyectada», los nombres que pdf_export.xlsx_a_pdf deja pasar al PDF): página 1 con los capítulos y los
totales, página 2 con el anexo técnico, el mapa y las firmas. Solo valores, sin fórmulas: lo que se ve es lo que `bom.totales` calculó."""
import io
import math
from datetime import date
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

NAVY, NARANJA, GRIS, BORDE, TEXTO = "1F3A5F", "E8590C", "F2F4F8", "C9D1DC", "1D2939"
PX_FILA = 20                                    # a row of 15 pt is about 20 px


def _relleno(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


def _fuente(**kw: Any) -> Font:
    return Font(name="Arial", size=kw.pop("size", 9), color=kw.pop("color", TEXTO), **kw)


LINEA = Side(style="thin", color=BORDE)
CAJA = Border(left=LINEA, right=LINEA, top=LINEA, bottom=LINEA)


def _fecha(texto: str) -> str:
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError:
        return texto


def _poner(ws: Any, celda: str, valor: Any, *, fuente: Font | None = None, relleno: str | None = None, alinear: str = "left", borde: Border | None = None,
           formato: str | None = None, ajustar: bool = False) -> None:
    c = ws[celda]
    c.value = valor
    c.font = fuente or _fuente()
    c.alignment = Alignment(horizontal=alinear, vertical="center", wrap_text=ajustar, indent=0)
    if relleno:
        c.fill = _relleno(relleno)
    if borde:
        c.border = borde
    if formato:
        c.number_format = formato


def _banda(ws: Any, fila: int, desde: str, hasta: str, texto: str, derecha: str = "", tam: int = 12) -> None:
    ws.merge_cells(f"{desde}{fila}:{chr(ord(hasta) - 1)}{fila}")
    for col in range(ord(desde), ord(hasta) + 1):
        ws[f"{chr(col)}{fila}"].fill = _relleno(NAVY)
    _poner(ws, f"{desde}{fila}", texto, fuente=_fuente(bold=True, size=tam, color="FFFFFF"), relleno=NAVY)
    _poner(ws, f"{hasta}{fila}", derecha, fuente=_fuente(bold=True, size=9, color="FFFFFF"), relleno=NAVY, alinear="right")
    ws.row_dimensions[fila].height = 24
    for col in range(ord(desde), ord(hasta) + 1):
        ws[f"{chr(col)}{fila + 1}"].fill = _relleno(NARANJA)
    ws.row_dimensions[fila + 1].height = 3


def _logo(ws: Any, celda: str) -> None:
    from visor_rutas.bom import LOGO
    if LOGO.is_file():
        img = XlImage(str(LOGO))
        img.height, img.width = 38, round(38 * img.width / img.height)
        ws.add_image(img, celda)


def _pagina(ws: Any, numero: str) -> None:
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.page_margins.top, ws.page_margins.bottom = 0.45, 0.6
    ws.print_options.horizontalCentered = True
    ws.oddFooter.center.text = f"OSP Control | Presupuesto {numero} | Página &P de &N"
    ws.oddFooter.center.size = 8
    ws.sheet_view.showGridLines = False


def construir_xlsx(registro: dict[str, Any], mapa: bytes | None, destino: Path) -> None:
    datos, tot = registro["datos"], registro["totales"]
    numero = registro.get("numero") or "BOM"
    cab, sim = datos["cabecera"], datos["simbolo"]
    dinero = f'"{sim}" #,##0.00'
    libro = Workbook()
    _hoja_presupuesto(libro.active, datos, tot, numero, cab, dinero)
    _hoja_ruta(libro.create_sheet("Ruta proyectada"), datos, numero, cab, mapa)
    libro.save(destino)


def _hoja_presupuesto(ws: Any, datos: dict[str, Any], tot: dict[str, Any], numero: str, cab: dict[str, Any], dinero: str) -> None:
    ws.title = "Presupuesto"
    for col, ancho in zip("ABCDEFG", (1.5, 12, 52, 7, 9, 14, 15)):
        ws.column_dimensions[col].width = ancho
    _pagina(ws, numero)
    ws.row_dimensions[2].height = 24
    _logo(ws, "B1")
    ws.row_dimensions[1].height = 30
    _banda(ws, 2, "C", "G", "PRESUPUESTO DE OBRA & BOM", numero)
    ws.merge_cells("C4:D4")
    ws.merge_cells("E4:G4")
    ws.merge_cells("C5:D5")
    ws.merge_cells("E5:G5")
    for fila, (a, b) in ((4, (f"Fecha: {_fecha(cab['fecha'])}", f"Moneda: {cab['moneda']}   Depto.: {cab['depto']}")), (5, (f"Empresa: {cab['empresa']}", f"Tarifario: {cab['tarifario']}"))):
        for col in "CDEFG":
            ws[f"{col}{fila}"].fill = _relleno(GRIS)
        _poner(ws, f"C{fila}", a, relleno=GRIS)
        _poner(ws, f"E{fila}", b, relleno=GRIS)
    for fila, texto in ((7, f"Código Cliente: {cab['codigo_cliente']}      Ticket: {cab['ticket']}      Ejecutivo de Ventas: {cab['ejecutivo']}"),
                        (8, f"Cliente / Proyecto: {cab['cliente']} — {cab['proyecto']}" if cab["proyecto"] else f"Cliente / Proyecto: {cab['cliente']}"),
                        (9, f"Dirección: {cab['direccion']}")):
        ws.merge_cells(f"B{fila}:G{fila}")
        _poner(ws, f"B{fila}", texto, fuente=_fuente(bold=fila == 8), relleno=GRIS)
    fila = 11
    for i, capitulo in enumerate(datos["capitulos"]):
        ws.merge_cells(f"B{fila}:G{fila}")
        _poner(ws, f"B{fila}", f"CAPÍTULO {i + 1}: {capitulo['titulo']}", fuente=_fuente(bold=True, size=10, color=NAVY))
        fila += 1
        for col, texto, alinear in (("B", "Código", "left"), ("C", "Descripción", "left"), ("D", "U.M.", "center"), ("E", "Cant.", "right"), ("F", "Precio Unit.", "right"), ("G", "Subtotal", "right")):
            _poner(ws, f"{col}{fila}", texto, fuente=_fuente(bold=True, color="FFFFFF"), relleno=NAVY, alinear=alinear)
        fila += 1
        for j, linea in enumerate(capitulo["lineas"]):
            fondo = GRIS if j % 2 else "FFFFFF"
            _poner(ws, f"B{fila}", linea["codigo"], fuente=_fuente(bold=True), relleno=fondo)
            _poner(ws, f"C{fila}", linea["descripcion"], relleno=fondo, ajustar=True)
            _poner(ws, f"D{fila}", linea["unidad"], relleno=fondo, alinear="center")
            _poner(ws, f"E{fila}", linea["cantidad"], relleno=fondo, alinear="right", formato="#,##0.##")
            _poner(ws, f"F{fila}", linea["precio"], relleno=fondo, alinear="right", formato=dinero)
            _poner(ws, f"G{fila}", tot["lineas"][i][j], fuente=_fuente(bold=True), relleno=fondo, alinear="right", formato=dinero)
            ws.row_dimensions[fila].height = 15 * max(1, math.ceil(len(linea["descripcion"]) / 58))
            fila += 1
        if not capitulo["lineas"]:
            ws.merge_cells(f"B{fila}:G{fila}")
            _poner(ws, f"B{fila}", "Sin líneas", fuente=_fuente(color="667085"))
            fila += 1
        ws.merge_cells(f"C{fila}:F{fila}")
        for col in "BCDEFG":
            ws[f"{col}{fila}"].fill = _relleno("E4E9F1")
        _poner(ws, f"C{fila}", f"Subtotal {capitulo['titulo']}", fuente=_fuente(bold=True, color=NAVY), relleno="E4E9F1")
        _poner(ws, f"G{fila}", tot["capitulos"][i], fuente=_fuente(bold=True, color=NAVY), relleno="E4E9F1", alinear="right", formato=dinero)
        fila += 2
    inicio = fila                                                                   # notes on the left, summary on the right
    ws.merge_cells(f"B{inicio}:C{inicio}")
    _poner(ws, f"B{inicio}", "NOTAS Y CONDICIONES COMERCIALES", fuente=_fuente(bold=True, color="FFFFFF"), relleno=NAVY)
    ws[f"C{inicio}"].fill = _relleno(NAVY)
    ws.merge_cells(f"B{inicio + 1}:C{inicio + 7}")
    _poner(ws, f"B{inicio + 1}", datos["notas"], ajustar=True, borde=CAJA)
    ws[f"B{inicio + 1}"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    resumen = [(f"{c['titulo'].split(' /')[0].split(' E ')[0].capitalize()}:", tot["capitulos"][i]) for i, c in enumerate(datos["capitulos"])]
    resumen += [("Subtotal Directo:", tot["subtotal_directo"]), (f"Imprevistos / Admin ({tot['imprevistos_pct']:g}%):", tot["imprevistos"])]
    for k, (texto, valor) in enumerate(resumen):
        f = inicio + k
        ws.merge_cells(f"E{f}:F{f}")
        negrita = texto.startswith("Subtotal")
        _poner(ws, f"E{f}", texto, fuente=_fuente(bold=negrita), alinear="left")
        _poner(ws, f"G{f}", valor, fuente=_fuente(bold=negrita), alinear="right", formato=dinero)
        if negrita:
            for col in "EFG":
                ws[f"{col}{f}"].border = Border(top=Side(style="thin", color=NAVY))
    f = inicio + len(resumen) + 1
    ws.merge_cells(f"E{f}:F{f}")
    for col in "EFG":
        ws[f"{col}{f}"].fill = _relleno(NAVY)
    _poner(ws, f"E{f}", "TOTAL GENERAL:", fuente=_fuente(bold=True, size=11, color="FFFFFF"), relleno=NAVY)
    _poner(ws, f"G{f}", tot["total"], fuente=_fuente(bold=True, size=11, color="FFFFFF"), relleno=NAVY, alinear="right", formato=dinero)
    ws.row_dimensions[f].height = 24
    ws.print_area = f"A1:G{max(f, inicio + 7)}"


def _hoja_ruta(ws: Any, datos: dict[str, Any], numero: str, cab: dict[str, Any], mapa: bytes | None) -> None:
    for col, ancho in zip("ABCDE", (1.5, 24, 40, 22, 40)):
        ws.column_dimensions[col].width = ancho
    _pagina(ws, numero)
    anexo, apro = datos["anexo"], datos["aprobacion"]
    ws.row_dimensions[1].height = 30
    _logo(ws, "B1")
    ws.merge_cells("C2:D2")
    for col in "CDE":
        ws[f"{col}2"].fill = _relleno(NAVY)
        ws[f"{col}3"].fill = _relleno(NARANJA)
    ws.row_dimensions[2].height = 34
    ws.row_dimensions[3].height = 3
    _poner(ws, "C2", f"ANEXO TÉCNICO Y RUTA PROYECTADA\n{cab['codigo_cliente']} {cab['cliente']}".strip(), fuente=_fuente(bold=True, size=11, color="FFFFFF"), relleno=NAVY, ajustar=True)
    _poner(ws, "E2", numero, fuente=_fuente(bold=True, color="FFFFFF"), relleno=NAVY, alinear="right")
    ws.merge_cells("B4:E4")
    _poner(ws, "B4", f"Proyecto: {cab['proyecto']}      Depto.: {cab['depto']}      Fecha: {_fecha(cab['fecha'])}", fuente=_fuente(color="475467"))
    ws.merge_cells("B6:E6")
    _poner(ws, "B6", "DATOS TÉCNICOS DEL ENLACE", fuente=_fuente(bold=True, color="FFFFFF"), relleno=NAVY)
    pares = [(("Origen de tráfico (MF)", anexo["origen_mf"]), ("Elaborado por", anexo["elaborado_por"])),
             (("Origen de Tráfico (Nodo)", anexo["origen_nodo"]), ("Coordenada Cliente", anexo["coordenada_cliente"])),
             (("Punto de conexión", anexo["punto_conexion"]), ("Ejecutivo de ventas", cab["ejecutivo"])),
             (("Ticket", cab["ticket"]), ("Código cliente", cab["codigo_cliente"])),
             (("Contactos", anexo["contacto"]), ("Teléfono contacto", anexo["telefono"]))]
    fila = 7
    for (e1, v1), (e2, v2) in pares:
        for col, texto, negrita in (("B", e1, True), ("C", v1, False), ("D", e2, True), ("E", v2, False)):
            _poner(ws, f"{col}{fila}", texto, fuente=_fuente(bold=negrita), relleno=GRIS if negrita else None, borde=CAJA, ajustar=True)
        ws.row_dimensions[fila].height = 20
        fila += 1
    ws.merge_cells(f"C{fila}:E{fila}")
    _poner(ws, f"B{fila}", "Dirección", fuente=_fuente(bold=True), relleno=GRIS, borde=CAJA)
    _poner(ws, f"C{fila}", cab["direccion"], borde=CAJA, ajustar=True)
    for col in "DE":
        ws[f"{col}{fila}"].border = CAJA
    ws.row_dimensions[fila].height = 20
    fila += 2
    ws.merge_cells(f"B{fila}:E{fila}")
    _poner(ws, f"B{fila}", "ESQUEMA DE RUTA PROYECTADA", fuente=_fuente(bold=True, color="FFFFFF"), relleno=NAVY)
    fila += 1
    alto_filas = 22
    if mapa:
        from PIL import Image
        with Image.open(io.BytesIO(mapa)) as im:
            ancho, alto = im.size
        img = XlImage(io.BytesIO(mapa))
        img.width = 820
        img.height = min(round(820 * alto / ancho), 560)
        img.width = round(img.height * ancho / alto)
        ws.add_image(img, f"B{fila}")
        alto_filas = math.ceil(img.height / PX_FILA) + 1
    else:
        ws.merge_cells(f"B{fila}:E{fila}")
        _poner(ws, f"B{fila}", "Mapa no disponible", fuente=_fuente(color="667085"), alinear="center")
    fila += alto_filas + 2
    ws.merge_cells(f"B{fila}:C{fila}")
    ws.merge_cells(f"D{fila}:E{fila}")
    _poner(ws, f"B{fila}", "Aprobado Equipos y Sistemas:", fuente=_fuente(bold=True), alinear="center")
    _poner(ws, f"D{fila}", "Aprobado por Cliente:", fuente=_fuente(bold=True), alinear="center")
    fila += 4
    for (a, b, nombre, cargo) in (("B", "C", apro["equipos_nombre"], apro["equipos_cargo"]), ("D", "E", apro["cliente_nombre"], apro["cliente_cargo"])):
        ws.merge_cells(f"{a}{fila}:{b}{fila}")
        ws.merge_cells(f"{a}{fila + 1}:{b}{fila + 1}")
        for col in (a, b):
            ws[f"{col}{fila}"].border = Border(top=Side(style="medium", color=NAVY))
        _poner(ws, f"{a}{fila}", nombre, fuente=_fuente(bold=True, color=NAVY), alinear="center")
        _poner(ws, f"{a}{fila + 1}", cargo, fuente=_fuente(color="667085"), alinear="center")
    ws.print_area = f"A1:E{fila + 2}"
