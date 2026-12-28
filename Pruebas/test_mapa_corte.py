"""Captura del posible corte (mapa_corte.py), sin internet: las teselas salen de una sesión falsa, como en test_mapa_ruta.py."""
import io

from PIL import Image

import mapa_corte
import mapa_ruta

RECORRIDO = [(12.1000, -86.3000), (12.1000, -86.2990), (12.1002, -86.2985), (12.1000, -86.2980)]
PUNTO = (12.1000, -86.2990)


class _Respuesta:
    def __init__(self, status, content=b""):
        self.status_code, self.content = status, content


def _tesela(color=(30, 90, 30, 255)):
    buffer = io.BytesIO()
    Image.new("RGBA", (256, 256), color).save(buffer, "PNG")
    return buffer.getvalue()


def _colores(png):
    imagen = Image.open(io.BytesIO(png)).convert("RGB")
    return imagen, {c for _, c in imagen.getcolors(maxcolors=imagen.width * imagen.height)}


def _cerca(colores, objetivo, tol=12):
    return any(all(abs(a - b) <= tol for a, b in zip(c, objetivo)) for c in colores)


def _generar(**kw):
    datos = {"red": [RECORRIDO, [(12.1008, -86.3000), (12.1008, -86.2980)]], "puntos": [(12.1001, -86.2995)], "sin_servicio": RECORRIDO[2:][::-1] + [PUNTO],
             "con_servicio": [PUNTO, RECORRIDO[0]], "cuadros": [{"centro": PUNTO, "lado_m": 40, "texto": "Corte: 12.10000, -86.29900"}]}
    return mapa_corte.generar(**{**datos, **kw})


def test_the_picture_has_the_network_the_red_and_green_path_the_yellow_box_and_the_coordinate(monkeypatch):
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(200, _tesela()))
    png = _generar()
    imagen, colores = _colores(png)
    assert imagen.size == mapa_ruta.SIZE
    assert _cerca(colores, mapa_corte.AZUL) and _cerca(colores, mapa_corte.AMARILLO) and (255, 255, 255) in colores
    assert _cerca(colores, mapa_corte.ROJO) and _cerca(colores, mapa_corte.VERDE)
    # the yellow box is around the point: the centre of the picture holds the point, the box edges are yellow a bit around it
    w, h = imagen.size
    assert any(_cerca({imagen.getpixel((x, h // 2))}, mapa_corte.AMARILLO) for x in range(w // 2 - 120, w // 2))


def test_two_boxes_fit_in_the_picture(monkeypatch):
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(200, _tesela()))
    cuadros = [{"centro": (12.1000, -86.2995), "lado_m": 40, "texto": "a"}, {"centro": (12.1000, -86.2982), "lado_m": 40, "texto": "b"}]
    zoom, (xc, yc) = mapa_corte.encuadre(cuadros)
    for c in cuadros:
        x, y = mapa_corte.a_pixel(c["centro"], zoom, xc, yc)
        assert 0 < x < mapa_ruta.SIZE[0] and 0 < y < mapa_ruta.SIZE[1]


def test_without_tiles_it_returns_none(monkeypatch):
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(500))
    assert _generar() is None


def test_the_window_is_about_300_m_wide():
    zoom, _ = mapa_corte.encuadre([{"centro": PUNTO, "lado_m": 40, "texto": "x"}])
    assert 250 <= mapa_corte.ancho_m(zoom, PUNTO[0]) <= 450


def test_repeated_points_are_drawn_once():
    # the KMZ has a pole twice, or a pole and a mufa at the same spot: one white circle (also in the budget picture)
    puntos = [(12.1000, -86.2990), (12.10001, -86.29901), (12.1000, -86.2980)]
    assert mapa_ruta.sin_repetidos(puntos) == [(12.1000, -86.2990), (12.1000, -86.2980)]


def test_the_path_is_drawn_only_where_it_lies_on_a_kmz_line(monkeypatch):
    # the client's path is not redrawn: only its pieces that are on the KMZ lines get the red / green colour (no jumps to a mufa, no hand traces)
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(200, _tesela()))
    monkeypatch.setattr(mapa_ruta, "_has_imagery", lambda *a, **k: True)           # the zoom stays the one of `encuadre`
    calle = [(12.1000, -86.3000), (12.1000, -86.2980)]
    salto = (12.1006, -86.2985)                                        # a hand-made jump, off the street
    cuadros = [{"centro": PUNTO, "lado_m": 40, "texto": "Corte"}]
    png = mapa_corte.generar(red=[calle], puntos=[], sin_servicio=[(12.1000, -86.2980), PUNTO], con_servicio=[PUNTO, (12.1000, -86.3000), salto],
                             cuadros=cuadros)
    imagen = Image.open(io.BytesIO(png)).convert("RGB")
    zoom, (xc, yc) = mapa_corte.encuadre(cuadros)
    x, y = mapa_corte.a_pixel(((12.1000 + salto[0]) / 2, (-86.3000 + salto[1]) / 2), zoom, xc, yc)
    assert not _cerca({imagen.getpixel((int(x), int(y)))}, mapa_corte.VERDE)             # the jump is not drawn
    x, y = mapa_corte.a_pixel((12.1000, -86.2995), zoom, xc, yc)
    assert _cerca({imagen.getpixel((int(x), int(y)))}, mapa_corte.VERDE)                 # the street towards the node is green
    x, y = mapa_corte.a_pixel((12.1000, -86.2985), zoom, xc, yc)
    assert _cerca({imagen.getpixel((int(x), int(y)))}, mapa_corte.ROJO)                  # towards the client, red


def test_the_mufas_of_the_route_are_pins_not_white_dots(monkeypatch):
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(200, _tesela()))
    _, sin = _colores(_generar(puntos=[]))
    assert not _cerca(sin, mapa_corte.MUFA)
    _, con = _colores(_generar(puntos=[], mufas=[{"nombre": "MUFA NODO", "lat": 12.1000, "lon": -86.2995}]))
    assert _cerca(con, mapa_corte.MUFA)


def test_the_sight_is_a_circle_with_a_cross_like_the_symbol_jan_chose():
    """The sight is drawn like 𖦏: a ring with a cross whose arms come out the same length on all four sides, with a dark edge."""
    from PIL import Image, ImageDraw
    imagen = Image.new("RGB", (400, 400), (0, 120, 0))
    mapa_corte._mira(ImageDraw.Draw(imagen), 200, 200, 40)
    amarillo = lambda x, y: _cerca({imagen.getpixel((round(x), round(y)))}, mapa_corte.AMARILLO)
    assert amarillo(200, 200)                                          # the cross passes through the middle
    d45 = 40 / 2 ** 0.5
    assert amarillo(200 + d45 - 2, 200 + d45 - 2) and amarillo(200 - d45 + 2, 200 - d45 + 2)  # the ring
    assert not amarillo(200 + 14, 200 + 14)                            # hollow between the cross and the ring
    assert not amarillo(200 + 38, 200 + 38)                            # no square corner
    hasta = {}
    for nombre, paso in (("arriba", (0, -1)), ("abajo", (0, 1)), ("izquierda", (-1, 0)), ("derecha", (1, 0))):
        d = 41
        while amarillo(200 + paso[0] * (d + 1), 200 + paso[1] * (d + 1)):
            d += 1
        hasta[nombre] = d
    assert len(set(hasta.values())) == 1 and hasta["arriba"] > 50, hasta  # the same arm on every side, clearly out of the ring
    assert sum(imagen.getpixel((200, 200 - hasta["arriba"] - 2))) < 90   # dark edge at the tip
