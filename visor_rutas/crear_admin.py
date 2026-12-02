"""Crea (o repara) un usuario con contraseña desde la línea de comandos: el primer administrador de la versión web, o uno que olvidó su contraseña.

    python -m visor_rutas.crear_admin --usuario jan --nombre "Jan Paramo" --correo jan@empresa.com
    docker compose exec app python -m visor_rutas.crear_admin --usuario jan --nombre "Jan Paramo"

Si alguien perdió el teléfono y los códigos de recuperación (y no hay otro administrador que lo resetee en la pantalla de usuarios):

    docker compose exec app python -m visor_rutas.crear_admin --reset-mfa jan        # pide confirmación; ejecútelo con una terminal (sin -T)

Borra su secreto MFA y sus códigos de recuperación y cierra sus sesiones; en su próximo ingreso activará MFA de nuevo si su rol lo exige. Queda en la
auditoría con origen «cli» (quién lo ejecutó en el servidor).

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


def _resetear_mfa(args: argparse.Namespace) -> int:
    """`--reset-mfa USUARIO`: asks for confirmation, deletes the MFA of that user and leaves the entry (origin «cli») in redes.auditoria."""
    from visor_rutas import mfa
    try:
        con = db.conectar()
        migrar.aplicar(con)
        fila = auth._por_usuario(con, args.reset_mfa)
        if fila is None:
            print(f"No existe el usuario «{args.reset_mfa}».", file=sys.stderr)
            return 2
        if not args.yes:
            print(f"Se va a BORRAR el secreto MFA y los códigos de recuperación de {fila['usuario']} ({fila['nombre']}, rol {fila['rol']}) y a cerrar sus sesiones.")
            try:
                respuesta = input(f"Escriba el usuario «{fila['usuario']}» para confirmar (o Enter para cancelar): ")
            except EOFError:
                print("No hay terminal para confirmar (use «docker compose exec» sin -T, o --yes en un script).", file=sys.stderr)
                return 2
            if respuesta.strip().lower() != str(fila["usuario"]).lower():
                print("Cancelado: no se borró nada.")
                return 1
        quien = {"id": None, "nombre": f"cli:{getpass.getuser()}"}
        habia = mfa.resetear(con, fila["id"], actor=quien, origen="cli")
    except DatosInvalidos as exc:
        print("Datos no válidos: " + "; ".join(f"{k}: {v}" for k, v in exc.errores.items()), file=sys.stderr)
        return 2
    except ErrorRedes as exc:
        print(f"No se pudo: {exc}", file=sys.stderr)
        return 1
    print(f"Listo: MFA de {fila['usuario']} {'reseteado' if habia else '(no tenía MFA: se cerraron sus sesiones)'}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Crea o repara un usuario con contraseña, o resetea su MFA.")
    ap.add_argument("--reset-mfa", metavar="USUARIO", help="borra el MFA de ese usuario (pide confirmación)")
    ap.add_argument("--yes", action="store_true", help="con --reset-mfa: no pedir confirmación (para scripts)")
    ap.add_argument("--usuario", help="nombre con el que entra (letras, números y . _ @ -)")
    ap.add_argument("--nombre", help="nombre completo (sale en «Elaborado por» de sus presupuestos)")
    ap.add_argument("--correo")
    ap.add_argument("--rol", default="administrador", help="por omisión: administrador")
    ap.add_argument("--password-stdin", action="store_true", help="leer la contraseña de la entrada estándar")
    args = ap.parse_args(argv)
    if args.reset_mfa:
        return _resetear_mfa(args)
    if not args.usuario:
        ap.error("falta --usuario (o use --reset-mfa USUARIO)")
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
