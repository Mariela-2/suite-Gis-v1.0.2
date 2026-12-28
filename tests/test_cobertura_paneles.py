# -*- coding: utf-8 -*-
"""Tests de cobertura de los paneles y ventanas más grandes de la suite.

Instancian los widgets reales con la QApplication compartida en modo
offscreen, ejecutan validaciones sobre geometría con errores conocidos y
recorren las rutas de exportación de reportes (Excel, HTML, TXT) usando
monkeypatch para los diálogos nativos, de modo que ninguna prueba abra
ventanas ni requiera interacción.
"""
from __future__ import annotations

import os

import openpyxl
import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from core import gis_validation as gv

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]
# cuadrado con vértice duplicado y orientación horaria (para correcciones)
SUCIO = [(0, 0), (0, 10), (0, 10), (10, 10), (10, 0), (0, 0)]
# dos polígonos que se superponen (para la tabla de solapes)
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


# Ventana de verificación: reportes Excel / HTML / TXT
@pytest.fixture()
def ventana_verificacion(qapp):
    from dialogs.verificacion_window import VentanaVerificacion
    w = VentanaVerificacion(
        polygons=[SUCIO, CUAD, TRI],
        names=["sucio", "cuadrado", "triangulo"],
        meta={"archivo": "demo.xlsx", "crs": "EPSG:32718", "tol": 0.001},
    )
    w.resize(1180, 720)
    w.show()
    qapp.processEvents()
    yield w
    w.close()


def test_verificacion_reporte_excel(ventana_verificacion, tmp_path):
    w = ventana_verificacion
    destino = str(tmp_path / "reporte.xlsx")
    w._write_excel_report(destino)
    assert os.path.exists(destino)
    wb = openpyxl.load_workbook(destino)
    assert len(wb.sheetnames) >= 1
    wb.close()


def test_verificacion_reporte_html(ventana_verificacion, tmp_path):
    w = ventana_verificacion
    destino = str(tmp_path / "reporte.html")
    w._write_html_report(destino)
    contenido = open(destino, encoding="utf-8").read()
    assert "Informe de verificación geométrica" in contenido
    assert "Resumen por polígono" in contenido


def test_verificacion_reporte_txt(ventana_verificacion, tmp_path):
    w = ventana_verificacion
    destino = str(tmp_path / "reporte.txt")
    w._write_txt_report(destino)
    assert os.path.getsize(destino) > 100


def test_verificacion_export_dialogs(ventana_verificacion, tmp_path,
                                     monkeypatch, qapp):
    w = ventana_verificacion
    html_path = str(tmp_path / "exp.html")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (html_path, "")))
    w._export_report()
    assert os.path.exists(html_path)

    xlsx_path = str(tmp_path / "exp.xlsx")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (xlsx_path, "")))
    w._export_excel_report()
    assert os.path.exists(xlsx_path)


def test_verificacion_seleccion_y_estados(ventana_verificacion, qapp):
    w = ventana_verificacion
    for fila in range(min(3, len(w._polygons))):
        w._on_select(fila)
        qapp.processEvents()
    assert w.get_results()
    assert len(w.get_final_rings()) == len(w._polygons)
    # el veredicto textual varía con los contadores
    assert "warn" in w._html_veredicto(0, 1, 0)
    assert "err" in w._html_veredicto(0, 0, 2)
    assert "ok" in w._html_veredicto(3, 0, 0)


# Panel de revisión: validación, popup del mapa, limpieza y transformación
@pytest.fixture()
def panel_revision(qapp):
    from panels.revision_panel import PanelRevision
    p = PanelRevision()
    p.resize(1200, 800)
    p.show()
    qapp.processEvents()
    p.set_polygons([SUCIO, SOLAPE_A, SOLAPE_B],
                   ["sucio", "a", "b"])
    qapp.processEvents()
    yield p
    p.close()


def test_revision_validacion_llena_tabla(panel_revision, qapp):
    p = panel_revision
    p._run_validation()
    qapp.processEvents()
    assert p.val_table.rowCount() >= 3
    assert p._validation
    # marcadores de error construidos a partir de los duplicados
    markers = p._build_error_markers()
    assert isinstance(markers, list)
    p._update_status_banner()


def test_revision_detalle_de_fila(panel_revision, monkeypatch, qapp):
    p = panel_revision
    p._run_validation()
    qapp.processEvents()
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    item = p.val_table.item(0, 0)
    if item is not None:
        p._on_row_detail(item)


def test_revision_popup_mapa_y_toggles(panel_revision, monkeypatch, qapp):
    p = panel_revision
    p._run_validation()
    qapp.processEvents()
    p._open_map_popup()
    qapp.processEvents()
    popup = p._map_popup
    assert popup is not None
    # alternar todas las casillas del popup repinta el mapa
    for chk in (popup.chk_labels, popup.chk_verts, popup.chk_errs):
        chk.setChecked(not chk.isChecked())
        qapp.processEvents()
    popup._use_corrected = not popup._use_corrected
    popup._render()
    qapp.processEvents()
    popup.close()
    # segundo llamado con popup existente lo trae al frente
    p._open_map_popup()
    qapp.processEvents()
    p._cerrar_mapa_emergente()


def test_revision_limpiar_confirmado(panel_revision, monkeypatch, qapp):
    from dialogs.styled_messagebox import StyledMessageBox
    p = panel_revision
    p._run_validation()
    monkeypatch.setattr(StyledMessageBox, "confirm_destructive",
                        staticmethod(lambda *a, **k: True))
    p._limpiar()
    qapp.processEvents()
    assert p._polygons == []
    assert p.val_table.rowCount() == 0


def test_revision_limpiar_cancelado(panel_revision, monkeypatch):
    from dialogs.styled_messagebox import StyledMessageBox
    p = panel_revision
    monkeypatch.setattr(StyledMessageBox, "confirm_destructive",
                        staticmethod(lambda *a, **k: False))
    p._limpiar()
    assert p._polygons  # nada se descartó


def test_revision_transformacion_y_guardado(panel_revision, monkeypatch,
                                            tmp_path, qapp):
    from dialogs.styled_messagebox import StyledMessageBox
    p = panel_revision
    # reproyección real UTM 18S → 19S con pyproj
    nuevos = p._transformar_anillos("EPSG:32718", "EPSG:32719")
    assert len(nuevos) == len(p._polygons)
    # confirmación de rangos: coordenadas pequeñas disparan el aviso UTM
    monkeypatch.setattr(StyledMessageBox, "question",
                        staticmethod(lambda *a, **k: True))
    assert p._confirmar_rangos_crs("UTM zona 18S") is True
    monkeypatch.setattr(StyledMessageBox, "question",
                        staticmethod(lambda *a, **k: False))
    assert p._confirmar_rangos_crs("UTM zona 18S") is False
    # guardado en disco sin aplicar (GeoJSON en carpeta temporal)
    destino = str(tmp_path / "transformado.geojson")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (destino, "")))
    monkeypatch.setattr(StyledMessageBox, "success",
                        staticmethod(lambda *a, **k: None))
    p._save_transformed_only(nuevos, "UTM 18S", "UTM 19S",
                             "EPSG:32719", "geojson")
    assert os.path.exists(destino)
    geoms, attrs = p._geometrias_para_guardar(nuevos)
    assert len(geoms) == len(attrs) == len(nuevos)


# Panel GIS Tools (Visualización): validación, reportes y exportación
@pytest.fixture()
def gis_tools(qapp):
    from widgets.gis_tools_panel import GisToolsPanel
    g = GisToolsPanel()
    g.resize(1100, 750)
    g.show()
    qapp.processEvents()
    g.set_polygons([SUCIO, SOLAPE_A, SOLAPE_B], ["sucio", "a", "b"])
    g.run_validation()
    qapp.processEvents()
    yield g
    g.close()


def test_gis_tools_tabla_y_metricas(gis_tools):
    g = gis_tools
    assert g.val_table.rowCount() >= 3
    g._refresh_metrics()
    assert g.metrics_table.rowCount() == 3


def test_gis_tools_reporte_html_y_txt(gis_tools, monkeypatch, tmp_path):
    g = gis_tools
    html_path = str(tmp_path / "rep.html")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (html_path, "")))
    g._on_export_report()
    assert os.path.exists(html_path)

    txt_path = str(tmp_path / "rep.txt")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (txt_path, "")))
    g._on_export_report()
    assert "REPORTE DE VALIDACIÓN" in open(txt_path, encoding="utf-8").read()


def test_gis_tools_metricas_csv(gis_tools, monkeypatch, tmp_path):
    g = gis_tools
    csv_path = str(tmp_path / "met.csv")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (csv_path, "")))
    g._export_metrics_csv()
    assert "area_m2" in open(csv_path, encoding="utf-8").read()


def test_gis_tools_exportaciones_sincronas(gis_tools, monkeypatch, tmp_path,
                                           qapp):
    """Exporta GeoJSON, CSV y KML ejecutando el worker en el hilo actual."""
    from widgets import gis_tools_panel as mod
    g = gis_tools
    monkeypatch.setattr(mod.WorkerExportLayers, "start",
                        lambda self: self.run())
    for fmt, ext in (("geojson", ".geojson"), ("csv", ".csv"),
                     ("kml", ".kml")):
        destino = str(tmp_path / f"exp{ext}")
        monkeypatch.setattr(QFileDialog, "getSaveFileName",
                            staticmethod(lambda *a, **k: (destino, "")))
        g._export(fmt)
        qapp.processEvents()
        assert os.path.exists(destino), fmt


def test_gis_tools_vista_de_error(gis_tools, monkeypatch, qapp):
    g = gis_tools
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    # vértice concreto (duplicado del polígono 1) y anillo completo
    g._open_error_view(1, 1, "Duplicados", "vértice duplicado")
    g._open_error_view(2, None, "Superposición", "solape con otro polígono")
    qapp.processEvents()


def test_gis_tools_import_wkt(gis_tools, monkeypatch, qapp):
    from widgets import gis_tools_panel as mod
    g = gis_tools
    monkeypatch.setattr(mod.WorkerImportLayer, "start",
                        lambda self: self.run())
    g._launch_import("", wkt_text="POLYGON((0 0, 4 0, 4 4, 0 4, 0 0))")
    qapp.processEvents()


# Panel GIS Tools de la pestaña Polígonos: reporte enriquecido
@pytest.fixture()
def gis_tools_poly(qapp):
    from widgets.gis_tools_panel_poligonos import GisToolsPanelPoligonos
    g = GisToolsPanelPoligonos()
    g.resize(1000, 700)
    g.show()
    qapp.processEvents()
    g.set_polygons([SUCIO, SOLAPE_A, SOLAPE_B], ["sucio", "a", "b"])
    g.run_validation()
    qapp.processEvents()
    yield g
    g.close()


def test_poligonos_reporte_enriquecido(gis_tools_poly, tmp_path):
    g = gis_tools_poly
    destino = str(tmp_path / "rico.html")
    g._write_rich_html_report(destino)
    contenido = open(destino, encoding="utf-8").read()
    assert "Reporte de control de calidad GIS" in contenido
    assert "Métricas geométricas detalladas" in contenido
    # con SOLAPE_A/B debe aparecer la tabla de superposiciones
    assert "superposiciones" in contenido.lower()
    # y con SUCIO el detalle de duplicados
    assert "duplicados" in contenido.lower()


def test_poligonos_export_report_dialogo(gis_tools_poly, monkeypatch,
                                         tmp_path):
    g = gis_tools_poly
    destino = str(tmp_path / "rico2.html")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (destino, "")))
    g._on_export_report()
    assert os.path.exists(destino)


def test_poligonos_vista_error_y_fix(gis_tools_poly, monkeypatch, qapp):
    g = gis_tools_poly
    monkeypatch.setattr(QDialog, "exec", lambda self: 1)
    g._open_error_view(1, 1, "Duplicados", "vértice duplicado")
    g._on_fix_all()
    qapp.processEvents()


# LogWidget: exportación TXT desde la hoja Coord y respaldo del log
def _excel_con_hoja_coord(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws_c = wb.create_sheet("Coord")
    filas = [("PL", None), (100.0, 200.0), (110.0, 200.0),
             (110.0, 210.0), ("C", None),
             ("PL", None), (300.5, 400.5), (310.5, 400.5),
             (305.0, 410.0), ("C", None)]
    for r, (a, b) in enumerate(filas, start=1):
        ws_c.cell(r, 1).value = a
        ws_c.cell(r, 2).value = b
    wb.save(path)
    wb.close()


def test_log_widget_export_txt_completo(qapp, tmp_path, monkeypatch):
    from widgets.log_widget import LogWidget
    excel = str(tmp_path / "verificado.xlsx")
    _excel_con_hoja_coord(excel)

    lw = LogWidget()
    lw.txt_export_provider = lambda: {
        "verified": True, "excel_path": excel,
        "default_folder": str(tmp_path), "default_basename": "PLANO01",
    }
    destino = str(tmp_path / "PLANO01.txt")
    from dialogs.export_coord_txt_dialog import ExportCoordTxtDialog
    monkeypatch.setattr(ExportCoordTxtDialog, "ask",
                        staticmethod(lambda *a, **k: destino))
    from dialogs.styled_messagebox import StyledMessageBox
    monkeypatch.setattr(StyledMessageBox, "success",
                        staticmethod(lambda *a, **k: None))
    lw._export_txt()
    contenido = open(destino, encoding="utf-8").read()
    assert contenido.count("PL") == 2
    assert contenido.count("C") >= 2
    assert "100.0000,200.0000" in contenido


def test_log_widget_export_sin_verificar(qapp, tmp_path, monkeypatch):
    from widgets.log_widget import LogWidget
    from dialogs.styled_messagebox import StyledMessageBox
    avisos = []
    monkeypatch.setattr(StyledMessageBox, "warning",
                        staticmethod(lambda *a, **k: avisos.append(a)))
    lw = LogWidget()
    lw.txt_export_provider = lambda: {"verified": False, "excel_path": ""}
    lw._export_txt()
    assert avisos  # se advirtió que el Excel no estaba verificado


def test_log_widget_export_legacy_y_api(qapp, tmp_path, monkeypatch):
    from widgets.log_widget import LogWidget
    lw = LogWidget()
    lw.txt_export_provider = None
    destino = str(tmp_path / "log.txt")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (destino, "")))
    lw.ok("todo bien")
    lw.err("algo falló")
    lw.info("dato")
    lw.warn("cuidado")
    lw.title("SECCIÓN")
    lw.file_log(destino)
    lw._export_txt()          # sin proveedor → respaldo del log
    assert os.path.exists(destino)


def test_log_widget_hoja_coord_faltante(qapp, tmp_path, monkeypatch):
    from widgets.log_widget import LogWidget
    from dialogs.styled_messagebox import StyledMessageBox
    avisos = []
    monkeypatch.setattr(StyledMessageBox, "warning",
                        staticmethod(lambda *a, **k: avisos.append(a)))
    excel = str(tmp_path / "sin_coord.xlsx")
    wb = openpyxl.Workbook(); wb.save(excel); wb.close()
    lw = LogWidget()
    lw.txt_export_provider = lambda: {"verified": True, "excel_path": excel}
    lw._export_txt()
    assert avisos


# PreviewPanel: repintado, zoom, pantalla completa y exportación de imagen
@pytest.fixture()
def preview(qapp):
    from widgets.preview_panel import PreviewPanel
    pv = PreviewPanel()
    pv.resize(900, 650)
    pv.show()
    qapp.processEvents()
    pv.load_polygons([CUAD, TRI])
    qapp.processEvents()
    yield pv
    pv.close()


def test_preview_refresh_y_overlays(preview, qapp):
    pv = preview
    pv._show_cotas = True
    pv._show_areas = True
    pv._show_perims = True
    pv._refresh()
    qapp.processEvents()
    # conservar la vista con zoom activo repinta sin perder límites
    ax = pv._current_ax()
    ax.set_xlim(2, 8); ax.set_ylim(2, 8)
    pv._zoom_active = True
    pv._refresh(keep_view=True)
    qapp.processEvents()
    assert pv._home_xlim is not None


def test_preview_marcadores_y_modo_revision(preview, qapp):
    pv = preview
    pv.set_error_markers([{"x": 0.0, "y": 0.0, "vertex": 1,
                           "excel_row": 2, "poly": 1}])
    qapp.processEvents()
    pv.set_review_mode(True)
    qapp.processEvents()
    pv.set_review_mode(False)
    pv.clear_error_markers()
    qapp.processEvents()


def test_preview_actualizar_conservando_zoom(preview, qapp):
    pv = preview
    pv.update_annotations_keep_zoom([CUAD])
    qapp.processEvents()
    assert len(pv._polygons_data) == 1


def test_preview_imagen_base64_y_guardado(preview, tmp_path, monkeypatch):
    pv = preview
    b64 = pv.get_image_base64()
    assert len(b64) > 1000
    destino = str(tmp_path / "mapa.png")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (destino, "")))
    pv._save_image()
    assert os.path.exists(destino)


def test_preview_pantalla_completa(preview, qapp):
    from PySide6.QtWidgets import QPushButton
    pv = preview
    # el botón lo inyecta normalmente la ventana contenedora
    pv.btn_full = QPushButton("⛶ Pantalla completa")
    pv._toggle_fullscreen()
    qapp.processEvents()
    assert pv._is_full is True
    pv._toggle_fullscreen()
    qapp.processEvents()
    assert pv._is_full is False
    # restaurar la vista con y sin zoom guardado
    pv._restaurar_vista(False, None, None)
    pv._restaurar_vista(True, (0, 10), (0, 10))
    qapp.processEvents()


def test_preview_geoportal_delegado(preview, monkeypatch):
    pv = preview
    llamadas = []

    class _Falso:
        def _open_geoportal(self):
            llamadas.append(True)

    monkeypatch.setattr(pv, "window", lambda: _Falso())
    pv._launch_geoportal()
    assert llamadas == [True]
    # el intérprete elegido en desarrollo es el propio Python
    import sys
    assert pv._python_para_geoportal() == sys.executable


def test_preview_grilla_manual_y_paletas(preview, qapp):
    pv = preview
    pv._grid_auto = False
    pv._grid_interval = 2.0
    pv._refresh()
    # intervalo demasiado fino: se aplica el tope de seguridad
    pv._grid_interval = 0.0001
    pv._refresh()
    qapp.processEvents()
    # cambio de paleta de colores
    pv._cmap_idx = 2
    pv._refresh()
    qapp.processEvents()


# Ventana de verificación con geometría totalmente válida (rama "todo OK")
def test_verificacion_todo_valido(qapp, tmp_path):
    from dialogs.verificacion_window import VentanaVerificacion
    w = VentanaVerificacion(polygons=[CUAD], names=["ok"])
    w.show()
    qapp.processEvents()
    destino = str(tmp_path / "ok.html")
    w._write_html_report(destino)
    contenido = open(destino, encoding="utf-8").read()
    assert "sin observaciones" in contenido.lower()
    w.close()


# Panel de revisión: exportación e importación con diálogos simulados
def test_revision_exportacion_completa(panel_revision, monkeypatch, tmp_path,
                                       qapp):
    from panels import revision_panel as mod
    from dialogs.styled_messagebox import StyledMessageBox
    p = panel_revision
    p._run_validation()
    qapp.processEvents()
    # el diálogo devuelve opciones ya elegidas y el worker corre en el hilo
    opts = {"format": "geojson", "extension": ".geojson",
            "folder": str(tmp_path), "stem": "export",
            "which": "both", "dpi": 150, "include_attrs": True}
    monkeypatch.setattr(mod.ExportDialog, "exec",
                        lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(mod.ExportDialog, "result_options",
                        lambda self: dict(opts))
    monkeypatch.setattr(StyledMessageBox, "question",
                        staticmethod(lambda *a, **k: True))
    monkeypatch.setattr(mod.WorkerExportLayers, "start",
                        lambda self: self.run())
    p._open_export_dialog("geojson")
    qapp.processEvents()
    generados = [f for f in os.listdir(tmp_path) if f.endswith(".geojson")]
    assert len(generados) >= 2   # original y corregido


def test_revision_importacion_completa(panel_revision, monkeypatch, tmp_path,
                                       qapp):
    from panels import revision_panel as mod
    from workers.gis_io import WorkerExportLayers
    p = panel_revision
    # capa real en disco para reimportar
    capa = str(tmp_path / "capa.geojson")
    WorkerExportLayers([CUAD, TRI], capa, "geojson",
                       src_epsg=32718, dst_epsg=32718,
                       names=["c", "t"]).run()
    monkeypatch.setattr(mod.ImportDialog, "exec",
                        lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(mod.ImportDialog, "result_options",
                        lambda self: {"format": "geojson", "path": capa})
    monkeypatch.setattr(mod.WorkerImportLayer, "start",
                        lambda self: self.run())
    p._open_import_dialog("geojson")
    qapp.processEvents()
    assert len(p._polygons) == 2


def test_revision_fix_all_y_metricas(panel_revision, qapp):
    p = panel_revision
    p._on_fix_all()
    qapp.processEvents()
    assert p._corrections_applied is True
    p._update_status_banner()
    # métricas visibles
    if hasattr(p, "_grp_metrics"):
        p._grp_metrics.setVisible(True)
        p._refresh_metrics()
        qapp.processEvents()
        assert p.metrics_table.rowCount() >= 1
