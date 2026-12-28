"""Captura del posible corte (mapa_corte.py), sin red: las teselas salen de una sesión falsa, como en test_mapa_ruta.py."""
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


def test_the_picture_has_the_blue_path_the_yellow_box_and_the_coordinate(monkeypatch):
    monkeypatch.setattr(mapa_ruta._session, "get", lambda url, **kw: _Respuesta(200, _tesela()))
    png = mapa_corte.generar(RECORRIDO, [{"centro": PUNTO, "lado_m": 40, "texto": "12.10000, -86.29900"}], [(12.1001, -86.2995)])
    imagen, colores = _colores(png)
    assert imagen.size == mapa_ruta.SIZE
    assert _cerca(colores, mapa_corte.AZUL) and _cerca(colores, mapa_corte.AMARILLO) and (255, 255, 255) in colores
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
    assert mapa_corte.generar(RECORRIDO, [{"centro": PUNTO, "lado_m": 40, "texto": "x"}], []) is None


def test_the_window_is_about_300_m_wide():
    zoom, _ = mapa_corte.encuadre([{"centro": PUNTO, "lado_m": 40, "texto": "x"}])
    assert 250 <= mapa_corte.ancho_m(zoom, PUNTO[0]) <= 450
