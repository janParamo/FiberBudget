"""Coordenada de cada cliente del KMZ, sacada sola de sus líneas y armada en una carpeta «COORDENADA CLIENTES» dividida por ciudades.

Cada cliente llega por una polilínea de la carpeta «FIBRA OPTICA» de su ciudad, con el código y el nombre en el nombre de la línea («C22844 Columbus Networks»). Una punta de esa línea está
en la red (una mufa, una reserva, un poste, otra línea de fibra) y la otra punta es el cliente: esa es su coordenada. Un mismo cliente puede tener varias líneas (varias fibras o sedes):
cada coordenada distinta es un punto distinto.

OJO con la dirección: en el KMZ las líneas NO se dibujaron todas en el mismo sentido (más de un tercio empieza en el cliente y termina en la red), así que «la última punta» no sirve de
regla. La punta del cliente es la que NO toca la red. Cuando las dos tocan algo, o ninguna, se toma la que queda más lejos de la red (o la última) y el punto sale marcado «revisar».

    .\\.venv\\Scripts\\python.exe -m visor_rutas.coordenadas_clientes [--kmz "<ruta>"] [--salida output] [--incluir-baja]

Escribe «Coordenada clientes.kmz» (se abre en Google Earth o se importa dentro del KMZ de la red) y «coordenada_clientes.csv» (para revisar los dudosos).
"""
import argparse
import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape

from visor_rutas import kmz_capas

CARPETA = "COORDENADA CLIENTES"
LINEAS_CLIENTES = "FIBRA OPTICA"                 # the folder whose lines are the clients' (the one of the clients that are down is «… DE BAJA»)
LINEAS_BAJA = "FIBRA OPTICA DE BAJA"
CODIGO = re.compile(r"^\s*(C\d{3,7})\b", re.I)    # «C22844 Columbus Networks»
RADIO = 0.00005                                  # about 5.5 m: an end this close to the network is joined to it
CELDA = 0.00004
ALCANCE = 0.0002                                 # how far the nearest piece of network is looked for when an end is not joined


class _Red:
    """The network (everything that is not the line of a client): its points and the vertices of its lines, in a grid to find the nearest one fast."""

    def __init__(self) -> None:
        self._celdas: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)

    def agregar(self, lon: float, lat: float) -> None:
        self._celdas[(round(lon / CELDA), round(lat / CELDA))].append((lon, lat))

    def distancia(self, lon: float, lat: float) -> float:
        """Distance (degrees) to the nearest piece of network within ALCANCE; infinite if there is none."""
        cx, cy, mejor = round(lon / CELDA), round(lat / CELDA), float("inf")
        pasos = int(ALCANCE / CELDA) + 1
        for dx in range(-pasos, pasos + 1):
            for dy in range(-pasos, pasos + 1):
                for qx, qy in self._celdas.get((cx + dx, cy + dy), ()):
                    d = max(abs(qx - lon), abs(qy - lat))
                    if d < mejor:
                        mejor = d
        return mejor


def elegir_extremo(coords: list[list[float]], red: _Red) -> tuple[int, str]:
    """(index of the end that is the client, certainty): -1 = the last vertex, 0 = the first. «alta»: exactly one end touches the network; «revisar»: both do, or none."""
    d0, d1 = red.distancia(coords[0][0], coords[0][1]), red.distancia(coords[-1][0], coords[-1][1])
    junto0, junto1 = d0 <= RADIO, d1 <= RADIO
    if junto0 and not junto1:
        return -1, "alta"
    if junto1 and not junto0:
        return 0, "alta"
    if junto0 and junto1:                          # both touch something: the one that is farther from the network
        return (0 if d0 > d1 else -1), "revisar"
    return -1, "revisar"                           # neither: the user's rule, the end where the line finishes


def _ciudad(ruta: str) -> str:
    """The city of a folder path: the folder that holds «FIBRA OPTICA» (…/MANAGUA/TIPITAPA/FIBRA OPTICA → TIPITAPA)."""
    partes = [p for p in ruta.split("/") if p]
    return partes[-2] if len(partes) >= 2 else "SIN CIUDAD"


def _limpio(texto: str) -> str:
    return re.sub(r"\s+", " ", texto or "").strip()


def extraer(arbol: dict[str, Any], capa: Callable[[str], dict[str, Any]], incluir_baja: bool = False) -> dict[str, Any]:
    """{clientes: [{codigo, nombre, ciudad, lat, lon, certeza, descripcion}], resumen: {...}} from the tree of the KMZ and a loader of the geojson of a folder."""
    red, lineas = _Red(), []
    for cid, carpeta in arbol["carpetas"].items():
        try:
            geo = capa(cid)
        except (OSError, ValueError):
            continue
        ruta = carpeta.get("ruta", "")
        if CARPETA in ruta.upper():                # an earlier run of this very folder is not network
            continue
        es_cliente = "CLIENTE" in ruta.split("/")[-1].upper()
        es_lista = ruta.split("/")[-1].strip().upper() in (LINEAS_CLIENTES, LINEAS_BAJA if incluir_baja else LINEAS_CLIENTES)
        for f in geo.get("features", []):
            g, nombre = f.get("geometry") or {}, (f.get("properties") or {}).get("n") or ""
            if g.get("type") == "LineString":
                if CODIGO.match(nombre):
                    if es_lista:
                        lineas.append((ruta, nombre, (f.get("properties") or {}).get("d") or "", g["coordinates"]))
                    continue                       # the line of a client is never network (its own ends would join each other)
                for lon, lat, *_ in g["coordinates"]:
                    red.agregar(lon, lat)
            elif g.get("type") == "Point" and not es_cliente:
                red.agregar(g["coordinates"][0], g["coordinates"][1])
    clientes, vistos, certeza = [], set(), defaultdict(int)
    for ruta, nombre, descripcion, coords in lineas:
        if len(coords) < 2:
            continue
        posicion, seguro = elegir_extremo(coords, red)
        lon, lat = coords[posicion][0], coords[posicion][1]
        codigo = CODIGO.match(nombre).group(1).upper()
        clave = (codigo, round(lon, 6), round(lat, 6))
        if clave in vistos:
            continue                               # the same client at the same place (two lines ending together) is one point
        vistos.add(clave)
        certeza[seguro] += 1
        clientes.append({"codigo": codigo, "nombre": _limpio(nombre), "ciudad": _ciudad(ruta), "lat": lat, "lon": lon, "certeza": seguro,
                         "descripcion": _limpio(re.sub(r"<[^>]+>", " ", descripcion))})
    clientes.sort(key=lambda c: (c["ciudad"], c["codigo"], c["lat"], c["lon"]))
    return {"clientes": clientes, "resumen": {"lineas": len(lineas), "puntos": len(clientes), "ciudades": len({c["ciudad"] for c in clientes}), **dict(certeza)}}


# --------------------------------------------------------------------------- KML / CSV
def kml(clientes: list[dict[str, Any]]) -> str:
    """The KML: «COORDENADA CLIENTES» → one folder per city → one point per client coordinate (the dubious ones say «revisar» in the description)."""
    por_ciudad: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in clientes:
        por_ciudad[c["ciudad"]].append(c)
    s = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Coordenada clientes</name>',
         '<Style id="cliente"><IconStyle><scale>0.8</scale><Icon><href>http://maps.google.com/mapfiles/kml/paddle/ylw-circle.png</href></Icon></IconStyle></Style>',
         '<Style id="revisar"><IconStyle><scale>0.8</scale><Icon><href>http://maps.google.com/mapfiles/kml/paddle/red-circle.png</href></Icon></IconStyle></Style>',
         f"<Folder><name>{CARPETA}</name>"]
    for ciudad in sorted(por_ciudad):
        s.append(f"<Folder><name>{escape(ciudad)}</name>")
        for c in por_ciudad[ciudad]:
            dudoso = c["certeza"] != "alta"
            texto = c["descripcion"] + (" · REVISAR: no quedó claro cuál punta de la línea es el cliente" if dudoso else "")
            s.append(f"<Placemark><name>{escape(c['nombre'])}</name><styleUrl>#{'revisar' if dudoso else 'cliente'}</styleUrl>"
                     f"<description>{escape(texto)}</description><Point><coordinates>{c['lon']:.6f},{c['lat']:.6f},0</coordinates></Point></Placemark>")
        s.append("</Folder>")
    s.append("</Folder></Document></kml>")
    return "\n".join(s)


def csv_texto(clientes: list[dict[str, Any]]) -> str:
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(["codigo", "nombre", "ciudad", "latitud", "longitud", "certeza"])
    for c in clientes:
        w.writerow([c["codigo"], c["nombre"], c["ciudad"], f"{c['lat']:.6f}", f"{c['lon']:.6f}", c["certeza"]])
    return salida.getvalue()


def escribir(resultado: dict[str, Any], carpeta: Path) -> tuple[Path, Path]:
    carpeta.mkdir(parents=True, exist_ok=True)
    kmz, tabla = carpeta / "Coordenada clientes.kmz", carpeta / "coordenada_clientes.csv"
    with zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml(resultado["clientes"]))
    tabla.write_text(csv_texto(resultado["clientes"]), encoding="utf-8-sig")
    return kmz, tabla


def cargar_capa(cid: str) -> dict[str, Any]:
    """The geojson of a folder of the KMZ cache."""
    return json.loads(kmz_capas.archivo_capa(cid).read_text(encoding="utf-8"))


def generar(kmz: str | None = None, carpeta: Path | str = "output", incluir_baja: bool = False) -> dict[str, Any]:
    arbol = kmz_capas.asegurar(kmz)
    resultado = extraer(arbol, cargar_capa, incluir_baja)
    archivo, tabla = escribir(resultado, Path(carpeta))
    return {**resultado["resumen"], "kmz": str(archivo), "csv": str(tabla)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Coordenada de cada cliente del KMZ, por ciudades")
    ap.add_argument("--kmz", help="Archivo .kmz o carpeta (por defecto KMZ_PATH del .env)")
    ap.add_argument("--salida", default="output", help="Carpeta donde se escriben el KMZ y el CSV")
    ap.add_argument("--incluir-baja", action="store_true", help="Incluye también los clientes de «FIBRA OPTICA DE BAJA»")
    args = ap.parse_args(argv)
    print(generar(args.kmz, args.salida, args.incluir_baja))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
