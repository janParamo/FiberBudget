"""Starts and stops the live outages from Zabbix (visor_rutas.redes.zabbix) for main.py, which does not import the redes module directly.

Read-only, and off unless ZABBIX_ACTIVO=1: see docs/zabbix-caidas-en-vivo.md.
"""
from visor_rutas.redes import zabbix

arrancar = zabbix.arrancar
detener = zabbix.detener
