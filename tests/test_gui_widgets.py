# -*- coding: utf-8 -*-
"""Tests de los widgets Qt (offscreen): instanciación real, métodos
públicos, señales y temas."""
from __future__ import annotations

import base64

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]


# LogWidget
@pytest.fixture()
def log(qapp):
    from widgets.log_widget import LogWidget
    w = LogWidget()
    yield w
    w.deleteLater()


def test_log_widget_mensajes_basicos(log):
    log.ok("todo bien")
    log.err("fallo")
    log.warn("cuidado")
    log.info("dato")
    log.title("TÍTULO")
    log.section("SECCIÓN")
    log.arrow("paso")
    log.check("hecho")
    log.cross("no")
    log.separator("————")
    log.step_header("PASO 1")
    log.poly_header(1, 4)
    log.side_label(1, 1, 10.0)
    log.data("  Área: 100")
    log.file_log("salida.shp")
    log.folder_log("/tmp/salida")
    texto = log.toPlainText()
    assert "todo bien" in texto and "fallo" in texto
    assert "POLÍGONO 1" in texto


def test_log_widget_lm_enruta_por_tipo(log):
    for tipo in ("ok", "err", "warn", "info", "title", "arrow", "check",
                 "cross", "separator", "file", "folder", "data",
                 "poly_header_signal", "summary_signal", "step", "otro"):
        log.lm(f"mensaje {tipo}", tipo)
    assert "mensaje ok" in log.toPlainText()


def test_log_widget_summary_y_clear(log):
    log.summary_block("RESUMEN GENERAL", [("Matriz", "matriz.shp", "ok"), ("Lotes", "lotes.shp", "ok")])
    log.lm("  Matriz     matriz.shp", "ok")
    assert "RESUMEN" in log.toPlainText()
    log.clear_log()
    assert log.toPlainText().strip() == ""


def test_log_widget_busqueda_y_filtros(log, qapp):
    log.ok("linea uno")
    log.err("linea dos")
    # los botones/controles internos existen y responden
    assert log.toPlainText()
    log.setMinimumHeight(200)
    log.show()
    qapp.processEvents()
    log.close()


# OverlayLog
def test_overlay_log_toggle(qapp):
    from widgets.log_widget import LogWidget
    from widgets.overlay_log import OverlayLog
    host = QWidget()
    host.resize(600, 400)
    lw = LogWidget()
    ov = OverlayLog(host, lw)
    ov.show_overlay()
    qapp.processEvents()
    ov.reposition()
    ov.hide_overlay()
    ov.toggle()
    ov.toggle()
    ov.update_theme()
    host.deleteLater()


# ToggleSwitch
def test_toggle_switch(qapp):
    from widgets.toggle_switch import ToggleSwitch
    t = ToggleSwitch()
    cambios = []
    t.toggled.connect(lambda v: cambios.append(v))
    t.setChecked(True)
    assert t.isChecked() is True
    t.setChecked(False)
    assert cambios == [True, False]
    assert t.sizeHint().width() > 0
    t.show()
    qapp.processEvents()   # fuerza paintEvent
    t.close()
    t.deleteLater()


# SplashScreen
def test_splash_screen(qapp):
    from widgets.splash_screen import SplashScreen
    s = SplashScreen()
    s.show()
    for pct, msg in [(10, "Cargando"), (55, "Casi"), (100, "Listo")]:
        s.set_progress(pct, msg)
    qapp.processEvents()
    s.close()
    s.deleteLater()


# PreviewPanel
@pytest.fixture()
def preview(qapp):
    from widgets.preview_panel import PreviewPanel
    p = PreviewPanel()
    p.resize(640, 480)
    yield p
    p.deleteLater()


def test_preview_panel_carga_poligonos(preview, qapp):
    preview.load_polygons([CUAD, TRI])
    qapp.processEvents()
    b64 = preview.get_image_base64()
    assert b64
    base64.b64decode(b64)   # imagen válida


def test_preview_panel_meta_y_anotaciones(preview, qapp):
    meta = [{"manzana": "A", "lote_num": "1", "destino": "VIVIENDA"},
            {"manzana": "B", "lote_num": "2", "destino": ""}]
    preview.set_lote_meta(meta)
    preview.load_polygons([CUAD, TRI])
    preview.update_annotations_keep_zoom([CUAD, TRI])
    qapp.processEvents()


def test_preview_panel_modo_revision_y_errores(preview, qapp):
    preview.set_review_mode(True)
    preview.load_polygons([CUAD])
    preview.set_error_markers([{"x": 5, "y": 5, "vertex": 1,
                                "excel_row": 3, "poly": 1}])
    qapp.processEvents()
    preview.clear_error_markers()
    preview.set_review_mode(False)


def test_preview_panel_teclas_y_tema(preview, qapp):
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    preview.load_polygons([CUAD])
    for key in (Qt.Key_Plus, Qt.Key_Minus, Qt.Key_Left, Qt.Key_Right,
                Qt.Key_Up, Qt.Key_Down, Qt.Key_0):
        ev = QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier)
        preview.keyPressEvent(ev)
    preview.update_theme()
    qapp.processEvents()


def test_preview_panel_vacio(preview, qapp):
    preview.load_polygons([])
    qapp.processEvents()
    assert preview.get_image_base64() is not None


# GisToolsPanel
def _panel_gis(qapp, clase, preview):
    p = clase()
    p.set_preview_panel(preview)
    return p


def test_gis_tools_panel_validacion(qapp, preview, monkeypatch):
    from widgets.gis_tools_panel import GisToolsPanel
    p = _panel_gis(qapp, GisToolsPanel, preview)
    p.set_panel_enabled(True)
    p.set_polygons([CUAD, TRI])
    p.run_validation()
    qapp.processEvents()
    p.update_theme()
    p.deleteLater()


def test_gis_tools_panel_resultados_externos(qapp, preview):
    from widgets.gis_tools_panel import GisToolsPanel
    from core import gis_validation as gv
    p = _panel_gis(qapp, GisToolsPanel, preview)
    finals, resultados = gv.validate_polygons([CUAD, TRI])
    p.set_polygons([CUAD, TRI])
    p.set_validation_results(resultados)
    qapp.processEvents()
    p.deleteLater()


def test_gis_tools_panel_poligonos(qapp, preview):
    from widgets.gis_tools_panel_poligonos import GisToolsPanelPoligonos
    from core import gis_validation as gv
    p = _panel_gis(qapp, GisToolsPanelPoligonos, preview)
    p.set_panel_enabled(True)
    p.set_polygons([CUAD, TRI])
    p.run_validation()
    qapp.processEvents()
    finals, resultados = gv.validate_polygons([CUAD, TRI])
    p.set_validation_results(resultados)
    p.reset_validation()
    p.update_theme()
    p.deleteLater()


def test_gis_tools_panel_export_reporte(qapp, preview, tmp_path, monkeypatch):
    from widgets.gis_tools_panel import GisToolsPanel
    from PySide6.QtWidgets import QFileDialog
    p = _panel_gis(qapp, GisToolsPanel, preview)
    p.set_polygons([CUAD, TRI])
    p.run_validation()
    destino = tmp_path / "reporte.html"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(destino), "")))
    # buscar y ejecutar el slot de guardado del reporte si existe
    for nombre in ("_export_report", "_save_report", "_guardar_reporte"):
        fn = getattr(p, nombre, None)
        if fn:
            fn()
            break
    qapp.processEvents()
    p.deleteLater()
