# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt, QSize, QPoint, QRect
from PySide6.QtGui import (QColor, QFont, QIcon, QPixmap, QPainter, QBrush,
                            QLinearGradient, QPen, QPolygon)
from PySide6.QtWidgets import QProxyStyle, QStyleOptionSpinBox, QStyleOptionComboBox


def create_app_icon() -> QIcon:
    """Genera el icono de la aplicación dinámicamente con QPainter."""
    sizes = [16, 32, 48, 64, 128, 256]
    icon = QIcon()
    for size in sizes:
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        s = size
        # Fondo degradado azul oscuro → azul profundo
        grad = QLinearGradient(0, 0, s, s)
        grad.setColorAt(0.0, QColor("#1A2E4A"))
        grad.setColorAt(1.0, QColor("#0A1520"))
        p.setBrush(QBrush(grad))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(0, 0, s, s, s * 0.18, s * 0.18)

        # Polígono central (forma de terreno / parcela)
        scale = s / 64.0
        poly_pts = QPolygon([
            QPoint(int(32 * scale), int(8 * scale)),
            QPoint(int(56 * scale), int(22 * scale)),
            QPoint(int(52 * scale), int(50 * scale)),
            QPoint(int(20 * scale), int(54 * scale)),
            QPoint(int(8 * scale),  int(30 * scale)),
        ])
        grad_poly = QLinearGradient(0, 0, s, s)
        grad_poly.setColorAt(0.0, QColor("#3B82F6"))
        grad_poly.setColorAt(1.0, QColor("#1D4ED8"))
        p.setBrush(QBrush(grad_poly))
        pen = QPen(QColor("#60A5FA"))
        pen.setWidth(max(1, int(2 * scale)))
        p.setPen(pen)
        p.drawPolygon(poly_pts)

        # Vértices (círculos pequeños)
        p.setBrush(QBrush(QColor("#F59E0B")))
        p.setPen(Qt.PenStyle.NoPen)
        r_v = max(2, int(3.5 * scale))
        for pt in poly_pts:
            p.drawEllipse(pt, r_v, r_v)

        # Letra "G" pequeña si es grande
        if size >= 48:
            font = QFont("Arial", max(8, int(11 * scale)), QFont.Weight.Bold)
            p.setFont(font)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(int(22 * scale), int(42 * scale), "GIS")

        p.end()
        icon.addPixmap(pix)
    return icon



from PySide6.QtWidgets import QProxyStyle, QStyleOptionSpinBox, QStyleOptionComboBox, QStyle


class SpinBoxTextStyle(QProxyStyle):
    """Sobrescribe el dibujo de los botones de incremento/decremento (spin box)
       y del botón desplegable (combo box) mostrando los caracteres '▲' y '▼'."""
    
    def drawComplexControl(self, control, option, painter, widget=None):
        # Caso SPIN BOX
        if control == QStyle.ComplexControl.CC_SpinBox:
            opt = QStyleOptionSpinBox(option)
            super().drawComplexControl(control, opt, painter, widget)
            
            rect_up = self.subControlRect(control, opt, QStyle.SubControl.SC_SpinBoxUp, widget)
            rect_down = self.subControlRect(control, opt, QStyle.SubControl.SC_SpinBoxDown, widget)
            
            painter.save()
            painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            if widget and hasattr(widget, 'palette'):
                color = widget.palette().text().color()
            else:
                color = QColor(255, 255, 255)
            painter.setPen(color)
            painter.drawText(rect_up, Qt.AlignmentFlag.AlignCenter, "▲")
            painter.drawText(rect_down, Qt.AlignmentFlag.AlignCenter, "▼")
            painter.restore()
        
        # Caso COMBO BOX
        elif control == QStyle.ComplexControl.CC_ComboBox:
            opt = QStyleOptionComboBox(option)
            # Dibujar el fondo y borde estándar
            super().drawComplexControl(control, opt, painter, widget)
            
            # Obtener el área del botón desplegable
            rect_arrow = self.subControlRect(control, opt, QStyle.SubControl.SC_ComboBoxArrow, widget)
            # Si no es válida, calcular manualmente
            if not rect_arrow.isValid() and widget:
                rect_arrow = widget.rect()
                rect_arrow.setLeft(rect_arrow.right() - 30)  # ancho típico del botón
                rect_arrow.setRight(rect_arrow.right())
            
            painter.save()
            painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            if widget and hasattr(widget, 'palette'):
                color = widget.palette().text().color()
            else:
                color = QColor(255, 255, 255)
            painter.setPen(color)
            # Dibujar la flecha hacia abajo
            painter.drawText(rect_arrow, Qt.AlignmentFlag.AlignCenter, "▼")
            painter.restore()
        
        else:
            super().drawComplexControl(control, option, painter, widget)
            