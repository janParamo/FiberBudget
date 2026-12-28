"""Captura del posible corte de fibra (ubicar corte), como la que se manda a las cuadrillas.

Imagen satelital (las teselas Esri de mapa_ruta.py), sin leyenda ni títulos: toda la red del KMZ que cae en la imagen en azul y sus puntos en blanco (como está), y
encima la ruta de fusión del cliente coloreando las mismas líneas del KMZ (lo que no está en el KMZ no se dibuja): en rojo de la casa al corte
(sin servicio) y en verde del corte al nodo (sigue activa); una mira amarilla (círculo
con cruz, 𖦏) alrededor del posible corte y su coordenada; las mufas por donde pasa el cliente van como marcador rosado con su nombre (los puntos blancos son solo los postes) («Corte: …») escrita en amarillo al lado. Unos 300 m de ancho alrededor del punto (zoom 19); con dos cuadros
separados, lo justo para ver los dos. Si las teselas no bajan devuelve None: el resultado se muestra igual, sin imagen.
"""
import io
import logging
import math
from typing import Any

from PIL import Image, ImageDraw

import mapa_ruta
from mapa_ruta import SIZE, TILE_SIZE, _lat_to_y, _lon_to_x

log = logging.getLogger(__name__)

AZUL = (26, 26, 255)               # the network, as the line of the example sent to the crews
ROJO = (235, 30, 30)               # the client's path from the house to the cut: without service
VERDE = (20, 200, 60)              # from the cut to the node: still working
MUFA = (232, 37, 140)              # the mufas of the client's route: a pin with its name, like in the visor
AMARILLO = (255, 212, 0)           # the box and the coordinate
HALO = (0, 0, 0)
ANCHO_RED = 4
ANCHO_RECORRIDO = 7
ANCHO_CUADRO = 5
RADIO_POSTE = 6
RADIO_PIN = 11
LETRA = 30
MAX_ZOOM = 19
MARGEN_PX = 90
SOBRE_RED_M = 1.5                  # a step of the client's path this close to a KMZ line is that line                     # the boxes and their text stay this far inside the picture
LatLon = tuple[float, float]


def ancho_m(zoom: int, lat: float) -> float:
    """Metres shown across the picture at `zoom` (Web Mercator)."""
    return SIZE[0] * 156543.03392 * math.cos(math.radians(lat)) / (2 ** zoom)


def _m_por_px(zoom: int, lat: float) -> float:
    return ancho_m(zoom, lat) / SIZE[0]


def encuadre(cuadros: list[dict[str, Any]]) -> tuple[int, tuple[float, float]]:
    """(zoom, (x, y) of the centre in tile units): the highest zoom (≤ 19) where every box fits with a margin; centred on the boxes."""
    lats = [c["centro"][0] for c in cuadros]
    lons = [c["centro"][1] for c in cuadros]
    medio = ((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2)
    lado = max(float(c["lado_m"]) for c in cuadros)
    for zoom in range(MAX_ZOOM, 0, -1):
        xs = [_lon_to_x(lon, zoom) * TILE_SIZE for lon in lons]
        ys = [_lat_to_y(lat, zoom) * TILE_SIZE for lat in lats]
        borde = lado / _m_por_px(zoom, medio[0]) + 2 * MARGEN_PX
        if max(xs) - min(xs) + borde <= SIZE[0] and max(ys) - min(ys) + borde <= SIZE[1]:
            break
    return zoom, (_lon_to_x(medio[1], zoom), _lat_to_y(medio[0], zoom))


def _a_latlon(x: float, y: float, zoom: int) -> LatLon:
    n = 2 ** zoom
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), x / n * 360.0 - 180.0


def caja(cuadros: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    """(west, south, east, north) that holds the picture of these boxes (one zoom further out, in case the tiles make it go down one)."""
    zoom, (xc, yc) = encuadre(cuadros)
    medio_x, medio_y = SIZE[0] / TILE_SIZE, SIZE[1] / TILE_SIZE        # half the picture at zoom - 1, in tiles of `zoom`
    norte, oeste = _a_latlon(xc - medio_x, yc - medio_y, zoom)
    sur, este = _a_latlon(xc + medio_x, yc + medio_y, zoom)
    return oeste, sur, este, norte


def _distancia_a_segmento_m(p: LatLon, a: LatLon, b: LatLon) -> float:
    k = math.cos(math.radians(p[0])) * 111320.0
    ax, ay, bx, by = (a[1] - p[1]) * k, (a[0] - p[0]) * 111320.0, (b[1] - p[1]) * k, (b[0] - p[0]) * 111320.0
    dx, dy = bx - ax, by - ay
    f = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + f * dx, ay + f * dy)


def sobre_red(tramo: list[LatLon], red: list[list[LatLon]], tolerancia_m: float = SOBRE_RED_M) -> list[list[LatLon]]:
    """The pieces of the client's path that lie on a KMZ line (Jan: the KMZ itself is coloured, not a copy of it): a step whose two ends and middle are on a
    line is kept; a jump to a mufa or a cable drawn by hand is left out."""
    segmentos = [(a, b) for linea in red for a, b in zip(linea, linea[1:])]
    if not segmentos:
        return []
    def en_red(p: LatLon) -> bool:
        return any(_distancia_a_segmento_m(p, a, b) <= tolerancia_m for a, b in segmentos
                   if min(a[0], b[0]) - 0.0002 <= p[0] <= max(a[0], b[0]) + 0.0002 and min(a[1], b[1]) - 0.0002 <= p[1] <= max(a[1], b[1]) + 0.0002)
    piezas: list[list[LatLon]] = []
    actual: list[LatLon] = []
    for p, q in zip(tramo, tramo[1:]):
        if en_red(p) and en_red(q) and en_red(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)):
            if not actual:
                actual = [p]
            actual.append(q)
        elif actual:
            piezas.append(actual)
            actual = []
    if actual:
        piezas.append(actual)
    return piezas


def a_pixel(p: LatLon, zoom: int, xc: float, yc: float) -> tuple[float, float]:
    return ((_lon_to_x(p[1], zoom) - xc) * TILE_SIZE + SIZE[0] / 2, (_lat_to_y(p[0], zoom) - yc) * TILE_SIZE + SIZE[1] / 2)


def _mira(draw: ImageDraw.ImageDraw, x: float, y: float, medio: float) -> None:
    """The sight Jan chose (𖦏): a yellow ring with a cross through its middle whose arms come out the same
    length on all four sides, with a dark edge so it does not blend into the route. Drawn, not written:
    the servers have no font with that symbol."""
    raya = max(14.0, medio * 0.45)
    alto = medio + raya
    cruz = (((x, y - alto), (x, y + alto)), ((x - alto, y), (x + alto, y)))
    borde = ANCHO_CUADRO + 4
    for a, b in cruz:                                                  # the dark edge first, a bit longer and wider
        draw.line((a[0] - (2 if a[0] != b[0] else 0), a[1] - (2 if a[1] != b[1] else 0),
                   b[0] + (2 if a[0] != b[0] else 0), b[1] + (2 if a[1] != b[1] else 0)), fill=HALO, width=borde)
    draw.ellipse((x - medio - 2, y - medio - 2, x + medio + 2, y + medio + 2), outline=HALO, width=borde)
    draw.ellipse((x - medio, y - medio, x + medio, y + medio), outline=AMARILLO, width=ANCHO_CUADRO)
    for a, b in cruz:
        draw.line((*a, *b), fill=AMARILLO, width=ANCHO_CUADRO)


def generar(*, red: list[list[LatLon]], puntos: list[LatLon], sin_servicio: list[LatLon], con_servicio: list[LatLon], cuadros: list[dict[str, Any]],
            mufas: list[dict[str, Any]] = (), imagery_url: str | None = None, timeout_s: float = 10) -> bytes | None:
    """PNG of the cut (bytes), or None when the satellite tiles cannot be downloaded (logged)."""
    if not cuadros:
        return None
    url = imagery_url or mapa_ruta.IMAGERY_URL
    try:
        zoom, (xc, yc) = encuadre(cuadros)
        lat0 = cuadros[0]["centro"][0]
        lon0 = (cuadros[0]["centro"][1])
        while zoom > mapa_ruta.ALWAYS_AVAILABLE_ZOOM and not mapa_ruta._has_imagery(url, zoom, lat0, lon0, timeout_s):
            zoom -= 1
            medio = ((min(c["centro"][0] for c in cuadros) + max(c["centro"][0] for c in cuadros)) / 2,
                     (min(c["centro"][1] for c in cuadros) + max(c["centro"][1] for c in cuadros)) / 2)
            xc, yc = _lon_to_x(medio[1], zoom), _lat_to_y(medio[0], zoom)
        lienzo = Image.new("RGBA", SIZE, (40, 40, 40, 255))
        teselas = mapa_ruta._tiles(url, zoom, xc, yc, timeout_s)
        if teselas.getbbox() is None:                                  # nothing came down: no picture rather than a grey square
            return None
        lienzo.alpha_composite(teselas)
        draw = ImageDraw.Draw(lienzo)
        for linea in red:
            if len(linea) >= 2:
                draw.line([a_pixel(p, zoom, xc, yc) for p in linea], fill=AZUL, width=ANCHO_RED, joint="curve")
        for tramo, color in ((con_servicio, VERDE), (sin_servicio, ROJO)):
            for pieza in sobre_red(tramo, red):
                draw.line([a_pixel(p, zoom, xc, yc) for p in pieza], fill=color, width=ANCHO_RECORRIDO, joint="curve")
        for p in mapa_ruta.sin_repetidos(list(puntos)):
            x, y = a_pixel(p, zoom, xc, yc)
            if -RADIO_POSTE <= x <= SIZE[0] + RADIO_POSTE and -RADIO_POSTE <= y <= SIZE[1] + RADIO_POSTE:
                draw.ellipse((x - RADIO_POSTE, y - RADIO_POSTE, x + RADIO_POSTE, y + RADIO_POSTE), fill=(255, 255, 255), outline=(0, 0, 0), width=1)
        for m in mufas:
            x, y = a_pixel((m["lat"], m["lon"]), zoom, xc, yc)
            if 0 <= x <= SIZE[0] and 0 <= y <= SIZE[1]:
                mapa_ruta._pin(draw, x, y, RADIO_PIN, MUFA)
                mapa_ruta._label(draw, SIZE[0], x, y - 2.1 * RADIO_PIN - RADIO_PIN - 18, str(m["nombre"]), MUFA, HALO, 20, "center")
        for c in cuadros:
            x, y = a_pixel(c["centro"], zoom, xc, yc)
            medio = max(12.0, float(c["lado_m"]) / _m_por_px(zoom, c["centro"][0]) / 2)
            _mira(draw, x, y, medio)
            lado = "right" if x + medio + 40 + LETRA * 9 < SIZE[0] else "left"
            tx = x + medio + 40 if lado == "right" else x - medio - 40
            mapa_ruta._label(draw, SIZE[0], tx, y - medio - LETRA, str(c["texto"]), AMARILLO, HALO, LETRA, lado)
        salida = io.BytesIO()
        lienzo.convert("RGB").save(salida, "PNG")
        return salida.getvalue()
    except Exception as exc:                                           # noqa: BLE001 - a result without picture is still useful
        log.warning("Captura del corte: no se pudo dibujar (%s)", type(exc).__name__)
        return None
