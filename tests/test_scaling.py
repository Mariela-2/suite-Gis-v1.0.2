# -*- coding: utf-8 -*-
"""Tests del sistema de escalado responsivo (core/scaling.py)."""
from __future__ import annotations

import math

import pytest

from core import scaling


@pytest.fixture(autouse=True)
def _reset_cache():
    scaling.reset_cache()
    yield
    scaling.reset_cache()


def test_get_scale_en_rango():
    factor = scaling.get_scale()
    assert scaling._MIN_SCALE <= factor <= scaling._MAX_SCALE


def test_get_scale_usa_cache():
    primero = scaling.get_scale()
    segundo = scaling.get_scale()
    assert primero == segundo


def test_get_scale_text_no_baja_del_minimo():
    txt = scaling.get_scale_text()
    assert txt >= scaling._MIN_FONT_SCALE or txt == 1.0


def test_get_scale_text_uno_cuando_base_grande():
    scaling._SCALE_CACHE = 1.0
    assert scaling.get_scale_text() == 1.0


def test_get_scale_text_raiz_cuadrada():
    scaling._SCALE_CACHE = 0.81
    esperado = max(scaling._MIN_FONT_SCALE, math.sqrt(0.81))
    assert scaling.get_scale_text() == pytest.approx(esperado)


def test_is_compact_true_para_pantalla_pequena():
    scaling._SCALE_CACHE = 0.80
    assert scaling.is_compact() is True


def test_is_compact_false_para_pantalla_grande():
    scaling._SCALE_CACHE = 1.0
    assert scaling.is_compact() is False


def test_sc_escala_entero_minimo_uno():
    scaling._SCALE_CACHE = 0.001
    assert scaling.sc(1) == 1


def test_sc_redondea():
    scaling._SCALE_CACHE = 1.0
    assert scaling.sc(10) == 10
    assert scaling.sc(10.4) == 10


def test_scf_escala_flotante():
    scaling._SCALE_CACHE = 1.0
    assert scaling.scf(12) == 12.0


def test_screen_info_estructura():
    info = scaling.screen_info()
    assert len(info) == 5
    ancho, alto, fpx, ffont, compact = info
    assert isinstance(compact, bool)


def test_reset_cache_limpia():
    scaling.get_scale()
    scaling.reset_cache()
    assert scaling._SCALE_CACHE is None
