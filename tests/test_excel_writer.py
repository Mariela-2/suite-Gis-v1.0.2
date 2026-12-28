# -*- coding: utf-8 -*-
"""Tests de la escritura puntual de Manzana/Lote/Destino (workers/excel_writer.py)."""
from __future__ import annotations

import openpyxl
import pytest

from workers import excel_writer as ew


def _crear_excel(tmp_path, sheet="Lotes"):
    path = str(tmp_path / "lote.xlsx")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    wb.save(path)
    return path


def test_faltan_datos_de_ubicacion(tmp_path):
    path = _crear_excel(tmp_path)
    res = ew.escribir_celdas_lote(path, "", 0)
    assert res["ok"] is False
    assert res["error"]


def test_hoja_inexistente(tmp_path):
    path = _crear_excel(tmp_path, sheet="Lotes")
    res = ew.escribir_celdas_lote(path, "NoExiste", 2, manzana="A")
    assert res["ok"] is False
    assert "no existe" in res["error"].lower()


def test_escribe_manzana_lote_destino(tmp_path):
    path = _crear_excel(tmp_path)
    res = ew.escribir_celdas_lote(
        path, "Lotes", 5, manzana="M1", lote="1A", destino="Vivienda")
    assert res["ok"] is True
    assert res["escritos"] == 3

    wb = openpyxl.load_workbook(path)
    ws = wb["Lotes"]
    assert ws["B5"].value == "M1"
    assert ws["D5"].value == "1A"
    assert ws["F5"].value == "Vivienda"


def test_no_sobrescribe_si_flag_false(tmp_path):
    path = _crear_excel(tmp_path)
    wb = openpyxl.load_workbook(path)
    ws = wb["Lotes"]
    ws["B3"].value = "ORIGINAL"
    wb.save(path)

    res = ew.escribir_celdas_lote(
        path, "Lotes", 3, manzana="NUEVO", sobrescribir=False)
    assert res["escritos"] == 0
    wb = openpyxl.load_workbook(path)
    assert wb["Lotes"]["B3"].value == "ORIGINAL"


def test_sobrescribe_si_flag_true(tmp_path):
    path = _crear_excel(tmp_path)
    wb = openpyxl.load_workbook(path)
    wb["Lotes"]["B3"].value = "ORIGINAL"
    wb.save(path)

    res = ew.escribir_celdas_lote(
        path, "Lotes", 3, manzana="NUEVO", sobrescribir=True)
    assert res["escritos"] == 1
    wb = openpyxl.load_workbook(path)
    assert wb["Lotes"]["B3"].value == "NUEVO"


def test_mismo_valor_no_cuenta_como_escrito(tmp_path):
    path = _crear_excel(tmp_path)
    wb = openpyxl.load_workbook(path)
    wb["Lotes"]["B3"].value = "M1"
    wb.save(path)

    res = ew.escribir_celdas_lote(path, "Lotes", 3, manzana="M1")
    assert res["ok"] is True
    assert res["escritos"] == 0


def test_fila_invalida(tmp_path):
    path = _crear_excel(tmp_path)
    res = ew.escribir_celdas_lote(path, "Lotes", "no-numero", manzana="A")
    assert res["ok"] is False
    assert "fila" in res["error"].lower()


def test_archivo_bloqueado_devuelve_false_para_archivo_normal(tmp_path):
    path = _crear_excel(tmp_path)
    assert ew._archivo_bloqueado(path) is False


def test_archivo_bloqueado_ruta_inexistente(tmp_path):
    # Una ruta en un directorio inexistente no es "bloqueada": el open falla
    # por otra razon y la funcion lo trata como no bloqueado.
    assert ew._archivo_bloqueado(str(tmp_path / "no" / "existe.xlsx")) is False


def test_error_al_cargar_workbook_invalido(tmp_path):
    # Un archivo que no es un xlsx valido provoca un error controlado.
    path = str(tmp_path / "roto.xlsx")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("esto no es un xlsx")
    res = ew.escribir_celdas_lote(path, "Lotes", 2, manzana="A")
    assert res["ok"] is False
    assert res["error"]


def test_solo_destino(tmp_path):
    path = _crear_excel(tmp_path)
    res = ew.escribir_celdas_lote(path, "Lotes", 4, destino="Comercio")
    assert res["escritos"] == 1
    wb = openpyxl.load_workbook(path)
    assert wb["Lotes"]["F4"].value == "Comercio"


def test_lote_numerico(tmp_path):
    path = _crear_excel(tmp_path)
    res = ew.escribir_celdas_lote(path, "Lotes", 6, lote=7)
    assert res["escritos"] == 1
    wb = openpyxl.load_workbook(path)
    assert wb["Lotes"]["D6"].value == 7
