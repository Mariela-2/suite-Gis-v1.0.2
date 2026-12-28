# -*- coding: utf-8 -*-
"""Tests adicionales de flujos internos de los paneles grandes
(revisión, polígonos, lotización) y de la ventana de verificación."""
from __future__ import annotations

import openpyxl
import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from core import gis_validation as gv

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]
# cuadrado con vértice duplicado y orientación horaria (para correcciones)
SUCIO = [(0, 0), (0, 10), (0, 10), (10, 10), (10, 0), (0, 0)]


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


def _excel_verificacion(path):
    wb = openpyxl.Workbook(); ws = wb.active
    ws["C1"] = "DIST"; ws["E1"] = "ESTE"; ws["F1"] = "NORTE"
    r = 2
    for d, x, y in [(10, 0, 0), (10, 10, 0), (10, 10, 10), (10, 0, 10)]:
        ws.cell(r, 3).value = d; ws.cell(r, 5).value = x
        ws.cell(r, 6).value = y; r += 1
    wb.save(path); wb.close()


# revisión
def test_panel_revision_carga_capa_importada(qapp, tmp_path):
    from panels.revision_panel import PanelRevision
    p = PanelRevision()
    p.resize(1200, 800); p.show(); qapp.processEvents()

    # inyectar una capa como si viniera del import (payload del worker)
    payload = {"name": "capa.shp", "rings": [CUAD, TRI], "kind": "polygon",
               "crs": "EPSG:32718", "n_features": 2,
               "bbox": (0, 0, 30, 10)}
    for nombre in ("_on_import_finished", "_on_layer_imported",
                   "_add_layer_from_payload"):
        fn = getattr(p, nombre, None)
        if fn:
            try:
                fn(True, payload)
            except TypeError:
                fn(payload)
            break
    qapp.processEvents()
    p.set_polygons([SUCIO, TRI], names=["Sucio", "Tri"])
    qapp.processEvents()
    p.update_theme()
    p.close(); p.deleteLater()


def test_panel_revision_map_popup(qapp):
    from panels.revision_panel import _MapPopupWindow
    finals, res = gv.validate_polygons([SUCIO, TRI])
    v = _MapPopupWindow(None, rings_original=[SUCIO, TRI],
                        rings_corrected=finals, validation_results=res,
                        names=["S", "T"], corrections_applied=True)
    v.show(); qapp.processEvents()
    v.close(); v.deleteLater()


# verificación
def test_ventana_verificacion_con_correcciones(qapp, tmp_path, monkeypatch):
    from dialogs.verificacion_window import VentanaVerificacion
    v = VentanaVerificacion(None, polygons=[SUCIO, TRI],
                            names=["Sucio", "Tri"])
    v.show(); qapp.processEvents()
    res = v.get_results()
    assert len(res) == 2
    assert any(r["duplicates_removed"] for r in res)
    # exportar el detalle a Excel si el slot existe
    destino = tmp_path / "verificacion.xlsx"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(destino), "")))
    for nombre in ("_export_excel", "_exportar_excel", "_on_export_excel"):
        fn = getattr(v, nombre, None)
        if fn:
            fn()
            break
    v.close(); v.deleteLater()


# polígonos
def test_panel_poligonos_flujo_verificar(qapp, tmp_path, monkeypatch):
    from panels.poligonos_panel import PanelPoligonos
    p = PanelPoligonos()
    p.resize(1200, 800); p.show(); qapp.processEvents()

    xls = tmp_path / "datos.xlsx"
    _excel_verificacion(xls)
    # colocar la ruta en el campo de Excel si existe
    for attr in ("excel_le", "le_excel", "excel_path_le"):
        campo = getattr(p, attr, None)
        if campo is not None:
            campo.setText(str(xls))
            break
    qapp.processEvents()
    p.set_excel_decimals(2)
    p.revalidate_if_loaded()
    p.close(); p.deleteLater()


# lotización
def test_panel_lotizacion_campos(qapp, tmp_path):
    from panels.lotizacion_panel import PanelLotizacion
    p = PanelLotizacion()
    p.resize(1200, 800); p.show(); qapp.processEvents()
    # tocar controles habituales sin lanzar workers
    for attr in ("matriz_le", "lotiz_le", "out_le", "excel_le"):
        campo = getattr(p, attr, None)
        if campo is not None and hasattr(campo, "setText"):
            campo.setText("prueba")
    qapp.processEvents()
    p.close(); p.deleteLater()


# gis tools
def test_gis_tools_panel_flujo_completo(qapp, tmp_path, monkeypatch):
    from widgets.gis_tools_panel import GisToolsPanel
    from widgets.preview_panel import PreviewPanel
    prev = PreviewPanel(); prev.resize(500, 400)
    p = GisToolsPanel()
    p.set_preview_panel(prev)
    p.set_panel_enabled(True)
    p.set_polygons([SUCIO, TRI])   # con problemas: ejercita correcciones
    p.run_validation()
    qapp.processEvents()
    p.update_theme()
    p.deleteLater(); prev.deleteLater()


def test_gis_tools_panel_poligonos_flujo(qapp):
    from widgets.gis_tools_panel_poligonos import GisToolsPanelPoligonos
    from widgets.preview_panel import PreviewPanel
    prev = PreviewPanel(); prev.resize(500, 400)
    p = GisToolsPanelPoligonos()
    p.set_preview_panel(prev)
    p.set_panel_enabled(True)
    p.set_polygons([SUCIO, TRI])
    p.run_validation()
    qapp.processEvents()
    p.reset_validation()
    p.deleteLater(); prev.deleteLater()
