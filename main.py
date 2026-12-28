# -*- coding: utf-8 -*-
"""
SUITE GIS  –  Polígonos & Círculo  v1.0.2
Python 3.10+  |  PySide6  |  geopandas · shapely · fiona
empaquetable con PyInstaller
Punto de entrada de la aplicación.
"""
import os
import sys

os.environ["QT_API"] = "pyside6"

# Matplotlib (previsualización incrustada)
_HAS_MPL = False
try:
    import matplotlib
    matplotlib.use("QtAgg")
    import matplotlib.pyplot as plt
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
    _HAS_MPL = True
except ImportError as e:
    print(f"Error importando matplotlib con QtAgg: {e}")
    try:
        matplotlib.use("Qt5Agg")
        from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
        from matplotlib.backends.backend_qt5agg import NavigationToolbar2QT as NavigationToolbar
        _HAS_MPL = True
    except ImportError:
        _HAS_MPL = False

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QToolTip

from core.icon import create_app_icon, SpinBoxTextStyle
from widgets.splash_screen import SplashScreen
from config.colors import load_prefs
from main_window import MainWindow


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle(SpinBoxTextStyle())
    app.setApplicationName("PoligonosGIS")
    app.setOrganizationName("SuiteGIS")

    # Cargar rutas recordadas (última carpeta de Excel / de salida) desde
    # QSettings. Debe hacerse tras fijar Application/Organization name y antes
    # de construir los paneles (MainWindow), que leen _PREFS al inicializarse.
    load_prefs()

    # Aplicar icono a toda la aplicación
    app.setWindowIcon(create_app_icon())

    # Fuente base mejorada
    base_font = QFont("Segoe UI", 10)
    base_font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    app.setFont(base_font)

    # Habilitar tooltips con duración larga
    QToolTip.setFont(QFont("Segoe UI", 9))

    # Splash Screen
    splash = SplashScreen()
    splash.show()
    app.processEvents()

    # Crear ventana principal (se mostrará cuando el splash cierre)
    window = MainWindow()

    def _show_main():
        window.show()
        splash.close()

    QTimer.singleShot(1600, _show_main)
    sys.exit(app.exec())