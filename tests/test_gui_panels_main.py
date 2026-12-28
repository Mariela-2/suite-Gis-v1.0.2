# -*- coding: utf-8 -*-
"""Tests de los paneles principales, la ventana principal y el generador
de informes HTML. Todo en modo offscreen, sin diálogos modales reales."""
from __future__ import annotations

import os

import openpyxl
import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]


@pytest.fixture(autouse=True)
def _sin_dialogos(monkeypatch):
    """Evita cualquier diálogo modal nativo durante los tests de GUI."""
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getExistingDirectory",
                        staticmethod(lambda *a, **k: ""))
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, "critical",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    try:
        from dialogs.styled_messagebox import StyledMessageBox
        monkeypatch.setattr(StyledMessageBox, "exec", lambda self: 1)
    except Exception:
        pass


# paneles
def test_panel_circulo(qapp):
    from panels.circulo_panel import PanelCirculo
    p = PanelCirculo()
    p.resize(900, 600)
    p.show(); qapp.processEvents()
    p.update_theme()
    p.close(); p.deleteLater()


def test_panel_poligonos(qapp, tmp_path):
    from panels.poligonos_panel import PanelPoligonos
    p = PanelPoligonos()
    p.resize(1100, 700)
    p.show(); qapp.processEvents()
    p.set_excel_decimals(2)
    p.revalidate_if_loaded()
    p.highlight_excel_row(3)
    p.toggle_gis_panel()
    p.update_theme()
    p.close(); p.deleteLater()


def test_panel_lotizacion(qapp):
    from panels.lotizacion_panel import PanelLotizacion
    p = PanelLotizacion()
    p.resize(1100, 700)
    p.show(); qapp.processEvents()
    p.close(); p.deleteLater()


def test_panel_revision(qapp):
    from panels.revision_panel import PanelRevision
    p = PanelRevision()
    p.resize(1100, 700)
    p.show(); qapp.processEvents()
    p.set_polygons([CUAD, TRI], names=["P1", "P2"])
    qapp.processEvents()
    p.update_theme()
    p.close(); p.deleteLater()


def test_panel_revision_transform_dialog(qapp):
    from panels.revision_panel import _TransformDialog
    d = _TransformDialog(None, crs_items=[("WGS84 18S", "EPSG:32718"),
                                          ("PSAD56 18S", "EPSG:24878")])
    d.show(); qapp.processEvents()
    d.close(); d.deleteLater()


# MainWindow
def test_main_window_arranca_y_cambia_tema(qapp):
    from main_window import MainWindow
    w = MainWindow()
    w.show(); qapp.processEvents()
    assert w.windowTitle()
    w._toggle_theme()
    qapp.processEvents()
    w._toggle_theme()
    w.close(); w.deleteLater()


def test_main_importa_sin_arrancar(qapp):
    # El punto de entrada vive bajo `if __name__ == "__main__"`: importar el
    # módulo cubre la configuración de matplotlib/imports sin abrir la app.
    import main as main_mod
    assert main_mod._HAS_MPL in (True, False)


# report generator
def _datos_reporte(tmp_path):
    return {
        "excel_path": str(tmp_path / "origen.xlsx"),
        "out_dir": str(tmp_path),
        "base_name": "lotes",
        "matriz_name": "matriz",
        "has_matriz": True,
        "crs": "WGS84 18S",
        "decimales": 4,
        "area_decimals": 5,
        "gen_lados": True,
        "poly_count": 3,
        "errors": [],
        "warnings": ["Polígono 2: geometría inválida"],
        "polygons": [
            {"id": 1, "letter": "A", "tipo": "MATRIZ", "area": 900.0,
             "area_ha": 0.09, "perim": 120.0, "n_verts": 4, "valid": True},
            {"id": 2, "letter": "B", "tipo": "LOTE", "area": 81.0,
             "area_ha": 0.0081, "perim": 36.0, "n_verts": 4, "valid": True,
             "manzana": "A", "lote": "1"},
            {"id": 3, "letter": "C", "tipo": "LOTE", "area": 81.0,
             "area_ha": 0.0081, "perim": 36.0, "n_verts": 4, "valid": False,
             "manzana": "B", "lote": "2A"},
        ],
        "lote_attrs": [
            {"lote": "1", "manzana": "A", "destino": "VIVIENDA"},
            {"lote": "2A", "manzana": "B", "destino": ""},
        ],
        "timestamp": "2026-07-10 10:00:00",
        "total_area": 1062.0,
        "total_perim": 192.0,
    }


def test_report_generator_html(tmp_path):
    from reports.report_generator import ReportGenerator
    html = ReportGenerator.generate(_datos_reporte(tmp_path))
    assert "<html" in html.lower()
    assert "lotes" in html
    assert "MZ" in html or "Manzana" in html


def test_report_generator_guarda_archivo(qapp, tmp_path, monkeypatch):
    from reports.report_generator import ReportGenerator
    import reports.report_generator as rg
    destino = tmp_path / "informe.html"
    monkeypatch.setattr(rg.QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(destino), "")))
    monkeypatch.setattr(rg.subprocess, "Popen",
                        lambda *a, **k: None)
    monkeypatch.setattr(rg.os, "startfile", lambda p: None, raising=False)
    html = ReportGenerator.generate(_datos_reporte(tmp_path))
    ruta = ReportGenerator.save_and_open(html)
    assert ruta == str(destino) and destino.exists()
    assert "matriz" in destino.read_text(encoding="utf-8").lower()


def test_report_generator_sin_matriz(tmp_path):
    from reports.report_generator import ReportGenerator
    datos = _datos_reporte(tmp_path)
    datos["has_matriz"] = False
    datos["polygons"] = datos["polygons"][1:]
    html = ReportGenerator.generate(datos)
    assert "<html" in html.lower()
