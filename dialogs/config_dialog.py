# -*- coding: utf-8 -*-
"""
dialogs/config_dialog.py   — v1.1.0
Configuración avanzada del procesamiento.
Cambios v1.1.0
1.  La antigua opción «Tolerancia de comparación» se REEMPLAZA por
«Decimales en hoja Excel». Este nuevo control define la cantidad de
decimales con la que se MUESTRAN y COMPARAN los resultados dentro del
archivo Excel durante la validación, usando redondeo bancario
(Banker's Rounding) de forma consistente en todos los cálculos.
2.  ACTUALIZACIÓN EN TIEMPO REAL: el diálogo emite la señal
`settingsChanged(tol, dec_shapefile, area_dec, dec_excel)` cada vez que
el usuario cambia cualquier valor. La ventana principal la conecta para
aplicar los cambios de inmediato (sin limpiar datos ni recargar el Excel).
El botón «Guardar» persiste; «Cancelar» revierte a los valores iniciales.
3.  Interfaz más intuitiva y moderna, con secciones, ayudas contextuales y
una vista previa en vivo del efecto del redondeo.
La clase mantiene compatibilidad retro: `val_tol_spin` sigue existiendo como
alias de solo lectura sincronizado con `tol_spin`, de modo que el código que
aún lo lea no se rompa.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QDoubleSpinBox, QSpinBox, QDialogButtonBox,
    QVBoxLayout, QHBoxLayout, QLabel, QFrame, QToolButton, QWidget,
)
from core.icon import create_app_icon
from core.scaling import sc, scf

try:
    from core.utils import round_bd
except Exception:  # fallback defensivo
    from decimal import Decimal, ROUND_HALF_EVEN

    def round_bd(valor: float, decimales: int = 2) -> float:
        q = Decimal(10) ** -decimales
        return float(Decimal(str(valor)).quantize(q, rounding=ROUND_HALF_EVEN))


class DlgConfig(QDialog):
    """Diálogo de configuración avanzada con actualización en tiempo real."""

    # tol_perimetro, decimales_shapefile, decimales_area, decimales_excel
    settingsChanged = Signal(float, int, int, int)

    def __init__(self, parent, tol, dec, area_dec=8, dec_excel=2):
        super().__init__(parent)
        self.setWindowTitle("⚙  Configuración avanzada")
        self.setMinimumWidth(sc(440))
        self.setWindowIcon(create_app_icon())

        # Valores iniciales (para revertir si se cancela).
        self._initial = {
            "tol": float(tol),
            "dec": int(dec),
            "area_dec": int(area_dec),
            "dec_excel": int(dec_excel),
        }
        # Evita emitir señales durante la construcción de la UI.
        self._building = True

        main_lay = QVBoxLayout(self)
        main_lay.setSpacing(sc(16))
        main_lay.setContentsMargins(sc(24), sc(20), sc(24), sc(20))

        title = QLabel("⚙  Configuración del procesamiento")
        title.setObjectName("subtitle_label")
        main_lay.addWidget(title)

        sep = QFrame()
        sep.setObjectName("separator_h")
        sep.setFrameShape(QFrame.Shape.HLine)
        main_lay.addWidget(sep)

        # Sección básica
        form = QFormLayout()
        form.setSpacing(sc(14))
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.dec_spin = QSpinBox()
        self.dec_spin.setRange(0, 8)
        self.dec_spin.setValue(dec)
        self.dec_spin.setToolTip(
            "Cantidad de decimales guardados en los atributos del shapefile")
        form.addRow("Decimales en shapefile:", self.dec_spin)

        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setRange(0.001, 10.0)
        self.tol_spin.setDecimals(3)
        self.tol_spin.setSingleStep(0.01)
        self.tol_spin.setValue(tol)
        self.tol_spin.setSuffix(" m")
        self.tol_spin.setToolTip(
            "Tolerancia máxima permitida entre perímetro calculado y de referencia")
        form.addRow("Tolerancia de perímetro:", self.tol_spin)

        hint = QLabel("Valores recomendados: tolerancia 0.020 m · decimales 2")
        hint.setObjectName("hint_label")
        form.addRow("", hint)
        main_lay.addLayout(form)

        # Botón «Ver más»
        self.btn_vermas = QToolButton()
        self.btn_vermas.setText("Ver más ▾")
        self.btn_vermas.setObjectName("link_button")
        self.btn_vermas.setCheckable(True)
        self.btn_vermas.setCursor(Qt.CursorShape.PointingHandCursor)
        main_lay.addWidget(self.btn_vermas)

        # Sección avanzada
        self.adv_widget = QWidget()
        adv_form = QFormLayout(self.adv_widget)
        adv_form.setSpacing(sc(14))
        adv_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.area_dec_spin = QSpinBox()
        self.area_dec_spin.setRange(0, 12)
        self.area_dec_spin.setValue(area_dec)
        self.area_dec_spin.setToolTip(
            "Decimales usados para el cálculo y la escritura del área")
        adv_form.addRow("Dec. área:", self.area_dec_spin)

        # NUEVO: «Decimales en hoja Excel»
        # Reemplaza a «Tolerancia de comparación». Define con cuántos
        # decimales se muestran y comparan los resultados en el Excel
        # (redondeo bancario). Se aplica de inmediato a todas las
        # validaciones, sin necesidad de recargar el archivo.
        self.excel_dec_spin = QSpinBox()
        self.excel_dec_spin.setRange(0, 8)
        self.excel_dec_spin.setValue(int(dec_excel))
        self.excel_dec_spin.setToolTip(
            "Cantidad de decimales con la que se MUESTRAN y COMPARAN los\n"
            "resultados dentro del archivo Excel durante la validación.\n"
            "Se utiliza redondeo bancario (Banker's Rounding) de forma\n"
            "consistente en todos los cálculos y comparaciones. El cambio\n"
            "se aplica de inmediato, sin limpiar datos ni recargar el Excel.")
        adv_form.addRow("Decimales en hoja Excel:", self.excel_dec_spin)

        # Vista previa en vivo del redondeo bancario.
        self.preview_lbl = QLabel()
        self.preview_lbl.setObjectName("hint_label")
        self.preview_lbl.setWordWrap(True)
        adv_form.addRow("", self.preview_lbl)

        self.adv_widget.setVisible(False)
        main_lay.addWidget(self.adv_widget)

        def _toggle_vermas(checked):
            self.adv_widget.setVisible(checked)
            self.btn_vermas.setText("Ver menos ▴" if checked else "Ver más ▾")
            # En lugar de adjustSize() inmediato (que puede entrar en
            # conflicto con los márgenes del marco de la ventana y producir el
            # aviso «QWindowsWindow::setGeometry: Unable to set geometry…»),
            # se difiere el reajuste de tamaño para que el layout se asiente
            # primero y se aplique una geometría coherente y estable.
            self._resize_to_content()
        self.btn_vermas.toggled.connect(_toggle_vermas)

        # Compatibilidad retro: alias val_tol_spin ↔ tol_spin
        # Algún código heredado leía `dlg.val_tol_spin.value()`. Se mantiene
        # como espejo de solo lectura de la tolerancia de perímetro para no
        # romper nada. Ya NO se muestra en la interfaz.
        self.val_tol_spin = QDoubleSpinBox()
        self.val_tol_spin.setRange(0.001, 10.0)
        self.val_tol_spin.setDecimals(3)
        self.val_tol_spin.setValue(tol)
        self.val_tol_spin.setVisible(False)
        self.tol_spin.valueChanged.connect(self._mirror_val_tol)

        # Botones
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel)
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("✔  Guardar")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setText("✖  Cancelar")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self._on_reject)
        main_lay.addWidget(btns)

        # Conexiones de actualización en TIEMPO REAL
        for spin in (self.dec_spin, self.tol_spin, self.area_dec_spin,
                     self.excel_dec_spin):
            spin.valueChanged.connect(self._on_any_changed)

        self._building = False
        self._update_preview()

    # Helpers
    def _resize_to_content(self):
        """
        Reajusta el tamaño del diálogo a su contenido de forma ROBUSTA,
        evitando el aviso de Qt «QWindowsWindow::setGeometry: Unable to set
        geometry … on QWidgetWindow/"DlgConfigClassWindow"».

        Causa del aviso: pedir una geometría exacta (adjustSize) en el mismo
        instante en que cambia la visibilidad de un widget hace que la altura
        solicitada no contemple aún los márgenes del marco de la ventana ni el
        mínimo de la ventana, por lo que el gestor de ventanas la corrige y Qt
        emite la advertencia.

        Solución: diferir el reajuste un ciclo de eventos (QTimer.singleShot)
        para que el layout calcule su sizeHint definitivo; entonces se fija un
        mínimo coherente y se redimensiona respetando el ancho actual. Así la
        geometría aplicada es siempre válida y estable.
        """
        def _apply():
            try:
                lay = self.layout()
                if lay is not None:
                    lay.activate()
                hint = self.sizeHint()
                # Mínimo coherente: nunca por debajo del sizeHint del layout.
                self.setMinimumHeight(hint.height())
                # Conserva el ancho actual (>= mínimo) y ajusta solo la altura.
                new_w = max(self.width(), self.minimumWidth(), hint.width())
                self.resize(new_w, hint.height())
            except Exception:
                # Reajuste no crítico: si algo falla, se ignora sin romper el
                # diálogo (la ventana sigue siendo funcional).
                pass
        QTimer.singleShot(0, _apply)

    def _mirror_val_tol(self, v: float):
        if abs(self.val_tol_spin.value() - v) > 1e-9:
            self.val_tol_spin.blockSignals(True)
            self.val_tol_spin.setValue(v)
            self.val_tol_spin.blockSignals(False)

    def current_values(self) -> tuple:
        """(tol, dec_shapefile, dec_area, dec_excel) actuales del diálogo."""
        return (
            float(self.tol_spin.value()),
            int(self.dec_spin.value()),
            int(self.area_dec_spin.value()),
            int(self.excel_dec_spin.value()),
        )

    def _on_any_changed(self, *_):
        if self._building:
            return
        self._update_preview()
        tol, dec, area_dec, dec_excel = self.current_values()
        # Emitir de forma segura: si no hay receptores, no pasa nada.
        try:
            self.settingsChanged.emit(tol, dec, area_dec, dec_excel)
        except Exception:
            pass

    def _update_preview(self):
        try:
            d = int(self.excel_dec_spin.value())
            # Ejemplos didácticos del redondeo bancario (half-to-even).
            muestras = [2.345, 2.355, 1.005]
            partes = []
            for m in muestras:
                partes.append(f"{m:g} → {round_bd(m, d):.{d}f}")
            self.preview_lbl.setText(
                "Redondeo bancario · ejemplos: " + "   ·   ".join(partes))
        except Exception:
            self.preview_lbl.setText("")

    def _on_reject(self):
        # Revertir a los valores iniciales y notificar para que la vista
        # vuelva a su estado previo, luego cerrar.
        if not self._building:
            self.tol_spin.blockSignals(True)
            self.dec_spin.blockSignals(True)
            self.area_dec_spin.blockSignals(True)
            self.excel_dec_spin.blockSignals(True)
            self.tol_spin.setValue(self._initial["tol"])
            self.dec_spin.setValue(self._initial["dec"])
            self.area_dec_spin.setValue(self._initial["area_dec"])
            self.excel_dec_spin.setValue(self._initial["dec_excel"])
            self.tol_spin.blockSignals(False)
            self.dec_spin.blockSignals(False)
            self.area_dec_spin.blockSignals(False)
            self.excel_dec_spin.blockSignals(False)
            self._mirror_val_tol(self._initial["tol"])
            try:
                self.settingsChanged.emit(
                    self._initial["tol"], self._initial["dec"],
                    self._initial["area_dec"], self._initial["dec_excel"])
            except Exception:
                pass
        self.reject()
