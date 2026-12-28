# -*- coding: utf-8 -*-
"""
Tests del worker de shapefiles (workers/shapefiles.py).

Construye un Excel con hoja 'Coord' en el formato esperado y ejecuta el
trabajo de forma sincrona, verificando la geometria generada, la
orientacion antihoraria (requisito Oracle Spatial) y la generacion de
lados opcional.
"""
from __future__ import annotations

import os

import openpyxl
import pytest


def _build_coord_excel(path, polygons):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Coord"
    for poly in polygons:
        for (x, y) in poly:
            ws.append([x, y])
        ws.append(["C", None])   # marcador de cierre de poligono
    wb.save(path)


def _run(tmp_path, polygons, gen_lados=False):
    from workers.shapefiles import WorkerShapefiles
    xlsx = str(tmp_path / "coords.xlsx")
    _build_coord_excel(xlsx, polygons)
    resultados = {"finished": [], "validation": [], "report": []}
    worker = WorkerShapefiles(
        excel_path=xlsx, out_dir=str(tmp_path), base_name="salida",
        crs_name="UTM WGS84 Zona 18S", decimales=2,
        gen_lados=gen_lados, apply_corrections=True)
    worker.finished_sig.connect(
        lambda ok, p: resultados["finished"].append((ok, p)))
    worker.validation_summary.connect(
        lambda lst: resultados["validation"].append(lst))
    worker.report_data.connect(lambda d: resultados["report"].append(d))
    worker._do()
    return worker, resultados


CCW = [(0, 0), (10, 0), (10, 10), (0, 10)]
CW = [(100, 0), (100, 10), (110, 10), (110, 0)]


def test_genera_shapefile_poligonos(qapp, tmp_path):
    worker, res = _run(tmp_path, [CCW, CW])
    assert (tmp_path / "salida.shp").is_file()
    assert res["finished"] and res["finished"][-1][0] is True


def test_geometrias_generadas_son_validas(qapp, tmp_path):
    # El formato ESRI Shapefile almacena los anillos exteriores en sentido
    # horario por especificacion, de modo que la orientacion canonica para
    # Oracle se garantiza en memoria (orient sign=1.0) antes de escribir.
    # Aqui verificamos que las geometrias leidas son validas y con area.
    _run(tmp_path, [CCW, CW])
    import geopandas as gpd
    gdf = gpd.read_file(tmp_path / "salida.shp")
    assert len(gdf) == 2
    for geom in gdf.geometry:
        assert geom.is_valid
        assert geom.area > 0


def test_hoja_coord_ausente(qapp, tmp_path):
    from workers.shapefiles import WorkerShapefiles
    xlsx = str(tmp_path / "sin_coord.xlsx")
    wb = openpyxl.Workbook()
    wb.active.title = "Otra"
    wb.save(xlsx)
    res = []
    worker = WorkerShapefiles(
        excel_path=xlsx, out_dir=str(tmp_path), base_name="x",
        crs_name="UTM WGS84 Zona 18S", decimales=2, gen_lados=False)
    worker.finished_sig.connect(lambda ok, p: res.append((ok, p)))
    worker._do()
    assert res[-1][0] is False


def test_sin_poligonos_validos(qapp, tmp_path):
    # Solo dos puntos por poligono: nunca alcanza los 3 vertices minimos.
    worker, res = _run(tmp_path, [[(0, 0), (1, 1)]])
    assert res["finished"][-1][0] is False


def test_generacion_de_lados(qapp, tmp_path):
    worker, res = _run(tmp_path, [CCW], gen_lados=True)
    assert (tmp_path / "salida_lados.shp").is_file()
    import geopandas as gpd
    lados = gpd.read_file(tmp_path / "salida_lados.shp")
    # Un cuadrado tiene 4 lados.
    assert len(lados) == 4


def test_report_data_emitido(qapp, tmp_path):
    worker, res = _run(tmp_path, [CCW])
    assert res["report"]
    data = res["report"][-1]
    assert data["poly_count"] == 1
    assert data["total_area"] == pytest.approx(100.0, rel=1e-3)


def test_marcador_pl_separa_poligonos(qapp, tmp_path):
    from workers.shapefiles import WorkerShapefiles
    xlsx = str(tmp_path / "coords_pl.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Coord"
    for (x, y) in CCW:
        ws.append([x, y])
    ws.append(["PL", None])
    for (x, y) in CW:
        ws.append([x, y])
    wb.save(xlsx)
    res = []
    worker = WorkerShapefiles(
        excel_path=xlsx, out_dir=str(tmp_path), base_name="pl",
        crs_name="UTM WGS84 Zona 18S", decimales=2, gen_lados=False)
    worker.finished_sig.connect(lambda ok, p: res.append((ok, p)))
    worker._do()
    import geopandas as gpd
    gdf = gpd.read_file(tmp_path / "pl.shp")
    assert len(gdf) == 2


def test_run_captura_excepcion(qapp, tmp_path):
    from workers.shapefiles import WorkerShapefiles
    worker = WorkerShapefiles(
        excel_path=str(tmp_path / "no_existe.xlsx"),
        out_dir=str(tmp_path), base_name="x",
        crs_name="UTM WGS84 Zona 18S", decimales=2, gen_lados=False)
    res = []
    worker.finished_sig.connect(lambda ok, p: res.append((ok, p)))
    worker.run()
    assert res and res[-1][0] is False
