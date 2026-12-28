# -*- coding: utf-8 -*-
"""
Widget de selección de CRS en cascada (datum -> hemisferio -> zona).

Sustituye al QComboBox plano de Sistema de coordenadas. Expone la MISMA API
mínima usada por los paneles (currentText / setCurrentText / currentTextChanged)
para no requerir cambios en los workers ni en el resto del código.
"""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget, QHBoxLayout, QComboBox

from config.colors import CRS_CASCADE, crs_name_from_cascade


class CrsCascadeSelector(QWidget):
    # Réplica de la señal del QComboBox original: emite el nombre de CRS final.
    currentTextChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self.cb_datum = QComboBox()
        self.cb_hemis = QComboBox()
        self.cb_zona  = QComboBox()
        for cb, tip in ((self.cb_datum, "Datum"),
                        (self.cb_hemis, "Hemisferio"),
                        (self.cb_zona,  "Zona UTM")):
            cb.setToolTip(tip)
            lay.addWidget(cb, stretch=1)

        # Poblar datums
        self.cb_datum.addItems(list(CRS_CASCADE.keys()))

        # Conexiones en cascada
        self.cb_datum.currentTextChanged.connect(self._on_datum_changed)
        self.cb_hemis.currentTextChanged.connect(self._on_hemis_changed)
        self.cb_zona.currentTextChanged.connect(self._emit_changed)

        # Inicializar dependientes
        self._on_datum_changed(self.cb_datum.currentText())

    # Cascada
    def _on_datum_changed(self, datum):
        self.cb_hemis.blockSignals(True)
        self.cb_hemis.clear()
        self.cb_hemis.addItems(list(CRS_CASCADE.get(datum, {}).keys()))
        self.cb_hemis.blockSignals(False)
        self._on_hemis_changed(self.cb_hemis.currentText())

    def _on_hemis_changed(self, hemis):
        datum = self.cb_datum.currentText()
        self.cb_zona.blockSignals(True)
        self.cb_zona.clear()
        zonas = list(CRS_CASCADE.get(datum, {}).get(hemis, {}).keys())
        self.cb_zona.addItems(zonas)
        self.cb_zona.blockSignals(False)
        self._emit_changed()

    def _emit_changed(self, *_):
        self.currentTextChanged.emit(self.currentText())

    # API compatible con QComboBox
    def currentText(self) -> str:
        """Nombre de CRS resultante (clave de CRS_MAP) o '' si inválido."""
        name = crs_name_from_cascade(
            self.cb_datum.currentText(),
            self.cb_hemis.currentText(),
            self.cb_zona.currentText())
        return name or ""

    def setCurrentText(self, name: str):
        """Selecciona los tres combos a partir de un nombre de CRS."""
        for datum, hemis_map in CRS_CASCADE.items():
            for hemis, zona_map in hemis_map.items():
                for zona, nombre in zona_map.items():
                    if nombre == name:
                        self.cb_datum.setCurrentText(datum)
                        self.cb_hemis.setCurrentText(hemis)
                        self.cb_zona.setCurrentText(zona)
                        return