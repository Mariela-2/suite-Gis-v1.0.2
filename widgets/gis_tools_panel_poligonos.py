# -*- coding: utf-8 -*-
"""
widgets/gis_tools_panel_poligonos.py
Versión reducida del GisToolsPanel para PanelPoligonos y PanelLotizacion.
Solo contiene VALIDAR y ANÁLISIS (sin IMPORTAR ni EXPORTAR).
"""
from __future__ import annotations
import os, html
from typing import List, Tuple, Optional, Dict, Any
from PySide6.QtCore import Qt, Signal
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel, QPushButton,
    QTabWidget, QTextEdit, QTableWidget, QTableWidgetItem, QHeaderView,
    QComboBox, QDoubleSpinBox, QFileDialog, QMessageBox, QDialog,
    QDialogButtonBox, QAbstractItemView, QGroupBox, QProgressBar,
    QApplication,
)
from config.colors import C, CRS_MAP
try:
    from core.scaling import sc, scf
except Exception:
    def sc(x): return int(x)
    def scf(x): return float(x)

def _has(mod):
    try: __import__(mod); return True
    except Exception: return False

_HAS_SHAPELY   = _has("shapely")
_HAS_GEOPANDAS = _has("geopandas")
_HAS_EZDXF     = _has("ezdxf")
_HAS_SIMPLEKML = _has("simplekml")
_HAS_FIONA     = _has("fiona")
_HAS_PYPROJ    = _has("pyproj")

from core import gis_validation as gv
from workers.gis_io import WorkerExportLayers

# Fragmentos HTML y etiquetas repetidos del reporte de validación.
_HTML_SECCION_TABLA = '<div class="section"><table>'
_HTML_CIERRE_TABLA = "</table></div>"
_LBL_ORIENTACION = "Orientación"
_LBL_ANILLO_COMPLETO = "Anillo completo"
_LBL_AUTOINTERSEC = "Auto-intersec."
_LBL_SUPERPOSICION = "Superposición"

def _fmt_num(x):
    try:
        v = float(x)
    except Exception: return str(x)
    s = repr(v)
    if "e" in s or "E" in s: return s
    if "." in s: s = s.rstrip("0").rstrip(".")
    return s

BTN_STYLE_TMPL = """
QPushButton {{
    background: {bg}; color: {text};
    border: 1px solid {border}; border-radius: 6px;
    padding: 6px 12px; font-size: 9pt; font-weight: 600; text-align: left;
}}
QPushButton:hover {{ background: {hover}; border-color: {accent}; }}
QPushButton:pressed {{ background: {pressed}; }}
QPushButton:disabled {{ background: {disabled}; color: {text_disabled}; border-color: {border_disabled}; }}
"""

def _btn_style(kind="normal"):
    accent = C.get("accent","#3B82F6")
    if kind=="success":
        bg=C.get("accent2","#10B981"); text="#FFF"; hover=C.get("success","#22C55E"); pressed=C.get("accent2","#10B981")
    elif kind=="danger":
        bg=C.get("danger","#EF4444"); text="#FFF"; hover="#DC2626"; pressed="#B91C1C"
    else:
        bg=C.get("panel2","#1E2D40"); text=C.get("text","#F1F5F9"); hover=C.get("card_bg","#1E2D40"); pressed=C.get("input","#141F2E")
    return BTN_STYLE_TMPL.format(bg=bg, text=text, border=C.get("border","#2D3F55"),
        hover=hover, accent=accent, pressed=pressed,
        disabled=C.get("border2","#374151"), text_disabled=C.get("text_muted","#64748B"),
        border_disabled=C.get("border2","#374151"))

def _mk_btn(text, tooltip, kind="normal", enabled=True):
    b = QPushButton(text)
    b.setStyleSheet(_btn_style(kind))
    b.setToolTip(tooltip)
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    b.setMinimumHeight(30)
    b.setEnabled(enabled)
    return b

def _section_label(text, color_key="accent"):
    lbl = QLabel(text)
    lbl.setStyleSheet(f"color:{C.get(color_key,'#3B82F6')}; font-weight:800; font-size:9.5pt; padding:4px 0 2px 0;")
    return lbl


class GisToolsPanelPoligonos(QWidget):
    """Panel lateral GIS reducido: solo VALIDAR + ANÁLISIS (sin importar/exportar)."""
    highlight_row         = Signal(int)
    corrections_requested = Signal(bool)
    log_message           = Signal(str, str)

    WIDTH_COLLAPSED = 28
    WIDTH_NORMAL    = 320
    WIDTH_WIDE      = 480

    def __init__(self, parent=None):
        super().__init__(parent)
        self._preview    = None
        self._polygons: List[List[Tuple[float,float]]] = []
        self._names: List[str] = []
        self._validation: List[Dict[str,Any]] = []
        self._final_rings: List[List[Tuple[float,float]]] = []
        self._workers: List[Any] = []
        self._has_data   = False
        self._host_panel = None
        self._panel_active = False
        self._collapsed  = False
        self._expanded_wide = False

        self.setMinimumWidth(self.WIDTH_COLLAPSED)
        self.setMaximumWidth(self.WIDTH_WIDE)
        self.resize(self.WIDTH_NORMAL, self.height())
        self.setStyleSheet(f"background:{C.get('panel','#1A2535')};")
        self._build_ui()
        self._set_enabled_state(False)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)
        self._build_header(root)
        self._body = QWidget()
        body_lay = QVBoxLayout(self._body)
        body_lay.setContentsMargins(8,8,8,8)
        body_lay.setSpacing(6)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(self._tabs_style())
        self.tabs.addTab(self._build_tab_validar(),  "✔ VALIDAR")
        # Pestaña de análisis — se agrega directamente al tab widget
        # (crear el widget sin guardarlo como instancia huérfana evita
        #  el bug de pestaña en blanco que aparecía al no añadirla al QTabWidget)
        self.tabs.addTab(self._build_tab_analisis(), "📊 ANÁLISIS")
        # Pestaña ANÁLISIS oculta visualmente — se mantiene internamente
        self.tabs.setTabVisible(1, False)
        body_lay.addWidget(self.tabs)
        root.addWidget(self._body, stretch=1)

    def _build_header(self, root):
        hdr = QFrame()
        hdr.setFixedHeight(34)
        hdr.setStyleSheet(f"background:{C.get('hdr_bg','#0D1520')}; border-bottom:1px solid {C.get('border','#2D3F55')};")
        h = QHBoxLayout(hdr)
        h.setContentsMargins(8,0,4,0)
        h.setSpacing(4)
        self._hdr_title = QLabel("🗂  HERRAMIENTAS GIS")
        self._hdr_title.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; font-weight:800; font-size:9.5pt; background:transparent;")
        h.addWidget(self._hdr_title)
        h.addSpacing(6)
        self._lbl_status = QLabel("⏳ Esperando generar shapefile…")
        self._lbl_status.setStyleSheet(f"color:#F59E0B; font-size:{scf(8)}pt; font-weight:700; background:transparent;")
        h.addWidget(self._lbl_status)
        h.addStretch()
        mini = f"QPushButton {{background:{C.get('panel2','#1E2D40')}; color:{C.get('text','#F1F5F9')}; border:1px solid {C.get('border','#2D3F55')}; border-radius:4px; font-weight:700; font-size:10pt;}} QPushButton:hover {{background:{C.get('accent','#3B82F6')}; color:white;}}"
        self.btn_wide = QPushButton("⤢"); self.btn_wide.setFixedSize(24,24); self.btn_wide.setStyleSheet(mini); self.btn_wide.clicked.connect(self._toggle_wide); h.addWidget(self.btn_wide); self.btn_wide.setVisible(False)
        self.btn_collapse = QPushButton("▶"); self.btn_collapse.setFixedSize(24,24); self.btn_collapse.setStyleSheet(mini); self.btn_collapse.clicked.connect(self._toggle_collapse); h.addWidget(self.btn_collapse); self.btn_collapse.setVisible(False)
        root.addWidget(hdr)

    def _tabs_style(self):
        return (f"QTabWidget::pane {{border:1px solid {C.get('border','#2D3F55')}; border-radius:6px; background:{C.get('panel','#1A2535')}; top:-1px;}}"
                f"QTabBar::tab {{background:{C.get('tab_idle','#1A2535')}; color:{C.get('text_dim','#94A3B8')}; border:1px solid {C.get('border','#2D3F55')}; border-bottom:none; border-top-left-radius:6px; border-top-right-radius:6px; padding:5px 8px; margin-right:1px; font-size:8pt; font-weight:700;}}"
                f"QTabBar::tab:selected {{background:{C.get('accent','#3B82F6')}; color:white; border-color:{C.get('accent','#3B82F6')};}}"
                f"QTabBar::tab:hover:!selected {{background:{C.get('panel2','#1E2D40')};}}")

    def _table_style(self):
        return (f"QTableWidget {{background:{C.get('input','#141F2E')}; color:{C.get('text','#F1F5F9')}; border:1px solid {C.get('border','#2D3F55')}; border-radius:6px; gridline-color:{C.get('border','#2D3F55')}; font-size:8pt;}}"
                f"QHeaderView::section {{background:{C.get('panel2','#1E2D40')}; color:{C.get('text_dim','#94A3B8')}; border:none; border-bottom:1px solid {C.get('border','#2D3F55')}; padding:4px; font-weight:700;}}"
                f"QTableWidget::item:selected {{background:{C.get('accent','#3B82F6')}; color:white;}}")

    def _build_tab_validar(self):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(6,8,6,6); lay.setSpacing(6)
        lay.addWidget(_section_label("Resultado de validación","accent"))
        # Fila: botón Validar (la precisión de superposición se eliminó;
        #    ahora se usa un valor fijo interno, ver _get_overlap_precision)
        prec_row = QHBoxLayout()
        prec_row.setSpacing(4)

        self._btn_revalidar = QPushButton("🔄 Validar")
        self._btn_revalidar.setStyleSheet(_btn_style("accent"))
        self._btn_revalidar.setToolTip(
            "Re-ejecutar validación con la precisión seleccionada.\n"
            "Este control permanece SIEMPRE ACTIVO mientras haya polígonos cargados.")
        self._btn_revalidar.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._btn_revalidar.setFixedHeight(26)
        self._btn_revalidar.clicked.connect(self.run_validation)
        prec_row.addWidget(self._btn_revalidar, stretch=1)
        lay.addLayout(prec_row)
        # Spinner indeterminado (visible solo durante el cálculo)
        self._val_spinner = QProgressBar()
        self._val_spinner.setRange(0, 0)
        self._val_spinner.setFixedHeight(6)
        self._val_spinner.setTextVisible(False)
        self._val_spinner.setVisible(False)
        self._val_spinner.setStyleSheet(
            f"QProgressBar {{background:{C.get('border','#2D3F55')};"
            f" border:none; border-radius:3px;}}"
            f"QProgressBar::chunk {{background:{C.get('accent','#3B82F6')};"
            f" border-radius:3px;}}"
        )
        lay.addWidget(self._val_spinner)
        self.val_text = QTextEdit()
        self.val_text.setReadOnly(True); self.val_text.setMinimumHeight(120)
        self.val_text.setStyleSheet(f"QTextEdit {{background:{C.get('log_bg','#0A1220')}; color:{C.get('text','#F1F5F9')}; border:1px solid {C.get('border','#2D3F55')}; border-radius:6px; font-family:'Consolas','Menlo',monospace; font-size:8.5pt;}}")
        self.val_text.setHtml(f"<span style='color:{C.get('text_muted','#64748B')}'>Genere los shapefiles para ejecutar la validación automática…</span>")
        lay.addWidget(self.val_text, stretch=1)
        self.val_table = QTableWidget(0, 6)
        self.val_table.setHorizontalHeaderLabels(["Polígono","Tipo","Fila Excel","Ubicación","Descripción","Estado"])
        self.val_table.setStyleSheet(self._table_style())
        self.val_table.verticalHeader().setVisible(False)
        self.val_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.val_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.val_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.val_table.setMinimumHeight(110)
        lay.addWidget(self.val_table, stretch=1)
        self.btn_fix_all = _mk_btn("✅  Corregir todo y regenerar","Aplica correcciones automáticas y regenera el shapefile.","success")
        self.btn_fix_all.clicked.connect(self._on_fix_all); lay.addWidget(self.btn_fix_all)
        self.btn_export_report = _mk_btn("📋  Exportar reporte detallado","Guarda un reporte HTML profesional con análisis completo.","normal")
        self.btn_export_report.clicked.connect(self._on_export_report); lay.addWidget(self.btn_export_report)
        self.btn_view_error = _mk_btn("🛑  Ver error en mapa","Muestra el polígono afectado con el punto del error.","normal")
        self.btn_view_error.clicked.connect(self._on_view_error); lay.addWidget(self.btn_view_error)
        return w

    def _build_tab_analisis(self):
        w = QWidget(); lay = QVBoxLayout(w); lay.setContentsMargins(6,8,6,6); lay.setSpacing(5)
        lay.addWidget(_section_label("Métricas por polígono","accent"))
        self.metrics_table = QTableWidget(0, 8)
        self.metrics_table.setHorizontalHeaderLabels(["ID","Nombre","Área (m²)","Perím (m)","Compac.","Vért.","Cx","Cy"])
        self.metrics_table.setStyleSheet(self._table_style())
        self.metrics_table.verticalHeader().setVisible(False)
        self.metrics_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metrics_table.setMinimumHeight(120)
        lay.addWidget(self.metrics_table, stretch=1)
        self.btn_metrics_csv = _mk_btn("📊  Exportar métricas CSV","Guarda la tabla de métricas como CSV.","normal")
        self.btn_metrics_csv.clicked.connect(self._export_metrics_csv); lay.addWidget(self.btn_metrics_csv)
        # Operaciones entre polígonos
        lay.addWidget(_section_label("Operaciones entre polígonos","accent2"))
        ab_row = QHBoxLayout(); ab_row.addWidget(QLabel("A:"))
        self.cb_poly_a = QComboBox(); ab_row.addWidget(self.cb_poly_a, stretch=1)
        ab_row.addWidget(QLabel("B:"))
        self.cb_poly_b = QComboBox(); ab_row.addWidget(self.cb_poly_b, stretch=1)
        lay.addLayout(ab_row)
        ops_ok = _HAS_SHAPELY; ops_tip = "" if ops_ok else "\n⚠ Instale: pip install shapely"
        ops_row = QHBoxLayout(); ops_row.setSpacing(3)
        self.btn_union = _mk_btn("∪","Unión"+ops_tip,"normal",ops_ok)
        self.btn_inter = _mk_btn("∩","Intersección"+ops_tip,"normal",ops_ok)
        self.btn_diff  = _mk_btn("A−B","Diferencia"+ops_tip,"normal",ops_ok)
        self.btn_symd  = _mk_btn("⊕","Diferencia simétrica"+ops_tip,"normal",ops_ok)
        self.btn_union.clicked.connect(lambda: self._spatial_op("union"))
        self.btn_inter.clicked.connect(lambda: self._spatial_op("intersection"))
        self.btn_diff.clicked.connect(lambda: self._spatial_op("difference"))
        self.btn_symd.clicked.connect(lambda: self._spatial_op("symmetric_difference"))
        for b in (self.btn_union,self.btn_inter,self.btn_diff,self.btn_symd):
            b.setMinimumWidth(0); ops_row.addWidget(b)
        lay.addLayout(ops_row)
        lay.addWidget(_section_label("Buffer","accent3"))
        buf_row = QHBoxLayout(); buf_row.addWidget(QLabel("Dist (m):"))
        self.spin_buffer = QDoubleSpinBox(); self.spin_buffer.setRange(-10000,10000); self.spin_buffer.setValue(10); self.spin_buffer.setDecimals(2)
        buf_row.addWidget(self.spin_buffer)
        self.cb_buffer_poly = QComboBox(); buf_row.addWidget(self.cb_buffer_poly, stretch=1)
        lay.addLayout(buf_row)
        self.btn_buffer = _mk_btn("⬡  Generar buffer","Buffer de la distancia indicada"+ops_tip,"normal",ops_ok)
        self.btn_buffer.clicked.connect(self._make_buffer); lay.addWidget(self.btn_buffer)
        lay.addWidget(_section_label("Centroide y bounding box","accent"))
        cb_row = QHBoxLayout(); cb_row.setSpacing(4)
        self.btn_centroids = _mk_btn("⊕  Centroides","Muestra los centroides sobre el preview.","normal")
        self.btn_centroids.clicked.connect(self._show_centroids)
        self.btn_bboxes = _mk_btn("⬜  Bounding boxes","Muestra rectángulos envolventes.","normal")
        self.btn_bboxes.clicked.connect(self._show_bboxes)
        cb_row.addWidget(self.btn_centroids); cb_row.addWidget(self.btn_bboxes)
        lay.addLayout(cb_row)
        self.btn_clear_overlay = _mk_btn("🧹  Limpiar capas temporales","Quita buffers, centroides, etc. del preview.","normal")
        self.btn_clear_overlay.clicked.connect(self._clear_analysis_overlays); lay.addWidget(self.btn_clear_overlay)
        lay.addStretch()
        return w

    # API pública
    def set_preview_panel(self, preview): self._preview = preview
    def set_host_panel(self, panel): self._host_panel = panel

    def set_panel_enabled(self, enabled):
        self._panel_active = bool(enabled)
        try:
            if getattr(self,"tabs",None): self.tabs.setEnabled(enabled)
        except Exception: pass
        try:
            if getattr(self,"_lbl_status",None):
                if enabled:
                    self._lbl_status.setText("✅ Activo · shapefile generado")
                    self._lbl_status.setStyleSheet(f"color:#10B981; font-size:{scf(8)}pt; font-weight:700;")
                else:
                    self._lbl_status.setText("⏳ Esperando generar shapefile…")
                    self._lbl_status.setStyleSheet(f"color:#F59E0B; font-size:{scf(8)}pt; font-weight:700;")
        except Exception: pass
        if enabled: self._set_enabled_state(self._has_data)

    def set_polygons(self, rings, names=None):
        self._polygons = [list(r) for r in (rings or [])]
        self._final_rings = [list(r) for r in self._polygons]
        self._names = list(names) if (names and len(names)==len(self._polygons)) else [f"Polígono {i+1}" for i in range(len(self._polygons))]
        self._has_data = bool(self._polygons)
        self._set_enabled_state(self._has_data)
        self._refresh_combos()
        self._refresh_metrics()
        if self._has_data and not self._validation:
            self.run_validation()

    def set_validation_results(self, results, final_rings=None):
        self._validation = list(results or [])
        if final_rings: self._final_rings = [list(r) for r in final_rings]
        self._render_validation()

    def reset_validation(self):
        """Limpia por completo el apartado 'Resultado de validación':
        borra el texto, vacía la tabla y descarta los datos en memoria.
        Lo invoca el botón 'Limpiar' del panel anfitrión para mantener un
        comportamiento consistente en toda la interfaz."""
        self._validation = []
        self._final_rings = []
        self._polygons = []
        self._has_data = False
        try:
            self.val_text.setHtml(
                f"<span style='color:{C.get('text_muted','#64748B')}'>"
                "Genere los shapefiles para ejecutar la validación "
                "automática…</span>")
        except Exception:
            pass
        try:
            self.val_table.setRowCount(0)
        except Exception:
            pass
        try:
            self._set_enabled_state(False)
            self.set_panel_enabled(False)
        except Exception:
            pass

    def run_validation(self):
        if not self._polygons: return
        # Mostrar spinner y bloquear botón mientras calcula
        try:
            self._val_spinner.setVisible(True)
            self._btn_revalidar.setEnabled(False)
            QApplication.processEvents()
        except Exception:
            pass
        try:
            prec = self._get_overlap_precision()
            finals, results = gv.validate_polygons(
                self._polygons, apply_corrections=True, overlap_tolerance=prec)
            self._final_rings = finals
            self._validation  = results
            self._render_validation()
        except Exception as e:
            self._log(f"Error en validación: {e}", "err")
        finally:
            try:
                self._val_spinner.setVisible(False)
                self._btn_revalidar.setEnabled(True)
            except Exception:
                pass

    def _get_overlap_precision(self) -> float:
        """Precisión de superposición fija (sin control en la interfaz).
        0.00000001 m² es el valor estándar usado por la validación."""
        return 0.00000001


    def _set_enabled_state(self, enabled):
        for n in ("btn_fix_all","btn_export_report","btn_view_error","btn_metrics_csv",
                  "btn_centroids","btn_bboxes","btn_clear_overlay"):
            b = getattr(self,n,None)
            if b: b.setEnabled(enabled)
        for b in (getattr(self,"btn_union",None),getattr(self,"btn_inter",None),
                  getattr(self,"btn_diff",None),getattr(self,"btn_symd",None),
                  getattr(self,"btn_buffer",None)):
            if b: b.setEnabled(enabled and _HAS_SHAPELY)
        # Botón Validar: SIEMPRE activo si hay polígonos cargados
        always_on = bool(self._polygons)
        b = getattr(self, "_btn_revalidar", None)
        if b: b.setEnabled(always_on)

    def _toggle_collapse(self):
        self._collapsed = not self._collapsed
        if self._collapsed:
            self._body.setVisible(False); self.btn_collapse.setText("◀"); self._hdr_title.setText("🗂")
            self.setMinimumWidth(self.WIDTH_COLLAPSED); self.setMaximumWidth(self.WIDTH_COLLAPSED)
        else:
            self._body.setVisible(True); self.btn_collapse.setText("▶"); self._hdr_title.setText("🗂  HERRAMIENTAS GIS")
            self.setMinimumWidth(self.WIDTH_COLLAPSED)
            target = self.WIDTH_WIDE if self._expanded_wide else self.WIDTH_NORMAL
            self.setMaximumWidth(self.WIDTH_WIDE); self.resize(target, self.height())

    def _toggle_wide(self):
        if self._collapsed: self._toggle_collapse()
        self._expanded_wide = not self._expanded_wide
        target = self.WIDTH_WIDE if self._expanded_wide else self.WIDTH_NORMAL
        self.setMaximumWidth(self.WIDTH_WIDE); self.resize(target, self.height())

    def _render_log_validacion(self):
        """Pinta la bitácora coloreada de la validación."""
        col_err="#EF4444"; col_warn="#F59E0B"; col_ok="#10B981"; col_info=C.get("log_info","#60A5FA")
        parts=["<div style='font-family:Consolas,monospace; font-size:8.5pt;'>"]
        for r in self._validation:
            for level,msg in r.get("messages",[]):
                color={"err":col_err,"warn":col_warn,"ok":col_ok,"info":col_info}.get(level,col_info)
                parts.append(f"<div style='color:{color}; margin:1px 0;'>{html.escape(msg)}</div>")
        parts.append("</div>"); self.val_text.setHtml("".join(parts))

    def _coord_str(self, idx1, vidx):
        """Devuelve 'V{n} (x, y)' si hay coordenada disponible."""
        try:
            ring=self._polygons[idx1-1]; base=ring[:-1] if (len(ring)>1 and ring[0]==ring[-1]) else ring
            if vidx is not None and 0<=vidx<len(base):
                x,y=base[vidx]; return f"V{vidx+1} ({x:,.2f}, {y:,.2f})"
        except Exception: pass
        return "—"

    def _filas_hallazgos(self, r, idx, row_excel, rows):
        """Agrega las filas de hallazgos de un resultado de validación."""
        if r.get("degenerate"):
            rows.append((idx,"Degenerado",row_excel,"Todo el polígono","Menos de 3 vértices distintos","❌")); self._val_row_targets.append((idx,None))
        if r.get("duplicates_removed"):
            positions=r.get("duplicate_positions",[]); first_v=positions[0] if positions else None
            rows.append((idx,"Duplicados",row_excel,self._coord_str(idx,first_v),f"{r['duplicates_removed']} vértice(s) en {positions}","🔧")); self._val_row_targets.append((idx,first_v))
        if r.get("orientation_fixed"):
            rows.append((idx,_LBL_ORIENTACION,row_excel,_LBL_ANILLO_COMPLETO,"Horario → antihorario","🔧")); self._val_row_targets.append((idx,None))
        if r.get("self_intersection"):
            est="🔧" if r.get("self_intersection_fixed") else "❌"
            rows.append((idx,_LBL_AUTOINTERSEC,row_excel,_LBL_ANILLO_COMPLETO,"Corregida con buffer(0)" if r.get("self_intersection_fixed") else "No corregible automáticamente",est)); self._val_row_targets.append((idx,None))
        for j in r.get("overlap_with",[]):
            ar=r.get("overlap_areas",{}).get(j,0.0)
            rows.append((idx,_LBL_SUPERPOSICION,row_excel,f"Con polígono {j}",f"Con polígono {j} — {ar:,.2f} m²","⚠")); self._val_row_targets.append((idx,None))
        if r.get("valid_final"):
            rows.append((idx,"OK",row_excel,"—","Sin observaciones","✅")); self._val_row_targets.append((idx,None))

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

    def _render_validation(self):
        """Genera la bitácora y la tabla de hallazgos de la validación."""
        if not self._validation: return
        self._render_log_validacion()
        rows=[]; self._val_row_targets=[]
        for r in self._validation:
            self._filas_hallazgos(r, r["polygon_index"], r.get("excel_row","—"), rows)
        self.val_table.setRowCount(0)
        for ridx,(pid,tipo,fila,ubic,desc,est) in enumerate(rows):
            self.val_table.insertRow(ridx)
            color = self._color_fila_hallazgo(tipo, est)
            for cidx,val in enumerate((str(pid),tipo,str(fila),ubic,desc,est)):
                item=QTableWidgetItem(val)
                if color is not None:
                    item.setForeground(color)
                self.val_table.setItem(ridx,cidx,item)
        self.val_table.resizeColumnsToContents()
        self._refresh_metrics()

    def _on_fix_all(self):
        self.run_validation(); self.corrections_requested.emit(True)
        StyledMessageBox.information(self,"Correcciones aplicadas","Se aplicaron todas las correcciones automáticas posibles.")

    def _on_goto_row(self):
        pass  # Función eliminada — mantenida como stub para compatibilidad

    def _on_export_report(self):
        if not self._validation:
            StyledMessageBox.information(self,"Sin datos","No hay resultados de validación."); return
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar reporte detallado", "reporte_gis.html", "HTML (*.html)")
        if not path: return
        try:
            self._write_rich_html_report(path)
            StyledMessageBox.information(self,"Reporte guardado", f"Reporte detallado guardado en:\n{path}")
        except Exception as e:
            StyledMessageBox.warning(self,"Error",f"No se pudo guardar:\n{e}")

    @staticmethod
    def _badge_html(text, kind):
        """Insignia HTML con el estilo del reporte."""
        return f'<span class="badge badge-{kind}">{text}</span>'

    def _reporte_encabezado(self, ts, n_total, contadores):
        """Encabezado del reporte con la franja de indicadores."""
        n_ok, n_err, n_dup, n_ori, n_ovl, n_deg = contadores
        css = """
        body{font-family:'Segoe UI',Arial,sans-serif;background:#0f1923;color:#f1f5f9;margin:0;padding:24px;}
        h1{color:#3b82f6;font-size:22px;border-bottom:2px solid #2d3f55;padding-bottom:10px;}
        h2{color:#60a5fa;font-size:15px;margin-top:28px;}
        .kpi-row{display:flex;gap:12px;margin:16px 0;}
        .kpi{background:#1e2d40;border:1px solid #2d3f55;border-radius:8px;padding:14px 20px;flex:1;text-align:center;}
        .kpi .val{font-size:28px;font-weight:800;}
        .kpi .lbl{font-size:11px;color:#94a3b8;margin-top:4px;}
        .ok{color:#10b981;} .warn{color:#f59e0b;} .err{color:#ef4444;} .info{color:#60a5fa;}
        table{width:100%;border-collapse:collapse;margin:10px 0;font-size:12px;}
        th{background:#1e2d40;color:#94a3b8;padding:8px 10px;text-align:left;border-bottom:1px solid #2d3f55;}
        td{padding:7px 10px;border-bottom:1px solid #1e2d40;vertical-align:top;}
        tr:hover td{background:#1a2535;}
        .badge{display:inline-block;padding:2px 8px;border-radius:12px;font-size:11px;font-weight:700;}
        .badge-ok{background:#064e3b;color:#10b981;} .badge-warn{background:#451a03;color:#f59e0b;}
        .badge-err{background:#450a0a;color:#ef4444;} .badge-fix{background:#1e3a5f;color:#60a5fa;}
        .section{background:#1a2535;border:1px solid #2d3f55;border-radius:8px;padding:16px;margin:12px 0;}
        .metric-block{background:#141f2e;border-radius:6px;padding:10px 14px;margin:6px 0;font-size:12px;}
        pre{background:#0a1220;color:#93c5fd;padding:12px;border-radius:6px;font-size:11px;overflow-x:auto;}
        """
        return f"""<!DOCTYPE html><html lang="es"><head>
<meta charset="utf-8"><title>Reporte GIS — {ts}</title>
<style>{css}</style></head><body>
<h1>📊 Reporte de control de calidad GIS</h1>
<p style="color:#64748b;font-size:12px;">Generado: {ts} &nbsp;·&nbsp; {n_total} polígono(s) analizados</p>

<div class="kpi-row">
  <div class="kpi"><div class="val ok">{n_ok}</div><div class="lbl">✅ Válidos</div></div>
  <div class="kpi"><div class="val {'err' if n_err else 'ok'}">{n_err}</div><div class="lbl">⚠ Con observaciones</div></div>
  <div class="kpi"><div class="val {'warn' if n_dup else 'ok'}">{n_dup}</div><div class="lbl">🔴 Dup. eliminados</div></div>
  <div class="kpi"><div class="val {'warn' if n_ori else 'ok'}">{n_ori}</div><div class="lbl">🔄 Orientación</div></div>
  <div class="kpi"><div class="val {'warn' if n_ovl else 'ok'}">{n_ovl}</div><div class="lbl">⬜ Superposiciones</div></div>
  <div class="kpi"><div class="val {'err' if n_deg else 'ok'}">{n_deg}</div><div class="lbl">❌ Degenerados</div></div>
</div>
"""

    @staticmethod
    def _tipos_observacion(r):
        """Lista los tipos de observación encontrados en un polígono."""
        typs = []
        if r.get("duplicates_removed"): typs.append("Dup. vértices")
        if r.get("orientation_fixed"):  typs.append(_LBL_ORIENTACION)
        if r.get("self_intersection"):  typs.append(_LBL_AUTOINTERSEC)
        if r.get("overlap_with"):       typs.append(f"Superposición(es): {len(r['overlap_with'])}")
        if r.get("degenerate"):         typs.append("Degenerado")
        return typs

    def _reporte_tabla_resumen(self, body_parts, rings, gv):
        """Agrega la tabla resumen por polígono."""
        body_parts.append('<h2>📋 Resumen por polígono</h2>')
        body_parts.append(_HTML_SECCION_TABLA)
        body_parts.append('<tr><th>#</th><th>Polígono</th><th>Estado</th><th>Tipo(s) de observación</th><th>Área (m²)</th><th>Perímetro (m)</th><th>Vértices</th><th>Corrección aplicada</th></tr>')
        for r in self._validation:
            idx = r["polygon_index"]
            name = self._names[idx-1] if (idx-1) < len(self._names) else f"P{idx}"
            typs = self._tipos_observacion(r)
            valid = r.get("valid_final", True)
            est_badge = self._badge_html("✅ OK","ok") if valid else self._badge_html("⚠ Obs.","warn")
            tipos_txt = ", ".join(typs) if typs else "—"
            hubo_corr = any([r.get("duplicates_removed"), r.get("orientation_fixed"),
                             r.get("self_intersection_fixed")])
            corr = self._badge_html("✅ Sí","fix") if hubo_corr else "—"
            ring = rings[idx-1] if (idx-1) < len(rings) else []
            try:
                area, perim = gv.polygon_area_perimeter(ring)
                nv = gv.n_distinct_vertices(ring)
                area_s = f"{area:,.4f}"; perim_s = f"{perim:,.4f}"; nv_s = str(nv)
            except Exception:
                area_s = perim_s = nv_s = "—"
            body_parts.append(
                f'<tr><td>{idx}</td><td>{html.escape(name)}</td>'
                f'<td>{est_badge}</td><td>{html.escape(tipos_txt)}</td>'
                f'<td style="text-align:right">{area_s}</td>'
                f'<td style="text-align:right">{perim_s}</td>'
                f'<td style="text-align:center">{nv_s}</td>'
                f'<td>{corr}</td></tr>')
        body_parts.append(_HTML_CIERRE_TABLA)

    def _reporte_tabla_superposiciones(self, body_parts, rings, gv):
        """Agrega la tabla comparativa de superposiciones, si las hay."""
        overlaps = [(r, j, a) for r in self._validation
                    for j, a in r.get("overlap_areas", {}).items()]
        if not overlaps:
            return
        body_parts.append('<h2>⬜ Análisis comparativo de superposiciones</h2>')
        body_parts.append(_HTML_SECCION_TABLA)
        body_parts.append('<tr><th>Polígono A</th><th>Polígono B</th>'
                          '<th>Área superposición (m²)</th><th>% de A</th><th>% de B</th><th>Acción recomendada</th></tr>')
        for r, j, area_ovl in overlaps:
            body_parts.append(self._fila_superposicion(r, j, area_ovl, rings, gv))
        body_parts.append(_HTML_CIERRE_TABLA)

    def _fila_superposicion(self, r, j, area_ovl, rings, gv):
        """Fila de la tabla comparativa para un par de polígonos solapados."""
        ia = r["polygon_index"]
        name_a = self._names[ia-1] if (ia-1)<len(self._names) else f"P{ia}"
        name_b = self._names[j-1]  if (j-1) <len(self._names) else f"P{j}"
        ring_a = rings[ia-1] if (ia-1)<len(rings) else []
        ring_b = rings[j-1]  if (j-1) <len(rings) else []
        try:
            area_a,_ = gv.polygon_area_perimeter(ring_a)
            area_b,_ = gv.polygon_area_perimeter(ring_b)
            pct_a = f"{area_ovl/area_a*100:.3f}%" if area_a else "—"
            pct_b = f"{area_ovl/area_b*100:.3f}%" if area_b else "—"
        except Exception:
            pct_a = pct_b = "—"
        return (
            f'<tr><td>{html.escape(name_a)}</td><td>{html.escape(str(name_b))}</td>'
            f'<td style="text-align:right;color:#f59e0b">{area_ovl:,.6f}</td>'
            f'<td style="text-align:right">{pct_a}</td>'
            f'<td style="text-align:right">{pct_b}</td>'
            '<td style="color:#94a3b8;font-size:11px">Revisar límites en CAD/GIS — sin corrección automática</td></tr>')

    def _coords_primer_duplicado(self, rings, idx, positions):
        """Coordenadas del primer vértice duplicado del polígono."""
        if not positions:
            return "—"
        ring = rings[idx-1] if (idx-1) < len(rings) else []
        try:
            base = ring[:-1] if (len(ring)>1 and ring[0]==ring[-1]) else ring
            vp = positions[0]
            if 0 <= vp < len(base):
                x, y = base[vp]
                return f"V{vp+1}: E={x:,.4f} N={y:,.4f}"
        except Exception:
            pass
        return "—"

    def _reporte_tabla_duplicados(self, body_parts, rings):
        """Agrega la tabla con el detalle de vértices duplicados."""
        dups = [r for r in self._validation if r.get("duplicates_removed")]
        if not dups:
            return
        body_parts.append('<h2>🔴 Detalle de vértices duplicados eliminados</h2>')
        body_parts.append(_HTML_SECCION_TABLA)
        body_parts.append('<tr><th>Polígono</th><th>N° duplicados</th><th>Posiciones (índice)</th><th>Coordenadas del 1er vértice dup.</th><th>Estado corrección</th></tr>')
        for r in dups:
            idx = r["polygon_index"]
            name = self._names[idx-1] if (idx-1)<len(self._names) else f"P{idx}"
            positions = r.get("duplicate_positions", [])
            coords_txt = self._coords_primer_duplicado(rings, idx, positions)
            pos_txt = ", ".join(f"V{p+1}" for p in positions) if positions else "—"
            body_parts.append(
                f'<tr><td>{html.escape(name)}</td><td style="text-align:center;color:#ef4444">{r["duplicates_removed"]}</td>'
                f'<td>{html.escape(pos_txt)}</td><td style="font-family:monospace">{html.escape(coords_txt)}</td>'
                f'<td>{self._badge_html("✅ Eliminados","fix")}</td></tr>')
        body_parts.append(_HTML_CIERRE_TABLA)

    def _reporte_tabla_metricas(self, body_parts, rings, gv):
        """Agrega la tabla con las métricas geométricas de cada polígono."""
        body_parts.append('<h2>📐 Métricas geométricas detalladas</h2>')
        body_parts.append(_HTML_SECCION_TABLA)
        body_parts.append('<tr><th>#</th><th>Nombre</th><th>Área (m²)</th><th>Área (ha)</th>'
                          '<th>Perímetro (m)</th><th>Compacidad</th><th>Vértices distintos</th>'
                          '<th>Centroide X</th><th>Centroide Y</th></tr>')
        for i, ring in enumerate(rings):
            try:
                area,perim = gv.polygon_area_perimeter(ring)
                comp = gv.compactness(area,perim)
                cx,cy = gv.centroid(ring)
                nv = gv.n_distinct_vertices(ring)
                name = self._names[i] if i<len(self._names) else f"P{i+1}"
                body_parts.append(
                    f'<tr><td>{i+1}</td><td>{html.escape(name)}</td>'
                    f'<td style="text-align:right">{area:,.6f}</td>'
                    f'<td style="text-align:right">{area/10000:,.8f}</td>'
                    f'<td style="text-align:right">{perim:,.6f}</td>'
                    f'<td style="text-align:right">{comp:.6f}</td>'
                    f'<td style="text-align:center">{nv}</td>'
                    f'<td style="text-align:right;font-family:monospace">{cx:,.4f}</td>'
                    f'<td style="text-align:right;font-family:monospace">{cy:,.4f}</td></tr>')
            except Exception:
                pass
        body_parts.append(_HTML_CIERRE_TABLA)

    def _write_rich_html_report(self, path: str):
        """Genera un reporte HTML profesional con análisis completo y tablas."""
        from core import gis_validation as gv
        import datetime

        rings = self._final_rings or self._polygons
        n_total = len(self._validation)
        n_ok    = sum(1 for r in self._validation if r.get("valid_final"))
        contadores = (
            n_ok,
            n_total - n_ok,
            sum(1 for r in self._validation if r.get("duplicates_removed")),
            sum(1 for r in self._validation if r.get("orientation_fixed")),
            sum(1 for r in self._validation if r.get("overlap_with")),
            sum(1 for r in self._validation if r.get("degenerate")),
        )
        ts = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        body_parts = [self._reporte_encabezado(ts, n_total, contadores)]
        self._reporte_tabla_resumen(body_parts, rings, gv)
        self._reporte_tabla_superposiciones(body_parts, rings, gv)
        self._reporte_tabla_duplicados(body_parts, rings)
        self._reporte_tabla_metricas(body_parts, rings, gv)
        body_parts.append('<p style="color:#334155;font-size:11px;margin-top:32px;border-top:1px solid #1e2d40;padding-top:10px;">'
                          f'Suite GIS · Reporte generado automáticamente · {ts}</p>')
        body_parts.append('</body></html>')

        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(body_parts))

    def _on_view_error(self):
        row=self.val_table.currentRow()
        if row<0: StyledMessageBox.information(self,"Seleccione","Seleccione una fila."); return
        targets=getattr(self,"_val_row_targets",[])
        if row>=len(targets): return
        idx1,vidx=targets[row]
        if not (1<=idx1<=len(self._polygons)): return
        tipo=""; desc=""
        try: tipo=self.val_table.item(row,1).text(); desc=self.val_table.item(row,4).text()
        except Exception: pass
        try: self._open_error_view(idx1,vidx,tipo,desc)
        except Exception as e: StyledMessageBox.warning(self,"Vista de error",f"No se pudo abrir:\n{e}")

    def _open_error_view(self,idx1,vidx,tipo,desc):
        try:
            import matplotlib; matplotlib.use("QtAgg"); import matplotlib.pyplot as plt
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        except Exception: StyledMessageBox.warning(self,"matplotlib","Instale matplotlib."); return
        from core import map_overlays as mo
        ring=self._polygons[idx1-1]; base=ring[:-1] if (len(ring)>1 and ring[0]==ring[-1]) else list(ring)
        dlg=QDialog(self); dlg.setWindowTitle(f"🛑 Error polígono {idx1} — {tipo}"); dlg.resize(sc(720),sc(620))
        dlg.setStyleSheet(f"QDialog {{background:{C.get('panel','#0F1A2A')};}}"); v=QVBoxLayout(dlg)
        info=QLabel(f"<b>Polígono {idx1}</b> — {html.escape(tipo)}<br>{html.escape(desc)}")
        info.setStyleSheet(f"color:{C.get('text','#F1F5F9')}; font-size:9.5pt; padding:6px;"); info.setWordWrap(True); v.addWidget(info)
        fig=plt.Figure(figsize=(6,5)); canvas=FigureCanvas(fig); v.addWidget(canvas,stretch=1)
        ax=fig.add_subplot(111); ax.set_facecolor("#FFFFFF")
        xs=[p[0] for p in base]+[base[0][0]]; ys=[p[1] for p in base]+[base[0][1]]
        ax.fill(xs,ys,alpha=0.20,color="#3B82F6",zorder=2); ax.plot(xs,ys,color="#1D4ED8",linewidth=1.8,zorder=3)
        ax.scatter([p[0] for p in base],[p[1] for p in base],s=28,color="#1D4ED8",zorder=4)
        if vidx is not None and 0<=vidx<len(base):
            ex,ey=base[vidx]; ax.scatter([ex],[ey],s=180,facecolor="none",edgecolor="#EF4444",linewidths=2.5,zorder=6)
            ax.annotate(f"Error V{vidx+1}",xy=(ex,ey),xytext=(12,12),textcoords="offset points",color="#B91C1C",fontsize=9,fontweight="bold",bbox={"boxstyle": 'round,pad=0.25', "fc": '#FEE2E2', "ec": '#EF4444'},arrowprops={"arrowstyle": '->', "color": '#EF4444'})
        ax.set_aspect("equal","box"); ax.grid(True,color="#CBD5E1",linewidth=0.6,linestyle="--",alpha=0.6)
        try: mo.apply_coord_frame(ax,font_size=8); mo.draw_north(ax)
        except Exception: pass
        fig.subplots_adjust(bottom=0.18); canvas.draw_idle()
        bb=QDialogButtonBox(QDialogButtonBox.StandardButton.Close); bb.rejected.connect(dlg.reject)
        v.addWidget(bb); dlg.exec()

    def _refresh_combos(self):
        for cb in (getattr(self,"cb_poly_a",None),getattr(self,"cb_poly_b",None),getattr(self,"cb_buffer_poly",None)):
            if cb is None: continue
            cb.blockSignals(True); cb.clear()
            if cb is getattr(self,"cb_buffer_poly",None): cb.addItem("Todos",-1)
            for i,name in enumerate(self._names): cb.addItem(f"{i+1}. {name}",i)
            cb.blockSignals(False)

    def _refresh_metrics(self):
        rings=self._final_rings or self._polygons; self.metrics_table.setRowCount(0)
        for i,ring in enumerate(rings):
            area,perim=gv.polygon_area_perimeter(ring); comp=gv.compactness(area,perim)
            cx,cy=gv.centroid(ring); nv=gv.n_distinct_vertices(ring)
            self.metrics_table.insertRow(i)
            vals=[str(i+1),self._names[i] if i<len(self._names) else f"P{i+1}",_fmt_num(area),_fmt_num(perim),_fmt_num(comp),str(nv),_fmt_num(cx),_fmt_num(cy)]
            for c,vv in enumerate(vals): self.metrics_table.setItem(i,c,QTableWidgetItem(vv))
        self.metrics_table.resizeColumnsToContents()

    def _export_metrics_csv(self):
        rings=self._final_rings or self._polygons
        if not rings: StyledMessageBox.information(self,"Sin datos","No hay métricas."); return
        path,_=QFileDialog.getSaveFileName(self,"Exportar métricas","metricas.csv","CSV (*.csv)")
        if not path: return
        try:
            import csv
            with open(path,"w",encoding="utf-8",newline="") as f:
                w=csv.writer(f); w.writerow(["id","nombre","area_m2","perimetro_m","compacidad","vertices","centroide_x","centroide_y"])
                for i,ring in enumerate(rings):
                    area,perim=gv.polygon_area_perimeter(ring); comp=gv.compactness(area,perim); cx,cy=gv.centroid(ring); nv=gv.n_distinct_vertices(ring)
                    name=self._names[i] if i<len(self._names) else f"P{i+1}"
                    w.writerow([i+1,name,f"{area:.4f}",f"{perim:.4f}",f"{comp:.6f}",nv,f"{cx:.4f}",f"{cy:.4f}"])
            StyledMessageBox.information(self,"Exportado",f"Métricas guardadas en:\n{path}")
        except Exception as e: StyledMessageBox.warning(self,"Error",f"No se pudo exportar:\n{e}")

    def _get_shapely_poly(self,idx):
        if not _HAS_SHAPELY: return None
        from shapely.geometry import Polygon
        rings=self._final_rings or self._polygons
        if not (0<=idx<len(rings)): return None
        ring=rings[idx]
        if len(ring)<3: return None
        try:
            p=Polygon(ring)
            if not p.is_valid: p=p.buffer(0)
            return p
        except Exception: return None

    def _spatial_op(self,op):
        if not _HAS_SHAPELY: return
        ia=self.cb_poly_a.currentData(); ib=self.cb_poly_b.currentData()
        if ia is None or ib is None: return
        pa=self._get_shapely_poly(ia); pb=self._get_shapely_poly(ib)
        if pa is None or pb is None: StyledMessageBox.warning(self,"Operación inválida","No se pudieron construir los polígonos."); return
        try: result=getattr(pa,op)(pb)
        except Exception as e: StyledMessageBox.warning(self,"Error",f"Operación falló:\n{e}"); return
        self._draw_temp_geometry(result,label=op)

    def _make_buffer(self):
        if not _HAS_SHAPELY: return
        sel=self.cb_buffer_poly.currentData(); dist=self.spin_buffer.value()
        targets=(range(len(self._final_rings or self._polygons)) if sel==-1 else [sel])
        from shapely.ops import unary_union; geoms=[]
        for i in targets:
            p=self._get_shapely_poly(i)
            if p is not None:
                try: geoms.append(p.buffer(dist))
                except Exception: pass
        if not geoms: return
        self._draw_temp_geometry(unary_union(geoms),label="buffer")

    def _draw_temp_geometry(self,geom,label=""):
        if self._preview is None or geom is None: return
        try:
            ax=self._preview._current_ax() if hasattr(self._preview,"_current_ax") else None
            if ax is None: return
            for art in getattr(self,"_analysis_artists",[]):
                try: art.remove()
                except Exception: pass
            self._analysis_artists=[]
            def _plot_polygon(poly):
                xs,ys=poly.exterior.xy
                ln,=ax.plot(list(xs),list(ys),color="#F97316",linewidth=2.0,zorder=60); self._analysis_artists.append(ln)
                fill=ax.fill(list(xs),list(ys),color="#F97316",alpha=0.2,zorder=59); self._analysis_artists.extend(fill)
            gt=geom.geom_type
            if gt=="Polygon" and not geom.is_empty: _plot_polygon(geom)
            elif gt=="MultiPolygon":
                for g in geom.geoms: _plot_polygon(g)
            if hasattr(self._preview,"canvas"): self._preview.canvas.draw_idle()
        except Exception as e: self._log(f"No se pudo dibujar: {e}","warn")

    def _show_centroids(self):
        if self._preview is None: return
        try:
            ax=self._preview._current_ax()
            if ax is None: return
            rings=self._final_rings or self._polygons; xs,ys=[],[]
            for ring in rings:
                cx,cy=gv.centroid(ring); xs.append(cx); ys.append(cy)
            sc2=ax.scatter(xs,ys,c="#F97316",marker="+",s=120,linewidths=2,zorder=61)
            self._analysis_artists=getattr(self,"_analysis_artists",[]); self._analysis_artists.append(sc2)
            self._preview.canvas.draw_idle()
        except Exception as e: self._log(f"Error centroides: {e}","warn")

    def _show_bboxes(self):
        if self._preview is None: return
        try:
            import matplotlib.patches as mpatches; ax=self._preview._current_ax()
            if ax is None: return
            rings=self._final_rings or self._polygons; self._analysis_artists=getattr(self,"_analysis_artists",[])
            for ring in rings:
                minx,miny,maxx,maxy=gv.bounding_box(ring)
                rect=mpatches.Rectangle((minx,miny),maxx-minx,maxy-miny,fill=False,edgecolor="#F97316",linewidth=1.4,linestyle="--",zorder=60)
                ax.add_patch(rect); self._analysis_artists.append(rect)
            self._preview.canvas.draw_idle()
        except Exception as e: self._log(f"Error bboxes: {e}","warn")

    def _clear_analysis_overlays(self):
        for art in getattr(self,"_analysis_artists",[]):
            try: art.remove()
            except Exception: pass
        self._analysis_artists=[]
        if self._preview is not None and hasattr(self._preview,"canvas"):
            try: self._preview.canvas.draw_idle()
            except Exception: pass

    def _cleanup_worker(self,worker):
        try:
            if worker in self._workers: self._workers.remove(worker)
        except Exception: pass

    def _log(self,msg,level="info"): self.log_message.emit(msg,level)

    def update_theme(self):
        self.setStyleSheet(f"background:{C.get('panel','#1A2535')};")
        if hasattr(self,"tabs"): self.tabs.setStyleSheet(self._tabs_style())
