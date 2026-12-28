# -*- coding: utf-8 -*-
"""
dialogs/verificacion_window.py
VentanaVerificacion — panel de verificación geométrica profesional.
Se abre desde el botón «🔍 VERIFICAR EXCEL» del PanelPoligonos. Presenta, en
una sola ventana a pantalla completa y con estética de software comercial:
┌──────────────────────────────────────────────────────────────────────┐
│  HEADER  ·  título · resumen rápido · acciones (exportar / regenerar) │
├───────────────┬──────────────────────────┬───────────────────────────┤
│  KPIs (fila de tarjetas: OK / Avisos / Errores / Vértices / Área)     │
├───────────────┼──────────────────────────┼───────────────────────────┤
│ LISTA de      │   VISOR matplotlib del    │  DETALLE de las 5         │
│ polígonos     │   polígono seleccionado   │  validaciones (A-E)       │
│ (semáforo)    │   (resalta problemas)     │  con explicación de qué   │
│               │                           │  se revisó y cómo         │
└───────────────┴──────────────────────────┴───────────────────────────┘
La lógica de validación reside en `core.gis_validation` (función pura
`validate_polygons`). Esta ventana SOLO presenta los resultados; no recalcula
geometría por su cuenta salvo para dibujar.
Uso típico:
win = VentanaVerificacion(parent, polygons, names=None,
meta={"archivo": "...", "tol": 0.02, "crs": "..."})
win.regenerar_solicitado.connect(panel._generar)   # opcional
win.show()
Si shapely no está instalado, la detección de auto-intersección y
superposición se desactiva con un aviso, pero el resto (duplicados,
orientación, degeneración, métricas) sigue funcionando.
"""

from __future__ import annotations

import os
import html
import math
from datetime import datetime
from typing import List, Tuple, Optional, Dict, Any

from PySide6.QtCore import Qt, Signal, QSize
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor, QColor, QFont
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame,
    QLabel, QPushButton, QListWidget, QListWidgetItem, QTextEdit,
    QSplitter, QSizePolicy, QScrollArea, QFileDialog, QMessageBox,
    QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
    QAbstractItemView,
)

from config.colors import C
from core import gis_validation as gv

# Literales repetidos en el resumen y en la exportación a Excel.
_LBL_CON_ERROR = "CON ERROR"
_HTML_CIERRE_DIV = "</div>"
_LBL_FILA_EXCEL = "Fila Excel"
_FMT_NUM_4DEC = "#,##0.0000"

try:
    from core.scaling import sc, scf
except Exception:                                          # pragma: no cover
    def sc(x): return int(x)
    def scf(x): return float(x)

# matplotlib embebido (opcional pero recomendado)
try:
    import matplotlib
    matplotlib.use("QtAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as _Canvas
    _HAS_MPL = True
except Exception:                                          # pragma: no cover
    _HAS_MPL = False

try:
    import shapely                                          # noqa: F401
    _HAS_SHAPELY = True
except Exception:
    _HAS_SHAPELY = False


#  Paleta semántica de la ventana (independiente del tema)
COL_OK    = "#10B981"
COL_WARN  = "#F59E0B"
COL_ERR   = "#EF4444"
COL_INFO  = "#3B82F6"
COL_MUTED = C.get("text_muted", "#64748B")
COL_PROB  = "#EF4444"          # segmentos/vértices problemáticos
COL_POLY  = C.get("accent", "#3B82F6")


def _fmt_full(x) -> str:
    """Devuelve el valor numérico SIN redondeo perceptible (para revisiones).

    Muestra todos los decimales significativos del float (hasta la precisión
    nativa) y elimina solo los ceros finales superfluos. No trunca a 2 decimales
    como hacía el formato anterior.
    """
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    # repr(float) da la representación mínima que round-trip-ea el valor exacto.
    s = repr(v)
    if "e" in s or "E" in s:   # notación científica: dejarla tal cual
        return s
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


# Definición declarativa de las 5 validaciones, para el panel de detalle y
# para el informe exportado. Cada una explica QUÉ revisa y CÓMO lo comprueba.
CHECKS = [
    {
        "id": "A",
        "titulo": "Vértices duplicados consecutivos",
        "que": "Detecta y elimina vértices repetidos o casi-coincidentes "
               "que aparecen uno tras otro (incluido el cierre del anillo).",
        "como": "Recorre los vértices y mide la distancia euclidiana entre "
                "cada par consecutivo. Si es menor que la tolerancia "
                f"({gv.DUP_TOLERANCE} m) se considera duplicado y se descarta.",
        "porque": "Los vértices duplicados generan segmentos de longitud cero "
                  "que invalidan la geometría en Oracle Spatial y en la mayoría "
                  "de motores GIS.",
    },
    {
        "id": "B",
        "titulo": "Orientación del anillo (horario → antihorario)",
        "que": "Comprueba el sentido de giro del anillo exterior y lo corrige "
               "a antihorario cuando es necesario.",
        "como": "Calcula el área con signo mediante la fórmula del trapecio "
                "de Gauss:  Σ (x[i+1]−x[i])·(y[i+1]+y[i]) / 2.  "
                "Si el resultado es positivo el anillo va en sentido horario "
                "y se invierte el orden de los vértices.",
        "porque": "Oracle Spatial (y el estándar SDO_GEOMETRY) exige anillos "
                  "exteriores en sentido antihorario; un sentido erróneo se "
                  "interpreta como un hueco.",
    },
    {
        "id": "C",
        "titulo": "Auto-intersección (geometría simple)",
        "que": "Detecta si los lados del polígono se cruzan entre sí "
               "(forma de «lazo» o «corbatín»).",
        "como": "Construye el polígono con shapely y evalúa la propiedad "
                "is_simple. Si no es simple, intenta repararlo con buffer(0), "
                "que reconstruye la frontera sin cruces.",
        "porque": "Un polígono que se cruza a sí mismo tiene área ambigua y "
                  "es rechazado al cargarse en una base de datos espacial.",
        "needs_shapely": True,
    },
    {
        "id": "D",
        "titulo": "Superposición entre polígonos",
        "que": "Identifica pares de polígonos que se solapan (no solo que se "
               "tocan por el borde).",
        "como": "Para cada par (i, j) evalúa intersects() y descarta los casos "
                "en que solo touches(); cuando hay solape real calcula el área "
                "de la intersección.",
        "porque": "Las superposiciones suelen indicar errores de digitalización "
                  "o duplicación de predios y deben resolverse antes de publicar.",
        "needs_shapely": True,
    },
    {
        "id": "E",
        "titulo": "Polígono mínimo válido",
        "que": "Verifica que cada polígono tenga al menos 3 vértices distintos "
               "y un área estrictamente positiva.",
        "como": "Cuenta los vértices únicos (descartando casi-duplicados) y "
                "calcula el área absoluta. Si hay menos de 3 vértices o el área "
                "es nula, el polígono es degenerado.",
        "porque": "Una geometría sin superficie no representa un predio real y "
                  "no puede almacenarse como polígono.",
    },
]


#  Tarjeta KPI
class _KpiCard(QFrame):
    def __init__(self, titulo: str, valor: str, color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("kpi_card")
        self.setStyleSheet(
            f"#kpi_card {{ background:{C.get('card_bg', '#1E2D40')};"
            f" border:1px solid {C.get('border', '#2D3F55')};"
            f" border-left:4px solid {color}; border-radius:10px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(sc(14), sc(10), sc(14), sc(10))
        lay.setSpacing(sc(2))

        self._lbl_val = QLabel(valor)
        self._lbl_val.setStyleSheet(
            f"color:{color}; font-size:{scf(20)}pt; font-weight:800;"
            " background:transparent;")
        self._lbl_tit = QLabel(titulo)
        self._lbl_tit.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(8.5)}pt;"
            " font-weight:600; background:transparent; letter-spacing:0.3px;")
        lay.addWidget(self._lbl_val)
        lay.addWidget(self._lbl_tit)
        self.setMinimumWidth(sc(130))

    def set_value(self, valor: str):
        self._lbl_val.setText(valor)


#  Tarjeta de una validación (en el panel de detalle)
class _CheckCard(QFrame):
    """Tarjeta expandible que describe una validación y su resultado."""

    def __init__(self, check: Dict[str, Any], parent=None):
        super().__init__(parent)
        self._check = check
        self.setObjectName("check_card")
        self._estado = "info"     # info | ok | warn | err | na
        self._build()

    def _build(self):
        self.setStyleSheet(
            f"#check_card {{ background:{C.get('panel2', '#1E2D40')};"
            f" border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:8px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(sc(12), sc(10), sc(12), sc(10))
        lay.setSpacing(sc(4))

        head = QHBoxLayout()
        head.setSpacing(sc(8))
        self._badge = QLabel(self._check["id"])
        self._badge.setFixedSize(sc(24), sc(24))
        self._badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._badge.setStyleSheet(self._badge_style(COL_MUTED))
        head.addWidget(self._badge)

        self._titulo = QLabel(self._check["titulo"])
        self._titulo.setStyleSheet(
            f"color:{C.get('text', '#F1F5F9')}; font-weight:700;"
            f" font-size:{scf(9.5)}pt; background:transparent;")
        self._titulo.setWordWrap(True)
        head.addWidget(self._titulo, stretch=1)

        self._estado_lbl = QLabel("—")
        self._estado_lbl.setStyleSheet(
            f"color:{COL_MUTED}; font-weight:700; font-size:{scf(8.5)}pt;"
            " background:transparent;")
        head.addWidget(self._estado_lbl)
        lay.addLayout(head)

        # Descripción "qué / cómo"
        desc = QLabel(
            f"<b>Qué revisa:</b> {html.escape(self._check['que'])}<br>"
            f"<b>Cómo lo comprueba:</b> {html.escape(self._check['como'])}")
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(8)}pt;"
            " background:transparent;")
        lay.addWidget(desc)

        # Resultado concreto para el polígono seleccionado
        self._resultado = QLabel("")
        self._resultado.setWordWrap(True)
        self._resultado.setStyleSheet(
            f"color:{C.get('text', '#F1F5F9')}; font-size:{scf(8.5)}pt;"
            " font-weight:600; background:transparent; padding-top:2px;")
        lay.addWidget(self._resultado)

    @staticmethod
    def _badge_style(color: str) -> str:
        return (f"background:{color}; color:white; border-radius:6px;"
                f" font-weight:800; font-size:{scf(9)}pt;")

    def set_result(self, estado: str, texto: str):
        """estado ∈ {ok, warn, err, info, na}."""
        self._estado = estado
        col = {"ok": COL_OK, "warn": COL_WARN, "err": COL_ERR,
               "info": COL_INFO, "na": COL_MUTED}.get(estado, COL_MUTED)
        etiqueta = {"ok": "✔ CORRECTO", "warn": "⚠ CORREGIDO",
                    "err": "✖ ERROR", "info": "• INFO",
                    "na": "— NO APLICA"}.get(estado, "—")
        self._badge.setStyleSheet(self._badge_style(col))
        self._estado_lbl.setText(etiqueta)
        self._estado_lbl.setStyleSheet(
            f"color:{col}; font-weight:700; font-size:{scf(8.5)}pt;"
            " background:transparent;")
        self._resultado.setText(texto)
        self._resultado.setStyleSheet(
            f"color:{col}; font-size:{scf(8.5)}pt; font-weight:600;"
            " background:transparent; padding-top:2px;")


#  Ventana principal de verificación
class VentanaVerificacion(QMainWindow):
    """Ventana profesional de verificación geométrica."""

    regenerar_solicitado = Signal()      # el usuario pide regenerar shapefiles
    fila_excel_solicitada = Signal(int)  # ir a una fila del Excel

    def __init__(self, parent=None,
                 polygons: Optional[List[List[Tuple[float, float]]]] = None,
                 names: Optional[List[str]] = None,
                 meta: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.setWindowTitle("Verificación geométrica  —  Suite GIS")
        self.setMinimumSize(sc(960), sc(600))
        self.resize(sc(1180), sc(720))
        self.setStyleSheet(f"background:{C.get('bg', '#0F1923')};")

        self._meta = meta or {}
        self._polygons = [list(r) for r in (polygons or [])]
        if names and len(names) == len(self._polygons):
            self._names = list(names)
        else:
            self._names = [f"Polígono {i + 1}" for i in range(len(self._polygons))]

        self._results: List[Dict[str, Any]] = []
        self._final_rings: List[List[Tuple[float, float]]] = []
        self._cards: List[_CheckCard] = []
        self._current = -1

        self._build_ui()
        self._run_validation()
        self._populate()
        if self._polygons:
            self.lista.setCurrentRow(0)

    # Construcción de la interfaz
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._build_header(root)
        self._build_kpis(root)

        # Cuerpo: splitter de 3 columnas
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setHandleWidth(sc(4))
        body.setContentsMargins(sc(12), sc(8), sc(12), sc(12))
        body.setChildrenCollapsible(False)

        body.addWidget(self._build_left())
        body.addWidget(self._build_center())
        body.addWidget(self._build_right())
        body.setStretchFactor(0, 0)
        body.setStretchFactor(1, 1)
        body.setStretchFactor(2, 0)
        body.setSizes([sc(260), sc(560), sc(360)])

        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(sc(12), 0, sc(12), sc(12))
        wl.addWidget(body)
        root.addWidget(wrap, stretch=1)

        self._build_footer(root)

    def _build_header(self, root):
        hdr = QFrame()
        hdr.setFixedHeight(sc(58))
        hdr.setStyleSheet(
            f"background:{C.get('hdr_bg', '#0D1520')};"
            f" border-bottom:1px solid {C.get('border', '#2D3F55')};")
        h = QHBoxLayout(hdr)
        h.setContentsMargins(sc(18), 0, sc(18), 0)
        h.setSpacing(sc(10))

        ico = QLabel("🔬")
        ico.setStyleSheet(f"font-size:{scf(20)}pt; background:transparent;")
        h.addWidget(ico)

        col = QVBoxLayout()
        col.setSpacing(0)
        t = QLabel("VERIFICACIÓN GEOMÉTRICA")
        t.setStyleSheet(
            f"color:{C.get('text', '#F1F5F9')}; font-weight:800;"
            f" font-size:{scf(13)}pt; letter-spacing:0.6px; background:transparent;")
        archivo = self._meta.get("archivo", "")
        sub = QLabel(
            (f"{html.escape(os.path.basename(archivo))}  ·  " if archivo else "")
            + f"{len(self._polygons)} polígono(s)  ·  "
            + f"tol ±{self._meta.get('tol', gv.DUP_TOLERANCE)} m"
            + (f"  ·  {html.escape(str(self._meta.get('crs', '')))}"
               if self._meta.get('crs') else ""))
        sub.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(8.5)}pt;"
            " background:transparent;")
        col.addWidget(t)
        col.addWidget(sub)
        h.addLayout(col)
        h.addStretch()

        if not _HAS_SHAPELY:
            warn = QLabel("⚠ shapely no instalado · auto-intersección y "
                          "superposición desactivadas")
            warn.setStyleSheet(
                f"color:{COL_WARN}; font-size:{scf(8)}pt; font-weight:700;"
                " background:transparent;")
            h.addWidget(warn)
            h.addSpacing(sc(10))

        self.btn_report = self._mk_btn(
            "📄  Exportar informe", COL_INFO,
            "Genera un informe HTML detallado y explicativo de la verificación.")
        self.btn_report.clicked.connect(self._export_report)
        h.addWidget(self.btn_report)

        self.btn_excel = self._mk_btn(
            "📊  Exportar Excel", "#10B981",
            "Exporta el informe en formato Excel (.xlsx) con hojas 'error' y 'corregido'.")
        self.btn_excel.clicked.connect(self._export_excel_report)
        h.addWidget(self.btn_excel)

        self.btn_regen = self._mk_btn(
            "✅  Corregir y generar", COL_OK,
            "Aplica todas las correcciones automáticas y vuelve a generar los "
            "shapefiles con la geometría saneada.")
        self.btn_regen.clicked.connect(self._on_regen)
        h.addWidget(self.btn_regen)

        root.addWidget(hdr)

    def _build_kpis(self, root):
        bar = QFrame()
        bar.setStyleSheet("background:transparent;")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(sc(16), sc(12), sc(16), sc(4))
        lay.setSpacing(sc(10))

        self.kpi_total = _KpiCard("POLÍGONOS", "0", COL_INFO)
        self.kpi_ok    = _KpiCard("VÁLIDOS", "0", COL_OK)
        self.kpi_warn  = _KpiCard("CORREGIDOS", "0", COL_WARN)
        self.kpi_err   = _KpiCard(_LBL_CON_ERROR, "0", COL_ERR)
        # Tarjetas "VÉRTICES" y "ÁREA TOTAL" ocultas a petición.
        # Se conservan como atributos (no se añaden al layout) para no
        # romper las llamadas a set_value() en _update_kpis().
        self.kpi_vert  = _KpiCard("VÉRTICES", "0", C.get("accent3", "#8B5CF6"))
        self.kpi_area  = _KpiCard("ÁREA TOTAL (m²)", "0", C.get("accent", "#3B82F6"))
        self.kpi_vert.setVisible(False)
        self.kpi_area.setVisible(False)
        for k in (self.kpi_total, self.kpi_ok, self.kpi_warn,
                  self.kpi_err):
            lay.addWidget(k)
        lay.addStretch()
        root.addWidget(bar)

    def _build_left(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, sc(4), 0)
        lay.setSpacing(sc(6))

        lay.addWidget(self._section("Polígonos analizados"))
        self.lista = QListWidget()
        self.lista.setStyleSheet(
            f"QListWidget {{ background:{C.get('input', '#141F2E')};"
            f" color:{C.get('text', '#F1F5F9')};"
            f" border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:8px; font-size:{scf(9)}pt; padding:4px; outline:none; }}"
            f"QListWidget::item {{ padding:7px 8px; border-radius:6px; margin:1px 0; }}"
            f"QListWidget::item:selected {{ background:{C.get('accent', '#3B82F6')};"
            f" color:white; }}"
            f"QListWidget::item:hover:!selected {{ background:{C.get('panel2', '#1E2D40')}; }}")
        self.lista.currentRowChanged.connect(self._on_select)
        self.lista.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        lay.addWidget(self.lista, stretch=1)

        leyenda = QLabel(
            f"<span style='color:{COL_OK}'>●</span> Válido   "
            f"<span style='color:{COL_WARN}'>●</span> Corregido   "
            f"<span style='color:{COL_ERR}'>●</span> Error")
        leyenda.setStyleSheet(
            f"font-size:{scf(8)}pt; background:transparent;")
        lay.addWidget(leyenda)
        return w

    def _build_center(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(sc(6), 0, sc(6), 0)
        lay.setSpacing(sc(6))

        lay.addWidget(self._section("Visualización geométrica"))

        frame = QFrame()
        frame.setStyleSheet(
            f"background:{C.get('input', '#141F2E')};"
            f" border:1px solid {C.get('border', '#2D3F55')}; border-radius:8px;")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(sc(6), sc(6), sc(6), sc(6))

        if _HAS_MPL:
            self.figure = Figure(figsize=(5, 4), dpi=100)
            self.figure.patch.set_facecolor(C.get("input", "#141F2E"))
            self.canvas = _Canvas(self.figure)
            self.canvas.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Expanding)
            fl.addWidget(self.canvas)
        else:
            self.canvas = None
            ph = QLabel("matplotlib no está instalado.\n"
                        "Instale: pip install matplotlib")
            ph.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ph.setStyleSheet(f"color:{COL_MUTED}; font-size:{scf(9)}pt;")
            fl.addWidget(ph)
        lay.addWidget(frame, stretch=1)

        # Opciones de visualización (desplegable)
        # Por defecto NO se cargan todos los vértices/cotas/numeración: solo
        # se marca la zona del error. El usuario puede activar más detalle.
        from PySide6.QtWidgets import QGroupBox, QCheckBox
        self.grp_viz = QGroupBox("▸ Opciones de visualización")
        self.grp_viz.setCheckable(True)
        self.grp_viz.setChecked(False)   # arranca plegado
        self.grp_viz.setStyleSheet(
            f"QGroupBox {{ color:{C.get('accent', '#3B82F6')};"
            f" font-weight:700; font-size:{scf(8.5)}pt;"
            f" border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:6px; margin-top:6px; padding:6px; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left:8px; }}"
            f"QCheckBox {{ color:{C.get('text', '#F1F5F9')}; font-weight:400;"
            f" font-size:{scf(8.5)}pt; }}")
        gv_lay = QHBoxLayout(self.grp_viz)
        gv_lay.setContentsMargins(sc(8), sc(4), sc(8), sc(4))
        self.chk_v_verts = QCheckBox("📍 Vértices")
        self.chk_v_nums  = QCheckBox("🔢 Numeración")
        self.chk_v_cotas = QCheckBox("📏 Cotas")
        for chk in (self.chk_v_verts, self.chk_v_nums, self.chk_v_cotas):
            chk.setChecked(False)
            chk.stateChanged.connect(self._on_viz_changed)
            gv_lay.addWidget(chk)
        gv_lay.addStretch()
        # Al expandir/plegar el grupo, repintar
        self.grp_viz.toggled.connect(lambda *_: self._on_viz_changed())
        lay.addWidget(self.grp_viz)

        self.lbl_estado = QLabel("Seleccione un polígono.")
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setStyleSheet(
            f"color:{C.get('text', '#F1F5F9')}; font-size:{scf(9)}pt;"
            f" font-weight:700; background:{C.get('panel2', '#1E2D40')};"
            f" border:1px solid {C.get('border', '#2D3F55')};"
            " border-radius:8px; padding:8px 12px;")
        lay.addWidget(self.lbl_estado)
        return w

    def _build_right(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(sc(4), 0, 0, 0)
        lay.setSpacing(sc(6))

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(self._tabs_style())

        # Pestaña 1 — detalle de las 5 validaciones
        det = QWidget()
        dv = QVBoxLayout(det)
        dv.setContentsMargins(sc(2), sc(6), sc(2), sc(2))
        dv.setSpacing(sc(6))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:transparent; }")
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(sc(2), sc(2), sc(8), sc(2))
        il.setSpacing(sc(8))
        for chk in CHECKS:
            card = _CheckCard(chk)
            self._cards.append(card)
            il.addWidget(card)
        il.addStretch()
        scroll.setWidget(inner)
        dv.addWidget(scroll)
        self.tabs.addTab(det, "🔎 Diagnóstico")

        # Pestaña 2 — métricas
        met = QWidget()
        mv = QVBoxLayout(met)
        mv.setContentsMargins(sc(2), sc(6), sc(2), sc(2))
        self.tbl_metrics = QTableWidget(0, 6)
        self.tbl_metrics.setHorizontalHeaderLabels(
            ["#", "Nombre", "Área (m²)", "Perím (m)", "Vért.", "Estado"])
        self.tbl_metrics.setStyleSheet(self._table_style())
        self.tbl_metrics.verticalHeader().setVisible(False)
        self.tbl_metrics.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_metrics.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_metrics.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self.tbl_metrics.currentCellChanged.connect(
            lambda r, *a: self.lista.setCurrentRow(r) if r >= 0 else None)
        mv.addWidget(self.tbl_metrics)
        self.tabs.addTab(met, "📐 Métricas")

        # Pestaña 3 — bitácora cruda
        log = QWidget()
        lv = QVBoxLayout(log)
        lv.setContentsMargins(sc(2), sc(6), sc(2), sc(2))
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setStyleSheet(
            f"QTextEdit {{ background:{C.get('log_bg', '#0A1220')};"
            f" color:{C.get('text', '#F1F5F9')};"
            f" border:1px solid {C.get('border', '#2D3F55')}; border-radius:8px;"
            f" font-family:'Consolas','Menlo',monospace; font-size:{scf(8.5)}pt; }}")
        lv.addWidget(self.txt_log)
        self.tabs.addTab(log, "📋 Registro")

        lay.addWidget(self.tabs)
        return w

    def _build_footer(self, root):
        f = QFrame()
        f.setFixedHeight(sc(30))
        f.setStyleSheet(
            f"background:{C.get('hdr_bg', '#0D1520')};"
            f" border-top:1px solid {C.get('border', '#2D3F55')};")
        h = QHBoxLayout(f)
        h.setContentsMargins(sc(16), 0, sc(16), 0)
        self.lbl_footer = QLabel("Listo.")
        self.lbl_footer.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(8)}pt;"
            " background:transparent;")
        h.addWidget(self.lbl_footer)
        h.addStretch()
        marca = QLabel("Suite GIS · módulo de verificación")
        marca.setStyleSheet(
            f"color:{COL_MUTED}; font-size:{scf(8)}pt; background:transparent;")
        h.addWidget(marca)
        root.addWidget(f)

    # Helpers de estilo
    def _mk_btn(self, text: str, color: str, tip: str) -> QPushButton:
        b = QPushButton(text)
        b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b.setToolTip(tip)
        b.setMinimumHeight(sc(32))
        b.setStyleSheet(
            f"QPushButton {{ background:{color}; color:white; border:none;"
            " border-radius:7px; padding:6px 16px; font-weight:700;"
            f" font-size:{scf(9)}pt; }}"
            f"QPushButton:hover {{ background:{self._lighten(color)}; }}"
            f"QPushButton:pressed {{ background:{self._darken(color)}; }}"
            f"QPushButton:disabled {{ background:{C.get('border2', '#374151')};"
            f" color:{COL_MUTED}; }}")
        return b

    @staticmethod
    def _shift(hexcol: str, factor: float) -> str:
        try:
            h = hexcol.lstrip("#")
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            r = max(0, min(255, int(r * factor)))
            g = max(0, min(255, int(g * factor)))
            b = max(0, min(255, int(b * factor)))
            return f"#{r:02X}{g:02X}{b:02X}"
        except Exception:
            return hexcol

    def _lighten(self, c: str) -> str: return self._shift(c, 1.15)
    def _darken(self, c: str) -> str:  return self._shift(c, 0.82)

    def _section(self, text: str) -> QLabel:
        lbl = QLabel(text.upper())
        lbl.setStyleSheet(
            f"color:{C.get('accent', '#3B82F6')}; font-weight:800;"
            f" font-size:{scf(8.5)}pt; letter-spacing:0.5px;"
            " background:transparent; padding:2px 0;")
        return lbl

    def _tabs_style(self) -> str:
        return (
            f"QTabWidget::pane {{ border:1px solid {C.get('border', '#2D3F55')};"
            f" border-radius:8px; background:{C.get('panel', '#1A2535')}; top:-1px; }}"
            f"QTabBar::tab {{ background:{C.get('tab_idle', '#1A2535')};"
            f" color:{C.get('text_dim', '#94A3B8')};"
            f" border:1px solid {C.get('border', '#2D3F55')}; border-bottom:none;"
            " border-top-left-radius:7px; border-top-right-radius:7px;"
            f" padding:6px 12px; margin-right:2px; font-size:{scf(8.5)}pt;"
            f" font-weight:700; }}"
            f"QTabBar::tab:selected {{ background:{C.get('accent', '#3B82F6')};"
            f" color:white; border-color:{C.get('accent', '#3B82F6')}; }}"
            f"QTabBar::tab:hover:!selected {{ background:{C.get('panel2', '#1E2D40')}; }}")

    def _table_style(self) -> str:
        return (
            f"QTableWidget {{ background:{C.get('input', '#141F2E')};"
            f" color:{C.get('text', '#F1F5F9')};"
            f" border:1px solid {C.get('border', '#2D3F55')}; border-radius:8px;"
            f" gridline-color:{C.get('border', '#2D3F55')};"
            f" font-size:{scf(8.5)}pt; }}"
            f"QHeaderView::section {{ background:{C.get('panel2', '#1E2D40')};"
            f" color:{C.get('text_dim', '#94A3B8')}; border:none;"
            f" border-bottom:1px solid {C.get('border', '#2D3F55')};"
            f" padding:5px; font-weight:700; }}"
            f"QTableWidget::item:selected {{ background:{C.get('accent', '#3B82F6')};"
            f" color:white; }}")

    # Lógica de validación
    def _run_validation(self):
        if not self._polygons:
            self._results = []
            self._final_rings = []
            return
        try:
            self._final_rings, self._results = gv.validate_polygons(
                self._polygons,
                apply_corrections=True,
                excel_rows_start=self._meta.get("excel_rows_start"),
            )
        except Exception as e:
            self._results = []
            self._final_rings = list(self._polygons)
            StyledMessageBox.warning(self, "Error de validación",
                                f"No se pudo completar la validación:\n{e}")

    @staticmethod
    def _estado_de(r: Dict[str, Any]) -> str:
        """Devuelve ok | warn | err para un resultado de polígono."""
        if not r.get("valid_final", False):
            return "err"
        corregido = (r.get("duplicates_removed", 0) or r.get("orientation_fixed")
                     or r.get("self_intersection_fixed")
                     or r.get("overlap_with"))
        return "warn" if corregido else "ok"

    # Poblar UI tras validar
    def _agregar_item_lista(self, i, nombre, col):
        """Agrega el polígono a la lista lateral con su color de estado."""
        it = QListWidgetItem(f"●  {i+1}. {nombre}")
        it.setForeground(QColor(col))
        self.lista.addItem(it)

    def _agregar_fila_metricas(self, i, r, nombre, estado, col):
        """Agrega la fila del polígono a la tabla de métricas.
        Internamente se conserva la precisión completa; solo se formatea
        la visualización a 4 decimales para el usuario."""
        row = self.tbl_metrics.rowCount()
        self.tbl_metrics.insertRow(row)
        etiqueta = {"ok": "✔ Válido", "warn": "⚠ Corregido",
                    "err": "✖ Error"}[estado]
        vals = [str(i + 1), nombre,
                f"{float(r.get('area', 0)):.4f}",
                f"{float(r.get('perimeter', 0)):.4f}",
                str(r.get("n_vertices_final", 0)), etiqueta]
        for c, v in enumerate(vals):
            item = QTableWidgetItem(v)
            if c == 5:
                item.setForeground(QColor(col))
            self.tbl_metrics.setItem(row, c, item)

    def _actualizar_footer(self, n_ok, n_warn, n_err):
        """Escribe el resumen de la verificación al pie de la ventana."""
        if n_err:
            self.lbl_footer.setText(
                f"⚠ {n_err} polígono(s) con error · {n_warn} corregido(s) · "
                f"{n_ok} válido(s).")
        elif n_warn:
            self.lbl_footer.setText(
                "✔ Verificación con correcciones automáticas aplicadas · "
                f"{n_warn} corregido(s) · {n_ok} válido(s).")
        else:
            self.lbl_footer.setText(
                f"✔ Verificación correcta · {n_ok} polígono(s) sin observaciones.")

    def _populate(self):
        """Llena la lista, la tabla de métricas, los KPIs y la bitácora."""
        contadores = {"ok": 0, "warn": 0, "err": 0}
        colores = {"ok": COL_OK, "warn": COL_WARN, "err": COL_ERR}
        total_vert = 0
        total_area = 0.0

        self.lista.clear()
        self.tbl_metrics.setRowCount(0)

        for i, r in enumerate(self._results):
            estado = self._estado_de(r)
            contadores[estado] += 1
            col = colores[estado]
            nombre = self._names[i] if i < len(self._names) else f"P{i+1}"
            total_vert += r.get("n_vertices_final", 0)
            total_area += r.get("area", 0.0)
            self._agregar_item_lista(i, nombre, col)
            self._agregar_fila_metricas(i, r, nombre, estado, col)

        self.tbl_metrics.resizeColumnsToContents()
        self.tbl_metrics.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)

        n_ok, n_warn, n_err = (contadores["ok"], contadores["warn"],
                               contadores["err"])
        self.kpi_total.set_value(str(len(self._results)))
        self.kpi_ok.set_value(str(n_ok))
        self.kpi_warn.set_value(str(n_warn))
        self.kpi_err.set_value(str(n_err))
        self.kpi_vert.set_value(f"{total_vert:,}")
        self.kpi_area.set_value(f"{total_area:,.0f}")

        self._render_log()
        self._actualizar_footer(n_ok, n_warn, n_err)
        self.btn_regen.setEnabled(bool(self._results))

    def _render_log(self):
        parts = ["<div style='font-family:Consolas,monospace;"
                 f" font-size:{scf(8.5)}pt;'>"]
        cmap = {"ok": COL_OK, "warn": COL_WARN, "err": COL_ERR,
                "info": COL_INFO}
        for r in self._results:
            for lvl, msg in r.get("messages", []):
                col = cmap.get(lvl, COL_INFO)
                parts.append(
                    f"<div style='color:{col}; margin:1px 0;'>"
                    f"{html.escape(msg)}</div>")
        parts.append(_HTML_CIERRE_DIV)
        self.txt_log.setHtml("".join(parts))

    # Selección de un polígono
    def _on_select(self, row: int):
        if not (0 <= row < len(self._results)):
            return
        self._current = row
        r = self._results[row]
        self._draw_polygon(row)
        self._update_check_cards(r)
        self._update_estado_banner(r)
        if self.tbl_metrics.currentRow() != row:
            self.tbl_metrics.blockSignals(True)
            self.tbl_metrics.selectRow(row)
            self.tbl_metrics.blockSignals(False)

    @staticmethod
    def _detalles_correccion(r: Dict[str, Any]):
        """Lista los ajustes automáticos aplicados sobre un polígono."""
        detalles = []
        if r.get("duplicates_removed"):
            detalles.append(f"{r['duplicates_removed']} duplicado(s) eliminado(s)")
        if r.get("orientation_fixed"):
            detalles.append("orientación corregida")
        if r.get("self_intersection_fixed"):
            detalles.append("auto-intersección reparada")
        if r.get("overlap_with"):
            detalles.append(f"superpone con {r['overlap_with']}")
        return detalles

    @staticmethod
    def _motivos_error(r: Dict[str, Any]):
        """Lista las razones por las que un polígono no es válido."""
        motivos = []
        if r.get("degenerate"):
            motivos.append("polígono degenerado (< 3 vértices o área nula)")
        if r.get("self_intersection") and not r.get("self_intersection_fixed"):
            motivos.append("auto-intersección no corregible")
        return motivos

    def _update_estado_banner(self, r: Dict[str, Any]):
        """Actualiza el mensaje de estado del polígono seleccionado."""
        estado = self._estado_de(r)
        nombre = self._names[r["polygon_index"] - 1]
        col = {"ok": COL_OK, "warn": COL_WARN, "err": COL_ERR}[estado]
        if estado == "ok":
            txt = f"✔ {nombre}: geometría válida, sin observaciones."
        elif estado == "warn":
            txt = (f"⚠ {nombre}: corregido — "
                   + "; ".join(self._detalles_correccion(r)) + ".")
        else:
            motivos = self._motivos_error(r) or ["revise la geometría"]
            txt = f"✖ {nombre}: NO VÁLIDO — " + "; ".join(motivos) + "."
        self.lbl_estado.setText(txt)
        self.lbl_estado.setStyleSheet(
            f"color:{col}; font-size:{scf(9)}pt; font-weight:700;"
            f" background:{C.get('panel2', '#1E2D40')};"
            f" border:1px solid {col}; border-radius:8px; padding:8px 12px;")

    def _card_duplicados(self, r):
        """Actualiza la tarjeta de vértices duplicados."""
        dup = r.get("duplicates_removed", 0)
        if dup:
            self._cards[0].set_result(
                "warn", f"Se eliminaron {dup} vértice(s) duplicado(s) en "
                        f"posiciones {r.get('duplicate_positions', [])}.")
        else:
            self._cards[0].set_result("ok", "No se hallaron vértices duplicados.")

    def _card_orientacion(self, r):
        """Actualiza la tarjeta de orientación del anillo."""
        if r.get("orientation_fixed"):
            self._cards[1].set_result(
                "warn", "El anillo venía en sentido horario; se invirtió a "
                        "antihorario (requisito de Oracle Spatial).")
        elif r.get("degenerate"):
            self._cards[1].set_result("na", "No aplica: polígono degenerado.")
        else:
            self._cards[1].set_result(
                "ok", "El anillo ya estaba en sentido antihorario.")

    def _card_autointerseccion(self, r):
        """Actualiza la tarjeta de auto-intersecciones."""
        if not _HAS_SHAPELY:
            self._cards[2].set_result(
                "na", "No evaluado: shapely no está instalado.")
        elif r.get("self_intersection") and r.get("self_intersection_fixed"):
            self._cards[2].set_result(
                "warn", "Se detectó auto-intersección y se reparó con buffer(0).")
        elif r.get("self_intersection"):
            self._cards[2].set_result(
                "err", "Auto-intersección detectada y NO corregible "
                       "automáticamente (revise el trazo en el visor).")
        elif r.get("degenerate"):
            self._cards[2].set_result("na", "No aplica: polígono degenerado.")
        else:
            self._cards[2].set_result("ok", "La geometría es simple (sin cruces).")

    def _card_superposicion(self, r):
        """Actualiza la tarjeta de superposiciones con otros polígonos."""
        if not _HAS_SHAPELY:
            self._cards[3].set_result(
                "na", "No evaluado: shapely no está instalado.")
        elif r.get("overlap_with"):
            areas = r.get("overlap_areas", {})
            txt = "; ".join(
                f"con P{j} ({areas.get(j, 0):,.2f} m²)"
                for j in r["overlap_with"])
            self._cards[3].set_result("warn", f"Se superpone {txt}.")
        else:
            self._cards[3].set_result(
                "ok", "No se superpone con otros polígonos.")

    def _card_minimo_valido(self, r):
        """Actualiza la tarjeta de requisitos mínimos de un polígono."""
        nv = r.get("n_vertices_final", 0)
        area = r.get("area", 0.0)
        if r.get("degenerate") or nv < 3 or area <= 0:
            self._cards[4].set_result(
                "err", f"Degenerado: {nv} vértice(s) distinto(s), "
                       f"área {area:,.2f} m².")
        else:
            self._cards[4].set_result(
                "ok", f"Válido: {nv} vértices, área {area:,.2f} m².")

    def _update_check_cards(self, r: Dict[str, Any]):
        """Refresca las cinco tarjetas de chequeo del polígono seleccionado."""
        self._card_duplicados(r)
        self._card_orientacion(r)
        self._card_autointerseccion(r)
        self._card_superposicion(r)
        self._card_minimo_valido(r)

    # Dibujo del polígono seleccionado
    def _on_viz_changed(self):
        """Re-dibuja el polígono actual al cambiar las opciones de visualización."""
        row = self.lista.currentRow()
        if row < 0:
            row = 0
        self._draw_polygon(row)

    @staticmethod
    def _ring_xy(pts):
        """Devuelve las listas X e Y del anillo, cerrándolo si hace falta."""
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if pts and (xs[0] != xs[-1] or ys[0] != ys[-1]):
            xs.append(xs[0]); ys.append(ys[0])
        return xs, ys

    def _dibujar_geometria_final(self, ax, final):
        """Pinta el relleno y contorno de la geometría corregida."""
        if len(final) >= 2:
            fx, fy = self._ring_xy(final)
            ax.fill(fx, fy, color=COL_POLY, alpha=0.12, zorder=1)
            ax.plot(fx, fy, color=COL_POLY, linewidth=2.0, zorder=3,
                    label="Geometría final")

    def _dibujar_vertices(self, ax, base, show_verts, show_nums):
        """Dibuja los vértices y su numeración según las opciones activas."""
        if show_verts and base:
            ax.scatter([p[0] for p in base], [p[1] for p in base],
                       s=22, color=COL_POLY, zorder=5,
                       edgecolors="white", linewidths=0.5)
        if show_nums and base:
            for j, (px, py) in enumerate(base):
                ax.annotate(f"V{j+1}", xy=(px, py), xytext=(0, 7),
                            textcoords="offset points", fontsize=7,
                            color=C.get("text", "#F1F5F9"), ha="center",
                            zorder=8, clip_on=True)

    @staticmethod
    def _dibujar_cotas(ax, base):
        """Escribe la longitud de cada lado en el punto medio del segmento."""
        import math as _m
        nbase = len(base)
        for j in range(nbase):
            p1 = base[j]; p2 = base[(j + 1) % nbase]
            mx = (p1[0] + p2[0]) / 2; my = (p1[1] + p2[1]) / 2
            length = _m.hypot(p2[0] - p1[0], p2[1] - p1[1])
            ax.text(mx, my, f"{length:.2f} m", fontsize=6.5,
                    color=COL_POLY, ha="center", va="center", zorder=7,
                    clip_on=True,
                    bbox={"boxstyle": 'round,pad=0.12', "fc": '#0A1220', "ec": COL_POLY, "alpha": 0.8})

    def _dibujar_trazo_problematico(self, ax, raw, r, estado):
        """Resalta en rojo el trazo original cuando hay errores sin corregir.
        Es lo importante de la revisión: marcar dónde está el error."""
        if estado == "err" or (r.get("self_intersection")
                               and not r.get("self_intersection_fixed")):
            rx, ry = self._ring_xy(raw)
            ax.plot(rx, ry, color=COL_PROB, linewidth=2.0,
                    linestyle="--", zorder=4, alpha=0.9,
                    label="Trazo problemático")
            ax.scatter([p[0] for p in raw], [p[1] for p in raw],
                       s=30, facecolors="none", edgecolors=COL_PROB,
                       linewidths=1.4, zorder=6)

    @staticmethod
    def _dibujar_centroide(ax, final, raw):
        """Marca el centroide del polígono con una cruz."""
        try:
            cx, cy = gv.centroid(final if len(final) >= 3 else raw)
            ax.scatter([cx], [cy], marker="+", s=90, color=COL_WARN,
                       linewidths=2, zorder=7, label="Centroide")
        except Exception:
            pass

    def _configurar_ejes(self, ax, nombre):
        """Aplica título, cuadrícula, formato de coordenadas y leyenda."""
        ax.set_title(f"{nombre}", color=C.get("text", "#F1F5F9"),
                     fontsize=10, fontweight="bold")
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(True, color=C.get("border", "#2D3F55"), alpha=0.35,
                linewidth=0.6)
        for spine in ax.spines.values():
            spine.set_color(C.get("border", "#2D3F55"))

        # Coordenadas completas sin notación científica.
        try:
            from matplotlib.ticker import FuncFormatter
            def _fmt_coord(val, pos):
                return f"{val:,.0f}"
            ax.xaxis.set_major_formatter(FuncFormatter(_fmt_coord))
            ax.yaxis.set_major_formatter(FuncFormatter(_fmt_coord))
        except Exception:
            pass

        # Ticks visibles en los cuatro lados, etiquetas arriba y a la derecha.
        tc = C.get("text_dim", "#94A3B8")
        ax.tick_params(which="both",
                       bottom=True,  top=True,
                       left=True,    right=True,
                       labelbottom=False, labeltop=True,
                       labelleft=False,   labelright=True,
                       colors=tc, labelsize=6.5)
        ax.tick_params(axis="x", which="major", labeltop=True,
                       labelbottom=False, labelrotation=45,
                       labelsize=6.5, colors=tc)
        ax.tick_params(axis="y", which="major", labelright=True,
                       labelleft=False, labelsize=6.5, colors=tc)

        leg = ax.legend(loc="lower right", fontsize=7, framealpha=0.85)
        if leg:
            leg.get_frame().set_facecolor(C.get("panel2", "#1E2D40"))
            for t in leg.get_texts():
                t.set_color(C.get("text", "#F1F5F9"))

    def _draw_polygon(self, row: int):
        """Dibuja el polígono seleccionado con sus opciones de visualización."""
        if not _HAS_MPL or self.canvas is None:
            return
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        ax.set_facecolor(C.get("input", "#141F2E"))

        raw = self._polygons[row]
        final = self._final_rings[row] if row < len(self._final_rings) else raw
        r = self._results[row]

        # Opciones de visualización (si el panel aún no existe, todo en False)
        show_verts = getattr(self, "chk_v_verts", None) and self.chk_v_verts.isChecked()
        show_nums  = getattr(self, "chk_v_nums",  None) and self.chk_v_nums.isChecked()
        show_cotas = getattr(self, "chk_v_cotas", None) and self.chk_v_cotas.isChecked()

        self._dibujar_geometria_final(ax, final)
        base = gv._strip_closing_point(final) if final else []
        self._dibujar_vertices(ax, base, show_verts, show_nums)
        if show_cotas and len(base) >= 2:
            self._dibujar_cotas(ax, base)
        self._dibujar_trazo_problematico(ax, raw, r, self._estado_de(r))
        self._dibujar_centroide(ax, final, raw)
        self._configurar_ejes(ax, self._names[row])

        self.figure.tight_layout()
        self.canvas.draw_idle()

    # Acciones
    def _on_regen(self):
        if StyledMessageBox.question(
            self, "Corregir y generar",
            "Se aplicarán todas las correcciones automáticas (duplicados, "
            "orientación y auto-intersecciones reparables) y se regenerarán "
            "los shapefiles.\n\n¿Desea continuar?",
            ok_label="Sí, continuar",
            cancel_label="Cancelar",
        ):
            self.regenerar_solicitado.emit()
            self.lbl_footer.setText("↻ Regeneración solicitada al panel principal.")

    def _export_report(self):
        if not self._results:
            StyledMessageBox.information(self, "Sin datos",
                                    "No hay resultados que exportar.")
            return
        prefijo = "informe_verificacion"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar informe de verificación",
            f"{prefijo}.html", "HTML (*.html);;Texto plano (*.txt)")
        if not path:
            return
        try:
            if path.lower().endswith(".txt"):
                self._write_txt_report(path)
            else:
                self._write_html_report(path)
            self.lbl_footer.setText(f"✔ Informe guardado: {os.path.basename(path)}")
            StyledMessageBox.information(self, "Informe exportado",
                                    f"Informe guardado en:\n{path}")
        except Exception as e:
            StyledMessageBox.warning(self, "Error", f"No se pudo guardar:\n{e}")

    def _export_excel_report(self):
        """Exporta informe en Excel con hojas 'error' y 'corregido'."""
        if not self._results:
            StyledMessageBox.information(self, "Sin datos",
                                    "No hay resultados que exportar.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar informe Excel",
            "informe_verificacion.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        try:
            self._write_excel_report(path)
            self.lbl_footer.setText(
                f"✔ Informe Excel guardado: {os.path.basename(path)}")
            StyledMessageBox.information(self, "Informe Excel exportado",
                                    f"Archivo guardado en:\n{path}\n\n"
                                    "Hoja 'error'     → coordenadas originales y errores\n"
                                    "Hoja 'corregido' → coordenadas finales corregidas")
        except Exception as e:
            StyledMessageBox.warning(self, "Error al exportar Excel",
                                f"No se pudo guardar:\n{e}")

    @staticmethod
    def _estilos_excel():
        """Prepara la paleta y los ayudantes de estilo del informe Excel."""
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        thin = Side(style="thin", color="BBBBBB")
        est = {
            "ERR_HDR": "B91C1C", "ERR_ROW": "FEE2E2",
            "WARN_HDR": "B45309", "WARN_ROW": "FEF3C7",
            "OK_HDR": "065F46", "OK_ROW": "D1FAE5",
            "BLU_HDR": "0369A1", "TITLE_BG": "1E293B",
            "WHITE": "FFFFFF", "ALT": "F8FAFC",
            "brd": Border(left=thin, right=thin, top=thin, bottom=thin),
            "Font": Font,
            "fill": lambda h: PatternFill("solid", fgColor=h),
            "ctr": lambda: Alignment(horizontal="center", vertical="center",
                                     wrap_text=True),
            "lft": lambda: Alignment(horizontal="left", vertical="center",
                                     wrap_text=True),
        }
        return est

    def _excel_titulo(self, ws, est, texto, fondo, subtitulo, fondo_sub):
        """Escribe el título y el subtítulo de una hoja del informe."""
        Font = est["Font"]
        ws.merge_cells("A1:J1")
        t = ws["A1"]
        t.value = texto
        t.font = Font(bold=True, size=13, color=est["WHITE"])
        t.fill = est["fill"](fondo)
        t.alignment = est["ctr"]()
        ws.row_dimensions[1].height = 30

        ws.merge_cells("A2:J2")
        sub = ws["A2"]
        sub.value = subtitulo
        sub.font = Font(italic=True, size=9, color="64748B")
        sub.fill = est["fill"](fondo_sub)
        sub.alignment = est["ctr"]()
        ws.row_dimensions[2].height = 18

    def _excel_cabecera_tabla(self, ws, est, headers, fondo):
        """Escribe la fila de cabeceras de la tabla resumen."""
        Font = est["Font"]
        for ci, h in enumerate(headers, 1):
            c = ws.cell(row=3, column=ci, value=h)
            c.font = Font(bold=True, size=10, color=est["WHITE"])
            c.fill = est["fill"](fondo)
            c.alignment = est["ctr"]()
            c.border = est["brd"]
        ws.row_dimensions[3].height = 22

    @staticmethod
    def _tipo_error_y_detalle(r):
        """Devuelve el tipo de error y el detalle del hallazgo del polígono."""
        errores = []
        if r.get("duplicates_removed"):
            errores.append(
                f"Duplicados ({r['duplicates_removed']} vértice(s))")
        if r.get("orientation_fixed"):
            errores.append("Orientación horaria (CW)")
        if r.get("self_intersection") and not r.get("self_intersection_fixed"):
            errores.append("Auto-intersección")
        if r.get("overlap_with"):
            errores.append(f"Superposición P{r['overlap_with']}")
        if r.get("degenerate"):
            errores.append("Degenerado")
        tipo_err = "; ".join(errores) or "—"
        detalle = "; ".join(m for _, m in r.get("messages", []) if m) \
                  or "Sin observaciones"
        return tipo_err, detalle

    @staticmethod
    def _correcciones_aplicadas(r):
        """Describe las correcciones automáticas aplicadas al polígono."""
        corrs = []
        if r.get("duplicates_removed"):
            corrs.append(
                f"Eliminados {r['duplicates_removed']} duplicado(s)")
        if r.get("orientation_fixed"):
            corrs.append("Orientación CCW corregida")
        if r.get("self_intersection_fixed"):
            corrs.append("Auto-intersección reparada")
        return "; ".join(corrs) or "Sin correcciones necesarias"

    def _escribir_fila_resumen(self, ws, est, rn, vals, rf, sf, centradas):
        """Escribe una fila de la tabla resumen con sus estilos."""
        Font = est["Font"]
        for ci, val in enumerate(vals, 1):
            c = ws.cell(row=rn, column=ci, value=val)
            c.fill = sf if ci == 3 else rf
            c.font = Font(size=9,
                          color=est["WHITE"] if ci == 3 else "1E293B")
            c.alignment = est["ctr"]() if ci in centradas else est["lft"]()
            c.border = est["brd"]
            if ci in (4, 5):
                c.number_format = _FMT_NUM_4DEC
        ws.row_dimensions[rn].height = 20

    def _excel_bloque_encabezado(self, ws, est, fila, texto, fondo):
        """Escribe el encabezado combinado de un bloque de coordenadas."""
        Font = est["Font"]
        blk = ws.cell(row=fila, column=1, value=texto)
        blk.font = Font(bold=True, size=10, color=est["WHITE"])
        blk.fill = est["fill"](fondo)
        ws.merge_cells(start_row=fila, start_column=1,
                       end_row=fila, end_column=5)
        ws.row_dimensions[fila].height = 18

    def _excel_cabecera_coords(self, ws, est, fila, etiquetas, fondo):
        """Escribe la cabecera de columnas de un bloque de coordenadas."""
        Font = est["Font"]
        for ci, lbl in enumerate(etiquetas, start=1):
            c = ws.cell(row=fila, column=ci, value=lbl)
            c.font = Font(bold=True, size=9, color=est["WHITE"])
            c.fill = est["fill"](fondo)
            c.alignment = est["ctr"]()
            c.border = est["brd"]

    def _color_encabezado_estado(self, est, estado):
        """Color de fondo del encabezado según el estado del polígono."""
        if estado == "err":
            return est["ERR_HDR"]
        if estado == "warn":
            return est["WARN_HDR"]
        return est["OK_HDR"]

    @staticmethod
    def _cerrar_anillo(ring):
        """Quita el punto de cierre del anillo si repite al primero."""
        return ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else ring

    def _escribir_fila_coord(self, ws, est, rr, valores, color_fila,
                             color_texto, negrita):
        """Escribe una fila de coordenadas con su color y formato numérico."""
        Font = est["Font"]
        for ci, val in enumerate(valores, start=1):
            c = ws.cell(row=rr, column=ci, value=val)
            c.alignment = est["ctr"]() if ci in (1, 4, 5) else est["lft"]()
            c.border = est["brd"]
            c.font = Font(size=8.5, color=color_texto, bold=negrita)
            c.fill = est["fill"](color_fila)
            if ci in (2, 3):
                c.number_format = _FMT_NUM_4DEC
        ws.row_dimensions[rr].height = 16

    @staticmethod
    def _color_fila_original(est, vi, is_dup):
        """Color de fondo de una fila de coordenadas originales."""
        if is_dup:
            return "FEE2E2"
        return est["WHITE"] if vi % 2 == 0 else est["ALT"]

    @staticmethod
    def _color_fila_corregida(est, vi):
        """Color de fondo de una fila de coordenadas corregidas."""
        if vi == 0:
            return "D1FAE5"
        return est["WHITE"] if vi % 2 == 0 else "F0FDF4"

    def _excel_coords_originales(self, ws, est, coord_r):
        """Vuelca las coordenadas originales, marcando los duplicados."""
        for ri, ring in enumerate(self._polygons):
            r = self._results[ri]
            estado = self._estado_de(r)
            dup_set = set(r.get("duplicate_positions", []) or [])
            self._excel_bloque_encabezado(
                ws, est, coord_r, f"Polígono {ri+1}: {self._names[ri]}",
                self._color_encabezado_estado(est, estado))
            self._excel_cabecera_coords(
                ws, est, coord_r + 1,
                ["Vértice", "X (Este)", "Y (Norte)", "Obs.", _LBL_FILA_EXCEL],
                est["BLU_HDR"])

            base = self._cerrar_anillo(ring)
            excel_row_hint = r.get("excel_row", "—")
            for vi, (x, y) in enumerate(base):
                is_dup = vi in dup_set
                obs = "⚠ Duplicado" if is_dup else ""
                self._escribir_fila_coord(
                    ws, est, coord_r + 2 + vi,
                    [f"V{vi+1}", x, y, obs, str(excel_row_hint)],
                    self._color_fila_original(est, vi, is_dup),
                    est["ERR_HDR"] if is_dup else "1E293B", is_dup)
            coord_r += 2 + len(base) + 2

    def _excel_coords_corregidas(self, ws, est, coord_r):
        """Vuelca las coordenadas finales corregidas de cada polígono."""
        for ri, ring in enumerate(self._final_rings):
            r = self._results[ri]
            estado = self._estado_de(r)
            self._excel_bloque_encabezado(
                ws, est, coord_r, f"Polígono {ri+1}: {self._names[ri]}",
                est["OK_HDR"] if estado != "err" else est["ERR_HDR"])
            self._excel_cabecera_coords(
                ws, est, coord_r + 1,
                ["Vértice", "X (Este)", "Y (Norte)", "Nota", _LBL_FILA_EXCEL],
                est["OK_HDR"])

            base = self._cerrar_anillo(ring)
            excel_row_hint = r.get("excel_row", "—")
            for vi, (x, y) in enumerate(base):
                nota = "⬆ Inicio/Cierre" if vi == 0 else ""
                self._escribir_fila_coord(
                    ws, est, coord_r + 2 + vi,
                    [f"V{vi+1}", x, y, nota, str(excel_row_hint)],
                    self._color_fila_corregida(est, vi),
                    "065F46" if vi == 0 else "1E293B", vi == 0)
            coord_r += 2 + len(base) + 2

    def _excel_hoja_error(self, wb, est):
        """Construye la hoja 'error' del informe."""
        from openpyxl.utils import get_column_letter
        Font = est["Font"]
        ws = wb.active
        ws.title = "error"
        self._excel_titulo(
            ws, est,
            "INFORME DE ERRORES — VERIFICACIÓN GEOMÉTRICA (Suite GIS)",
            est["TITLE_BG"],
            f"Generado: {datetime.now():%d/%m/%Y %H:%M}   ·   "
            f"Archivo: {os.path.basename(self._meta.get('archivo', '—'))}   ·   "
            f"CRS: {self._meta.get('crs', '—')}   ·   "
            f"Tolerancia: ±{self._meta.get('tol', gv.DUP_TOLERANCE)} m",
            "F1F5F9")
        self._excel_cabecera_tabla(
            ws, est,
            ["#", "Nombre", "Estado", "Área orig. (m²)", "Perímetro (m)",
             "Vértices", "Tipo de error", "Detalle del hallazgo",
             _LBL_FILA_EXCEL],
            est["BLU_HDR"])

        for ri, r in enumerate(self._results):
            estado = self._estado_de(r)
            tipo_err, detalle = self._tipo_error_y_detalle(r)
            if estado == "err":
                rf, st_t, sf = (est["fill"](est["ERR_ROW"]), "✖ CON ERROR",
                                est["fill"](est["ERR_HDR"]))
            elif estado == "warn":
                rf, st_t, sf = (est["fill"](est["WARN_ROW"]), "⚠ CORREGIDO",
                                est["fill"](est["WARN_HDR"]))
            else:
                rf, st_t, sf = (est["fill"](est["OK_ROW"]), "✔ VÁLIDO",
                                est["fill"](est["OK_HDR"]))
            vals = [ri+1, self._names[ri], st_t, r.get("area", 0.0),
                    r.get("perimeter", 0.0), r.get("n_vertices_final", 0),
                    tipo_err, detalle, str(r.get("excel_row", "—"))]
            self._escribir_fila_resumen(ws, est, ri + 4, vals, rf, sf,
                                        centradas=(1, 3, 6, 9))

        coord_r = len(self._results) + 7
        hdr_c = ws.cell(row=coord_r - 1, column=1,
                        value="COORDENADAS ORIGINALES POR POLÍGONO")
        hdr_c.font = Font(bold=True, size=11, color=est["ERR_HDR"])
        self._excel_coords_originales(ws, est, coord_r)

        for ci, w in enumerate(
                [5, 24, 14, 16, 14, 8, 28, 50, 10], start=1):
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.freeze_panes = "A4"

    def _excel_hoja_corregido(self, wb, est):
        """Construye la hoja 'corregido' del informe."""
        from openpyxl.utils import get_column_letter
        Font = est["Font"]
        ws = wb.create_sheet("corregido")
        self._excel_titulo(
            ws, est,
            "COORDENADAS CORREGIDAS — VERIFICACIÓN GEOMÉTRICA (Suite GIS)",
            est["OK_HDR"],
            f"Generado: {datetime.now():%d/%m/%Y %H:%M}   ·   "
            f"Polígonos procesados: {len(self._final_rings)}   ·   "
            f"CRS: {self._meta.get('crs', '—')}",
            "F0FDF4")
        self._excel_cabecera_tabla(
            ws, est,
            ["#", "Nombre", "Estado", "Área corr. (m²)", "Perímetro (m)",
             "Vértices", "Correcciones aplicadas", "Validación",
             _LBL_FILA_EXCEL],
            est["OK_HDR"])

        for ri, r in enumerate(self._results):
            estado = self._estado_de(r)
            if estado == "err":
                rf, st_t, sf = (est["fill"](est["ERR_ROW"]), "✖ CON ERROR",
                                est["fill"](est["ERR_HDR"]))
            elif estado == "warn":
                rf, st_t, sf = (est["fill"]("DBEAFE"), "✅ CORREGIDO",
                                est["fill"]("1D4ED8"))
            else:
                rf, st_t, sf = (est["fill"](est["OK_ROW"]), "✔ VÁLIDO",
                                est["fill"](est["OK_HDR"]))
            vals = [ri+1, self._names[ri], st_t, r.get("area", 0.0),
                    r.get("perimeter", 0.0), r.get("n_vertices_final", 0),
                    self._correcciones_aplicadas(r),
                    "OK" if estado != "err" else "Revisar",
                    str(r.get("excel_row", "—"))]
            self._escribir_fila_resumen(ws, est, ri + 4, vals, rf, sf,
                                        centradas=(1, 3, 6, 8, 9))

        coord_r = len(self._results) + 7
        hdr_c = ws.cell(row=coord_r - 1, column=1,
                        value="COORDENADAS FINALES CORREGIDAS POR POLÍGONO")
        hdr_c.font = Font(bold=True, size=11, color=est["OK_HDR"])
        self._excel_coords_corregidas(ws, est, coord_r)

        for ci, w in enumerate(
                [5, 24, 14, 18, 14, 8, 38, 18, 10], start=1):
            ws.column_dimensions[get_column_letter(ci)].width = w
        ws.freeze_panes = "A4"

    def _write_excel_report(self, path: str):
        """
        Genera un Excel con dos hojas:
          'error'     — coordenadas originales con problemas marcados en rojo
          'corregido' — coordenadas finales corregidas en verde
        Internamente NO se redondean los valores; solo el formato de celda
        muestra los decimales para mayor legibilidad.
        """
        try:
            import openpyxl
        except ImportError:
            raise RuntimeError(
                "openpyxl no está instalado.\n"
                "Instale con:  pip install openpyxl")

        wb = openpyxl.Workbook()
        est = self._estilos_excel()
        self._excel_hoja_error(wb, est)
        self._excel_hoja_corregido(wb, est)
        wb.save(path)

    # Generación del informe (HTML detallado y explicativo)
    def _resumen_counts(self):
        n_ok = n_warn = n_err = 0
        for r in self._results:
            e = self._estado_de(r)
            n_ok += e == "ok"
            n_warn += e == "warn"
            n_err += e == "err"
        return n_ok, n_warn, n_err

    def _write_txt_report(self, path: str):
        n_ok, n_warn, n_err = self._resumen_counts()
        lines = []
        lines.append("INFORME DE VERIFICACIÓN GEOMÉTRICA — SUITE GIS")
        lines.append("=" * 64)
        lines.append(f"Fecha           : {datetime.now():%Y-%m-%d %H:%M:%S}")
        if self._meta.get("archivo"):
            lines.append(f"Archivo         : {self._meta['archivo']}")
        lines.append(f"CRS             : {self._meta.get('crs', '—')}")
        lines.append(f"Tolerancia      : ±{self._meta.get('tol', gv.DUP_TOLERANCE)} m")
        lines.append(f"Polígonos       : {len(self._results)}")
        lines.append(f"  Válidos       : {n_ok}")
        lines.append(f"  Corregidos    : {n_warn}")
        lines.append(f"  Con error     : {n_err}")
        lines.append("")
        lines.append("VALIDACIONES APLICADAS")
        lines.append("-" * 64)
        for chk in CHECKS:
            na = chk.get("needs_shapely") and not _HAS_SHAPELY
            lines.append(f"[{chk['id']}] {chk['titulo']}"
                         + ("  (omitida: falta shapely)" if na else ""))
            lines.append(f"    Qué : {chk['que']}")
            lines.append(f"    Cómo: {chk['como']}")
            lines.append(f"    Por : {chk['porque']}")
            lines.append("")
        lines.append("DETALLE POR POLÍGONO")
        lines.append("-" * 64)
        for i, r in enumerate(self._results):
            nombre = self._names[i]
            estado = {"ok": "VÁLIDO", "warn": "CORREGIDO",
                      "err": _LBL_CON_ERROR}[self._estado_de(r)]
            lines.append(f"#{i+1} {nombre}  [{estado}]")
            lines.append(f"    Área      : {r.get('area', 0):,.4f} m²")
            lines.append(f"    Perímetro : {r.get('perimeter', 0):,.4f} m")
            lines.append(f"    Vértices  : {r.get('n_vertices_final', 0)}")
            lines.append(f"    Fila Excel: {r.get('excel_row', '—')}")
            for lvl, msg in r.get("messages", []):
                lines.append(f"      - {msg}")
            lines.append("")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

    def _write_html_report(self, path: str):
        n_ok, n_warn, n_err = self._resumen_counts()
        total_area = sum(r.get("area", 0.0) for r in self._results)
        total_vert = sum(r.get("n_vertices_final", 0) for r in self._results)

        def esc(x): return html.escape(str(x))

        # Cabecera y estilos
        out = ["""<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">
<title>Informe de verificación geométrica</title>
<style>
 * { box-sizing:border-box; }
 body { font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;
        background:#0F1923; color:#E2E8F0; margin:0; padding:32px; }
 .wrap { max-width:1000px; margin:0 auto; }
 h1 { font-size:22px; margin:0 0 4px; color:#fff; }
 h2 { font-size:15px; margin:28px 0 10px; color:#60A5FA;
       border-bottom:1px solid #2D3F55; padding-bottom:6px; }
 .sub { color:#94A3B8; font-size:13px; margin-bottom:20px; }
 .kpis { display:flex; gap:12px; flex-wrap:wrap; margin:18px 0; }
 .kpi { flex:1; min-width:120px; background:#1E2D40; border:1px solid #2D3F55;
         border-radius:10px; padding:14px 16px; }
 .kpi .v { font-size:26px; font-weight:800; }
 .kpi .t { font-size:11px; color:#94A3B8; letter-spacing:.5px; }
 table { width:100%; border-collapse:collapse; font-size:13px; margin:8px 0; }
 th,td { text-align:left; padding:8px 10px; border-bottom:1px solid #243246; }
 th { color:#94A3B8; font-weight:700; background:#16202E; }
 .check { background:#1A2535; border:1px solid #2D3F55; border-radius:10px;
           padding:14px 16px; margin:10px 0; }
 .check h3 { margin:0 0 6px; font-size:14px; }
 .badge { display:inline-block; min-width:22px; text-align:center;
           border-radius:6px; color:#fff; font-weight:800; padding:1px 7px;
           margin-right:8px; }
 .meta { font-size:12px; color:#94A3B8; margin:3px 0; }
 .poly { background:#1A2535; border:1px solid #2D3F55; border-left-width:5px;
          border-radius:10px; padding:14px 16px; margin:10px 0; }
 .poly h3 { margin:0 0 8px; font-size:14px; }
 .msg { font-size:12.5px; margin:2px 0; }
 .ok { color:#10B981; } .warn { color:#F59E0B; }
 .err { color:#EF4444; } .info { color:#60A5FA; }
 .footer { margin-top:34px; color:#64748B; font-size:11px;
            border-top:1px solid #2D3F55; padding-top:12px; }
</style></head><body><div class="wrap">"""]

        out.append("<h1>Informe de verificación geométrica</h1>")
        sub = f"Generado el {datetime.now():%d/%m/%Y %H:%M}"
        if self._meta.get("archivo"):
            sub += f" · Archivo: {esc(os.path.basename(self._meta['archivo']))}"
        if self._meta.get("crs"):
            sub += f" · CRS: {esc(self._meta['crs'])}"
        sub += f" · Tolerancia ±{esc(self._meta.get('tol', gv.DUP_TOLERANCE))} m"
        out.append(f"<div class='sub'>{sub}</div>")

        self._html_kpis(out, n_ok, n_warn, n_err, total_vert, total_area)
        out.append(f"<p style='font-size:14px;'>{self._html_veredicto(n_ok, n_warn, n_err)}</p>")
        self._html_checks(out, esc)
        self._html_tabla_resumen(out, esc)
        self._html_detalle_poligonos(out, esc)

        out.append(
            "<div class='footer'>Informe generado automáticamente por Suite GIS — "
            "módulo de verificación geométrica. Las correcciones automáticas "
            "(duplicados, orientación y auto-intersecciones reparables) se aplican "
            "sobre la geometría exportada; los errores no corregibles requieren "
            "revisión manual del origen de datos.</div>")
        out.append("</div></body></html>")

        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(out))

    def _html_kpis(self, out, n_ok, n_warn, n_err, total_vert, total_area):
        """Agrega la franja de indicadores del informe HTML."""
        out.append("<div class='kpis'>")
        for v, t, c in [
            (len(self._results), "POLÍGONOS", "#60A5FA"),
            (n_ok, "VÁLIDOS", COL_OK), (n_warn, "CORREGIDOS", COL_WARN),
            (n_err, _LBL_CON_ERROR, COL_ERR),
            (f"{total_vert:,}", "VÉRTICES", "#8B5CF6"),
            (f"{total_area:,.0f}", "ÁREA m²", "#3B82F6")]:
            out.append(f"<div class='kpi'><div class='v' style='color:{c}'>{v}</div>"
                       f"<div class='t'>{t}</div></div>")
        out.append(_HTML_CIERRE_DIV)

    @staticmethod
    def _html_veredicto(n_ok, n_warn, n_err):
        """Devuelve la conclusión general de la verificación."""
        if n_err:
            return (f"<span class='err'>Se detectaron {n_err} polígono(s) con "
                    "errores que requieren revisión manual.</span>")
        if n_warn:
            return ("<span class='warn'>Todos los polígonos son utilizables; "
                    f"{n_warn} requirieron correcciones automáticas.</span>")
        return ("<span class='ok'>Todos los polígonos pasaron la "
                "verificación sin observaciones.</span>")

    def _html_checks(self, out, esc):
        """Describe cada validación aplicada: qué revisa, cómo y por qué."""
        out.append("<h2>Qué se revisó y cómo se comprueba</h2>")
        badge_col = {"A": "#3B82F6", "B": "#8B5CF6", "C": "#F59E0B",
                     "D": "#EC4899", "E": "#10B981"}
        for chk in CHECKS:
            na = chk.get("needs_shapely") and not _HAS_SHAPELY
            tag = ("  <span class='warn'>(omitida: shapely no instalado)</span>"
                   if na else "")
            out.append(
                "<div class='check'><h3><span class='badge' "
                f"style='background:{badge_col[chk['id']]}'>{chk['id']}</span>"
                f"{esc(chk['titulo'])}{tag}</h3>"
                f"<div class='meta'><b>Qué revisa:</b> {esc(chk['que'])}</div>"
                f"<div class='meta'><b>Cómo lo comprueba:</b> {esc(chk['como'])}</div>"
                f"<div class='meta'><b>Por qué importa:</b> {esc(chk['porque'])}</div>"
                + _HTML_CIERRE_DIV)

    def _html_tabla_resumen(self, out, esc):
        """Agrega la tabla con las métricas y el estado de cada polígono."""
        out.append("<h2>Resumen por polígono</h2>")
        out.append("<table><tr><th>#</th><th>Nombre</th><th>Estado</th>"
                   "<th>Área (m²)</th><th>Perím. (m)</th><th>Vért.</th>"
                   "<th>Fila Excel</th></tr>")
        for i, r in enumerate(self._results):
            e = self._estado_de(r)
            cls = {"ok": "ok", "warn": "warn", "err": "err"}[e]
            etq = {"ok": "✔ Válido", "warn": "⚠ Corregido", "err": "✖ Error"}[e]
            out.append(
                f"<tr><td>{i+1}</td><td>{esc(self._names[i])}</td>"
                f"<td class='{cls}'>{etq}</td>"
                f"<td>{r.get('area', 0):,.2f}</td>"
                f"<td>{r.get('perimeter', 0):,.2f}</td>"
                f"<td>{r.get('n_vertices_final', 0)}</td>"
                f"<td>{esc(r.get('excel_row', '—'))}</td></tr>")
        out.append("</table>")

    def _html_detalle_poligonos(self, out, esc):
        """Agrega la tarjeta de hallazgos de cada polígono."""
        out.append("<h2>Detalle y hallazgos por polígono</h2>")
        border = {"ok": COL_OK, "warn": COL_WARN, "err": COL_ERR}
        cmap = {"ok": "ok", "warn": "warn", "err": "err", "info": "info"}
        for i, r in enumerate(self._results):
            e = self._estado_de(r)
            out.append(
                f"<div class='poly' style='border-left-color:{border[e]}'>"
                f"<h3>#{i+1} · {esc(self._names[i])}</h3>")
            if not r.get("messages"):
                out.append("<div class='msg ok'>Sin observaciones.</div>")
            for lvl, msg in r.get("messages", []):
                out.append(f"<div class='msg {cmap.get(lvl,'info')}'>• "
                           f"{esc(msg)}</div>")
            out.append(_HTML_CIERRE_DIV)

    # API pública
    def get_results(self) -> List[Dict[str, Any]]:
        return self._results

    def get_final_rings(self) -> List[List[Tuple[float, float]]]:
        return self._final_rings