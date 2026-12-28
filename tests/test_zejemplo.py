# -*- coding: utf-8 -*-
"""
Tests de widgets ligeros que se pueden instanciar en modo offscreen:
el selector de CRS en cascada y el generador de icono de la aplicacion.
"""
from __future__ import annotations

import pytest

from config import colors


def test_crs_cascade_selector_texto_inicial(qapp):
    from widgets.crs_cascade import CrsCascadeSelector
    sel = CrsCascadeSelector()
    # Con el primer datum/hemisferio/zona, el nombre de CRS resultante es
    # una clave valida del mapa de CRS.
    assert sel.currentText() in colors.CRS_MAP


def test_crs_cascade_set_current_text(qapp):
    from widgets.crs_cascade import CrsCascadeSelector
    sel = CrsCascadeSelector()
    sel.setCurrentText("SIRGAS 2000 / UTM Zona 19S")
    assert sel.currentText() == "SIRGAS 2000 / UTM Zona 19S"


def test_crs_cascade_cambio_de_datum(qapp):
    from widgets.crs_cascade import CrsCascadeSelector
    sel = CrsCascadeSelector()
    sel.cb_datum.setCurrentText("SIRGAS 2000")
    # SIRGAS solo tiene zonas 18 y 19.
    zonas = [sel.cb_zona.itemText(i) for i in range(sel.cb_zona.count())]
    assert zonas == ["18", "19"]


def test_crs_cascade_emite_senal(qapp):
    from widgets.crs_cascade import CrsCascadeSelector
    sel = CrsCascadeSelector()
    recibidos = []
    sel.currentTextChanged.connect(recibidos.append)
    # Cambiar a un datum distinto del inicial fuerza la cascada y la senal.
    sel.cb_datum.setCurrentText("SIRGAS 2000")
    assert recibidos  # se emitio al menos una vez
    assert recibidos[-1] in colors.CRS_MAP


def test_create_app_icon(qapp):
    from core.icon import create_app_icon
    icon = create_app_icon()
    assert not icon.isNull()
    # Debe exponer varios tamanos.
    assert len(icon.availableSizes()) >= 1


def test_spinbox_text_style_instancia(qapp):
    from core.icon import SpinBoxTextStyle
    estilo = SpinBoxTextStyle()
    assert estilo is not None


def test_spinbox_text_style_pinta_spinbox(qapp):
    from core.icon import SpinBoxTextStyle
    from PySide6.QtWidgets import QSpinBox
    from PySide6.QtGui import QPixmap, QPainter
    from PySide6.QtCore import QPoint
    sb = QSpinBox()
    sb.setStyle(SpinBoxTextStyle())
    sb.resize(80, 30)
    pix = QPixmap(sb.size())
    pix.fill()
    painter = QPainter(pix)
    try:
        sb.render(painter, QPoint(0, 0))
    finally:
        painter.end()
    # El objetivo es ejercitar drawComplexControl para el spin box sin errores.
    assert not pix.isNull()


def test_spinbox_text_style_pinta_combobox(qapp):
    from core.icon import SpinBoxTextStyle
    from PySide6.QtWidgets import QComboBox
    from PySide6.QtGui import QPixmap, QPainter
    from PySide6.QtCore import QPoint
    cb = QComboBox()
    cb.addItems(["uno", "dos"])
    cb.setStyle(SpinBoxTextStyle())
    cb.resize(120, 30)
    pix = QPixmap(cb.size())
    pix.fill()
    painter = QPainter(pix)
    try:
        cb.render(painter, QPoint(0, 0))
    finally:
        painter.end()
    assert not pix.isNull()
