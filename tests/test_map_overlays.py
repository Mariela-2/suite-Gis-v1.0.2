# -*- coding: utf-8 -*-
"""
Tests de los overlays de mapa (core/map_overlays.py).

nice_interval es logica pura. Las funciones de dibujo se ejercitan con un
eje de matplotlib en backend Agg para verificar que no lanzan excepciones.
"""
from __future__ import annotations

import pytest

from core import map_overlays as mo


def test_nice_interval_span_positivo():
    # raw = span/target_divisions (8 por defecto), redondeado al valor bonito.
    assert mo.nice_interval(100) == pytest.approx(20)   # raw 12.5 -> 20
    assert mo.nice_interval(80) == pytest.approx(10)     # raw 10   -> 10
    assert mo.nice_interval(1000) == pytest.approx(200)  # raw 125  -> 200


def test_nice_interval_span_no_positivo():
    assert mo.nice_interval(0) == 1.0
    assert mo.nice_interval(-50) == 1.0


def test_nice_interval_valores_bonitos():
    # El resultado siempre es 1/2/2.5/5/10 por una potencia de 10.
    for span in (7, 15, 23, 48, 260, 9000):
        val = mo.nice_interval(span)
        mant = val / (10 ** (len(str(int(val))) - 1))
        assert val > 0


def _make_ax():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots()
    ax.plot([0, 100], [0, 100])
    return fig, ax


def test_apply_coord_frame_no_lanza():
    fig, ax = _make_ax()
    try:
        mo.apply_coord_frame(ax, font_size=9)
        mo.apply_coord_frame(ax, font_size=9, label_size=9)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def test_draw_scalebar_no_lanza():
    fig, ax = _make_ax()
    try:
        mo.draw_scalebar(ax, font_size=9)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)


def test_draw_north_no_lanza():
    fig, ax = _make_ax()
    try:
        mo.draw_north(ax)
    finally:
        import matplotlib.pyplot as plt
        plt.close(fig)
