# -*- coding: utf-8 -*-
"""Tests del esquema de shapefiles (workers/shp_schema.py)."""
from __future__ import annotations

import os

import pytest

from workers import shp_schema as ss


def test_default_type_entero():
    import numpy as np
    assert ss._default_type_for_dtype(np.dtype("int64")) == "int:9"


def test_default_type_flotante():
    import numpy as np
    assert ss._default_type_for_dtype(np.dtype("float64")) == "float:24.15"


def test_default_type_texto():
    import numpy as np
    assert ss._default_type_for_dtype(np.dtype("O")) == "str:80"


def _make_gdf():
    import geopandas as gpd
    from shapely.geometry import Polygon
    poly = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    return gpd.GeoDataFrame(
        [{"POLI_ID": "0001", "AREA_M2": 1.0, "N_VERT": 4,
          "EXTRA": "libre", "geometry": poly}],
        crs="EPSG:32718")


def test_build_schema_usa_field_types_conocidos():
    gdf = _make_gdf()
    schema = ss.build_schema(gdf)
    props = schema["properties"]
    assert props["POLI_ID"] == "str:4"
    assert props["AREA_M2"] == "float:24.15"
    assert props["N_VERT"] == "int:4"
    # Columna no listada -> tipo por defecto segun su dtype.
    assert props["EXTRA"] == "str:80"
    assert schema["geometry"] == "Polygon"


def test_build_schema_geometry_type_explicito():
    gdf = _make_gdf()
    schema = ss.build_schema(gdf, geometry_type="LineString")
    assert schema["geometry"] == "LineString"


def test_sanitize_text_fields_trunca():
    import geopandas as gpd
    from shapely.geometry import Point
    largo = "X" * 20
    gdf = gpd.GeoDataFrame(
        [{"POLI_ID": largo, "geometry": Point(0, 0)}], crs="EPSG:32718")
    out = ss.sanitize_text_fields(gdf)
    assert len(out.iloc[0]["POLI_ID"]) == 4


def test_sanitize_text_fields_avisa_por_log():
    import geopandas as gpd
    from shapely.geometry import Point

    class _Log:
        def __init__(self):
            self.mensajes = []

        def emit(self, msg, nivel):
            self.mensajes.append((msg, nivel))

    log = _Log()
    gdf = gpd.GeoDataFrame(
        [{"LOTE": "ABCDEFGH", "geometry": Point(0, 0)}], crs="EPSG:32718")
    ss.sanitize_text_fields(gdf, log=log)
    assert any("excede" in m for m, _ in log.mensajes)


def test_write_shapefile_genera_archivo(tmp_path):
    gdf = _make_gdf()
    destino = str(tmp_path / "poly.shp")
    ss.write_shapefile(gdf, destino, geometry_type="Polygon")
    import geopandas as gpd
    leido = gpd.read_file(destino)
    assert len(leido) == 1
    assert "POLI_ID" in leido.columns


def test_build_schema_infiere_geometry_type():
    gdf = _make_gdf()
    # Sin geometry_type explicito, se infiere del primer registro.
    schema = ss.build_schema(gdf, geometry_type=None)
    assert schema["geometry"] == "Polygon"


def test_sanitize_text_fields_valor_none_se_conserva():
    import geopandas as gpd
    from shapely.geometry import Point
    gdf = gpd.GeoDataFrame(
        [{"POLI_ID": None, "geometry": Point(0, 0)}], crs="EPSG:32718")
    out = ss.sanitize_text_fields(gdf)
    assert out.iloc[0]["POLI_ID"] is None


def test_sanitize_text_fields_columna_ausente_no_falla():
    import geopandas as gpd
    from shapely.geometry import Point
    gdf = gpd.GeoDataFrame(
        [{"OTRO": "valor", "geometry": Point(0, 0)}], crs="EPSG:32718")
    # Ninguna columna controlada presente: devuelve el gdf intacto.
    out = ss.sanitize_text_fields(gdf)
    assert list(out.columns) == list(gdf.columns)


def test_write_shapefile_fallback_estandar(tmp_path):
    # Si la escritura con esquema explicito lanza, cae a la escritura estandar.
    import geopandas as gpd
    from shapely.geometry import Point

    class _Log:
        def __init__(self):
            self.msgs = []

        def emit(self, m, n):
            self.msgs.append((m, n))

    gdf = gpd.GeoDataFrame(
        [{"POLI_ID": "0001", "geometry": Point(0, 0)}], crs="EPSG:32718")
    destino = str(tmp_path / "pt.shp")
    original = gpd.GeoDataFrame.to_file
    llamadas = {"n": 0}

    def _to_file(self, *a, **k):
        # Falla solo la primera llamada (la del esquema explicito con schema=).
        if "schema" in k and llamadas["n"] == 0:
            llamadas["n"] += 1
            raise RuntimeError("simulado")
        return original(self, *a, **{kk: vv for kk, vv in k.items()
                                     if kk not in ("schema", "engine")})

    gpd.GeoDataFrame.to_file = _to_file
    try:
        log = _Log()
        ss.write_shapefile(gdf, destino, log=log, geometry_type="Point")
    finally:
        gpd.GeoDataFrame.to_file = original
    assert os.path.isfile(destino)
