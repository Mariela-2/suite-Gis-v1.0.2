# -*- coding: utf-8 -*-
"""
Diálogo de exportación de geometrías: Shapefile primero, sin PNG/DPI.
"""
from __future__ import annotations
import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui  import QCursor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
    QPushButton, QComboBox, QFileDialog, QFrame, QCheckBox,
    QRadioButton, QButtonGroup, QGroupBox,
)

try:
    from config.colors import C
except Exception:
    C = {"panel":"#1A2535","panel2":"#1E2D40","input":"#141F2E",
         "accent":"#3B82F6","accent2":"#10B981","text":"#F1F5F9",
         "text_dim":"#94A3B8","text_muted":"#64748B","border":"#2D3F55",
         "danger":"#EF4444","warn":"#F59E0B","success":"#22C55E"}

try:
    from core.scaling import sc, scf
except Exception:
    def sc(v): return int(v)
    def scf(v): return float(v)


# Shapefile PRIMERO. Sin PNG.
_FORMATS = [
    ("shp",     "Shapefile (.shp)",           ".shp",
     "Formato Shapefile ESRI — genera 5 archivos (.shp .shx .dbf .prj .cpg)."),
    ("gpkg",    "GeoPackage (.gpkg)",          ".gpkg",
     "Base de datos espacial portable basada en SQLite. Recomendado."),
    ("geojson", "GeoJSON (.geojson)",          ".geojson",
     "Formato JSON estándar para geometrías web."),
    ("kml",     "Google Earth KML (.kml)",     ".kml",
     "Para visualización en Google Earth y otros visores."),
    ("dxf",     "AutoCAD DXF (.dxf)",          ".dxf",
     "Intercambio con AutoCAD y software CAD."),
]

_FORMAT_BY_ID = {f[0]: f for f in _FORMATS}


def _btn_style(role: str = "accent") -> str:
    base = {
        "accent":  (C.get("accent","#3B82F6"),  "#FFFFFF", "#2563EB"),
        "success": (C.get("accent2","#10B981"), "#FFFFFF", C.get("success","#22C55E")),
        "cancel":  (C.get("input","#141F2E"),   C.get("text","#F1F5F9"), C.get("border","#2D3F55")),
        "neutral": (C.get("panel2","#1E2D40"),  C.get("text","#F1F5F9"), C.get("border","#2D3F55")),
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


class ExportDialog(QDialog):
    def __init__(self, parent=None, default_format: str = "shp",
                 default_dir: str = "", default_stem: str = "export",
                 has_corrected: bool = True, has_original: bool = True):
        super().__init__(parent)
        self.setWindowTitle("📤  Exportar polígonos")
        self.setMinimumWidth(sc(600))
        self.setModal(True)
        self._result: Optional[dict] = None
        self._has_corrected = has_corrected
        self._has_original  = has_original
        self._apply_style()
        self._build(default_format, default_dir, default_stem)

    def _apply_style(self):
        self.setStyleSheet(f"""
            QDialog {{ background: {C.get('panel','#1A2535')}; }}
            QLabel {{ color: {C.get('text','#F1F5F9')}; background: transparent; }}
            QLineEdit, QComboBox {{
                background: {C.get('input','#141F2E')}; color: {C.get('text','#F1F5F9')};
                border: 1px solid {C.get('border','#2D3F55')}; border-radius: 5px; padding: 5px 8px;
                selection-background-color: {C.get('accent','#3B82F6')};
            }}
            QComboBox::drop-down {{ width: 22px; border:none; }}
            QComboBox QAbstractItemView {{
                background: {C.get('panel2','#1E2D40')}; color: {C.get('text','#F1F5F9')};
                border: 1px solid {C.get('border','#2D3F55')};
                selection-background-color: {C.get('accent','#3B82F6')};
            }}
            QGroupBox {{
                color: {C.get('text','#F1F5F9')}; font-weight: 700;
                border: 1px solid {C.get('border','#2D3F55')}; border-radius: 7px;
                margin-top: 10px; padding-top: 12px;
            }}
            QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px;
                                color: {C.get('accent','#3B82F6')}; }}
            QCheckBox, QRadioButton {{
                color: {C.get('text','#F1F5F9')}; font-size: {scf(9.5)}pt;
                spacing: 8px; padding: 4px 0;
            }}
            QRadioButton::indicator, QCheckBox::indicator {{ width: 16px; height: 16px; }}
        """)

    def _build(self, default_format, default_dir, default_stem):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(sc(18), sc(16), sc(18), sc(14))
        outer.setSpacing(sc(10))

        hdr = QLabel("📤  Configurar exportación")
        hdr.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; font-size:{scf(13)}pt; font-weight:800;")
        outer.addWidget(hdr)
        sub = QLabel("Seleccione el formato, qué versión exportar y el destino.")
        sub.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(9)}pt;")
        outer.addWidget(sub)

        # Formato
        grp_fmt = QGroupBox("Formato de salida")
        gfl = QGridLayout(grp_fmt)
        gfl.setContentsMargins(sc(12), sc(14), sc(12), sc(10)); gfl.setSpacing(sc(8))
        self.cb_format = QComboBox()
        for fid, label, ext, _desc in _FORMATS:
            self.cb_format.addItem(label, fid)
        idx = next((i for i,(fid,*_) in enumerate(_FORMATS) if fid == default_format), 0)
        self.cb_format.setCurrentIndex(idx)
        self.cb_format.currentIndexChanged.connect(self._on_format_changed)
        gfl.addWidget(QLabel("Formato:"), 0, 0)
        gfl.addWidget(self.cb_format, 0, 1)
        self.lbl_desc = QLabel("")
        self.lbl_desc.setStyleSheet(
            f"color:{C.get('text_muted','#64748B')}; font-size:{scf(8.5)}pt; font-style:italic;")
        self.lbl_desc.setWordWrap(True)
        gfl.addWidget(self.lbl_desc, 1, 0, 1, 2)

        # Nota Shapefile
        self.lbl_shp_note = QLabel(
            "ℹ  Shapefile genera 5 archivos: .shp  .shx  .dbf  .prj  .cpg\n"
            "    Todos se crearán automáticamente en la carpeta seleccionada.")
        self.lbl_shp_note.setStyleSheet(
            f"color:{C.get('accent2','#10B981')}; font-size:{scf(8.5)}pt; font-weight:600;")
        self.lbl_shp_note.setWordWrap(True)
        gfl.addWidget(self.lbl_shp_note, 2, 0, 1, 2)
        outer.addWidget(grp_fmt)

        # Qué versión
        grp_what = QGroupBox("¿Qué versión exportar?")
        wl = QVBoxLayout(grp_what)
        wl.setContentsMargins(sc(12), sc(14), sc(12), sc(10)); wl.setSpacing(sc(2))
        self.rb_corrected = QRadioButton("Solo corregido — geometrías con correcciones aplicadas")
        self.rb_original  = QRadioButton("Solo original — geometrías tal como se cargaron (sin corregir)")
        self.rb_both      = QRadioButton("Ambos — genera dos archivos: <stem>_original.* y <stem>_corregido.*")
        self._bg = QButtonGroup(self)
        self._bg.addButton(self.rb_corrected, 0); self._bg.addButton(self.rb_original, 1)
        self._bg.addButton(self.rb_both, 2)
        if self._has_corrected: self.rb_corrected.setChecked(True)
        elif self._has_original: self.rb_original.setChecked(True)
        self.rb_corrected.setEnabled(self._has_corrected)
        self.rb_both.setEnabled(self._has_corrected and self._has_original)
        self.rb_original.setEnabled(self._has_original)
        wl.addWidget(self.rb_corrected); wl.addWidget(self.rb_original); wl.addWidget(self.rb_both)
        hint_w = QLabel("ℹ Los archivos originales conservan el dato tal cual fue cargado, útil para auditoría.")
        hint_w.setStyleSheet(f"color:{C.get('text_muted','#64748B')}; font-size:{scf(8.5)}pt;")
        hint_w.setWordWrap(True); wl.addWidget(hint_w)
        outer.addWidget(grp_what)

        # Destino
        grp_dest = QGroupBox("Destino y opciones")
        dl = QGridLayout(grp_dest)
        dl.setContentsMargins(sc(12), sc(14), sc(12), sc(10)); dl.setSpacing(sc(8))
        self.le_folder = QLineEdit(default_dir or os.path.expanduser("~"))
        self.le_folder.setPlaceholderText("Carpeta de destino…")
        btn_folder = QPushButton("📁  Carpeta")
        btn_folder.setStyleSheet(_btn_style("neutral"))
        btn_folder.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_folder.clicked.connect(self._pick_folder)
        dl.addWidget(QLabel("Carpeta:"), 0, 0); dl.addWidget(self.le_folder, 0, 1); dl.addWidget(btn_folder, 0, 2)
        self.le_stem = QLineEdit(default_stem or "export")
        self.le_stem.setPlaceholderText("Nombre del archivo (sin extensión)")
        dl.addWidget(QLabel("Nombre base:"), 1, 0); dl.addWidget(self.le_stem, 1, 1, 1, 2)
        self.chk_attrs = QCheckBox("Incluir atributos (área, perímetro, nombre…)")
        self.chk_attrs.setChecked(True)
        dl.addWidget(self.chk_attrs, 2, 0, 1, 3)
        outer.addWidget(grp_dest)

        # Botones
        bb = QHBoxLayout(); bb.addStretch()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setStyleSheet(_btn_style("cancel"))
        btn_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("📤  Exportar")
        btn_ok.setStyleSheet(_btn_style("success"))
        btn_ok.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_ok.clicked.connect(self._on_ok); btn_ok.setDefault(True)
        bb.addWidget(btn_cancel); bb.addWidget(btn_ok)
        outer.addLayout(bb)

        self._on_format_changed()

    def _on_format_changed(self):
        fid = self.cb_format.currentData()
        info = _FORMAT_BY_ID.get(fid)
        if info: self.lbl_desc.setText(info[3])
        is_shp = (fid == "shp")
        self.lbl_shp_note.setVisible(is_shp)

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta", self.le_folder.text())
        if d: self.le_folder.setText(d)

    def _on_ok(self):
        from dialogs.styled_messagebox import StyledMessageBox
        folder = self.le_folder.text().strip()
        stem   = self.le_stem.text().strip()
        if not folder or not os.path.isdir(folder):
            StyledMessageBox.warning(self, "Carpeta inválida", "Seleccione una carpeta de destino válida."); return
        if not stem:
            StyledMessageBox.warning(self, "Nombre inválido", "Especifique un nombre base para el archivo."); return
        fid = self.cb_format.currentData()
        ext = _FORMAT_BY_ID[fid][2]
        if self.rb_corrected.isChecked():
            which = "corrected"
        elif self.rb_original.isChecked():
            which = "original"
        else:
            which = "both"
        self._result = {
            "format": fid, "extension": ext, "folder": folder,
            "stem": stem, "which": which,
            "dpi": 300, "include_attrs": bool(self.chk_attrs.isChecked()),
        }
        self.accept()

    def result_options(self) -> Optional[dict]:
        return self._result
