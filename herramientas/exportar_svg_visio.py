"""Exporta los diagramas Visio a SVG con el propio Visio (solo en una PC con Windows y Visio instalado), para que el visor los muestre fieles al original.

    .\\.venv\\Scripts\\python.exe herramientas\\exportar_svg_visio.py               # solo los que faltan (la primera vez, todos)
    .\\.venv\\Scripts\\python.exe herramientas\\exportar_svg_visio.py --todos       # todos otra vez
    .\\.venv\\Scripts\\python.exe herramientas\\exportar_svg_visio.py --zip-todo    # además, el .zip lleva todas las imágenes, no solo las nuevas

Qué hace:
  1. Recorre la carpeta de diagramas (VISIO_ORIGEN, por defecto datos/visio/DIAGRAMAS ACTUALIZADOS) y abre cada .vsd / .vsdx en Visio, invisible y
     SOLO LECTURA (el archivo original no se toca), y exporta su primera página a SVG (la misma página que muestra el visor).
  2. Comprueba que la página del SVG mida lo mismo que la del diagrama convertido (.odg): si no, no la usa (el anillo de la mufa caería en otro lugar).
     Si ese diagrama todavía no está convertido en esta PC, la imagen se guarda igual y lo revisa el servidor al subirla.
  3. Guarda cada imagen en datos/cache/diagramas_visio/<md5>.svg (el md5 del archivo Visio, como en la base de diagramas).
  4. Deja en datos/exportes/svg_visio/ uno o varios .zip (de hasta ~35 MB cada uno) con las imágenes nuevas: súbalos en el programa, en
     «Actualizar diagramas Visio» → «Subir imágenes de Visio…».
"""
import argparse
import datetime as dt
import hashlib
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any, Callable, Iterable

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from visor_rutas import diagramas_visio as dv  # noqa: E402
from visor_rutas import fusion  # noqa: E402

EXTENSIONES = (".vsd", ".vsdx")
SALIDA = RAIZ / "datos" / "exportes" / "svg_visio"
MAX_ZIP = 35 * 1024 * 1024              # each upload of the program may weigh up to 40 MB


def md5_archivo(ruta: Path) -> str:
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def listar_visio(origen: Path) -> list[tuple[Path, str]]:
    """[(file, path relative to `origen`)] of the Visio diagrams (not Office's ~$ temporary files)."""
    return [(p, p.relative_to(origen).as_posix()) for p in sorted(Path(origen).rglob("*"))
            if p.is_file() and p.suffix.lower() in EXTENSIONES and not p.name.startswith("~$")]


class Visio:
    """Visio by automation (COM), invisible; each file is opened read-only, without macros, and closed after its export."""
    # Documents.OpenEx flags: visOpenRO 2 | visOpenDontList 8 | visOpenHidden 64 | visOpenMacrosDisabled 128
    BANDERAS = 2 | 8 | 64 | 128

    ESPERA_ARRANQUE_S = 30

    def __init__(self) -> None:
        self.app = None
        self.pid: int | None = None

    def _abrir_app(self) -> Any:
        """A Visio of its own. Just started it may still refuse to be configured («AlertResponse can not be set»): it is waited for, and if it never answers
        it is closed (not left running in the background) and the file fails with a clear reason."""
        if self.app is None:
            import win32com.client
            self.app = win32com.client.DispatchEx("Visio.InvisibleApp")
            try:
                self.pid = int(self.app.ProcessID)
            except Exception:                                             # noqa: BLE001
                self.pid = None
            limite = time.monotonic() + self.ESPERA_ARRANQUE_S
            while True:
                try:
                    self.app.AlertResponse = 7                            # answers «No» to any dialog instead of waiting for a person
                    break
                except Exception:                                         # noqa: BLE001 - still starting
                    if time.monotonic() > limite:
                        self.cerrar()
                        raise RuntimeError("Visio no respondió al arrancar") from None
                    time.sleep(0.5)
        return self.app

    def exportar(self, archivo: Path, destino: Path) -> None:
        try:
            doc = self._abrir_app().Documents.OpenEx(str(Path(archivo).resolve()), self.BANDERAS)       # Visio wants the full path
        except Exception:
            self.cerrar()                                                 # Visio may be left unusable: a new one for the next file
            raise
        try:
            pagina = next((p for p in doc.Pages if not p.Background), None)
            if pagina is None:
                raise RuntimeError("no tiene páginas de dibujo")
            pagina.Export(str(Path(destino).resolve()))
        finally:
            try:
                doc.Saved = True                                          # never asks to save: nothing is written to the original
                doc.Close()
            except Exception:                                             # noqa: BLE001
                pass

    def cerrar(self) -> None:
        """Closes this exporter's Visio; if it does not close by itself (hung), its process is ended, so no invisible Visio is left behind."""
        if self.app is not None:
            try:
                self.app.Quit()
            except Exception:                                             # noqa: BLE001
                pass
            self.app = None
        if self.pid:
            _terminar_si_sigue(self.pid)
            self.pid = None


def _terminar_si_sigue(pid: int, espera_s: float = 5.0) -> None:
    """Ends the process `pid` (a Visio started by this exporter) if it is still running after `espera_s`."""
    import subprocess
    limite = time.monotonic() + espera_s
    while time.monotonic() < limite:
        salida = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        if str(pid) not in salida:
            return
        time.sleep(0.5)
    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _tamano_odg(md5: str) -> tuple[float, float] | None:
    odg = fusion.ruta_odg(md5)
    return fusion._tamano_pagina_cm(odg) if odg.is_file() else None


def exportar(archivos: Iterable[tuple[Path, str]], visio: Any, *, todos: bool = False, avisar: Callable[[str], None] = lambda t: None) -> dict[str, Any]:
    """Exports what is missing (or everything with `todos`). {"exportados": [md5], "ya_estaban": n, "sin_comparar": [relative path], "fallidos": [{nombre, motivo}]}."""
    archivos = list(archivos)
    r: dict[str, Any] = {"exportados": [], "ya_estaban": 0, "sin_comparar": [], "fallidos": []}
    vistos: set[str] = set()
    trabajo = Path(tempfile.mkdtemp(prefix="svg-visio-"))
    try:
        for n, (archivo, relativa) in enumerate(archivos, 1):
            md5 = md5_archivo(archivo)
            if md5 in vistos:
                continue                                                  # the same diagram twice in the folder
            vistos.add(md5)
            if not todos and dv.ruta(md5).is_file():
                r["ya_estaban"] += 1
                continue
            avisar(f"{n}/{len(archivos)} {relativa}")
            destino = trabajo / f"{md5}.svg"
            inicio = time.monotonic()
            datos, error = None, None
            for _ in range(2):                                            # a second try, with a new Visio, when the first one fails
                try:
                    visio.exportar(archivo, destino)
                    datos = destino.read_bytes()
                    break
                except Exception as exc:                                  # noqa: BLE001 - one file Visio cannot open does not stop the rest
                    error = str(getattr(exc, "excepinfo", None) and exc.excepinfo[2] or exc).strip() or type(exc).__name__
                    cerrar = getattr(visio, "cerrar", None)
                    if cerrar:
                        cerrar()
                finally:
                    destino.unlink(missing_ok=True)
            if datos is None:
                r["fallidos"].append({"nombre": relativa, "motivo": error})
                continue
            motivo = dv.motivo_rechazo(datos)
            pagina = _tamano_odg(md5)
            if not motivo and pagina and not dv.coincide_pagina(datos, *pagina):
                medida = dv.tamano_svg_cm(datos)
                motivo = f"no mide lo mismo que el diagrama convertido ({medida[0]:.1f} × {medida[1]:.1f} cm en vez de {pagina[0]:.1f} × {pagina[1]:.1f} cm)"
            if motivo:
                r["fallidos"].append({"nombre": relativa, "motivo": motivo})
                continue
            if pagina is None:
                r["sin_comparar"].append(relativa)
            dv.guardar(md5, datos)
            r["exportados"].append(md5)
            avisar(f"    listo ({time.monotonic() - inicio:.1f} s, {len(datos) // 1024} KB)")
    finally:
        try:
            trabajo.rmdir()
        except OSError:
            pass
    return r


def armar_zips(md5s: Iterable[str], carpeta: Path, max_bytes: int = MAX_ZIP) -> list[Path]:
    """Packs the images of `md5s` in .zip files of about `max_bytes` each (by their compressed size) so each one can be uploaded. Returns the zips."""
    md5s = [m for m in dict.fromkeys(md5s) if dv.ruta(m).is_file()]
    if not md5s:
        return []
    carpeta.mkdir(parents=True, exist_ok=True)
    sello = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    grupos: list[list[str]] = [[]]
    acumulado = 0
    for m in md5s:
        peso = len(zlib.compress(dv.ruta(m).read_bytes(), 6)) + 200
        if grupos[-1] and acumulado + peso > max_bytes:
            grupos.append([])
            acumulado = 0
        grupos[-1].append(m)
        acumulado += peso
    zips = []
    for i, grupo in enumerate(grupos, 1):
        destino = carpeta / f"svg_visio_{sello}_{i}.zip"
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for m in grupo:
                z.write(dv.ruta(m), f"{m}.svg")
        zips.append(destino)
    return zips


def main(argv: list[str] | None = None) -> int:
    from visor_rutas.redes.actualizar_visio import carpeta_origen
    ap = argparse.ArgumentParser(description="Exporta los diagramas Visio a SVG con el propio Visio (más fiel que LibreOffice).")
    ap.add_argument("--origen", default=None, help="Carpeta de los diagramas (por defecto VISIO_ORIGEN o datos/visio/DIAGRAMAS ACTUALIZADOS)")
    ap.add_argument("--salida", default=str(SALIDA), help="Carpeta donde quedan los .zip para subir")
    ap.add_argument("--todos", action="store_true", help="Exportar otra vez también los que ya tienen imagen")
    ap.add_argument("--zip-todo", action="store_true", help="Los .zip llevan todas las imágenes de Visio de esta PC, no solo las de esta vez")
    args = ap.parse_args(argv)
    if sys.platform != "win32":
        print("Este exportador necesita Windows con Visio instalado.")
        return 2
    origen = Path(args.origen) if args.origen else carpeta_origen()
    archivos = listar_visio(origen)
    if not archivos:
        print(f"No hay diagramas Visio en {origen}")
        return 1
    print(f"{len(archivos)} diagrama(s) Visio en {origen}")
    visio = Visio()
    try:
        r = exportar(archivos, visio, todos=args.todos, avisar=lambda t: print(t, flush=True))
    finally:
        visio.cerrar()
    md5s = [p.stem for p in sorted(dv.CACHE_VISIO.glob("*.svg"))] if args.zip_todo else r["exportados"]
    zips = armar_zips(md5s, Path(args.salida))
    print()
    print(f"Exportados: {len(r['exportados'])}   ya estaban: {r['ya_estaban']}   fallidos: {len(r['fallidos'])}")
    if r["sin_comparar"]:
        print(f"Sin comparar con su diagrama convertido (no está en esta PC; lo revisa el servidor): {len(r['sin_comparar'])}")
    for f in r["fallidos"]:
        print(f"  NO: {f['nombre']} · {f['motivo']}")
    if zips:
        print("Suba estos .zip en «Actualizar diagramas Visio» → «Subir imágenes de Visio…»:")
        for z in zips:
            print(f"  {z}  ({z.stat().st_size / (1024 * 1024):.1f} MB)")
    else:
        print("No hay imágenes nuevas para subir.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
