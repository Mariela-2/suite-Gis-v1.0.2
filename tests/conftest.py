# -*- coding: utf-8 -*-
"""
Configuracion comun de la bateria de tests.

Prepara el entorno para que los modulos que dependen de PySide6 puedan
importarse sin un servidor grafico real (modo offscreen) y expone una
instancia unica de QApplication para los widgets que la necesitan.
"""
from __future__ import annotations

import os
import sys

# Fuerza el backend grafico sin ventana antes de importar Qt.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("MPLBACKEND", "Agg")

# Anade la raiz del proyecto al path de importacion.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import pytest


@pytest.fixture(scope="session")
def qapp():
    """Devuelve una unica QApplication para toda la sesion de tests."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app
