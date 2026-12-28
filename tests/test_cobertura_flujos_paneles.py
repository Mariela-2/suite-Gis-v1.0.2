# -*- coding: utf-8 -*-
"""Flujos completos de los paneles Polígonos y Lotización.

Ejecutan el ciclo real «Verificar Excel → Generar shapefiles» con los
workers corriendo de forma síncrona (monkeypatch de QThread.start hacia
run) sobre archivos Excel construidos en carpetas temporales, además de
las ventanas auxiliares que abren esos paneles.
"""
from __future__ import annotations

import os

import openpyxl
import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10)]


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
    for m in ("information", "warning", "critical", "success"):
        if hasattr(StyledMessageBox, m):
            monkeypatch.setattr(StyledMessageBox, m,
                                staticmethod(lambda *a, **k: None))


@pytest.fixture(autouse=True)
def _workers_sincronos(monkeypatch):
    """Todos los workers de los paneles corren en el hilo actual."""
    from workers.verificar import WorkerVerificar
    from workers.shapefiles import WorkerShapefiles
    from workers.lotizacion import WorkerLotizacion
    for cls in (WorkerVerificar, WorkerShapefiles, WorkerLotizacion):
        monkeypatch.setattr(cls, "start", lambda self: self.run())


def _excel_poligonos(path):
    """Excel con la estructura DIST/ESTE/NORTE que espera el verificador."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["C1"] = "DIST"; ws["E1"] = "ESTE"; ws["F1"] = "NORTE"
    r = 2
    for poly in ([(100, 100), (110, 100), (110, 110), (100, 110)],
                 [(120, 100), (130, 100), (125, 108)]):
        n = len(poly)
        for i, (x, y) in enumerate(poly):
            nx, ny = poly[(i + 1) % n]
            dist = ((nx - x) ** 2 + (ny - y) ** 2) ** 0.5
            ws.cell(r, 3).value = round(dist, 2)
            ws.cell(r, 5).value = x
            ws.cell(r, 6).value = y
            r += 1
        r += 1  # fila en blanco separa polígonos
    wb.save(path)
    wb.close()


def _excel_lotizacion(path):
    """Excel de lotización con atributos MZ/LOTE/DESTINO + hoja Coord."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hoja1"
    ws["A2"] = "1.- MZ:"; ws["B2"] = "A"; ws["C2"] = "LOTE:"; ws["D2"] = 1
    ws["E2"] = "DESTINO:"; ws["F2"] = "VIVIENDA"
    ws["A4"] = "2.- MZ:"; ws["B4"] = "A"; ws["C4"] = "LOTE:"; ws["D4"] = 2
    ws["E4"] = "DESTINO:"; ws["F4"] = "COMERCIO"
    wc = wb.create_sheet("Coord")
    r = 1

    def poly(pts):
        nonlocal r
        wc.cell(r, 1).value = "PL"; r += 1
        for x, y in pts:
            wc.cell(r, 1).value = x; wc.cell(r, 2).value = y; r += 1
        wc.cell(r, 1).value = "C"; r += 1

    poly([(1, 1), (10, 1), (10, 10), (1, 10)])
    poly([(11, 1), (20, 1), (20, 10), (11, 10)])
    wb.save(path)
    wb.close()


# Panel Polígonos: ciclo verificar → generar
@pytest.fixture()
def panel_poligonos(qapp, tmp_path):
    from panels.poligonos_panel import PanelPoligonos
    p = PanelPoligonos()
    p.resize(1300, 850)
    p.show()
    qapp.processEvents()
    excel = str(tmp_path / "plano.xlsx")
    _excel_poligonos(excel)
    p.excel_le.setText(excel)
    p.folder_le.setText(str(tmp_path))
    yield p
    p.close()


def test_poligonos_verificar_y_generar(panel_poligonos, qapp, tmp_path):
    p = panel_poligonos
    p._verificar()
    qapp.processEvents()
    assert p._ver_ok is True
    assert p.btn_generar.isEnabled()
    p._generar()
    qapp.processEvents()
    generados = [f for _, _, fs in os.walk(tmp_path) for f in fs
                 if f.endswith((".shp", ".gpkg", ".geojson"))]
    assert generados


def test_poligonos_validar_columnas(panel_poligonos):
    p = panel_poligonos
    assert p._validar_columnas() is True
    p.col_este_le.setText("5")          # inválida: no es letra
    assert p._validar_columnas() is False
    p.col_este_le.setText("E")
    assert p._valid_col_letter("AA") is True
    assert p._valid_col_letter("9") is False


def test_poligonos_limpiar_y_decimales(panel_poligonos, qapp):
    p = panel_poligonos
    p._verificar()
    qapp.processEvents()
    p.set_excel_decimals(4)
    qapp.processEvents()
    p._limpiar()
    qapp.processEvents()
    assert p.excel_le.text() == ""
    assert p._ver_ok is False


def test_poligonos_coord_warnings_y_logs(panel_poligonos, qapp):
    p = panel_poligonos
    p._on_coord_warnings([{"row": 3, "col": "E", "value": "abc"}])
    p._on_coord_warnings([])
    for tag in ("info", "ok", "warn", "err", "arrow", "file"):
        p._dispatch_log(f"mensaje {tag}", tag)
    qapp.processEvents()


def test_poligonos_ventanas_auxiliares(panel_poligonos, qapp, monkeypatch,
                                       tmp_path):
    p = panel_poligonos
    p._verificar()
    qapp.processEvents()
    # ventana de verificación geométrica sobre los polígonos cargados
    p._abrir_ventana_verificacion()
    qapp.processEvents()
    # informe HTML del proceso
    destino = str(tmp_path / "informe.html")
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (destino, "")))
    p._generar_informe()
    qapp.processEvents()
    info = p._provide_txt_export_info()
    assert info.get("verified") in (True, False)


def test_poligonos_toggle_gis_y_tema(panel_poligonos, qapp):
    p = panel_poligonos
    p.toggle_gis_panel(True)
    p.toggle_gis_panel(False)
    p.toggle_gis_panel()          # alterna
    p.update_theme()
    p.highlight_excel_row(3)
    qapp.processEvents()


# Panel Lotización: ciclo completo con MZ/LOTE/DESTINO
@pytest.fixture()
def panel_lotizacion(qapp, tmp_path, monkeypatch):
    from panels.lotizacion_panel import PanelLotizacion
    p = PanelLotizacion()
    p.resize(1300, 850)
    p.show()
    qapp.processEvents()
    excel = str(tmp_path / "lotes.xlsx")
    _excel_lotizacion(excel)
    p.excel_le.setText(excel)
    p.folder_le.setText(str(tmp_path))
    yield p
    p.close()


def test_lotizacion_verificar_y_generar(panel_lotizacion, qapp, tmp_path):
    p = panel_lotizacion
    p._verificar()
    qapp.processEvents()
    assert p._ver_ok is True
    p._generar()
    qapp.processEvents()
    generados = [f for f in os.listdir(tmp_path)
                 if f.endswith((".shp", ".gpkg", ".geojson"))]
    assert generados
    # metadatos de manzana para colorear la vista previa
    meta = p._build_lote_meta()
    assert isinstance(meta, list)


def test_lotizacion_handlers_de_error(panel_lotizacion, qapp):
    p = panel_lotizacion
    p._on_matriz_missing("No se encontró la matriz")
    p._on_excel_locked("C:/ruta/lotes.xlsx")
    p._on_attribute_errors([
        {"fila": 2, "campo": "MZ", "detalle": "faltante"},
        {"fila": 4, "campo": "LOTE", "detalle": "duplicado"},
    ])
    p._on_incomplete_data([{"excel_row": 2, "campo": "DESTINO"}], ["F2"])
    qapp.processEvents()


def test_lotizacion_condicion_faltante(panel_lotizacion, qapp, monkeypatch):
    from dialogs import condicion_dialog as cd
    p = panel_lotizacion
    # el cuadro de 3 opciones responde «cancelar» y el flujo termina limpio
    monkeypatch.setattr(cd.CondicionChooserDialog, "exec", lambda self: 0)
    monkeypatch.setattr(cd.CondicionChooserDialog, "result_role", "cancelar",
                        raising=False)
    p._on_condicion_missing(
        [{"manzana": "A", "lote": "1", "destino": "", "excel_row": 2},
         {"manzana": "A", "lote": "2", "destino": "VIVIENDA",
          "excel_row": 4}], 1)
    qapp.processEvents()


def test_lotizacion_limpiar(panel_lotizacion, qapp):
    p = panel_lotizacion
    p._limpiar()
    qapp.processEvents()
    assert p.excel_le.text() == ""


# CondicionDialog: búsqueda y edición de destinos
def test_condicion_dialog_busqueda_y_edicion(qapp, monkeypatch):
    from dialogs.condicion_dialog import CondicionEditorDialog
    attrs = [
        {"manzana": "A", "lote": "1", "destino": "VIVIENDA", "excel_row": 2},
        {"manzana": "A", "lote": "2", "destino": "", "excel_row": 4},
        {"manzana": "B", "lote": "1", "destino": "COMERCIO", "excel_row": 6},
        {"manzana": "B", "lote": "2", "destino": "", "excel_row": 8},
    ]
    dlg = CondicionEditorDialog(attrs=attrs)
    dlg.show()
    qapp.processEvents()
    # búsquedas: por manzana, por lote y sin resultados
    for termino in ("A", "lote 1", "B-2", "zzz", ""):
        dlg.search_le.setText(termino)
        qapp.processEvents()
    dlg.search_le.setText("B")
    dlg._goto_first_match()
    qapp.processEvents()
    dlg.close()


# MainWindow: navegación entre pestañas y tema
def test_main_window_navegacion(qapp):
    from main_window import MainWindow
    w = MainWindow()
    w.show()
    qapp.processEvents()
    tabs = getattr(w, "tabs", None)
    if tabs is not None:
        for i in range(tabs.count()):
            tabs.setCurrentIndex(i)
            qapp.processEvents()
    w.close()
