# -*- coding: utf-8 -*-
"""Tests de importación/exportación de capas (workers/gis_io.py).

Los workers se prueban de forma síncrona invocando run() directamente
(sin arrancar el QThread), con archivos reales en tmp_path.
"""
from __future__ import annotations

import os

import pytest
import geopandas as gpd
from shapely.geometry import LineString, MultiPolygon, Point, Polygon

from workers.gis_io import (WorkerExportLayers, WorkerImportLayer,
                            list_gpkg_layers, _habilitar_drivers_kml)


CUAD = [(580000, 8540000), (580100, 8540000),
        (580100, 8540100), (580000, 8540100)]
TRI = [(580200, 8540000), (580300, 8540000), (580250, 8540080)]


def _ejecutar_import(path=None, **kw):
    w = WorkerImportLayer(path or "", **kw)
    logs, fins = [], []
    w.log_signal.connect(lambda m, t: logs.append((t, m)))
    w.finished_sig.connect(lambda ok, payload: fins.append((ok, payload)))
    w.run()
    assert fins, "el worker no emitió finished_sig"
    return fins[-1], logs


def _ejecutar_export(rings, out_path, fmt, **kw):
    w = WorkerExportLayers(rings, str(out_path), fmt, **kw)
    logs, fins = [], []
    w.log_signal.connect(lambda m, t: logs.append((t, m)))
    w.finished_sig.connect(lambda ok, ruta: fins.append((ok, ruta)))
    w.run()
    assert fins
    return fins[-1], logs


def _capa_shp(tmp_path, nombre="capa"):
    gdf = gpd.GeoDataFrame({"NOMBRE": ["P1", "P2"]},
                           geometry=[Polygon(CUAD), Polygon(TRI)], crs=32718)
    ruta = tmp_path / f"{nombre}.shp"
    gdf.to_file(ruta)
    return ruta


# IMPORT
def test_import_archivo_inexistente():
    (ok, payload), logs = _ejecutar_import("/no/existe.shp")
    assert ok is False
    assert any("no existe" in m.lower() or "err" == t for t, m in logs)


def test_import_shapefile(tmp_path):
    ruta = _capa_shp(tmp_path)
    (ok, payload), _ = _ejecutar_import(str(ruta))
    assert ok is True
    assert payload["kind"] == "polygon"
    assert payload["n_features"] == 2
    assert len(payload["rings"]) == 2
    assert payload["bbox"] is not None
    assert "32718" in payload["crs"]


def test_import_geojson_con_reproyeccion(tmp_path):
    ruta = tmp_path / "capa.geojson"
    gpd.GeoDataFrame(geometry=[Polygon(CUAD)], crs=32718) \
        .to_file(ruta, driver="GeoJSON")
    (ok, payload), _ = _ejecutar_import(str(ruta), target_epsg=4326)
    assert ok is True
    x, y = payload["rings"][0][0]
    assert -76 < x < -73 and -14 < y < -12   # reproyectado a lon/lat


def test_import_gpkg_con_capa(tmp_path):
    ruta = tmp_path / "datos.gpkg"
    gpd.GeoDataFrame(geometry=[Polygon(CUAD)], crs=32718) \
        .to_file(ruta, layer="lotes", driver="GPKG")
    gpd.GeoDataFrame(geometry=[Point(0, 0)], crs=32718) \
        .to_file(ruta, layer="puntos", driver="GPKG")
    capas = list_gpkg_layers(str(ruta))
    assert set(capas) >= {"lotes", "puntos"}
    (ok, payload), _ = _ejecutar_import(str(ruta), layer="lotes")
    assert ok and payload["kind"] == "polygon"


def test_import_lineas_y_puntos(tmp_path):
    ruta = tmp_path / "lineas.geojson"
    gpd.GeoDataFrame(geometry=[LineString([(0, 0), (5, 5), (9, 0)])],
                     crs=32718).to_file(ruta, driver="GeoJSON")
    (ok, payload), _ = _ejecutar_import(str(ruta))
    assert ok and payload["kind"] == "line"

    ruta2 = tmp_path / "puntos.geojson"
    gpd.GeoDataFrame(geometry=[Point(1, 2), Point(3, 4)], crs=32718) \
        .to_file(ruta2, driver="GeoJSON")
    (ok2, payload2), _ = _ejecutar_import(str(ruta2))
    assert ok2 and payload2["kind"] == "point"


def test_import_multipolygon(tmp_path):
    ruta = tmp_path / "multi.geojson"
    mp = MultiPolygon([Polygon(CUAD), Polygon(TRI)])
    gpd.GeoDataFrame(geometry=[mp], crs=32718).to_file(ruta, driver="GeoJSON")
    (ok, payload), _ = _ejecutar_import(str(ruta))
    assert ok and len(payload["rings"]) == 2


def test_import_csv_xy(tmp_path):
    ruta = tmp_path / "puntos.csv"
    ruta.write_text("este,norte,nombre\n"
                    "580000,8540000,A\n580100,8540000,B\n580100,8540100,C\n",
                    encoding="utf-8")
    (ok, payload), _ = _ejecutar_import(str(ruta), x_field="este",
                                        y_field="norte")
    assert ok is True
    assert payload["kind"] == "point"
    assert payload["n_features"] == 3


def test_import_csv_autodetecta_columnas(tmp_path):
    # Si los nombres indicados no existen, se autodetectan columnas numéricas.
    ruta = tmp_path / "auto.csv"
    ruta.write_text("a,b\n580000,8540000\n580100,8540100\n",
                    encoding="utf-8")
    (ok, payload), _ = _ejecutar_import(str(ruta), x_field="este",
                                        y_field="norte")
    assert ok is True and payload["n_features"] == 2


def test_import_csv_sin_datos_numericos_falla(tmp_path):
    ruta = tmp_path / "malo.csv"
    ruta.write_text("a,b\nhola,mundo\nfoo,bar\n", encoding="utf-8")
    (ok, _), logs = _ejecutar_import(str(ruta))
    assert ok is False


def test_import_wkt_texto():
    wkt = ("POLYGON ((0 0, 10 0, 10 10, 0 10, 0 0))\n"
           "POLYGON ((20 0, 30 0, 25 8, 20 0))")
    (ok, payload), _ = _ejecutar_import(wkt_text=wkt)
    assert ok is True
    assert len(payload["rings"]) == 2
    assert payload["kind"] == "polygon"


def test_import_wkt_invalido():
    (ok, _), logs = _ejecutar_import(wkt_text="ESTO NO ES WKT")
    assert ok is False


def test_import_geojson_vacio(tmp_path):
    ruta = tmp_path / "vacio.geojson"
    ruta.write_text('{"type": "FeatureCollection", "features": []}',
                    encoding="utf-8")
    (ok, _), logs = _ejecutar_import(str(ruta))
    assert ok is False


def test_habilitar_drivers_kml_no_falla():
    _habilitar_drivers_kml()
    import fiona
    assert fiona.drvsupport.supported_drivers.get("KML") == "rw"


def test_import_kml(tmp_path):
    _habilitar_drivers_kml()
    ruta = tmp_path / "capa.kml"
    gdf = gpd.GeoDataFrame({"Name": ["p"]},
                           geometry=[Polygon([(-74.2, -13.15),
                                              (-74.19, -13.15),
                                              (-74.19, -13.14)])], crs=4326)
    try:
        gdf.to_file(ruta, driver="KML")
    except Exception:
        pytest.skip("driver KML de escritura no disponible en fiona")
    (ok, payload), _ = _ejecutar_import(str(ruta))
    assert ok is True


# EXPORT
@pytest.mark.parametrize("fmt, principal", [
    ("shp", "salida.shp"),
    ("gpkg", "salida.gpkg"),
    ("geojson", "salida.geojson"),
    ("csv", "salida.csv"),
])
def test_export_formatos_basicos(tmp_path, fmt, principal):
    out = tmp_path / principal
    (ok, ruta), logs = _ejecutar_export(
        [CUAD, TRI], out, fmt, src_epsg=32718, names=["Lote 1", "Lote 2"])
    assert ok is True, logs
    assert os.path.exists(ruta)
    if fmt in ("shp", "gpkg", "geojson"):
        gdf = gpd.read_file(ruta)
        assert len(gdf) == 2


def test_export_shp_con_reproyeccion(tmp_path):
    out = tmp_path / "capa4326.shp"
    (ok, ruta), _ = _ejecutar_export([CUAD], out, "shp",
                                     src_epsg=32718, dst_epsg=4326)
    assert ok
    gdf = gpd.read_file(ruta)
    assert gdf.crs.to_epsg() == 4326
    assert -75 < gdf.geometry.iloc[0].centroid.x < -73


def test_export_dxf(tmp_path):
    out = tmp_path / "plano.dxf"
    (ok, ruta), logs = _ejecutar_export([CUAD, TRI], out, "dxf",
                                        src_epsg=32718,
                                        names=["Manzana A", "Lote 2"])
    assert ok is True, logs
    import ezdxf
    doc = ezdxf.readfile(ruta)
    polys = list(doc.modelspace().query("LWPOLYLINE"))
    assert len(polys) == 2


def test_export_kml(tmp_path):
    out = tmp_path / "capa.kml"
    (ok, ruta), logs = _ejecutar_export([CUAD], out, "kml", src_epsg=32718)
    assert ok is True, logs
    contenido = open(ruta, encoding="utf-8").read()
    assert "<kml" in contenido


def test_export_sin_rings():
    w = WorkerExportLayers([], "/tmp/x.shp", "shp")
    fins = []
    w.finished_sig.connect(lambda ok, r: fins.append(ok))
    w.run()
    assert fins == [False]


def test_export_formato_no_soportado(tmp_path):
    (ok, _), logs = _ejecutar_export([CUAD], tmp_path / "x.abc", "abc")
    assert ok is False
    assert any("no soportado" in m.lower() for _, m in logs)


def test_export_png(tmp_path):
    out = tmp_path / "mapa.png"
    w = WorkerExportLayers([CUAD, TRI], str(out), "shp", src_epsg=32718,
                           names=["A", "B"])
    fins = []
    w.finished_sig.connect(lambda ok, r: fins.append((ok, r)))
    w._export_png()
    assert fins and fins[-1][0] is True
    assert out.with_suffix(".png").exists() or out.exists()


# utilidades
def test_sanitize_dxf_layer_name():
    w = WorkerExportLayers([CUAD], "/tmp/x.dxf", "dxf")
    assert w._sanitize_dxf_layer_name("Manzana A / Lote <1>", 0)
    limpio = w._sanitize_dxf_layer_name("a" * 300, 1)
    assert len(limpio) <= 256
    assert w._sanitize_dxf_layer_name("", 2)


def test_limpiar_anillo_dxf_filtra_invalidos():
    r = [(0, 0), (0, 0), (float("nan"), 1), ("x", 2), (10, 0), (10, 10)]
    limpio = WorkerExportLayers._limpiar_anillo_dxf(r)
    assert limpio[0] == limpio[-1]          # anillo cerrado
    assert (0, 0) in limpio and (10, 10) in limpio
    assert all(isinstance(v, float) for p in limpio for v in p)


def test_limpiar_anillo_dxf_insuficiente():
    assert WorkerExportLayers._limpiar_anillo_dxf([(0, 0), (1, 1)]) \
        == [(0.0, 0.0), (1.0, 1.0)]


def test_bbox_de_payload(tmp_path):
    ruta = _capa_shp(tmp_path)
    (ok, payload), _ = _ejecutar_import(str(ruta))
    minx, miny, maxx, maxy = payload["bbox"]
    assert minx < maxx and miny < maxy
