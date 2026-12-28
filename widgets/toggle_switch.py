# -*- coding: utf-8 -*-
"""
widgets/toggle_switch.py
ToggleSwitch — interruptor moderno tipo «pill» (iOS / Material).
Reemplaza al indicador cuadrado de QCheckBox por un switch redondeado con un
botón circular (knob) que se desliza de izquierda (OFF) a derecha (ON) con una
animación suave. Cuando está ACTIVADO, el riel se muestra en VERDE claramente
distinguible; cuando está DESACTIVADO, en un gris neutro.
Expone la misma API esencial que QCheckBox para poder sustituirlo sin cambios
en el código que lo usa:
• setChecked(bool) / isChecked() -> bool
• toggled(bool)  (señal heredada de QAbstractButton, compatible con QCheckBox)
Uso:
sw = ToggleSwitch()
sw.toggled.connect(mi_callback)
sw.setChecked(True)
Notas de implementación
Esta clase NO redeclara la señal ``toggled``. ``QAbstractButton`` ya la provee
de forma nativa; redeclararla en la subclase la sombrea y, combinada con un
``emit`` manual dentro del manejador conectado a ella, provoca recursión
infinita (desbordamiento de pila) que cierra la aplicación al pulsar el switch.
Aquí simplemente nos enganchamos a la señal nativa para animar el knob y
dejamos que ``toggled`` se propague tal cual a los consumidores.
"""
from PySide6.QtCore import (Qt, Property, QPropertyAnimation,
                            QEasingCurve, QRectF, QSize)
from PySide6.QtGui import QPainter, QColor, QPainterPath
from PySide6.QtWidgets import QAbstractButton


class ToggleSwitch(QAbstractButton):
    """Interruptor deslizante moderno con animación y color verde en ON."""

    # IMPORTANTE: no se declara `toggled` aquí. Se usa la señal heredada de
    # QAbstractButton para evitar recursión infinita y el consecuente cierre
    # inesperado de la aplicación.

    def __init__(self, parent=None, *,
                 width: int = 52, height: int = 28,
                 color_on: str = "#22C55E",
                 color_off: str = "#CBD5E1",
                 color_knob: str = "#FFFFFF",
                 color_border_off: str = "#94A3B8"):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._w = int(width)
        self._h = int(height)
        self._margin = max(2, int(self._h * 0.10))
        self._color_on = QColor(color_on)
        self._color_off = QColor(color_off)
        self._color_knob = QColor(color_knob)
        self._color_border_off = QColor(color_border_off)

        self.setFixedSize(self._w, self._h)

        # Posición del knob (0.0 = OFF/izquierda, 1.0 = ON/derecha).
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob_pos", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)

        # Animar el knob cuando cambie el estado, usando la señal NATIVA.
        # No reemitimos ninguna señal: `toggled` se propaga sola a los
        # consumidores conectados con `widget.toggled.connect(...)`.
        self.toggled.connect(self._animate_to_state)

    # Propiedad animable
    def _get_knob_pos(self) -> float:
        return self._pos

    def _set_knob_pos(self, value: float):
        self._pos = float(value)
        self.update()

    knob_pos = Property(float, _get_knob_pos, _set_knob_pos)

    # Estado
    def _animate_to_state(self, checked: bool):
        """Desliza el knob hacia ON/OFF. NO reemite señales."""
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool):  # noqa: N802 (API Qt)
        changed = (bool(checked) != self.isChecked())
        super().setChecked(bool(checked))
        # Si las señales están bloqueadas, `_animate_to_state` no se ejecuta y
        # el knob no se animaría. Forzamos la posición visual de forma directa
        # para que el estado mostrado siempre coincida con el lógico.
        if not changed or self.signalsBlocked():
            self._anim.stop()
            self._pos = 1.0 if checked else 0.0
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._w, self._h)

    # Pintado
    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        radius = self._h / 2.0
        track = QRectF(0, 0, self._w, self._h)

        # Interpolación de color OFF -> ON según la posición del knob.
        on, off = self._color_on, self._color_off
        t = self._pos
        track_color = QColor(
            int(off.red()   + (on.red()   - off.red())   * t),
            int(off.green() + (on.green() - off.green()) * t),
            int(off.blue()  + (on.blue()  - off.blue())  * t),
        )

        # Riel (track).
        path = QPainterPath()
        path.addRoundedRect(track, radius, radius)
        p.fillPath(path, track_color)

        # Borde sutil cuando está OFF (para que destaque sobre fondos claros).
        if t < 0.5:
            p.setPen(self._color_border_off)
            p.drawPath(path)

        # Knob (círculo deslizante).
        knob_d = self._h - 2 * self._margin
        x_off = self._margin
        x_on = self._w - knob_d - self._margin
        x = x_off + (x_on - x_off) * self._pos
        p.setPen(Qt.PenStyle.NoPen)
        # Sombra ligera del knob.
        shadow = QColor(0, 0, 0, 40)
        p.setBrush(shadow)
        p.drawEllipse(QRectF(x + 0.6, self._margin + 1.0, knob_d, knob_d))
        # Knob principal.
        p.setBrush(self._color_knob)
        p.drawEllipse(QRectF(x, self._margin, knob_d, knob_d))
        p.end()
