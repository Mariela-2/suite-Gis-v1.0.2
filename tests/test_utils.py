# -*- coding: utf-8 -*-
"""Tests de las utilidades puras (core/utils.py)."""
from __future__ import annotations

import re

import pytest

from core import utils


def test_poly_letter_secuencia():
    assert utils._poly_letter(1) == "A"
    assert utils._poly_letter(2) == "B"
    assert utils._poly_letter(26) == "Z"
    assert utils._poly_letter(27) == "AA"
    assert utils._poly_letter(52) == "AZ"
    assert utils._poly_letter(53) == "BA"


def test_round_bd_banca():
    # Redondeo bancario (half-even) operando sobre la representacion decimal
    # exacta del texto del numero.
    assert utils.round_bd(2.5, 0) == 2.0     # empate -> par mas cercano
    assert utils.round_bd(3.5, 0) == 4.0     # empate -> par mas cercano
    assert utils.round_bd(1.005, 2) == 1.0   # 1.005 -> 1.00
    assert utils.round_bd(123.456, 1) == 123.5


def test_round_bd_por_defecto_dos_decimales():
    assert utils.round_bd(3.14159) == 3.14


def test_ts_formato_hora():
    assert re.fullmatch(r"\d{2}:\d{2}:\d{2}", utils.ts())


def test_ts_full_formato_fecha_hora():
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}", utils.ts_full())


def test_coord_float_coma_a_punto():
    assert utils.coord_float(" 12,5 ") == pytest.approx(12.5)
    assert utils.coord_float("3.14") == pytest.approx(3.14)


def test_coord_float_invalido_lanza():
    with pytest.raises(ValueError):
        utils.coord_float("abc")


def test_slugify_reemplaza_no_permitidos():
    assert utils.slugify("Lote 1/2 (A)") == "Lote 1_2 _A_"


def test_slugify_vacio_devuelve_defecto():
    assert utils.slugify("///") == "poligono" or utils.slugify("") == "poligono"


def test_slugify_conserva_guiones_y_espacios():
    assert utils.slugify("mapa_base-1 2") == "mapa_base-1 2"
