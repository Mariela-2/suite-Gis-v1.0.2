# -*- coding: utf-8 -*-
"""
Paquete ``geoportal`` — Visor Mapa Base (Geoportal del Perú).

Este paquete puede usarse de tres formas:

1. **Integrado en Suite GIS (recomendado y compatible con .exe):**
   se importa ``geoportal.inproc`` y se arranca el servidor Flask en un
   hilo daemon DENTRO del mismo proceso. No requiere Python instalado en
   la máquina destino ni lanza procesos externos.

2. **Servidor web independiente (desarrollo):**
   ``python -m geoportal.app`` o ``python geoportal/app.py`` abre el visor
   en el navegador (http://127.0.0.1:5000).

3. **Ventana de escritorio independiente (QtWebEngine):**
   ``python -m geoportal.desktop``.

La importación de sus submódulos es tolerante tanto al modo *paquete*
(``import geoportal.app``) como al modo *script suelto* (ejecutar
``app.py`` con el directorio ``geoportal`` como CWD), para no romper la
compatibilidad con versiones anteriores.
"""

__all__ = ["app", "gis_core", "inproc", "desktop"]
