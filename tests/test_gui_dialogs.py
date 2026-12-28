# -*- coding: utf-8 -*-
"""Tests de los diálogos Qt (offscreen): construcción real con datos y
verificación de su API pública, sin exec() modal."""
from __future__ import annotations

import pytest
from PySide6.QtWidgets import QDialog

from core import gis_validation as gv

CUAD = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
TRI = [(20, 0), (30, 0), (25, 8), (20, 0)]


@pytest.fixture()
def resultados_validacion():
    _, res = gv.validate_polygons([CUAD, TRI])
    return res


# simples
def test_dlg_acerca_de(qapp):
    from dialogs.acerca_de_dialog import DlgAcercaDe
    d = DlgAcercaDe()
    assert d.windowTitle()
    d.deleteLater()


def test_dlg_ayuda(qapp):
    from dialogs.ayuda_dialog import DlgAyuda
    d = DlgAyuda(None)
    d.show(); qapp.processEvents()
    d.close(); d.deleteLater()


def test_dlg_ocr_ia(qapp, monkeypatch):
    from dialogs import ocr_ia_dialog as mod
    from PySide6.QtWidgets import QApplication
    d = mod.DlgOcrIA()
    d.show(); qapp.processEvents()
    # copiar el primer prompt al portapapeles (tarjetas internas)
    tarjetas = d.findChildren(mod._PromptCard)
    assert tarjetas
    d.close(); d.deleteLater()


def test_ocr_prompts_estructura(qapp):
    from dialogs import ocr_prompts
    assert ocr_prompts.PROMPT_GENERAL.strip()
    assert ocr_prompts.PROMPT_COORDENADAS.strip()
    assert ocr_prompts.QWEN_URL.startswith("https://")


# config
def test_dlg_config_valores(qapp):
    from dialogs.config_dialog import DlgConfig
    d = DlgConfig(None, 0.05, 4, area_dec=5, dec_excel=2)
    vals = d.current_values()
    assert vals[0] == pytest.approx(0.05)
    assert vals[1] == 4
    d.deleteLater()


# asignar MZ
def test_asignar_mz_lote(qapp):
    from dialogs.asignar_mz_lote_dialog import AsignarMzLoteDialog
    d = AsignarMzLoteDialog(None, manzana="A", lote="1",
                            manzanas_existentes=["A", "B"],
                            titulo_registro="Lote 1")
    assert d.resultado() is None      # aún no se guardó
    d._guardar() if hasattr(d, "_guardar") else None
    d.deleteLater()


# export
def test_export_dialog_opciones(qapp, tmp_path):
    from dialogs.export_dialog import ExportDialog
    d = ExportDialog(None, default_format="shp", default_dir=str(tmp_path),
                     default_stem="capa", has_corrected=True,
                     has_original=True)
    assert d.result_options() is None     # sin aceptar aún
    d.rb_corrected.setChecked(True)
    d._on_ok()                              # simular «Exportar»
    opts = d.result_options()
    assert opts and opts["which"] == "corrected"
    d.deleteLater()


def test_import_dialog_opciones(qapp):
    from dialogs.import_dialog import ImportDialog
    d = ImportDialog(None, default_format="shp", default_dir="/tmp")
    assert d.result_options() is None
    d.deleteLater()


def test_export_coord_txt_dialog(qapp, tmp_path):
    from dialogs.export_coord_txt_dialog import ExportCoordTxtDialog
    d = ExportCoordTxtDialog(None, default_folder=str(tmp_path),
                             default_basename="coordenadas")
    d.show(); qapp.processEvents()
    assert d.accepted_path is None        # propiedad; sin aceptar todavía
    d.close(); d.deleteLater()


# condición
def test_condicion_chooser(qapp):
    from dialogs.condicion_dialog import CondicionChooserDialog
    d = CondicionChooserDialog(None, n_faltantes=2, n_total=5)
    d.show(); qapp.processEvents()
    d.close(); d.deleteLater()


def test_condicion_editor_edicion(qapp):
    from dialogs.condicion_dialog import CondicionEditorDialog
    attrs = [
        {"lote": "1", "manzana": "A", "destino": "VIVIENDA", "area": 81.0,
         "excel_row": 2, "sheet": "Hoja1"},
        {"lote": "2A", "manzana": "B", "destino": "", "area": 81.0,
         "excel_row": 4, "sheet": "Hoja1"},
    ]
    d = CondicionEditorDialog(None, attrs=attrs, modo_revision=True)
    d.show(); qapp.processEvents()
    editados = d.edited_attrs()
    assert len(editados) == 2
    assert editados[0]["manzana"] == "A"
    assert isinstance(d.apply_to_excel(), bool)
    d.close(); d.deleteLater()


# comparación
def test_ventana_comparacion(qapp, resultados_validacion):
    from dialogs.comparacion_window import VentanaComparacion
    finals, res = gv.validate_polygons([CUAD, TRI])
    v = VentanaComparacion(None, rings_original=[CUAD, TRI],
                           rings_corrected=finals,
                           validation_results=res,
                           names=["P1", "P2"])
    v.show(); qapp.processEvents()
    v.close(); v.deleteLater()


# verificación
def test_ventana_verificacion(qapp):
    from dialogs.verificacion_window import VentanaVerificacion
    v = VentanaVerificacion(None, polygons=[CUAD, TRI], names=["P1", "P2"])
    v.show(); qapp.processEvents()
    res = v.get_results()
    assert isinstance(res, list)
    rings = v.get_final_rings()
    assert isinstance(rings, list)
    v.close(); v.deleteLater()


def test_kpi_y_check_cards(qapp):
    from dialogs.verificacion_window import _KpiCard, _CheckCard
    k = _KpiCard("Polígonos", "2", "#3B82F6")
    k.set_value("3")
    chk = {"id": "A", "titulo": "Duplicados", "que": "x", "como": "z",
           "porque": "y"}
    c = _CheckCard(chk)
    c.set_result("ok", "sin duplicados")
    c.set_result("err", "hay duplicados")
    k.deleteLater(); c.deleteLater()


# vista previa
def test_ventana_preview_gis(qapp, resultados_validacion):
    from dialogs.preview_gis_window import VentanaPreviewGIS
    meta = [{"manzana": "A", "lote_num": "1", "destino": "VIVIENDA",
             "excel_row": 2, "sheet": "Hoja1"},
            {"manzana": "B", "lote_num": "2", "destino": "",
             "excel_row": 4, "sheet": "Hoja1"}]
    v = VentanaPreviewGIS(None, polygons_data=[CUAD, TRI],
                          report_data={"base_name": "lotes",
                                       "poly_count": 2},
                          lote_meta=meta)
    v.show(); qapp.processEvents()
    v.set_gis_polygons([CUAD, TRI])
    v.set_gis_validation(resultados_validacion)
    v.update_report_data({"base_name": "lotes", "poly_count": 2})
    v.apply_lote_meta([CUAD, TRI], meta)
    llamadas = []
    v.set_mz_lote_callback(lambda i, m, l: llamadas.append((i, m, l)))
    v.set_report_ready(True)
    v.update_theme()
    v.close(); v.deleteLater()


# styled messagebox
def test_styled_messagebox_metodos(qapp, monkeypatch):
    from dialogs.styled_messagebox import StyledMessageBox
    monkeypatch.setattr(StyledMessageBox, "exec", lambda self: 1)
    assert StyledMessageBox.information(None, "T", "m") == "ok"
    assert StyledMessageBox.success(None, "T", "m") == "ok"
    assert StyledMessageBox.warning(None, "T", "m") == "ok"
    assert StyledMessageBox.critical(None, "T", "m") == "ok"
    assert StyledMessageBox.error(None, "T", "m") == "ok"
    assert StyledMessageBox.question(None, "T", "¿seguro?") in (True, False)
    r2 = StyledMessageBox.confirm_destructive(None, "T", "¿borrar?")
    assert isinstance(r2, (bool, str))


def test_styled_messagebox_botones_y_detalle(qapp):
    from dialogs.styled_messagebox import StyledMessageBox
    d = StyledMessageBox(None, "Título", "Mensaje",
                         box_type=StyledMessageBox.TYPE_WARNING,
                         detail="detalle técnico",
                         buttons=[("Aceptar", "primary"),
                                  ("Cancelar", "secondary")])
    d.show(); qapp.processEvents()
    d.close(); d.deleteLater()
