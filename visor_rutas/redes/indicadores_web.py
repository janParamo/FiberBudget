"""Indicators of what is done in THIS program (not in Kayako): the budgets each person generated in the web (today, yesterday and the last days; from redes.auditoria) and the activities
passed to planning from a ticket. They complement the Kayako ones in the panel of «Tickets»: they exist even when Kayako cannot be read, and they say who of the web made each budget."""
from typing import Any

ZONA = "America/Managua"
VENTANA_DIAS = 30

_INICIO = f"(date_trunc('day', now() AT TIME ZONE '{ZONA}') AT TIME ZONE '{ZONA}')"


def resumen(con: Any) -> dict[str, Any]:
    """{presupuestos: {hoy, ayer, ventana, por_persona: [{nombre, hoy, ayer, ventana}]}, planificacion: {hoy, ayer}, ventana_dias}. Reads only."""
    filas = con.execute(f"""SELECT COALESCE(NULLIF(usuario, ''), 'Sin nombre') AS nombre,
                                   count(*) FILTER (WHERE creado_en >= {_INICIO}) AS hoy,
                                   count(*) FILTER (WHERE creado_en >= {_INICIO} - interval '1 day' AND creado_en < {_INICIO}) AS ayer,
                                   count(*) AS ventana
                            FROM redes.auditoria
                            WHERE accion = 'presupuesto_generado' AND creado_en >= {_INICIO} - make_interval(days => %s)
                            GROUP BY 1 ORDER BY hoy DESC, ventana DESC, nombre""", (VENTANA_DIAS,)).fetchall()
    personas = [{"nombre": f["nombre"], "hoy": int(f["hoy"]), "ayer": int(f["ayer"]), "ventana": int(f["ventana"])} for f in filas]
    plan = con.execute(f"""SELECT count(*) FILTER (WHERE creado_en >= {_INICIO}) AS hoy,
                                  count(*) FILTER (WHERE creado_en >= {_INICIO} - interval '1 day' AND creado_en < {_INICIO}) AS ayer
                           FROM redes.plan_actividades WHERE ticket <> ''""").fetchone()
    return {"ventana_dias": VENTANA_DIAS,
            "presupuestos": {"hoy": sum(p["hoy"] for p in personas), "ayer": sum(p["ayer"] for p in personas), "ventana": sum(p["ventana"] for p in personas), "por_persona": personas},
            "planificacion": {"hoy": int(plan["hoy"]), "ayer": int(plan["ayer"])}}
