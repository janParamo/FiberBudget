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
    datos = {"red": [[(12.1008, -86.3000), (12.1008, -86.2980)]], "puntos": [(12.1001, -86.2995)], "sin_servicio": RECORRIDO[2:][::-1] + [PUNTO],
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
