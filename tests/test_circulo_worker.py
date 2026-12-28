# -*- coding: utf-8 -*-
"""
Tests del worker de circulo (workers/circulo.py) y del placeholder del
geoportal. El worker se ejecuta de forma sincrona (sin arrancar el hilo)
llamando directamente a su metodo interno de trabajo.
"""
from __future__ import annotations

import math
import os

import pytest


def _run_worker(qapp, tmp_path, east=500000.0, north=8500000.0, radio=5.0):
    from workers.circulo import WorkerCirculo
    mensajes = []
    finales = []
    worker = WorkerCirculo(
        east=east, north=north, crs_name="UTM WGS84 Zona 18S",
        out_dir=str(tmp_path), base_name="circulo_test", radio=radio)
    worker.log_signal.connect(lambda m, n: mensajes.append((m, n)))
    worker.finished_sig.connect(lambda ok, path: finales.append((ok, path)))
    worker._do()
    return worker, mensajes, finales


def test_worker_circulo_crs_por_defecto(qapp, tmp_path):
    from workers.circulo import WorkerCirculo
    w = WorkerCirculo(0, 0, "CRS_INEXISTENTE", str(tmp_path), "x")
    assert w.crs_epsg == "EPSG:32718"


def test_worker_circulo_genera_shapefile(qapp, tmp_path):
    worker, mensajes, finales = _run_worker(qapp, tmp_path, radio=5.0)
    shp = tmp_path / "circulo_test.shp"
    assert shp.is_file()
    assert finales and finales[-1][0] is True


def test_worker_circulo_area_aproximada(qapp, tmp_path):
    radio = 10.0
    worker, mensajes, finales = _run_worker(qapp, tmp_path, radio=radio)
    import geopandas as gpd
    gdf = gpd.read_file(tmp_path / "circulo_test.shp")
    area_real = gdf.geometry.iloc[0].area
    area_teorica = math.pi * radio ** 2
    # Con 1500 vertices el error relativo es minimo.
    assert area_real == pytest.approx(area_teorica, rel=1e-3)


def test_worker_circulo_atributos(qapp, tmp_path):
    worker, mensajes, finales = _run_worker(qapp, tmp_path, radio=3.0)
    import geopandas as gpd
    gdf = gpd.read_file(tmp_path / "circulo_test.shp")
    fila = gdf.iloc[0]
    assert fila["RADIO_M"] == pytest.approx(3.0)
    assert fila["DIAM_M"] == pytest.approx(6.0)


def test_worker_circulo_run_captura_errores(qapp, tmp_path):
    from workers.circulo import WorkerCirculo
    # out_dir invalido provoca error dentro de run(), que debe capturarse
    # y emitir finished_sig(False, "").
    w = WorkerCirculo(0, 0, "UTM WGS84 Zona 18S",
                      "/ruta/que/no/existe/xyz", "x", radio=1.0)
    finales = []
    w.finished_sig.connect(lambda ok, p: finales.append((ok, p)))
    w.run()
    assert finales and finales[-1][0] is False


def test_geoportal_template_placeholder():
    from viewer.geoportal_template import build_geoportal_html
    html = build_geoportal_html()
    assert "<html>" in html.lower()
    # Acepta argumentos opcionales sin fallar.
    assert build_geoportal_html(geojson_data={"type": "FeatureCollection"})
