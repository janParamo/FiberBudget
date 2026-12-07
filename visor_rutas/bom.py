"""Formato BOM del presupuesto de fibra: los mismos datos del presupuesto del visor en el formato nuevo (cabecera, 2 capítulos, totales y anexo técnico con el mapa).

Cada presupuesto del visor tiene su BOM en la tabla redes.presupuesto_bom (migración 045):
  - se hace SOLO a partir del Excel del presupuesto (`leer_excel`): al generar el presupuesto, o la primera vez que se abre uno viejo del historial;
  - si el Excel cambia y se vuelve a subir (su md5 ya no es el guardado), el BOM se rehace con el Excel nuevo;
  - se puede corregir a mano (`guardar_edicion`): cambiar un dato, borrar una línea o agregar otra. Lo corregido queda guardado hasta que el Excel cambie;
  - el PDF (`pdf`) se dibuja directo con reportlab (bom_pdf.py); queda guardado y se borra con cualquier cambio.
Los totales NUNCA se guardan: se calculan de las líneas (`totales`), así que no pueden quedar distintos de lo que se ve.
"""
import hashlib
import io
import logging
import math
import re
import zipfile
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from visor_rutas import almacen_archivos

log = logging.getLogger(__name__)

CAPITULOS = ("MATERIALES / MATERIA PRIMA", "MANO DE OBRA E INSTALACIÓN")        # el desplazamiento es una línea más de la mano de obra
MAX_LINEAS = 200
LOGO = Path(__file__).resolve().parents[1] / "templates" / "ideay_logo.png"
CAMPOS_CABECERA = ("fecha", "depto", "moneda", "empresa", "tarifario", "codigo_cliente", "ticket", "ejecutivo", "cliente", "proyecto", "direccion")
CAMPOS_ANEXO = ("origen_mf", "origen_nodo", "coordenada_cliente", "punto_conexion", "elaborado_por", "contacto", "telefono")
CAMPOS_APROBACION = ("equipos_nombre", "equipos_cargo", "cliente_nombre", "cliente_cargo")
DEFECTOS = {"empresa": "IDEAY", "tarifario": "PRECIARIO PAGO FIJO", "moneda": "Córdobas (C$ NIO)", "simbolo": "C$", "proyecto": "Instalacion de UM a cliente final",
            "codigo_sin_catalogo": "PC0000", "aprobador": "Ing. Otto Shaffer Díaz",
            "cargo": "Gerente General Equipos y Sistemas S.A", "notas": "Precios base en Córdobas (NIO). Validez de presupuesto: 30 días calendario.\nSujeto a verificación en sitio."}


class BomError(Exception):
    """Algo que se le dice a la persona en una frase (datos no válidos, presupuesto que no existe...)."""


def configuracion() -> dict[str, Any]:
    import main
    return {**DEFECTOS, **(main.load_rules(main.settings.rules_path).get("bom") or {})}


# --------------------------------------------------------------------------- números y totales

def _numero(valor: Any) -> float | None:
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor) if math.isfinite(valor) else None
    try:
        n = float(str(valor).replace(",", "").strip())
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def _dec(valor: Any) -> Decimal:
    n = _numero(valor)
    return Decimal(repr(n)) if n is not None else Decimal(0)


def _redondear(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def total_linea(linea: dict[str, Any]) -> Decimal:
    return _redondear(_dec(linea.get("cantidad")) * _dec(linea.get("precio")))


def totales(datos: dict[str, Any]) -> dict[str, Any]:
    """Subtotal de cada capítulo, subtotal directo, imprevistos y total (a 2 decimales); el total de cada línea va en `lineas`."""
    subtotales = [sum((total_linea(l) for l in c["lineas"]), Decimal(0)) for c in datos["capitulos"]]
    directo = sum(subtotales, Decimal(0))
    pct = _dec(datos.get("imprevistos_pct"))                      # 0 unless the Excel itself charges it (its «Alcaldía»)
    imprevistos = _redondear(directo * pct / 100)
    return {"capitulos": [float(s) for s in subtotales], "lineas": [[float(total_linea(l)) for l in c["lineas"]] for c in datos["capitulos"]],
            "subtotal_directo": float(directo), "imprevistos_pct": float(pct), "imprevistos": float(imprevistos), "total": float(directo + imprevistos)}


# --------------------------------------------------------------------------- limpieza de lo que escribe la persona

def _texto(valor: Any, largo: int) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", "" if valor is None else str(valor)).strip()[:largo]


def _cantidad(valor: Any, campo: str, tope: float = 1e9) -> float:
    if valor in (None, ""):
        return 0.0
    n = _numero(valor)
    if n is None or n < 0 or n > tope:
        raise BomError(f"«{campo}» no es un número válido (0 o más)")
    return round(n, 4)


def _dos_capitulos(capitulos: Any) -> Any:
    """Los BOM hechos cuando había un capítulo 3 (logística): sus líneas pasan al final del capítulo 2."""
    if isinstance(capitulos, list) and len(capitulos) == 3 and all(isinstance(c, dict) and isinstance(c.get("lineas"), list) for c in capitulos):
        return [capitulos[0], {**capitulos[1], "lineas": capitulos[1]["lineas"] + capitulos[2]["lineas"]}]
    return capitulos


def normalizar(datos: Any) -> dict[str, Any]:
    """Los datos como los manda la página, limpios y con la forma exacta del formato (BomError con una frase si algo no sirve)."""
    if not isinstance(datos, dict):
        raise BomError("Los datos del presupuesto no son válidos")
    cab, anexo, apro = (datos.get(k) if isinstance(datos.get(k), dict) else {} for k in ("cabecera", "anexo", "aprobacion"))
    capitulos = _dos_capitulos(datos.get("capitulos"))
    if not isinstance(capitulos, list) or len(capitulos) != len(CAPITULOS):
        raise BomError("El formato tiene dos capítulos: materiales y mano de obra")
    limpios = []
    for titulo, capitulo in zip(CAPITULOS, capitulos):
        lineas = capitulo.get("lineas") if isinstance(capitulo, dict) else None
        if not isinstance(lineas, list) or len(lineas) > MAX_LINEAS:
            raise BomError(f"Un capítulo admite hasta {MAX_LINEAS} líneas")
        salida = []
        for i, l in enumerate(lineas, 1):
            if not isinstance(l, dict):
                raise BomError("Una línea no es válida")
            descripcion = _texto(l.get("descripcion"), 300)
            if not descripcion:
                raise BomError(f"{titulo.capitalize()}: la línea {i} no tiene descripción")
            salida.append({"codigo": _texto(l.get("codigo"), 30), "descripcion": descripcion, "unidad": _texto(l.get("unidad"), 20),
                           "cantidad": _cantidad(l.get("cantidad"), f"Cantidad de «{descripcion[:40]}»"),
                           "precio": _cantidad(l.get("precio"), f"Precio de «{descripcion[:40]}»")})
        limpios.append({"titulo": titulo, "lineas": salida})
    pct = _numero(datos.get("imprevistos_pct") or 0)
    if pct is None or not 0 <= pct <= 100:
        raise BomError("Imprevistos / Admin es un porcentaje entre 0 y 100")
    return {"version": 1, "simbolo": _texto(datos.get("simbolo"), 6) or "C$",
            "cabecera": {k: _texto(cab.get(k), 200) for k in CAMPOS_CABECERA},
            "capitulos": limpios, "imprevistos_pct": round(pct, 4), "notas": _texto(datos.get("notas"), 2000),
            "anexo": {k: _texto(anexo.get(k), 200) for k in CAMPOS_ANEXO},
            "aprobacion": {k: _texto(apro.get(k), 200) for k in CAMPOS_APROBACION}}


# --------------------------------------------------------------------------- del Excel al BOM

def _valor_de_etiqueta(hoja: Any, etiquetas: list[str]) -> str:
    """El valor que acompaña a una etiqueta de la hoja «Ruta proyectada» («Ticket: X» en la misma celda, o el valor en la siguiente celda con algo)."""
    from excel_generator import _find_route_label
    try:
        celda = _find_route_label(hoja, etiquetas)
    except ValueError:
        return ""
    texto = str(celda.value or "")
    if ":" in texto:
        return texto.split(":", 1)[1].strip()
    for columna in range(celda.column + 1, hoja.max_column + 6):
        otra = hoja.cell(celda.row, columna).value
        if otra not in (None, ""):
            return str(otra).strip()
    return ""


def _extraer_mapa(xlsx: Path) -> bytes | None:
    """La imagen de la ruta que trae el Excel: la más grande de sus imágenes (los logos son chicos); None si no hay mapa."""
    from PIL import Image
    mejor: tuple[int, bytes] | None = None
    with zipfile.ZipFile(xlsx) as z:
        for nombre in z.namelist():
            if not nombre.startswith("xl/media/") or not nombre.lower().endswith((".png", ".jpg", ".jpeg")):
                continue
            crudo = z.read(nombre)
            try:
                with Image.open(io.BytesIO(crudo)) as im:
                    area = im.width * im.height
                    ancho, alto = im.size
            except Exception:                                                              # noqa: BLE001 - not an image Pillow reads
                continue
            if ancho >= 400 and alto >= 250 and (mejor is None or area > mejor[0]):
                mejor = (area, crudo)
    return mejor[1] if mejor else None


def _pct_del_excel(xlsx: Path) -> float:
    """El porcentaje que el propio Excel cobra como «Alcaldía» sobre su subtotal (10 % cuando la plantilla lo aplica, 0 cuando no): el BOM cobra lo mismo, ni más ni menos, y así su total
    es el del Excel. 0 si el Excel no tiene los valores calculados."""
    from visor_rutas import presupuesto_visor
    try:
        valores = {t["clave"]: t["valor"] for t in presupuesto_visor.resumen_presupuesto(xlsx, True)["totales"]}
    except Exception:                                                                    # noqa: BLE001 - an odd workbook: no imprevistos rather than a wrong one
        return 0.0
    alcaldia, subtotal = valores.get("alcaldia"), valores.get("subtotal")
    return round(alcaldia / subtotal * 100, 2) if alcaldia and subtotal else 0.0


def leer_excel(xlsx: Path) -> tuple[dict[str, Any], bytes | None, list[str]]:
    """(datos del BOM, mapa, avisos) de un Excel de presupuesto del visor. Las líneas son las de MANO DE OBRA (con el desplazamiento) y MATERIALES con cantidad mayor que 0; los imprevistos son los que el Excel cobra como «Alcaldía» (0 si no los cobra). Los valores son los que dejó LibreOffice al calcular."""
    import main
    from openpyxl import load_workbook
    from excel_generator import _client_name_cell, _comment_cell, _normalized
    from visor_rutas.comentario_ticket import extraer_campos
    from visor_rutas.presupuesto_visor import _es_formula
    cfg = configuracion()
    reglas = main.load_rules(main.settings.rules_path)
    campos = reglas["route_sheet"]["fields"]
    formulas = load_workbook(xlsx, data_only=False)
    valores = load_workbook(xlsx, data_only=True)
    ruta, pres_f, pres_v = formulas[reglas["route_sheet"]["sheet"]], formulas["Presupuesto"], valores["Presupuesto"]
    avisos: list[str] = []

    def etiqueta(campo: str) -> str:
        return _valor_de_etiqueta(ruta, campos[campo])

    def leer(fila: int, columna: int) -> Any:
        if _es_formula(pres_f.cell(fila, columna).value) and pres_v.cell(fila, columna).value is None:
            return None                                          # a formula nobody calculated (the Excel was never opened by LibreOffice / Excel)
        return pres_v.cell(fila, columna).value

    capitulos: list[list[dict[str, Any]]] = [[], []]
    actual = None
    sin_calcular = 0
    for fila in range(1, pres_f.max_row + 1):
        titulo = _normalized(pres_f.cell(fila, 3).value)
        if titulo in ("mano de obra", "materiales"):
            actual = 1 if titulo == "mano de obra" else 0
            continue
        if titulo in ("alcaldia", "subtotal", "costo total", "total") or (titulo.startswith(("alcaldia", "costo total"))):
            actual = None
        if actual is None or not pres_f.cell(fila, 5).value:
            continue
        cantidad = _numero(leer(fila, 7))
        if cantidad is None and _es_formula(pres_f.cell(fila, 7).value):
            sin_calcular += 1
            continue
        if not cantidad or cantidad < 0:
            continue
        descripcion = " ".join(str(pres_f.cell(fila, 5).value).split())
        codigo = str(leer(fila, 4) or "").strip()
        precio = _numero(leer(fila, 8))
        if precio is None:
            sin_calcular += 1
        capitulos[actual].append({"codigo": codigo if codigo and _normalized(codigo) != "verificar" else cfg["codigo_sin_catalogo"],
                                    "descripcion": descripcion, "unidad": str(leer(fila, 6) or "und").strip() or "und", "cantidad": round(cantidad, 4), "precio": round(precio or 0.0, 2)})
    if sin_calcular:
        avisos.append("El Excel no tiene todos los valores calculados (falta LibreOffice o abrirlo en Excel): al guardarlo con sus valores, vuelva a subirlo para rehacer este formato")
    depto = next((str(c.value).split(":", 1)[1].strip() for fila in pres_f.iter_rows(min_row=1, max_row=15) for c in fila
                  if isinstance(c.value, str) and _normalized(c.value).startswith("departamento")), "") or "Managua"
    try:
        comentario = str(pres_f[_comment_cell(pres_f)].value or "")
    except ValueError:
        comentario = ""
    nombre_cliente = str(pres_f[_client_name_cell(pres_f)].value or "").strip()
    codigo_cliente = etiqueta("client_code")
    datos = {"version": 1, "simbolo": cfg["simbolo"],
             "cabecera": {"fecha": date.today().isoformat(), "depto": depto, "moneda": cfg["moneda"], "empresa": cfg["empresa"], "tarifario": cfg["tarifario"],
                          "codigo_cliente": codigo_cliente, "ticket": etiqueta("ticket_id"), "ejecutivo": etiqueta("sales_exec"), "cliente": nombre_cliente,
                          "proyecto": cfg["proyecto"], "direccion": extraer_campos(comentario, True).get("address", "")},
             "capitulos": [{"titulo": t, "lineas": l} for t, l in zip(CAPITULOS, capitulos)], "imprevistos_pct": _pct_del_excel(xlsx), "notas": cfg["notas"],
             "anexo": {"origen_mf": etiqueta("origin_node"), "origen_nodo": etiqueta("traffic_node"), "coordenada_cliente": etiqueta("client_coordinates"),
                       "punto_conexion": etiqueta("connection_point"), "elaborado_por": etiqueta("prepared_by"), "contacto": etiqueta("contact_name"),
                       "telefono": etiqueta("contact_phone")},
             "aprobacion": {"equipos_nombre": cfg["aprobador"], "equipos_cargo": cfg["cargo"], "cliente_nombre": f"{codigo_cliente} {nombre_cliente}".strip(),
                            "cliente_cargo": "Cliente"}}
    return datos, _extraer_mapa(xlsx), avisos


# --------------------------------------------------------------------------- la base de datos

def clave_de(xlsx: Path) -> str:
    """La clave del presupuesto: su ruta dentro de output/visor (la del almacén de archivos)."""
    from visor_rutas import presupuesto_visor
    return Path(xlsx).resolve().relative_to(presupuesto_visor.carpeta_visor().resolve()).as_posix()


def _md5(xlsx: Path) -> str:
    return hashlib.md5(Path(xlsx).read_bytes()).hexdigest()


def _numero_pres(fila: dict[str, Any]) -> str:
    return f"PRES-{fila['anio']}-{fila['consecutivo']:03d}"


def _registro(fila: dict[str, Any], **extra: Any) -> dict[str, Any]:
    datos = {**fila["datos"], "capitulos": _dos_capitulos(fila["datos"].get("capitulos"))}
    return {"archivo": fila["archivo"], "numero": _numero_pres(fila), "datos": datos, "totales": totales(datos), "editado": fila["editado"], "editado_por": fila["editado_por"],
            "modificado": fila["modificado_en"].isoformat(timespec="seconds"), "tiene_mapa": bool(fila.get("tiene_mapa")), "persistido": True,
            "regenerado": False, "reemplazo_ediciones": False, "avisos": [], **extra}


_COLUMNAS = "archivo, anio, consecutivo, datos, excel_md5, editado, editado_por, modificado_en, mapa IS NOT NULL AS tiene_mapa"


def _guardar_generado(con: Any, clave: str, datos: dict[str, Any], mapa: bytes | None, md5: str) -> dict[str, Any]:
    """Inserta el BOM de un presupuesto (con el siguiente número del año) o lo rehace: conserva su número, quita lo editado a mano y el PDF viejo."""
    from psycopg import errors
    from psycopg.types.json import Jsonb
    anio = datetime.now().year
    for _ in range(5):
        try:
            return con.execute(
                "INSERT INTO redes.presupuesto_bom (archivo, anio, consecutivo, datos, mapa, excel_md5) "
                "SELECT %s, %s, coalesce(max(consecutivo), 0) + 1, %s, %s, %s FROM redes.presupuesto_bom WHERE anio = %s "
                "ON CONFLICT (archivo) DO UPDATE SET datos = EXCLUDED.datos, mapa = EXCLUDED.mapa, excel_md5 = EXCLUDED.excel_md5, editado = false, editado_por = NULL, "
                "pdf = NULL, modificado_en = now() RETURNING " + _COLUMNAS,
                (clave, anio, Jsonb(datos), mapa, md5, anio)).fetchone()
        except errors.UniqueViolation:                       # another budget took that number at the same time: the next one
            continue
    raise BomError("No se pudo asignar el número del presupuesto")


def obtener(xlsx: Path, con: Any = None, forzar: bool = False) -> dict[str, Any]:
    """El BOM de un presupuesto. Lo hace si no existe (los presupuestos viejos del historial) o si el Excel cambió desde que se hizo (su md5), y con `forzar` siempre.
    Sin base de datos devuelve el BOM recién leído del Excel, con persistido False (no se puede guardar ni editar)."""
    clave, md5 = clave_de(xlsx), _md5(xlsx)
    conexion, propia = almacen_archivos._conexion(con)
    try:
        previa = None
        if conexion is not None:
            previa = conexion.execute(f"SELECT {_COLUMNAS} FROM redes.presupuesto_bom WHERE archivo = %s", (clave,)).fetchone()
            if previa and previa["excel_md5"] == md5 and not forzar:
                return _registro(previa)
        datos, mapa, avisos = leer_excel(xlsx)
        datos = normalizar(datos)
        if conexion is None:
            return {"archivo": clave, "numero": None, "datos": datos, "totales": totales(datos), "editado": False, "editado_por": None, "modificado": None,
                    "tiene_mapa": mapa is not None, "persistido": False, "regenerado": False, "reemplazo_ediciones": False, "avisos": avisos}
        fila = _guardar_generado(conexion, clave, datos, mapa, md5)
        return _registro(fila, regenerado=previa is not None, reemplazo_ediciones=bool(previa and previa["editado"]), avisos=avisos)
    finally:
        if propia:
            conexion.close()


def generar_y_guardar(xlsx: Path, con: Any = None) -> None:
    """Al generar un presupuesto: su BOM. Nunca lanza (el presupuesto ya está hecho; el BOM se rehace al abrirlo si esto falló)."""
    try:
        obtener(xlsx, con, forzar=True)
    except Exception as exc:                                                              # noqa: BLE001
        log.warning("BOM de %s no generado (%s): %s", Path(xlsx).name, type(exc).__name__, str(exc).strip()[:160])


def guardar_edicion(xlsx: Path, datos: Any, usuario: str = "", con: Any = None) -> dict[str, Any]:
    """Lo que la persona corrigió a mano (BomError con una frase si algo no sirve); el PDF viejo se borra."""
    from psycopg.types.json import Jsonb
    limpios = normalizar(datos)
    conexion, propia = almacen_archivos._conexion(con)
    if conexion is None:
        raise BomError("No hay base de datos para guardar los cambios")
    try:
        fila = conexion.execute(
            "UPDATE redes.presupuesto_bom SET datos = %s, editado = true, editado_por = %s, pdf = NULL, modificado_en = now() WHERE archivo = %s RETURNING " + _COLUMNAS,
            (Jsonb(limpios), _texto(usuario, 80) or None, clave_de(xlsx))).fetchone()
        if fila is None:
            raise BomError("Este presupuesto todavía no tiene su formato BOM: ábralo primero")
        return _registro(fila)
    finally:
        if propia:
            conexion.close()


def mapa(xlsx: Path, con: Any = None) -> bytes | None:
    conexion, propia = almacen_archivos._conexion(con)
    try:
        if conexion is None:
            return leer_excel(xlsx)[1]
        fila = conexion.execute("SELECT mapa FROM redes.presupuesto_bom WHERE archivo = %s", (clave_de(xlsx),)).fetchone()
        return bytes(fila["mapa"]) if fila and fila["mapa"] else None
    finally:
        if propia:
            conexion.close()


def borrar(xlsx_clave: str, con: Any = None) -> None:
    conexion, propia = almacen_archivos._conexion(con)
    if conexion is None:
        return
    try:
        conexion.execute("DELETE FROM redes.presupuesto_bom WHERE archivo = %s", (xlsx_clave,))
    except Exception as exc:                                                              # noqa: BLE001
        log.warning("BOM: no se borró %s (%s)", xlsx_clave, type(exc).__name__)
    finally:
        if propia:
            conexion.close()


def borrar_viejos(dias: float, con: Any = None) -> int:
    """Quita los BOM de presupuestos con más de `dias` días (la misma regla que los Excel del almacén)."""
    conexion, propia = almacen_archivos._conexion(con)
    if conexion is None:
        return 0
    try:
        return conexion.execute("DELETE FROM redes.presupuesto_bom WHERE creado_en < now() - make_interval(secs => %s)", (float(dias) * 86400,)).rowcount
    except Exception as exc:                                                              # noqa: BLE001
        log.warning("BOM: no se limpiaron los viejos (%s)", type(exc).__name__)
        return 0
    finally:
        if propia:
            conexion.close()


# --------------------------------------------------------------------------- PDF

def pdf(xlsx: Path, con: Any = None) -> tuple[bytes, str]:
    """(PDF, nombre) del BOM; el que ya está hecho se reutiliza hasta que algo cambie. Se dibuja directo (bom_pdf), sin LibreOffice."""
    from visor_rutas import bom_pdf
    registro = obtener(xlsx, con)
    nombre = f"{registro['numero'] or 'BOM'}_{Path(xlsx).stem}.pdf"
    conexion, propia = almacen_archivos._conexion(con)
    try:
        if conexion is not None:
            guardado = conexion.execute("SELECT pdf FROM redes.presupuesto_bom WHERE archivo = %s", (registro["archivo"],)).fetchone()
            if guardado and guardado["pdf"]:
                return bytes(guardado["pdf"]), nombre
        contenido = bom_pdf.construir_pdf(registro, mapa(xlsx, con))
        if conexion is not None:
            from psycopg.types.json import Jsonb
            conexion.execute("UPDATE redes.presupuesto_bom SET pdf = %s WHERE archivo = %s AND datos = %s",       # not if it was edited while the PDF was being made
                             (contenido, registro["archivo"], Jsonb(registro["datos"])))
        return contenido, nombre
    finally:
        if propia:
            conexion.close()
