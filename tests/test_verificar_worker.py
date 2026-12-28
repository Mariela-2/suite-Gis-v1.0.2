# -*- coding: utf-8 -*-
"""Tests del worker de verificación de Excel (workers/verificar.py).

Se invoca _do() de forma síncrona sobre archivos Excel reales creados en
tmp_path, cubriendo el flujo completo: cálculo de geometría, resumen,
marcado de celdas y generación de la hoja Coord.
"""
from __future__ import annotations

import openpyxl
import pytest

from workers.verificar import (WorkerVerificar, _celda_con_dato,
                               _es_encabezado, _es_numerico)


def _excel_basico(path, con_error=False, con_texto=False):
    """Cuadrado 10x10 (refs correctas) + triángulo 3-4-5 (ref según caso)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws["A1"] = "VERTICE"; ws["C1"] = "DIST"; ws["E1"] = "ESTE"; ws["F1"] = "NORTE"
    r = 2
    for d, x, y in [(10, 0, 0), (10, 10, 0), (10, 10, 10), (10, 0, 10)]:
        ws.cell(r, 3).value = d; ws.cell(r, 5).value = x
        ws.cell(r, 6).value = y; r += 1
    r += 1
    ref3 = 99 if con_error else 5
    for d, x, y in [(3, 0, 0), (4, 3, 0), (ref3, 0, 4)]:
        ws.cell(r, 3).value = d; ws.cell(r, 5).value = x
        ws.cell(r, 6).value = y; r += 1
    if con_texto:
        r += 1
        ws.cell(r, 5).value = "abc"; ws.cell(r, 6).value = 7
    wb.save(path); wb.close()


def _correr(path, **kw):
    params = dict(col_ref="C", tolerancia=0.05, decimales=4)
    params.update(kw)
    w = WorkerVerificar(str(path), params.pop("col_ref"),
                        params.pop("tolerancia"), params.pop("decimales"),
                        **params)
    logs, polys, fins, warns = [], [], [], []
    w.log_signal.connect(lambda m, t: logs.append((t, m)))
    w.polygons_ready.connect(lambda p: polys.append(p))
    w.finished_sig.connect(lambda ok, n, l: fins.append((ok, n)))
    w.coord_warnings.connect(lambda c: warns.append(c))
    w._do()
    return w, logs, polys, fins, warns


# helpers
@pytest.mark.parametrize("valor, es_enc", [
    ("Este", True), ("NORTE (Y)", True), ("distancia (m)", True),
    ("Vértice", True), ("MZ:", True), (12.5, False), ("Calle Lima", False),
    (None, False), ("", False),
])
def test_es_encabezado(valor, es_enc):
    assert _es_encabezado(valor) is es_enc


@pytest.mark.parametrize("valor, es_num", [
    (None, True), ("", True), (5, True), ("3,14", True), ("abc", False),
    ("12x", False), (7.5, True),
])
def test_es_numerico(valor, es_num):
    assert _es_numerico(valor) is es_num


def test_celda_con_dato():
    assert _celda_con_dato(1, 2) is True
    assert _celda_con_dato(None, 2) is False
    assert _celda_con_dato("", "") is False
    assert _celda_con_dato("x", 2) is False


@pytest.mark.parametrize("letra, indice", [
    ("A", 1), ("F", 6), ("Z", 26), ("AA", 27), ("", 0), ("4", 0),
])
def test_col_letter_to_index(letra, indice):
    assert WorkerVerificar._col_letter_to_index(letra) == indice


def test_rb_redondeo_bancario(tmp_path):
    w = WorkerVerificar("x.xlsx", "C", 0.05, 4, excel_decimales=2)
    assert w._rb(1.005) in (1.0, 1.01)   # bancario
    assert w._rb("no numero") == "no numero"
    assert w._formato_excel() == "0.00"
    w0 = WorkerVerificar("x.xlsx", "C", 0.05, 4, excel_decimales=0)
    assert w0._formato_excel() == "0"


def test_excel_decimales_invalido_usa_decimales():
    w = WorkerVerificar("x", "C", 0.05, 3, excel_decimales="zz")
    assert w.excel_decimales == 3
    w2 = WorkerVerificar("x", "C", 0.05, 3, excel_decimales=-4)
    assert w2.excel_decimales == 0


# flujo
def test_verificacion_todo_correcto(tmp_path):
    xls = tmp_path / "ok.xlsx"
    _excel_basico(xls)
    w, logs, polys, fins, warns = _correr(xls)
    assert fins == [(True, 2)]
    assert len(polys[0]) == 2                     # 2 polígonos emitidos
    assert warns and warns[0] == []               # sin coordenadas inválidas

    wb = openpyxl.load_workbook(xls)
    assert "Resumen" in wb.sheetnames and "Coord" in wb.sheetnames
    ws_r = wb["Resumen"]
    assert ws_r["G2"].value == "OK"               # estado del cuadrado
    assert ws_r["C2"].value == pytest.approx(100)  # área 10x10
    assert ws_r["E3"].value == pytest.approx(12)   # perímetro 3-4-5
    # hoja Coord con marcadores PL/C
    valores = [c[0].value for c in wb["Coord"].iter_rows(max_col=1)]
    assert valores.count("PL") == 2 and valores.count("C") == 2
    wb.close()


def test_verificacion_con_discrepancia(tmp_path):
    xls = tmp_path / "err.xlsx"
    _excel_basico(xls, con_error=True)
    w, logs, polys, fins, warns = _correr(xls)
    assert fins[0][0] is False                    # hay discrepancias
    wb = openpyxl.load_workbook(xls)
    assert wb["Resumen"]["G3"].value == "Corregir"
    wb.close()
    assert any("discrepancias" in m.lower() for _, m in logs)


def test_verificacion_marca_coordenadas_no_numericas(tmp_path):
    xls = tmp_path / "texto.xlsx"
    _excel_basico(xls, con_texto=True)
    w, logs, polys, fins, warns = _correr(xls)
    assert warns[0], "debió reportar la celda con texto"
    celda = warns[0][0]
    assert celda["col"] == "E" and celda["value"] == "abc"


def test_verificacion_solo_coordenadas(tmp_path):
    xls = tmp_path / "solo.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    ws["E1"] = "ESTE"; ws["F1"] = "NORTE"
    r = 2
    for x, y in [(0, 0), (10, 0), (10, 10), (0, 10)]:
        ws.cell(r, 5).value = x; ws.cell(r, 6).value = y; r += 1
    wb.save(xls); wb.close()
    w, logs, polys, fins, warns = _correr(xls, solo_coordenadas=True)
    assert fins == [(True, 1)]
    wb = openpyxl.load_workbook(xls)
    ws_r = wb["Resumen"]
    # el modo solo-coordenadas no tiene columnas de referencia/estado
    assert ws_r["D1"].value == "Perímetro Calculado"
    assert ws_r["E1"].value is None
    wb.close()


def test_verificacion_columna_ref_sin_datos(tmp_path):
    xls = tmp_path / "sinref.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    ws["E1"] = "ESTE"; ws["F1"] = "NORTE"
    r = 2
    for x, y in [(0, 0), (10, 0), (10, 10)]:
        ws.cell(r, 5).value = x; ws.cell(r, 6).value = y; r += 1
    wb.save(xls); wb.close()
    w, logs, polys, fins, warns = _correr(xls)   # col C vacía
    assert fins == [(False, 0)]
    assert any("no contiene distancias" in m for _, m in logs)


def test_verificacion_conjunto_insuficiente(tmp_path):
    xls = tmp_path / "dos.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    ws.cell(2, 3).value = 1; ws.cell(2, 5).value = 0; ws.cell(2, 6).value = 0
    ws.cell(3, 3).value = 1; ws.cell(3, 5).value = 5; ws.cell(3, 6).value = 0
    wb.save(xls); wb.close()
    w, logs, polys, fins, warns = _correr(xls)
    assert fins[0] == (True, 0)
    assert any("mínimo 3" in m for _, m in logs)


def test_verificacion_archivo_inexistente():
    w = WorkerVerificar("/no/existe.xlsx", "C", 0.05, 4)
    with pytest.raises(FileNotFoundError):
        w._do()


def test_verificacion_sin_coordenadas(tmp_path):
    xls = tmp_path / "vacio.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    ws["A1"] = "hola"; ws["A2"] = "sin datos"
    wb.save(xls); wb.close()
    w = WorkerVerificar(str(xls), "C", 0.05, 4)
    with pytest.raises(ValueError, match="coordenadas numéricas"):
        w._do()


def test_run_captura_errores(tmp_path):
    w = WorkerVerificar("/no/existe.xlsx", "C", 0.05, 4)
    logs, fins = [], []
    w.log_signal.connect(lambda m, t: logs.append((t, m)))
    w.finished_sig.connect(lambda ok, n, l: fins.append(ok))
    w.run()  # run() envuelve _do() y no debe propagar
    assert fins == [False]
    assert any("ERROR CRÍTICO" in m for _, m in logs)


def test_columnas_configurables(tmp_path):
    """Coordenadas en columnas B y C, referencia en H."""
    xls = tmp_path / "cols.xlsx"
    wb = openpyxl.Workbook(); ws = wb.active
    r = 2
    for d, x, y in [(10, 0, 0), (10, 10, 0), (10, 10, 10), (10, 0, 10)]:
        ws.cell(r, 8).value = d
        ws.cell(r, 2).value = x
        ws.cell(r, 3).value = y
        r += 1
    wb.save(xls); wb.close()
    w, logs, polys, fins, warns = _correr(xls, col_ref="H",
                                          col_este="B", col_norte="C")
    assert fins == [(True, 1)]


def test_guardar_con_sufijo(tmp_path, monkeypatch):
    xls = tmp_path / "b.xlsx"
    _excel_basico(xls)
    w = WorkerVerificar(str(xls), "C", 0.05, 4)
    wb = openpyxl.load_workbook(xls)
    intentos = {"n": 0}
    real_save = wb.save

    def fallo_primero(nombre):
        if intentos["n"] == 0 and str(nombre) == str(xls):
            intentos["n"] += 1
            raise PermissionError("bloqueado")
        real_save(nombre)

    monkeypatch.setattr(wb, "save", fallo_primero)
    logs = []
    w.log_signal.connect(lambda m, t: logs.append(m))
    w._guardar_con_sufijo(wb, str(xls), "_resultado")
    wb.close()
    assert (tmp_path / "b_resultado.xlsx").exists()
    assert any("No se pudo guardar" in m for m in logs)
