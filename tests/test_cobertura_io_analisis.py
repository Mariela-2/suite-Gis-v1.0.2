# -*- coding: utf-8 -*-
"""Cobertura de exportadores de gis_io, análisis espacial del panel GIS
y acciones de la ventana principal.

Los workers de exportación se ejecutan de forma síncrona llamando a run()
directamente sobre carpetas temporales; el análisis espacial se ejecuta
sobre geometría con solapes reales para recorrer intersección, unión,
diferencia, buffer, centroides y cajas.
"""
from __future__ import annotations

import os

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]
SOLAPE_A = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
SOLAPE_B = [(5, 5), (15, 5), (15, 15), (5, 15), (5, 5)]


@pytest.fixture(autouse=True)
def _sin_dialogos(monkeypatch):
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        staticmethod(lambda *a, **k: ""))
    for m in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, m,
                            staticmethod(lambda *a, **k:
                                         QMessageBox.StandardButton.Ok))
    from dialogs.styled_messagebox import StyledMessageBox
    monkeypatch.setattr(StyledMessageBox, "exec", lambda self: 1)


# WorkerExportLayers síncrono: cada formato genera un archivo real
@pytest.mark.parametrize("fmt,ext", [
    ("shp", ".shp"),
    ("gpkg", ".gpkg"),
    ("geojson", ".geojson"),
    ("dxf", ".dxf"),
    ("csv", ".csv"),
    ("kml", ".kml"),
])
def test_worker_export_formatos(qapp, tmp_path, fmt, ext):
    from workers.gis_io import WorkerExportLayers
    destino = str(tmp_path / f"salida{ext}")
    resultados = []
    w = WorkerExportLayers(
        [CUAD, TRI], destino, fmt,
        src_epsg=32718, dst_epsg=32718,
        names=["cuadrado", "triangulo"],
        include_attrs=True, dpi=120)
    w.finished_sig.connect(lambda ok, path: resultados.append((ok, path)))
    w.run()
    assert resultados and resultados[0][0] is True, fmt
    assert os.path.exists(destino)


def test_worker_export_dxf_reproyectado(qapp, tmp_path):
    """DXF con reproyección real 32718 → 32719 y anillos sucios."""
    from workers.gis_io import WorkerExportLayers
    destino = str(tmp_path / "repro.dxf")
    sucio = [(500000, 8500000), (500000, 8500000), (500100, 8500000),
             (500100, 8500100), (500000, 8500100), (500000, 8500000)]
    ok = []
    w = WorkerExportLayers([sucio], destino, "dxf",
                           src_epsg=32718, dst_epsg=32719,
                           names=["Mz A / Lote 1"])
    w.finished_sig.connect(lambda o, p: ok.append(o))
    w.run()
    assert ok == [True]
    assert os.path.getsize(destino) > 500


def test_worker_export_png(qapp, tmp_path):
    from workers.gis_io import WorkerExportLayers
    destino = str(tmp_path / "mapa.png")
    ok = []
    w = WorkerExportLayers([CUAD, TRI], destino, "png",
                           src_epsg=32718, dst_epsg=32718,
                           names=["a", "b"], dpi=90)
    w.finished_sig.connect(lambda o, p: ok.append(o))
    # el renderizador PNG se invoca directamente (formato de imagen)
    w._export_png()
    assert ok == [True]
    assert os.path.getsize(destino) > 1000


def test_worker_export_geojson_sin_epsg(qapp, tmp_path):
    """GeoJSON sin CRS de origen recorre la rama por defecto."""
    from workers.gis_io import WorkerExportLayers
    destino = str(tmp_path / "plain.geojson")
    ok = []
    w = WorkerExportLayers([CUAD], destino, "geojson",
                           src_epsg=None, dst_epsg=None, names=["a"])
    w.finished_sig.connect(lambda o, p: ok.append(o))
    w.run()
    assert ok == [True]


def test_worker_import_geojson_y_csv(qapp, tmp_path):
    """La capa exportada a GeoJSON y CSV se puede reimportar."""
    from workers.gis_io import WorkerExportLayers, WorkerImportLayer
    geo = str(tmp_path / "capa.geojson")
    WorkerExportLayers([CUAD, TRI], geo, "geojson",
                       src_epsg=32718, dst_epsg=32718,
                       names=["a", "b"]).run()
    payloads = []
    wi = WorkerImportLayer(geo)
    wi.finished_sig.connect(lambda ok, pl: payloads.append((ok, pl)))
    wi.run()
    assert payloads and payloads[0][0] is True
    assert len(payloads[0][1]["rings"]) == 2

    # CSV con columnas x,y (el formato de puntos que acepta el importador)
    csvp = str(tmp_path / "puntos.csv")
    with open(csvp, "w", encoding="utf-8") as f:
        f.write("x,y\n0,0\n10,0\n10,10\n0,10\n")
    payloads.clear()
    wc = WorkerImportLayer(csvp)
    wc.finished_sig.connect(lambda ok, pl: payloads.append((ok, pl)))
    wc.run()
    assert payloads


def test_worker_import_wkt_directo(qapp):
    from workers.gis_io import WorkerImportLayer
    payloads = []
    w = WorkerImportLayer("", wkt_text=(
        "POLYGON((0 0, 4 0, 4 4, 0 4, 0 0))\n"
        "POLYGON((5 0, 9 0, 9 4, 5 4, 5 0))"))
    w.finished_sig.connect(lambda ok, pl: payloads.append((ok, pl)))
    w.run()
    assert payloads and payloads[0][0] is True
    assert len(payloads[0][1]["rings"]) == 2


def test_sanitizar_nombres_de_capa_dxf():
    from workers.gis_io import WorkerExportLayers
    fn = WorkerExportLayers._sanitize_dxf_layer_name
    assert fn("Mz A / Lote 1", 0)
    assert fn("", 3)          # nombre vacío usa el índice
    assert fn("a" * 300, 1)   # nombres largos se recortan


# Análisis espacial del panel GIS (intersección, buffer, centroides…)
@pytest.fixture()
def gis_analisis(qapp):
    from widgets.gis_tools_panel import GisToolsPanel
    g = GisToolsPanel()
    g.resize(1100, 750)
    g.show()
    qapp.processEvents()
    g.set_polygons([SOLAPE_A, SOLAPE_B, TRI], ["a", "b", "t"])
    g.run_validation()
    qapp.processEvents()
    yield g
    g.close()


def test_analisis_operaciones_espaciales(gis_analisis, qapp):
    g = gis_analisis
    g._refresh_combos()
    g.cb_poly_a.setCurrentIndex(0)
    g.cb_poly_b.setCurrentIndex(1)
    for op in ("intersection", "union", "difference"):
        g._spatial_op(op)
        qapp.processEvents()
    g._clear_analysis_overlays()


def test_analisis_buffer_centroides_cajas(gis_analisis, qapp):
    g = gis_analisis
    g._refresh_combos()
    g.cb_buffer_poly.setCurrentIndex(0)   # «Todos»
    g._make_buffer()
    qapp.processEvents()
    g._show_centroids()
    qapp.processEvents()
    g._show_bboxes()
    qapp.processEvents()
    g._clear_analysis_overlays()
    qapp.processEvents()


def test_analisis_fix_all_y_goto(gis_analisis, monkeypatch, qapp):
    g = gis_analisis
    g._on_fix_all()
    qapp.processEvents()
    g.val_table.selectRow(0)
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    g._on_goto_row()
    g._on_view_error()
    qapp.processEvents()


# Ventana principal: acciones de menú y diálogos auxiliares
def test_main_window_dialogos(qapp, monkeypatch):
    from main_window import MainWindow
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    w = MainWindow()
    w.show()
    qapp.processEvents()
    for nombre in ("_abrir_ocr_ia", "_show_ayuda", "_show_acerca",
                   "_abrir_configuracion", "_open_config"):
        fn = getattr(w, nombre, None)
        if callable(fn):
            fn()
            qapp.processEvents()
    if hasattr(w, "update_theme"):
        w.update_theme()
    qapp.processEvents()
    w.close()
