# -*- coding: utf-8 -*-
import math
import os
import sys
import subprocess
from PySide6.QtCore import Qt, Signal
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                                QGroupBox, QFrame, QLabel, QLineEdit, QComboBox,
                                QPushButton, QFileDialog, QMessageBox,
                                QProgressBar, QSizePolicy)
from config.colors import C, CRS_MAP, _PREFS, save_pref
from widgets.crs_cascade import CrsCascadeSelector
from core.styles import _set_pointer, _add_tooltip
from core.scaling import sc, scf, is_compact
from core.utils import slugify, coord_float, ts_full
from widgets.log_widget import LogWidget
from widgets.overlay_log import OverlayLog
from workers.circulo import WorkerCirculo


class PanelCirculo(QWidget):
    status_msg = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker   = None
        self._last_dir = os.path.expanduser("~")
        self._compact = is_compact()
        self._build()
        _saved_folder = _PREFS.get("output_folder", "")
        if _saved_folder and os.path.isdir(_saved_folder):
            self.folder_le.setText(_saved_folder)
            self._last_dir = _saved_folder

    def _build(self):
        root = QVBoxLayout(self)
        spacing = sc(6) if self._compact else sc(10)
        m_v = sc(8) if self._compact else sc(12)
        m_h = sc(10) if self._compact else sc(14)
        root.setSpacing(spacing)
        root.setContentsMargins(m_h, m_v, m_h, m_v)

        # Encabezado (compacto vs normal)
        self._build_header(root)

        # Parámetros
        grp = QGroupBox("📌  Parámetros del círculo")
        grid = QGridLayout(grp)
        grid.setSpacing(sc(7) if self._compact else sc(9))
        m_top = sc(10) if self._compact else sc(16)
        grid.setContentsMargins(sc(12), m_top, sc(12), sc(10))

        def lbl_(t):
            l = QLabel(t)
            l.setStyleSheet(f"color: {C['text_dim']}; font-size: {scf(9)}pt; font-weight: 600;")
            return l

        self.east_le  = QLineEdit()
        self.east_le.setPlaceholderText("Ej: 600500.0000")
        self.east_le.setMinimumHeight(sc(23))
        self.east_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        _add_tooltip(self.east_le, "Coordenada Este (X) del centro del círculo en metros UTM\nEj: 600500.0000")

        self.north_le = QLineEdit()
        self.north_le.setPlaceholderText("Ej: 8562500.0000")
        self.north_le.setMinimumHeight(sc(23))
        self.north_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        _add_tooltip(self.north_le, "Coordenada Norte (Y) del centro del círculo en metros UTM\nEj: 8562500.0000")

        self.radio_le = QLineEdit("0.25")
        self.radio_le.setToolTip("Radio del círculo en metros.\n0.25 m = diámetro 0.5 m")
        self.radio_le.setMinimumHeight(sc(23))
        self.radio_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.crs_cb = CrsCascadeSelector()
        self.crs_cb.setMinimumHeight(sc(23))
        self.crs_cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.crs_cb.currentTextChanged.connect(self._update_name_by_crs)
        _set_pointer(self.crs_cb)
        _add_tooltip(self.crs_cb, "Sistema de referencia de coordenadas (CRS/SRS)\nSeleccione el sistema usado en sus datos UTM")

        self.folder_le = QLineEdit()
        self.folder_le.setPlaceholderText("Carpeta de salida…")
        self.folder_le.setMinimumHeight(sc(23))
        self.folder_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        btn_folder = QPushButton("📁  Carpeta")
        btn_folder.setObjectName("btn_accent2")
        btn_folder.setFixedWidth(sc(115))
        btn_folder.clicked.connect(self._browse_folder)
        _set_pointer(btn_folder)
        _add_tooltip(btn_folder, "Seleccionar carpeta donde se guardará el shapefile del círculo")

        self.name_le = QLineEdit("OF_W84")
        self.name_le.setMinimumHeight(sc(23))
        self.name_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        grid.addWidget(lbl_("Coordenada Este (X):"),    0, 0)
        grid.addWidget(self.east_le,  0, 1, 1, 2)
        grid.addWidget(lbl_("Coordenada Norte (Y):"),   1, 0)
        grid.addWidget(self.north_le, 1, 1, 1, 2)
        grid.addWidget(lbl_("Radio (m):"),               2, 0)
        grid.addWidget(self.radio_le, 2, 1)
        info = QLabel("  ← 0.25 m = diámetro 0.5 m")
        info.setStyleSheet(f"color:{C['text_muted']}; font-size:{scf(8.5)}pt; font-style:italic;")
        grid.addWidget(info, 2, 2)
        grid.addWidget(lbl_("Sistema de coordenadas:"), 3, 0)
        grid.addWidget(self.crs_cb, 3, 1, 1, 2)
        grid.addWidget(lbl_("Carpeta de salida:"),       4, 0)
        grid.addWidget(self.folder_le, 4, 1)
        grid.addWidget(btn_folder, 4, 2)
        grid.addWidget(lbl_("Nombre base (.shp):"),      5, 0)
        grid.addWidget(self.name_le, 5, 1, 1, 2)
        root.addWidget(grp)

        # Métricas teóricas (botón colapsable)
        self.btn_metrics = QPushButton()
        self.btn_metrics.setText("  Ver más ...   ▼")
        self.btn_metrics.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_metrics.setCheckable(True)
        self.btn_metrics.setChecked(False)
        self.btn_metrics.setToolTip("Haga clic para mostrar/ocultar las métricas teóricas del círculo")
        self.btn_metrics.setStyleSheet(self._metrics_btn_style())
        root.addWidget(self.btn_metrics)

        self.metrics_content = QWidget()
        self.metrics_content.setVisible(False)
        self.metrics_content.setStyleSheet(self._metrics_panel_style())
        layout_content = QVBoxLayout(self.metrics_content)
        layout_content.setContentsMargins(sc(12), sc(16), sc(12), sc(12))
        layout_content.setSpacing(sc(10))

        hmet = QHBoxLayout()
        hmet.setSpacing(sc(20))
        self.lbl_area  = QLabel("Área  ≈  0.196350 m²")
        self.lbl_perim = QLabel("Perím ≈  1.570796 m")
        self.lbl_diam  = QLabel("Diám  =  0.500000 m")

        for l in (self.lbl_area, self.lbl_perim, self.lbl_diam):
            l.setObjectName("metric_label")
            frame = QFrame()
            frame.setObjectName("card_frame")
            fl = QHBoxLayout(frame)
            fl.setContentsMargins(sc(14), sc(8), sc(14), sc(8))
            fl.addWidget(l)
            hmet.addWidget(frame)

        hmet.addStretch()
        layout_content.addLayout(hmet)

        btn_ocultar = QPushButton("  ▲  Ocultar  ")
        btn_ocultar.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ocultar.setStyleSheet(self._hide_btn_style())
        btn_ocultar.clicked.connect(self._hide_metrics)
        layout_content.addWidget(btn_ocultar, alignment=Qt.AlignmentFlag.AlignCenter)

        root.addWidget(self.metrics_content)

        def toggle_metrics(checked):
            self.metrics_content.setVisible(checked)
            if checked:
                self.btn_metrics.setText("  📐  Métricas teóricas calculadas en tiempo real   ▲")
            else:
                self.btn_metrics.setText("  Ver más ...   ▼")
        self.btn_metrics.toggled.connect(toggle_metrics)

        self.radio_le.textChanged.connect(self._update_metrics)

        # Botones
        hbtn = QHBoxLayout()
        hbtn.setSpacing(sc(8))
        btn_h = sc(34) if self._compact else sc(38)

        self.btn_generar = QPushButton("⭕  GENERAR CÍRCULO")
        self.btn_generar.setObjectName("btn_accent2")
        self.btn_generar.setMinimumHeight(btn_h)
        self.btn_generar.clicked.connect(self._generar)
        _set_pointer(self.btn_generar)
        _add_tooltip(self.btn_generar, "Genera un shapefile circular de alta precisión\nusando los parámetros actuales.")

        btn_limpiar = QPushButton("🗑  LIMPIAR")
        btn_limpiar.setObjectName("btn_danger")
        btn_limpiar.setMinimumHeight(btn_h)
        btn_limpiar.clicked.connect(self._limpiar)
        _set_pointer(btn_limpiar)
        _add_tooltip(btn_limpiar, "Limpiar todos los campos del círculo y reiniciar")

        btn_abrir = QPushButton("📂  Ver carpeta")
        btn_abrir.setObjectName("btn_dark")
        btn_abrir.setMinimumHeight(btn_h)
        btn_abrir.clicked.connect(self._abrir_carpeta)
        _set_pointer(btn_abrir)
        _add_tooltip(btn_abrir, "Abrir la carpeta de salida en el explorador de archivos")

        for b in (self.btn_generar, btn_limpiar, btn_abrir):
            hbtn.addWidget(b)
        hbtn.addStretch()
        root.addLayout(hbtn)

        self.pbar = QProgressBar()
        self.pbar.setValue(0)
        root.addWidget(self.pbar)

        # Espacio flexible y barra del log
        root.addStretch(1)
        self._build_log_toggle_bar(root)

        # Log overlay
        self.log = LogWidget()
        self.overlay_log = OverlayLog(self, self.log)
        self.overlay_log.visibility_changed.connect(self._on_overlay_changed)

    def _build_header(self, root):
        hdr = QFrame()
        hdr.setObjectName("main_header")
        hdr_lay = QHBoxLayout(hdr)
        if self._compact:
            hdr_lay.setContentsMargins(sc(12), sc(4), sc(12), sc(4))
            icon_lbl = QLabel("⭕")
            icon_lbl.setStyleSheet(f"font-size: {scf(14)}pt;")
            t1 = QLabel("GENERADOR DE CÍRCULO")
            t1.setStyleSheet(
                f"color:{C['accent2']}; font-weight:800; font-size:{scf(11)}pt;"
                " letter-spacing:0.3px;"
            )
            hdr_lay.addWidget(icon_lbl)
            hdr_lay.addSpacing(sc(6))
            hdr_lay.addWidget(t1)
            hdr_lay.addStretch()
        else:
            hdr_lay.setContentsMargins(sc(16), sc(10), sc(16), sc(10))
            icon_lbl = QLabel("⭕")
            icon_lbl.setStyleSheet(f"font-size: {scf(22)}pt;")
            txt_lbl = QVBoxLayout()
            t1 = QLabel("GENERADOR DE CÍRCULO")
            t1.setObjectName("subtitle_label")
            t2 = QLabel("Genera un polígono circular georeferenciado y con coordenadas UTM")
            t2.setStyleSheet(f"color: {C['text_dim']}; font-size: {scf(8.5)}pt;")
            txt_lbl.addWidget(t1)
            txt_lbl.addWidget(t2)
            hdr_lay.addWidget(icon_lbl)
            hdr_lay.addSpacing(sc(8))
            hdr_lay.addLayout(txt_lbl)
            hdr_lay.addStretch()
        root.addWidget(hdr)

    def _build_log_toggle_bar(self, root):
        bar = QFrame()
        bar.setFixedHeight(sc(40))
        bar.setStyleSheet(
            f"background:{C['panel2']};"
            f" border-top:1px solid {C['border']};"
            f" border-radius:{sc(6)}px;"
        )
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(sc(10), sc(4), sc(10), sc(4))
        lay.setSpacing(sc(8))

        ico = QLabel("📋")
        ico.setStyleSheet(f"font-size:{scf(11)}pt; background:transparent;")
        lbl = QLabel("Registro de actividad")
        lbl.setStyleSheet(
            f"color:{C['text_dim']}; font-weight:700;"
            f" font-size:{scf(9)}pt; background:transparent;"
        )
        self.lbl_log_count = QLabel("(oculto)")
        self.lbl_log_count.setStyleSheet(
            f"color:{C['text_muted']}; font-size:{scf(8)}pt;"
            " background:transparent; font-style:italic;"
        )
        self.btn_toggle_log = QPushButton("▲  Mostrar registro")
        self.btn_toggle_log.setObjectName("btn_dark")
        self.btn_toggle_log.setFixedHeight(sc(28))
        self.btn_toggle_log.setFixedWidth(sc(180))
        self.btn_toggle_log.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_log.clicked.connect(self._toggle_log)
        _add_tooltip(self.btn_toggle_log,
            "Mostrar / ocultar el panel de registro de actividad.\n"
            "Aparece flotante en la parte inferior.")

        lay.addWidget(ico)
        lay.addWidget(lbl)
        lay.addWidget(self.lbl_log_count)
        lay.addStretch()
        lay.addWidget(self.btn_toggle_log)
        root.addWidget(bar)

    def _toggle_log(self):
        self.overlay_log.toggle()

    def _on_overlay_changed(self, visible: bool):
        if visible:
            self.btn_toggle_log.setText("▼  Ocultar registro")
            self.lbl_log_count.setText("(visible)")
        else:
            self.btn_toggle_log.setText("▲  Mostrar registro")
            self.lbl_log_count.setText("(oculto)")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "overlay_log"):
            self.overlay_log.reposition()

    # Estilos compactos
    def _metrics_btn_style(self):
        return f"""
            QPushButton {{
                background-color: {C['panel']};
                border: 1px solid {C['border']};
                border-radius: {sc(8)}px;
                text-align: left;
                padding: {sc(6)}px {sc(12)}px;
                font-weight: bold;
                font-size: {scf(9.5)}pt;
                color: {C['accent']};
            }}
            QPushButton:hover {{ background-color: {C['border2']}; }}
            QPushButton:checked {{
                background-color: {C['panel2']};
                border-bottom-left-radius: 0;
                border-bottom-right-radius: 0;
            }}
        """

    def _metrics_panel_style(self):
        return f"""
            QWidget {{
                background: {C['panel']};
                border: 1px solid {C['border']};
                border-top: none;
                border-bottom-left-radius: {sc(8)}px;
                border-bottom-right-radius: {sc(8)}px;
                padding: {sc(12)}px {sc(8)}px {sc(8)}px {sc(8)}px;
            }}
        """

    def _hide_btn_style(self):
        return f"""
            QPushButton {{
                background-color: {C['border']};
                border-radius: {sc(6)}px;
                padding: {sc(4)}px {sc(12)}px;
                font-size: {scf(8.5)}pt;
                color: {C['text']};
            }}
            QPushButton:hover {{ background-color: {C['accent']}; color: white; }}
        """

    def _update_metrics(self, txt):
        try:
            r = float(txt.replace(",", "."))
            a = math.pi * r * r
            p = 2 * math.pi * r
            self.lbl_area.setText(f"Área  ≈  {a:.6f} m²")
            self.lbl_perim.setText(f"Perím ≈  {p:.6f} m")
            self.lbl_diam.setText(f"Diám  =  {r*2:.6f} m")
        except ValueError:
            pass

    def _hide_metrics(self):
        self.btn_metrics.setChecked(False)

    def _update_name_by_crs(self, crs_text: str):
        if "WGS84" in crs_text:
            self.name_le.setText("OF_W84")
        elif "PSAD56" in crs_text:
            self.name_le.setText("OF_P56")

    def _browse_folder(self):
        start_dir = self.folder_le.text().strip() or self._last_dir
        p = QFileDialog.getExistingDirectory(self, "Carpeta de salida", start_dir)
        if p:
            self.folder_le.setText(p)
            self._last_dir = p
            save_pref("output_folder", p)

    def _limpiar(self):
        self.east_le.clear()
        self.north_le.clear()
        self.radio_le.setText("0.25")
        self._update_name_by_crs(self.crs_cb.currentText())
        self.pbar.setValue(0)
        self.log.clear_log()
        self.status_msg.emit("Campos del círculo reiniciados")

    def _abrir_carpeta(self):
        p = self.folder_le.text().strip()
        if p and os.path.isdir(p):
            if sys.platform == "win32":
                os.startfile(p)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])

    def _generar(self):
        try:
            east  = coord_float(self.east_le.text())
            north = coord_float(self.north_le.text())
            radio = coord_float(self.radio_le.text())
            if radio <= 0:
                raise ValueError("Radio debe ser mayor que 0")
        except ValueError as e:
            StyledMessageBox.warning(self, "Datos inválidos",
                f"Revise las coordenadas y el radio.\n{e}")
            return
        fd  = self.folder_le.text().strip()
        bn  = slugify(self.name_le.text().strip()) or "circulo"
        crs = self.crs_cb.currentText()
        if not fd or not os.path.isdir(fd):
            StyledMessageBox.warning(self, "Carpeta inválida",
                "Seleccione una carpeta de salida válida.")
            return

        # Auto-mostrar log
        if not self.overlay_log.isVisible():
            self.overlay_log.show_overlay()

        self.pbar.setValue(0)
        self.log.clear_log()
        self.log.title("GENERAR CÍRCULO")
        self.log.info(f"Fecha/hora : {ts_full()}")
        self.status_msg.emit("⏳ Generando círculo…")
        self.btn_generar.setEnabled(False)

        self._worker = WorkerCirculo(east, north, crs, fd, bn, radio)
        self._worker.log_signal.connect(self._dispatch_log)
        self._worker.progress.connect(self.pbar.setValue)
        self._worker.finished_sig.connect(self._on_done)
        self._worker.start()

    def _dispatch_log(self, msg: str, tag: str):
        if tag == "summary_signal":
            self.log.title(msg)
        elif tag == "data":
            self.log.data(msg)
        elif tag == "file":
            self.log.file_log(msg)
        elif tag == "folder":
            self.log.folder_log(msg)
        else:
            self.log.lm(msg, tag)

    def _on_done(self, ok, path):
        self.btn_generar.setEnabled(True)
        if ok:
            self.status_msg.emit("✅ Círculo generado correctamente")
            StyledMessageBox.information(self, "✅  Círculo generado",
                f"Archivo shapefile creado:\n{path}")
        else:
            self.status_msg.emit("❌ Error al generar el círculo")

    def update_theme(self):
        self.btn_metrics.setStyleSheet(self._metrics_btn_style())
        self.metrics_content.setStyleSheet(self._metrics_panel_style())
        btn_ocultar = self.metrics_content.findChild(QPushButton)
        if btn_ocultar:
            btn_ocultar.setStyleSheet(self._hide_btn_style())
        if hasattr(self, "overlay_log"):
            self.overlay_log.update_theme()
            
            