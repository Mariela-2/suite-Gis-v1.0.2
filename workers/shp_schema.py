# -*- coding: utf-8 -*-
"""
workers/shp_schema.py — Escritura de shapefiles con esquema de atributos explícito.

Escribe GeoDataFrames con tipos de campo precisos (str:4, float:24.15, int:4, etc.)
compatibles con ArcGIS / QGIS / Oracle Spatial, en lugar de dejar que GDAL infiera
los tipos. Se usa el motor fiona con el parámetro schema; si no está disponible,
cae a la escritura estándar sin interrumpir la generación.
"""
from __future__ import annotations

from typing import Dict, Optional

# Tipo fiona Double de alta precisión usado por todas las métricas.
_FLOAT_ALTA_PRECISION = "float:24.15"

# Diccionario de datos del proyecto (nombre de campo → tipo fiona)
FIELD_TYPES: Dict[str, str] = {
    # Identificadores
    "POLI_ID":   "str:4",        # requisito: String, longitud 4
    "LOTE":      "str:5",        # requisito: String, longitud 5 (admite 1A…)
    "MANZANA":   "str:5",        # requisito: String, longitud 5
    "PREFIJO":   "str:4",
    "TIPO":      "str:10",
    "ETIQUETA":  "str:12",
    "NOMBRE":    "str:50",
    "OBSERV":    "str:100",
    "ACOTACION": "str:60",
    # Métricas — Double de alta precisión
    "AREA_M2":   _FLOAT_ALTA_PRECISION,
    "AREA_HA":   _FLOAT_ALTA_PRECISION,
    "PERIM_M":   _FLOAT_ALTA_PRECISION,
    "LONG_M":    _FLOAT_ALTA_PRECISION,
    # Conteos — Short Integer (ancho DBF 4)
    "N_VERT":    "int:4",
    "LADO_ID":   "int:4",
}

# Longitud útil (caracteres) de los campos de texto controlados; se usa para
# truncar de forma explícita ANTES de escribir y así evitar truncados
# silenciosos del driver.
TEXT_LIMITS: Dict[str, int] = {
    "POLI_ID": 4, "LOTE": 5, "MANZANA": 5, "PREFIJO": 4,
    "TIPO": 10, "ETIQUETA": 12, "NOMBRE": 50, "OBSERV": 100,
    "ACOTACION": 60,
}


def _default_type_for_dtype(dtype) -> str:
    """Tipo fiona por defecto para columnas no contempladas en FIELD_TYPES."""
    import numpy as np
    try:
        if np.issubdtype(dtype, np.integer):
            return "int:9"
        if np.issubdtype(dtype, np.floating):
            return _FLOAT_ALTA_PRECISION
    except Exception:
        pass
    return "str:80"


def build_schema(gdf, geometry_type: Optional[str] = None) -> dict:
    """Construye el esquema fiona explícito para el GeoDataFrame dado.

    El orden de los campos se conserva tal como aparece en el GeoDataFrame
    (que a su vez respeta el orden de creación de las filas), garantizando
    tablas de atributos uniformes entre ejecuciones.
    """
    props = {}
    geom_col = gdf.geometry.name
    for col in gdf.columns:
        if col == geom_col:
            continue
        props[str(col)] = FIELD_TYPES.get(
            str(col), _default_type_for_dtype(gdf[col].dtype))
    if geometry_type is None:
        # Inferir del primer registro (todas las capas del proyecto son
        # homogéneas: Polygon o LineString).
        try:
            geometry_type = gdf.geometry.iloc[0].geom_type
        except Exception:
            geometry_type = "Polygon"
    return {"geometry": geometry_type, "properties": props}


def _truncar_valor(v, col: str, limit: int, log=None):
    """Trunca `v` a `limit` caracteres avisando por el log si excede."""
    if v is None:
        return None
    s = str(v)
    if len(s) <= limit:
        return s
    if log is not None:
        try:
            log.emit(f"⚠ Valor «{s}» del campo {col} excede "
                     f"{limit} caracteres; se trunca a "
                     f"«{s[:limit]}».", "warn")
        except Exception:
            pass
    return s[:limit]


def sanitize_text_fields(gdf, log=None):
    """Trunca de forma explícita los campos de texto a su longitud de
    diccionario (TEXT_LIMITS), avisando por el log si algún valor excede la
    longitud del campo. No altera columnas numéricas ni la geometría."""
    for col, limit in TEXT_LIMITS.items():
        if col not in gdf.columns:
            continue
        try:
            gdf[col] = gdf[col].map(
                lambda v, _c=col, _lim=limit: _truncar_valor(v, _c, _lim, log))
        except Exception:
            pass
    return gdf


def write_shapefile(gdf, path: str, *, log=None,
                    geometry_type: Optional[str] = None) -> None:
    """Escribe ``gdf`` en ``path`` con el esquema profesional del proyecto.

    1) Trunca campos de texto a su longitud declarada (con aviso).
    2) Escribe con motor fiona + ``schema`` explícito (tipos exactos).
    3) Si fiona no está disponible, cae a la escritura estándar para no
       bloquear jamás la generación (los datos siguen siendo correctos,
       solo los anchos de campo serían los inferidos por el driver).
    """
    gdf = sanitize_text_fields(gdf, log=log)
    schema = build_schema(gdf, geometry_type=geometry_type)
    try:
        gdf.to_file(path, driver="ESRI Shapefile", encoding="utf-8",
                    schema=schema, engine="fiona")
        return
    except TypeError:
        # geopandas antiguo sin soporte de engine/schema.
        pass
    except Exception as e:
        if log is not None:
            try:
                log.emit("⚠ Escritura con esquema explícito falló "
                         f"({e}); se usa la escritura estándar.", "warn")
            except Exception:
                pass
    gdf.to_file(path, encoding="utf-8")
