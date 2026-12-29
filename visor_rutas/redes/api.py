"""Puerta única del módulo de redes: ServicioRedes.llamar(metodo, args).

La usan los dos caminos con el mismo resultado:
  - modo local: ventana_web.Api.redes(metodo, args)  -> identifica con el usuario de Windows;
  - modo remoto: POST /visor/redes/{metodo} {"args": {...}} (visor_api.py, X-Visor-Key)
                 -> identifica con la persona de la clave.
Solo se pueden llamar los métodos de METODOS; cada uno revisa sus permisos. Respuesta:
{"ok": true, ...} o {"ok": false, "error": "...", "errores"?: {...}, "conflicto"?: true}.
"""
import logging
import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterator

import psycopg

from visor_rutas import diagramas_visio
from visor_rutas.redes import (caidas, zabbix, coordenadas_clientes_lugares, lugares_a_red, actualizar_red,actualizar_visio, incorporar_kmz, bandejas, campo, db, diagrama, lienzo, lugares, lugares_presupuesto, importar_kmz, kmz_cambios, kmz_estilos, lugares_kmz, masivas_red, lugares_red, migracion_tablero, migrar, mufa, mufas_existentes, vincular_visio, pendientes, planificacion, problemas,
                               proyectos, red, respaldo, ruta_hilos, continuidad, acometidas, nodo, ubicar_corte, rack, splitters, trazado, usuarios, verificar)

log = logging.getLogger(__name__)


def _estado(con: Any, actor: dict[str, Any]) -> dict[str, Any]:
    postgis = con.execute("SELECT extversion FROM pg_extension WHERE extname = 'postgis'").fetchone()
    return {"usuario": usuarios.publico(actor),
            "puede": {"administrar": usuarios.es_admin(actor), "editar": usuarios.puede_editar(actor), "subir": usuarios.puede_subir(actor)},
            "migraciones": sorted(migrar.aplicadas(con)), "postgis": postgis["extversion"] if postgis else None}


METODOS: dict[str, Callable[..., dict[str, Any]]] = {
    "estado": _estado,
    "usuarios": usuarios.listar,
    "guardar_usuario": usuarios.guardar,
    "estado_usuario": usuarios.cambiar_estado,
    "historial_usuario": usuarios.historial,
    "resetear_password_usuario": usuarios.resetear_password,
    "desbloquear_usuario": usuarios.desbloquear,
    "resetear_mfa_usuario": usuarios.resetear_mfa,
    "eliminar_usuario": usuarios.eliminar,
    "auditoria": usuarios.auditoria,
    # fase 2: proyectos
    "proyectos": proyectos.listar,
    "proyecto": proyectos.obtener,
    "guardar_proyecto": proyectos.guardar,
    "duplicar_proyecto": proyectos.duplicar,
    "eliminar_proyecto": proyectos.eliminar,
    "restaurar_proyecto": proyectos.restaurar,
    "historial_proyecto": proyectos.historial,
    "usuarios_asignables": proyectos.usuarios_asignables,
    "geocodificar": proyectos.geocodificar,
    # fase 3: editor de red en el mapa
    "red_proyecto": red.red,
    "guardar_red": red.guardar,
    # fase 4: editor de mufa
    "mufa": mufa.leer,
    "guardar_mufa": mufa.guardar,
    "nodo": nodo.leer,                                        # a node as a physical place: its ODFs (ports as tiles), its OLTs and how they connect
    "convertir_visio_nodo": nodo.convertir_visio,             # administrators: the ODFs and OLTs of the Visio into the structure of their node
    "conectar_nodo_mufa": nodo.conectar_mufa,                 # a new cable from the node to a mufa: its fibres are assigned to the OLT ports
    "guardar_odf_nodo": nodo.guardar_odf,
    "nodo_imagen": nodo.imagen_odf,                           # the photo of the real ODF (read apart: it is big)
    "guardar_olt_nodo": nodo.guardar_olt,
    "guardar_enlace_nodo": nodo.guardar_enlace,
    # rack del nodo: modelos y cables, equipos en sus U y conexiones de varios hilos a la vez
    "rack": rack.leer,
    "rack_catalogo": rack.catalogo,
    "guardar_rack": rack.guardar_rack,
    "colocar_equipo": rack.colocar_equipo,
    "quitar_equipo": rack.quitar_equipo,
    "colocar_todo_rack": rack.colocar_todo,
    "ajustar_equipo": rack.ajustar_equipo,
    "marcar_enlace": rack.marcar_enlace,
    "conectar_rango": rack.conectar_rango,
    "desconectar_rango": rack.desconectar_rango,
    "quitar_cara": rack.quitar_cara,
    "empalmar_1a1": rack.empalmar_1a1,
    "crear_acometida": acometidas.crear,                      # a new cable (2…96 fibres) from the mufa, drawn as a small card
    "acometida_mufas": acometidas.mufas_para_conectar,
    "actualizar_acometida": acometidas.actualizar,
    "eliminar_acometida": acometidas.eliminar,
    "continuidad_mufa": continuidad.aplicar,                  # mufa de corte: the fibres written (1-12, 15…) go from one cable to the other with the same number
    # migración Visio, fase 4: modelo de la mufa y bandejas
    "guardar_modelo_mufa": bandejas.guardar_modelo,
    "mover_empalme": bandejas.mover_empalme,
    "bandeja_splitter": bandejas.bandeja_splitter,
    # migración Visio, fase 5: la red existente interactiva
    "mufa_existente": mufas_existentes.buscar,
    "validar_mufa": mufas_existentes.validar,
    "validar_zona": mufas_existentes.validar_zona,
    "asignar_visio": mufas_existentes.asignar_visio,
    "configurar_cable": mufas_existentes.configurar_cable,
    "red_de_mufas": mufas_existentes.red_de_mufas,
    "buscar_elementos": mufas_existentes.buscar_elementos,            # visor v2: buscador del mapa
    "buscar_clientes": mufas_existentes.buscar_clientes,              # a client of the whole network, to put it on a fibre / splitter output
    # migración Visio, fase 6: tablero y cola de corrección
    "tablero_migracion": migracion_tablero.tablero,
    "correcciones_migracion": migracion_tablero.correcciones,
    "exportar_correcciones": migracion_tablero.exportar_correcciones,
    # fase 5: trazado de hilo
    "trazar_hilo": trazado.trazar,
    "ubicar_corte": ubicar_corte.ubicar,                       # the point of a cut from the OTDR trace (replaces «Problemas»)
    "ruta_fusion_cliente": ruta_hilos.ruta_cliente,           # the fusion route of a client according to the diagrams: H1 of the client up to the splitter (or the node)
    "cortes_guardados": ubicar_corte.cortes_guardados,          # the cuts located with an OTDR trace, saved to look at them again
    "corte_guardado": ubicar_corte.corte_guardado,
    "triangular_caidas": caidas.triangular,                  # caídas masivas: where the down clients of a list converge (the mufa for the crew)
    "caidas_guardadas": caidas.caidas_guardadas,
    "caida_guardada": caidas.caida_guardada,
    "caidas_en_vivo": zabbix.caidas_en_vivo,                 # the down clients Zabbix reports now, placed and grouped (read-only, phase 1)
    # fase 6: diagrama lógico de red
    "diagramas": diagrama.listar,
    "guardar_diagrama": diagrama.guardar,
    "eliminar_diagrama": diagrama.eliminar,
    "generar_diagrama": diagrama.generar,
    # fase 7: problemas, pendientes, backup y exportación
    "problemas": problemas.listar,
    "problema": problemas.obtener,
    "foto_problema": problemas.foto,
    "guardar_problema": problemas.guardar,
    "eliminar_problema": problemas.eliminar,
    "historial_problema": problemas.historial,
    "referencias_proyecto": problemas.referencias,
    "pendientes": pendientes.listar,
    "guardar_pendiente": pendientes.guardar,
    "eliminar_pendiente": pendientes.eliminar,
    "historial_pendiente": pendientes.historial,
    "respaldos": respaldo.listar,
    "crear_respaldo": respaldo.crear,
    "restaurar_respaldo": respaldo.restaurar,
    "descargar_respaldo": respaldo.descargar,
    "exportar_proyecto": respaldo.exportar,
    # visor v2, fase 3: Mis lugares
    "lugares": lugares.arbol,
    "lugar": lugares.obtener,
    "guardar_lugar": lugares.guardar_lugar,
    "eliminar_lugar": lugares.eliminar_lugar,
    "adjunto_lugar": lugares.adjunto,
    "guardar_carpeta_lugares": lugares.guardar_carpeta,
    "eliminar_carpeta_lugares": lugares.eliminar_carpeta,
    "mover_lugares": lugares.mover,
    "visibilidad_lugares": lugares.visibilidad,
    "compartidos_lugares": lugares.compartidos,
    "compartir_lugares": lugares.compartir,
    "exportar_lugares_kmz": lugares_kmz.exportar,
    "importar_lugares_kmz": lugares_kmz.importar,
    # visor v2, fase 4: red dibujada en una carpeta
    "lugares_a_proyecto": lugares_red.guardar_como_proyecto,
    # visor v2, fase 4 (segunda parte): entrar a una mufa del KMZ y editar lo que ya existe
    "crear_mufa_kmz": mufas_existentes.crear_vacia,
    "cambios_kmz": kmz_cambios.listar,
    "editar_kmz": kmz_cambios.editar,
    "borrar_kmz": kmz_cambios.borrar,
    "deshacer_cambio_kmz": kmz_cambios.deshacer,
    # visor v2, fase 5: importar un KMZ a la red
    "importar_kmz_red": importar_kmz.importar,
    "importaciones_kmz": importar_kmz.listar,
    "importacion_kmz": importar_kmz.detalle,
    "mapa_importacion_kmz": importar_kmz.mapa,
    "aceptar_importacion_kmz": importar_kmz.aceptar,
    "modo_importacion_kmz": importar_kmz.cambiar_modo,
    "descartar_importacion_kmz": importar_kmz.descartar,
    "aplicar_importacion_kmz": importar_kmz.aplicar,
    "revertir_importacion_kmz": importar_kmz.revertir,
    "capa_importados_kmz": importar_kmz.capa,
    # visor v2, fase 6: coordenadas masivas
    "lugares_desde_masivas": masivas_red.a_lugares,
    "proyecto_desde_masivas": masivas_red.a_proyecto,
    "plan_llevar": planificacion.llevar_a_planificacion,
    "publicar_importacion_kmz": importar_kmz.publicar,
    "revertir_publicacion_kmz": importar_kmz.revertir_publicacion,
    # visor v2, fase 9: ícono / color propio de los elementos del KMZ
    "estilos_kmz": kmz_estilos.listar,
    "guardar_estilo_kmz": kmz_estilos.guardar,
    "quitar_estilo_kmz": kmz_estilos.quitar,
    # visor v2, fase 8: subir el KMZ nuevo y poner la base del presupuesto al día (administradores)
    "estado_actualizar_red": actualizar_red.estado,
    "subir_kmz_red": actualizar_red.subir_kmz,
    "incorporar_previa_kmz": incorporar_kmz.previa,
    "incorporar_kmz_red": incorporar_kmz.incorporar,
    "sincronizar_coordenadas_clientes": coordenadas_clientes_lugares.sincronizar,
    "destinos_aplicar_red": lugares_a_red.destinos,
    "aplicar_lugares_a_red": lugares_a_red.aplicar,
    "visio_estado": actualizar_visio.estado,
    "visio_subir": actualizar_visio.subir_visio,
    "visio_actualizar": actualizar_visio.actualizar_diagramas,
    "reenlazar_visio": vincular_visio.reenlazar,                  # fixes the Visio node numbers kept by the migrated mufas (a re-import renumbers them)
    "mufa_visio_kmz": vincular_visio.mufa_visio_kmz,              # a KMZ mufa -> its Visio node by name without MF/MUFA, comment and diagram texts
    "visio_progreso": actualizar_visio.progreso,
    "visio_subir_svg": diagramas_visio.subir_zip,                 # images exported by Visio itself (herramientas/exportar_svg_visio.py): the viewer prefers them
    "comparar_red_presupuesto": actualizar_red.comparar,
    "sincronizar_red_presupuesto": actualizar_red.sincronizar,
    "revertir_sincronizacion_red": actualizar_red.revertir_sincronizacion,
    # splitters de los diagramas: lo confirmado por una persona (visor_rutas/splitters_diagrama.py)
    "splitters_de_diagrama": splitters.de_diagrama,
    "confirmar_splitter": splitters.confirmar,
    "quitar_confirmacion_splitter": splitters.quitar_confirmacion,
    # app de campo: lo que ve y decide quien revisa (administrador / editor); el técnico usa /visor/campo/* (visor_rutas/campo_api.py)
    "campo_puntos": campo.puntos,
    "campo_jornadas": campo.jornadas,
    "campo_ubicaciones": campo.ubicaciones,
    "campo_editar": campo.editar_punto,
    "campo_aprobar": campo.aprobar,
    "campo_rechazar": campo.rechazar,
    "campo_foto": campo.foto_datos,
    "campo_trazos": campo.trazos,
    "campo_editar_trazo": campo.editar_trazo,
    "campo_aprobar_trazos": campo.aprobar_trazos,
    "campo_rechazar_trazos": campo.rechazar_trazos,
    # esquema de zona (lienzo): mufas y nodos de una zona en un mapa en blanco
    "lienzo_zonas": lienzo.zonas,
    "lienzo": lienzo.lienzo,
    "guardar_lienzo": lienzo.guardar_lienzo,
    "crear_lienzo": lienzo.crear_lienzo,
    "renombrar_lienzo": lienzo.renombrar_lienzo,
    "eliminar_lienzo": lienzo.eliminar_lienzo,
    "mufas_kmz_zona": lienzo.mufas_kmz,
    "aplicar_mufas_kmz_zona": lienzo.aplicar_mufas_kmz,
    "renombrar_elemento_zona": lienzo.renombrar_elemento,
    "crear_mufa_zona": lienzo.crear_mufa,                     # a mufa made by hand in the zone: name, coordinate and (optionally) its Visio mufa
    "vincular_visio_zona": lienzo.vincular_visio,             # link a mufa of the zone to a Visio mufa (checked: several share a name) / use one name for both
    "resumen_ruta_presupuesto": lugares_presupuesto.resumen_ruta,
    # sección 8: integridad de los datos
    "verificar_base": verificar.verificar,
}
# Methods that call Google: in remote mode they count for the person's hourly limit.
# What the role «tecnico» (the crews) may call here: who it is. Everything else of the network module is closed to it; the field app has its own endpoints.
PERMITIDOS_TECNICO = {"estado"}
# guest: the map, the routes and the budgets and nothing else: of the network module only who it is, the search box and what the map shows of the KMZ (read only).
PERMITIDOS_GUEST = {"estado", "buscar_elementos", "mufa_existente", "mufa_visio_kmz", "estilos_kmz", "cambios_kmz", "capa_importados_kmz"}
# prueba: read only in everything (it tests the endpoints without risk): these are the methods that only read.
SOLO_LECTURA = {"estado", "usuarios", "historial_usuario", "auditoria", "proyectos", "proyecto", "historial_proyecto", "usuarios_asignables", "geocodificar", "red_proyecto", "mufa", "mufa_existente", "mufa_visio_kmz",
                "red_de_mufas", "buscar_elementos", "buscar_clientes", "ruta_fusion_cliente", "cortes_guardados", "corte_guardado", "caidas_guardadas", "caida_guardada", "caidas_en_vivo", "acometida_mufas", "nodo", "nodo_imagen", "tablero_migracion", "correcciones_migracion", "exportar_correcciones", "trazar_hilo", "diagramas", "problemas", "problema",
                "foto_problema", "historial_problema", "referencias_proyecto", "pendientes", "historial_pendiente", "respaldos", "lugares", "lugar", "adjunto_lugar", "compartidos_lugares",
                "exportar_lugares_kmz", "cambios_kmz", "importaciones_kmz", "importacion_kmz", "mapa_importacion_kmz", "capa_importados_kmz", "estilos_kmz", "estado_actualizar_red",
                "visio_estado", "visio_progreso", "comparar_red_presupuesto", "splitters_de_diagrama", "campo_puntos", "campo_jornadas", "campo_ubicaciones", "campo_foto", "campo_trazos",
                "lienzo_zonas", "lienzo", "mufas_kmz_zona", "resumen_ruta_presupuesto"}
CON_LIMITE = {"geocodificar"}


class ServicioRedes:
    """The door of the network module for every caller. Two ways to hold the database:
      - by default (the server and the viewer): a POOL of connections (db.crear_pool; REDES_POOL_MIN / REDES_POOL_MAX of the .env, never more than PostgreSQL allows):
        each call takes its own connection, so several people work at once;
      - with `conectar` (the tests, or any caller that brings its own connection): ONE connection, re-opened if it breaks, calls serialized with a lock.
    The missing migrations are applied the first time the database is used."""

    _compartido: "ServicioRedes | None" = None
    _candado_compartido = threading.Lock()

    @classmethod
    def compartido(cls) -> "ServicioRedes":
        """The service of this process (one pool for the whole application)."""
        with cls._candado_compartido:
            if cls._compartido is None:
                cls._compartido = cls()
            return cls._compartido

    def __init__(self, conectar: Callable[[], Any] | None = None, params: dict[str, Any] | None = None):
        self._conectar = conectar or db.conectar
        self._params = params                      # database of the pool (tests); None = VISIO_DB_* of the configuration
        self._con_propia = conectar is not None
        self._con: Any = None
        self._pool: Any = None
        self._migrado = False
        self._lock = threading.Lock()

    # ---- the connection of a call
    def _abrir_pool(self) -> Any:
        with self._lock:
            if self._pool is None:
                pool = db.crear_pool(self._params)
                try:
                    with pool.connection() as con:
                        migrar.aplicar(con)
                except Exception:
                    pool.close()
                    raise
                self._pool, self._migrado = pool, True
            return self._pool

    def _conexion(self) -> Any:
        if self._con is not None and (self._con.closed or self._con.broken):
            self._con = None
        if self._con is None:
            self._con = self._conectar()
        if not self._migrado:
            migrar.aplicar(self._con)
            self._migrado = True
        return self._con

    @contextmanager
    def _usar(self) -> Iterator[Any]:
        """The connection for one call: its own one from the pool, or the single connection under the lock."""
        if not self._con_propia:
            with self._pool_listo().connection() as con:
                yield con
            return
        with self._lock:
            con = self._conexion()
            try:
                yield con
            except psycopg.Error:
                if self._con is not None and (self._con.closed or self._con.broken):
                    self._con = None
                raise

    def _pool_listo(self) -> Any:
        return self._pool if self._pool is not None else self._abrir_pool()

    def cerrar(self) -> None:
        with self._lock:
            if self._con is not None:
                self._con.close()
            self._con = None
            if self._pool is not None:
                self._pool.close()
            self._pool, self._migrado = None, False

    def estado_pool(self) -> dict[str, Any]:
        """For /health and diagnosis: size and use of the pool (empty when there is none)."""
        return dict(self._pool.get_stats()) if self._pool is not None else {}

    # ---- calls
    def ejecutar(self, funcion: Callable[..., dict[str, Any]], args: dict[str, Any] | None = None, *, persona_visor: str | None = None,
                 usuario_windows: str | None = None, rol_inicial: str | None = None, usuario_id: int | None = None) -> dict[str, Any]:
        """Like `llamar` for a function that is not in METODOS (the REST endpoints of the field app): same connection and identification, but
        the errors are raised (ErrorRedes and its subclasses, psycopg.Error) for the caller to turn into an HTTP status."""
        with self._usar() as con:
            actor = usuarios.identificar(con, persona_visor=persona_visor, usuario_windows=usuario_windows, rol_inicial=rol_inicial, usuario_id=usuario_id)
            return funcion(con, actor, **(args or {}))

    def con_conexion(self, funcion: Callable[[Any], Any]) -> Any:
        """`funcion(con)` with a connection of the module (login, sessions, audit). The errors are raised."""
        with self._usar() as con:
            return funcion(con)

    def rol_de(self, *, persona_visor: str | None = None, usuario_windows: str | None = None, usuario_id: int | None = None) -> str:
        """The role of the person (identifying them, which creates them as «lector» the first time): visor_api limits the roles «guest» and «prueba» with it on every
        endpoint. The errors are raised (RedesNoDisponible when the module is not configured, SinPermiso when the user is deactivated)."""
        with self._usar() as con:
            return str(usuarios.identificar(con, persona_visor=persona_visor, usuario_windows=usuario_windows, usuario_id=usuario_id).get("rol") or "")

    def llamar(self, metodo: str, args: dict[str, Any] | None = None, *, persona_visor: str | None = None,
               usuario_windows: str | None = None, usuario_id: int | None = None) -> dict[str, Any]:
        funcion = METODOS.get(str(metodo or ""))
        if funcion is None:
            return {"ok": False, "error": f"Operación desconocida: {metodo}"}
        if args is not None and not isinstance(args, dict):
            return {"ok": False, "error": "Datos no válidos"}
        try:
            with self._usar() as con:
                actor = usuarios.identificar(con, persona_visor=persona_visor, usuario_windows=usuario_windows, usuario_id=usuario_id)
                if actor.get("rol") == "tecnico" and metodo not in PERMITIDOS_TECNICO:       # a crew only uses the field app (/visor/campo/*): nothing of the network module
                    return {"ok": False, "error": "Su rol (técnico de campo) solo usa la app de campo: ve los postes y mufas existentes, no la red ni los proyectos"}
                if actor.get("rol") == "guest" and metodo not in PERMITIDOS_GUEST:
                    return {"ok": False, "error": "Su rol (guest) usa el mapa, las rutas y los presupuestos: no tiene acceso a esto"}
                if actor.get("rol") == "prueba" and metodo not in SOLO_LECTURA:
                    return {"ok": False, "error": "Su rol (prueba) es de solo lectura: no puede guardar ni cambiar nada"}
                try:
                    resultado = funcion(con, actor, **(args or {}))
                except TypeError as exc:
                    if "argument" not in str(exc):
                        raise
                    log.warning("Redes: bad arguments for %s (%s)", metodo, exc)
                    return {"ok": False, "error": "Datos no válidos para esta operación"}
            return {"ok": True, **resultado}
        except db.ConflictoVersion as exc:
            return {"ok": False, "conflicto": True, "error": str(exc)}
        except db.DatosInvalidos as exc:
            return {"ok": False, "error": str(exc), "errores": exc.errores}
        except db.ErrorRedes as exc:
            return {"ok": False, "error": str(exc)}
        except (ValueError, KeyError) as exc:
            log.warning("Redes: invalid data in %s (%s: %s)", metodo, type(exc).__name__, exc)
            return {"ok": False, "error": "Datos no válidos para esta operación"}
        except psycopg.Error as exc:
            log.exception("Redes: database error in %s", metodo)
            return {"ok": False, "error": f"Error de la base de redes ({type(exc).__name__}). Detalle en el log."}
