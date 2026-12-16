"""Imágenes de los diagramas exportadas por el propio Visio: más fieles que la conversión de LibreOffice, que descoloca textos y figuras (sobre todo en los .vsd).

Se hacen en una PC con Visio (`herramientas/exportar_svg_visio.py`), que deja uno o varios .zip con `<md5>.svg` (el md5 del archivo Visio, el mismo que
identifica al diagrama en la base). Un administrador o verificador los sube en «Actualizar diagramas Visio» (`subir_zip`) y el visor los muestra en lugar de
la conversión de LibreOffice (`fusion.diagrama_mejor`). Los datos (textos, mufas, anclas, búsqueda, splitters) siguen saliendo del .odg: por eso una imagen
solo se acepta si su página mide lo mismo que la del .odg, y el anillo de la mufa cae en el mismo lugar.

Se guardan en el almacén (espacio `diagramas_visio`, clave `<md5>.svg.gz`, comprimidas: un SVG de Visio pesa varios MB y se comprime a un décimo) y en
`datos/cache/diagramas_visio/<md5>.svg` como copia local desechable.
"""
import gzip
import io
import logging
import re
import zipfile
from pathlib import Path
from typing import Any

from config import BASE_DIR
from visor_rutas import almacen_archivos

log = logging.getLogger(__name__)

ESPACIO = "diagramas_visio"
CACHE_VISIO = BASE_DIR / "datos" / "cache" / "diagramas_visio"
RE_MD5 = re.compile(r"^[0-9a-f]{32}$")
MAX_SVG = 80 * 1024 * 1024
MAX_TOTAL_ZIP = 1500 * 1024 * 1024
MAX_ARCHIVOS_ZIP = 2000
TOLERANCIA = 0.01                   # 1 % of the page (Visio writes inches with 4-6 decimals)
TOLERANCIA_MIN_CM = 0.2
CM_POR = {"in": 2.54, "cm": 1.0, "mm": 0.1, "pt": 2.54 / 72, "pc": 2.54 / 6, "px": 2.54 / 96, "": 2.54 / 96}
RE_SVG_RAIZ = re.compile(rb"<svg\b[^>]*>", re.S)
RE_PELIGRO = re.compile(rb"<script\b|javascript:|\bon(load|error|click|mouseover)\s*=", re.I)


def _md5(md5: str) -> str:
    md5 = str(md5 or "").lower()
    if not RE_MD5.match(md5):
        raise ValueError("Identificador de diagrama no válido")
    return md5


def ruta(md5: str) -> Path:
    return CACHE_VISIO / f"{_md5(md5)}.svg"


def _clave(md5: str) -> str:
    return f"{_md5(md5)}.svg.gz"


def tamano_svg_cm(datos: bytes) -> tuple[float, float] | None:
    """(width, height) in cm of the root <svg>, from its width / height attributes; None without absolute sizes."""
    raiz = RE_SVG_RAIZ.search(datos[:20000])
    if not raiz:
        return None
    medidas = []
    for atributo in (rb"width", rb"height"):
        m = re.search(rb"\s" + atributo + rb'\s*=\s*["\']\s*([\d.]+)\s*(in|cm|mm|pt|pc|px)?\s*["\']', raiz.group(0))
        if not m:
            return None
        try:
            medidas.append(float(m.group(1)) * CM_POR[(m.group(2) or b"").decode()])
        except ValueError:
            return None
    return medidas[0], medidas[1]


def motivo_rechazo(datos: bytes) -> str | None:
    """None if `datos` is an SVG the viewer can show; else why not."""
    if not datos:
        return "está vacío"
    if len(datos) > MAX_SVG:
        return f"pesa más de {MAX_SVG // (1024 * 1024)} MB"
    inicio = datos[:4000].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not (inicio.startswith(b"<?xml") or inicio.startswith(b"<svg") or inicio.startswith(b"<!")) or not RE_SVG_RAIZ.search(datos[:20000]):
        return "no es una imagen SVG"
    if RE_PELIGRO.search(datos):
        return "trae código (script) y no se acepta"
    if tamano_svg_cm(datos) is None:
        return "no dice el tamaño de página (ancho y alto)"
    return None


def coincide_pagina(datos: bytes, ancho_cm: float, alto_cm: float) -> bool:
    """The SVG's page measures like the diagram's (.odg) page, within 1 %: the anchors of the mufas fall in the same place."""
    medida = tamano_svg_cm(datos)
    if medida is None:
        return False
    return all(abs(a - b) <= max(TOLERANCIA_MIN_CM, TOLERANCIA * b) for a, b in zip(medida, (ancho_cm, alto_cm)))


def _escribir_local(md5: str, datos: bytes) -> Path:
    destino = ruta(md5)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    temporal.write_bytes(datos)
    temporal.replace(destino)
    return destino


def guardar(md5: str, datos: bytes, con: Any = None) -> Path:
    """Keeps the Visio image of diagram `md5` (local copy + store, compressed). It does not validate: see motivo_rechazo / coincide_pagina."""
    md5 = _md5(md5)
    destino = _escribir_local(md5, datos)
    almacen_archivos.guardar(ESPACIO, _clave(md5), gzip.compress(datos, 6), con)
    return destino


def imagen(md5: str) -> Path | None:
    """The local file of the Visio image of `md5` (written from the store when only the store has it), or None when there is none."""
    destino = ruta(md5)
    if destino.is_file() and destino.stat().st_size > 0:
        return destino
    comprimido = almacen_archivos.leer(ESPACIO, _clave(md5))
    if not comprimido:
        return None
    try:
        return _escribir_local(md5, gzip.decompress(comprimido))
    except (OSError, EOFError, gzip.BadGzipFile) as exc:
        log.warning("Imagen Visio %s no se pudo restaurar (%s)", md5, type(exc).__name__)
        return None


def hay_imagen(md5: str) -> bool:
    return imagen(md5) is not None


def cuantas() -> int:
    """How many diagrams have a Visio image (the store when it is available, else the local folder)."""
    resumen = almacen_archivos.resumen()
    if resumen:
        return int(resumen.get(ESPACIO, {}).get("archivos", 0))
    return sum(1 for _ in CACHE_VISIO.glob("*.svg")) if CACHE_VISIO.is_dir() else 0


def _actual(md5: str) -> bytes | None:
    archivo = imagen(md5)
    try:
        return archivo.read_bytes() if archivo else None
    except OSError:
        return None


def revisar(md5: str, datos: bytes) -> str | None:
    """None if `datos` can be the Visio image of diagram `md5` (a clean SVG whose page measures like its .odg); else why not."""
    from visor_rutas import fusion
    motivo = motivo_rechazo(datos)
    if motivo:
        return motivo
    odg = fusion.ruta_odg(md5)
    if not odg.is_file():
        return "ese diagrama no está en la base de diagramas (suba antes el Visio y actualice la base)"
    ancho, alto = fusion._tamano_pagina_cm(odg)
    if not coincide_pagina(datos, ancho, alto):
        medida = tamano_svg_cm(datos)
        return f"no mide lo mismo que el diagrama ({medida[0]:.1f} × {medida[1]:.1f} cm en vez de {ancho:.1f} × {alto:.1f} cm)"
    return None


def subir_zip(con: Any, actor: dict[str, Any], *, subida_id: str, nombre: str = "") -> dict[str, Any]:
    """Takes the Visio images of an uploaded .zip (made by herramientas/exportar_svg_visio.py): each `<md5>.svg` (in any folder of the zip) that fits its
    diagram is kept. {"agregados": [md5...], "reemplazados": [md5...], "rechazados": [{nombre, motivo}], "total": how many diagrams have one now}."""
    from visor_rutas import subidas
    from visor_rutas.redes import usuarios
    from visor_rutas.redes.db import DatosInvalidos, SinPermiso
    if not usuarios.puede_subir(actor):
        raise SinPermiso("Solo un administrador o un verificador puede subir las imágenes de Visio")
    try:
        nombre_subido, crudo = subidas.almacen.tomar(subida_id, actor.get("id"))
    except subidas.ErrorSubida as exc:
        raise DatosInvalidos({"archivo": str(exc)}) from None
    nombre = nombre or nombre_subido
    if not str(nombre).lower().endswith(".zip"):
        raise DatosInvalidos({"archivo": "Suba el .zip que deja herramientas/exportar_svg_visio.py (imágenes <md5>.svg)"})
    try:
        z = zipfile.ZipFile(io.BytesIO(crudo))
    except zipfile.BadZipFile:
        raise DatosInvalidos({"archivo": "El .zip está dañado"}) from None
    miembros = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(".svg")]
    if len(miembros) > MAX_ARCHIVOS_ZIP or sum(i.file_size for i in miembros) > MAX_TOTAL_ZIP:
        raise DatosInvalidos({"archivo": "El .zip trae demasiados archivos o pesa demasiado: súbalo en partes"})
    resultado: dict[str, Any] = {"agregados": [], "reemplazados": [], "rechazados": []}
    for i in miembros:
        base = Path(i.filename.replace("\\", "/")).name
        md5 = base[:-4].lower()
        if not RE_MD5.match(md5):
            resultado["rechazados"].append({"nombre": base, "motivo": "el nombre no es el md5 del diagrama (use el .zip del exportador)"})
            continue
        if i.file_size > MAX_SVG:
            resultado["rechazados"].append({"nombre": base, "motivo": f"pesa más de {MAX_SVG // (1024 * 1024)} MB"})
            continue
        datos = z.read(i)
        motivo = revisar(md5, datos)
        if motivo:
            resultado["rechazados"].append({"nombre": base, "motivo": motivo})
            continue
        anterior = _actual(md5)
        if anterior == datos:
            resultado["rechazados"].append({"nombre": base, "motivo": "es idéntica a la que ya está"})
            continue
        guardar(md5, datos)
        resultado["reemplazados" if anterior is not None else "agregados"].append(md5)
    log.info("Imágenes Visio: %d nuevas, %d reemplazadas, %d rechazadas (%s)", len(resultado["agregados"]), len(resultado["reemplazados"]),
             len(resultado["rechazados"]), actor.get("nombre") or actor.get("id"))
    return {**resultado, "total": cuantas()}
