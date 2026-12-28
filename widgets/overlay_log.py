# -*- coding: utf-8 -*-
"""
Panel de registro de actividad que aparece como OVERLAY en la parte inferior
del panel padre. Se puede mostrar / minimizar con un botón flotante.
"""
from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve, QRect, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFrame,
                                QLabel, QPushButton, QGraphicsDropShadowEffect)
from PySide6.QtGui import QColor
from config.colors import C
from core.scaling import sc, scf


class OverlayLog(QFrame):
    """
    QFrame que se posiciona MANUALMENTE (sin layout del padre) en la parte
    inferior del widget padre. Contiene un LogWidget y se puede ocultar
    con el botón ✕ que muestra arriba.

    Uso:
        self.log = LogWidget()
        self.overlay = OverlayLog(self, self.log)
        # botón en algún lugar:
        btn.clicked.connect(self.overlay.toggle)
        # importante: redefinir resizeEvent del padre para llamar
    """
    visibility_changed = Signal(bool)

    def __init__(self, parent, log_widget):
        super().__init__(parent)
        self.setObjectName("overlay_log")
        self._log = log_widget
        self._height_ratio = 0.30   # 28% del alto del padre por defecto
        self._min_height   = sc(200)
        self._max_height   = sc(280)
        self._build()
        self._apply_style()
        self.hide()
        self.raise_()

    # Construcción de UI
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setSpacing(0)
        lay.setContentsMargins(0, 0, 0, 0)

        # Barra superior con título y botón de cerrar
        bar = QFrame()
        bar.setObjectName("overlay_log_bar")
        bar.setFixedHeight(sc(34))
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(sc(12), 0, sc(8), 0)
        bar_lay.setSpacing(sc(8))

        # Indicador visual a la izquierda (linea azul)
        accent = QFrame()
        accent.setFixedWidth(sc(4))
        accent.setStyleSheet(f"background:{C['accent']}; border-radius:{sc(2)}px;")

        title = QLabel("📋  REGISTRO DE ACTIVIDAD")
        title.setStyleSheet(
            f"color:{C['accent']}; font-weight:800; font-size:{scf(9)}pt;"
            " letter-spacing:1px;"
        )

        hint = QLabel("·  Panel flotante — clic en ✕ para ocultar")
        hint.setStyleSheet(
            f"color:{C['text_muted']}; font-size:{scf(8)}pt; font-style:italic;"
        )

        # Botón minimizar
        self.btn_close = QPushButton("✕  Minimizar")
        self.btn_close.setObjectName("btn_small")
        self.btn_close.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_close.setFixedHeight(sc(24))
        self.btn_close.setStyleSheet(
            f"QPushButton {{"
            f" background:{C['border']}; color:{C['text']};"
            f" border:1px solid {C['border2']};"
            f" border-radius:{sc(5)}px; padding:{sc(2)}px {sc(10)}px;"
            f" font-size:{scf(8.5)}pt; font-weight:700;"
            f"}}"
            f"QPushButton:hover {{"
            f" background:{C['danger']}; color:white; border-color:{C['danger']};"
            f"}}"
        )
        self.btn_close.clicked.connect(self.hide_overlay)

        bar_lay.addWidget(accent)
        bar_lay.addWidget(title)
        bar_lay.addWidget(hint)
        bar_lay.addStretch()
        bar_lay.addWidget(self.btn_close)

        lay.addWidget(bar)

        # El log widget propiamente dicho
        lay.addWidget(self._log, stretch=1)

    def _apply_style(self):
        self.setStyleSheet(
            f"QFrame#overlay_log {{"
            f" background:{C['panel']};"
            f" border-top:{sc(2)}px solid {C['accent']};"
            f" border-left:1px solid {C['border']};"
            f" border-right:1px solid {C['border']};"
            f"}}"
            f"QFrame#overlay_log_bar {{"
            f" background:{C['panel2']};"
            f" border-bottom:1px solid {C['border']};"
            f"}}"
        )
        # Sombra sutil hacia arriba para parecer flotante
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(sc(18))
        shadow.setOffset(0, -sc(2))
        shadow.setColor(QColor(0, 0, 0, 140))
        self.setGraphicsEffect(shadow)

    # API pública
    def toggle(self):
        if self.isVisible():
            self.hide_overlay()
        else:
            self.show_overlay()

    def show_overlay(self):
        """Muestra el overlay con animación de subida."""
        if not self.parent():
            return
        pw = self.parent().width()
        ph = self.parent().height()
        ov_h = self._target_height(ph)
        # Posición inicial: justo por debajo del padre (oculto)
        self.setGeometry(0, ph, pw, ov_h)
        self.show()
        self.raise_()
        # Animar a la posición final
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(240)
        self._anim.setStartValue(QRect(0, ph, pw, ov_h))
        self._anim.setEndValue(QRect(0, ph - ov_h, pw, ov_h))
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.start()
        self.visibility_changed.emit(True)

    def hide_overlay(self):
        """Oculta el overlay con animación de bajada."""
        if not self.parent():
            self.hide()
            return
        pw = self.parent().width()
        ph = self.parent().height()
        cur = self.geometry()
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(200)
        self._anim.setStartValue(cur)
        self._anim.setEndValue(QRect(0, ph, pw, cur.height()))
        self._anim.setEasingCurve(QEasingCurve.Type.InCubic)
        self._anim.finished.connect(self.hide)
        self._anim.start()
        self.visibility_changed.emit(False)

    def reposition(self):
        """Llamar desde resizeEvent del padre para mantener la posición."""
        if not self.isVisible() or not self.parent():
            return
        pw = self.parent().width()
        ph = self.parent().height()
        ov_h = self._target_height(ph)
        self.setGeometry(0, ph - ov_h, pw, ov_h)

    def _target_height(self, parent_height: int) -> int:
        ov_h = int(parent_height * self._height_ratio)
        return max(self._min_height, min(ov_h, self._max_height))

    def update_theme(self):
        self._apply_style()
