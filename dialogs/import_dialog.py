# -*- coding: utf-8 -*-
"""
dialogs/import_dialog.py
Diálogo personalizado y tematizado para importar polígonos en la pestaña
Revisión.
Soporta:
• Shapefile (.shp)  — requiere los archivos asociados (.dbf, .shx, .prj)
• GeoPackage (.gpkg) — puede contener múltiples capas
• GeoJSON (.geojson, .json)
"""
from __future__ import annotations
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui  import QCursor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QGroupBox, QCheckBox,
)

try:
    from config.colors import C
except Exception:
    C = {"panel":"#1A2535","panel2":"#1E2D40","input":"#141F2E",
         "accent":"#3B82F6","accent2":"#10B981","text":"#F1F5F9",
         "text_dim":"#94A3B8","text_muted":"#64748B","border":"#2D3F55"}
try:
    from core.scaling import sc, scf
except Exception:
    def sc(v): return int(v)
    def scf(v): return float(v)


_FORMATS = [
    ("shp",     "Shapefile (.shp)",          ["*.shp"],
     "Formato ESRI clásico. Seleccione los 5 componentes: .shp, .dbf, .shx, .prj, .cpg."),
    ("gpkg",    "GeoPackage (.gpkg)",        ["*.gpkg"],
     "Base de datos espacial portable (SQLite). Puede contener varias capas."),
    ("geojson", "GeoJSON (.geojson, .json)", ["*.geojson", "*.json"],
     "Formato JSON estándar para web. Conserva CRS opcionalmente."),
]
_FORMAT_BY_ID = {f[0]: f for f in _FORMATS}


def _btn_style(role: str = "accent") -> str:
    base = {
        "accent":  (C.get("accent","#3B82F6"),  "#FFFFFF", "#2563EB"),
        "success": (C.get("accent2","#10B981"), "#FFFFFF", "#16A34A"),
        "cancel":  (C.get("input","#141F2E"),
                    C.get("text","#F1F5F9"),
                    C.get("border","#2D3F55")),
        "neutral": (C.get("panel2","#1E2D40"),
                    C.get("text","#F1F5F9"),
                    C.get("border","#2D3F55")),
    }
    bg, fg, hover = base.get(role, base["neutral"])
    return f"""
        QPushButton {{
            background:{bg}; color:{fg};
            border:1px solid {C.get('border','#2D3F55')};
            border-radius:6px; padding:7px 16px;
            font-size:{scf(9.5)}pt; font-weight:700;
        }}
        QPushButton:hover  {{ background:{hover}; }}
        QPushButton:pressed{{ padding-top:8px; }}
    """


class ImportDialog(QDialog):
    """Diálogo modal para configurar la importación."""

    def __init__(self,
                 parent=None,
                 default_format: str = "shp",
                 default_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("📥  Importar capa")
        self.setMinimumWidth(sc(560))
        self.setModal(True)

        self._default_dir = default_dir or os.path.expanduser("~")
        self._result: Optional[dict] = None
        self._shp_paths: list = []    # rutas completas de los archivos seleccionados (.shp, .dbf…)
        self._shp_dir: str  = ""      # directorio del último shapefile explorado

        self._apply_style()
        self._build(default_format)

    def _apply_style(self):
        self.setStyleSheet(f"""
            QDialog {{ background: {C.get('panel','#1A2535')}; }}
            QLabel  {{ color: {C.get('text','#F1F5F9')}; background:transparent; }}
            QLineEdit, QComboBox {{
                background: {C.get('input','#141F2E')};
                color: {C.get('text','#F1F5F9')};
                border: 1px solid {C.get('border','#2D3F55')};
                border-radius: 5px; padding: 5px 8px;
                selection-background-color: {C.get('accent','#3B82F6')};
            }}
            QComboBox::drop-down {{ width: 22px; border:none; }}
            QComboBox QAbstractItemView {{
                background: {C.get('panel2','#1E2D40')};
                color: {C.get('text','#F1F5F9')};
                border: 1px solid {C.get('border','#2D3F55')};
                selection-background-color: {C.get('accent','#3B82F6')};
            }}
            QGroupBox {{
                color: {C.get('text','#F1F5F9')}; font-weight:700;
                border: 1px solid {C.get('border','#2D3F55')};
                border-radius: 7px; margin-top: 10px; padding-top: 12px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin; left: 10px; padding: 0 6px;
                color: {C.get('accent','#3B82F6')};
            }}
            QCheckBox {{ color: {C.get('text','#F1F5F9')}; spacing: 8px; padding: 4px 0; }}
        """)

    def _build(self, default_format: str):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(sc(18), sc(16), sc(18), sc(14))
        outer.setSpacing(sc(10))

        hdr = QLabel("📥  Importar geometrías")
        hdr.setStyleSheet(
            f"color:{C.get('accent','#3B82F6')}; font-size:{scf(13)}pt; font-weight:800;")
        outer.addWidget(hdr)
        sub = QLabel("Seleccione el formato de origen y el archivo a importar.")
        sub.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(9)}pt;")
        outer.addWidget(sub)
        outer.addSpacing(sc(4))

        # Formato
        grp_fmt = QGroupBox("Formato de origen")
        gl = QGridLayout(grp_fmt)
        gl.setContentsMargins(sc(12), sc(14), sc(12), sc(10))
        gl.setSpacing(sc(8))
        self.cb_format = QComboBox()
        for fid, label, _ext, _desc in _FORMATS:
            self.cb_format.addItem(label, fid)
        idx = next((i for i,(fid,*_) in enumerate(_FORMATS) if fid == default_format), 0)
        self.cb_format.setCurrentIndex(idx)
        self.cb_format.currentIndexChanged.connect(self._on_format_changed)
        gl.addWidget(QLabel("Formato:"), 0, 0)
        gl.addWidget(self.cb_format,     0, 1)

        self.lbl_desc = QLabel("")
        self.lbl_desc.setStyleSheet(
            f"color:{C.get('text_muted','#64748B')}; font-size:{scf(8.5)}pt; font-style:italic;")
        self.lbl_desc.setWordWrap(True)
        gl.addWidget(self.lbl_desc, 1, 0, 1, 2)

        outer.addWidget(grp_fmt)

        # Archivo
        grp_file = QGroupBox("Archivo a importar")
        fl = QGridLayout(grp_file)
        fl.setContentsMargins(sc(12), sc(14), sc(12), sc(10))
        fl.setSpacing(sc(8))

        self.le_path = QLineEdit()
        self.le_path.setPlaceholderText("Ruta al archivo…")
        btn_browse = QPushButton("📂  Examinar…")
        btn_browse.setStyleSheet(_btn_style("neutral"))
        btn_browse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_browse.clicked.connect(self._browse)
        fl.addWidget(QLabel("Archivo:"), 0, 0)
        fl.addWidget(self.le_path,        0, 1)
        fl.addWidget(btn_browse,          0, 2)

        # Reemplazar polígonos actuales / añadir
        self.chk_replace = QCheckBox(
            "Reemplazar los polígonos actuales en sesión "
            "(si está desmarcado: se conservan los existentes)")
        self.chk_replace.setChecked(True)
        fl.addWidget(self.chk_replace, 1, 0, 1, 3)

        outer.addWidget(grp_file)

        # Botones
        bb = QHBoxLayout()
        bb.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setStyleSheet(_btn_style("cancel"))
        btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("📥  Importar")
        btn_ok.setStyleSheet(_btn_style("success"))
        btn_ok.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ok.clicked.connect(self._on_ok)
        btn_ok.setDefault(True)
        bb.addWidget(btn_cancel)
        bb.addWidget(btn_ok)
        outer.addLayout(bb)

        self._on_format_changed()

    # Eventos
    def _on_format_changed(self):
        fid = self.cb_format.currentData()
        info = _FORMAT_BY_ID.get(fid)
        if info:
            self.lbl_desc.setText(info[3])

    def _browse(self):
        fid = self.cb_format.currentData()
        info = _FORMAT_BY_ID.get(fid)
        if not info:
            return
        # Determinar directorio de inicio
        if fid == "shp" and self._shp_dir:
            start_dir = self._shp_dir
        else:
            raw = self.le_path.text().strip()
            start_dir = (os.path.dirname(raw)
                         if raw and os.path.exists(os.path.dirname(raw))
                         else self._default_dir)

        if fid == "shp":
            # Selección múltiple: los 5 componentes del shapefile
            flt = ("Shapefile — todos los componentes "
                   "(*.shp *.dbf *.shx *.prj *.cpg);;"
                   "Todos los archivos (*.*)")
            paths, _ = QFileDialog.getOpenFileNames(
                self,
                "Seleccionar archivos Shapefile (seleccione los 5 componentes)",
                start_dir, flt)
            if paths:
                self._shp_paths = paths
                self._shp_dir   = os.path.dirname(paths[0])
                basenames = [os.path.basename(p) for p in paths]
                self.le_path.setText(", ".join(basenames))
        else:
            patterns = info[2]
            flt = f"{info[1]} ({' '.join(patterns)})"
            path, _ = QFileDialog.getOpenFileName(
                self, "Seleccionar archivo", start_dir, flt)
            if path:
                self._shp_paths = []
                self.le_path.setText(path)

    def _on_ok(self):
        from dialogs.styled_messagebox import StyledMessageBox
        fid = self.cb_format.currentData()

        if fid == "shp":
            # Extraer el .shp de los archivos seleccionados
            shp_files = [p for p in self._shp_paths if p.lower().endswith(".shp")]
            if not shp_files:
                # Último recurso: si el usuario escribió la ruta a mano
                raw = self.le_path.text().strip()
                if raw and raw.lower().endswith(".shp") and os.path.isfile(raw):
                    shp_files = [raw]
            if not shp_files:
                StyledMessageBox.warning(
                    self, "Archivo .shp no encontrado",
                    "Use el botón «Examinar» y seleccione los componentes del Shapefile.\n"
                    "El archivo .shp es obligatorio (también: .dbf, .shx, .prj, .cpg).")
                return
            path = shp_files[0]
        else:
            path = self.le_path.text().strip()
            if not path or not os.path.isfile(path):
                StyledMessageBox.warning(self, "Archivo inválido",
                    "Seleccione un archivo existente.")
                return

        self._result = {
            "format":  fid,
            "path":    path,
            "replace": bool(self.chk_replace.isChecked()),
        }
        self.accept()

    def result_options(self) -> Optional[dict]:
        return self._result
