# -*- coding: utf-8 -*-
"""
widgets/gis_tools_panel.py
Panel lateral derecho profesional de Herramientas GIS.
Se coloca a la DERECHA del PreviewPanel existente (sin modificarlo). Expone
4 tabs: VALIDAR · IMPORTAR · EXPORTAR · ANÁLISIS, y un header colapsable.
Integración:
panel = GisToolsPanel()
panel.set_preview_panel(preview_panel)     # referencia al PreviewPanel
panel.set_polygons(list_of_rings)          # cargar geometrías
panel.set_validation_results(results)      # opcional, desde el worker
panel.highlight_row.connect(...)           # ir a fila Excel
panel.layers_updated.connect(...)          # capas importadas (para redibujar)
El panel funciona en "modo degradado" si faltan geopandas/fiona/ezdxf/etc:
los botones afectados se deshabilitan con un tooltip que indica qué instalar.
"""

from __future__ import annotations

import os
import html
from typing import List, Tuple, Optional, Dict, Any

from PySide6.QtCore import Qt, Signal
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton,
    QTabWidget, QTextEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QListWidget, QListWidgetItem, QComboBox, QSpinBox, QDoubleSpinBox,
    QCheckBox, QLineEdit, QFileDialog, QMessageBox, QColorDialog, QDialog,
    QDialogButtonBox, QAbstractItemView, QSizePolicy, QGroupBox,
)

from config.colors import C, CRS_MAP
try:
    from core.scaling import sc, scf
except Exception:
    def sc(x): return int(x)
    def scf(x): return float(x)

# Detección de dependencias opcionales (no fatal)
def _has(mod: str) -> bool:
    try:
        __import__(mod)
        return True
    except Exception:
        return False

_HAS_GEOPANDAS = _has("geopandas")
_HAS_FIONA     = _has("fiona")
_HAS_SHAPELY   = _has("shapely")
_HAS_PYPROJ    = _has("pyproj")
_HAS_EZDXF     = _has("ezdxf")
_HAS_SIMPLEKML = _has("simplekml")

from core import gis_validation as gv
from workers.gis_io import (WorkerImportLayer, WorkerExportLayers,
                            list_gpkg_layers)

# Literales repetidos en la tabla de validación.
_LBL_ORIENTACION = "Orientación"
_LBL_ANILLO_COMPLETO = "Anillo completo"
_LBL_AUTOINTERSEC = "Auto-intersec."
_LBL_SUPERPOSICION = "Superposición"


def _fmt_num(x) -> str:
    """Representa un número SIN redondeo perceptible (para revisiones).

    Conserva todos los decimales significativos del valor (precisión nativa del
    float) eliminando solo los ceros finales sobrantes. Reemplaza al formateo
    previo con `.2f`/`.3f` que truncaba áreas, perímetros y coordenadas.
    """
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    s = repr(v)
    if "e" in s or "E" in s:
        return s
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


#  Estilo de botones (patrón obligatorio de la especificación)
BTN_STYLE_TMPL = """
QPushButton {{
    background: {bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 9pt;
    font-weight: 600;
    text-align: left;
}}
QPushButton:hover {{
    background: {hover};
    border-color: {accent};
}}
QPushButton:pressed {{
    background: {pressed};
}}
QPushButton:disabled {{
    background: {disabled};
    color: {text_disabled};
    border-color: {border_disabled};
}}
"""


def _btn_style(kind: str = "normal") -> str:
    accent = C.get("accent", "#3B82F6")
    if kind == "accent":
        bg = C.get("accent", "#3B82F6")
        text = "#FFFFFF"
        hover = C.get("btn_hover", "#2563EB")
        pressed = C.get("accent3", "#7C3AED")
    elif kind == "success":
        bg = C.get("accent2", "#10B981")
        text = "#FFFFFF"
        hover = C.get("success", "#22C55E")
        pressed = C.get("accent2", "#10B981")
    elif kind == "danger":
        bg = C.get("danger", "#EF4444")
        text = "#FFFFFF"
        hover = "#DC2626"
        pressed = "#B91C1C"
    else:  # normal
        bg = C.get("panel2", "#1E2D40")
        text = C.get("text", "#F1F5F9")
        hover = C.get("card_bg", "#1E2D40")
        pressed = C.get("input", "#141F2E")
    return BTN_STYLE_TMPL.format(
        bg=bg, text=text, border=C.get("border", "#2D3F55"),
        hover=hover, accent=accent, pressed=pressed,
        disabled=C.get("border2", "#374151"),
        text_disabled=C.get("text_muted", "#64748B"),
        border_disabled=C.get("border2", "#374151"),
    )


def _mk_btn(text: str, tooltip: str, kind: str = "normal",
            enabled: bool = True) -> QPushButton:
    b = QPushButton(text)
    b.setStyleSheet(_btn_style(kind))
    b.setToolTip(tooltip)
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    b.setMinimumHeight(30)
    b.setEnabled(enabled)
    return b


def _section_label(text: str, color_key: str = "accent") -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color:{C.get(color_key, '#3B82F6')}; font-weight:800;"
        " font-size:9.5pt; padding:4px 0 2px 0;")
    return lbl


#  Diálogo de selección de capas (GeoPackage multi-capa)
class _LayerPickDialog(QDialog):
    def __init__(self, parent, layers: List[str]):
        super().__init__(parent)
        self.setWindowTitle("Seleccionar capas a importar")
        self.setMinimumWidth(320)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("El GeoPackage contiene varias capas.\n"
                             "Marque las que desea cargar:"))
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for name in layers:
            it = QListWidgetItem(name)
            self.list.addItem(it)
        if layers:
            self.list.item(0).setSelected(True)
        lay.addWidget(self.list)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def selected_layers(self) -> List[str]:
        return [it.text() for it in self.list.selectedItems()]


#  Panel principal
class GisToolsPanel(QWidget):
    """Panel lateral derecho de herramientas GIS."""

    # Señales públicas
    highlight_row   = Signal(int)    # fila Excel a resaltar en la tabla principal
    layers_updated  = Signal(list)   # lista de capas importadas (dicts)
    corrections_requested = Signal(bool)  # pide regenerar shapefile con correcciones
    log_message     = Signal(str, str)    # (mensaje, nivel) hacia un log externo

    WIDTH_COLLAPSED = 28
    WIDTH_NORMAL    = 320
    WIDTH_WIDE      = 480

    def __init__(self, parent=None):
        super().__init__(parent)
        self._preview = None                 # PreviewPanel (referencia externa)
        self._polygons: List[List[Tuple[float, float]]] = []
        self._names: List[str] = []
        self._validation: List[Dict[str, Any]] = []
        self._final_rings: List[List[Tuple[float, float]]] = []
        self._import_layers: List[Dict[str, Any]] = []   # capas externas
        self._collapsed = False
        self._expanded_wide = False
        self._workers: List[Any] = []        # mantener refs a QThreads vivos
        self._has_data = False
        self._host_panel = None
        self._panel_active = False

        self.setMinimumWidth(self.WIDTH_COLLAPSED)
        self.setMaximumWidth(self.WIDTH_WIDE)
        self.resize(self.WIDTH_NORMAL, self.height())
        self.setStyleSheet(f"background:{C.get('panel', '#1A2535')};")
        self._build_ui()
        self._set_enabled_state(False)

    # Construcción de UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header colapsable
        self._build_header(root)

        # Cuerpo (oculto al colapsar)
        self._body = QWidget()
        body_lay = QVBoxLayout(self._body)
        body_lay.setContentsMargins(8, 8, 8, 8)
        body_lay.setSpacing(6)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(self._tabs_style())
        self.tabs.addTab(self._build_tab_validar(),  "✔ VALIDAR")
        self.tabs.addTab(self._build_tab_importar(), "📥 IMPORTAR")
        self.tabs.addTab(self._build_tab_exportar(), "📤 EXPORTAR")
        self.tabs.addTab(self._build_tab_analisis(), "📊 ANÁLISIS")
        # Pestaña ANÁLISIS oculta visualmente — se mantiene internamente
        self.tabs.setTabVisible(3, False)
        body_lay.addWidget(self.tabs)

        root.addWidget(self._body, stretch=1)

    def _build_header(self, root):
        hdr = QFrame()
        hdr.setFixedHeight(34)
        hdr.setStyleSheet(
            f"background:{C.get('hdr_bg', '#0D1520')};"
            f" border-bottom:1px solid {C.get('border', '#2D3F55')};")
        h = QHBoxLayout(hdr)
        h.setContentsMargins(8, 0, 4, 0)
        h.setSpacing(4)

        self._hdr_title = QLabel("🗂  HERRAMIENTAS GIS")
        self._hdr_title.setStyleSheet(
            f"color:{C.get('accent', '#3B82F6')}; font-weight:800;"
            " font-size:9.5pt; letter-spacing:0.4px; background:transparent;")
        h.addWidget(self._hdr_title)
        h.addSpacing(6)

        self._lbl_status = QLabel("⏳ Esperando generar shapefile…")
        self._lbl_status.setStyleSheet(
            f"color:#F59E0B; font-size:{scf(8)}pt; font-weight:700; background:transparent;")
        h.addWidget(self._lbl_status)
        h.addStretch()

        self.btn_wide = QPushButton("⤢")
        self.btn_wide.setFixedSize(24, 24)
        self.btn_wide.setToolTip("Ensanchar / reducir el panel")
        self.btn_wide.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_wide.setStyleSheet(self._mini_btn_style())
        self.btn_wide.clicked.connect(self._toggle_wide)
        h.addWidget(self.btn_wide)
        self.btn_wide.setVisible(False)  # Oculto visualmente — se mantiene interno

        self.btn_collapse = QPushButton("▶")
        self.btn_collapse.setFixedSize(24, 24)
        self.btn_collapse.setToolTip("Colapsar / expandir el panel")
        self.btn_collapse.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_collapse.setStyleSheet(self._mini_btn_style())
        self.btn_collapse.clicked.connect(self._toggle_collapse)
        h.addWidget(self.btn_collapse)
        self.btn_collapse.setVisible(False)  # Oculto visualmente — se mantiene interno

        root.addWidget(hdr)

    def _mini_btn_style(self) -> str:
        return (
            f"QPushButton {{ background:{C.get('panel2', '#1E2D40')};"
            f" color:{C.get('text', '#F1F5F9')}; border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:4px; font-weight:700; font-size:10pt; }}"
            f"QPushButton:hover {{ background:{C.get('accent', '#3B82F6')}; color:white; }}")

    def _tabs_style(self) -> str:
        return (
            f"QTabWidget::pane {{ border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; background:{C.get('panel', '#1A2535')}; top:-1px; }}"
            f"QTabBar::tab {{ background:{C.get('tab_idle', '#1A2535')};"
            f" color:{C.get('text_dim', '#94A3B8')}; border:1px solid {C.get('border', '#2D3F55')};"
            " border-bottom:none; border-top-left-radius:6px; border-top-right-radius:6px;"
            f" padding:5px 8px; margin-right:1px; font-size:8pt; font-weight:700; }}"
            f"QTabBar::tab:selected {{ background:{C.get('accent', '#3B82F6')};"
            f" color:white; border-color:{C.get('accent', '#3B82F6')}; }}"
            f"QTabBar::tab:hover:!selected {{ background:{C.get('panel2', '#1E2D40')}; }}")

    #  TAB VALIDAR
    def _build_tab_validar(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(6)

        lay.addWidget(_section_label("Resultado de validación", "accent"))

        self.val_text = QTextEdit()
        self.val_text.setReadOnly(True)
        self.val_text.setMinimumHeight(120)
        self.val_text.setStyleSheet(
            f"QTextEdit {{ background:{C.get('log_bg', '#0A1220')};"
            f" color:{C.get('text', '#F1F5F9')}; border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; font-family:'Consolas','Menlo',monospace; font-size:8.5pt; }}")
        self.val_text.setHtml(
            f"<span style='color:{C.get('text_muted', '#64748B')}'>"
            "Genere los shapefiles para ejecutar la validación automática…</span>")
        lay.addWidget(self.val_text, stretch=1)

        # Tabla de errores
        self.val_table = QTableWidget(0, 6)
        self.val_table.setHorizontalHeaderLabels(
            ["Polígono", "Tipo", "Fila Excel", "Ubicación", "Descripción", "Estado"])
        self.val_table.setStyleSheet(self._table_style())
        self.val_table.verticalHeader().setVisible(False)
        self.val_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.val_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        hh = self.val_table.horizontalHeader()
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.val_table.setMinimumHeight(110)
        lay.addWidget(self.val_table, stretch=1)

        # Botones
        self.btn_fix_all = _mk_btn(
            "✅  Corregir todo y regenerar",
            "Aplica todas las correcciones automáticas posibles\n"
            "(duplicados, orientación, auto-intersección) y vuelve a\n"
            "generar el shapefile mediante el worker.", "success")
        self.btn_fix_all.clicked.connect(self._on_fix_all)
        lay.addWidget(self.btn_fix_all)

        self.btn_export_report = _mk_btn(
            "📋  Exportar reporte",
            "Guarda el reporte de validación como .txt o .html", "normal")
        self.btn_export_report.clicked.connect(self._on_export_report)
        lay.addWidget(self.btn_export_report)

        self.btn_goto_row = _mk_btn(
            "🔍  Ir a fila Excel",
            "Resalta en la tabla principal la fila del polígono\n"
            "seleccionado en la tabla de errores.", "normal")
        self.btn_goto_row.clicked.connect(self._on_goto_row)
        lay.addWidget(self.btn_goto_row)

        self.btn_view_error = _mk_btn(
            "🛑  Ver error en mapa",
            "Abre una vista del polígono afectado marcando el punto\n"
            "del error y la corrección sugerida.", "warn")
        self.btn_view_error.clicked.connect(self._on_view_error)
        lay.addWidget(self.btn_view_error)

        return w

    def _table_style(self) -> str:
        return (
            f"QTableWidget {{ background:{C.get('input', '#141F2E')};"
            f" color:{C.get('text', '#F1F5F9')}; border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; gridline-color:{C.get('border', '#2D3F55')}; font-size:8pt; }}"
            f"QHeaderView::section {{ background:{C.get('panel2', '#1E2D40')};"
            f" color:{C.get('text_dim', '#94A3B8')}; border:none;"
            f" border-bottom:1px solid {C.get('border', '#2D3F55')}; padding:4px; font-weight:700; }}"
            f"QTableWidget::item:selected {{ background:{C.get('accent', '#3B82F6')}; color:white; }}")

    #  TAB IMPORTAR
    def _build_tab_importar(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(5)

        lay.addWidget(_section_label("Importar capas externas", "accent2"))

        geo_ok = _HAS_GEOPANDAS
        geo_tip_extra = "" if geo_ok else "\n⚠ Instale: pip install geopandas fiona"

        self.btn_imp_gpkg = _mk_btn(
            "🗂  GeoPackage (.gpkg)",
            "Importar una o varias capas de un GeoPackage." + geo_tip_extra,
            "normal", enabled=geo_ok)
        self.btn_imp_gpkg.clicked.connect(lambda: self._import_file("gpkg"))
        lay.addWidget(self.btn_imp_gpkg)

        self.btn_imp_geojson = _mk_btn(
            "🌐  GeoJSON (.geojson)",
            "Importar una capa GeoJSON." + geo_tip_extra,
            "normal", enabled=geo_ok)
        self.btn_imp_geojson.clicked.connect(lambda: self._import_file("geojson"))
        lay.addWidget(self.btn_imp_geojson)

        self.btn_imp_shp = _mk_btn(
            "📐  Shapefile (.shp)",
            "Importar un shapefile (con sus archivos satélite)." + geo_tip_extra,
            "normal", enabled=geo_ok)
        self.btn_imp_shp.clicked.connect(lambda: self._import_file("shp"))
        lay.addWidget(self.btn_imp_shp)

        kml_ok = _HAS_FIONA
        self.btn_imp_kml = _mk_btn(
            "🛰  KML / KMZ",
            "Importar capa KML/KMZ (requiere fiona con driver KML)."
            + ("" if kml_ok else "\n⚠ Instale: pip install fiona"),
            "normal", enabled=kml_ok)
        self.btn_imp_kml.clicked.connect(lambda: self._import_file("kml"))
        lay.addWidget(self.btn_imp_kml)

        self.btn_imp_csv = _mk_btn(
            "📄  CSV con X,Y",
            "Importar puntos desde un CSV con columnas X/Y\n"
            "(detecta cabeceras Este/Norte, Lon/Lat, X/Y).", "normal")
        self.btn_imp_csv.clicked.connect(lambda: self._import_file("csv"))
        lay.addWidget(self.btn_imp_csv)

        self.btn_imp_wkt = _mk_btn(
            "✍  WKT desde texto",
            "Pegar geometrías en formato WKT."
            + ("" if _HAS_SHAPELY else "\n⚠ Instale: pip install shapely"),
            "normal", enabled=_HAS_SHAPELY)
        self.btn_imp_wkt.clicked.connect(self._import_wkt_dialog)
        lay.addWidget(self.btn_imp_wkt)

        lay.addWidget(_section_label("Capas cargadas", "accent3"))
        self.layer_list = QListWidget()
        self.layer_list.setStyleSheet(
            f"QListWidget {{ background:{C.get('input', '#141F2E')};"
            f" color:{C.get('text', '#F1F5F9')}; border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; font-size:8.5pt; }}"
            f"QListWidget::item:selected {{ background:{C.get('accent', '#3B82F6')}; color:white; }}")
        self.layer_list.setMinimumHeight(80)
        self.layer_list.currentRowChanged.connect(self._on_layer_selected)
        lay.addWidget(self.layer_list, stretch=1)

        # Controles por capa
        ctl = QHBoxLayout()
        ctl.setSpacing(4)
        self.btn_layer_vis = _mk_btn("👁", "Mostrar / ocultar la capa seleccionada", "normal")
        self.btn_layer_vis.setMaximumWidth(40)
        self.btn_layer_vis.clicked.connect(self._toggle_layer_visibility)
        self.btn_layer_color = _mk_btn("🎨", "Cambiar color de la capa", "normal")
        self.btn_layer_color.setMaximumWidth(40)
        self.btn_layer_color.clicked.connect(self._pick_layer_color)
        self.btn_layer_del = _mk_btn("🗑", "Eliminar la capa seleccionada", "danger")
        self.btn_layer_del.setMaximumWidth(40)
        self.btn_layer_del.clicked.connect(self._delete_layer)
        ctl.addWidget(self.btn_layer_vis)
        ctl.addWidget(self.btn_layer_color)
        ctl.addWidget(self.btn_layer_del)
        ctl.addStretch()
        lay.addLayout(ctl)

        # Reproyección
        rep = QHBoxLayout()
        rep.setSpacing(4)
        rep.addWidget(QLabel("EPSG:"))
        self.spin_reproj = QSpinBox()
        self.spin_reproj.setRange(1024, 999999)
        self.spin_reproj.setValue(32718)
        self.spin_reproj.setToolTip("Código EPSG destino para reproyectar la capa")
        rep.addWidget(self.spin_reproj)
        self.btn_reproj = _mk_btn(
            "🔄  Reproyectar",
            "Reproyecta la capa seleccionada al EPSG indicado."
            + ("" if _HAS_PYPROJ else "\n⚠ Instale: pip install pyproj"),
            "normal", enabled=_HAS_PYPROJ and _HAS_GEOPANDAS)
        self.btn_reproj.clicked.connect(self._reproject_layer)
        rep.addWidget(self.btn_reproj)
        lay.addLayout(rep)

        # Estadísticas de capa
        self.layer_stats = QLabel("Seleccione una capa para ver estadísticas.")
        self.layer_stats.setWordWrap(True)
        self.layer_stats.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:8pt;"
            f" background:{C.get('input', '#141F2E')}; border:1px solid {C.get('border', '#2D3F55')};"
            " border-radius:6px; padding:6px;")
        lay.addWidget(self.layer_stats)

        return w

    #  TAB EXPORTAR
    def _build_tab_exportar(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(5)

        lay.addWidget(_section_label("Opciones de exportación", "warn"))

        opt = QGroupBox()
        opt.setStyleSheet(
            f"QGroupBox {{ border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; background:{C.get('panel2', '#1E2D40')}; }}")
        opt_lay = QVBoxLayout(opt)
        opt_lay.setContentsMargins(8, 8, 8, 8)
        opt_lay.setSpacing(5)

        epsg_row = QHBoxLayout()
        epsg_row.addWidget(QLabel("EPSG salida:"))
        self.cb_epsg_out = QComboBox()
        for name, code in CRS_MAP.items():
            self.cb_epsg_out.addItem(f"{name}  ({code})", code)
        self.cb_epsg_out.addItem("WGS84 lat/lon  (EPSG:4326)", "EPSG:4326")
        epsg_row.addWidget(self.cb_epsg_out, stretch=1)
        opt_lay.addLayout(epsg_row)

        self.chk_attrs = QCheckBox("Incluir atributos (área, perímetro, nombre)")
        self.chk_attrs.setChecked(True)
        self.chk_attrs.setStyleSheet(f"color:{C.get('text', '#F1F5F9')}; font-size:8.5pt;")
        opt_lay.addWidget(self.chk_attrs)

        self.chk_apply_corr = QCheckBox("Aplicar correcciones de validación")
        self.chk_apply_corr.setChecked(True)
        self.chk_apply_corr.setStyleSheet(f"color:{C.get('text', '#F1F5F9')}; font-size:8.5pt;")
        opt_lay.addWidget(self.chk_apply_corr)

        pre_row = QHBoxLayout()
        pre_row.addWidget(QLabel("Prefijo:"))
        self.le_prefix = QLineEdit("export")
        self.le_prefix.setStyleSheet(
            f"QLineEdit {{ background:{C.get('input', '#141F2E')};"
            f" color:{C.get('text', '#F1F5F9')}; border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:5px; padding:3px 6px; font-size:8.5pt; }}")
        pre_row.addWidget(self.le_prefix, stretch=1)
        opt_lay.addLayout(pre_row)

        dpi_row = QHBoxLayout()
        dpi_row.addWidget(QLabel("DPI (PNG):"))
        self.cb_dpi = QComboBox()
        self.cb_dpi.addItems(["150", "300", "600"])
        self.cb_dpi.setCurrentText("300")
        dpi_row.addWidget(self.cb_dpi)
        dpi_row.addStretch()
        opt_lay.addLayout(dpi_row)

        lay.addWidget(opt)

        lay.addWidget(_section_label("Formatos", "warn"))

        self.btn_exp_gpkg = _mk_btn(
            "📦  GeoPackage (.gpkg)",
            "Exporta todos los polígonos a una capa GeoPackage."
            + ("" if _HAS_GEOPANDAS else "\n⚠ Instale: pip install geopandas"),
            "normal", enabled=_HAS_GEOPANDAS)
        self.btn_exp_gpkg.clicked.connect(lambda: self._export("gpkg"))
        lay.addWidget(self.btn_exp_gpkg)

        self.btn_exp_geojson = _mk_btn(
            "🌐  GeoJSON (.geojson)",
            "Exporta a GeoJSON (RFC 7946, WGS84 si EPSG≠4326).", "normal")
        self.btn_exp_geojson.clicked.connect(lambda: self._export("geojson"))
        lay.addWidget(self.btn_exp_geojson)

        self.btn_exp_dxf = _mk_btn(
            "📐  DXF (.dxf)",
            "Exporta cada polígono en una layer DXF separada."
            + ("" if _HAS_EZDXF else "\n⚠ Instale: pip install ezdxf"),
            "normal", enabled=_HAS_EZDXF)
        self.btn_exp_dxf.clicked.connect(lambda: self._export("dxf"))
        lay.addWidget(self.btn_exp_dxf)

        self.btn_exp_csv = _mk_btn(
            "📊  CSV WKT (.csv)",
            "Exporta id, nombre, WKT, área y perímetro a CSV.", "normal")
        self.btn_exp_csv.clicked.connect(lambda: self._export("csv"))
        lay.addWidget(self.btn_exp_csv)

        kml_ok = _HAS_SIMPLEKML or _HAS_FIONA
        self.btn_exp_kml = _mk_btn(
            "🗺  KML (.kml)",
            "Exporta a KML con nombre y descripción por polígono."
            + ("" if kml_ok else "\n⚠ Instale: pip install simplekml"),
            "normal", enabled=kml_ok)
        self.btn_exp_kml.clicked.connect(lambda: self._export("kml"))
        lay.addWidget(self.btn_exp_kml)

        self.btn_exp_png = _mk_btn(
            "🖼  PNG alta resolución",
            "Exporta el gráfico de polígonos a PNG (DPI configurable).", "normal")
        self.btn_exp_png.clicked.connect(lambda: self._export("png"))
        lay.addWidget(self.btn_exp_png)

        lay.addStretch()
        return w

    #  TAB ANÁLISIS
    def _build_tab_analisis(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 8, 6, 6)
        lay.setSpacing(5)

        lay.addWidget(_section_label("Métricas por polígono", "accent"))
        self.metrics_table = QTableWidget(0, 8)
        self.metrics_table.setHorizontalHeaderLabels(
            ["ID", "Nombre", "Área (m²)", "Perím (m)", "Compac.",
             "Vért.", "Cx", "Cy"])
        self.metrics_table.setStyleSheet(self._table_style())
        self.metrics_table.verticalHeader().setVisible(False)
        self.metrics_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metrics_table.setMinimumHeight(120)
        lay.addWidget(self.metrics_table, stretch=1)

        self.btn_metrics_csv = _mk_btn(
            "📊  Exportar métricas CSV",
            "Guarda la tabla de métricas como archivo CSV.", "normal")
        self.btn_metrics_csv.clicked.connect(self._export_metrics_csv)
        lay.addWidget(self.btn_metrics_csv)

        # Operaciones entre polígonos
        lay.addWidget(_section_label("Operaciones entre polígonos", "accent2"))
        ab_row = QHBoxLayout()
        ab_row.addWidget(QLabel("A:"))
        self.cb_poly_a = QComboBox()
        ab_row.addWidget(self.cb_poly_a, stretch=1)
        ab_row.addWidget(QLabel("B:"))
        self.cb_poly_b = QComboBox()
        ab_row.addWidget(self.cb_poly_b, stretch=1)
        lay.addLayout(ab_row)

        ops_enabled = _HAS_SHAPELY
        ops_tip = "" if ops_enabled else "\n⚠ Instale: pip install shapely"
        ops_row = QHBoxLayout()
        ops_row.setSpacing(3)
        self.btn_union = _mk_btn("∪", "Unión de A y B" + ops_tip, "normal", ops_enabled)
        self.btn_inter = _mk_btn("∩", "Intersección de A y B" + ops_tip, "normal", ops_enabled)
        self.btn_diff  = _mk_btn("A−B", "Diferencia A menos B" + ops_tip, "normal", ops_enabled)
        self.btn_symd  = _mk_btn("⊕", "Diferencia simétrica" + ops_tip, "normal", ops_enabled)
        for b in (self.btn_union, self.btn_inter, self.btn_diff, self.btn_symd):
            b.setMinimumWidth(0)
        self.btn_union.clicked.connect(lambda: self._spatial_op("union"))
        self.btn_inter.clicked.connect(lambda: self._spatial_op("intersection"))
        self.btn_diff.clicked.connect(lambda: self._spatial_op("difference"))
        self.btn_symd.clicked.connect(lambda: self._spatial_op("symmetric_difference"))
        ops_row.addWidget(self.btn_union)
        ops_row.addWidget(self.btn_inter)
        ops_row.addWidget(self.btn_diff)
        ops_row.addWidget(self.btn_symd)
        lay.addLayout(ops_row)

        # Buffer
        lay.addWidget(_section_label("Buffer", "accent3"))
        buf_row = QHBoxLayout()
        buf_row.addWidget(QLabel("Dist (m):"))
        self.spin_buffer = QDoubleSpinBox()
        self.spin_buffer.setRange(-10000.0, 10000.0)
        self.spin_buffer.setValue(10.0)
        self.spin_buffer.setDecimals(2)
        buf_row.addWidget(self.spin_buffer)
        self.cb_buffer_poly = QComboBox()
        buf_row.addWidget(self.cb_buffer_poly, stretch=1)
        lay.addLayout(buf_row)
        self.btn_buffer = _mk_btn(
            "⬡  Generar buffer",
            "Genera un buffer de la distancia indicada y lo muestra"
            + ops_tip, "normal", ops_enabled)
        self.btn_buffer.clicked.connect(self._make_buffer)
        lay.addWidget(self.btn_buffer)

        # Centroides y bounding boxes
        lay.addWidget(_section_label("Centroide y bounding box", "accent"))
        cb_row = QHBoxLayout()
        cb_row.setSpacing(4)
        self.btn_centroids = _mk_btn(
            "⊕  Centroides",
            "Muestra los centroides de los polígonos sobre el preview.", "normal")
        self.btn_centroids.clicked.connect(self._show_centroids)
        self.btn_bboxes = _mk_btn(
            "⬜  Bounding boxes",
            "Muestra los rectángulos envolventes sobre el preview.", "normal")
        self.btn_bboxes.clicked.connect(self._show_bboxes)
        cb_row.addWidget(self.btn_centroids)
        cb_row.addWidget(self.btn_bboxes)
        lay.addLayout(cb_row)

        self.btn_clear_overlay = _mk_btn(
            "🧹  Limpiar capas temporales",
            "Quita del preview los resultados de análisis (buffers,\n"
            "operaciones, centroides, bounding boxes).", "normal")
        self.btn_clear_overlay.clicked.connect(self._clear_analysis_overlays)
        lay.addWidget(self.btn_clear_overlay)

        lay.addStretch()
        return w

    #  API pública
    def set_preview_panel(self, preview):
        """Conecta el PreviewPanel existente (no se modifica)."""
        self._preview = preview

    def set_host_panel(self, panel):
        """Guarda referencia al panel anfitrión (PanelPoligonos) para abrir
        la vista previa o resaltar filas. Opcional."""
        self._host_panel = panel

    def set_panel_enabled(self, enabled: bool):
        """Habilita o deshabilita TODO el panel.

        Mientras no se generen shapefiles el panel permanece deshabilitado
        y muestra un aviso. Al generarse, se habilita por completo.
        """
        self._panel_active = bool(enabled)
        # Cuerpo de tabs habilitado/deshabilitado
        try:
            if getattr(self, "tabs", None) is not None:
                self.tabs.setEnabled(enabled)
        except Exception:
            pass
        # Aviso de estado en el header (si existe el label)
        try:
            if getattr(self, "_lbl_status", None) is not None:
                if enabled:
                    self._lbl_status.setText("✅ Activo · shapefile generado")
                    self._lbl_status.setStyleSheet(
                        f"color:#10B981; font-size:{scf(8)}pt; font-weight:700;")
                else:
                    self._lbl_status.setText("⏳ Esperando generar shapefile…")
                    self._lbl_status.setStyleSheet(
                        f"color:#F59E0B; font-size:{scf(8)}pt; font-weight:700;")
        except Exception:
            pass
        if enabled:
            self._set_enabled_state(self._has_data)

    def set_polygons(self, rings: List[List[Tuple[float, float]]],
                     names: Optional[List[str]] = None):
        """Carga la lista de polígonos (anillos de coordenadas)."""
        self._polygons = [list(r) for r in (rings or [])]
        self._final_rings = [list(r) for r in self._polygons]
        if names and len(names) == len(self._polygons):
            self._names = list(names)
        else:
            self._names = [f"Polígono {i + 1}" for i in range(len(self._polygons))]
        self._has_data = bool(self._polygons)
        self._set_enabled_state(self._has_data)
        self._refresh_combos()
        self._refresh_metrics()
        if self._has_data and not self._validation:
            self.run_validation()

    def set_validation_results(self, results: List[Dict[str, Any]],
                               final_rings: Optional[list] = None):
        """Inyecta resultados de validación calculados externamente (worker)."""
        self._validation = list(results or [])
        if final_rings:
            self._final_rings = [list(r) for r in final_rings]
        self._render_validation()

    def run_validation(self):
        """Ejecuta la validación localmente sobre los polígonos cargados."""
        if not self._polygons:
            return
        try:
            finals, results = gv.validate_polygons(
                self._polygons, apply_corrections=True)
            self._final_rings = finals
            self._validation = results
            self._render_validation()
        except Exception as e:
            self._log(f"Error en validación: {e}", "err")

    #  Habilitación / estado
    def _set_enabled_state(self, enabled: bool):
        """Habilita/deshabilita los botones que dependen de tener datos."""
        data_dependent = [
            getattr(self, n, None) for n in (
                "btn_fix_all", "btn_export_report", "btn_goto_row",
                "btn_view_error",
                "btn_exp_geojson", "btn_exp_csv", "btn_exp_png",
                "btn_metrics_csv", "btn_centroids", "btn_bboxes",
                "btn_clear_overlay",
            )]
        for b in data_dependent:
            if b is not None:
                b.setEnabled(enabled)
        # Los que además dependen de librerías:
        if getattr(self, "btn_exp_gpkg", None):
            self.btn_exp_gpkg.setEnabled(enabled and _HAS_GEOPANDAS)
        if getattr(self, "btn_exp_dxf", None):
            self.btn_exp_dxf.setEnabled(enabled and _HAS_EZDXF)
        if getattr(self, "btn_exp_kml", None):
            self.btn_exp_kml.setEnabled(enabled and (_HAS_SIMPLEKML or _HAS_FIONA))
        for b in (getattr(self, "btn_union", None), getattr(self, "btn_inter", None),
                  getattr(self, "btn_diff", None), getattr(self, "btn_symd", None),
                  getattr(self, "btn_buffer", None)):
            if b is not None:
                b.setEnabled(enabled and _HAS_SHAPELY)

    #  Colapsar / ensanchar
    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        if self._collapsed:
            self._body.setVisible(False)
            self.btn_collapse.setText("◀")
            self._hdr_title.setText("🗂")
            self.setMinimumWidth(self.WIDTH_COLLAPSED)
            self.setMaximumWidth(self.WIDTH_COLLAPSED)
        else:
            self._body.setVisible(True)
            self.btn_collapse.setText("▶")
            self._hdr_title.setText("🗂  HERRAMIENTAS GIS")
            self.setMinimumWidth(self.WIDTH_COLLAPSED)
            target = self.WIDTH_WIDE if self._expanded_wide else self.WIDTH_NORMAL
            self.setMaximumWidth(self.WIDTH_WIDE)
            self.resize(target, self.height())

    def _toggle_wide(self):
        if self._collapsed:
            self._toggle_collapse()
        self._expanded_wide = not self._expanded_wide
        target = self.WIDTH_WIDE if self._expanded_wide else self.WIDTH_NORMAL
        self.setMaximumWidth(self.WIDTH_WIDE)
        self.resize(target, self.height())

    #  TAB VALIDAR — lógica
    def _render_log_validacion(self):
        """Pinta la bitácora coloreada de la validación."""
        col_err  = "#EF4444"
        col_warn = "#F59E0B"
        col_ok   = "#10B981"
        col_info = C.get("log_info", "#60A5FA")
        parts = ["<div style='font-family:Consolas,monospace; font-size:8.5pt;'>"]
        for r in self._validation:
            for level, msg in r.get("messages", []):
                color = {"err": col_err, "warn": col_warn,
                         "ok": col_ok, "info": col_info}.get(level, col_info)
                parts.append(
                    f"<div style='color:{color}; margin:1px 0;'>"
                    f"{html.escape(msg)}</div>")
        parts.append("</div>")
        self.val_text.setHtml("".join(parts))

    def _coord_str(self, idx1, vidx):
        """Devuelve 'V{n} (x, y)' si hay coordenada disponible."""
        try:
            ring = self._polygons[idx1 - 1]
            base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else ring
            if vidx is not None and 0 <= vidx < len(base):
                x, y = base[vidx]
                return f"V{vidx + 1} ({x:,.2f}, {y:,.2f})"
        except Exception:
            pass
        return "—"

    def _filas_hallazgos(self, r, idx, row_excel, rows):
        """Agrega a la tabla las filas de hallazgos de un resultado."""
        if r.get("degenerate"):
            rows.append((idx, "Degenerado", row_excel, "Todo el polígono",
                         "Menos de 3 vértices distintos", "❌"))
            self._val_row_targets.append((idx, None))
        if r.get("duplicates_removed"):
            positions = r.get("duplicate_positions", [])
            first_v = positions[0] if positions else None
            rows.append((idx, "Duplicados", row_excel,
                         self._coord_str(idx, first_v),
                         f"{r['duplicates_removed']} vértice(s) en "
                         f"{positions}", "🔧"))
            self._val_row_targets.append((idx, first_v))
        if r.get("orientation_fixed"):
            rows.append((idx, _LBL_ORIENTACION, row_excel, _LBL_ANILLO_COMPLETO,
                         "Horario → antihorario", "🔧"))
            self._val_row_targets.append((idx, None))
        if r.get("self_intersection"):
            est = "🔧" if r.get("self_intersection_fixed") else "❌"
            rows.append((idx, _LBL_AUTOINTERSEC, row_excel, _LBL_ANILLO_COMPLETO,
                         "Corregida con buffer(0)"
                         if r.get("self_intersection_fixed")
                         else "No corregible automáticamente", est))
            self._val_row_targets.append((idx, None))
        for j in r.get("overlap_with", []):
            ar = r.get("overlap_areas", {}).get(j, 0.0)
            rows.append((idx, _LBL_SUPERPOSICION, row_excel,
                         f"Con polígono {j}",
                         f"Con polígono {j} — {ar:,.2f} m²", "⚠"))
            self._val_row_targets.append((idx, None))

    def _filas_validacion(self):
        """Construye las filas de la tabla de validación."""
        rows = []
        for r in self._validation:
            idx = r["polygon_index"]
            row_excel = r.get("excel_row", "—")
            self._filas_hallazgos(r, idx, row_excel, rows)
            if (not any(x[0] == idx and x[4] for x in rows)
                    and r.get("valid_final")):
                rows.append((idx, "OK", row_excel, "—",
                             "Sin observaciones", "✅"))
                self._val_row_targets.append((idx, None))
        return rows

    @staticmethod
    def _color_fila_hallazgo(tipo, est):
        """Color del texto de una fila según su tipo y estado."""
        if tipo == "Degenerado" or est == "❌":
            return QColor("#EF4444")
        if tipo == _LBL_SUPERPOSICION:
            return QColor("#F59E0B")
        if est == "✅":
            return QColor("#10B981")
        return None

    def _volcar_filas_validacion(self, rows):
        """Escribe las filas en la tabla con sus colores."""
        self.val_table.setRowCount(0)
        for ridx, (pid, tipo, fila, ubic, desc, est) in enumerate(rows):
            self.val_table.insertRow(ridx)
            color = self._color_fila_hallazgo(tipo, est)
            for cidx, val in enumerate((str(pid), tipo, str(fila), ubic, desc, est)):
                item = QTableWidgetItem(val)
                if color is not None:
                    item.setForeground(color)
                self.val_table.setItem(ridx, cidx, item)
        self.val_table.resizeColumnsToContents()

    def _render_validation(self):
        """Genera la bitácora y la tabla de hallazgos de la validación."""
        if not self._validation:
            return
        self._render_log_validacion()
        self._val_row_targets = []
        self._volcar_filas_validacion(self._filas_validacion())
        # Refrescar combos/métricas (las correcciones cambian áreas) y
        # pintar los segmentos problemáticos en rojo sobre el preview.
        self._refresh_metrics()
        self._highlight_problem_polys()

    def _highlight_problem_polys(self):
        """Dibuja en ROJO los polígonos con auto-intersección no corregida."""
        if self._preview is None:
            return
        try:
            ax = self._preview._current_ax() if hasattr(self._preview, "_current_ax") else None
            if ax is None:
                return
            for r in self._validation:
                if r.get("self_intersection") and not r.get("self_intersection_fixed"):
                    i = r["polygon_index"] - 1
                    if 0 <= i < len(self._polygons):
                        ring = self._polygons[i]
                        xs = [p[0] for p in ring]
                        ys = [p[1] for p in ring]
                        ax.plot(xs, ys, color="#EF4444", linewidth=2.2,
                                linestyle="--", zorder=50)
            if hasattr(self._preview, "canvas"):
                self._preview.canvas.draw_idle()
        except Exception:
            pass

    def _on_fix_all(self):
        """Aplica correcciones y pide regenerar el shapefile."""
        self.run_validation()
        self.corrections_requested.emit(True)
        self._log("Correcciones aplicadas — solicitando regeneración.", "ok")
        StyledMessageBox.information(
            self, "Correcciones aplicadas",
            "Se aplicaron todas las correcciones automáticas posibles.\n"
            "Si el panel está conectado al worker, se regenerará el shapefile.")

    def _on_export_report(self):
        if not self._validation:
            StyledMessageBox.information(self, "Sin datos",
                                    "No hay resultados de validación para exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar reporte", "reporte_validacion.html",
            "HTML (*.html);;Texto (*.txt)")
        if not path:
            return
        try:
            if path.lower().endswith(".txt"):
                lines = []
                for r in self._validation:
                    for _, msg in r.get("messages", []):
                        lines.append(msg)
                with open(path, "w", encoding="utf-8") as f:
                    f.write("REPORTE DE VALIDACIÓN GIS\n")
                    f.write("=" * 50 + "\n\n")
                    f.write("\n".join(lines))
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("<html><head><meta charset='utf-8'>"
                            "<title>Reporte de validación</title></head><body>")
                    f.write("<h2>Reporte de validación GIS</h2>")
                    f.write(self.val_text.toHtml())
                    f.write("</body></html>")
            self._log(f"Reporte guardado: {os.path.basename(path)}", "ok")
            StyledMessageBox.information(self, "Reporte guardado",
                                    f"Reporte guardado en:\n{path}")
        except Exception as e:
            StyledMessageBox.warning(self, "Error", f"No se pudo guardar:\n{e}")

    def _on_goto_row(self):
        row = self.val_table.currentRow()
        if row < 0:
            StyledMessageBox.information(self, "Seleccione una fila",
                                    "Seleccione primero una fila de la tabla de errores.")
            return
        item = self.val_table.item(row, 2)  # columna 'Fila Excel'
        if item is None:
            return
        try:
            excel_row = int(item.text())
            self.highlight_row.emit(excel_row)
            self._log(f"Solicitado resaltar fila Excel {excel_row}.", "info")
        except ValueError:
            pass

    def _on_view_error(self):
        """Abre una ventana emergente con el polígono afectado, marcando el
        punto del error y la corrección sugerida (reutiliza matplotlib)."""
        row = self.val_table.currentRow()
        if row < 0:
            StyledMessageBox.information(self, "Seleccione una fila",
                                    "Seleccione una fila de la tabla de errores.")
            return
        targets = getattr(self, "_val_row_targets", [])
        if row >= len(targets):
            StyledMessageBox.information(self, "Sin geometría",
                                    "No hay geometría asociada a esa fila.")
            return
        idx1, vidx = targets[row]
        if not (1 <= idx1 <= len(self._polygons)):
            StyledMessageBox.information(self, "Sin geometría",
                                    "El polígono indicado no está disponible.")
            return
        tipo = ""
        desc = ""
        try:
            tipo = self.val_table.item(row, 1).text()
            desc = self.val_table.item(row, 4).text()
        except Exception:
            pass
        try:
            self._open_error_view(idx1, vidx, tipo, desc)
        except Exception as e:
            StyledMessageBox.warning(self, "Vista de error",
                                f"No se pudo abrir la vista:\n{e}")

    @staticmethod
    def _anotar_vertice_error(ax, base, vidx, is_large, tipo):
        """Marca el vértice del error, sus vecinos y la corrección sugerida."""
        n_base = len(base)
        ex, ey = base[vidx]
        # En polígonos grandes, mostrar los vértices SOLO de la zona del error.
        if is_large:
            k = 4
            idxs = [(vidx + d) % n_base for d in range(-k, k + 1)]
            ax.scatter([base[t][0] for t in idxs],
                       [base[t][1] for t in idxs],
                       s=30, color="#1D4ED8", zorder=4)
            for t in idxs:
                px, py = base[t]
                ax.annotate(f"V{t + 1}", xy=(px, py), xytext=(0, 8),
                            textcoords="offset points", fontsize=8,
                            color="#1E3A8A", ha="center", zorder=7,
                            clip_on=True)
        ax.scatter([ex], [ey], s=180, facecolor="none",
                   edgecolor="#EF4444", linewidths=2.5, zorder=6)
        ax.annotate(f"Error V{vidx + 1}", xy=(ex, ey),
                    xytext=(12, 12), textcoords="offset points",
                    color="#B91C1C", fontsize=9, fontweight="bold",
                    bbox={"boxstyle": 'round,pad=0.25', "fc": '#FEE2E2', "ec": '#EF4444'},
                    arrowprops={"arrowstyle": '->', "color": '#EF4444'})
        sug = {
            "Duplicados": "Eliminar el vértice repetido en esta posición.",
            _LBL_ORIENTACION: "Invertir el orden de los vértices (→ CCW).",
            _LBL_AUTOINTERSEC: "Reordenar/limpiar con buffer(0).",
        }.get(tipo, "Revisar la geometría en esta zona.")
        ax.text(0.5, -0.12, f"Corrección sugerida: {sug}",
                transform=ax.transAxes, ha="center", va="top",
                color="#065F46", fontsize=8.5,
                bbox={"boxstyle": 'round,pad=0.3', "fc": '#D1FAE5', "ec": '#10B981'})

    def _crear_zooms_error(self, ax, canvas, base, vidx):
        """Crea las funciones de zoom a la zona del error y de encuadre total."""
        n_base = len(base)

        def _zoom_to_error():
            if vidx is not None and 0 <= vidx < n_base:
                # Ventana local alrededor del vértice del error.
                k = 4
                idxs = [(vidx + d) % n_base for d in range(-k, k + 1)]
                zx = [base[t][0] for t in idxs]
                zy = [base[t][1] for t in idxs]
                pad_x = (max(zx) - min(zx)) * 0.30 or 1.0
                pad_y = (max(zy) - min(zy)) * 0.30 or 1.0
                ax.set_xlim(min(zx) - pad_x, max(zx) + pad_x)
                ax.set_ylim(min(zy) - pad_y, max(zy) + pad_y)
                canvas.draw_idle()

        def _zoom_full():
            if self._err_full_xlim and self._err_full_ylim:
                ax.set_xlim(self._err_full_xlim)
                ax.set_ylim(self._err_full_ylim)
                canvas.draw_idle()

        return _zoom_to_error, _zoom_full

    @staticmethod
    def _barra_botones_error(dlg, con_zoom, _zoom_to_error, _zoom_full):
        """Barra con los botones de zoom y el botón de cierre del diálogo."""
        from PySide6.QtWidgets import QHBoxLayout as _QHBox
        btn_bar = _QHBox()
        if con_zoom:
            btn_zoom = QPushButton("🔍 Acercar al error")
            btn_zoom.clicked.connect(_zoom_to_error)
            btn_bar.addWidget(btn_zoom)
            btn_full = QPushButton("🗺 Ver todo")
            btn_full.clicked.connect(_zoom_full)
            btn_bar.addWidget(btn_full)
        btn_bar.addStretch()
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(dlg.reject)
        btns.accepted.connect(dlg.accept)
        btn_bar.addWidget(btns)
        return btn_bar

    def _open_error_view(self, idx1: int, vidx, tipo: str, desc: str):
        try:
            import matplotlib
            matplotlib.use("QtAgg")
            import matplotlib.pyplot as plt
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        except Exception:
            StyledMessageBox.warning(self, "matplotlib no disponible",
                                "Instale matplotlib para usar la vista de errores.")
            return
        from core import map_overlays as mo

        ring = self._polygons[idx1 - 1]
        base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else list(ring)

        dlg = QDialog(self)
        dlg.setWindowTitle(f"🛑 Error en polígono {idx1} — {tipo}")
        dlg.resize(sc(720), sc(620))
        dlg.setStyleSheet(f"QDialog {{ background:{C.get('panel', '#0F1A2A')}; }}")
        v = QVBoxLayout(dlg)

        info = QLabel(f"<b>Polígono {idx1}</b> — {html.escape(tipo)}<br>"
                      f"{html.escape(desc)}")
        info.setStyleSheet(
            f"color:{C.get('text', '#F1F5F9')}; font-size:9.5pt; padding:6px;")
        info.setWordWrap(True)
        v.addWidget(info)

        fig = plt.Figure(figsize=(6, 5))
        canvas = FigureCanvas(fig)
        v.addWidget(canvas, stretch=1)
        ax = fig.add_subplot(111)
        ax.set_facecolor("#FFFFFF")

        n_base = len(base)
        # Polígono "grande": evitamos cargar TODOS los vértices/etiquetas y solo
        # anotamos la zona afectada por el error.
        is_large = n_base > 40

        xs = [p[0] for p in base] + [base[0][0]]
        ys = [p[1] for p in base] + [base[0][1]]
        ax.fill(xs, ys, alpha=0.20, color="#3B82F6", zorder=2)
        ax.plot(xs, ys, color="#1D4ED8", linewidth=1.8, zorder=3)

        # Vértices: solo todos si el polígono es pequeño
        if not is_large:
            ax.scatter([p[0] for p in base], [p[1] for p in base],
                       s=28, color="#1D4ED8", zorder=4)

        # Helpers de zoom a la zona del error
        self._err_full_xlim = None
        self._err_full_ylim = None
        _zoom_to_error, _zoom_full = self._crear_zooms_error(
            ax, canvas, base, vidx)

        # Marcar el punto del error (si hay un vértice concreto)
        if vidx is not None and 0 <= vidx < n_base:
            self._anotar_vertice_error(ax, base, vidx, is_large, tipo)
        else:
            ax.text(0.5, -0.12,
                    "El error afecta al anillo completo "
                    "(ver descripción arriba).",
                    transform=ax.transAxes, ha="center", va="top",
                    color="#92400E", fontsize=8.5,
                    bbox={"boxstyle": 'round,pad=0.3', "fc": '#FEF3C7', "ec": '#F59E0B'})

        ax.set_aspect("equal", "box")
        ax.grid(True, color="#CBD5E1", linewidth=0.6, linestyle="--", alpha=0.6)
        try:
            mo.apply_coord_frame(ax, font_size=8)
            mo.draw_north(ax)
        except Exception:
            pass
        fig.subplots_adjust(bottom=0.18)
        canvas.draw_idle()

        # Guardar el encuadre completo para el botón "Ver todo"
        self._err_full_xlim = ax.get_xlim()
        self._err_full_ylim = ax.get_ylim()

        # En polígonos grandes, abrir ya acercado al error.
        if is_large and vidx is not None and 0 <= vidx < n_base:
            _zoom_to_error()

        v.addLayout(self._barra_botones_error(
            dlg, vidx is not None and 0 <= vidx < n_base,
            _zoom_to_error, _zoom_full))
        dlg.exec()

    #  TAB IMPORTAR — lógica
    def _import_file(self, fmt: str):
        filt = {
            "gpkg":    "GeoPackage (*.gpkg)",
            "geojson": "GeoJSON (*.geojson *.json)",
            "shp":     "Shapefile (*.shp)",
            "kml":     "KML/KMZ (*.kml *.kmz)",
            "csv":     "CSV (*.csv *.txt)",
        }.get(fmt, "Todos (*.*)")
        path, _ = QFileDialog.getOpenFileName(self, "Importar capa", "", filt)
        if not path:
            return

        layer = None
        if fmt == "gpkg":
            layers = list_gpkg_layers(path)
            if len(layers) > 1:
                dlg = _LayerPickDialog(self, layers)
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                sel = dlg.selected_layers()
                if not sel:
                    return
                # Importar la primera seleccionada (las demás en sucesivas llamadas)
                for lyr in sel:
                    self._launch_import(path, layer=lyr)
                return
            elif len(layers) == 1:
                layer = layers[0]
        self._launch_import(path, layer=layer)

    def _launch_import(self, path: str, layer: Optional[str] = None,
                       wkt_text: Optional[str] = None):
        worker = WorkerImportLayer(path, layer=layer, wkt_text=wkt_text)
        worker.log_signal.connect(self._log)
        worker.finished_sig.connect(self._on_import_done)
        self._workers.append(worker)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()
        self._log(f"Importando {os.path.basename(path) if path else 'WKT'}…", "info")

    def _import_wkt_dialog(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Importar WKT")
        dlg.setMinimumSize(420, 260)
        v = QVBoxLayout(dlg)
        v.addWidget(QLabel("Pegue una o varias geometrías WKT (una por línea):"))
        txt = QTextEdit()
        txt.setPlaceholderText("POLYGON ((0 0, 10 0, 10 10, 0 10, 0 0))")
        v.addWidget(txt)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                              | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            content = txt.toPlainText().strip()
            if content:
                self._launch_import("", wkt_text=content)

    def _on_import_done(self, ok: bool, payload: dict):
        if not ok or not payload:
            self._log("Importación sin resultados.", "warn")
            return
        color = self._next_layer_color()
        layer = {
            "name": payload.get("name", "capa"),
            "rings": payload.get("rings", []),
            "kind": payload.get("kind", "polygon"),
            "crs": payload.get("crs", ""),
            "n_features": payload.get("n_features", 0),
            "bbox": payload.get("bbox"),
            "visible": True,
            "color": color,
        }
        self._import_layers.append(layer)
        self._refresh_layer_list()
        self.layers_updated.emit(self._import_layers)
        self._draw_import_layers()
        self._log(f"Capa '{layer['name']}' importada "
                  f"({layer['n_features']} feature(s)).", "ok")

    def _next_layer_color(self) -> str:
        palette = ["#3B82F6", "#10B981", "#8B5CF6", "#F59E0B",
                   "#EF4444", "#06B6D4", "#EC4899", "#84CC16"]
        return palette[len(self._import_layers) % len(palette)]

    def _refresh_layer_list(self):
        self.layer_list.clear()
        for lyr in self._import_layers:
            vis = "👁" if lyr["visible"] else "🚫"
            it = QListWidgetItem(f"{vis}  {lyr['name']}  ({lyr['n_features']})")
            it.setForeground(QColor(lyr["color"]))
            self.layer_list.addItem(it)

    def _on_layer_selected(self, row: int):
        if row < 0 or row >= len(self._import_layers):
            self.layer_stats.setText("Seleccione una capa para ver estadísticas.")
            return
        lyr = self._import_layers[row]
        bbox = lyr.get("bbox")
        bbox_txt = (f"({bbox[0]:.2f}, {bbox[1]:.2f}) – ({bbox[2]:.2f}, {bbox[3]:.2f})"
                    if bbox else "—")
        self.layer_stats.setText(
            f"<b>{html.escape(lyr['name'])}</b><br>"
            f"Features: {lyr['n_features']}<br>"
            f"Tipo: {lyr['kind']}<br>"
            f"CRS: {html.escape(lyr['crs'] or '—')}<br>"
            f"BBox: {bbox_txt}")

    def _toggle_layer_visibility(self):
        row = self.layer_list.currentRow()
        if 0 <= row < len(self._import_layers):
            self._import_layers[row]["visible"] = not self._import_layers[row]["visible"]
            self._refresh_layer_list()
            self._draw_import_layers()
            self.layers_updated.emit(self._import_layers)

    def _pick_layer_color(self):
        row = self.layer_list.currentRow()
        if not (0 <= row < len(self._import_layers)):
            return
        cur = QColor(self._import_layers[row]["color"])
        col = QColorDialog.getColor(cur, self, "Color de la capa")
        if col.isValid():
            self._import_layers[row]["color"] = col.name()
            self._refresh_layer_list()
            self._draw_import_layers()
            self.layers_updated.emit(self._import_layers)

    def _delete_layer(self):
        row = self.layer_list.currentRow()
        if 0 <= row < len(self._import_layers):
            name = self._import_layers[row]["name"]
            del self._import_layers[row]
            self._refresh_layer_list()
            self._draw_import_layers()
            self.layers_updated.emit(self._import_layers)
            self._log(f"Capa '{name}' eliminada.", "info")

    def _reproject_layer(self):
        row = self.layer_list.currentRow()
        if not (0 <= row < len(self._import_layers)):
            StyledMessageBox.information(self, "Seleccione una capa",
                                    "Seleccione una capa para reproyectar.")
            return
        if not (_HAS_PYPROJ and _HAS_SHAPELY):
            StyledMessageBox.warning(self, "Dependencia faltante",
                                "Instale pyproj y shapely para reproyectar.")
            return
        lyr = self._import_layers[row]
        src = lyr.get("crs", "")
        dst = self.spin_reproj.value()
        try:
            from pyproj import Transformer
            if not src:
                StyledMessageBox.warning(self, "CRS desconocido",
                                    "La capa no tiene CRS de origen definido.")
                return
            transformer = Transformer.from_crs(src, f"EPSG:{dst}", always_xy=True)
            new_rings = []
            for ring in lyr["rings"]:
                new_ring = [transformer.transform(x, y) for x, y in ring]
                new_rings.append([(float(a), float(b)) for a, b in new_ring])
            lyr["rings"] = new_rings
            lyr["crs"] = f"EPSG:{dst}"
            self._on_layer_selected(row)
            self._draw_import_layers()
            self.layers_updated.emit(self._import_layers)
            self._log(f"Capa '{lyr['name']}' reproyectada a EPSG:{dst}.", "ok")
        except Exception as e:
            StyledMessageBox.warning(self, "Error", f"No se pudo reproyectar:\n{e}")

    def _quitar_overlays_importacion(self):
        """Retira del mapa los overlays de importaciones anteriores."""
        for art in getattr(self, "_imp_artists", []):
            try:
                art.remove()
            except Exception:
                pass
        self._imp_artists = []

    def _dibujar_capa_importada(self, ax, lyr):
        """Dibuja los anillos (o puntos sueltos) de una capa importada."""
        for ring in lyr["rings"]:
            if len(ring) < 2:
                if ring:
                    punto = ax.scatter([ring[0][0]], [ring[0][1]],
                                       c=lyr["color"], s=25, zorder=40)
                    self._imp_artists.append(punto)
                continue
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            ln, = ax.plot(xs, ys, color=lyr["color"], linewidth=1.6,
                          alpha=0.85, zorder=40)
            self._imp_artists.append(ln)

    def _draw_import_layers(self):
        """Dibuja las capas importadas como overlays sobre el PreviewPanel."""
        if self._preview is None:
            return
        try:
            ax = self._preview._current_ax() if hasattr(self._preview, "_current_ax") else None
            if ax is None and hasattr(self._preview, "_refresh"):
                self._preview._refresh()
                ax = self._preview._current_ax()
            if ax is None:
                return
            self._quitar_overlays_importacion()
            for lyr in self._import_layers:
                if lyr["visible"]:
                    self._dibujar_capa_importada(ax, lyr)
            if hasattr(self._preview, "canvas"):
                self._preview.canvas.draw_idle()
        except Exception as e:
            self._log(f"No se pudieron dibujar las capas: {e}", "warn")

    #  TAB EXPORTAR — lógica
    def _export(self, fmt: str):
        rings = self._final_rings if self.chk_apply_corr.isChecked() else self._polygons
        if not rings:
            StyledMessageBox.information(self, "Sin geometrías",
                                    "No hay polígonos para exportar.")
            return
        ext = {"gpkg": ".gpkg", "geojson": ".geojson", "dxf": ".dxf",
               "csv": ".csv", "kml": ".kml", "png": ".png"}[fmt]
        prefix = (self.le_prefix.text().strip() or "export")
        path, _ = QFileDialog.getSaveFileName(
            self, f"Exportar {fmt.upper()}", f"{prefix}{ext}",
            f"{fmt.upper()} (*{ext})")
        if not path:
            return

        epsg_data = self.cb_epsg_out.currentData()
        try:
            dst_epsg = int(str(epsg_data).split(":")[-1])
        except Exception:
            dst_epsg = None

        worker = WorkerExportLayers(
            rings, path, fmt,
            src_epsg=dst_epsg,  # se asume que las coords ya están en ese CRS
            dst_epsg=dst_epsg,
            names=self._names,
            include_attrs=self.chk_attrs.isChecked(),
            dpi=int(self.cb_dpi.currentText()))
        worker.log_signal.connect(self._log)
        worker.finished_sig.connect(self._on_export_done)
        self._workers.append(worker)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()
        self._log(f"Exportando a {fmt.upper()}…", "info")

    def _on_export_done(self, ok: bool, path: str):
        if ok:
            StyledMessageBox.information(self, "Exportación completa",
                                    f"Archivo generado:\n{path}")
        else:
            StyledMessageBox.warning(self, "Error de exportación",
                                "No se pudo completar la exportación. "
                                "Revise el log.")

    #  TAB ANÁLISIS — lógica
    def _refresh_combos(self):
        for cb in (getattr(self, "cb_poly_a", None), getattr(self, "cb_poly_b", None),
                   getattr(self, "cb_buffer_poly", None)):
            if cb is None:
                continue
            cb.blockSignals(True)
            cb.clear()
            if cb is getattr(self, "cb_buffer_poly", None):
                cb.addItem("Todos", -1)
            for i, name in enumerate(self._names):
                cb.addItem(f"{i + 1}. {name}", i)
            cb.blockSignals(False)

    def _refresh_metrics(self):
        rings = self._final_rings or self._polygons
        self.metrics_table.setRowCount(0)
        for i, ring in enumerate(rings):
            area, perim = gv.polygon_area_perimeter(ring)
            comp = gv.compactness(area, perim)
            cx, cy = gv.centroid(ring)
            nv = gv.n_distinct_vertices(ring)
            self.metrics_table.insertRow(i)
            vals = [str(i + 1), self._names[i] if i < len(self._names) else f"P{i+1}",
                    _fmt_num(area), _fmt_num(perim), _fmt_num(comp),
                    str(nv), _fmt_num(cx), _fmt_num(cy)]
            for c, v in enumerate(vals):
                self.metrics_table.setItem(i, c, QTableWidgetItem(v))
        self.metrics_table.resizeColumnsToContents()

    def _export_metrics_csv(self):
        rings = self._final_rings or self._polygons
        if not rings:
            StyledMessageBox.information(self, "Sin datos", "No hay métricas para exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar métricas", "metricas.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            import csv
            with open(path, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["id", "nombre", "area_m2", "perimetro_m",
                            "compacidad", "vertices", "centroide_x", "centroide_y"])
                for i, ring in enumerate(rings):
                    area, perim = gv.polygon_area_perimeter(ring)
                    comp = gv.compactness(area, perim)
                    cx, cy = gv.centroid(ring)
                    nv = gv.n_distinct_vertices(ring)
                    name = self._names[i] if i < len(self._names) else f"P{i+1}"
                    w.writerow([i + 1, name, f"{area:.4f}", f"{perim:.4f}",
                                f"{comp:.6f}", nv, f"{cx:.4f}", f"{cy:.4f}"])
            self._log(f"Métricas exportadas: {os.path.basename(path)}", "ok")
            StyledMessageBox.information(self, "Exportado", f"Métricas guardadas en:\n{path}")
        except Exception as e:
            StyledMessageBox.warning(self, "Error", f"No se pudo exportar:\n{e}")

    def _get_shapely_poly(self, idx: int):
        if not _HAS_SHAPELY:
            return None
        from shapely.geometry import Polygon
        rings = self._final_rings or self._polygons
        if not (0 <= idx < len(rings)):
            return None
        ring = rings[idx]
        if len(ring) < 3:
            return None
        try:
            p = Polygon(ring)
            if not p.is_valid:
                p = p.buffer(0)
            return p
        except Exception:
            return None

    def _spatial_op(self, op: str):
        if not _HAS_SHAPELY:
            return
        ia = self.cb_poly_a.currentData()
        ib = self.cb_poly_b.currentData()
        if ia is None or ib is None:
            return
        pa = self._get_shapely_poly(ia)
        pb = self._get_shapely_poly(ib)
        if pa is None or pb is None:
            StyledMessageBox.warning(self, "Operación inválida",
                                "No se pudieron construir los polígonos A/B.")
            return
        try:
            result = getattr(pa, op)(pb)
        except Exception as e:
            StyledMessageBox.warning(self, "Error", f"Operación falló:\n{e}")
            return
        self._draw_temp_geometry(result, label=op)
        self._log(f"Operación {op}: área resultante {getattr(result, 'area', 0):,.2f} m².",
                  "ok")

    def _make_buffer(self):
        if not _HAS_SHAPELY:
            return
        sel = self.cb_buffer_poly.currentData()
        dist = self.spin_buffer.value()
        targets = (range(len(self._final_rings or self._polygons))
                   if sel == -1 else [sel])
        from shapely.ops import unary_union
        geoms = []
        for i in targets:
            p = self._get_shapely_poly(i)
            if p is not None:
                try:
                    geoms.append(p.buffer(dist))
                except Exception:
                    pass
        if not geoms:
            return
        result = unary_union(geoms)
        self._draw_temp_geometry(result, label="buffer")
        self._log(f"Buffer de {dist} m generado.", "ok")

    def _draw_temp_geometry(self, geom, label: str = ""):
        """Dibuja una geometría shapely temporal en color #F97316."""
        if self._preview is None or geom is None:
            return
        try:
            ax = self._preview._current_ax()
            if ax is None:
                return
            for art in getattr(self, "_analysis_artists", []):
                try:
                    art.remove()
                except Exception:
                    pass
            self._analysis_artists = []

            def _plot_polygon(poly):
                xs, ys = poly.exterior.xy
                ln, = ax.plot(list(xs), list(ys), color="#F97316",
                              linewidth=2.0, zorder=60)
                self._analysis_artists.append(ln)
                fill = ax.fill(list(xs), list(ys), color="#F97316",
                               alpha=0.2, zorder=59)
                self._analysis_artists.extend(fill)

            gt = geom.geom_type
            if gt == "Polygon" and not geom.is_empty:
                _plot_polygon(geom)
            elif gt == "MultiPolygon":
                for g in geom.geoms:
                    _plot_polygon(g)
            elif gt in ("LineString",):
                xs, ys = geom.xy
                ln, = ax.plot(list(xs), list(ys), color="#F97316",
                              linewidth=2.0, zorder=60)
                self._analysis_artists.append(ln)
            if hasattr(self._preview, "canvas"):
                self._preview.canvas.draw_idle()
        except Exception as e:
            self._log(f"No se pudo dibujar el resultado: {e}", "warn")

    def _show_centroids(self):
        if self._preview is None:
            return
        try:
            ax = self._preview._current_ax()
            if ax is None:
                return
            rings = self._final_rings or self._polygons
            xs, ys = [], []
            for ring in rings:
                cx, cy = gv.centroid(ring)
                xs.append(cx)
                ys.append(cy)
            sc = ax.scatter(xs, ys, c="#F97316", marker="+", s=120,
                            linewidths=2, zorder=61)
            self._analysis_artists = getattr(self, "_analysis_artists", [])
            self._analysis_artists.append(sc)
            self._preview.canvas.draw_idle()
            self._log("Centroides mostrados.", "ok")
        except Exception as e:
            self._log(f"Error mostrando centroides: {e}", "warn")

    def _show_bboxes(self):
        if self._preview is None:
            return
        try:
            import matplotlib.patches as mpatches
            ax = self._preview._current_ax()
            if ax is None:
                return
            rings = self._final_rings or self._polygons
            self._analysis_artists = getattr(self, "_analysis_artists", [])
            for ring in rings:
                minx, miny, maxx, maxy = gv.bounding_box(ring)
                rect = mpatches.Rectangle(
                    (minx, miny), maxx - minx, maxy - miny,
                    fill=False, edgecolor="#F97316", linewidth=1.4,
                    linestyle="--", zorder=60)
                ax.add_patch(rect)
                self._analysis_artists.append(rect)
            self._preview.canvas.draw_idle()
            self._log("Bounding boxes mostrados.", "ok")
        except Exception as e:
            self._log(f"Error mostrando bounding boxes: {e}", "warn")

    def _clear_analysis_overlays(self):
        for attr in ("_analysis_artists", "_imp_artists"):
            for art in getattr(self, attr, []):
                try:
                    art.remove()
                except Exception:
                    pass
            setattr(self, attr, [])
        if self._preview is not None and hasattr(self._preview, "canvas"):
            try:
                self._preview.canvas.draw_idle()
            except Exception:
                pass
        # Redibujar capas importadas visibles
        self._draw_import_layers()
        self._log("Capas temporales limpiadas.", "info")

    #  Utilidades
    def _cleanup_worker(self, worker):
        try:
            if worker in self._workers:
                self._workers.remove(worker)
        except ValueError:
            pass

    def _log(self, msg: str, level: str = "info"):
        self.log_message.emit(msg, level)

    def update_theme(self):
        """Re-aplica estilos tras cambio de tema."""
        self.setStyleSheet(f"background:{C.get('panel', '#1A2535')};")
        if hasattr(self, "tabs"):
            self.tabs.setStyleSheet(self._tabs_style())
        # Re-estilar botones principales
        for name, kind in [
            ("btn_fix_all", "success"), ("btn_export_report", "normal"),
            ("btn_goto_row", "normal"),
        ]:
            b = getattr(self, name, None)
            if b is not None:
                b.setStyleSheet(_btn_style(kind))
