# -*- coding: utf-8 -*-
"""
Plantilla HTML mínima para un visor de geometrías independiente.

Genera una página autónoma que, si recibe datos GeoJSON, los incrusta en
un bloque <script> para que un visor cliente pueda consumirlos.
"""
import json


def build_geoportal_html(geojson_data=None, **kwargs) -> str:
    """Devuelve un HTML mínimo con los datos GeoJSON incrustados.

    Parameters
    ----------
    geojson_data : dict | str | None
        Colección GeoJSON a incrustar. Si es None se genera la página
        sin datos.
    **kwargs
        Opciones adicionales; se reconoce ``title`` (título de la página).
    """
    title = str(kwargs.get("title", "Geoportal"))
    if geojson_data is None:
        datos = "null"
    elif isinstance(geojson_data, str):
        datos = geojson_data
    else:
        datos = json.dumps(geojson_data, ensure_ascii=False)
    return (
        "<html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head>"
        f"<body><h3>{title}</h3>"
        f"<script>window.GEO_DATA = {datos};</script>"
        "</body></html>"
    )
