# -*- coding: utf-8 -*-
"""Tests del worker de lotización (workers/lotizacion.py).

_do() se ejecuta de forma síncrona; los diálogos bloqueantes se sustituyen
por respuestas predefinidas (_ask_continue_incomplete / _ask_condicion).
"""
from __future__ import annotations

import os

import openpyxl
import pytest
import geopandas as gpd

from workers.lotizacion import (WorkerLotizacion, _normalize_lote,
                                _shp_safe_columns)


def _excel(path, con_matriz=True, destinos=("VIVIENDA", "COMERCIO"),
           manzana2="B", lote2="2a", extra_poligono=False):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hoja1"
    ws["A2"] = "1.- MZ:"; ws["B2"] = "A"; ws["C2"] = "LOTE:"; ws["D2"] = 1
    ws["E2"] = "DESTINO:"; ws["F2"] = destinos[0]
    ws["A4"] = "2.- MZ:"; ws["B4"] = manzana2; ws["C4"] = "LOTE:"
    ws["D4"] = lote2; ws["E4"] = "DESTINO:"; ws["F4"] = destinos[1]
    wc = wb.create_sheet("Coord")
    r = 1

    def poly(pts):
        nonlocal r
        wc.cell(r, 1).value = "PL"; r += 1
        for x, y in pts:
            wc.cell(r, 1).value = x; wc.cell(r, 2).value = y; r += 1
        wc.cell(r, 1).value = "C"; r += 1

    if con_matriz:
        poly([(0, 0), (30, 0), (30, 30), (0, 30)])
    poly([(1, 1), (10, 1), (10, 10), (1, 10)])
    poly([(11, 1), (20, 1), (20, 10), (11, 10)])
    if extra_poligono:
        poly([(21, 1), (28, 1), (28, 10), (21, 10)])
    wb.save(path); wb.close()
    return path


def _worker(xls, out_dir, modo="auto", cont=True, cond_role="omitir",
            edited=None, apply_excel=False, **kw):
    w = WorkerLotizacion(str(xls), str(out_dir), "matriz", "lotes",
                         "WGS84 18S", 4, modo_excel=modo, **kw)
    ctx = {"logs": [], "fins": [], "reports": [], "incomplete": [],
           "cond": [], "matriz_missing": [], "attr_err": []}
    w.log_signal.connect(lambda m, t: ctx["logs"].append((t, m)))
    w.finished_sig.connect(
        lambda ok, p: ctx["fins"].append((ok, os.path.basename(p))))
    w.report_data.connect(lambda d: ctx["reports"].append(d))
    w.incomplete_data.connect(
        lambda e, c: ctx["incomplete"].append((list(e), list(c))))
    w.condicion_missing.connect(
        lambda a, n: ctx["cond"].append((list(a), n)))
    w.matriz_missing.connect(lambda m: ctx["matriz_missing"].append(m))
    w.attribute_errors.connect(lambda e: ctx["attr_err"].append(list(e)))
    w._ask_continue_incomplete = lambda e, c: cont

    def fake_cond(attrs, nf):
        w._condicion_attrs = edited
        w._apply_condicion_to_excel = apply_excel
        return cond_role
    w._ask_condicion = fake_cond
    return w, ctx


# helpers
@pytest.mark.parametrize("crudo, esperado", [
    (None, None), ("", None), (1, "1"), (1.0, "1"), ("2.0", "2"),
    ("1a", "1A"), (" 1 AB ", "1AB"), ("0", "0"), (2.5, "2.5"),
])
def test_normalize_lote(crudo, esperado):
    assert _normalize_lote(crudo) == esperado


def test_shp_safe_columns_recorta_y_evita_colisiones():
    from shapely.geometry import Polygon
    gdf = gpd.GeoDataFrame(
        {"NOMBRE_LARGUISIMO_1": [1], "NOMBRE_LARGUISIMO_2": [2]},
        geometry=[Polygon([(0, 0), (1, 0), (1, 1)])], crs=32718)
    out = _shp_safe_columns(gdf)
    cols = [c for c in out.columns if c != "geometry"]
    assert all(len(c) <= 10 for c in cols)
    assert len(set(c.upper() for c in cols)) == len(cols)


# flujo OK
def test_lotizacion_completa_con_lados(tmp_path):
    xls = _excel(tmp_path / "in.xlsx")
    w, ctx = _worker(xls, tmp_path, gen_lados=True)
    w._do()
    assert ctx["fins"] == [(True, "lotes.shp")]
    for f in ("matriz.shp", "lotes.shp", "matriz_lados.shp",
              "lotes_lados.shp"):
        assert (tmp_path / f).exists(), f

    lotes = gpd.read_file(tmp_path / "lotes.shp")
    assert list(lotes["LOTE"]) == ["1", "2A"]
    assert list(lotes["MANZANA"]) == ["A", "B"]
    assert lotes["OBSERV"].iloc[0] == "MZ A, LOTE 1, VIVIENDA"
    assert lotes["AREA_M2"].iloc[0] == pytest.approx(81, rel=1e-6)

    rep = ctx["reports"][0]
    assert rep["poly_count"] == 3 and rep["has_matriz"] is True
    assert len(rep["polygons"]) == 3
    assert rep["polygons"][1]["tipo"] == "LOTE"
    assert rep["total_area"] > 0


def test_lotizacion_solo_lotes(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", con_matriz=False)
    w, ctx = _worker(xls, tmp_path, modo="solo_lotes")
    w._do()
    assert ctx["fins"] == [(True, "lotes.shp")]
    assert not (tmp_path / "matriz.shp").exists()
    assert len(gpd.read_file(tmp_path / "lotes.shp")) == 2


def test_lotizacion_auto_detecta_ausencia_de_matriz(tmp_path):
    # 2 polígonos y 2 cabeceras → modo auto deduce que NO hay matriz.
    xls = _excel(tmp_path / "in.xlsx", con_matriz=False)
    w, ctx = _worker(xls, tmp_path, modo="auto")
    w._do()
    assert ctx["fins"][0][0] is True
    assert ctx["matriz_missing"], "debió avisar que no hay matriz"
    assert w._has_matriz is False


def test_lotizacion_sin_hoja_coord(tmp_path):
    xls = tmp_path / "sin.xlsx"
    wb = openpyxl.Workbook(); wb.save(xls); wb.close()
    w, ctx = _worker(xls, tmp_path)
    w._do()
    assert ctx["fins"] == [(False, "")]
    assert any("No existe hoja 'Coord'" in m for _, m in ctx["logs"])


def test_lotizacion_coord_vacia(tmp_path):
    xls = tmp_path / "vac.xlsx"
    wb = openpyxl.Workbook(); wb.create_sheet("Coord"); wb.save(xls)
    wb.close()
    w, ctx = _worker(xls, tmp_path)
    w._do()
    assert ctx["fins"] == [(False, "")]


# datos incompletos
def test_manzana_vacia_continuar_resalta_celdas(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", manzana2="")
    w, ctx = _worker(xls, tmp_path, modo="matriz_lotes", cont=True)
    w._do()
    assert ctx["fins"][0][0] is True
    wb = openpyxl.load_workbook(xls)
    # la celda B4 (manzana vacía) quedó resaltada en amarillo
    assert wb["Hoja1"]["B4"].fill.start_color.rgb.endswith("FFFF00")
    wb.close()
    lotes = gpd.read_file(tmp_path / "lotes.shp")
    mz = lotes["MANZANA"].iloc[1]
    # el atributo quedó vacío (el DBF lo devuelve como "", None o NaN)
    assert mz in ("", None) or mz != mz


def test_manzana_vacia_cancelar(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", manzana2="")
    w, ctx = _worker(xls, tmp_path, modo="matriz_lotes", cont=False)
    w._do()
    assert ctx["fins"] == [(False, "")]
    assert not (tmp_path / "lotes.shp").exists()
    assert any("cancelado" in m.lower() for _, m in ctx["logs"])


def test_desalineacion_cabeceras_lotes(tmp_path):
    # 3 lotes pero solo 2 cabeceras → error estructural.
    xls = _excel(tmp_path / "in.xlsx", extra_poligono=True)
    w, ctx = _worker(xls, tmp_path, modo="matriz_lotes")
    w._do()
    assert ctx["fins"] == [(False, "")]
    assert ctx["attr_err"]
    assert "cabecera" in ctx["attr_err"][0][-1]["issue"]


def test_lotes_duplicados(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", manzana2="A", lote2=1)
    w, ctx = _worker(xls, tmp_path, modo="matriz_lotes")
    w._do()
    assert ctx["fins"] == [(False, "")]
    assert any("Duplicado" in e["issue"] for e in ctx["attr_err"][0])


# flujo «Condición»
def test_condicion_omitir(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", destinos=("VIVIENDA", ""))
    w, ctx = _worker(xls, tmp_path, cond_role="omitir")
    w._do()
    assert ctx["fins"][0][0] is True
    lotes = gpd.read_file(tmp_path / "lotes.shp")
    # con «omitir», OBSERV no incluye el destino
    assert lotes["OBSERV"].iloc[0] == "MZ A, LOTE 1"


def test_condicion_cancelar(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", destinos=("VIVIENDA", ""))
    w, ctx = _worker(xls, tmp_path, cond_role="cancel")
    w._do()
    assert ctx["fins"] == [(False, "")]
    assert not (tmp_path / "lotes.shp").exists()


def test_condicion_completar_y_aplicar_a_excel(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", destinos=("VIVIENDA", ""))
    edited = [
        {"lote": "1", "manzana": "A", "destino": "VIVIENDA"},
        {"lote": "2A", "manzana": "B", "destino": "PARQUE",
         "_destino_editado": True},
    ]
    w, ctx = _worker(xls, tmp_path, cond_role="completar", edited=edited,
                     apply_excel=True)
    w._do()
    assert ctx["fins"][0][0] is True
    lotes = gpd.read_file(tmp_path / "lotes.shp")
    assert lotes["OBSERV"].iloc[1] == "MZ B, LOTE 2A, PARQUE"
    wb = openpyxl.load_workbook(xls)
    assert wb["Hoja1"]["F4"].value == "PARQUE"   # aplicado al Excel
    wb.close()


def test_condicion_completar_incompleto_cancela(tmp_path):
    xls = _excel(tmp_path / "in.xlsx", destinos=("VIVIENDA", ""))
    edited = [
        {"lote": "1", "manzana": "A", "destino": "VIVIENDA"},
        {"lote": "2A", "manzana": "B", "destino": ""},   # sigue vacío
    ]
    w, ctx = _worker(xls, tmp_path, cond_role="completar", edited=edited)
    w._do()
    assert ctx["fins"] == [(False, "")]


def test_revisar_atributos_abre_editor_sin_faltantes(tmp_path):
    xls = _excel(tmp_path / "in.xlsx")     # destinos completos
    w, ctx = _worker(xls, tmp_path, cond_role="completar",
                     revisar_atributos=True)
    llamado = []
    orig = w._ask_condicion
    w._ask_condicion = lambda a, n: (llamado.append(n), orig(a, n))[1]
    w._do()
    assert llamado == [0]                  # editor abierto con 0 faltantes
    assert ctx["fins"][0][0] is True


# sincronización Qt
def test_set_continue_decision_despierta_al_worker(tmp_path):
    """El mecanismo real de espera (QWaitCondition) se prueba desde otro
    hilo del sistema para no bloquear el test."""
    import threading
    xls = _excel(tmp_path / "in.xlsx")
    w = WorkerLotizacion(str(xls), str(tmp_path), "m", "l", "WGS84 18S", 4)
    resultado = {}

    def preguntar():
        resultado["r"] = w._ask_continue_incomplete([], [])

    t = threading.Thread(target=preguntar)
    t.start()
    import time
    time.sleep(0.15)
    w.set_continue_decision(True)
    t.join(timeout=5)
    assert resultado["r"] is True


def test_set_condicion_decision_despierta_al_worker(tmp_path):
    import threading, time
    xls = _excel(tmp_path / "in.xlsx")
    w = WorkerLotizacion(str(xls), str(tmp_path), "m", "l", "WGS84 18S", 4)
    resultado = {}

    def preguntar():
        resultado["rol"] = w._ask_condicion([], 1)

    t = threading.Thread(target=preguntar)
    t.start()
    time.sleep(0.15)
    w.set_condicion_decision("omitir", None, apply_excel=False)
    t.join(timeout=5)
    assert resultado["rol"] == "omitir"
    assert w._apply_condicion_to_excel is False


# utilidades varias
def test_excel_bloqueado_detectado(tmp_path, monkeypatch):
    xls = _excel(tmp_path / "in.xlsx")
    w, ctx = _worker(xls, tmp_path)
    monkeypatch.setattr(w, "_excel_esta_bloqueado", lambda: True)
    bloqueos = []
    w.excel_locked_sig.connect(lambda p: bloqueos.append(p))
    w._write_destinos_to_excel([{"sheet": "Hoja1", "excel_row": 2,
                                 "destino": "X"}], w.log_signal)
    assert w._excel_locked is True and bloqueos


def test_write_destinos_sin_cambios(tmp_path):
    xls = _excel(tmp_path / "in.xlsx")
    w, ctx = _worker(xls, tmp_path)
    # celdas ya completas y sin marcas de edición → 0 escrituras
    attrs = [{"sheet": "Hoja1", "excel_row": 2, "destino": "VIVIENDA",
              "manzana": "A", "lote": 1}]
    w._write_destinos_to_excel(attrs, w.log_signal)
    assert any("no había celdas vacías" in m for _, m in ctx["logs"])


def test_run_captura_excepciones(tmp_path):
    w, ctx = _worker(tmp_path / "no_existe.xlsx", tmp_path)
    w.run()
    assert ctx["fins"] == [(False, "")]
    assert any(t == "err" for t, _ in ctx["logs"])
