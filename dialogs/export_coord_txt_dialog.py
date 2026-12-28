# -*- coding: utf-8 -*-
"""
dialogs/export_coord_txt_dialog.py
Diálogo moderno de confirmación para exportar las coordenadas de la hoja
Coord" del Excel verificado a un archivo .txt.
• Muestra la carpeta de destino y el nombre de archivo (precargados desde
la interfaz principal del panel: «Carpeta de salida» y «Nombre base»).
• Permite que el usuario revise / ajuste los valores antes de confirmar.
• Botones Aceptar / Cancelar consistentes con el tema oscuro de Suite GIS.
"""
from __future__ import annotations
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QLineEdit, QFileDialog, QWidget, QSizePolicy,
)

try:
    from config.colors import C
except Exception:
    C = {
        "panel":     "#1A2535",
        "panel2":    "#1E2D40",
        "input":     "#141F2E",
        "accent":    "#3B82F6",
        "accent2":   "#10B981",
        "danger":    "#EF4444",
        "warn":      "#F59E0B",
        "success":   "#22C55E",
        "text":      "#F1F5F9",
        "text_dim":  "#94A3B8",
        "text_muted":"#64748B",
        "border":    "#2D3F55",
    }

try:
    from core.scaling import sc, scf
except Exception:
    def sc(v): return int(v)
    def scf(v): return float(v)


class ExportCoordTxtDialog(QDialog):
    """Diálogo de confirmación previo a la exportación TXT de coordenadas."""

    def __init__(self,
                 parent: Optional[QWidget] = None,
                 default_folder: str = "",
                 default_basename: str = "PLANO01"):
        super().__init__(parent)
        self._accepted_path: Optional[str] = None

        self.setWindowTitle("Exportar coordenadas a TXT")
        self.setModal(True)
        self.setMinimumWidth(sc(520))
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)

        # Normalizar nombre base (sin extensión)
        base = (default_basename or "PLANO01").strip()
        if base.lower().endswith(".txt"):
            base = base[:-4]
        if base.lower().endswith(".shp"):
            base = base[:-4]
        self._default_folder = default_folder or os.path.expanduser("~")
        self._default_basename = base or "PLANO01"

        self._apply_root_style()
        self._build_ui()

    # Estilo
    def _apply_root_style(self):
        self.setStyleSheet(f"""
            QDialog {{
                background: {C.get('panel', '#1A2535')};
                border: 1px solid {C.get('border', '#2D3F55')};
                border-radius: 10px;
            }}
            QLabel {{
                color: {C.get('text', '#F1F5F9')};
                background: transparent;
            }}
            QLineEdit {{
                background: {C.get('input', '#141F2E')};
                color: {C.get('text', '#F1F5F9')};
                border: 1px solid {C.get('border', '#2D3F55')};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: {scf(9.5)}pt;
            }}
            QLineEdit:focus {{
                border: 1px solid {C.get('accent', '#3B82F6')};
            }}
        """)

    # UI
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        header = QFrame()
        accent = C.get("accent", "#3B82F6")
        header.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                    stop:0 {C.get('panel2', '#1E2D40')},
                    stop:1 {C.get('panel', '#1A2535')});
                border: none;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
                border-bottom: 1px solid {C.get('border', '#2D3F55')};
            }}
        """)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(sc(16), sc(12), sc(16), sc(12))
        hl.setSpacing(sc(12))

        icon_lbl = QLabel("📤")
        icon_lbl.setStyleSheet(
            f"color:{accent}; font-size:{scf(22)}pt; font-weight:800; background:transparent;")
        icon_lbl.setFixedWidth(sc(34))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(icon_lbl)

        title_lbl = QLabel("Exportar coordenadas a TXT")
        title_lbl.setStyleSheet(
            f"color:{accent}; font-size:{scf(11.5)}pt; font-weight:800; background:transparent;")
        hl.addWidget(title_lbl, stretch=1)

        outer.addWidget(header)

        # Body
        body = QFrame()
        body.setStyleSheet(f"QFrame {{ background:{C.get('panel','#1A2535')}; border:none; }}")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(sc(20), sc(16), sc(20), sc(14))
        bl.setSpacing(sc(10))

        msg = QLabel(
            "Se exportarán las coordenadas de la hoja <b>Coord</b> al archivo "
            "indicado. Revise la ubicación y el nombre antes de continuar."
        )
        msg.setWordWrap(True)
        msg.setStyleSheet(f"color:{C.get('text','#F1F5F9')}; font-size:{scf(9.5)}pt;")
        bl.addWidget(msg)

        # — Carpeta —
        lbl_folder = QLabel("Carpeta de destino:")
        lbl_folder.setStyleSheet(
            f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(8.5)}pt; font-weight:600;")
        bl.addWidget(lbl_folder)

        row_f = QHBoxLayout()
        row_f.setSpacing(sc(6))
        self.folder_le = QLineEdit(self._default_folder)
        self.folder_le.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row_f.addWidget(self.folder_le, stretch=1)

        btn_browse = QPushButton("📁  Examinar")
        btn_browse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_browse.setStyleSheet(self._btn_style("accent"))
        btn_browse.clicked.connect(self._browse_folder)
        row_f.addWidget(btn_browse)
        bl.addLayout(row_f)

        # — Nombre de archivo —
        lbl_name = QLabel("Nombre del archivo:")
        lbl_name.setStyleSheet(
            f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(8.5)}pt; font-weight:600;")
        bl.addWidget(lbl_name)

        row_n = QHBoxLayout()
        row_n.setSpacing(sc(6))
        self.name_le = QLineEdit(self._default_basename)
        self.name_le.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row_n.addWidget(self.name_le, stretch=1)

        ext_lbl = QLabel(".txt")
        ext_lbl.setStyleSheet(
            f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(10)}pt; "
            "font-weight:700; padding-right:6px;")
        row_n.addWidget(ext_lbl)
        bl.addLayout(row_n)

        # — Preview de ruta final —
        self.preview_lbl = QLabel("")
        self.preview_lbl.setWordWrap(True)
        self.preview_lbl.setStyleSheet(
            f"color:{C.get('text_muted','#64748B')}; font-size:{scf(8.5)}pt; "
            "font-family: Consolas, monospace; padding-top:4px;")
        bl.addWidget(self.preview_lbl)

        self.folder_le.textChanged.connect(self._update_preview)
        self.name_le.textChanged.connect(self._update_preview)
        self._update_preview()

        outer.addWidget(body, stretch=1)

        # Botones
        btn_bar = QFrame()
        btn_bar.setStyleSheet(f"""
            QFrame {{
                background: {C.get('panel2', '#1E2D40')};
                border: none;
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
                border-top: 1px solid {C.get('border', '#2D3F55')};
            }}
        """)
        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(sc(14), sc(10), sc(14), sc(10))
        bbl.setSpacing(sc(8))
        bbl.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cancel.setStyleSheet(self._btn_style("cancel"))
        btn_cancel.setMinimumHeight(sc(32))
        btn_cancel.setMinimumWidth(sc(110))
        btn_cancel.clicked.connect(self.reject)
        bbl.addWidget(btn_cancel)

        btn_ok = QPushButton("Aceptar")
        btn_ok.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ok.setStyleSheet(self._btn_style("ok"))
        btn_ok.setMinimumHeight(sc(32))
        btn_ok.setMinimumWidth(sc(110))
        btn_ok.setDefault(True)
        btn_ok.setAutoDefault(True)
        btn_ok.clicked.connect(self._on_accept)
        bbl.addWidget(btn_ok)

        outer.addWidget(btn_bar)

    def _btn_style(self, role: str) -> str:
        roles = {
            "ok":     (C.get("accent2","#10B981"), "#FFFFFF", C.get("success","#22C55E")),
            "accent": (C.get("accent","#3B82F6"),  "#FFFFFF", "#2563EB"),
            "cancel": (C.get("input","#141F2E"),
                       C.get("text","#F1F5F9"),
                       C.get("border","#2D3F55")),
        }
        bg, fg, hover = roles.get(role, roles["cancel"])
        return f"""
            QPushButton {{
                background:{bg};
                color:{fg};
                border:1px solid {C.get('border', '#2D3F55')};
                border-radius:6px;
                padding:6px 16px;
                font-size:{scf(9.5)}pt;
                font-weight:700;
            }}
            QPushButton:hover  {{ background:{hover}; }}
            QPushButton:pressed{{ background:{bg};   padding-top:7px; }}
            QPushButton:focus  {{ outline:none; border:1px solid {C.get('accent', '#3B82F6')}; }}
        """

    # Helpers
    def _browse_folder(self):
        start = self.folder_le.text().strip() or self._default_folder
        if not os.path.isdir(start):
            start = os.path.expanduser("~")
        p = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta", start)
        if p:
            self.folder_le.setText(p)

    def _compose_path(self) -> str:
        folder = self.folder_le.text().strip() or self._default_folder
        name = self.name_le.text().strip() or self._default_basename
        if name.lower().endswith(".txt"):
            name = name[:-4]
        return os.path.join(folder, name + ".txt")

    def _update_preview(self):
        self.preview_lbl.setText(f"➜  {self._compose_path()}")

    def _on_accept(self):
        from dialogs.styled_messagebox import StyledMessageBox

        folder = self.folder_le.text().strip()
        name = self.name_le.text().strip()

        if not folder:
            StyledMessageBox.warning(self, "Carpeta inválida",
                "Debe indicar una carpeta de destino.")
            return
        if not os.path.isdir(folder):
            # Intentar crear
            try:
                os.makedirs(folder, exist_ok=True)
            except Exception as e:
                StyledMessageBox.error(self, "Carpeta inválida",
                    f"No se puede usar la carpeta indicada:\n{e}")
                return
        if not name:
            StyledMessageBox.warning(self, "Nombre inválido",
                "Debe indicar un nombre de archivo.")
            return

        # Caracteres prohibidos básicos
        invalid = '<>:"/\\|?*'
        if any(c in name for c in invalid):
            StyledMessageBox.warning(self, "Nombre inválido",
                f"El nombre contiene caracteres no permitidos: {invalid}")
            return

        self._accepted_path = self._compose_path()
        self.accept()

    # API pública
    @property
    def accepted_path(self) -> Optional[str]:
        return self._accepted_path

    @classmethod
    def ask(cls, parent, default_folder: str, default_basename: str) -> Optional[str]:
        """Muestra el diálogo y devuelve la ruta final o None si se canceló."""
        dlg = cls(parent, default_folder=default_folder,
                  default_basename=default_basename)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            return dlg.accepted_path
        return None
