"""El PDF del formato BOM, dibujado directo con reportlab (sin Excel ni LibreOffice): letra tamaño carta, bordes redondeados, franjas naranjas y el logo de IDEAY.

Página 1 (y las que hagan falta): cabecera, datos del cliente, los dos capítulos y el bloque final (notas y el cuadro único de totales), que nunca se parte: si no cabe en la
página donde terminó el capítulo 3, pasa entero a la siguiente. Última página: anexo técnico, el mapa de la ruta a todo el ancho y las firmas. Pie en todas: «Página X de Y».
"""
import io
from typing import Any

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

NAVY, NARANJA, GRIS, BORDE, TEXTO, TENUE = HexColor("#1F3A5F"), HexColor("#E8590C"), HexColor("#F3F5F9"), HexColor("#CDD4DF"), HexColor("#1D2939"), HexColor("#667085")
FILA_ALT, SUBTOTAL = HexColor("#F6F7FA"), HexColor("#E4E9F1")
PW, PH = LETTER
M = 36                                    # margin
CW = PW - 2 * M                           # content width
NORMAL, NEGRITA = "Helvetica", "Helvetica-Bold"
RADIO = 6
LOGO_ANCHO = 108


def _dinero(sim: str, valor: float) -> str:
    return f"{sim} {valor:,.2f}"


def _cantidad(valor: float) -> str:
    return f"{valor:,.2f}".rstrip("0").rstrip(".") if valor != int(valor) else f"{int(valor):,}"


class _Lienzo(canvas.Canvas):
    """Canvas que sabe cuántas páginas tiene al final, para el pie «Página X de Y»."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._estados: list[dict[str, Any]] = []
        self.numero = ""

    def showPage(self) -> None:                                           # noqa: N802 - reportlab's name
        self._estados.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._estados)
        for estado in self._estados:
            self.__dict__.update(estado)
            self.setFont(NORMAL, 7.5)
            self.setFillColor(TENUE)
            self.drawCentredString(PW / 2, 20, f"OSP Control | Presupuesto {self.numero} | Página {self._pageNumber} de {total}")
            super().showPage()
        super().save()


def _caja(c: canvas.Canvas, x: float, y: float, w: float, h: float, relleno: Any = None, borde: Any = None, radio: float = RADIO, grosor: float = 0.8) -> None:
    """Rectángulo redondeado con (x, y) en su esquina de abajo a la izquierda."""
    c.saveState()
    if relleno is not None:
        c.setFillColor(relleno)
    if borde is not None:
        c.setStrokeColor(borde)
        c.setLineWidth(grosor)
    c.roundRect(x, y, w, h, radio, stroke=1 if borde is not None else 0, fill=1 if relleno is not None else 0)
    c.restoreState()


def _franja(c: canvas.Canvas, x: float, y: float, w: float, h: float, donde: str, grosor: float = 4, radio: float = RADIO) -> None:
    """Franja naranja pegada al borde (`izquierda` o `abajo`) de una caja redondeada: se recorta con la forma de la caja, así sigue sus esquinas."""
    c.saveState()
    p = c.beginPath()
    p.roundRect(x, y, w, h, radio)
    c.clipPath(p, stroke=0, fill=0)
    c.setFillColor(NARANJA)
    if donde == "izquierda":
        c.rect(x, y, grosor, h, stroke=0, fill=1)
    else:
        c.rect(x, y, w, grosor, stroke=0, fill=1)
    c.restoreState()


def _texto(c: canvas.Canvas, x: float, y: float, texto: str, fuente: str = NORMAL, tam: float = 8, color: Any = TEXTO, alinear: str = "i") -> None:
    c.setFont(fuente, tam)
    c.setFillColor(color)
    {"i": c.drawString, "d": c.drawRightString, "c": c.drawCentredString}[alinear](x, y, texto)


def _renglones(texto: str, fuente: str, tam: float, ancho: float) -> list[str]:
    return [l for p in str(texto).split("\n") for l in (simpleSplit(p, fuente, tam, ancho) or [""])]


def _logo(c: canvas.Canvas, x: float, y_arriba: float) -> float:
    """El logo de IDEAY con su esquina de arriba a la izquierda en (x, y_arriba); devuelve su alto."""
    from visor_rutas.bom import LOGO
    if not LOGO.is_file():
        return 0
    imagen = ImageReader(str(LOGO))
    ancho, alto = imagen.getSize()
    h = LOGO_ANCHO * alto / ancho
    c.drawImage(imagen, x, y_arriba - h, width=LOGO_ANCHO, height=h, mask="auto")
    return h


def _cabecera(c: canvas.Canvas, y: float, titulo: str, derecha: str = "", cab: dict[str, Any] | None = None) -> float:
    """Logo a la izquierda y UN solo cuadro: franja azul con el título, línea naranja y, si se dan los datos de la cabecera, debajo fecha, depto, moneda, empresa y tarifario.
    Devuelve la y debajo de la cabecera."""
    x0 = M + LOGO_ANCHO + 14
    w = PW - M - x0
    barra, cuerpo = 22, (32 if cab else 0)
    h = barra + 3 + cuerpo
    alto_logo = _logo(c, M, y)
    if alto_logo and alto_logo < h:
        pass
    _caja(c, x0, y - h, w, h, relleno=white, borde=BORDE)
    c.saveState()
    p = c.beginPath()
    p.roundRect(x0, y - h, w, h, RADIO)
    c.clipPath(p, stroke=0, fill=0)
    c.setFillColor(NAVY)
    c.rect(x0, y - barra, w, barra, stroke=0, fill=1)
    c.setFillColor(NARANJA)
    c.rect(x0, y - barra - 3, w, 3, stroke=0, fill=1)
    c.restoreState()
    _texto(c, x0 + 12, y - 15, titulo, NEGRITA, 10.5, white)
    if derecha:
        _texto(c, x0 + w - 12, y - 15, derecha, NEGRITA, 8.5, white, "d")
    if cab:
        for fila, items in enumerate((((12, "Fecha:", cab["fecha"]), (130, "Depto.:", cab["depto"]), (225, "Moneda:", cab["moneda"])), ((12, "Empresa:", cab["empresa"]), (130, "Tarifario:", cab["tarifario"])))):
            for dx, etiqueta, valor in items:
                yy = y - barra - 3 - 12 - 12 * fila
                _texto(c, x0 + dx, yy, etiqueta, NEGRITA, 7.5, NAVY)
                _texto(c, x0 + dx + c.stringWidth(etiqueta, NEGRITA, 7.5) + 4, yy, valor, NORMAL, 7.5)
    return y - max(h, alto_logo) - 8


def _barra(c: canvas.Canvas, y: float, texto: str, x: float = M, w: float = CW) -> float:
    """Barra azul de sección con franja naranja a la izquierda; devuelve la y debajo."""
    h = 20
    _caja(c, x, y - h, w, h, relleno=NAVY)
    _franja(c, x, y - h, w, h, "izquierda", 5)
    _texto(c, x + 16, y - 13.5, texto, NEGRITA, 9, white)
    return y - h


def _datos_cliente(c: canvas.Canvas, y: float, cab: dict[str, Any]) -> float:
    x, w = M, CW
    cliente = f"{cab['cliente']} — {cab['proyecto']}" if cab["proyecto"] else cab["cliente"]
    lineas_cliente = _renglones(cliente, NEGRITA, 7.5, w - 120)
    lineas_dir = _renglones(cab["direccion"], NORMAL, 7.5, w - 80)
    h = 8 + 10.5 * (1 + len(lineas_cliente) + len(lineas_dir)) + 3
    _caja(c, x, y - h, w, h, relleno=GRIS, borde=BORDE)
    _franja(c, x, y - h, w, h, "izquierda", 5)
    yy = y - 14
    for dx, etiqueta, valor in ((16, "Código Cliente:", cab["codigo_cliente"]), (190, "Ticket:", cab["ticket"]), (330, "Ejecutivo de Ventas:", cab["ejecutivo"])):
        _texto(c, x + dx, yy, etiqueta, NEGRITA, 7.5, NAVY)
        _texto(c, x + dx + c.stringWidth(etiqueta, NEGRITA, 7.5) + 4, yy, valor, NORMAL, 7.5)
    yy -= 10.5
    _texto(c, x + 16, yy, "Cliente / Proyecto:", NEGRITA, 7.5, NAVY)
    for l in lineas_cliente:
        _texto(c, x + 16 + 84, yy, l, NEGRITA, 7.5)
        yy -= 10.5
    _texto(c, x + 16, yy, "Dirección:", NEGRITA, 7.5, NAVY)
    for l in lineas_dir:
        _texto(c, x + 16 + 84, yy, l, NORMAL, 7.5)
        yy -= 10.5
    return y - h - 9


# --------------------------------------------------------------------------- página 1: capítulos y totales

COLUMNAS = (("Código", 58, "i"), ("Descripción", 258, "i"), ("U.M.", 40, "c"), ("Cant.", 46, "d"), ("Precio Unit.", 66, "d"), ("Subtotal", 72, "d"))
ALTO_TOTALES = 101                                                       # con la fila de imprevistos (88 sin ella)
ROTULOS = {"MATERIALES / MATERIA PRIMA": "Materiales / Materia Prima", "MANO DE OBRA E INSTALACIÓN": "Mano de Obra e Instalación"}


def _encabezado_tabla(c: canvas.Canvas, y: float) -> float:
    c.saveState()
    c.setFillColor(NAVY)
    c.rect(M, y - 15, CW, 15, stroke=0, fill=1)
    c.restoreState()
    x = M
    for nombre, ancho, alinear in COLUMNAS:
        _texto(c, x + (ancho - 6 if alinear == "d" else ancho / 2 if alinear == "c" else 6), y - 10.5, nombre, NEGRITA, 7.5, white, alinear)
        x += ancho
    return y - 15


def _capitulo(c: canvas.Canvas, y: float, i: int, capitulo: dict[str, Any], tot: dict[str, Any], sim: str, nueva_pagina: Any) -> float:
    titulo = f"CAPÍTULO {i + 1}: {capitulo['titulo']}"
    lineas = capitulo["lineas"]
    if y - 14 - 15 - 20 < M + 24:
        y = nueva_pagina()
    _texto(c, M, y - 9, titulo, NEGRITA, 9, NAVY)
    y = _encabezado_tabla(c, y - 14)
    for j, l in enumerate(lineas):
        desc = _renglones(l["descripcion"], NORMAL, 7.5, COLUMNAS[1][1] - 12)
        h = max(15, 4 + 9.5 * len(desc) + 2)
        if y - h < M + 24 + 17:
            y = nueva_pagina()
            _texto(c, M, y - 9, f"{titulo} (continúa)", NEGRITA, 9, NAVY)
            y = _encabezado_tabla(c, y - 14)
        if j % 2:
            c.saveState()
            c.setFillColor(FILA_ALT)
            c.rect(M, y - h, CW, h, stroke=0, fill=1)
            c.restoreState()
        centro = y - h / 2 - 2.6
        x = M
        valores = (l["codigo"], None, l["unidad"], _cantidad(l["cantidad"]), _dinero(sim, l["precio"]), _dinero(sim, tot["lineas"][i][j]))
        for (nombre, ancho, alinear), valor in zip(COLUMNAS, valores):
            px = x + (ancho - 6 if alinear == "d" else ancho / 2 if alinear == "c" else 6)
            if valor is None:
                for k, parte in enumerate(desc):
                    _texto(c, px, y - 10.5 - 9.5 * k, parte, NORMAL, 7.5)
            else:
                _texto(c, px, centro, valor, NEGRITA if nombre in ("Código", "Subtotal") else NORMAL, 7.5, alinear=alinear)
            x += ancho
        c.saveState()
        c.setStrokeColor(BORDE)
        c.setLineWidth(0.4)
        c.line(M, y - h, M + CW, y - h)
        c.restoreState()
        y -= h
    if not lineas:
        _texto(c, M + 6, y - 11, "Sin líneas", NORMAL, 7.5, TENUE)
        y -= 16
    c.saveState()
    c.setFillColor(SUBTOTAL)
    c.rect(M, y - 15, CW, 15, stroke=0, fill=1)
    c.restoreState()
    _texto(c, M + 64, y - 10.5, f"Subtotal {capitulo['titulo']}", NEGRITA, 7.5, NAVY)
    _texto(c, M + CW - 6, y - 10.5, _dinero(sim, tot["capitulos"][i]), NEGRITA, 7.5, NAVY, "d")
    return y - 15 - 10


def _alto_totales(tot: dict[str, Any]) -> float:
    return ALTO_TOTALES if tot["imprevistos_pct"] > 0 else ALTO_TOTALES - 13


def _bloque_final(c: canvas.Canvas, y: float, datos: dict[str, Any], tot: dict[str, Any], sim: str) -> None:
    """Notas a la izquierda y, a la derecha, UN solo cuadro con los capítulos, el subtotal directo, los imprevistos (solo si el Excel los cobra) y el total general."""
    h = _alto_totales(tot)
    ancho_r = 252
    x_r = M + CW - ancho_r
    ancho_n = CW - ancho_r - 12
    _caja(c, M, y - h, ancho_n, h, relleno=GRIS, borde=BORDE)                         # notas
    c.saveState()
    p = c.beginPath()
    p.roundRect(M, y - h, ancho_n, h, RADIO)
    c.clipPath(p, stroke=0, fill=0)
    c.setFillColor(NAVY)
    c.rect(M, y - 20, ancho_n, 20, stroke=0, fill=1)
    c.restoreState()
    _texto(c, M + 12, y - 13.5, "NOTAS Y CONDICIONES COMERCIALES", NEGRITA, 7.5, white)
    yy = y - 33
    for l in _renglones(datos["notas"], NORMAL, 7.5, ancho_n - 24)[:6]:
        _texto(c, M + 12, yy, l, NORMAL, 7.5)
        yy -= 10
    _caja(c, x_r, y - h, ancho_r, h, relleno=white, borde=BORDE)                      # el cuadro único de totales
    yy = y - 15
    for capitulo, valor in zip(datos["capitulos"], tot["capitulos"]):
        _texto(c, x_r + 14, yy, f"{ROTULOS.get(capitulo['titulo'], capitulo['titulo'])}:", NORMAL, 8, TENUE)
        _texto(c, x_r + ancho_r - 14, yy, _dinero(sim, valor), NORMAL, 8, TENUE, "d")
        yy -= 13
    c.saveState()
    c.setStrokeColor(BORDE)
    c.setLineWidth(0.8)
    c.line(x_r + 14, yy + 7, x_r + ancho_r - 14, yy + 7)
    c.restoreState()
    yy -= 5
    _texto(c, x_r + 14, yy, "Subtotal Directo:", NEGRITA, 8.5, NAVY)
    _texto(c, x_r + ancho_r - 14, yy, _dinero(sim, tot["subtotal_directo"]), NEGRITA, 8.5, NAVY, "d")
    if tot["imprevistos_pct"] > 0:
        yy -= 13
        _texto(c, x_r + 14, yy, f"Imprevistos / Admin ({tot['imprevistos_pct']:g}%):", NORMAL, 8, TENUE)
        _texto(c, x_r + ancho_r - 14, yy, _dinero(sim, tot["imprevistos"]), NORMAL, 8, TENUE, "d")
    alto_total = 28                                                       # la barra del total, pegada abajo y recortada con las esquinas del cuadro
    c.saveState()
    p = c.beginPath()
    p.roundRect(x_r, y - h, ancho_r, h, RADIO)
    c.clipPath(p, stroke=0, fill=0)
    c.setFillColor(NAVY)
    c.rect(x_r, y - h, ancho_r, alto_total, stroke=0, fill=1)
    c.setFillColor(NARANJA)
    c.rect(x_r, y - h, 6, alto_total, stroke=0, fill=1)
    c.restoreState()
    _texto(c, x_r + 20, y - h + 10.5, "TOTAL GENERAL:", NEGRITA, 10, white)
    _texto(c, x_r + ancho_r - 14, y - h + 10.5, _dinero(sim, tot["total"]), NEGRITA, 10, white, "d")
    _caja(c, x_r, y - h, ancho_r, h, borde=BORDE)                          # the border again over the bar


# --------------------------------------------------------------------------- última página: anexo técnico

def _anexo(c: canvas.Canvas, datos: dict[str, Any], mapa: bytes | None) -> None:
    cab, anexo, apro = datos["cabecera"], datos["anexo"], datos["aprobacion"]
    y = PH - M
    x0 = M + LOGO_ANCHO + 16
    alto_logo = _logo(c, M, y)
    _texto(c, M, y - alto_logo - 14, "Depto.:", NEGRITA, 7.5, NAVY)
    _texto(c, M + 38, y - alto_logo - 14, cab["depto"], NORMAL, 7.5)
    _texto(c, M, y - alto_logo - 25, "Fecha:", NEGRITA, 7.5, NAVY)
    _texto(c, M + 38, y - alto_logo - 25, cab["fecha"], NORMAL, 7.5)
    alto = 62
    _caja(c, x0, y - alto, PW - M - x0, alto, relleno=NAVY)
    _franja(c, x0, y - alto, PW - M - x0, alto, "abajo", 4)
    _texto(c, x0 + 16, y - 17, "ANEXO TÉCNICO Y RUTA PROYECTADA", NEGRITA, 7.5, HexColor("#C9D4E5"))
    for k, l in enumerate(_renglones(f"ANEXO TÉCNICO Y RUTA PROYECTADA - {cab['codigo_cliente']} {cab['cliente']}".replace("  ", " "), NEGRITA, 11, PW - M - x0 - 32)[:2]):
        _texto(c, x0 + 16, y - 31 - 13 * k, l, NEGRITA, 11, white)
    _texto(c, x0 + 16, y - 55, f"Proyecto: {cab['proyecto']}", NORMAL, 7, HexColor("#C9D4E5"))
    y -= max(alto + 14, alto_logo + 36)
    y = _barra(c, y, "DATOS TÉCNICOS DEL ENLACE") - 4
    filas = [("Origen de tráfico (MF)", anexo["origen_mf"], "Elaborado por", anexo["elaborado_por"]),
             ("Origen de Tráfico (Nodo)", anexo["origen_nodo"], "Coordenada Cliente", anexo["coordenada_cliente"]),
             ("Punto de conexión", anexo["punto_conexion"], "Ejecutivo de ventas", cab["ejecutivo"]),
             ("Ticket", cab["ticket"], "Código cliente", cab["codigo_cliente"]),
             ("Contactos", anexo["contacto"], "Teléfono contacto", anexo["telefono"])]
    anchos = (112, 160, 112, 156)
    alto_fila = 17
    top = y
    alturas = []
    for e1, v1, e2, v2 in filas:
        alturas.append(max(alto_fila, 6 + 9.5 * max(len(_renglones(v1, NORMAL, 7.5, anchos[1] - 12)), len(_renglones(v2, NORMAL, 7.5, anchos[3] - 12)))))
    lineas_dir = _renglones(cab["direccion"], NORMAL, 7.5, sum(anchos[1:]) - 12)
    alturas.append(max(alto_fila, 6 + 9.5 * len(lineas_dir)))
    total = sum(alturas)
    c.saveState()
    p = c.beginPath()
    p.roundRect(M, top - total, CW, total, RADIO)
    c.clipPath(p, stroke=0, fill=0)
    c.setFillColor(GRIS)
    c.rect(M, top - total, anchos[0], total, stroke=0, fill=1)
    c.rect(M + anchos[0] + anchos[1], top - total + alturas[-1], anchos[2], total - alturas[-1], stroke=0, fill=1)      # (the address row is one wide cell)
    c.restoreState()
    c.saveState()
    c.setStrokeColor(BORDE)
    c.setLineWidth(0.6)
    yy = top
    for a in alturas[:-1]:
        yy -= a
        c.line(M, yy, M + CW, yy)
    ultima = top - total + alturas[-1]
    c.line(M + anchos[0], top, M + anchos[0], top - total + 0)
    c.line(M + anchos[0] + anchos[1], top, M + anchos[0] + anchos[1], ultima)
    c.line(M + anchos[0] + anchos[1] + anchos[2], top, M + anchos[0] + anchos[1] + anchos[2], ultima)
    c.restoreState()
    _caja(c, M, top - total, CW, total, borde=BORDE)
    yy = top
    for (e1, v1, e2, v2), a in zip(filas, alturas):
        base = yy - a / 2 - 2.6
        _texto(c, M + 8, base, e1, NEGRITA, 7.5, NAVY)
        for k, l in enumerate(_renglones(v1, NORMAL, 7.5, anchos[1] - 12)):
            _texto(c, M + anchos[0] + 6, yy - 11.5 - 9.5 * k, l, NORMAL, 7.5)
        _texto(c, M + anchos[0] + anchos[1] + 8, base, e2, NEGRITA, 7.5, NAVY)
        for k, l in enumerate(_renglones(v2, NORMAL, 7.5, anchos[3] - 12)):
            _texto(c, M + sum(anchos[:3]) + 6, yy - 11.5 - 9.5 * k, l, NORMAL, 7.5)
        yy -= a
    _texto(c, M + 8, yy - alturas[-1] / 2 - 2.6, "Dirección", NEGRITA, 7.5, NAVY)
    for k, l in enumerate(lineas_dir):
        _texto(c, M + anchos[0] + 6, yy - 11.5 - 9.5 * k, l, NORMAL, 7.5)
    y = top - total - 16
    y = _barra(c, y, "ESQUEMA DE RUTA PROYECTADA") - 4
    firmas = 78
    disponible = y - (M + 30) - firmas
    if mapa:                                                              # the map fills the width of the box; if it is taller than the room left, the top and bottom are cut
        imagen = ImageReader(io.BytesIO(mapa))
        iw, ih = imagen.getSize()
        w = CW - 12
        escala = w / iw
        h = min(ih * escala, disponible - 12)
        caja_h = h + 12
        _caja(c, M, y - caja_h, CW, caja_h, relleno=white, borde=BORDE)
        c.saveState()
        p = c.beginPath()
        p.roundRect(M + 6, y - 6 - h, w, h, 3)
        c.clipPath(p, stroke=0, fill=0)
        c.drawImage(imagen, M + 6, y - 6 - h - (ih * escala - h) / 2, width=w, height=ih * escala)
        c.restoreState()
        y -= caja_h
    else:
        _caja(c, M, y - 60, CW, 60, relleno=GRIS, borde=BORDE)
        _texto(c, PW / 2, y - 34, "Mapa no disponible", NORMAL, 9, TENUE, "c")
        y -= 60
    y -= 26
    for cx, rotulo, nombre, cargo in ((M + CW * 0.25, "Aprobado Equipos y Sistemas:", apro["equipos_nombre"], apro["equipos_cargo"]),
                                     (M + CW * 0.75, "Aprobado por Cliente:", apro["cliente_nombre"], apro["cliente_cargo"])):
        _texto(c, cx, y, rotulo, NEGRITA, 8, TEXTO, "c")
        c.saveState()
        c.setStrokeColor(NAVY)
        c.setLineWidth(1.1)
        c.line(cx - 120, y - 34, cx + 120, y - 34)
        c.restoreState()
        _texto(c, cx, y - 46, nombre, NEGRITA, 8.5, NAVY, "c")
        _texto(c, cx, y - 57, cargo, NORMAL, 7.5, TENUE, "c")


# --------------------------------------------------------------------------- entrada

def construir_pdf(registro: dict[str, Any], mapa: bytes | None) -> bytes:
    """El PDF del BOM (bytes). `registro` es el de bom.obtener: sus datos y los totales ya calculados."""
    datos, tot = registro["datos"], registro["totales"]
    cab, sim = datos["cabecera"], datos["simbolo"]
    numero = registro.get("numero") or "BOM"
    salida = io.BytesIO()
    c = _Lienzo(salida, pagesize=LETTER, pageCompression=1)
    c.numero = numero
    c.setTitle(f"Presupuesto {numero} - {cab['cliente']}")
    c.setAuthor(cab["empresa"] or "")

    def nueva_pagina() -> float:
        c.showPage()
        return _cabecera(c, PH - M, "PRESUPUESTO DE OBRA & BOM", numero)

    y = _cabecera(c, PH - M, "PRESUPUESTO DE OBRA & BOM", numero, cab)
    y = _datos_cliente(c, y, cab)
    for i, capitulo in enumerate(datos["capitulos"]):
        y = _capitulo(c, y, i, capitulo, tot, sim, nueva_pagina)
    if y - _alto_totales(tot) < M + 24:                                         # the closing block never splits: it goes whole to the next page
        y = nueva_pagina()
    _bloque_final(c, y, datos, tot, sim)
    c.showPage()
    _anexo(c, datos, mapa)
    c.showPage()
    c.save()
    return salida.getvalue()
