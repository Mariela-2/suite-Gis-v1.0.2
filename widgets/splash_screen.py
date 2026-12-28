# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QFrame,
                                QLabel, QProgressBar)
from config.colors import C
from core.scaling import sc, scf


class SplashScreen(QWidget):
    """Pantalla de inicio con logo, nombre, versión y barra de progreso."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        # Tamaño más generoso para que el icono SIEMPRE se vea completo
        self.setFixedSize(sc(520), sc(340))

        # Centrar en pantalla
        screen = QApplication.primaryScreen().geometry()
        self.move(
            (screen.width() - self.width()) // 2,
            (screen.height() - self.height()) // 2
        )

        self._progress = 0
        self._build_ui()
        self._start_animation()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # Contenedor con bordes redondeados
        self._container = QFrame()
        self._container.setObjectName("splash_container")
        self._container.setStyleSheet(f"""
            QFrame#splash_container {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0F1923, stop:0.5 #1A2535, stop:1 #0A1520);
                border: {sc(2)}px solid #3B82F6;
                border-radius: {sc(20)}px;
            }}
        """)
        c_lay = QVBoxLayout(self._container)
        # Márgenes y spacing escalados (antes eran fijos 40,30,40,30 → recortaba el icono)
        c_lay.setContentsMargins(sc(32), sc(22), sc(32), sc(22))
        c_lay.setSpacing(sc(10))

        # Icono grande — bien dimensionado para que SIEMPRE quepa
        icon_lbl = QLabel("🗺")
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # font-size reducido a 44pt y ALTURA mínima reservada
        icon_lbl.setFixedHeight(sc(80))
        icon_lbl.setStyleSheet(
            f"font-size: {scf(44)}pt;"
            " background: transparent;"
            " padding: 0;"
            " margin: 0;"
        )
        c_lay.addWidget(icon_lbl)

        # Título
        title = QLabel("Suite GIS")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"font-size: {scf(22)}pt; font-weight: 900; color: #3B82F6; "
            "letter-spacing: 2px; background: transparent;"
        )
        c_lay.addWidget(title)

        # Subtítulo
        sub = QLabel("Polígonos & Círculo  •  v1.0.2")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet(
            f"font-size: {scf(10)}pt; color: #94A3B8; background: transparent;"
        )
        c_lay.addWidget(sub)

        # Tech stack
        tech = QLabel("Python 3.10+  ·  PySide6  ·  geopandas  ·  shapely")
        tech.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tech.setStyleSheet(
            f"font-size: {scf(8)}pt; color: #475569; background: transparent;"
        )
        c_lay.addWidget(tech)

        c_lay.addSpacing(sc(8))

        # Barra de progreso
        self._pbar = QProgressBar()
        self._pbar.setRange(0, 100)
        self._pbar.setValue(0)
        self._pbar.setTextVisible(False)
        self._pbar.setFixedHeight(sc(6))
        self._pbar.setStyleSheet(f"""
            QProgressBar {{
                border: none;
                border-radius: {sc(3)}px;
                background: #1E2D40;
            }}
            QProgressBar::chunk {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 #3B82F6, stop:0.5 #8B5CF6, stop:1 #10B981);
                border-radius: {sc(3)}px;
            }}
        """)
        c_lay.addWidget(self._pbar)

        # Mensaje de carga
        self._msg_lbl = QLabel("Inicializando…")
        self._msg_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._msg_lbl.setStyleSheet(
            f"font-size: {scf(8.5)}pt; color: #64748B; background: transparent;"
        )
        c_lay.addWidget(self._msg_lbl)

        layout.addWidget(self._container)

    def _start_animation(self):
        messages = [
            "Cargando módulos GIS…",
            "Inicializando geopandas…",
            "Preparando interfaz…",
            "Configurando proyecciones…",
            "¡Listo!",
        ]
        self._step = 0
        self._messages = messages
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(280)

    def _tick(self):
        self._step += 1
        progress = min(100, self._step * 22)
        self._pbar.setValue(progress)
        idx = min(self._step - 1, len(self._messages) - 1)
        self._msg_lbl.setText(self._messages[idx])
        if progress >= 100:
            self._timer.stop()
            QTimer.singleShot(350, self.close)

    def set_progress(self, val: int, msg: str = ""):
        self._pbar.setValue(val)
        if msg:
            self._msg_lbl.setText(msg)
