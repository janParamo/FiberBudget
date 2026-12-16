"""Separar una red base migrada en dos, cuando las reglas (business_rules.yaml, migracion_visio.proyectos_base) dejan de juntar dos carpetas del Visio.

Caso que la originó (2026-12-15): «Red existente – Boaco y Chontales» juntaba las carpetas «Red Boaco» y «Red Juigalpa». Ahora son dos proyectos:

  - el proyecto de siempre se RENOMBRA a «Red existente – Boaco» (conserva su id, su historial, sus permisos y su esquema);
  - lo de la carpeta «Red Juigalpa» pasa a un proyecto nuevo «Red existente – Juigalpa», con lo que cuelga de cada mufa (splitters, conectores, conexiones,
    notas, diagramas, problemas y pendientes: lo mismo que mueve la migración cuando una regla cambia de región), sus cables, sus clientes y su posición en el
    esquema de zona. Quien tenía permiso en el proyecto junto lo tiene en los dos.

A qué lado va cada cosa:
  - una mufa / nodo / ODF por la carpeta del Visio de donde salió (ref_visio.zona) según las reglas nuevas;
  - lo que no trae una carpeta de esas reglas (una troncal como «MUFA DOS PINOS», un cliente, algo hecho a mano) va al lado de la mufa clasificada más cercana;
    sin coordenada se queda en el proyecto de siempre;
  - un cable va con su origen (la regla de la migración: «un cable vive en el proyecto de su origen»); los que unen los dos lados se informan.

Por defecto SIMULA (no escribe nada). Desde la VM, con la aplicación arriba:

    docker compose exec app python -m visor_rutas.redes.separar_red
    docker compose exec app python -m visor_rutas.redes.separar_red --aplicar      # respaldo previo y separación, en una transacción

Una segunda corrida no hace nada (la red ya está separada).
"""
import argparse
import json
import sys
from typing import Any

from visor_rutas.redes import migrar_visio, repositorio
from visor_rutas.redes.db import DatosInvalidos

ORIGEN = "Red existente – Boaco y Chontales"
QUEDA = "Red existente – Boaco"
NUEVA = "Red existente – Juigalpa"
TIPOS_RED = ("mufa", "nodo", "odf")


def _base(con: Any, nombre: str) -> dict[str, Any] | None:
    return con.execute("SELECT * FROM redes.proyectos WHERE es_red_base AND nombre = %s AND borrado_en IS NULL", (nombre,)).fetchone()


def _zona(nombre: str) -> str:
    return nombre.split("–")[-1].strip()


def _codigo(nombre: str) -> str:
    return "RED-" + migrar_visio._slug(nombre.replace("Red existente", ""))


def _repartir(con: Any, proyecto_id: int, r: dict[str, Any], queda: str, nueva: str) -> tuple[dict[int, str], list[dict[str, Any]], dict[int, str], list[dict[str, Any]]]:
    """(lado de cada elemento, elementos, lado de cada cable, cables). Lado = queda | nueva."""
    elementos = [dict(f) for f in con.execute(
        "SELECT id, tipo, nombre, ref_visio ->> 'zona' AS zona, ST_Y(ubicacion::geometry) AS lat, ST_X(ubicacion::geometry) AS lon "
        "FROM redes.elementos WHERE proyecto_id = %s AND borrado_en IS NULL ORDER BY id", (proyecto_id,)).fetchall()]
    lado: dict[int, str] = {}
    for e in elementos:
        region = migrar_visio.region_de_carpeta(e["zona"], r) if e["tipo"] in TIPOS_RED else None
        if region in (queda, nueva):
            lado[e["id"]] = region
    guias = [e for e in elementos if e["id"] in lado and e["lat"] is not None]
    for e in elementos:
        if e["id"] in lado:
            continue
        if e["lat"] is None or not guias:
            lado[e["id"]] = queda
            continue
        cerca = min(guias, key=lambda g: migrar_visio._distancia_km((float(e["lat"]), float(e["lon"])), (float(g["lat"]), float(g["lon"]))))
        lado[e["id"]] = lado[cerca["id"]]
    cables = [dict(f) for f in con.execute(
        "SELECT id, nombre, origen_id, destino_id FROM redes.cables WHERE proyecto_id = %s AND borrado_en IS NULL ORDER BY id", (proyecto_id,)).fetchall()]
    lado_c = {c["id"]: lado.get(c["origen_id"]) or lado.get(c["destino_id"]) or queda for c in cables}
    return lado, elementos, lado_c, cables


def _resumen(lado: dict[int, str], elementos: list[dict[str, Any]], lado_c: dict[int, str], cables: list[dict[str, Any]], queda: str, nueva: str) -> dict[str, Any]:
    def parte(nombre: str) -> dict[str, Any]:
        es = [e for e in elementos if lado[e["id"]] == nombre]
        return {"mufas": sorted(e["nombre"] for e in es if e["tipo"] in TIPOS_RED), "clientes": sum(e["tipo"] == "cliente" for e in es),
                "otros": sum(e["tipo"] not in TIPOS_RED and e["tipo"] != "cliente" for e in es), "cables": sum(lado_c[c["id"]] == nombre for c in cables)}
    entre = [c["nombre"] for c in cables if c["origen_id"] in lado and c["destino_id"] in lado and lado[c["origen_id"]] != lado[c["destino_id"]]]
    return {"quedan": parte(queda), "pasan": parte(nueva), "cables_entre_redes": entre}


def separar(con: Any, *, origen: str = ORIGEN, queda: str = QUEDA, nueva: str = NUEVA, reglas_: dict[str, Any] | None = None,
            simular: bool = True, usuario_id: int | None = None) -> dict[str, Any]:
    """Separates the base project `origen`: it is renamed `queda` and what the rules put in `nueva` moves to a new base project. Simulates by default."""
    r = migrar_visio.reglas(reglas_)
    zonas = r["proyectos_base"].get("zonas") or {}
    faltan = [n for n in (queda, nueva) if n not in zonas]
    if faltan or queda == nueva:
        raise DatosInvalidos({"reglas": f"business_rules.yaml (migracion_visio.proyectos_base.zonas) no tiene {', '.join(faltan) or 'dos proyectos distintos'}"})
    p = _base(con, origen) if origen != queda else None
    if p is None:
        if _base(con, queda) and _base(con, nueva):
            return {"simulacion": simular, "ya_separada": True, "mensaje": f"La red ya está separada en «{queda}» y «{nueva}»"}
        raise DatosInvalidos({"origen": f"No hay una red base «{origen}»"})
    if _base(con, nueva) or _base(con, queda):
        raise DatosInvalidos({"destino": f"Ya existe «{nueva if _base(con, nueva) else queda}»: revise a mano antes de separar"})
    lado, elementos, lado_c, cables = _repartir(con, p["id"], r, queda, nueva)
    salida = {"simulacion": simular, "ya_separada": False, "origen": origen, **_resumen(lado, elementos, lado_c, cables, queda, nueva)}
    if simular:
        return salida
    pasan = [e for e in elementos if lado[e["id"]] == nueva]
    with con.transaction():
        nuevo_id = migrar_visio._proyecto_base(con, nueva, [e for e in pasan if e["tipo"] in TIPOS_RED], usuario_id)
        for e in pasan:
            migrar_visio._mover_elemento(con, e["id"], p["id"], nuevo_id, usuario_id)
        for c in cables:
            if lado_c[c["id"]] == nueva:
                migrar_visio._mover(con, "cables", c["id"], p["id"], nuevo_id, usuario_id)
        # the schema positions follow their mufas, to a canvas of the same name in the new project
        ids = [e["id"] for e in pasan]
        for lz in con.execute("SELECT DISTINCT l.id, l.nombre FROM redes.lienzos l JOIN redes.lienzo_elementos le ON le.lienzo_id = l.id "
                              "WHERE l.proyecto_id = %s AND l.borrado_en IS NULL AND le.elemento_id = ANY(%s) ORDER BY l.id", (p["id"], ids)).fetchall():
            destino = con.execute("SELECT id FROM redes.lienzos WHERE proyecto_id = %s AND lower(nombre) = lower(%s) AND borrado_en IS NULL",
                                  (nuevo_id, lz["nombre"])).fetchone() or \
                con.execute("INSERT INTO redes.lienzos (proyecto_id, nombre, creado_por) VALUES (%s, %s, %s) RETURNING id", (nuevo_id, lz["nombre"], usuario_id)).fetchone()
            con.execute("UPDATE redes.lienzo_elementos SET lienzo_id = %s WHERE lienzo_id = %s AND elemento_id = ANY(%s)", (destino["id"], lz["id"], ids))
            con.execute("UPDATE redes.lienzos SET version = version + 1, actualizado_en = now(), actualizado_por = %s WHERE id = %s", (usuario_id, lz["id"]))
        con.execute("INSERT INTO redes.proyecto_usuarios (proyecto_id, usuario_id, asignado_por) SELECT %s, usuario_id, %s FROM redes.proyecto_usuarios "
                    "WHERE proyecto_id = %s ON CONFLICT DO NOTHING", (nuevo_id, usuario_id, p["id"]))
        quedan = [e for e in elementos if lado[e["id"]] == queda and e["tipo"] in TIPOS_RED and e["lat"] is not None]
        centro = (f"SRID=4326;POINT({sum(float(e['lon']) for e in quedan) / len(quedan):.6f} {sum(float(e['lat']) for e in quedan) / len(quedan):.6f})"
                  if quedan else None)
        con.execute("UPDATE redes.proyectos SET nombre = %s, codigo = %s, zona = %s, ubicacion = coalesce(%s::geometry, ubicacion), version = version + 1, "
                    "actualizado_en = now(), actualizado_por = %s WHERE id = %s", (queda, _codigo(queda), _zona(queda), centro, usuario_id, p["id"]))
        repositorio.registrar(con, usuario_id, "proyecto", p["id"], "editar",
                              {"nombre": [origen, queda], "codigo": [p["codigo"], _codigo(queda)], "zona": [p["zona"], _zona(queda)],
                               "separada": [None, f"lo de {nueva} pasó a ese proyecto"]}, proyecto_id=p["id"])
        repositorio.registrar(con, usuario_id, "proyecto", nuevo_id, "editar", {"separada_de": [None, origen]}, proyecto_id=nuevo_id)
    return {**salida, "proyecto_queda": p["id"], "proyecto_nuevo": nuevo_id}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Separa una red base migrada en dos (por defecto Boaco y Chontales → Boaco y Juigalpa). Sin --aplicar solo simula.")
    ap.add_argument("--origen", default=ORIGEN)
    ap.add_argument("--queda", default=QUEDA, help="nuevo nombre del proyecto de siempre")
    ap.add_argument("--nueva", default=NUEVA, help="proyecto nuevo con lo que se separa")
    ap.add_argument("--aplicar", action="store_true", help="hace el respaldo y separa (sin esto solo simula)")
    a = ap.parse_args(argv)
    from visor_rutas.redes import db, respaldo
    con = db.conectar()
    try:
        if a.aplicar and _base(con, a.origen):
            archivo, aviso = respaldo.respaldar(con, "separar_red", motivo=f"antes de separar {a.origen}")
            print(f"Respaldo: {archivo}" + (f" ({aviso})" if aviso else ""))
        r = separar(con, origen=a.origen, queda=a.queda, nueva=a.nueva, simular=not a.aplicar)
    except DatosInvalidos as exc:
        print("No se separó: " + "; ".join(exc.errores.values()), file=sys.stderr)
        return 1
    finally:
        con.close()
    print(json.dumps(r, ensure_ascii=False, indent=2))
    if r.get("simulacion") and not r.get("ya_separada"):
        print("SIMULACIÓN: no se escribió nada. Para separar, repita con --aplicar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
