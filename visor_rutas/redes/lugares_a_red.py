"""Aplicar lo de «Mis lugares» a la red de IDEAY: los elementos (o una carpeta entera) pasan al archivo RED DE IDEAY.kmz, en la carpeta de la red que se elija, y dejan de estar en Mis lugares.

Se usa la misma máquina que «Incorporar a la red» (incorporar_kmz.construir): cada elemento se agrega como un Placemark en su carpeta del KMZ (con el estilo de un hermano suyo; si la
carpeta no existe se crea), se comprueba que el archivo nuevo trae exactamente los elementos esperados y el anterior se guarda en `anteriores/`. Solo después se quitan de Mis lugares
(borrado lógico, con su historial). Las subcarpetas de la carpeta elegida pasan como subcarpetas de la carpeta de destino.
Solo administradores y solo lo propio (una carpeta compartida con edición no se puede aplicar a la red: no es de quien la usa).
"""
import json
import logging
import re
from typing import Any

from visor_rutas import kmz_capas
from visor_rutas.redes import actualizar_red, importar_kmz, incorporar_kmz, lugares, repositorio, usuarios
from visor_rutas.redes.db import DatosInvalidos, NoEncontrado, SinPermiso

log = logging.getLogger(__name__)
_IMAGEN = re.compile(r"<img\b[^>]*>|\[\[IMG:[^\]]*\]\]", re.I)


def _exigir_admin(actor: dict[str, Any]) -> None:
    if not usuarios.es_admin(actor):
        raise SinPermiso("Solo un administrador puede aplicar lugares a la red de IDEAY")


def destinos(con: Any, actor: dict[str, Any]) -> dict[str, Any]:
    """The folders of the KMZ in force (paths), to choose where the places go."""
    _exigir_admin(actor)
    try:
        arbol = kmz_capas.asegurar()
    except kmz_capas.KmzNoEncontrado as exc:
        raise DatosInvalidos({"red": str(exc)}) from None
    return {"destinos": sorted({c["ruta"] for c in arbol["carpetas"].values() if c.get("ruta")})}


def _destino_valido(destino: Any) -> str:
    partes = [" ".join(p.split()) for p in str(destino or "").replace("\\", "/").split("/")]
    partes = [p for p in partes if p]
    if len(partes) < 2:
        raise DatosInvalidos({"destino": "Elija la carpeta de la red donde van (por ejemplo RED DE IDEAY/…/MUFAS)"})
    return "/".join(partes)


def _reunir(con: Any, actor: dict[str, Any], carpeta_id: int | None, elemento_ids: list[int] | None) -> tuple[list[dict[str, Any]], list[int]]:
    """([{id, ruta relativa, nombre, geom, desc}], folders to delete) of what is going to the network."""
    if carpeta_id is not None:
        if not lugares._exigir(con, actor, int(carpeta_id), editar=True)["dueno"]:
            raise SinPermiso("Solo el dueño de la carpeta puede aplicarla a la red")
        carpetas, ids = lugares._descendientes(con, [int(carpeta_id)])
        nombres = {f["id"]: (f["padre_id"], f["nombre"]) for f in con.execute(
            "SELECT id, padre_id, nombre FROM redes.lugares_carpetas WHERE id = ANY(%s)", (carpetas,)).fetchall()}
    else:
        ids = [int(i) for i in (elemento_ids or [])]
        carpetas, nombres = [], {}
        for i in ids:
            e, acceso = lugares._del_elemento(con, actor, i, editar=True)
            if not acceso["dueno"]:
                raise SinPermiso("Solo el dueño puede aplicar sus lugares a la red")
    if not ids:
        raise DatosInvalidos({"destino": "No hay lugares que aplicar"})

    def relativa(cid: int) -> str:
        partes: list[str] = []
        while carpeta_id is not None and cid != int(carpeta_id) and cid in nombres:
            padre, nombre = nombres[cid]
            partes.insert(0, nombre)
            cid = padre
        return "/".join(partes)

    filas = con.execute(
        "SELECT id, carpeta_id, nombre, descripcion_html, ST_AsGeoJSON(geom, 8) AS geom FROM redes.lugares_elementos "
        "WHERE id = ANY(%s) AND borrado_en IS NULL ORDER BY orden, id", (ids,)).fetchall()
    return [{"id": f["id"], "relativa": relativa(f["carpeta_id"]) if carpeta_id is not None else "", "nombre": f["nombre"],
             "geom": json.loads(f["geom"]), "desc": _IMAGEN.sub("", f["descripcion_html"] or "").strip()} for f in filas], carpetas


def aplicar(con: Any, actor: dict[str, Any], *, destino: str, carpeta_id: int | None = None, elemento_ids: list[int] | None = None) -> dict[str, Any]:
    """The folder (`carpeta_id`) or the elements (`elemento_ids`) of Mis lugares go into the KMZ of the network, under the folder `destino`."""
    _exigir_admin(actor)
    destino = _destino_valido(destino)
    if (carpeta_id is None) == (not elemento_ids):
        raise DatosInvalidos({"destino": "Elija una carpeta o los lugares que se aplican"})
    elementos, carpetas = _reunir(con, actor, carpeta_id, elemento_ids)
    try:
        actual = kmz_capas.ruta_kmz()
    except kmz_capas.KmzNoEncontrado as exc:
        raise DatosInvalidos({"red": str(exc)}) from None
    crudo = actual.read_bytes()
    nuevos = [{"carpeta": "/".join(p for p in (destino, e["relativa"]) if p), "nombre": e["nombre"], "geom": e["geom"], "desc": e["desc"]} for e in elementos]
    esperados = len(importar_kmz.leer(crudo)) + len(nuevos)
    nuevo, cuenta = incorporar_kmz.construir(crudo, nuevos, [])
    if cuenta["no_encontrados"]:
        raise DatosInvalidos({"red": f"{cuenta['no_encontrados']} lugar(es) no se pudieron escribir en el KMZ; no se aplicó nada"})
    obtenidos = len(importar_kmz.leer(nuevo))
    if obtenidos != esperados:
        raise DatosInvalidos({"red": f"El archivo nuevo traería {obtenidos} elementos y se esperaban {esperados}; no se aplicó nada"})
    ids = [e["id"] for e in elementos]
    with con.transaction():
        con.execute("UPDATE redes.lugares_elementos SET borrado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = ANY(%s)", (actor["id"], ids))
        con.execute("UPDATE redes.lugares_adjuntos SET borrado_en = now() WHERE elemento_id = ANY(%s) AND borrado_en IS NULL", (ids,))
        if carpetas:
            con.execute("UPDATE redes.lugares_carpetas SET borrado_en = now(), actualizado_por = %s, version = version + 1 WHERE id = ANY(%s)", (actor["id"], carpetas))
        repositorio.registrar(con, actor["id"], "lugar_carpeta" if carpeta_id is not None else "lugar", int(carpeta_id) if carpeta_id is not None else ids[0],
                              "eliminar", {"aplicado_a_la_red": destino, "elementos": len(ids)})
        instalado = actualizar_red.instalar_kmz(nuevo, actual.name, actor)             # inside the transaction: if the file cannot be written nothing is removed
    log.info("Mis lugares -> network: %d elements into %s for %s", len(ids), destino, actor.get("nombre") or actor.get("id"))
    # the budget reads red_puntos / red_lineas, not the file: they are brought up to date now (what was applied is already in the KMZ; a failure here does not undo it)
    try:
        sincronizado = actualizar_red.sincronizar(con, actor)
        presupuesto = {"ok": True, "puntos": sincronizado["insertados"]["puntos"], "lineas": sincronizado["insertados"]["lineas"]}
    except Exception as exc:                                  # noqa: BLE001 - the network is already in the file; the base can be updated by hand in «Poner al día»
        log.exception("Mis lugares -> network: the budget base could not be brought up to date")
        presupuesto = {"ok": False, "error": str(exc)}
    return {**lugares.arbol(con, actor), "aplicados": len(ids), "destino": destino, "archivo": instalado["archivo"], "elementos_red": instalado["elementos"],
            "presupuesto": presupuesto}
