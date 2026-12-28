# -*- coding: utf-8 -*-
"""
Pestaña «Revisión».

Muestra primero las tablas de diagnóstico y deja el mapa en una ventana
emergente que el usuario abre cuando lo necesita. Al cargar polígonos se
ejecuta la validación automáticamente y se llenan las tablas detalladas
con columnas Polígono, Tipo, Ubicación, Detectado, Corrección, Aplicada
y Estado, cubriendo vértices duplicados, orientación horaria a
antihoraria, auto-intersecciones y superposiciones entre polígonos.

La importación se hace con el botón «📥 Importar» (menú desplegable) y la
exportación con «📤 Exportar», que abre una ventana con opciones de
formato, qué exportar (original, corregido o ambos), carpeta, nombre
base, DPI y atributos. Todos los mensajes usan StyledMessageBox con el
tema oscuro de la suite.
"""
from __future__ import annotations
import os
import html
from typing import List, Tuple, Optional

from PySide6.QtCore import Signal, Qt
from PySide6.QtGui  import QCursor, QColor, QAction
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLabel, QPushButton,
    QFileDialog, QTableWidget, QTableWidgetItem,
    QHeaderView, QTextEdit, QAbstractItemView, QComboBox, QSplitter,
    QGroupBox, QDialog, QDialogButtonBox, QMenu, QToolButton,
)
from config.colors  import C, CRS_MAP
from core.scaling   import sc, scf
from core.styles    import _set_pointer, _add_tooltip
from core           import gis_validation as gv
from workers.gis_io import WorkerImportLayer, WorkerExportLayers, list_gpkg_layers
from widgets.preview_panel    import PreviewPanel
from dialogs.styled_messagebox import StyledMessageBox
from dialogs.export_dialog    import ExportDialog
from dialogs.import_dialog    import ImportDialog
from dialogs.comparacion_window import VentanaComparacion

# Literales repetidos en mensajes y en la tabla de validación.
_TIT_SIN_POLIGONOS = "Sin polígonos"
_LBL_ORIENTACION = "Orientación"
_LBL_ANILLO_COMPLETO = "Anillo completo"
_LBL_AUTOINTERSEC = "Auto-intersección"
_LBL_SUPERPOSICION = "Superposición"


# Helpers de detección de dependencias
def _has(mod):
    try: __import__(mod); return True
    except Exception: return False

_HAS_GEOPANDAS = _has("geopandas")
_HAS_FIONA     = _has("fiona")
_HAS_SHAPELY   = _has("shapely")
_HAS_PYPROJ    = _has("pyproj")
_HAS_EZDXF     = _has("ezdxf")
_HAS_SIMPLEKML = _has("simplekml")


# Helpers de estilo
BTN_TMPL = """
QPushButton {{
    background:{bg}; color:{text}; border:1px solid {border};
    border-radius:{r}px; padding:{pv}px {ph}px;
    font-size:{fs}pt; font-weight:700;
}}
QPushButton:hover   {{ background:{hover}; border-color:{accent}; }}
QPushButton:pressed {{ background:{pressed}; }}
QPushButton:disabled{{ background:{dis}; color:{dis_text}; border-color:{dis_b}; }}
QPushButton::menu-indicator {{
    image: none;
    subcontrol-position: right center;
    subcontrol-origin: padding;
    right: 6px;
}}
"""

def _btn(kind="normal", radius=6, pv=6, ph=12, fs=9.0):
    accent = C.get("accent","#3B82F6")
    if kind == "accent":
        bg=accent; text="#FFF"; hover=C.get("btn_hover","#2563EB"); pressed=C.get("accent3","#7C3AED")
    elif kind == "success":
        bg=C.get("accent2","#10B981"); text="#FFF"; hover=C.get("success","#22C55E"); pressed=bg
    elif kind == "warn":
        bg=C.get("warn","#F59E0B"); text="#0F1923"; hover="#D97706"; pressed="#B45309"
    elif kind == "danger":
        bg=C.get("danger","#EF4444"); text="#FFF"; hover="#DC2626"; pressed="#B91C1C"
    elif kind == "purple":
        bg="#8B5CF6"; text="#FFF"; hover="#7C3AED"; pressed="#6D28D9"
    elif kind == "teal":
        bg="#0EA5E9"; text="#FFF"; hover="#0284C7"; pressed="#0369A1"
    else:
        bg=C.get("panel2","#1E2D40"); text=C.get("text","#F1F5F9"); hover=C.get("card_bg","#1E2D40"); pressed=C.get("input","#141F2E")
    return BTN_TMPL.format(bg=bg, text=text, border=C.get("border","#2D3F55"), r=radius,
                            pv=pv, ph=ph, fs=fs, hover=hover, accent=accent,
                            pressed=pressed, dis=C.get("border2","#374151"),
                            dis_text=C.get("text_muted","#64748B"), dis_b=C.get("border2","#374151"))

def _mk_btn(label, tooltip, kind="normal", enabled=True, min_w=0):
    b = QPushButton(label)
    b.setStyleSheet(_btn(kind))
    b.setToolTip(tooltip)
    b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    b.setMinimumHeight(sc(32))
    if min_w: b.setMinimumWidth(sc(min_w))
    b.setEnabled(enabled)
    return b

def _tbl_style():
    return (f"QTableWidget {{background:{C.get('input','#141F2E')}; color:{C.get('text','#F1F5F9')};"
            f" border:1px solid {C.get('border','#2D3F55')}; border-radius:6px;"
            f" gridline-color:{C.get('border','#2D3F55')}; font-size:8.5pt;}}"
            f"QHeaderView::section {{background:{C.get('panel2','#1E2D40')}; color:{C.get('text_dim','#94A3B8')};"
            f" border:none; border-bottom:1px solid {C.get('border','#2D3F55')}; padding:5px; font-weight:700;}}"
            f"QTableWidget::item:selected {{background:{C.get('accent','#3B82F6')}; color:white;}}")


def _styled_menu() -> QMenu:
    """Devuelve un QMenu con tema oscuro coherente."""
    m = QMenu()
    m.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
    m.setStyleSheet(f"""
        QMenu {{
            background:{C.get('panel2','#1E2D40')};
            color:{C.get('text','#F1F5F9')};
            border:1px solid {C.get('border','#2D3F55')};
            border-radius:6px; padding:4px;
            font-size:{scf(9.5)}pt;
        }}
        QMenu::item {{
            padding:7px 22px 7px 22px;
            border-radius:4px;
        }}
        QMenu::item:selected {{
            background:{C.get('accent','#3B82F6')};
            color:white;
        }}
        QMenu::item:disabled {{
            color:{C.get('text_muted','#64748B')};
        }}
        QMenu::separator {{
            height:1px;
            background:{C.get('border','#2D3F55')};
            margin:4px 6px;
        }}
    """)
    return m


#  Panel principal
class PanelRevision(QWidget):
    status_msg = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._polygons:    List[List[Tuple[float,float]]] = []
        self._names:       List[str] = []
        self._final_rings: List[List[Tuple[float,float]]] = []
        self._validation:  list = []
        self._workers:     list = []
        # Estado del mapa: oculto por defecto
        self._map_visible = False
        # Estado de correcciones
        # True  = se aplicaron correcciones automáticas y _final_rings
        #         contiene la geometría corregida (distinta del original).
        # False = aún no se ha "Corregir todo" o no hubo nada que corregir
        #         (originales = corregidos).
        self._corrections_applied = False
        # CRS actual de los polígonos cargados (informativo)
        self._current_crs_epsg: Optional[str] = None
        self._build()

    # Construcción de UI
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(sc(10), sc(10), sc(10), sc(10))
        outer.setSpacing(sc(8))

        # Header
        hdr = QFrame(); hdr.setObjectName("main_header")
        hh = QHBoxLayout(hdr); hh.setContentsMargins(sc(14),sc(8),sc(14),sc(8))
        ic = QLabel("🔎"); ic.setStyleSheet(f"font-size:{scf(18)}pt;")
        t  = QLabel("REVISIÓN · Control de calidad GIS")
        t.setStyleSheet(f"color:{C['accent']}; font-weight:800; font-size:{scf(11)}pt;")
        hh.addWidget(ic); hh.addSpacing(sc(6)); hh.addWidget(t); hh.addStretch()

        btn_session = _mk_btn("📥  Cargar de la sesión",
                              "Carga polígonos generados en «Polígonos desde Excel» o «Lotización».", "success")
        btn_session.clicked.connect(self._load_from_session)
        hh.addWidget(btn_session)
        outer.addWidget(hdr)

        # Barra de botones principal
        outer.addWidget(self._build_toolbar())

        # Hint
        hint = QLabel("ℹ  Cargue polígonos de la sesión o use «📥 Importar».  "
                      "La validación se ejecuta automáticamente. "
                      "Use «🗺 Ver mapa» para abrir el mapa en una ventana ampliable.")
        hint.setObjectName("hint_label"); hint.setWordWrap(True)
        outer.addWidget(hint)

        # Banner de estado de correcciones
        self._status_banner = QLabel()
        self._status_banner.setWordWrap(True)
        self._status_banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._update_status_banner()
        outer.addWidget(self._status_banner)

        # Splitter vertical: SOLO panel inferior con tablas
        # El mapa se muestra en VENTANA EMERGENTE (popup) para máxima
        # área visual; el área inline queda únicamente como contenedor
        # oculto que se conserva por compatibilidad con código que lo usa.
        self._vsplit = QSplitter(Qt.Orientation.Vertical)
        self._vsplit.setChildrenCollapsible(False)
        self._vsplit.setHandleWidth(sc(4))

        self.preview = PreviewPanel()
        self.preview.set_review_mode(True)
        self.preview.setVisible(False)   # nunca inline
        self._vsplit.addWidget(self.preview)

        self._bottom = self._build_bottom_panel()
        self._vsplit.addWidget(self._bottom)
        self._vsplit.setStretchFactor(0, 0)
        self._vsplit.setStretchFactor(1, 1)
        self._vsplit.setSizes([0, sc(700)])
        outer.addWidget(self._vsplit, stretch=1)

        # Referencia al popup del mapa (se crea bajo demanda)
        self._map_popup = None

    # Toolbar
    def _build_toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setStyleSheet(
            f"background:{C.get('panel2','#1E2D40')}; "
            f"border:1px solid {C.get('border','#2D3F55')}; "
            f"border-radius:{sc(7)}px;")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(sc(10), sc(6), sc(10), sc(6))
        lay.setSpacing(sc(6))

        # Validar
        self.btn_validar = _mk_btn("✅  Validar",
            "Ejecuta validación geométrica completa.", "accent")
        self.btn_validar.clicked.connect(self._run_validation)
        lay.addWidget(self.btn_validar)

        lay.addWidget(self._sep())

        # Botón IMPORTAR → abre diálogo profesional directamente
        self.btn_importar = _mk_btn(
            "📥  Importar",
            "Importar capas desde Shapefile, GeoPackage o GeoJSON.\n"
            "Se abre un diálogo para seleccionar el formato y el archivo.",
            kind="normal")
        self.btn_importar.clicked.connect(lambda: self._open_import_dialog(None))
        lay.addWidget(self.btn_importar)

        lay.addWidget(self._sep())

        # Botón EXPORTAR → abre diálogo profesional directamente
        self.btn_exportar = _mk_btn(
            "📤  Exportar",
            "Exportar polígonos.\n"
            "Se abre un diálogo para elegir formato y versión (original / corregida / ambas).",
            kind="teal")
        self.btn_exportar.clicked.connect(lambda: self._open_export_dialog(None))
        lay.addWidget(self.btn_exportar)

        lay.addWidget(self._sep())

        # Análisis / Comparar
        self.btn_analisis = _mk_btn("📊  Análisis",
            "Muestra/oculta la tabla de métricas.", "warn")
        self.btn_analisis.clicked.connect(self._toggle_analysis)
        lay.addWidget(self.btn_analisis)

        self.btn_comparar = _mk_btn("🔄  Comparar",
            "Abre ventana de comparación: original vs corregido.", "purple")
        self.btn_comparar.clicked.connect(self._open_comparacion)
        lay.addWidget(self.btn_comparar)

        lay.addWidget(self._sep())

        # Transformar CRS
        self.btn_transform = _mk_btn("🌐  Transformar CRS",
            "Transforma los polígonos entre PSAD56 ↔ WGS84.", "normal",
            enabled=_HAS_PYPROJ)
        self.btn_transform.clicked.connect(self._open_transform_dialog)
        lay.addWidget(self.btn_transform)

        lay.addWidget(self._sep())

        # Ver mapa (ventana emergente)
        self.btn_toggle_map = _mk_btn("🗺  Ver mapa",
            "Abre el mapa de polígonos en una ventana emergente "
            "ampliable y manipulable (zoom y pan con el mouse).",
            "normal")
        self.btn_toggle_map.clicked.connect(self._open_map_popup)
        lay.addWidget(self.btn_toggle_map)

        lay.addWidget(self._sep())

        # Limpiar (restablece la pestaña por completo)
        self.btn_limpiar = _mk_btn("🧹  Limpiar",
            "Restablece la pestaña: descarta los polígonos cargados, "
            "los resultados de validación, las métricas y el mapa.",
            "danger")
        self.btn_limpiar.clicked.connect(self._limpiar)
        lay.addWidget(self.btn_limpiar)

        lay.addStretch()
        return bar

    def _mk_dropdown(self, label, tooltip, kind="normal") -> QPushButton:
        """Crea un QPushButton con menú asociado (dropdown estilo lista)."""
        b = QPushButton(label)
        b.setStyleSheet(_btn(kind))
        b.setToolTip(tooltip)
        b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b.setMinimumHeight(sc(32))
        return b

    def _sep(self) -> QFrame:
        s = QFrame(); s.setFrameShape(QFrame.Shape.VLine)
        s.setStyleSheet(f"color:{C.get('border','#2D3F55')};"); s.setFixedWidth(1)
        return s

    # Bottom panel: tablas de validación + métricas
    def _build_bottom_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w); lay.setContentsMargins(0,sc(4),0,0); lay.setSpacing(sc(6))

        # Resultado de validación (texto + tabla detallada)
        self._grp_val = QGroupBox("📋  Resultado de validación")
        self._grp_val.setStyleSheet(
            f"QGroupBox {{border:1px solid {C.get('border','#2D3F55')}; "
            f"border-radius:6px; color:{C.get('text','#F1F5F9')}; "
            f"font-weight:700; padding-top:10px; margin-top:4px;}}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left:8px; padding:0 4px; color:{C.get('accent','#3B82F6')}; }}")
        gv_lay = QVBoxLayout(self._grp_val)
        gv_lay.setContentsMargins(sc(8),sc(12),sc(8),sc(8))
        gv_lay.setSpacing(sc(6))

        # Resumen textual
        self.val_text = QTextEdit()
        self.val_text.setReadOnly(True)
        self.val_text.setMaximumHeight(sc(90))
        self.val_text.setStyleSheet(
            f"QTextEdit {{background:{C.get('log_bg','#0A1220')}; "
            f"color:{C.get('text','#F1F5F9')}; "
            f"border:1px solid {C.get('border','#2D3F55')}; "
            "border-radius:5px; font-family:Consolas,monospace; font-size:8.5pt; "
            f"padding:6px;}}")
        self.val_text.setHtml(self._empty_log_html())
        gv_lay.addWidget(self.val_text)

        # Tabla detallada
        self.val_table = QTableWidget(0, 7)
        self.val_table.setHorizontalHeaderLabels(
            ["Polígono", "Tipo", "Ubicación", "Detectado", "Corrección", "Aplicada", "Estado"])
        self.val_table.setStyleSheet(_tbl_style())
        self.val_table.verticalHeader().setVisible(False)
        self.val_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.val_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.val_table.setAlternatingRowColors(True)
        self.val_table.setToolTip("Haga doble clic en una fila para ver el detalle completo del hallazgo")
        self.val_table.itemDoubleClicked.connect(self._on_row_detail)
        hh = self.val_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        self.val_table.setMinimumHeight(sc(180))
        _hint_tbl = QLabel("💡 Doble clic en una fila para ver la metodología completa y el detalle del hallazgo.")
        _hint_tbl.setStyleSheet(f"color:{C.get('text_muted','#64748B')}; font-size:8pt; font-style:italic;")
        gv_lay.addWidget(_hint_tbl)
        gv_lay.addWidget(self.val_table)

        # Botones de acción
        btn_row = QHBoxLayout()
        self.btn_fix_all = _mk_btn("✅  Corregir todo",
            "Aplica todas las correcciones automáticas.", "success")
        self.btn_fix_all.clicked.connect(self._on_fix_all)
        self.btn_exp_report = _mk_btn("📋  Exportar reporte",
            "Guarda el reporte de validación como HTML o TXT.", "normal")
        self.btn_exp_report.clicked.connect(self._on_export_report)
        self.btn_ver_error = _mk_btn("🛑  Ver error en mapa",
            "Visualiza el error geométrico en una ventana emergente.", "danger")
        self.btn_ver_error.clicked.connect(self._on_view_error)
        btn_row.addWidget(self.btn_fix_all)
        btn_row.addWidget(self.btn_exp_report)
        btn_row.addWidget(self.btn_ver_error)
        btn_row.addStretch()
        gv_lay.addLayout(btn_row)
        lay.addWidget(self._grp_val)

        # Métricas (ocultas por defecto)
        self._grp_metrics = QGroupBox("📊  Métricas por polígono")
        self._grp_metrics.setStyleSheet(self._grp_val.styleSheet())
        gm_lay = QVBoxLayout(self._grp_metrics)
        gm_lay.setContentsMargins(sc(8),sc(10),sc(8),sc(8))
        self.metrics_table = QTableWidget(0,8)
        self.metrics_table.setHorizontalHeaderLabels(
            ["ID","Nombre","Área (m²)","Perím (m)","Compac.","Vért.","Cx","Cy"])
        self.metrics_table.setStyleSheet(_tbl_style())
        self.metrics_table.verticalHeader().setVisible(False)
        self.metrics_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.metrics_table.setMaximumHeight(sc(160))
        gm_lay.addWidget(self.metrics_table)
        self._grp_metrics.setVisible(False)
        lay.addWidget(self._grp_metrics)
        return w

    # Carga de datos
    def set_polygons(self, rings: list, names: list = None):
        if not rings: return
        self._polygons    = rings
        self._final_rings = [list(r) for r in rings]
        self._names       = names or [f"Polígono {i+1}" for i in range(len(rings))]
        # Reseteo del flag de correcciones cuando entran nuevos polígonos
        self._corrections_applied = False
        self.preview.set_review_mode(True)
        self.preview.clear_error_markers()
        self.preview.load_polygons(rings)
        # Validar automáticamente al cargar (las tablas se llenan, el mapa
        # sigue oculto a menos que el usuario lo pida).
        self._run_validation(quiet=True)
        self._update_status_banner()
        self.status_msg.emit(f"🔎 Revisión: {len(rings)} polígono(s) cargados.")

    def _load_from_session(self):
        rings = []
        try:
            mw = self.window()
            for attr in ("panel_poli","panel_lotiz"):
                p = getattr(mw, attr, None)
                if p is not None and getattr(p,"_last_polygons_data",None):
                    rings = p._last_polygons_data
                    break
        except Exception: rings = []
        if not rings:
            StyledMessageBox.information(self, "Sin datos de sesión",
                "Aún no hay polígonos generados en esta sesión.\n\n"
                "Genere shapefiles en «Polígonos desde Excel» o «Lotización», "
                "o use «📥 Importar».")
            return
        self.set_polygons(rings)

    # Limpiar / restablecer la pestaña por completo
    def _cerrar_mapa_emergente(self):
        """Cierra la ventana emergente del mapa si está abierta."""
        try:
            if getattr(self, "_map_popup", None) is not None:
                try:
                    self._map_popup.close()
                except Exception:
                    pass
                self._map_popup = None
        except Exception:
            pass

    def _detener_workers(self):
        """Solicita la interrupción de los workers en curso sin bloquear."""
        try:
            for w in getattr(self, "_workers", []) or []:
                try:
                    if w is not None and w.isRunning():
                        w.requestInterruption()
                except Exception:
                    pass
            self._workers = []
        except Exception:
            pass

    def _restablecer_datos(self):
        """Vacía los polígonos, resultados y banderas de la pestaña."""
        self._polygons    = []
        self._names       = []
        self._final_rings = []
        self._validation  = []
        self._corrections_applied = False
        self._current_crs_epsg = None
        self._map_visible = False
        if hasattr(self, "_val_row_targets"):
            self._val_row_targets = []

    def _limpiar_tablas(self):
        """Vacía las tablas de validación y métricas y el resumen textual."""
        try:
            self.val_table.setRowCount(0)
        except Exception:
            pass
        try:
            self.metrics_table.setRowCount(0)
        except Exception:
            pass
        try:
            self.val_text.setHtml(self._empty_log_html())
        except Exception:
            pass
        try:
            if hasattr(self, "_grp_metrics") and self._grp_metrics is not None:
                self._grp_metrics.setVisible(False)
        except Exception:
            pass

    def _limpiar_previsualizacion(self):
        """Blanquea el lienzo y quita los marcadores de error."""
        try:
            self.preview.clear_error_markers()
        except Exception:
            pass
        try:
            # _refresh() retorna temprano con lista vacía, por lo que se
            # limpia la figura directamente para no dejar geometría residual.
            self.preview._polygons_data = []
            self.preview._zoom_active = False
            self.preview._home_xlim = None
            self.preview._home_ylim = None
            if getattr(self.preview, "figure", None) is not None:
                self.preview.figure.clear()
                if getattr(self.preview, "canvas", None) is not None:
                    self.preview.canvas.draw_idle()
        except Exception:
            pass

    def _limpiar(self):
        """
        Restablece la pestaña Revisión a su estado inicial.

        Descarta los polígonos cargados, los resultados de validación, las
        métricas, los marcadores de error y cierra el mapa emergente. No deja
        información residual ni genera errores aunque algún elemento aún no
        exista.
        """
        hay_datos = bool(self._polygons) or bool(self._validation)
        if hay_datos:
            cont = StyledMessageBox.confirm_destructive(
                self,
                "Limpiar revisión",
                "Se descartarán los polígonos cargados y todos los "
                "resultados de validación, métricas y marcadores de esta "
                "pestaña.\n\n¿Desea continuar?",
                confirm_label="Sí, limpiar",
                cancel_label="Cancelar",
            )
            if not cont:
                return

        self._cerrar_mapa_emergente()
        self._detener_workers()
        self._restablecer_datos()
        self._limpiar_tablas()
        self._limpiar_previsualizacion()
        try:
            self._update_status_banner()
        except Exception:
            pass
        self.status_msg.emit("🧹 Revisión: pestaña restablecida.")

    # Banner de estado de correcciones
    def _update_status_banner(self):
        """Refresca el banner que indica al usuario si las correcciones
        están aplicadas o no. Crucial para evitar confusiones a la hora
        de exportar el shapefile."""
        if not hasattr(self, "_status_banner") or self._status_banner is None:
            return
        if not self._polygons:
            self._status_banner.setText(
                "⏳  <b>Sin polígonos cargados</b> — importe o cargue de la sesión.")
            self._status_banner.setStyleSheet(
                f"background:{C.get('panel2','#1E2D40')}; "
                f"color:{C.get('text_dim','#94A3B8')}; "
                f"border:1px solid {C.get('border','#2D3F55')}; "
                "border-radius:6px; padding:6px 10px; font-size:9pt;")
            return
        if self._corrections_applied:
            self._status_banner.setText(
                "✅  <b>Correcciones aplicadas</b> · La geometría en memoria "
                "está CORREGIDA · al exportar saldrá el archivo corregido "
                "(use el diálogo de exportación para elegir original / corregido / ambos).")
            self._status_banner.setStyleSheet(
                "background:#0F2E1F; color:#A7F3D0; "
                "border:1px solid #10B981; border-radius:6px; "
                "padding:6px 10px; font-size:9pt; font-weight:600;")
        else:
            need_fix = any(
                r.get("duplicates_removed") or r.get("orientation_fixed")
                or r.get("self_intersection") for r in (self._validation or []))
            if need_fix:
                self._status_banner.setText(
                    "⚠  <b>Correcciones NO aplicadas</b> · Se detectaron "
                    "observaciones que pueden corregirse automáticamente. "
                    "Use «✅ Corregir todo» antes de exportar si desea el archivo "
                    "corregido. Sin este paso, el shapefile exportado conservará "
                    "los errores originales.")
                self._status_banner.setStyleSheet(
                    "background:#2E1F0A; color:#FCD34D; "
                    "border:1px solid #F59E0B; border-radius:6px; "
                    "padding:6px 10px; font-size:9pt; font-weight:600;")
            else:
                self._status_banner.setText(
                    "✅  <b>Geometría válida</b> · No se detectaron problemas "
                    "automáticamente corregibles. El archivo a exportar coincide "
                    "con el original cargado.")
                self._status_banner.setStyleSheet(
                    "background:#0A1F2E; color:#93C5FD; "
                    "border:1px solid #3B82F6; border-radius:6px; "
                    "padding:6px 10px; font-size:9pt; font-weight:600;")

    # Mapa en ventana emergente
    def _open_map_popup(self):
        """Abre el mapa en una ventana emergente ampliable y manipulable
        (zoom y pan con el mouse). Por defecto NO carga todas las etiquetas
        para mantenerlo legible cuando hay muchos polígonos."""
        if not self._polygons:
            StyledMessageBox.information(self, _TIT_SIN_POLIGONOS,
                "No hay polígonos cargados.\n\n"
                "Use «📥 Importar» o «📥 Cargar de la sesión» para cargar datos.")
            return
        # Si ya existe y está visible, simplemente la traemos al frente
        if self._map_popup is not None:
            try:
                if self._map_popup.isVisible():
                    self._map_popup.raise_()
                    self._map_popup.activateWindow()
                    return
            except Exception:
                self._map_popup = None
        try:
            self._map_popup = _MapPopupWindow(
                parent=self,
                rings_original=self._polygons,
                rings_corrected=self._final_rings or self._polygons,
                validation_results=self._validation or [],
                names=self._names,
                corrections_applied=self._corrections_applied,
            )
            # No modal: el usuario puede interactuar con la tabla mientras
            # tiene el mapa abierto.
            self._map_popup.show()
            self._map_popup.raise_()
            self._map_popup.activateWindow()
        except Exception as e:
            StyledMessageBox.warning(self, "Error al abrir el mapa",
                f"No se pudo abrir la ventana del mapa:\n{e}")

    def _toggle_map(self):
        """El mapa siempre se muestra en ventana emergente; este método se
        conserva para no romper llamadas externas y redirige al popup."""
        self._open_map_popup()

    #  VALIDAR
    def _empty_log_html(self) -> str:
        return (f"<span style='color:{C.get('text_muted','#64748B')}'>"
                "Ejecute «Validar» (o cargue polígonos) para ver resultados…"
                "</span>")

    def _run_validation(self, quiet: bool = False):
        if not self._polygons:
            if not quiet:
                StyledMessageBox.information(self, _TIT_SIN_POLIGONOS,
                    "Cargue polígonos antes de validar.")
            return
        try:
            finals, results = gv.validate_polygons(self._polygons, apply_corrections=True)
            self._final_rings = finals
            self._validation  = results
            self._render_validation()
            markers = self._build_error_markers()
            self.preview.set_error_markers(markers)
            n_err = sum(1 for r in results if not r.get("valid_final", True))
            self._update_status_banner()
            if n_err:
                self.status_msg.emit(f"⚠ Validación: {n_err} polígono(s) con observaciones.")
            else:
                self.status_msg.emit("✅ Validación: todos los polígonos son válidos.")
        except Exception as e:
            StyledMessageBox.warning(self, "Validación",
                f"Error en validación:\n{e}")

    def _render_log_validacion(self):
        """Pinta el resumen textual coloreado de la bitácora de validación."""
        col_err  = "#EF4444"
        col_warn = "#F59E0B"
        col_ok   = "#10B981"
        col_info = C.get("log_info", "#60A5FA")
        parts = ["<div style='font-family:Consolas,monospace; font-size:8.5pt; line-height:1.5;'>"]
        for r in self._validation:
            for level, msg in r.get("messages", []):
                color = {"err":col_err,"warn":col_warn,"ok":col_ok,"info":col_info}.get(level, col_info)
                parts.append(f"<div style='color:{color}; margin:1px 0;'>{html.escape(msg)}</div>")
        parts.append("</div>")
        self.val_text.setHtml("".join(parts))

    def _coord_str(self, idx1, vidx):
        """Texto con el vértice y sus coordenadas para la columna Ubicación."""
        try:
            ring = self._polygons[idx1-1]
            base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else ring
            if vidx is not None and 0 <= vidx < len(base):
                x, y = base[vidx]
                return f"V{vidx+1} ({x:.4f}, {y:.4f})"
        except Exception:
            pass
        return "—"

    def _filas_duplicados(self, r, pid_label, idx, rows):
        """Agrega la fila de vértices duplicados del polígono."""
        if not r.get("duplicates_removed"):
            return
        positions = r.get("duplicate_positions", [])
        first_v   = positions[0] if positions else None
        ubic      = self._coord_str(idx, first_v)
        n_dup     = r["duplicates_removed"]
        detec     = (f"{n_dup} vértice(s) duplicado(s) consecutivo(s)" +
                     (f" — pos: V{', V'.join(str(p+1) for p in positions)}" if positions else ""))
        corr      = f"Se eliminó(eron) {n_dup} vértice(s) repetido(s)"
        rows.append((pid_label, "Duplicados", ubic, detec, corr, "✅ Sí", "✅ OK", "fix"))
        self._val_row_targets.append((idx, first_v))

    def _fila_orientacion(self, r, pid_label, idx, rows):
        """Agrega la fila de orientación corregida del anillo."""
        if not r.get("orientation_fixed"):
            return
        rows.append((pid_label, _LBL_ORIENTACION, _LBL_ANILLO_COMPLETO,
                     "Polígono dibujado en sentido HORARIO (CW)",
                     "Invertido a sentido ANTIHORARIO (CCW)",
                     "✅ Sí", "✅ OK", "fix"))
        self._val_row_targets.append((idx, None))

    def _fila_autointerseccion(self, r, pid_label, idx, rows):
        """Agrega la fila de auto-intersección, reparada o no."""
        if not r.get("self_intersection"):
            return
        if r.get("self_intersection_fixed", False):
            rows.append((pid_label, _LBL_AUTOINTERSEC,
                         _LBL_ANILLO_COMPLETO,
                         "Los lados del polígono se cruzan a sí mismos",
                         "Reparado con buffer(0) — geometría regularizada",
                         "✅ Sí", "✅ OK", "fix"))
        else:
            rows.append((pid_label, _LBL_AUTOINTERSEC,
                         _LBL_ANILLO_COMPLETO,
                         "Los lados del polígono se cruzan a sí mismos",
                         "No reparable automáticamente — requiere edición manual",
                         "❌ No", "❌", "err"))
        self._val_row_targets.append((idx, None))

    def _filas_superposicion(self, r, pid_label, idx, rows):
        """Agrega una fila por cada polígono con el que hay solape."""
        for j in r.get("overlap_with", []):
            ar = r.get("overlap_areas", {}).get(j, 0.0)
            rows.append((pid_label, _LBL_SUPERPOSICION,
                         f"Con polígono {j}",
                         f"Comparte un área de {ar:,.8f} m² con el polígono {j}",
                         "Sin corrección automática — revise límites en CAD",
                         "❌ No", "⚠", "warn"))
            self._val_row_targets.append((idx, None))

    def _fila_degenerado(self, r, pid_label, idx, rows):
        """Agrega la fila de polígono degenerado."""
        if not r.get("degenerate"):
            return
        rows.append((pid_label, "Degenerado", "Todos los vértices",
                     "Menos de 3 vértices distintos / área = 0",
                     "Sin corrección posible — descarte o reedite el polígono",
                     "❌ No", "❌", "err"))
        self._val_row_targets.append((idx, None))

    def _fila_sin_observaciones(self, r, pid_label, idx, rows):
        """Agrega la fila de polígono válido y sin observaciones."""
        sin_hallazgos = (r.get("valid_final")
                         and not r.get("duplicates_removed")
                         and not r.get("orientation_fixed")
                         and not r.get("self_intersection")
                         and not r.get("overlap_with")
                         and not r.get("degenerate"))
        if sin_hallazgos:
            rows.append((pid_label, "OK", "—",
                         "Sin observaciones — geometría válida",
                         "No requiere corrección",
                         "— ", "✅", "ok"))
            self._val_row_targets.append((idx, None))

    def _filas_validacion(self):
        """Construye las filas de la tabla detallada de validación."""
        rows = []
        for r in self._validation:
            idx = r["polygon_index"]
            row_excel = r.get("excel_row", "—")
            pid_label = f"{idx}  (Excel fila {row_excel})" if row_excel != "—" else str(idx)
            self._filas_duplicados(r, pid_label, idx, rows)
            self._fila_orientacion(r, pid_label, idx, rows)
            self._fila_autointerseccion(r, pid_label, idx, rows)
            self._filas_superposicion(r, pid_label, idx, rows)
            self._fila_degenerado(r, pid_label, idx, rows)
            self._fila_sin_observaciones(r, pid_label, idx, rows)
        return rows

    def _volcar_filas_validacion(self, rows):
        """Escribe las filas en la tabla con sus colores por estado."""
        self.val_table.setRowCount(0)
        color_map = {
            "fix":  QColor("#10B981"),
            "err":  QColor("#EF4444"),
            "warn": QColor("#F59E0B"),
            "ok":   QColor("#10B981"),
        }
        for ridx, (pid, tipo, ubic, detec, corr, aplicada, estado, tag) in enumerate(rows):
            self.val_table.insertRow(ridx)
            vals = (pid, tipo, ubic, detec, corr, aplicada, estado)
            for cidx, val in enumerate(vals):
                item = QTableWidgetItem(val)
                item.setToolTip(val)
                if cidx in (1, 6):
                    item.setForeground(color_map.get(tag, QColor("#F1F5F9")))
                if cidx == 5 and aplicada.startswith("✅"):
                    item.setForeground(QColor("#22C55E"))
                elif cidx == 5 and aplicada.startswith("❌"):
                    item.setForeground(QColor("#EF4444"))
                self.val_table.setItem(ridx, cidx, item)

    def _render_validation(self):
        """Genera el resumen textual y la tabla detallada."""
        if not self._validation:
            self.val_table.setRowCount(0)
            self.val_text.setHtml(self._empty_log_html())
            return

        self._render_log_validacion()
        self._val_row_targets = []
        self._volcar_filas_validacion(self._filas_validacion())
        if self._grp_metrics.isVisible():
            self._refresh_metrics()

    @staticmethod
    def _marcadores_de_resultado(r, base, idx1, markers):
        """Agrega los marcadores de error de un resultado de validación."""
        row_excel = r.get("excel_row")
        for vpos in r.get("duplicate_positions", []) or []:
            if 0 <= vpos < len(base):
                x, y = base[vpos]
                markers.append({"x":x,"y":y,"vertex":vpos+1,
                                "excel_row":row_excel,"poly":idx1})
        if r.get("degenerate") and base:
            x, y = base[0]
            markers.append({"x":x,"y":y,"vertex":1,
                            "excel_row":row_excel,"poly":idx1})

    def _build_error_markers(self) -> list:
        """Construye los marcadores de error a dibujar en el mapa."""
        markers = []
        polys   = self._polygons
        for r in self._validation:
            idx1 = r.get("polygon_index")
            if not idx1 or not (1 <= idx1 <= len(polys)):
                continue
            ring = polys[idx1-1]
            base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else ring
            self._marcadores_de_resultado(r, base, idx1, markers)
        return markers

    # Detalle emergente al hacer doble clic en una fila
    def _on_row_detail(self, item):
        """Muestra un diálogo con el detalle completo del hallazgo seleccionado."""
        row = item.row()
        targets = getattr(self, "_val_row_targets", [])
        if row < 0 or row >= len(targets):
            return
        idx1, vidx = targets[row]

        # Buscar el resultado de validación para este polígono
        r = None
        for vr in self._validation:
            if vr.get("polygon_index") == idx1:
                r = vr
                break
        if r is None:
            return

        try:
            tipo       = self.val_table.item(row, 1).text() if self.val_table.item(row, 1) else ""
            ubicacion  = self.val_table.item(row, 2).text() if self.val_table.item(row, 2) else ""
            detectado  = self.val_table.item(row, 3).text() if self.val_table.item(row, 3) else ""
            correccion = self.val_table.item(row, 4).text() if self.val_table.item(row, 4) else ""
            aplicada   = self.val_table.item(row, 5).text() if self.val_table.item(row, 5) else ""
            estado     = self.val_table.item(row, 6).text() if self.val_table.item(row, 6) else ""
        except Exception:
            tipo = ubicacion = detectado = correccion = aplicada = estado = ""

        self._show_detail_dialog(idx1, vidx, tipo, ubicacion, detectado,
                                 correccion, aplicada, estado, r)

    @staticmethod
    def _color_estado(estado):
        """Color del texto según el estado final del hallazgo."""
        if "✅" in estado:
            return "#10B981"
        if "❌" in estado:
            return "#EF4444"
        return "#F59E0B"

    @staticmethod
    def _coords_extra_detalle(tipo, r, base):
        """Texto adicional con coordenadas o áreas según el tipo de hallazgo."""
        dup_pos = r.get("duplicate_positions", [])
        if tipo == "Duplicados" and dup_pos and base:
            lineas = []
            for vpos in dup_pos:
                if 0 <= vpos < len(base):
                    x, y = base[vpos]
                    lineas.append(f"  V{vpos+1}: Este={x:.4f}  Norte={y:.4f}")
            if lineas:
                return "\n\nCOORDENADAS DE VÉRTICES ELIMINADOS\n" + "\n".join(lineas)
        elif tipo == _LBL_SUPERPOSICION:
            lineas = [f"  Con Polígono {j}: {ar:,.4f} m²"
                      for j, ar in r.get("overlap_areas", {}).items()]
            if lineas:
                return "\n\nÁREAS DE SUPERPOSICIÓN\n" + "\n".join(lineas)
        return ""

    def _agregar_mensajes_validador(self, v, r):
        """Agrega al diálogo la lista de mensajes emitidos por el validador."""
        msgs = r.get("messages", [])
        if not msgs:
            return
        lbl_msgs = QLabel("Mensajes del validador:")
        lbl_msgs.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; font-weight:700; font-size:9pt;")
        v.addWidget(lbl_msgs)
        col_map = {"ok":"#10B981","warn":"#F59E0B","err":"#EF4444","info":"#60A5FA"}
        parts = ["<div style='font-size:8.5pt; font-family:Consolas,monospace; line-height:1.6;'>"]
        for lvl, msg in msgs:
            c_col = col_map.get(lvl, "#94A3B8")
            parts.append(f"<div style='color:{c_col}; margin:1px 0;'>• {html.escape(msg)}</div>")
        parts.append("</div>")
        txt_msgs = QTextEdit()
        txt_msgs.setReadOnly(True)
        txt_msgs.setHtml("".join(parts))
        txt_msgs.setMaximumHeight(sc(100))
        v.addWidget(txt_msgs)

    def _show_detail_dialog(self, idx1, vidx, tipo, ubicacion, detectado,
                            correccion, aplicada, estado, r):
        """Ventana emergente con información completa del hallazgo de validación."""
        dlg = QDialog(self)
        dlg.setWindowTitle(f"🔍  Detalle — Polígono {idx1} · {tipo}")
        dlg.setMinimumWidth(sc(620))
        dlg.setMinimumHeight(sc(460))
        dlg.setStyleSheet(
            f"QDialog{{background:{C.get('panel','#0F1A2A')}; "
            f"color:{C.get('text','#F1F5F9')};}}"
            f"QLabel{{background:transparent;}}"
            f"QTextEdit{{background:{C.get('log_bg','#0A1220')}; "
            f"color:{C.get('text','#F1F5F9')}; "
            f"border:1px solid {C.get('border','#2D3F55')}; "
            f"border-radius:6px; font-size:9pt; padding:6px;}}"
            f"QPushButton{{background:{C.get('accent','#3B82F6')}; color:#fff; "
            f"border-radius:6px; padding:6px 20px; font-weight:700;}}"
            f"QPushButton:hover{{background:{C.get('btn_hover','#2563EB')};}}")

        v = QVBoxLayout(dlg)
        v.setSpacing(sc(10))
        v.setContentsMargins(sc(18), sc(16), sc(18), sc(16))

        # Encabezado
        col_tipo = {"Duplicados": "#F59E0B", _LBL_ORIENTACION: "#8B5CF6",
                    _LBL_AUTOINTERSEC: "#EF4444", _LBL_SUPERPOSICION: "#F59E0B",
                    "Degenerado": "#EF4444", "OK": "#10B981"}.get(tipo, "#3B82F6")
        hdr = QLabel(
            f"<span style='color:{col_tipo}; font-size:13pt; font-weight:800;'>"
            f"  {tipo}</span>"
            f"  <span style='color:#94A3B8; font-size:9pt;'>· Polígono {idx1}</span>")
        hdr.setWordWrap(True)
        v.addWidget(hdr)

        # Separador
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color:{C.get('border','#2D3F55')};")
        v.addWidget(sep)

        # Tabla de resumen rápido
        grid = QWidget()
        gl = QGridLayout(grid)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(sc(6))

        def _lbl_k(t):
            l = QLabel(t)
            l.setStyleSheet("color:#94A3B8; font-size:8.5pt; font-weight:700;")
            return l
        def _lbl_v(t, col="#F1F5F9"):
            l = QLabel(t)
            l.setStyleSheet(f"color:{col}; font-size:9pt;")
            l.setWordWrap(True)
            return l

        gl.addWidget(_lbl_k("Tipo de hallazgo:"), 0, 0)
        gl.addWidget(_lbl_v(tipo, col_tipo),       0, 1)
        gl.addWidget(_lbl_k("Ubicación:"),          1, 0)
        gl.addWidget(_lbl_v(ubicacion),             1, 1)
        gl.addWidget(_lbl_k("Detectado:"),          2, 0)
        gl.addWidget(_lbl_v(detectado),             2, 1)
        gl.addWidget(_lbl_k("Corrección:"),         3, 0)
        gl.addWidget(_lbl_v(correccion),            3, 1)
        gl.addWidget(_lbl_k("Aplicada:"),           4, 0)
        col_ap = "#22C55E" if aplicada.startswith("✅") else "#EF4444"
        gl.addWidget(_lbl_v(aplicada, col_ap),      4, 1)
        gl.addWidget(_lbl_k("Estado final:"),       5, 0)
        gl.addWidget(_lbl_v(estado, self._color_estado(estado)), 5, 1)
        gl.setColumnStretch(1, 1)
        v.addWidget(grid)

        # Datos numéricos del polígono
        ring = self._polygons[idx1-1] if idx1-1 < len(self._polygons) else []
        base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else list(ring)
        area  = r.get("area", 0.0)
        perim = r.get("perimeter", 0.0)
        nv    = r.get("n_vertices_final", 0)
        nv_orig = len(base)

        metricas = QLabel(
            "<b>Métricas:</b>  "
            f"Área = <span style='color:#60A5FA'>{area:,.4f} m²</span>  ·  "
            f"Perímetro = <span style='color:#60A5FA'>{perim:,.4f} m</span>  ·  "
            f"Vértices orig. = <span style='color:#94A3B8'>{nv_orig}</span>  ·  "
            f"Vértices finales = <span style='color:#94A3B8'>{nv}</span>")
        metricas.setWordWrap(True)
        metricas.setStyleSheet("font-size:8.5pt; color:#F1F5F9; "
                               f"background:{C.get('panel2','#1E2D40')}; "
                               f"border:1px solid {C.get('border','#2D3F55')}; "
                               "border-radius:6px; padding:8px 10px;")
        v.addWidget(metricas)

        # Explicación técnica del método
        _METODOLOGIA = {
            "Duplicados": (
                "MÉTODO DE DETECCIÓN\n"
                "Se recorren todos los vértices consecutivos (incluyendo el cierre del "
                "anillo: último ↔ primero) y se mide la distancia euclidiana entre cada "
                "par. Si la distancia es menor a la tolerancia configurada "
                f"({gv.DUP_TOLERANCE} m), el vértice se clasifica como duplicado.\n\n"
                "MÉTODO DE CORRECCIÓN\n"
                "Los vértices duplicados se eliminan de la lista de coordenadas. El "
                "vértice de apertura siempre se conserva; solo se descartan las "
                "repeticiones posteriores dentro de la misma posición consecutiva.\n\n"
                "¿POR QUÉ ES UN PROBLEMA?\n"
                "Los vértices duplicados generan segmentos de longitud cero, lo que "
                "puede invalidar la geometría en Oracle Spatial y en la mayoría de "
                "motores GIS, produciendo errores al insertar en base de datos."
            ),
            _LBL_ORIENTACION: (
                "MÉTODO DE DETECCIÓN\n"
                "Se calcula el área con signo del anillo usando la fórmula del trapecio "
                "de Gauss (Shoelace):\n"
                "  Σ (x[i+1]−x[i])·(y[i+1]+y[i]) / 2\n"
                "Si el resultado es POSITIVO, el anillo recorre los vértices en sentido "
                "HORARIO (CW), lo que viola el requisito de Oracle Spatial.\n\n"
                "MÉTODO DE CORRECCIÓN\n"
                "Se invierte el orden de la lista de vértices. Tras la inversión se "
                "vuelve a calcular el área con signo para verificar que el resultado "
                "es NEGATIVO (sentido ANTIHORARIO / CCW), confirmando la corrección.\n\n"
                "¿POR QUÉ ES UN PROBLEMA?\n"
                "Oracle Spatial (SDO_GEOMETRY) exige anillos exteriores en sentido "
                "antihorario. Un anillo horario se interpreta como un hueco interior, "
                "provocando polígonos invertidos al cargar en la base de datos."
            ),
            _LBL_AUTOINTERSEC: (
                "MÉTODO DE DETECCIÓN\n"
                "Se construye un objeto Polygon de Shapely con los vértices y se evalúa "
                "la propiedad is_simple (que comprueba si algún lado se cruza con otro). "
                "Adicionalmente se evalúa is_valid para detectar geometrías de tipo "
                "«corbatín» (bowtie) o «lazo».\n\n"
                "MÉTODO DE CORRECCIÓN\n"
                "Se aplica buffer(0) sobre el polígono inválido. Esta operación "
                "reconstruye la frontera eliminando los cruces. Si el resultado es un "
                "MultiPolygon, se conserva el subpolígono de mayor área.\n\n"
                "¿POR QUÉ ES UN PROBLEMA?\n"
                "Un polígono que se cruza a sí mismo tiene área ambigua y es rechazado "
                "al cargarse en Oracle Spatial. El operador SDO_VALIDATE retornará "
                "ORA-13032 u ORA-13033."
            ),
            _LBL_SUPERPOSICION: (
                "MÉTODO DE DETECCIÓN\n"
                "Para cada par (i, j) de polígonos se evalúa pi.intersects(pj) y se "
                "descarta el caso en que solo pi.touches(pj) (contacto en borde o "
                "punto, sin área real). Si existe intersección con área, se calcula "
                "pi.intersection(pj).area como medida de la superposición.\n\n"
                "MÉTODO DE CORRECCIÓN\n"
                "Las superposiciones NO se corrigen automáticamente: requieren "
                "revisión manual del trazado en CAD o en el sistema de origen, ya que "
                "implican decisiones prediales (¿cuál lote tiene prioridad? ¿es un "
                "solapamiento real o un error de digitalización?).\n\n"
                "¿POR QUÉ ES UN PROBLEMA?\n"
                "Las superposiciones indican predios que comparten físicamente la misma "
                "superficie, lo que genera conflictos de registro catastral y puede "
                "invalidar la geometría al insertarla en una base de datos espacial."
            ),
            "Degenerado": (
                "MÉTODO DE DETECCIÓN\n"
                "Se cuentan los vértices DISTINTOS (descartando casi-duplicados por "
                "distancia < tolerancia). Si hay menos de 3 vértices distintos, o si "
                "el área absoluta calculada es ≤ 0, el polígono se clasifica como "
                "degenerado.\n\n"
                "MÉTODO DE CORRECCIÓN\n"
                "Un polígono degenerado NO puede corregirse automáticamente: el origen "
                "de datos no tiene suficiente información para construir una superficie "
                "válida. Debe revisarse y reconstruirse en el sistema de origen.\n\n"
                "¿POR QUÉ ES UN PROBLEMA?\n"
                "Una geometría sin superficie no representa un predio real y no puede "
                "almacenarse como tipo POLYGON en Oracle Spatial ni en PostGIS."
            ),
            "OK": (
                "RESULTADO DE VALIDACIÓN\n"
                "El polígono pasó las 5 verificaciones geométricas sin observaciones:\n"
                "  ✔ A) Sin vértices duplicados consecutivos.\n"
                "  ✔ B) Anillo exterior en sentido ANTIHORARIO (CCW).\n"
                "  ✔ C) Geometría simple (sin auto-intersecciones).\n"
                "  ✔ D) Sin superposición real con otros polígonos.\n"
                "  ✔ E) Al menos 3 vértices distintos y área > 0.\n\n"
                "No se requiere ninguna corrección."
            ),
        }
        metodo_txt = _METODOLOGIA.get(tipo, "Sin descripción técnica disponible para este tipo de hallazgo.")

        coords_extra = self._coords_extra_detalle(tipo, r, base)

        lbl_met = QLabel("Metodología aplicada:")
        lbl_met.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; font-weight:700; font-size:9pt;")
        v.addWidget(lbl_met)

        txt = QTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(metodo_txt + coords_extra)
        txt.setMinimumHeight(sc(160))
        v.addWidget(txt)

        self._agregar_mensajes_validador(v, r)

        # Botón cerrar
        btn_cerrar = QPushButton("  Cerrar  ")
        btn_cerrar.setMinimumWidth(sc(100))
        btn_cerrar.clicked.connect(dlg.accept)
        btn_cerrar.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        h_close = QHBoxLayout()
        h_close.addStretch()
        h_close.addWidget(btn_cerrar)
        v.addLayout(h_close)

        dlg.exec()

    def _on_fix_all(self):
        if not self._polygons:
            StyledMessageBox.information(self, _TIT_SIN_POLIGONOS,
                "Cargue polígonos antes de aplicar correcciones.")
            return
        self._run_validation()
        # Marcar correcciones como aplicadas
        # Aunque no haya nada que corregir, este botón explícitamente
        # confirma "ya pasé revisión y las correcciones se aplicaron".
        any_fix = any(
            r.get("duplicates_removed") or r.get("orientation_fixed")
            or r.get("self_intersection_fixed")
            for r in (self._validation or [])
        )
        self._corrections_applied = True
        self._update_status_banner()
        if any_fix:
            StyledMessageBox.success(self, "✅ Correcciones aplicadas",
                "Se aplicaron correcciones automáticas (orientación, vértices "
                "duplicados, auto-intersecciones reparables).\n\n"
                "💡 El indicador superior ahora muestra «Correcciones aplicadas». "
                "Al usar «📤 Exportar» el archivo generado será el CORREGIDO. "
                "Puede elegir también exportar el original o ambos en el diálogo "
                "de exportación.")
        else:
            StyledMessageBox.information(self, "Sin observaciones por corregir",
                "La validación no detectó observaciones automáticamente "
                "corregibles. El archivo a exportar coincide con el original.\n\n"
                "💡 El indicador superior se actualizó para reflejar este estado.")

    def _on_export_report(self):
        if not self._validation:
            StyledMessageBox.information(self, "Sin datos",
                "Ejecute la validación primero.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Guardar reporte",
            "reporte_validacion.html", "HTML (*.html);;Texto (*.txt)")
        if not path: return
        try:
            if path.lower().endswith(".txt"):
                lines = []
                for r in self._validation:
                    for _, msg in r.get("messages", []):
                        lines.append(msg)
                with open(path, "w", encoding="utf-8") as f:
                    f.write("REPORTE DE VALIDACIÓN GIS\n" + "="*50 + "\n\n"
                            + "\n".join(lines))
            else:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("<html><head><meta charset='utf-8'>"
                            "<title>Reporte</title></head><body>")
                    f.write("<h2>Reporte de validación GIS</h2>")
                    f.write(self.val_text.toHtml())
                    f.write("</body></html>")
            StyledMessageBox.success(self, "Reporte guardado",
                f"Guardado en:\n{path}")
        except Exception as e:
            StyledMessageBox.warning(self, "Error",
                f"No se pudo guardar:\n{e}")

    def _on_view_error(self):
        row = self.val_table.currentRow()
        if row < 0:
            StyledMessageBox.information(self, "Seleccione",
                "Seleccione una fila de la tabla para ver el error en el mapa.")
            return
        targets = getattr(self, "_val_row_targets", [])
        if row >= len(targets): return
        idx1, vidx = targets[row]
        if not (1 <= idx1 <= len(self._polygons)): return
        tipo = ""; desc = ""
        try:
            tipo = self.val_table.item(row, 1).text()
            desc = self.val_table.item(row, 3).text()
        except Exception:
            pass
        self._open_error_view(idx1, vidx, tipo, desc)

    def _open_error_view(self, idx1, vidx, tipo, desc):
        try:
            import matplotlib
            matplotlib.use("QtAgg")
            import matplotlib.pyplot as plt
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
        except Exception:
            StyledMessageBox.warning(self, "matplotlib", "Instale matplotlib.")
            return
        from core import map_overlays as mo

        ring = self._polygons[idx1-1]
        base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else list(ring)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"🛑 Error en polígono {idx1} — {tipo}")
        dlg.resize(sc(760), sc(580))
        dlg.setStyleSheet(f"QDialog{{background:{C.get('panel','#0F1A2A')};}}")
        v = QVBoxLayout(dlg)
        info = QLabel(f"<b>Polígono {idx1}</b> — {html.escape(tipo)}<br>{html.escape(desc)}")
        info.setStyleSheet(
            f"color:{C.get('text','#F1F5F9')}; font-size:9.5pt; padding:6px;")
        info.setWordWrap(True)
        v.addWidget(info)
        fig = plt.Figure(figsize=(6,4))
        canvas = FigureCanvas(fig)
        v.addWidget(canvas, stretch=1)
        ax = fig.add_subplot(111); ax.set_facecolor("#FFFFFF")
        xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
        ax.fill(xs, ys, alpha=0.20, color="#3B82F6", zorder=2)
        ax.plot(xs, ys, color="#1D4ED8", linewidth=1.8, zorder=3)
        ax.scatter([p[0] for p in base], [p[1] for p in base],
                   s=28, color="#1D4ED8", zorder=4)
        if vidx is not None and 0 <= vidx < len(base):
            ex, ey = base[vidx]
            ax.scatter([ex], [ey], s=180, facecolor="none",
                       edgecolor="#EF4444", linewidths=2.5, zorder=6)
            ax.annotate(f"Error V{vidx+1}", xy=(ex, ey), xytext=(12,12),
                        textcoords="offset points", color="#B91C1C",
                        fontsize=9, fontweight="bold",
                        bbox={"boxstyle": 'round,pad=0.25', "fc": '#FEE2E2', "ec": '#EF4444'},
                        arrowprops={"arrowstyle": '->', "color": '#EF4444'})
        ax.set_aspect("equal", "box")
        ax.grid(True, color="#CBD5E1", linewidth=0.6, linestyle="--", alpha=0.6)
        try:
            mo.apply_coord_frame(ax, font_size=7); mo.draw_north(ax)
        except Exception:
            pass
        fig.tight_layout(pad=0.5); canvas.draw_idle()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject); v.addWidget(bb)
        dlg.exec()

    #  ANÁLISIS
    def _toggle_analysis(self):
        vis = not self._grp_metrics.isVisible()
        self._grp_metrics.setVisible(vis)
        if vis:
            self._refresh_metrics()

    def _refresh_metrics(self):
        rings = self._final_rings or self._polygons
        self.metrics_table.setRowCount(0)
        for i, ring in enumerate(rings):
            area, perim = gv.polygon_area_perimeter(ring)
            comp = gv.compactness(area, perim)
            cx, cy = gv.centroid(ring)
            nv = gv.n_distinct_vertices(ring)
            self.metrics_table.insertRow(i)
            name = self._names[i] if i < len(self._names) else f"P{i+1}"
            vals = [str(i+1), name, f"{area:.2f}", f"{perim:.2f}",
                    f"{comp:.4f}", str(nv), f"{cx:.2f}", f"{cy:.2f}"]
            for c, vv in enumerate(vals):
                self.metrics_table.setItem(i, c, QTableWidgetItem(vv))
        self.metrics_table.resizeColumnsToContents()

    #  COMPARAR
    def _open_comparacion(self):
        if not self._polygons:
            StyledMessageBox.information(self, _TIT_SIN_POLIGONOS,
                "Cargue polígonos y ejecute la validación primero.")
            return
        if not self._validation:
            self._run_validation()
        dlg = VentanaComparacion(
            parent=self,
            rings_original=self._polygons,
            rings_corrected=self._final_rings if self._final_rings else self._polygons,
            validation_results=self._validation,
            names=self._names,
        )
        # La ventana ya tiene maximize/resize por los cambios en VentanaComparacion;
        # exec() la muestra como modal — usar show() si se prefiere no bloqueante.
        dlg.exec()

    #  IMPORTAR (nuevo diálogo personalizado)
    def _importar_gpkg_multicapa(self, path, layers):
        """Deja al usuario elegir capas de un GeoPackage y las importa."""
        from widgets.gis_tools_panel import _LayerPickDialog
        d = _LayerPickDialog(self, layers)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        sel = d.selected_layers()
        if not sel:
            return
        for lyr in sel:
            self._launch_import(path, layer=lyr)

    def _open_import_dialog(self, default_format: Optional[str]):
        """Abre el diálogo de importación y lanza la carga elegida."""
        dlg = ImportDialog(
            parent=self,
            default_format=default_format or "shp",
            default_dir=getattr(self, "_last_dir", "") or os.path.expanduser("~"),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        opts = dlg.result_options()
        if not opts:
            return
        fmt  = opts["format"]
        path = opts["path"]
        self._last_dir = os.path.dirname(path)
        # Si es GPKG con varias capas, dejar que el usuario elija.
        layer = None
        if fmt == "gpkg":
            try:
                layers = list_gpkg_layers(path)
            except Exception:
                layers = []
            if len(layers) > 1:
                self._importar_gpkg_multicapa(path, layers)
                return
            if len(layers) == 1:
                layer = layers[0]
        self._launch_import(path, layer=layer)

    def _launch_import(self, path, layer=None):
        worker = WorkerImportLayer(path, layer=layer)
        worker.log_signal.connect(lambda m, l: self.status_msg.emit(m))
        worker.finished_sig.connect(self._on_import_done)
        self._workers.append(worker)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()
        self.status_msg.emit(f"📥 Importando {os.path.basename(path)}…")

    def _on_import_done(self, ok, payload):
        if not ok or not payload:
            self.status_msg.emit("⚠ Importación sin resultados.")
            return
        rings = payload.get("rings", [])
        if not rings:
            self.status_msg.emit("⚠ No se encontraron polígonos en el archivo.")
            return
        name = payload.get("name", "capa_importada")
        n    = payload.get("n_features", len(rings))
        names = [f"{name}_{i+1}" for i in range(len(rings))]
        # Capturar y preservar el CRS del archivo importado
        crs_str = payload.get("crs", "")
        if crs_str:
            self._current_crs_epsg = crs_str
        self.set_polygons(rings, names)
        if crs_str:
            self.status_msg.emit(f"✅ Importado: {name} ({n} feature(s)) · CRS: {crs_str}")
        else:
            self.status_msg.emit(f"✅ Importado: {name} ({n} feature(s))")

    #  EXPORTAR (nuevo diálogo personalizado)
    def _open_export_dialog(self, default_format: Optional[str]):
        if not (self._polygons or self._final_rings):
            StyledMessageBox.information(self, "Sin geometrías",
                "Cargue y valide polígonos antes de exportar.")
            return
        has_corrected = bool(self._final_rings)
        has_original  = bool(self._polygons)
        dlg = ExportDialog(
            parent=self,
            default_format=default_format or "gpkg",
            default_dir=getattr(self, "_last_dir", "") or os.path.expanduser("~"),
            default_stem="export",
            has_corrected=has_corrected,
            has_original=has_original,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        opts = dlg.result_options()
        if not opts: return
        self._last_dir = opts["folder"]
        self._dispatch_export(opts)

    def _dispatch_export(self, opts: dict):
        """Lanza los workers de exportación según las opciones del diálogo."""
        fmt    = opts["format"]
        ext    = opts["extension"]
        folder = opts["folder"]
        stem   = opts["stem"]
        which  = opts["which"]
        dpi    = opts["dpi"]
        inc    = opts["include_attrs"]

        # Confirmación profesional: dejamos al usuario CLARO qué se exporta
        which_label = {
            "corrected": "✅ Geometría CORREGIDA",
            "original":  "⚠ Geometría ORIGINAL (sin correcciones)",
            "both":      "📦 Ambas: ORIGINAL y CORREGIDA (2 archivos)",
        }.get(which, which)
        estado_corr = ("Las correcciones SÍ se han aplicado en memoria." 
                       if self._corrections_applied
                       else "Las correcciones NO se han aplicado todavía.\n"
                            "Si elige «corregido» se exportará la geometría tal "
                            "como está actualmente cargada (puede coincidir con "
                            "el original si no había observaciones).")
        msg_box = StyledMessageBox.question(
            self,
            "Confirmar exportación",
            "Está a punto de exportar:\n\n"
            f"  • Formato       : {fmt.upper()} ({ext})\n"
            f"  • Versión       : {which_label}\n"
            f"  • Carpeta       : {folder}\n"
            f"  • Nombre base   : {stem}\n\n"
            f"Estado actual:\n  {estado_corr}\n\n"
            "¿Desea continuar?"
        )
        if not msg_box:
            self.status_msg.emit("Exportación cancelada por el usuario.")
            return

        # Lista de (rings, suffix) según which
        plan: List[Tuple[List, str]] = []
        if which == "corrected":
            plan.append((self._final_rings or self._polygons, ""))
        elif which == "original":
            plan.append((self._polygons, ""))
        elif which == "both":
            plan.append((self._polygons, "_original"))
            plan.append((self._final_rings or self._polygons, "_corregido"))

        self._pending_exports = len(plan)
        self._export_success_paths: List[str] = []
        self._export_failed_paths: List[str] = []

        for rings, suffix in plan:
            out_name = f"{stem}{suffix}{ext}"
            out_path = os.path.join(folder, out_name)
            # Extraer EPSG numérico del CRS actual si está disponible
            src_epsg_num = None
            crs_str = getattr(self, "_current_crs_epsg", None) or ""
            if crs_str:
                try:
                    src_epsg_num = int(crs_str.upper().replace("EPSG:", ""))
                except Exception:
                    pass
            worker = WorkerExportLayers(rings, out_path, fmt,
                                        src_epsg=src_epsg_num,
                                        names=self._names,
                                        include_attrs=inc,
                                        dpi=dpi)
            worker.log_signal.connect(lambda m, l: self.status_msg.emit(m))
            worker.finished_sig.connect(self._on_export_done)
            self._workers.append(worker)
            worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
            worker.start()
            self.status_msg.emit(f"📤 Exportando {out_name}…")

    def _on_export_done(self, ok: bool, path: str):
        if ok and path:
            self._export_success_paths.append(path)
        else:
            self._export_failed_paths.append(path or "(desconocido)")
        self._pending_exports -= 1
        if self._pending_exports <= 0:
            self._show_export_summary()

    def _show_export_summary(self):
        ok_n   = len(self._export_success_paths)
        fail_n = len(self._export_failed_paths)
        if ok_n and not fail_n:
            paths = "\n".join(f"• {p}" for p in self._export_success_paths)
            StyledMessageBox.success(self, "Exportación completada",
                f"Se generó/aron {ok_n} archivo(s):",
                detail=paths)
        elif ok_n and fail_n:
            paths_ok = "\n".join(f"✅ {p}" for p in self._export_success_paths)
            paths_no = "\n".join(f"❌ {p}" for p in self._export_failed_paths)
            StyledMessageBox.warning(self, "Exportación parcial",
                f"{ok_n} archivo(s) generado(s), {fail_n} con error.",
                detail=paths_ok + "\n" + paths_no)
        else:
            paths_no = "\n".join(f"❌ {p}" for p in self._export_failed_paths)
            StyledMessageBox.critical(self, "Exportación fallida",
                "No se pudo exportar ningún archivo.",
                detail=paths_no)

    #  TRANSFORMAR CRS  — versión profesional con verificación y
    #  opción de "guardar sin aplicar" en SHP / GPKG / GeoJSON.
    def _open_transform_dialog(self):
        if not self._polygons:
            StyledMessageBox.information(self, _TIT_SIN_POLIGONOS,
                "Cargue polígonos primero.")
            return
        if not _HAS_PYPROJ:
            StyledMessageBox.warning(self, "Dependencia faltante",
                "Instale pyproj:\n  pip install pyproj")
            return
        dlg = _TransformDialog(self, list(CRS_MAP.items()))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        src_name, src_epsg = dlg.src_crs
        dst_name, dst_epsg = dlg.dst_crs
        action = dlg.action  # "apply" o "save_only"
        out_fmt = dlg.out_format  # "shp" | "gpkg" | "geojson" (solo si save_only)

        # Verificaciones previas
        if src_epsg == dst_epsg:
            StyledMessageBox.information(self, "Sin cambio",
                "El sistema de ORIGEN y el sistema DESTINO son iguales.\n"
                "No se realiza ninguna transformación.")
            return
        if not self._confirmar_rangos_crs(src_name):
            return

        # Ejecutar transformación
        try:
            new_rings = self._transformar_anillos(src_epsg, dst_epsg)
        except Exception as e:
            StyledMessageBox.critical(self, "Error de transformación",
                f"No se pudo transformar:\n{e}")
            return

        # Acción según elección del usuario
        if action == "apply":
            self.set_polygons(new_rings, self._names)
            self._final_rings = new_rings
            self._current_crs_epsg = dst_epsg
            StyledMessageBox.success(self, "Transformación aplicada",
                "Los polígonos en memoria se transformaron:\n"
                f"  {src_name}  →  {dst_name}\n\n"
                "El archivo cargado fue MODIFICADO en memoria.\n"
                "Use «📤 Exportar» para guardar el resultado en disco.")
            self.status_msg.emit(f"🌐 CRS aplicado: {src_name} → {dst_name}")
            return

        # action == "save_only" — guardar sin tocar lo cargado
        self._save_transformed_only(new_rings, src_name, dst_name,
                                    dst_epsg, out_fmt)

    @staticmethod
    def _avisos_rango_utm(src_name, x_min, x_max, y_min, y_max):
        """Lista avisos si las coordenadas no calzan con el rango UTM."""
        warn_msgs = []
        if "UTM" in src_name.upper():
            if not (1e5 <= x_min <= 9e5) or not (1e5 <= x_max <= 9e5):
                warn_msgs.append(
                    "Coordenadas X fuera del rango UTM esperado "
                    f"[100 000 ; 900 000]. Valor real: [{x_min:,.0f} ; {x_max:,.0f}].")
            if not (0 <= y_min <= 1e7) or not (0 <= y_max <= 1e7):
                warn_msgs.append(
                    "Coordenadas Y fuera del rango UTM esperado "
                    f"[0 ; 10 000 000]. Valor real: [{y_min:,.0f} ; {y_max:,.0f}].")
        return warn_msgs

    def _confirmar_rangos_crs(self, src_name):
        """Pide confirmación si las coordenadas no calzan con el CRS de origen.
        Devuelve True para continuar con la transformación."""
        try:
            xs = [p[0] for ring in self._polygons for p in ring]
            ys = [p[1] for ring in self._polygons for p in ring]
            warn_msgs = self._avisos_rango_utm(
                src_name, min(xs), max(xs), min(ys), max(ys))
            if warn_msgs:
                texto = ("Se detectaron posibles inconsistencias entre las coordenadas "
                         "actuales y el sistema de ORIGEN seleccionado:\n\n• "
                         + "\n• ".join(warn_msgs)
                         + "\n\nVerifique cuidadosamente el CRS de origen "
                           "antes de continuar. ¿Desea continuar de todos modos?")
                return StyledMessageBox.question(self,
                        "⚠ Verificación de coordenadas", texto,
                        ok_label="Continuar", cancel_label="Cancelar")
        except Exception:
            pass
        return True

    def _transformar_anillos(self, src_epsg, dst_epsg):
        """Reproyecta los anillos cargados del CRS de origen al destino."""
        from pyproj import Transformer
        tr = Transformer.from_crs(src_epsg, dst_epsg, always_xy=True)
        source_rings = self._final_rings or self._polygons
        new_rings = []
        for ring in source_rings:
            new_ring = [tr.transform(x, y) for x, y in ring]
            new_rings.append([(float(a), float(b)) for a, b in new_ring])
        return new_rings

    def _save_transformed_only(self, new_rings, src_name, dst_name,
                                dst_epsg, out_fmt):
        """Guarda en disco el resultado de la transformación SIN aplicarlo
        a las geometrías cargadas en memoria. Soporta SHP / GPKG / GeoJSON."""
        ext_map = {"shp": ".shp", "gpkg": ".gpkg", "geojson": ".geojson"}
        filter_map = {
            "shp":     "Shapefile (*.shp)",
            "gpkg":    "GeoPackage (*.gpkg)",
            "geojson": "GeoJSON (*.geojson)",
        }
        ext = ext_map.get(out_fmt, ".gpkg")
        flt = filter_map.get(out_fmt, "GeoPackage (*.gpkg)")
        default_name = f"transformado_{dst_epsg.replace(':','_')}{ext}"
        default_dir = getattr(self, "_last_dir", "") or os.path.expanduser("~")
        path, _ = QFileDialog.getSaveFileName(self,
            "Guardar transformación (sin aplicar al archivo cargado)",
            os.path.join(default_dir, default_name), flt)
        if not path:
            self.status_msg.emit("Guardado de transformación cancelado.")
            return
        # Asegurar extensión correcta
        if not path.lower().endswith(ext):
            path += ext
        self._last_dir = os.path.dirname(path)

        try:
            import geopandas as gpd
            geoms, attrs = self._geometrias_para_guardar(new_rings)
            if not geoms:
                StyledMessageBox.warning(self, "Nada para guardar",
                    "No hay geometrías válidas para escribir.")
                return
            gdf = gpd.GeoDataFrame(attrs, geometry=geoms, crs=dst_epsg)
            driver_map = {"shp":"ESRI Shapefile", "gpkg":"GPKG", "geojson":"GeoJSON"}
            gdf.to_file(path, driver=driver_map[out_fmt], encoding="utf-8")
            StyledMessageBox.success(self,
                "✅ Transformación guardada (sin aplicar)",
                "Se guardó el resultado transformado SIN modificar los "
                "polígonos cargados en memoria.\n\n"
                f"  • Formato     : {out_fmt.upper()}\n"
                f"  • CRS destino : {dst_name} ({dst_epsg})\n"
                f"  • Archivo     : {path}\n\n"
                "💡 Los polígonos cargados en la sesión NO fueron modificados.")
            self.status_msg.emit(
                f"💾 Transformación guardada: {os.path.basename(path)} "
                f"({src_name} → {dst_name})")
        except Exception as e:
            StyledMessageBox.critical(self,
                "Error al guardar transformación",
                f"No se pudo escribir el archivo:\n{e}\n\n"
                "Verifique que tiene permiso de escritura en la carpeta "
                "y que las dependencias (geopandas, fiona) están instaladas.")

    def _geometrias_para_guardar(self, new_rings):
        """Construye las geometrías y atributos a escribir en disco."""
        from shapely.geometry import Polygon
        geoms, attrs = [], []
        for i, ring in enumerate(new_rings):
            pts = list(ring)
            if len(pts) >= 3:
                if pts[0] != pts[-1]:
                    pts.append(pts[0])
                try:
                    geoms.append(Polygon(pts))
                    attrs.append({
                        "POLI_ID": f"{i+1:04d}",
                        "NOMBRE":  self._names[i] if i < len(self._names) else f"P{i+1}",
                    })
                except Exception:
                    continue
        return geoms, attrs

    # Utilidades
    def _cleanup_worker(self, worker):
        try:
            if worker in self._workers:
                self._workers.remove(worker)
        except Exception:
            pass

    def update_theme(self):
        try: self.preview.update_theme()
        except Exception: pass


#  Diálogo de transformación CRS — versión profesional con:
#    · selección de CRS origen/destino
#    · verificación previa de rangos
#    · elección entre APLICAR al archivo cargado, o GUARDAR sin aplicar
#      en SHP / GPKG / GeoJSON
class _TransformDialog(QDialog):
    def __init__(self, parent, crs_items: list):
        super().__init__(parent)
        from PySide6.QtWidgets import (QButtonGroup, QRadioButton, QGroupBox)
        self._QButtonGroup = QButtonGroup
        self._QRadioButton = QRadioButton
        self._QGroupBox    = QGroupBox

        self.setWindowTitle("🌐  Transformar sistema de coordenadas")
        self.setMinimumWidth(sc(560))
        self.setStyleSheet(
            f"QDialog{{background:{C.get('panel','#1A2535')};}} "
            f"QLabel{{color:{C.get('text','#F1F5F9')};}} "
            f"QComboBox{{background:{C.get('input','#141F2E')}; "
            f"color:{C.get('text','#F1F5F9')}; "
            f"border:1px solid {C.get('border','#2D3F55')}; "
            f"border-radius:5px; padding:4px 8px;}} "
            f"QGroupBox{{color:{C.get('text','#F1F5F9')}; "
            f"border:1px solid {C.get('border','#2D3F55')}; "
            "border-radius:6px; margin-top:10px; padding-top:10px; "
            f"font-weight:700;}} "
            f"QGroupBox::title{{subcontrol-origin:margin; left:10px; "
            f"padding:0 5px; color:{C.get('accent','#3B82F6')};}} "
            f"QRadioButton{{color:{C.get('text','#F1F5F9')}; "
            f"padding:4px 2px; spacing:6px;}} "
            f"QPushButton{{background:{C.get('accent2','#10B981')}; color:#FFF; "
            f"border-radius:6px; padding:6px 14px; font-weight:700;}}"
            f"QPushButton:hover{{background:{C.get('success','#22C55E')};}}")

        # Resultados (leídos por el panel tras accept())
        self.src_crs    = None
        self.dst_crs    = None
        self.action     = "apply"   # "apply" | "save_only"
        self.out_format = "gpkg"    # "shp" | "gpkg" | "geojson"

        self._items = crs_items
        v = QVBoxLayout(self); v.setSpacing(sc(10))
        v.setContentsMargins(sc(16), sc(14), sc(16), sc(14))
        lbl_t = QLabel("Transformación de coordenadas UTM")
        lbl_t.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; "
                            f"font-weight:800; font-size:{scf(11)}pt;")
        v.addWidget(lbl_t)
        lbl_h = QLabel("Seleccione el sistema de origen y el sistema destino.\n"
                       "Se soporta conversión entre PSAD56 y WGS84 (UTM).")
        lbl_h.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; "
                            f"font-size:{scf(9)}pt;")
        lbl_h.setWordWrap(True); v.addWidget(lbl_h)

        v.addWidget(QLabel("Sistema de coordenadas ORIGEN:"))
        self.cb_src = QComboBox()
        for name, code in crs_items:
            self.cb_src.addItem(f"{name}  ({code})", (name, code))
        v.addWidget(self.cb_src)

        arrow = QLabel("⬇   transforma hacia   ⬇")
        arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        arrow.setStyleSheet(f"color:{C.get('accent2','#10B981')}; "
                            f"font-weight:700; font-size:{scf(9)}pt;")
        v.addWidget(arrow)

        v.addWidget(QLabel("Sistema de coordenadas DESTINO:"))
        self.cb_dst = QComboBox()
        for name, code in crs_items:
            self.cb_dst.addItem(f"{name}  ({code})", (name, code))
        if len(crs_items) > 1:
            self.cb_dst.setCurrentIndex(1)
        v.addWidget(self.cb_dst)

        nota = QLabel("ℹ  Conversión PSAD56 ↔ WGS84: use Zona 17S, 18S o 19S "
                      "según su área de trabajo.")
        nota.setStyleSheet(f"color:{C.get('text_muted','#64748B')}; "
                           f"font-size:{scf(8)}pt;")
        nota.setWordWrap(True); v.addWidget(nota)

        # GROUP: acción a realizar
        gb_action = QGroupBox("¿Qué desea hacer con el resultado?")
        ga = QVBoxLayout(gb_action); ga.setContentsMargins(sc(10), sc(8), sc(10), sc(8))
        self.rb_apply = QRadioButton(
            "🔁  Aplicar al archivo cargado (modifica la geometría en memoria)")
        self.rb_apply.setChecked(True)
        self.rb_apply.setToolTip("Los polígonos cargados serán reemplazados "
                                 "por la versión transformada.")
        self.rb_save  = QRadioButton(
            "💾  Guardar transformación a un archivo (NO aplica al cargado)")
        self.rb_save.setToolTip("Genera un archivo nuevo en disco con el "
                                "resultado transformado, sin alterar los "
                                "polígonos actualmente cargados.")
        ga.addWidget(self.rb_apply)
        ga.addWidget(self.rb_save)

        # Sub-fila con formato (solo activa cuando rb_save)
        fmt_row = QHBoxLayout()
        fmt_row.setContentsMargins(sc(28), 0, 0, 0)
        self.lbl_fmt = QLabel("Formato de salida:")
        self.lbl_fmt.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')};")
        self.cb_fmt = QComboBox()
        self.cb_fmt.addItem("GeoPackage  (.gpkg) — recomendado", "gpkg")
        self.cb_fmt.addItem("Shapefile   (.shp)",                "shp")
        self.cb_fmt.addItem("GeoJSON     (.geojson)",            "geojson")
        fmt_row.addWidget(self.lbl_fmt)
        fmt_row.addWidget(self.cb_fmt, stretch=1)
        ga.addLayout(fmt_row)
        # Estado inicial: format deshabilitado (apply marcado)
        self.lbl_fmt.setEnabled(False)
        self.cb_fmt.setEnabled(False)
        self.rb_apply.toggled.connect(lambda on: (
            self.lbl_fmt.setEnabled(not on), self.cb_fmt.setEnabled(not on)))
        v.addWidget(gb_action)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                              QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._on_ok); bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("  Continuar  ")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("  Cancelar  ")
        v.addWidget(bb)

    def _on_ok(self):
        self.src_crs    = self.cb_src.currentData()
        self.dst_crs    = self.cb_dst.currentData()
        self.action     = "apply" if self.rb_apply.isChecked() else "save_only"
        self.out_format = self.cb_fmt.currentData() or "gpkg"
        self.accept()
        

#  Ventana emergente del MAPA — ampliable, redimensionable, con zoom/pan,
#  marcadores avanzados y etiquetas configurables.
class _MapPopupWindow(QDialog):
    """Ventana emergente independiente que muestra el mapa con todos los
    polígonos cargados. Incluye barra de navegación de matplotlib, zoom
    con rueda del mouse y panel de opciones avanzadas (etiquetas, vértices,
    marcadores de error). Por defecto las etiquetas vienen DESACTIVADAS
    para mantener el mapa legible cuando hay muchos polígonos."""

    def __init__(self, parent=None,
                 rings_original=None, rings_corrected=None,
                 validation_results=None, names=None,
                 corrections_applied: bool = False):
        super().__init__(parent)
        self._orig = rings_original or []
        self._corr = rings_corrected or rings_original or []
        self._val  = validation_results or []
        self._names = names or [f"P{i+1}" for i in range(len(self._orig))]
        self._corr_applied = corrections_applied

        self.setWindowTitle("🗺  Mapa de polígonos — vista ampliable")
        self.setMinimumSize(sc(900), sc(620))
        self.resize(sc(1180), sc(760))
        self.setStyleSheet(f"QDialog{{background:{C.get('bg','#0F1923')};}}")
        # Habilitar maximizar/minimizar/redimensionar
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        self.setSizeGripEnabled(True)
        # Estado de opciones (por defecto: SIN etiquetas — mapa más limpio)
        self._show_labels       = False
        self._show_vertices     = True
        self._show_error_marks  = True
        self._use_corrected     = self._corr_applied  # si hay correcciones
        self._build()

    # Construcción
    def _build(self):
        from PySide6.QtWidgets import QCheckBox
        v = QVBoxLayout(self); v.setContentsMargins(sc(10),sc(10),sc(10),sc(10))
        v.setSpacing(sc(8))

        # Header
        hdr = QFrame()
        hdr.setStyleSheet(
            f"background:{C.get('panel','#1A2535')}; border-radius:{sc(6)}px; "
            f"border:1px solid {C.get('border','#2D3F55')};")
        hh = QHBoxLayout(hdr); hh.setContentsMargins(sc(14),sc(8),sc(14),sc(8))
        lbl_t = QLabel("🗺  Vista cartográfica · análisis visual de geometrías")
        lbl_t.setStyleSheet(
            f"color:{C.get('accent','#3B82F6')}; font-weight:800; "
            f"font-size:{scf(11)}pt;")
        n_err = sum(1 for r in self._val if not r.get("valid_final", True))
        info = f"  {len(self._orig)} polígono(s)  ·  {n_err} con observaciones"
        if self._corr_applied:
            info += "  ·  ✅ correcciones aplicadas"
        lbl_inf = QLabel(info)
        lbl_inf.setStyleSheet(
            f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(9)}pt;")
        hh.addWidget(lbl_t); hh.addWidget(lbl_inf); hh.addStretch()
        v.addWidget(hdr)

        # Panel de opciones avanzadas
        opts = QFrame()
        opts.setStyleSheet(
            f"background:{C.get('panel2','#1E2D40')}; border-radius:{sc(5)}px; "
            f"border:1px solid {C.get('border','#2D3F55')};")
        oh = QHBoxLayout(opts); oh.setContentsMargins(sc(10),sc(6),sc(10),sc(6))
        oh.setSpacing(sc(14))
        lbl_o = QLabel("⚙  Opciones avanzadas:")
        lbl_o.setStyleSheet(
            f"color:{C.get('accent','#3B82F6')}; font-weight:700; "
            f"font-size:{scf(9)}pt;")
        oh.addWidget(lbl_o)

        def _mk_check(text, init, tooltip, callback):
            cb = QCheckBox(text)
            cb.setChecked(init)
            cb.setToolTip(tooltip)
            cb.setStyleSheet(
                f"QCheckBox {{color:{C.get('text','#F1F5F9')};"
                f" font-size:{scf(9)}pt; padding:2px 4px;}}"
                f"QCheckBox::indicator {{width:14px; height:14px;}}")
            cb.toggled.connect(callback)
            return cb

        self.chk_labels = _mk_check(
            "Etiquetas", self._show_labels,
            "Mostrar el nombre / ID de cada polígono sobre el mapa.\n"
            "Por defecto DESACTIVADAS para evitar saturación visual.",
            self._on_toggle_labels)
        self.chk_verts = _mk_check(
            "Vértices", self._show_vertices,
            "Mostrar puntos en cada vértice del polígono.",
            self._on_toggle_verts)
        self.chk_errs = _mk_check(
            "Marcadores de error", self._show_error_marks,
            "Resaltar con círculos rojos los vértices que generan errores "
            "(duplicados, etc.).",
            self._on_toggle_errs)
        oh.addWidget(self.chk_labels)
        oh.addWidget(self.chk_verts)
        oh.addWidget(self.chk_errs)

        if self._corr and self._corr_applied:
            self.chk_corr = _mk_check(
                "Mostrar versión corregida", self._use_corrected,
                "Si está activado, muestra la geometría YA CORREGIDA; "
                "si está desactivado, muestra la geometría original.",
                self._on_toggle_corr)
            oh.addWidget(self.chk_corr)
        oh.addStretch()
        v.addWidget(opts)

        # Hint de uso del mouse
        hint = QLabel(
            "🖱  Use la <b>rueda del mouse</b> para hacer zoom · "
            "active <b>Pan</b> en la barra inferior y arrastre para mover · "
            "Use <b>Home</b> para restablecer la vista.")
        hint.setStyleSheet(
            f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(8.5)}pt; "
            "padding:2px 8px;")
        hint.setWordWrap(True)
        v.addWidget(hint)

        # Canvas matplotlib + toolbar
        self._canvas_frame = QFrame()
        self._canvas_frame.setStyleSheet(
            f"QFrame{{background:#FFFFFF; border:1px solid {C.get('border','#2D3F55')}; "
            f"border-radius:{sc(6)}px;}}")
        self._canvas_layout = QVBoxLayout(self._canvas_frame)
        self._canvas_layout.setContentsMargins(sc(4),sc(4),sc(4),sc(4))
        v.addWidget(self._canvas_frame, stretch=1)

        # Botón cerrar
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.accept)
        bb.button(QDialogButtonBox.StandardButton.Close).setText("  Cerrar  ")
        bb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        v.addWidget(bb)

        # Render inicial
        self._render()

    # Eventos de checkboxes
    def _on_toggle_labels(self, on): self._show_labels = on;       self._render()
    def _on_toggle_verts(self, on):  self._show_vertices = on;     self._render()
    def _on_toggle_errs(self, on):   self._show_error_marks = on;  self._render()
    def _on_toggle_corr(self, on):   self._use_corrected = on;     self._render()

    # Render del mapa
    def _limpiar_canvas(self):
        """Retira el canvas anterior del contenedor del mapa."""
        while self._canvas_layout.count():
            it = self._canvas_layout.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)

    def _estilo_toolbar_mapa(self, toolbar):
        """Aplica el estilo de la suite a la barra de navegación del mapa."""
        toolbar.setStyleSheet(
            f"QToolBar {{background:{C.get('panel2','#1E2D40')};"
            f" border:none; border-bottom:1px solid {C.get('border','#2D3F55')};"
            f" padding:2px;}}"
            f"QToolButton {{background:transparent;"
            f" color:{C.get('text','#F1F5F9')}; border:none;"
            f" padding:3px 6px; border-radius:3px;}}"
            f"QToolButton:hover {{background:{C.get('accent','#3B82F6')}; color:white;}}"
            f"QToolButton:checked {{background:{C.get('accent','#3B82F6')}; color:white;}}"
            f"QLabel {{color:{C.get('text_dim','#94A3B8')}; font-size:8pt;}}"
        )

    def _dibujar_poligono_popup(self, ax, i, ring, col):
        """Dibuja un polígono con vértices, etiqueta y marcadores de error."""
        base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else list(ring)
        xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
        ax.fill(xs, ys, alpha=0.20, color=col, zorder=2)
        ax.plot(xs, ys, color=col, linewidth=1.6, zorder=3)
        if self._show_vertices:
            ax.scatter([p[0] for p in base], [p[1] for p in base],
                       s=14, color=col, zorder=4)
        if self._show_labels and base:
            cx = sum(p[0] for p in base) / len(base)
            cy = sum(p[1] for p in base) / len(base)
            name = self._names[i] if i < len(self._names) else f"P{i+1}"
            ax.text(cx, cy, name, ha="center", va="center",
                    fontsize=9, color=col, fontweight="bold", zorder=10,
                    bbox={"boxstyle": 'round,pad=0.2', "fc": 'white', "ec": col, "alpha": 0.85})
        if self._show_error_marks and i < len(self._val):
            self._marcar_errores_popup(ax, base, self._val[i])

    @staticmethod
    def _marcar_errores_popup(ax, base, r):
        """Rodea con círculos rojos los vértices con problemas detectados."""
        for vpos in r.get("duplicate_positions", []) or []:
            if 0 <= vpos < len(base):
                ax.scatter([base[vpos][0]],[base[vpos][1]], s=140,
                           facecolor="none", edgecolor="#EF4444",
                           linewidths=2.2, zorder=8)
        if r.get("degenerate") and base:
            ax.scatter([base[0][0]],[base[0][1]], s=140,
                       facecolor="none", edgecolor="#EF4444",
                       linewidths=2.2, zorder=8)

    @staticmethod
    def _conectar_zoom_popup(ax, canvas):
        """Activa el zoom con rueda del mouse centrado en el cursor."""
        def _on_scroll(event):
            if event.inaxes != ax:
                return
            base_scale = 1.2
            xdata, ydata = event.xdata, event.ydata
            cur_xlim = ax.get_xlim(); cur_ylim = ax.get_ylim()
            scale = 1/base_scale if event.button == 'up' else base_scale
            new_w = (cur_xlim[1]-cur_xlim[0])*scale
            new_h = (cur_ylim[1]-cur_ylim[0])*scale
            relx = (cur_xlim[1]-xdata)/(cur_xlim[1]-cur_xlim[0])
            rely = (cur_ylim[1]-ydata)/(cur_ylim[1]-cur_ylim[0])
            ax.set_xlim([xdata-new_w*(1-relx), xdata+new_w*relx])
            ax.set_ylim([ydata-new_h*(1-rely), ydata+new_h*rely])
            canvas.draw_idle()
        canvas.mpl_connect('scroll_event', _on_scroll)

    def _render(self):
        """Dibuja el mapa del popup con los polígonos y sus marcadores."""
        self._limpiar_canvas()
        try:
            import matplotlib; matplotlib.use("QtAgg")
            import matplotlib.pyplot as plt
            from matplotlib.backends.backend_qtagg import (
                FigureCanvasQTAgg as FigureCanvas,
                NavigationToolbar2QT as NavigationToolbar,
            )
            from core import map_overlays as mo
        except Exception as e:
            lbl = QLabel(f"No se pudo cargar matplotlib:\n{e}")
            lbl.setStyleSheet("color:#EF4444; padding:30px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._canvas_layout.addWidget(lbl)
            return

        rings = self._corr if self._use_corrected else self._orig
        fig = plt.Figure(figsize=(8, 6), facecolor="#FFFFFF")
        canvas = FigureCanvas(fig)
        toolbar = NavigationToolbar(canvas, self._canvas_frame)
        self._estilo_toolbar_mapa(toolbar)
        self._canvas_layout.addWidget(canvas, stretch=1)
        self._canvas_layout.addWidget(toolbar)

        ax = fig.add_subplot(111)
        ax.set_facecolor("#F8FAFC")
        colores = ["#3B82F6","#10B981","#8B5CF6","#F59E0B","#EC4899","#06B6D4",
                   "#84CC16","#EF4444","#A855F7","#14B8A6"]
        for i, ring in enumerate(rings):
            if ring:
                self._dibujar_poligono_popup(ax, i, ring, colores[i % len(colores)])

        ax.set_aspect("equal", "box")
        ax.grid(True, color="#CBD5E1", linewidth=0.5, linestyle="--", alpha=0.6)
        try:
            mo.apply_coord_frame(ax, font_size=7, label_size=9)
            mo.draw_north(ax)
        except Exception:
            pass
        fig.tight_layout(pad=0.6)
        self._conectar_zoom_popup(ax, canvas)
        canvas.draw_idle()
