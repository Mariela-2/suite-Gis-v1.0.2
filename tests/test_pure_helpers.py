# -*- coding: utf-8 -*-
"""
Tests de utilidades puras de varios modulos:
  - workers/lotizacion.py : columnas seguras para shapefile y normalizacion de lote.
  - core/styles.py        : construccion de la hoja de estilos.
  - reports/report_generator.py : generacion del informe HTML.
"""
from __future__ import annotations

import pytest


# workers/lotizacion.py
def test_shp_safe_columns_recorta_nombres_largos():
    import geopandas as gpd
    from shapely.geometry import Point
    from workers.lotizacion import _shp_safe_columns
    gdf = gpd.GeoDataFrame(
        [{"NOMBRE_MUY_LARGO_1": 1, "geometry": Point(0, 0)}],
        crs="EPSG:32718")
    out = _shp_safe_columns(gdf)
    cols = [c for c in out.columns if c != out.geometry.name]
    assert all(len(c) <= 10 for c in cols)


def test_shp_safe_columns_evita_colisiones():
    import geopandas as gpd
    from shapely.geometry import Point
    from workers.lotizacion import _shp_safe_columns
    gdf = gpd.GeoDataFrame(
        [{"CAMPO_LARGO_A": 1, "CAMPO_LARGO_B": 2, "geometry": Point(0, 0)}],
        crs="EPSG:32718")
    out = _shp_safe_columns(gdf)
    cols = [c for c in out.columns if c != out.geometry.name]
    assert len(set(c.upper() for c in cols)) == len(cols)


def test_shp_safe_columns_nombres_cortos_intactos():
    import geopandas as gpd
    from shapely.geometry import Point
    from workers.lotizacion import _shp_safe_columns
    gdf = gpd.GeoDataFrame(
        [{"AREA_M2": 1.0, "geometry": Point(0, 0)}], crs="EPSG:32718")
    out = _shp_safe_columns(gdf)
    assert "AREA_M2" in out.columns


def test_normalize_lote_none_y_vacio():
    from workers.lotizacion import _normalize_lote
    assert _normalize_lote(None) is None
    assert _normalize_lote("   ") is None


def test_normalize_lote_numerico_entero():
    from workers.lotizacion import _normalize_lote
    assert _normalize_lote(1.0) == "1"
    assert _normalize_lote("2.0") == "2"
    assert _normalize_lote(5) == "5"


def test_normalize_lote_alfanumerico():
    from workers.lotizacion import _normalize_lote
    assert _normalize_lote(" 1ab ") == "1AB"
    assert _normalize_lote("1a") == "1A"


def test_normalize_lote_decimal_no_entero():
    from workers.lotizacion import _normalize_lote
    assert _normalize_lote("2.5") == "2.5"


# core/styles.py
def test_build_stylesheet_devuelve_css():
    from core.styles import build_stylesheet
    from config.colors import C
    css = build_stylesheet(C)
    assert isinstance(css, str)
    assert len(css) > 100
    # Debe insertar algun color del tema.
    assert C["accent"] in css or C["bg"] in css


# reports/report_generator.py
def test_report_generator_produce_html():
    from reports.report_generator import ReportGenerator
    data = {
        "excel_path": "/tmp/x.xlsx",
        "out_dir": "/tmp",
        "base_name": "salida",
        "crs": "UTM WGS84 Zona 18S",
        "decimales": 2,
        "gen_lados": True,
        "poly_count": 2,
        "errors": [],
        "warnings": [],
        "polygons": [
            {"id": 1, "letter": "A", "area": 100.0, "area_ha": 0.01,
             "perim": 40.0, "n_verts": 4, "valid": True},
            {"id": 2, "letter": "B", "area": 200.0, "area_ha": 0.02,
             "perim": 60.0, "n_verts": 5, "valid": True},
        ],
        "timestamp": "01/01/2026 10:00:00",
        "total_area": 300.0,
        "total_perim": 100.0,
    }
    html = ReportGenerator.generate(data)
    assert "<html" in html.lower() or "<!doctype" in html.lower()
    assert "salida" in html


def test_report_generator_con_advertencias():
    from reports.report_generator import ReportGenerator
    data = {
        "excel_path": "x.xlsx", "out_dir": ".", "base_name": "b",
        "crs": "EPSG", "decimales": 2, "gen_lados": False, "poly_count": 1,
        "errors": ["Un error"], "warnings": ["Una advertencia"],
        "polygons": [{"id": 1, "letter": "A", "area": 1.0, "area_ha": 0.0,
                      "perim": 4.0, "n_verts": 4, "valid": False}],
        "timestamp": "hoy", "total_area": 1.0, "total_perim": 4.0,
    }
    html = ReportGenerator.generate(data)
    assert "advertencia" in html.lower() or "error" in html.lower()
