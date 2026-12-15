"""Escrituras del módulo de redes: actualización con versión (bloqueo optimista) e historial.

Toda escritura de un servicio pasa por aquí dentro de `with con.transaction():`, así el cambio y
su registro en redes.historial se guardan juntos o no se guarda ninguno.
"""
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg import sql
from psycopg.types.json import Jsonb

from visor_rutas.redes.db import ConflictoVersion, NoEncontrado

# Columns of each table that services may write (anything else is never interpolated in SQL).
COLUMNAS = {
    "usuarios": {"nombre", "correo", "rol", "persona_visor", "usuario_windows", "usuario", "borrado_en", "limite_consultas_hora"},
    "proyectos": {"codigo", "nombre", "descripcion", "padre_id", "ubicacion", "area", "imagen", "imagen_tipo",
                  "miniatura", "es_red_base", "zona", "borrado_en"},
    "elementos": {"proyecto_id", "tipo", "subtipo", "nombre", "codigo", "ubicacion", "propiedades", "ref_externa",
                  "ubicacion_fuente", "fuente", "confianza", "estado_migracion", "ref_visio", "borrado_en"},
    "cables": {"proyecto_id", "nombre", "descripcion", "clase", "tipo", "hilos", "hilos_por_buffer", "color",
               "origen_id", "destino_id", "vertices", "geom", "cruces", "longitud_m", "metraje",
               "configuracion_estimada", "tipo_fibra", "fuente", "confianza", "geom_fuente", "estado_migracion", "ref_visio",
               "borrado_en"},
    "notas": {"proyecto_id", "contexto", "mufa_id", "elemento_id", "ubicacion", "x", "y", "html", "ancho", "color_fondo", "color_texto", "borrado_en"},
    "hilos": {"cable_id", "numero", "estado", "observacion", "borrado_en"},
    "splitters": {"proyecto_id", "mufa_id", "nombre", "salidas", "relacion", "conector", "x", "y", "propiedades", "fuente",
                  "confianza", "clase", "borrado_en"},
    "conectores": {"proyecto_id", "mufa_id", "nombre", "tipo", "x", "y", "borrado_en"},
    "conexiones": {"proyecto_id", "mufa_id", "a_hilo_id", "a_puerto_id", "b_hilo_id", "b_puerto_id", "bandeja",
                   "posicion_en_bandeja", "fuente", "confianza", "posicion_estimada", "sangria", "tipo", "borrado_en"},
    # migración de la red existente (Visio): modelo de mufa, bandejas y clientes
    "mufa_modelos": {"mufa_id", "formato", "capacidad", "empalmes_por_bandeja", "bandejas", "modelo_estimado", "fuente", "motivo", "avisos",
                     "borrado_en"},
    "mufa_bandejas": {"mufa_id", "numero", "capacidad", "splitter_id", "fuente", "borrado_en"},
    "puerto_servicios": {"puerto_id", "codigo_cliente", "nombre", "id_servicio", "elemento_id", "hilo_cliente", "fuente", "confianza", "borrado_en"},
    "nodo_odfs": {"nodo_id", "nombre", "puertos", "fuente", "estimado", "ref_elemento_id", "columnas", "filas", "imagen", "imagen_tipo", "imagen_version",
                  "modelo_id", "rack_id", "rack_u", "alto_u", "disp_manual", "borrado_en"},
    "nodo_olts": {"nodo_id", "nombre", "puertos", "fuente", "estimado", "modelo_id", "rack_id", "rack_u", "alto_u", "columnas", "filas", "disp_manual", "borrado_en"},
    "nodo_racks": {"nodo_id", "nombre", "unidades", "borrado_en"},
    "nodo_enlaces": {"nodo_id", "olt_id", "olt_puerto", "odf_id", "odf_puerto", "hilo_id", "tipo_cable_id", "tipo_cable_hilo_id", "en_falla", "borrado_en"},
    "hilo_servicios": {"hilo_id", "codigo_cliente", "nombre", "id_servicio", "elemento_id", "hilo_cliente", "segmento", "fuente", "confianza", "borrado_en"},
    "mufa_clientes": {"mufa_id", "codigo_cliente", "nombre", "id_servicio", "elemento_id", "hilos", "x", "y", "largo", "baja", "fuente", "confianza", "borrado_en"},
    "diagramas_logicos": {"proyecto_id", "titulo", "elemento_id", "splitter_id", "direccion", "incluir_clientes", "borrado_en"},
    "problemas": {"proyecto_id", "elemento_id", "cable_id", "titulo", "descripcion", "severidad", "estado", "ubicacion",
                  "cerrado_en", "borrado_en"},
    "pendientes": {"proyecto_id", "elemento_id", "cable_id", "titulo", "descripcion", "responsable_id", "fecha_limite", "estado",
                   "hecho_en", "borrado_en"},
    # visor v2, fase 3: Mis lugares (lo personal de cada usuario)
    "lugares_carpetas": {"usuario_id", "padre_id", "nombre", "orden", "visible", "expandida", "borrado_en"},
    "kmz_cambios": {"clave", "carpeta", "nombre", "tipo", "accion", "antes", "despues", "publicado", "importacion_id", "borrado_en"},
    "kmz_estilos": {"clave", "alcance", "carpeta", "nombre", "estilo", "borrado_en"},
    "kmz_importaciones": {"archivo", "md5", "modo", "modo_sugerido", "estado", "conteos", "aplicada_en", "aplicada_por", "revertida_en", "publicada",
                          "publicacion", "publicada_en", "borrado_en"},
    # app de campo (migración 017)
    "campo_jornadas": {"usuario_id", "nombre", "notas", "inicio", "fin", "borrado_en"},
    "campo_puntos": {"uuid_cliente", "jornada_id", "usuario_id", "tipo", "subtipo", "nombre", "notas", "ubicacion", "precision_m", "altitud", "origen_coord",
                     "capturado_en", "estado", "motivo_rechazo", "revisado_por", "revisado_en", "elemento_red_id", "lugar_id", "borrado_en"},
    "campo_fotos": {"uuid_cliente", "punto_id", "archivo", "tipo", "tamano", "miniatura", "borrado_en"},
    "campo_trazos": {"uuid_cliente", "jornada_id", "usuario_id", "geom", "postes", "modo", "tipo_cable", "hilos", "notas", "estado", "capturado_en", "borrado_en", "longitud_m",
                     "motivo_rechazo", "revisado_por", "revisado_en", "cable_id", "lugar_id"},
    "lugares_elementos": {"carpeta_id", "tipo", "nombre", "descripcion_html", "geom", "estilo", "vista", "propiedades", "orden", "visible",
                          "borrado_en"},
}
NO_AUDITAR = {"version", "actualizado_en", "actualizado_por", "creado_en", "creado_por"}


def _json(valor: Any) -> Any:
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (bytes, memoryview)):
        return f"<{len(valor)} bytes>"
    return valor


def diferencias(antes: dict[str, Any] | None, despues: dict[str, Any] | None) -> dict[str, Any]:
    """{campo: [antes, después]} of the audited fields that changed."""
    antes, despues = antes or {}, despues or {}
    return {k: [_json(antes.get(k)), _json(despues.get(k))] for k in sorted(set(antes) | set(despues))
            if k not in NO_AUDITAR and antes.get(k) != despues.get(k)}


def registrar(con: Any, usuario_id: int | None, entidad: str, entidad_id: int | None, accion: str,
              cambio: dict[str, Any] | None = None, proyecto_id: int | None = None) -> None:
    con.execute("INSERT INTO redes.historial (usuario_id, proyecto_id, entidad, entidad_id, accion, cambio) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (usuario_id, proyecto_id, entidad, entidad_id, accion, Jsonb(cambio) if cambio is not None else None))


def obtener(con: Any, tabla: str, id_: int, *, bloquear: bool = False) -> dict[str, Any]:
    if tabla not in COLUMNAS:
        raise ValueError(tabla)
    consulta = sql.SQL("SELECT * FROM redes.{} WHERE id = %s" + (" FOR UPDATE" if bloquear else "")).format(
        sql.Identifier(tabla))
    fila = con.execute(consulta, (id_,)).fetchone()
    if fila is None:
        raise NoEncontrado("El registro ya no existe")
    return fila


def insertar(con: Any, tabla: str, valores: dict[str, Any], usuario_id: int | None) -> dict[str, Any]:
    if tabla not in COLUMNAS or not set(valores) <= COLUMNAS[tabla]:
        raise ValueError(f"Columnas no permitidas en {tabla}: {set(valores) - COLUMNAS.get(tabla, set())}")
    columnas = list(valores) + ["creado_por"]
    consulta = sql.SQL("INSERT INTO redes.{} ({}) VALUES ({}) RETURNING *").format(
        sql.Identifier(tabla), sql.SQL(", ").join(map(sql.Identifier, columnas)),
        sql.SQL(", ").join(sql.Placeholder() * len(columnas)))
    return con.execute(consulta, [*valores.values(), usuario_id]).fetchone()


def actualizar(con: Any, tabla: str, id_: int, version: int, valores: dict[str, Any],
               usuario_id: int | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(row before, row after). ConflictoVersion if someone saved since `version` was read."""
    if tabla not in COLUMNAS or not set(valores) <= COLUMNAS[tabla]:
        raise ValueError(f"Columnas no permitidas en {tabla}: {set(valores) - COLUMNAS.get(tabla, set())}")
    antes = obtener(con, tabla, id_, bloquear=True)
    if antes["version"] != int(version):
        raise ConflictoVersion()
    asignaciones = [sql.SQL("{} = %s").format(sql.Identifier(c)) for c in valores]
    asignaciones += [sql.SQL("version = version + 1"), sql.SQL("actualizado_en = now()"),
                     sql.SQL("actualizado_por = %s")]
    consulta = sql.SQL("UPDATE redes.{} SET {} WHERE id = %s AND version = %s RETURNING *").format(
        sql.Identifier(tabla), sql.SQL(", ").join(asignaciones))
    despues = con.execute(consulta, [*valores.values(), usuario_id, id_, int(version)]).fetchone()
    if despues is None:
        raise ConflictoVersion()
    return antes, despues


def cable_visible(alias: str = "c") -> str:
    """SQL condition: the cables that are shown in the zone schema and in the mufa editor.
    1) What the data says: the ones the user made by hand, the ones the Visio map says by itself (which mufa to which, with the fibre count known) and any with
       fibres already spliced. A migrated cable whose fibre count could not be determined (an estimate or unknown) stays hidden, not deleted, until the user connects
       or configures it (that makes it «editada»).
    2) Where the mufas are: a migrated cable is a GUESS about who is connected to whom. While its two mufas are not in the schema yet the guess is shown (the editor of
       a mufa that is not placed tells what it seems connected to); once one of them is placed, the guess only counts when the other one is placed too (in the same
       schema). Hand-made and edited cables always count."""
    a = alias
    return (f"(({a}.fuente IS NULL OR {a}.estado_migracion::text IN ('editada', 'validada') "
            f"OR ({a}.hilos IS NOT NULL AND {a}.fuente::text <> 'estimado') "
            f"OR EXISTS (SELECT 1 FROM redes.conexiones x JOIN redes.hilos h ON h.id IN (x.a_hilo_id, x.b_hilo_id) "
            f"WHERE h.cable_id = {a}.id AND x.borrado_en IS NULL)) "
            f"AND ({a}.fuente IS NULL OR {a}.estado_migracion::text IN ('editada', 'validada') "
            f"OR EXISTS (SELECT 1 FROM redes.lienzo_elementos p JOIN redes.lienzo_elementos q ON q.lienzo_id = p.lienzo_id "
            f"JOIN redes.lienzos l ON l.id = p.lienzo_id AND l.borrado_en IS NULL WHERE p.elemento_id = {a}.origen_id AND q.elemento_id = {a}.destino_id) "
            f"OR NOT EXISTS (SELECT 1 FROM redes.lienzo_elementos p JOIN redes.lienzos l ON l.id = p.lienzo_id AND l.borrado_en IS NULL "
            f"WHERE p.elemento_id IN ({a}.origen_id, {a}.destino_id))))")
