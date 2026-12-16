"""The exporter of the PC with Visio (herramientas/exportar_svg_visio.py): every Visio of the folder -> <md5>.svg checked against its .odg, then .zip files to
upload. Visio itself is replaced by a fake that writes an SVG (the real one only runs on Windows with Visio)."""
import hashlib
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "herramientas"))
import exportar_svg_visio as ex  # noqa: E402

from test_diagramas_visio import odg, svg  # noqa: E402
from visor_rutas import diagramas_visio as dv  # noqa: E402
from visor_rutas import fusion  # noqa: E402


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(dv, "CACHE_VISIO", tmp_path / "diagramas_visio")
    monkeypatch.setattr(fusion, "CACHE_ODG", tmp_path / "odg")
    origen = tmp_path / "visio"
    (origen / "Zona").mkdir(parents=True)
    archivos = {}
    for nombre, contenido in (("Zona/MUFA A.vsd", b"\xd0\xcf\x11\xe0 uno"), ("Zona/MUFA B.vsdx", b"PK dos"), ("MUFA C.vsd", b"\xd0\xcf\x11\xe0 tres"),
                              ("Zona/~$MUFA A.vsd", b"temporal"), ("anillos.xlsx", b"PK excel")):
        (origen / nombre).write_bytes(contenido)
        archivos[nombre] = hashlib.md5(contenido).hexdigest()
    odg(tmp_path / "odg", archivos["Zona/MUFA A.vsd"])
    odg(tmp_path / "odg", archivos["Zona/MUFA B.vsdx"], 42.0, 29.7)                       # B's page is bigger than what the fake Visio writes
    return tmp_path, origen, archivos                                                    # C has no .odg here: exported, not compared


class VisioFalso:
    def __init__(self, fallar=(), fallar_una_vez=()):
        self.fallar, self.una_vez, self.abiertos, self.cierres = set(fallar), set(fallar_una_vez), [], 0

    def cerrar(self) -> None:
        self.cierres += 1

    def exportar(self, archivo: Path, destino: Path) -> None:
        self.abiertos.append(archivo.name)
        if archivo.name in self.una_vez:
            self.una_vez.discard(archivo.name)
            raise RuntimeError("Property 'Visio.InvisibleApp.AlertResponse' can not be set.")
        if archivo.name in self.fallar:
            raise RuntimeError("Visio no pudo abrirlo")
        destino.write_bytes(svg(cuerpo=f"<text>{archivo.name}</text>"))


def test_exports_each_visio_once_and_checks_its_page(entorno):
    tmp, origen, md5 = entorno
    visio = VisioFalso()
    r = ex.exportar(ex.listar_visio(origen), visio)
    assert sorted(visio.abiertos) == ["MUFA A.vsd", "MUFA B.vsdx", "MUFA C.vsd"]                    # not the Office temporary file nor the Excel
    assert sorted(r["exportados"]) == sorted([md5["Zona/MUFA A.vsd"], md5["MUFA C.vsd"]])
    assert r["sin_comparar"] == ["MUFA C.vsd"]
    assert [f["nombre"] for f in r["fallidos"]] == ["Zona/MUFA B.vsdx"] and "no mide lo mismo" in r["fallidos"][0]["motivo"]
    assert dv.ruta(md5["Zona/MUFA A.vsd"]).is_file() and not dv.ruta(md5["Zona/MUFA B.vsdx"]).exists()
    otra = VisioFalso()                                                                            # a second run: only what is still missing
    r = ex.exportar(ex.listar_visio(origen), otra)
    assert otra.abiertos == ["MUFA B.vsdx"] and r["ya_estaban"] == 2 and r["exportados"] == []
    otra = VisioFalso()
    ex.exportar(ex.listar_visio(origen), otra, todos=True)                                         # --todos: everything again
    assert len(otra.abiertos) == 3


def test_a_file_visio_cannot_open_does_not_stop_the_rest(entorno):
    _, origen, md5 = entorno
    r = ex.exportar(ex.listar_visio(origen), VisioFalso(fallar={"MUFA A.vsd"}))
    assert md5["MUFA C.vsd"] in r["exportados"]
    assert {f["nombre"]: f["motivo"] for f in r["fallidos"]}["Zona/MUFA A.vsd"] == "Visio no pudo abrirlo"


def test_a_visio_that_fails_once_is_restarted_and_the_file_tried_again(entorno):
    _, origen, md5 = entorno
    visio = VisioFalso(fallar_una_vez={"MUFA C.vsd"}, fallar={"MUFA A.vsd"})
    r = ex.exportar(ex.listar_visio(origen), visio)
    assert md5["MUFA C.vsd"] in r["exportados"] and visio.abiertos.count("MUFA C.vsd") == 2
    assert visio.abiertos.count("MUFA A.vsd") == 2 and [f["nombre"] for f in r["fallidos"]][0] == "Zona/MUFA A.vsd"     # tried twice, then given up
    assert visio.cierres >= 3                                                                      # each failure closes that Visio


def test_zips_are_split_so_each_one_can_be_uploaded(entorno, tmp_path):
    tmp, origen, _ = entorno
    md5s = [c * 32 for c in "0123456789"]
    for m in md5s:
        dv.guardar(m, svg(cuerpo="".join(f"<text>{m}{i}</text>" for i in range(3000))))      # varied content: it does not compress to nothing
    zips = ex.armar_zips(md5s, tmp_path / "salida", max_bytes=60_000)
    assert len(zips) > 1 and all(z.stat().st_size <= 60_000 * 1.2 for z in zips)
    dentro = [n for z in zips for n in zipfile.ZipFile(z).namelist()]
    assert sorted(dentro) == sorted(f"{m}.svg" for m in md5s)                                  # all of them, once
    assert ex.armar_zips([], tmp_path / "salida") == []
