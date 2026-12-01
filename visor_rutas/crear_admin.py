"""Crea (o repara) un usuario con contraseña desde la línea de comandos: el primer administrador de la versión web, o uno que olvidó su contraseña.

    python -m visor_rutas.crear_admin --usuario jan --nombre "Jan Paramo" --correo jan@empresa.com
    docker compose exec app python -m visor_rutas.crear_admin --usuario jan --nombre "Jan Paramo"

La contraseña se pide por teclado (no se ve ni queda en el historial). Para scripts: --password-stdin la lee de la entrada estándar, o la variable
FIBER_PASSWORD. Si el usuario ya existe (o es una persona de las claves del visor / de Windows con ese nombre) se le pone usuario, contraseña y rol,
se reactiva y se desbloquea. Roles: super_administrador, administrador (por omisión), editor (= verificador), lector, guest, prueba, tecnico.
"""
import argparse
import getpass
import os
import sys

from visor_rutas import auth
from visor_rutas.redes import db, migrar
from visor_rutas.redes.db import DatosInvalidos, ErrorRedes


def _password(args: argparse.Namespace) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    if os.getenv("FIBER_PASSWORD"):
        return os.environ["FIBER_PASSWORD"]
    primera = getpass.getpass("Contraseña: ")
    if primera != getpass.getpass("Repita la contraseña: "):
        raise SystemExit("Las contraseñas no coinciden.")
    return primera


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Crea o repara un usuario con contraseña.")
    ap.add_argument("--usuario", required=True, help="nombre con el que entra (letras, números y . _ @ -)")
    ap.add_argument("--nombre", help="nombre completo (sale en «Elaborado por» de sus presupuestos)")
    ap.add_argument("--correo")
    ap.add_argument("--rol", default="administrador", help="por omisión: administrador")
    ap.add_argument("--password-stdin", action="store_true", help="leer la contraseña de la entrada estándar")
    args = ap.parse_args(argv)
    try:
        con = db.conectar()
        migrar.aplicar(con)
        fila = auth.crear_o_actualizar(con, usuario=args.usuario, password=_password(args), nombre=args.nombre, correo=args.correo, rol=args.rol)
    except DatosInvalidos as exc:
        print("Datos no válidos: " + "; ".join(f"{k}: {v}" for k, v in exc.errores.items()), file=sys.stderr)
        return 2
    except ErrorRedes as exc:
        print(f"No se pudo: {exc}", file=sys.stderr)
        return 1
    print(f"Listo: {fila['usuario']} ({fila['nombre']}), rol {fila['rol']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
