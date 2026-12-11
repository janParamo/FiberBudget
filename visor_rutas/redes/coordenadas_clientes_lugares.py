"""Coordenada de cada cliente del KMZ dentro de «Mis lugares»: carpeta «COORDENADA CLIENTES» → una subcarpeta por ciudad → una marca por cliente.

El cálculo (el extremo libre de cada línea con código de cliente) está en visor_rutas/coordenadas_clientes.py. Aquí solo se guarda el resultado en las
carpetas del usuario, de forma que sale en el panel «Lugares» como cualquier otra carpeta y se puede compartir, exportar a KMZ, etc.

`sincronizar` es idempotente: rehace la carpeta completa (la anterior se borra lógicamente), así que se puede correr cuantas veces haga falta. Se corre solo
al subir un KMZ nuevo (actualizar_red.subir_kmz / incorporar_kmz) y a mano con el método `sincronizar_coordenadas_clientes`.
Las marcas son de tipo «marca» (no «cliente»: ese tipo es el de la red dibujada y exige cables y nodos) con `propiedades.origen = coordenadas_clientes`.
"""
import logging
from typing import Any

from psycopg.types.json import Jsonb

from visor_rutas import coordenadas_clientes, kmz_capas
from visor_rutas.redes import lugares, repositorio, usuarios

log = logging.getLogger(__name__)

ORIGEN = "coordenadas_clientes"


def _borrar_anteriores(con: Any, actor: dict[str, Any]) -> int:
    """Logical delete of the earlier «COORDENADA CLIENTES» folders of the actor (root ones)."""
    viejas = [f["id"] for f in con.execute(
        "SELECT id FROM redes.lugares_carpetas WHERE usuario_id = %s AND padre_id IS NULL AND nombre = %s AND borrado_en IS NULL",
        (actor["id"], coordenadas_clientes.CARPETA)).fetchall()]
    if not viejas:
        return 0
    carpetas, elementos = lugares._descendientes(con, viejas)
    con.execute("UPDATE redes.lugares_elementos SET borrado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = ANY(%s)", (actor["id"], elementos))
    con.execute("UPDATE redes.lugares_carpetas SET borrado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = ANY(%s)", (actor["id"], carpetas))
    return len(elementos)


def sincronizar(con: Any, actor: dict[str, Any], *, incluir_baja: bool = False) -> dict[str, Any]:
    """Scans the KMZ in force and leaves «COORDENADA CLIENTES» (by city) in the actor's «Mis lugares». Administrators and verifiers."""
    usuarios.exigir_subir(actor)
    arbol = kmz_capas.asegurar()
    resultado = coordenadas_clientes.extraer(arbol, coordenadas_clientes.cargar_capa, incluir_baja)
    clientes = resultado["clientes"]
    with con.transaction():
        quitados = _borrar_anteriores(con, actor)
        raiz = lugares.guardar_carpeta(con, actor, nombre=coordenadas_clientes.CARPETA)["id"]
        por_ciudad: dict[str, int] = {}
        for c in clientes:
            if c["ciudad"] not in por_ciudad:
                por_ciudad[c["ciudad"]] = lugares.guardar_carpeta(con, actor, nombre=c["ciudad"], padre_id=raiz)["id"]
        filas = []
        for orden, c in enumerate(clientes):
            propiedades = {"origen": ORIGEN, "codigo": c["codigo"], "certeza": c["certeza"], "ciudad": c["ciudad"]}
            filas.append((por_ciudad[c["ciudad"]], c["nombre"][:lugares.MAX_NOMBRE] or c["codigo"], f"SRID=4326;POINT({c['lon']:.8f} {c['lat']:.8f})",
                          Jsonb({}), Jsonb(propiedades), orden, actor["id"]))
        if filas:
            with con.cursor() as cur:
                cur.executemany(
                    "INSERT INTO redes.lugares_elementos (carpeta_id, tipo, nombre, geom, estilo, propiedades, orden, creado_por) "
                    "VALUES (%s, 'marca', %s, %s, %s, %s, %s, %s)", filas)
        repositorio.registrar(con, actor["id"], "lugar_carpeta", raiz, "crear", {"coordenadas_clientes": [quitados, len(clientes)]})
    log.info("Client coordinates: %d points in %d cities for %s", len(clientes), len(por_ciudad), actor.get("nombre") or actor.get("id"))
    return {**lugares.arbol(con, actor), "carpeta_id": raiz, "resumen": resultado["resumen"], "reemplazados": quitados}


def refrescar_tras_kmz(con: Any, actor: dict[str, Any]) -> None:
    """After a new KMZ: the folder is remade; a failure here never undoes the upload of the network."""
    try:
        sincronizar(con, actor)
    except Exception:                                    # noqa: BLE001 - the KMZ is already in force; the folder can be remade by hand
        log.exception("Client coordinates: could not be refreshed after the KMZ upload")
