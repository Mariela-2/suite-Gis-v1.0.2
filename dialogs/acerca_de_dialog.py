# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QWidget,
                                QLabel, QFrame, QScrollArea, QPushButton)
from config.colors import C
from core.icon import create_app_icon
from core.scaling import sc, screen_info


class DlgAcercaDe(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ℹ  Acerca de — Suite GIS v1.0.2")
        self.setWindowIcon(create_app_icon())
        # Antes era setFixedSize (no se podía redimensionar y rompía en laptops)
        sw, sh, _, _, _ = screen_info()
        self.resize(min(sc(600), int(sw * 0.5)), min(sc(680), int(sh * 0.88)))
        self.setMinimumSize(sc(480), sc(520))
        self.setStyleSheet(f"""
            QDialog {{ background: {C['bg']}; }}
            QLabel  {{ color: {C['text']}; }}
        """)

        lay = QVBoxLayout(self)
        lay.setSpacing(0)
        lay.setContentsMargins(0, 0, 0, 0)

        # HEADER
        hdr = QFrame()
        hdr.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
                    stop:0 #0D1520, stop:1 #1A2E4A);
                border-bottom: 2px solid {C['accent']};
                padding: 0px;
            }}
        """)
        hdr_lay = QVBoxLayout(hdr)
        hdr_lay.setContentsMargins(0, 22, 0, 18)
        hdr_lay.setSpacing(4)

        lbl_icon = QLabel("🗺")
        lbl_icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl_icon.setStyleSheet("font-size: 38pt; background: transparent;")

        lbl_title = QLabel("Suite GIS — Polígonos & Círculo")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl_title.setStyleSheet(
            "font-size: 16pt; font-weight: 800; color: #F1F5F9; background: transparent;")

        lbl_ver = QLabel("Versión 1.0.2  ·  Python 3.10+  ·  PySide6")
        lbl_ver.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl_ver.setStyleSheet(
            "font-size: 9pt; color: #94A3B8; background: transparent;")

        lbl_entidad = QLabel("SUNARP — Superintendencia Nacional de Registro Públicos")
        lbl_entidad.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        lbl_entidad.setStyleSheet(
            f"font-size: 9.5pt; font-weight: 700; color: {C['accent2']}; background: transparent;")

        hdr_lay.addWidget(lbl_icon)
        hdr_lay.addWidget(lbl_title)
        hdr_lay.addSpacing(4)
        hdr_lay.addWidget(lbl_ver)
        hdr_lay.addWidget(lbl_entidad)
        lay.addWidget(hdr)

        # CUERPO SCROLL
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        body = QWidget()
        body.setStyleSheet(f"background: {C['bg']};")
        body_lay = QVBoxLayout(body)
        body_lay.setSpacing(14)
        body_lay.setContentsMargins(28, 22, 28, 22)

        # TÍTULO SECCIÓN AUTORES
        lbl_sec = QLabel("👥  EQUIPO DE DESARROLLO")
        lbl_sec.setStyleSheet(
            f"font-size: 8.5pt; font-weight: 800; color: {C['accent']};"
            "letter-spacing: 1.5px; padding: 2px 0 6px 0;")
        body_lay.addWidget(lbl_sec)

        # DATOS DE LOS 3 AUTORES
        autores = [
            {
                "nombre": "Ing. H Orellana, Renzo",
                "cargo":  "Practicante",
                "email":  "Email",
                "area":   "Catastro - SUNARP",
            },
        ]

        for autor in autores:
            card = QFrame()
            card.setStyleSheet(f"""
                QFrame {{
                    background: {C['panel']};
                    border: 1px solid {C['border']};
                    border-left: 4px solid {C['accent']};
                    border-radius: 10px;
                    padding: 0px;
                }}
            """)
            card_lay = QHBoxLayout(card)
            card_lay.setContentsMargins(16, 14, 16, 14)
            card_lay.setSpacing(14)

            # Icono persona
            ico = QLabel("👤")
            ico.setStyleSheet(
                f"font-size: 28pt; background: {C['panel2']};"
                "border-radius: 24px; padding: 6px 10px;"
                f"border: 1px solid {C['border']};")
            ico.setFixedSize(56, 56)
            ico.setAlignment(Qt.AlignmentFlag.AlignCenter)

            # Texto del autor
            info_lay = QVBoxLayout()
            info_lay.setSpacing(2)

            lbl_nombre = QLabel(autor["nombre"])
            lbl_nombre.setStyleSheet(
                f"font-size: 10.5pt; font-weight: 800; color: {C['text']};")

            lbl_cargo = QLabel(autor["cargo"])
            lbl_cargo.setStyleSheet(
                f"font-size: 9pt; font-weight: 600; color: {C['accent2']};")

            lbl_area = QLabel(f"📂  {autor['area']}")
            lbl_area.setStyleSheet(
                f"font-size: 8.5pt; color: {C['text_dim']};")

            lbl_email = QLabel(f"✉  {autor['email']}")
            lbl_email.setStyleSheet(
                f"font-size: 8.5pt; color: {C['accent']}; font-style: italic;")
            lbl_email.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)

            info_lay.addWidget(lbl_nombre)
            info_lay.addWidget(lbl_cargo)
            info_lay.addWidget(lbl_area)
            info_lay.addWidget(lbl_email)

            card_lay.addWidget(ico)
            card_lay.addLayout(info_lay)
            body_lay.addWidget(card)

        # SEPARADOR
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C['border']}; margin: 4px 0;")
        body_lay.addWidget(sep)

        # INFO TÉCNICA
        lbl_tec = QLabel("⚙  INFORMACIÓN TÉCNICA")
        lbl_tec.setStyleSheet(
            f"font-size: 8.5pt; font-weight: 800; color: {C['accent']};"
            "letter-spacing: 1.5px; padding: 2px 0 6px 0;")
        body_lay.addWidget(lbl_tec)

        info_frame = QFrame()
        info_frame.setStyleSheet(f"""
            QFrame {{
                background: {C['panel']};
                border: 1px solid {C['border']};
                border-radius: 10px;
            }}
        """)
        info_lay2 = QVBoxLayout(info_frame)
        info_lay2.setContentsMargins(16, 12, 16, 12)
        info_lay2.setSpacing(4)

        tecnica = [
            ("🐍 Entorno",    "Python 3.10+  ·  PySide6"),
            ("📦 Librerías",  "geopandas · shapely · fiona · pyproj · openpyxl · matplotlib"),
            ("🗺 Proyecciones","UTM WGS84 18S · PSAD56 18S · WGS84 17S · WGS84 19S"),
            ("📐 Módulos",    "Polígonos desde Excel · Círculo configurable · Informe HTML"),
            ("📍 Ubicación",  "Ayacucho, Perú"),
        ]
        for etiq, val in tecnica:
            fila = QHBoxLayout()
            fila.setSpacing(8)
            le = QLabel(etiq)
            le.setFixedWidth(110)
            le.setStyleSheet(
                f"font-size: 8.5pt; font-weight: 700; color: {C['text_dim']};")
            lv = QLabel(val)
            lv.setStyleSheet(f"font-size: 8.5pt; color: {C['text']};")
            lv.setWordWrap(True)
            fila.addWidget(le)
            fila.addWidget(lv, stretch=1)
            info_lay2.addLayout(fila)

        body_lay.addWidget(info_frame)
        body_lay.addStretch()

        scroll.setWidget(body)
        lay.addWidget(scroll, stretch=1)

        # BOTÓN CERRAR
        btn_lay = QHBoxLayout()
        btn_lay.setContentsMargins(20, 10, 20, 14)
        btn_lay.addStretch()
        btn_ok = QPushButton("✔  Cerrar")
        btn_ok.setFixedWidth(120)
        btn_ok.setMinimumHeight(36)
        btn_ok.clicked.connect(self.accept)
        btn_lay.addWidget(btn_ok)
        lay.addLayout(btn_lay)


