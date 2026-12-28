# -*- coding: utf-8 -*-
import os
import sys
import subprocess
from PySide6.QtCore import Signal, Qt
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                                QGroupBox, QFrame, QLabel, QLineEdit, QComboBox,
                                QCheckBox, QDoubleSpinBox, QPushButton,
                                QFileDialog, QMessageBox, QProgressBar, QSizePolicy,
                                QSplitter)
from config.colors import C, CRS_MAP, _PREFS, save_pref
from widgets.crs_cascade import CrsCascadeSelector
from core.styles import _set_pointer, _add_tooltip
from core.scaling import sc, scf, is_compact
from core.utils import slugify, ts_full
from widgets.log_widget import LogWidget
from widgets.toggle_switch import ToggleSwitch
from widgets.overlay_log import OverlayLog
from workers.verificar import WorkerVerificar
from workers.shapefiles import WorkerShapefiles
from dialogs.preview_gis_window import VentanaPreviewGIS
from dialogs.verificacion_window import VentanaVerificacion
from reports.report_generator import ReportGenerator
from widgets.gis_tools_panel_poligonos import GisToolsPanelPoligonos as GisToolsPanel

# Aviso mostrado cuando la detección automática de columnas está desactivada.
_MSG_COLUMNAS_FIJAS = "ℹ  Desactivado: se usan las columnas configuradas (E/F/C)."


# Tolerancia de validación por defecto (m). Se usa cuando el usuario no ha
# configurado un valor propio en «Configuración avanzada».
_DEFAULT_VAL_TOL = 0.02

# Decimales en hoja Excel por defecto (presentación/comparación de resultados).
_DEFAULT_DEC_EXCEL = 2


def _saved_excel_decimals(default: int = _DEFAULT_DEC_EXCEL) -> int:
    """Devuelve los «Decimales en hoja Excel» persistidos en QSettings.

    Define con cuántos decimales se muestran y comparan los resultados en el
    archivo Excel durante la validación (redondeo bancario). Si no hay valor
    guardado o es inválido, retorna *default*.
    """
    try:
        from PySide6.QtCore import QSettings
        s = QSettings("SuiteGIS", "PoligonosGIS")
        v = s.value("validacion/decimales_excel", None)
        if v is not None:
            iv = int(v)
            return iv if 0 <= iv <= 8 else int(default)
    except (TypeError, ValueError):
        pass
    except Exception:
        pass
    return int(default)


def _saved_val_tolerance(default: float = _DEFAULT_VAL_TOL) -> float:
    """Devuelve la tolerancia de validación persistida en QSettings.

    Se mantiene aislado en una función para no acoplar el panel a QSettings en
    múltiples puntos. Si no hay valor guardado o es inválido, retorna *default*.
    """
    try:
        from PySide6.QtCore import QSettings
        s = QSettings("SuiteGIS", "PoligonosGIS")
        v = s.value("validacion/tolerancia", None)
        if v is not None:
            return float(v)
    except (TypeError, ValueError):
        pass
    except Exception:
        pass
    return float(default)


class PanelPoligonos(QWidget):
    status_msg = Signal(str)
    shapefile_generated = Signal(list)   # lista de polígonos generados (anillos)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tol               = 0.02
        self._dec               = 2
        # Decimales en hoja Excel (presentación/comparación con redondeo
        # bancario). Se carga del valor persistido en QSettings.
        self._dec_excel         = _saved_excel_decimals()
        self._ver_ok            = False
        self._worker            = None
        # Última carpeta usada para abrir Excel (persistente entre sesiones).
        _saved_excel_dir = _PREFS.get("last_excel_dir", "")
        if _saved_excel_dir and os.path.isdir(_saved_excel_dir):
            self._last_dir = _saved_excel_dir
        else:
            self._last_dir = os.path.expanduser("~")
        _saved_folder = _PREFS.get("output_folder", "")
        self._user_folder_locked = bool(_saved_folder and os.path.isdir(_saved_folder))
        self._report_data: dict = {}
        self._validation_results: list = []
        self._last_polygons_data: list = []
        self._coord_warnings: list = []
        self._ventana_preview   = None
        self._ventana_verif     = None
        self._compact = is_compact()
        # Estado del modo «Usar solo coordenadas» (B=Este, C=Norte, sin Ref.).
        self._solo_coord = False
        self._build()

    def _build(self):
        # Layout raíz: un splitter horizontal [contenido | panel GIS]
        outer = QVBoxLayout(self)
        outer.setSpacing(0)
        outer.setContentsMargins(0, 0, 0, 0)

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(sc(4))
        outer.addWidget(self._splitter)

        # Contenedor izquierdo (todo el flujo original)
        left = QWidget()
        root = QVBoxLayout(left)
        # En modo compacto: menos espaciado y márgenes
        spacing = sc(6) if self._compact else sc(10)
        m_v     = sc(8) if self._compact else sc(12)
        m_h     = sc(10) if self._compact else sc(14)
        root.setSpacing(spacing)
        root.setContentsMargins(m_h, m_v, m_h, m_v)

        # Encabezado de panel (compacto si laptop)
        self._build_header(root)

        # Parámetros de entrada
        self._build_input_group(root)

        # Barra de botones
        self._build_button_bar(root)

        # Barra de progreso
        self.pbar = QProgressBar()
        self.pbar.setValue(0)
        self.pbar.setFormat("%p%  —  Procesando…")
        root.addWidget(self.pbar)

        # Espacio flexible (donde el log NO ocupa lugar)
        root.addStretch(1)

        # Botón para mostrar el registro (overlay)
        self._build_log_toggle_bar(root)

        # Crear el LogWidget y el overlay (oculto por defecto)
        self.log = LogWidget()
        self.overlay_log = OverlayLog(self, self.log)
        self.overlay_log.visibility_changed.connect(self._on_overlay_changed)

        # Registrar el proveedor de exportación TXT de coordenadas.
        # Cuando el usuario pulse el botón TXT del log, se exportará la
        # hoja "Coord" del Excel verificado (en lugar del log). Funciona
        # de forma idéntica para «Polígonos desde Excel» y «Lotización»
        # gracias a que esta clase es la base de PanelLotizacion.
        self.log.txt_export_provider = self._provide_txt_export_info

        # PreviewPanel a demanda
        self._preview_panel = None
        self._ventana_preview = None

        self._splitter.addWidget(left)

        # Panel lateral de Herramientas GIS (embebido)
        self.gis_tools = GisToolsPanel()
        self.gis_tools.set_host_panel(self)
        self.gis_tools.highlight_row.connect(self.highlight_excel_row)
        self.gis_tools.log_message.connect(self._on_gis_log)
        self._splitter.addWidget(self.gis_tools)

        # El panel arranca OCULTO y deshabilitado. Sólo se mostrará cuando
        # El usuario ejecute la verificación del Excel (_verificar).
        self.gis_tools.set_panel_enabled(False)
        self.gis_tools.setVisible(False)

        self._splitter.setStretchFactor(0, 1)
        self._splitter.setStretchFactor(1, 0)
        self._splitter.setSizes([sc(820), sc(340)])

    # HEADER (compacto vs normal)
    def _build_header(self, root):
        hdr = QFrame()
        hdr.setObjectName("main_header")
        hdr_lay = QHBoxLayout(hdr)

        if self._compact:
            # MODO COMPACTO: header ultra-pequeño
            hdr_lay.setContentsMargins(sc(12), sc(4), sc(12), sc(4))
            icon_lbl = QLabel("🗺")
            icon_lbl.setStyleSheet(f"font-size: {scf(14)}pt;")
            t1 = QLabel("GENERADOR DE POLÍGONOS MÚLTIPLES")
            self._title_label = t1
            t1.setStyleSheet(
                f"color:{C['accent']}; font-weight:800; font-size:{scf(11)}pt;"
                " letter-spacing:0.3px;"
            )
            hdr_lay.addWidget(icon_lbl)
            hdr_lay.addSpacing(sc(6))
            hdr_lay.addWidget(t1)
            hdr_lay.addStretch()
            self.btn_abrir = QPushButton("📂  Ver carpeta")
            self.btn_abrir.setObjectName("btn_dark")
            self.btn_abrir.setMinimumHeight(sc(28))
            self.btn_abrir.setFixedWidth(sc(155))
            self.btn_abrir.clicked.connect(self._abrir_carpeta)
            _set_pointer(self.btn_abrir)
            _add_tooltip(self.btn_abrir, "Abrir la carpeta de salida en el explorador de archivos")
            hdr_lay.addWidget(self.btn_abrir)
        else:
            # MODO NORMAL: header con título + subtítulo
            hdr_lay.setContentsMargins(sc(16), sc(10), sc(16), sc(10))
            icon_lbl = QLabel("🗺")
            icon_lbl.setStyleSheet(f"font-size: {scf(22)}pt;")
            txt_lbl = QVBoxLayout()
            t1 = QLabel("GENERADOR DE POLÍGONOS MÚLTIPLES")
            t1.setObjectName("title_label")
            self._title_label = t1
            t2 = QLabel("Lee coordenadas UTM desde Excel · Verifica perímetros · Genera Shapefiles")
            t2.setStyleSheet(f"color: {C['text_dim']}; font-size: {scf(8.5)}pt;")
            txt_lbl.addWidget(t1)
            txt_lbl.addWidget(t2)
            hdr_lay.addWidget(icon_lbl)
            hdr_lay.addSpacing(sc(8))
            hdr_lay.addLayout(txt_lbl)
            hdr_lay.addStretch()
            self.btn_abrir = QPushButton("📂  Ver carpeta")
            self.btn_abrir.setObjectName("btn_dark")
            self.btn_abrir.setMinimumHeight(sc(34))
            self.btn_abrir.setFixedWidth(sc(155))
            self.btn_abrir.clicked.connect(self._abrir_carpeta)
            _set_pointer(self.btn_abrir)
            _add_tooltip(self.btn_abrir, "Abrir la carpeta de salida en el explorador de archivos")
            hdr_lay.addWidget(self.btn_abrir)

        root.addWidget(hdr)

    # SWITCH «USAR SOLO COORDENADAS»
    def _build_solo_coord_switch(self):
        """Construye la fila con el switch/checkbox «Usar solo coordenadas».

        Cuando se activa:
            • Se ocultan los campos «Col. Este», «Col. Norte» y «Col. Ref.».
            • Se usan obligatoriamente las columnas B (Este) y C (Norte).
        Cuando se desactiva:
            • La interfaz vuelve a su estado original (E/F/C visibles).
        """
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(sc(10))

        # Switch deslizante moderno (verde en ON)
        self.chk_solo_coord = ToggleSwitch(
            width=sc(52), height=sc(28),
            color_on=C.get("success", "#22C55E"),
            color_off=C.get("border2", "#CBD5E1"),
            color_knob="#FFFFFF",
            color_border_off=C.get("text_muted", "#94A3B8"),
        )
        self.chk_solo_coord.setObjectName("solo_coord_switch")
        self.chk_solo_coord.setChecked(False)
        _add_tooltip(
            self.chk_solo_coord,
            "Usar solo coordenadas\n\n"
            "Active esta opción si su Excel contiene ÚNICAMENTE coordenadas:\n"
            "  • Columna B → Coordenada Este\n"
            "  • Columna C → Coordenada Norte\n\n"
            "Se ocultará la columna de referencia (C) y el polígono se generará\n"
            "igual que en el modo normal, con su misma tabla de atributos."
        )
        self.chk_solo_coord.toggled.connect(self._on_solo_coord_toggled)

        # Etiqueta de título (clicable) junto al switch.
        self._lbl_solo_coord_title = QLabel("Usar solo coordenadas")
        self._lbl_solo_coord_title.setStyleSheet(
            f"color: {C['text']}; font-weight: 700; font-size: {scf(9.5)}pt;"
        )
        _set_pointer(self._lbl_solo_coord_title)
        # Permitir alternar el switch pulsando también sobre el texto.
        self._lbl_solo_coord_title.mousePressEvent = (
            lambda _e: self.chk_solo_coord.setChecked(
                not self.chk_solo_coord.isChecked())
        )

        # Etiqueta informativa que cambia según el estado.
        self._lbl_solo_coord_hint = QLabel(
            _MSG_COLUMNAS_FIJAS
        )
        self._lbl_solo_coord_hint.setStyleSheet(
            f"color: {C['text_muted']}; font-size: {scf(8)}pt; font-style: italic;"
        )

        row.addWidget(self.chk_solo_coord)
        row.addWidget(self._lbl_solo_coord_title)
        row.addSpacing(sc(6))
        row.addWidget(self._lbl_solo_coord_hint)
        row.addStretch()
        return row

    def _on_solo_coord_toggled(self, checked: bool):
        """Activa/desactiva el modo «Usar solo coordenadas» y refresca la UI."""
        self._solo_coord = bool(checked)

        # Mostrar / ocultar el contenedor «Col. Ref.».
        if hasattr(self, "_mg_colref") and self._mg_colref is not None:
            self._mg_colref.setVisible(not checked)

        if checked:
            # Forzar columnas B (Este) y C (Norte) y deshabilitar su edición
            # para evitar inconsistencias. Se guardan los valores previos para
            # poder restaurarlos al desactivar.
            self._prev_cols = (
                self.col_este_le.text(),
                self.col_norte_le.text(),
                self.colref_le.text(),
            )
            self.col_este_le.setText("B")
            self.col_norte_le.setText("C")
            self.col_este_le.setEnabled(False)
            self.col_norte_le.setEnabled(False)
            self._lbl_solo_coord_hint.setText(
                "ℹ  Activado: columna B = Este · columna C = Norte."
            )
            # Actualizar el texto informativo bajo «Generar shapefile de lados»:
            # en este modo NO se usan distancias de referencia.
            if hasattr(self, "_lbl_lados_hint"):
                self._lbl_lados_hint.setText(self._hint_text_solo)
        else:
            # Restaurar valores previos (o los defaults E/F/C).
            prev = getattr(self, "_prev_cols", ("E", "F", "C"))
            self.col_este_le.setText(prev[0] or "E")
            self.col_norte_le.setText(prev[1] or "F")
            self.colref_le.setText(prev[2] or "C")
            self.col_este_le.setEnabled(True)
            self.col_norte_le.setEnabled(True)
            self._lbl_solo_coord_hint.setText(
                _MSG_COLUMNAS_FIJAS
            )
            # Restaurar el texto informativo del modo normal.
            if hasattr(self, "_lbl_lados_hint"):
                self._lbl_lados_hint.setText(self._hint_text_default)

        # Una nueva configuración invalida la verificación previa.
        self._ver_ok = False
        if hasattr(self, "btn_generar"):
            self.btn_generar.setEnabled(False)
        if hasattr(self, "chk_lados"):
            self.chk_lados.setEnabled(False)
        if hasattr(self, "pbar"):
            self.pbar.setValue(0)

        # Forzar refresco inmediato de la interfaz.
        try:
            self.updateGeometry()
            self.update()
        except Exception:
            pass

    # PARÁMETROS DE ENTRADA
    def _build_input_group(self, root):
        grp_inp = QGroupBox("📂  Parámetros de entrada")
        # Layout vertical del grupo: primero el switch «Usar solo coordenadas»,
        # luego la grilla de parámetros.
        grp_v = QVBoxLayout(grp_inp)
        grp_v.setSpacing(sc(6) if self._compact else sc(8))
        m_top = sc(10) if self._compact else sc(16)
        grp_v.setContentsMargins(sc(12), m_top, sc(12), sc(10))

        # Switch moderno: «Usar solo coordenadas»
        grp_v.addLayout(self._build_solo_coord_switch())

        grid = QGridLayout()
        grid.setSpacing(sc(7) if self._compact else sc(9))
        grid.setContentsMargins(0, sc(2), 0, 0)
        grp_v.addLayout(grid)

        def lbl_(t):
            l = QLabel(t)
            l.setStyleSheet(f"color: {C['text_dim']}; font-size: {scf(9)}pt; font-weight: 600;")
            return l

        # Excel
        self.excel_le = QLineEdit()
        self.excel_le.setPlaceholderText("Ruta al archivo .xlsx con coordenadas UTM…")
        self.excel_le.setMinimumHeight(sc(23))
        self.excel_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_excel = QPushButton("📂  Examinar")
        btn_excel.setObjectName("btn_accent2")
        btn_excel.setFixedWidth(sc(140))
        btn_excel.clicked.connect(self._browse_excel)
        _set_pointer(btn_excel)
        _add_tooltip(btn_excel,
            "Abrir archivo Excel (.xlsx) con coordenadas UTM\n"
            "Por defecto se leen las columnas E (Este), F (Norte) y C (referencia).\n"
            "Puede modificar las columnas debajo si su Excel usa otras.")
        grid.addWidget(lbl_("Archivo Excel:"), 0, 0)
        grid.addWidget(self.excel_le, 0, 1)
        grid.addWidget(btn_excel, 0, 2)

        # CRS
        # Selector de CRS en cascada (datum -> hemisferio -> zona).
        self.crs_cb = CrsCascadeSelector()
        _set_pointer(self.crs_cb)
        _add_tooltip(self.crs_cb, "Sistema de referencia de coordenadas (CRS)\n"
                                   "Seleccione el sistema UTM correspondiente a su zona de trabajo")
        grid.addWidget(lbl_("Sistema de coordenadas:"), 1, 0)
        grid.addWidget(self.crs_cb, 1, 1, 1, 2)

        # Carpeta salida
        self.folder_le = QLineEdit()
        self.folder_le.setPlaceholderText("Carpeta donde se guardarán los shapefiles…")
        self.folder_le.setMinimumHeight(sc(23))
        self.folder_le.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        btn_folder = QPushButton("📁  Carpeta")
        btn_folder.setObjectName("btn_accent2")
        btn_folder.setFixedWidth(sc(140))
        btn_folder.clicked.connect(self._browse_folder)
        _set_pointer(btn_folder)
        _add_tooltip(btn_folder, "Seleccionar carpeta donde se guardarán los shapefiles (.shp)")
        grid.addWidget(lbl_("Carpeta de salida:"), 2, 0)
        grid.addWidget(self.folder_le, 2, 1)
        grid.addWidget(btn_folder, 2, 2)

        _saved_folder = _PREFS.get("output_folder", "")
        if _saved_folder and os.path.isdir(_saved_folder):
            self.folder_le.setText(_saved_folder)
            self._last_dir = _saved_folder

        # Nombre base
        # Se exponen estas referencias para que subclases (p.ej. PanelLotizacion)
        # puedan retirar la fila 3 y reemplazarla por sus propios campos.
        self._params_grid       = grid
        self._lbl_nombre_base   = lbl_("Nombre base (.shp):")
        self.name_le = QLineEdit("PLANO01")
        self.name_le.setPlaceholderText("Nombre base del shapefile (sin extensión)")
        grid.addWidget(self._lbl_nombre_base, 3, 0)
        grid.addWidget(self.name_le, 3, 1, 1, 2)

        # NUEVO: Columnas configurables
        # Por defecto: Este=E, Norte=F, Referencia=C (estándar usado en Perú)
        self.col_este_le = QLineEdit("E")
        self.col_este_le.setFixedWidth(sc(45))
        self.col_este_le.setMaxLength(2)
        self.col_este_le.setToolTip(
            "Columna del Excel con las coordenadas ESTE (X) en metros UTM.\n"
            "Por defecto: E (estándar usado en Perú)."
        )

        self.col_norte_le = QLineEdit("F")
        self.col_norte_le.setFixedWidth(sc(45))
        self.col_norte_le.setMaxLength(2)
        self.col_norte_le.setToolTip(
            "Columna del Excel con las coordenadas NORTE (Y) en metros UTM.\n"
            "Por defecto: F (estándar usado en Perú)."
        )

        self.colref_le = QLineEdit("C")
        self.colref_le.setFixedWidth(sc(45))
        self.colref_le.setMaxLength(2)
        self.colref_le.setToolTip(
            "Columna del Excel con las DISTANCIAS de referencia (longitud de lados).\n"
            "Por defecto: C. Esta columna se usa para validar el perímetro calculado."
        )

        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setRange(0.001, 10.0)
        self.tol_spin.setDecimals(3)
        self.tol_spin.setSingleStep(0.01)
        self.tol_spin.setValue(_saved_val_tolerance())
        self.tol_spin.setSuffix(" m")
        self.tol_spin.setFixedWidth(sc(115))
        self.tol_spin.setToolTip("Tolerancia máxima de diferencia de perímetro en metros")

        self.dec_le = QLineEdit("2")
        self.dec_le.setFixedWidth(sc(45))
        self.dec_le.setMaxLength(1)
        self.dec_le.setToolTip("Decimales en atributos del shapefile")

        h1 = QHBoxLayout()
        h1.setSpacing(sc(8))

        def mini_group(label_txt, widget):
            w = QWidget()
            l = QHBoxLayout(w)
            l.setContentsMargins(0, 0, 0, 0)
            l.setSpacing(sc(4))
            lbl = QLabel(label_txt)
            lbl.setStyleSheet(f"color:{C['text_dim']}; font-size:{scf(8.5)}pt; font-weight:600;")
            l.addWidget(lbl)
            l.addWidget(widget)
            return w

        h1.addWidget(mini_group("Col. Este:",  self.col_este_le))
        h1.addWidget(mini_group("Col. Norte:", self.col_norte_le))
        # Se guarda el contenedor de «Col. Ref.» para poder ocultarlo cuando se
        # active el modo «Usar solo coordenadas».
        self._mg_colref = mini_group("Col. Ref.:",  self.colref_le)
        h1.addWidget(self._mg_colref)
        h1.addSpacing(sc(8))
        # Campo "Tolerancia" OCULTO del panel principal.
        # Se conserva self.tol_spin operativo (creado arriba) para que siga
        # alimentando la validación; se edita desde el menú
        # Herramientas -> Configuración avanzada.
        self.tol_spin.hide()
        # h1.addWidget(mini_group("Tolerancia:", self.tol_spin))
        # Campo "Decimales" OCULTO del panel principal.
        # Se conserva self.dec_le operativo (líneas 280-283) para que siga
        # alimentando la generación de shapefiles y se controle desde el menú Var.
        self.dec_le.hide()
        # h1.addWidget(mini_group("Decimales:",  self.dec_le))
        h1.addStretch()
        grid.addLayout(h1, 4, 0, 1, 3)

        # Checkbox
        self.chk_lados = QCheckBox("  Generar shapefile de lados con etiquetas (A1, A2, B1, B2…)")
        self.chk_lados.setEnabled(False)
        _set_pointer(self.chk_lados)
        _add_tooltip(self.chk_lados,
            "Genera además un shapefile de líneas con las etiquetas de cada\n"
            "lado (A1, A2, B1…) y sus longitudes en metros.")
        grid.addWidget(self.chk_lados, 5, 0, 1, 3)

        # Hint adaptado al modo compacto
        # Se guardan los textos por defecto (modo normal) y del modo
        # «Usar solo coordenadas» para poder alternarlos dinámicamente.
        if self._compact:
            self._hint_text_default = (
                "ℹ  Defaults: E=Este · F=Norte · C=Distancia ref. — modificables arriba")
        else:
            self._hint_text_default = (
                "ℹ  Por defecto: columna E=Este (X), F=Norte (Y), C=distancia referencia · "
                "Separe polígonos con filas vacías")
        self._hint_text_solo = (
            "ℹ  Modo «Usar solo coordenadas»: columna B=Este (X), C=Norte (Y) · "
            "Sin distancias de referencia · Separe polígonos con filas vacías")
        hint = QLabel(self._hint_text_default)
        hint.setObjectName("hint_label")
        hint.setWordWrap(True)
        self._lbl_lados_hint = hint   # referencia para actualización dinámica
        grid.addWidget(hint, 6, 0, 1, 3)

        root.addWidget(grp_inp)

    # BOTONES DE ACCIÓN
    def _build_button_bar(self, root):
        hbtn = QHBoxLayout()
        hbtn.setSpacing(sc(8))
        btn_h = sc(34) if self._compact else sc(38)

        self.btn_verificar = QPushButton("🔍  VERIFICAR EXCEL")
        self.btn_verificar.setObjectName("btn_warn")
        self.btn_verificar.setMinimumHeight(btn_h)
        self.btn_verificar.clicked.connect(self._verificar)
        _set_pointer(self.btn_verificar)
        _add_tooltip(self.btn_verificar,
            "Verificar Excel\n\n"
            "Lee las coordenadas de las columnas configuradas y\n"
            "compara el perímetro calculado contra la columna de\n"
            "distancias de referencia. Crea hojas 'Resumen' y 'Coord'.")

        self.btn_generar = QPushButton("▶  GENERAR SHAPEFILES")
        self.btn_generar.setEnabled(False)
        self.btn_generar.setMinimumHeight(btn_h)
        self.btn_generar.clicked.connect(self._generar)
        _set_pointer(self.btn_generar)
        _add_tooltip(self.btn_generar,
            "Exporta los polígonos verificados como .shp\n"
            "(requiere verificación exitosa previa).")

        btn_limpiar = QPushButton("🗑  LIMPIAR")
        btn_limpiar.setObjectName("btn_danger")
        btn_limpiar.setMinimumHeight(btn_h)
        btn_limpiar.clicked.connect(self._limpiar)
        _set_pointer(btn_limpiar)
        _add_tooltip(btn_limpiar, "Limpiar todos los campos y reiniciar la sesión")


        self.btn_preview = QPushButton("🗺  Vista Previa & Análisis GIS")
        self.btn_preview.setObjectName("btn_accent2")
        self.btn_preview.setMinimumHeight(btn_h)
        self.btn_preview.setEnabled(False)
        self.btn_preview.setVisible(False)
        self.btn_preview.clicked.connect(self._abrir_ventana_preview)
        _set_pointer(self.btn_preview)
        _add_tooltip(self.btn_preview,
            "Abrir ventana avanzada de previsualización GIS\n"
            "Disponible solo tras validación exitosa del Excel")

        hbtn.addWidget(self.btn_verificar)
        hbtn.addWidget(self.btn_generar)
        hbtn.addWidget(self.btn_preview)
        hbtn.addStretch()
        hbtn.addWidget(btn_limpiar)
        root.addLayout(hbtn)

    # BARRA INFERIOR PARA MOSTRAR / OCULTAR EL LOG OVERLAY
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
            "Aparece flotante en la parte inferior de la ventana.")

        lay.addWidget(ico)
        lay.addWidget(lbl)
        lay.addWidget(self.lbl_log_count)
        lay.addStretch()
        lay.addWidget(self.btn_toggle_log)
        root.addWidget(bar)

    # TOGGLE & EVENTOS DEL OVERLAY
    def _toggle_log(self):
        self.overlay_log.toggle()

    def _on_overlay_changed(self, visible: bool):
        if visible:
            self.btn_toggle_log.setText("▼  Ocultar registro")
            self.lbl_log_count.setText("(visible)")
            # NOTA: el registro es un overlay flotante inferior; NO debe ocultar
            # el panel lateral de Herramientas GIS (eso lo hacía desaparecer al
            # verificar/generar). Se conserva visible en todo momento.
        else:
            self.btn_toggle_log.setText("▲  Mostrar registro")
            self.lbl_log_count.setText("(oculto)")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Mantener el overlay alineado abajo cuando se redimensiona la ventana
        if hasattr(self, "overlay_log"):
            self.overlay_log.reposition()

    # Slots
    def _browse_excel(self):
        p, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar archivo Excel", self._last_dir,
            "Archivos Excel (*.xlsx *.xls)")
        if p:
            self.excel_le.setText(p)
            # Recordar la carpeta del Excel para la próxima vez (persistente).
            self._last_dir = os.path.dirname(p)
            save_pref("last_excel_dir", self._last_dir)
            self._ver_ok = False
            self.btn_generar.setEnabled(False)
            self.chk_lados.setEnabled(False)
            self.log.arrow("Sistema listo. Selecciona un archivo Excel para comenzar.")
            self.log.arrow(f"Archivo seleccionado: {os.path.basename(p)}")
            self.log.arrow("Ejecute 'Verificar Excel' antes de generar shapefiles.")
            self.pbar.setValue(0)

    def _browse_folder(self):
        start_dir = self.folder_le.text().strip() or self._last_dir
        p = QFileDialog.getExistingDirectory(self, "Carpeta de salida", start_dir)
        if p:
            self.folder_le.setText(p)
            save_pref("output_folder", p)

    def _limpiar(self):
        self.excel_le.clear()
        self.name_le.setText("PLANO01")
        # Desactivar el modo «Usar solo coordenadas» y restaurar columnas.
        if hasattr(self, "chk_solo_coord"):
            # Bloquea señales para evitar dobles refrescos; luego forzamos UI.
            self.chk_solo_coord.blockSignals(True)
            self.chk_solo_coord.setChecked(False)
            self.chk_solo_coord.blockSignals(False)
            self._solo_coord = False
            if hasattr(self, "_mg_colref") and self._mg_colref is not None:
                self._mg_colref.setVisible(True)
            self.col_este_le.setEnabled(True)
            self.col_norte_le.setEnabled(True)
            if hasattr(self, "_lbl_solo_coord_hint"):
                self._lbl_solo_coord_hint.setText(
                    _MSG_COLUMNAS_FIJAS
                )
            if hasattr(self, "_lbl_lados_hint"):
                self._lbl_lados_hint.setText(self._hint_text_default)
        # Restaurar defaults de columnas: E/F/C (estándar Perú)
        self.col_este_le.setText("E")
        self.col_norte_le.setText("F")
        self.colref_le.setText("C")
        # Restaurar la tolerancia de validación al valor configurado/persistido
        # (no a un 0.02 fijo), para respetar la configuración del usuario.
        self.tol_spin.setValue(_saved_val_tolerance())
        self.dec_le.setText("2")
        # «Decimales en hoja Excel» se CONSERVA: es una preferencia del usuario
        # configurada en «Configuración avanzada», no un dato de la sesión.
        self._dec_excel = _saved_excel_decimals()
        self.chk_lados.setChecked(False)
        self.chk_lados.setEnabled(False)
        self._ver_ok = False
        self.btn_generar.setEnabled(False)
        self.btn_preview.setEnabled(False)
        self.btn_preview.setVisible(False)
        if self._ventana_preview and self._ventana_preview.isVisible():
            self._ventana_preview.close()
        self._ventana_preview = None
        try:
            if self._ventana_verif is not None:
                self._ventana_verif.close()
        except Exception:
            pass
        self._ventana_verif = None
        self._report_data = {}
        self._last_polygons_data = []
        # Restablecer también el apartado "Resultado de validación" del
        # panel de Herramientas GIS para una limpieza consistente.
        if hasattr(self, "gis_tools"):
            try:
                self.gis_tools.reset_validation()
            except Exception:
                pass
            # Volver a ocultar el panel: sólo reaparecerá al verificar.
            self.gis_tools.setVisible(False)
        self.pbar.setValue(0)
        self.log.clear_log()
        self.status_msg.emit("Campos reiniciados — nueva sesión")

    def _abrir_carpeta(self):
        p = self.folder_le.text().strip()
        if p and os.path.isdir(p):
            if sys.platform == "win32":
                os.startfile(p)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", p])
            else:
                subprocess.Popen(["xdg-open", p])

    # VALIDACIONES DE LAS COLUMNAS
    @staticmethod
    def _valid_col_letter(s: str) -> bool:
        s = (s or "").strip().upper()
        return s.isalpha() and 1 <= len(s) <= 2

    def _validar_columnas(self) -> bool:
        """Verifica que las columnas configuradas sean letras válidas y
        distintas entre sí.

        En modo «Usar solo coordenadas» únicamente se validan Este (B) y
        Norte (C); la columna de referencia se ignora porque el Excel no la
        contiene.
        """
        e = self.col_este_le.text().strip().upper()
        n = self.col_norte_le.text().strip().upper()
        r = self.colref_le.text().strip().upper()

        if getattr(self, "_solo_coord", False):
            for nombre, val in [("Este", e), ("Norte", n)]:
                if not self._valid_col_letter(val):
                    StyledMessageBox.warning(
                        self, "Columna inválida",
                        f"La columna {nombre} ('{val}') no es válida.\n"
                        "Debe ser una letra de A a Z."
                    )
                    return False
            if e == n:
                StyledMessageBox.warning(
                    self, "Columnas duplicadas",
                    f"Las columnas Este ({e}) y Norte ({n})\n"
                    "deben ser DIFERENTES entre sí."
                )
                return False
            return True

        for nombre, val in [("Este", e), ("Norte", n), ("Referencia", r)]:
            if not self._valid_col_letter(val):
                StyledMessageBox.warning(
                    self, "Columna inválida",
                    f"La columna {nombre} ('{val}') no es válida.\n"
                    "Debe ser una letra de A a Z (por ejemplo: E, F, C)."
                )
                return False

        if len({e, n, r}) < 3:
            StyledMessageBox.warning(
                self, "Columnas duplicadas",
                f"Las columnas Este ({e}), Norte ({n}) y Referencia ({r})\n"
                "deben ser DIFERENTES entre sí."
            )
            return False
        return True

    # CONFIGURACIÓN EN TIEMPO REAL
    def set_excel_decimals(self, dec_excel: int) -> None:
        """Fija los «Decimales en hoja Excel» (presentación/comparación).

        Se aplica de inmediato; el siguiente cálculo/validación lo usará. No
        recarga ni limpia datos. Es defensivo ante valores inválidos.
        """
        try:
            d = int(dec_excel)
        except (TypeError, ValueError):
            return
        d = max(0, min(8, d))
        self._dec_excel = d

    def revalidate_if_loaded(self) -> None:
        """Relanza la validación SOLO si ya hay un Excel cargado y verificado.

        Permite que un cambio de configuración (tolerancia, decimales en
        Excel, etc.) se refleje en tiempo real sin que el usuario tenga que
        limpiar datos ni volver a seleccionar el archivo. Para mantener la
        interfaz fluida (sin parpadeos ni bloqueos), la re-validación se
        agenda con un pequeño retardo (debounce); cambios muy seguidos se
        funden en una sola ejecución.
        """
        try:
            ep = self.excel_le.text().strip()
        except Exception:
            return
        if not ep or not os.path.isfile(ep):
            return
        # Solo revalida si previamente se verificó con éxito.
        if not getattr(self, "_ver_ok", False):
            return
        # Debounce: reutiliza un QTimer de disparo único.
        try:
            from PySide6.QtCore import QTimer
            t = getattr(self, "_revalidate_timer", None)
            if t is None:
                t = QTimer(self)
                t.setSingleShot(True)
                t.timeout.connect(self._do_revalidate)
                self._revalidate_timer = t
            t.start(250)  # ms
        except Exception:
            # Si QTimer no estuviera disponible, ejecuta directamente.
            self._do_revalidate()

    def _do_revalidate(self) -> None:
        """Ejecuta la re-validación diferida de forma segura."""
        try:
            ep = self.excel_le.text().strip()
        except Exception:
            return
        if not ep or not os.path.isfile(ep):
            return
        # No relanzar si ya hay un worker en ejecución (evita choques de hilos).
        w = getattr(self, "_worker", None)
        try:
            if w is not None and w.isRunning():
                # Reintenta poco después, cuando el worker actual termine.
                from PySide6.QtCore import QTimer
                QTimer.singleShot(300, self._do_revalidate)
                return
        except Exception:
            pass
        if not getattr(self, "_ver_ok", False):
            return
        try:
            self._verificar()
        except Exception:
            # Nunca debe propagar un error a la UI: la validación es opcional.
            pass

    def _verificar(self):
        ep = self.excel_le.text().strip()
        if not ep or not os.path.isfile(ep):
            StyledMessageBox.warning(self, "Archivo no encontrado",
                                "Seleccione un archivo Excel válido.")
            return

        # Validar columnas configuradas
        if not self._validar_columnas():
            return

        try:
            tol = self.tol_spin.value()
        except (ValueError, AttributeError):
            tol = _saved_val_tolerance()
            self.tol_spin.setValue(tol)

        # Auto-mostrar log si está oculto
        if not self.overlay_log.isVisible():
            self.overlay_log.show_overlay()
        # Garantizar que el panel lateral de Herramientas GIS permanezca visible
        if hasattr(self, "gis_tools"):
            self.gis_tools.setVisible(True)

        self.pbar.setValue(0)
        self.log.clear_log()
        self.log.title("VERIFICAR EXCEL")
        self.log.info(f"Archivo    : {os.path.basename(ep)}")
        if getattr(self, "_solo_coord", False):
            self.log.info("Modo       : Usar solo coordenadas (B=Este · C=Norte)")
            self.log.info(f"Col. Este  : {self.col_este_le.text().upper()}")
            self.log.info(f"Col. Norte : {self.col_norte_le.text().upper()}")
        else:
            self.log.info(f"Col. Este  : {self.col_este_le.text().upper()}")
            self.log.info(f"Col. Norte : {self.col_norte_le.text().upper()}")
            self.log.info(f"Col. Ref.  : {self.colref_le.text().upper()}")
            self.log.info(f"Tolerancia : ±{tol} m")
        self.log.info(f"Fecha/hora : {ts_full()}")
        self.status_msg.emit("⏳ Verificando Excel…")
        self._set_busy(True)

        try:
            dec = int(self.dec_le.text())
        except ValueError:
            dec = 2

        self._worker = WorkerVerificar(
            ep,
            col_ref=self.colref_le.text(),
            tolerancia=tol,
            decimales=dec,
            col_este=self.col_este_le.text(),
            col_norte=self.col_norte_le.text(),
            solo_coordenadas=getattr(self, "_solo_coord", False),
            excel_decimales=getattr(self, "_dec_excel", _saved_excel_decimals()),
        )
        self._worker.log_signal.connect(self._dispatch_log)
        self._worker.progress.connect(self.pbar.setValue)
        self._worker.polygons_ready.connect(self._on_polygons_ready)
        self._worker.finished_sig.connect(self._on_verificar_done)
        # NUEVA conexión: celdas de coordenadas inválidas (letras/símbolos)
        try:
            self._worker.coord_warnings.connect(self._on_coord_warnings)
        except Exception:
            pass
        self._worker.start()

    # Handler de coordenadas inválidas en el Excel
    def _on_coord_warnings(self, celdas: list):
        """
        Guarda y muestra las celdas de coordenadas con datos no numéricos
        (letras o símbolos) detectadas durante la verificación. Las celdas
        ya fueron resaltadas en amarillo dentro del Excel por el worker.

        Además de listar las celdas, el mensaje indica claramente que
        el/los polígono(s) afectado(s) NO serán graficados porque sus
        coordenadas contienen información inválida, señalando el número de
        fila exacto donde está cada error para una corrección rápida.
        """
        self._coord_warnings = list(celdas or [])
        if not self._coord_warnings:
            return
        n = len(self._coord_warnings)

        # Filas exactas donde se hallaron coordenadas inválidas (ordenadas).
        filas = sorted({int(ci.get("row")) for ci in self._coord_warnings
                        if str(ci.get("row", "")).strip().isdigit()})
        filas_txt = ", ".join(str(f) for f in filas) if filas else "—"

        # Detalle tipo tabla: celda + valor + fila exacta.
        lines = ["Celda     Fila    Valor inválido",
                 "────────  ──────  ──────────────────────────"]
        for ci in self._coord_warnings[:60]:
            cell = f"{ci.get('col', '?')}{ci.get('row', '?')}".ljust(8)
            fila = str(ci.get("row", "?")).rjust(6)
            val = str(ci.get("value", ""))[:26]
            lines.append(f"{cell}  {fila}  {val}")
        if n > 60:
            lines.append(f"… y {n - 60} más.")
        lines.append("")
        lines.append("Acción: abra el Excel, vaya a las filas indicadas y "
                     "reemplace el texto/símbolo por la coordenada numérica "
                     "correcta.")
        lines.append("Luego vuelva a ejecutar '🔍 Verificar Excel'.")
        detail = "\n".join(lines)

        plural = "los polígonos correspondientes NO serán graficados"
        singular = "el polígono correspondiente NO será graficado"
        sujeto = singular if len(filas) <= 1 else plural

        head = (f"Se detectaron {n} celda(s) de coordenadas con información "
                f"inválida (letras o símbolos) en la(s) fila(s): {filas_txt}.\n\n"
                f"Por este motivo, {sujeto} debido a que las coordenadas "
                "contienen información inválida.\n\n"
                "Esas celdas se resaltaron en AMARILLO dentro del Excel para "
                "que pueda ubicarlas y corregirlas rápidamente.")
        StyledMessageBox.warning(
            self, "Coordenadas inválidas en el Excel", head, detail=detail)

    def _dispatch_log(self, msg: str, tag: str):
        if tag == "arrow":
            self.log.arrow(msg)
        elif tag == "check":
            self.log.check(msg)
        elif tag == "cross":
            self.log.cross(msg)
        elif tag == "separator":
            self.log.separator(msg)
        elif tag == "step":
            self.log.step_header(msg)
        elif tag == "poly_header_signal":
            parts = msg.split()
            try:
                idx = int(parts[1])
                n = int(parts[-2])
                self.log.poly_header(idx, n)
            except (IndexError, ValueError):
                self.log.info(msg)
        elif tag == "side_label_signal":
            self.log._append_colored(msg, C["log_info"], "▸")
        elif tag == "summary_signal":
            self.log.title(msg)
        elif tag == "data":
            self.log.data(msg)
        elif tag == "file":
            self.log.file_log(msg)
        elif tag == "folder":
            self.log.folder_log(msg)
        else:
            self.log.lm(msg, tag)

    def _on_verificar_done(self, ok, poly_count, ref_lengths):
        self._set_busy(False)
        # Bloquea generación si hay diferencias)
        # Siempre habilita la generación:
        self._ver_ok = True
        # Estado actual

        # Siempre habilitado tras verificar
        self.btn_generar.setEnabled(True)
        
        self.chk_lados.setEnabled(self._ver_ok)
        self.pbar.setFormat("%p%")
        if ok:
            self.pbar.setValue(30)
            self.btn_preview.setVisible(True)
            self.btn_preview.setEnabled(True)
            self.status_msg.emit("✅ Verificación exitosa — listo para generar")
            self._abrir_ventana_verificacion()
        else:
            self.pbar.setValue(0)
            self.btn_preview.setVisible(False)
            self.btn_preview.setEnabled(False)
            self.status_msg.emit("❌ Verificación con errores — revise el Excel")
            StyledMessageBox.warning(self, "⚠  Verificación con errores",
                "Hay polígonos fuera de tolerancia o sin datos válidos.\n\n"
                "Revise la hoja 'Resumen' generada en el Excel y corrija los valores,\n"
                "o ajuste las columnas Este/Norte/Referencia arriba.")

    def _generar(self):
        if not self._ver_ok:
            StyledMessageBox.warning(self, "Verificación requerida",
                "Primero ejecute '🔍 Verificar Excel'.")
            return
        ep  = self.excel_le.text().strip()
        fd  = self.folder_le.text().strip()
        bn  = slugify(self.name_le.text().strip()) or "poligono"
        crs = self.crs_cb.currentText()
        try:
            dec = int(self.dec_le.text())
        except ValueError:
            dec = 2
        if not fd or not os.path.isdir(fd):
            StyledMessageBox.warning(self, "Carpeta inválida",
                "Seleccione una carpeta de salida válida.")
            return

        if not self.overlay_log.isVisible():
            self.overlay_log.show_overlay()
        # Garantizar que el panel lateral de Herramientas GIS permanezca visible
        if hasattr(self, "gis_tools"):
            self.gis_tools.setVisible(True)

        self.pbar.setValue(0)
        self.log.clear_log()
        self.log.title("GENERAR SHAPEFILES")
        self.log.info(f"Excel      : {os.path.basename(ep)}")
        self.log.info(f"CRS        : {crs}")
        self.log.info(f"Nombre     : {bn}")
        self.log.info(f"Carpeta    : {fd}")
        self.log.info(f"Decimales  : {dec}")
        self.log.info(f"Lados      : {'Sí' if self.chk_lados.isChecked() else 'No'}")
        self.log.info(f"Fecha/hora : {ts_full()}")
        self.status_msg.emit("⏳ Generando shapefiles…")
        self._set_busy(True)

        self._worker = WorkerShapefiles(
            ep, fd, bn, crs, dec, self.chk_lados.isChecked())
        self._worker.log_signal.connect(self._dispatch_log)
        self._worker.progress.connect(self.pbar.setValue)
        self._worker.finished_sig.connect(self._on_generar_done)
        self._worker.polygons_ready.connect(self._on_polygons_ready)
        self._worker.report_data.connect(self._on_report_data)
        # Señales nuevas de validación (no rompen el flujo si nadie escucha)
        self._worker.validation_summary.connect(self._on_validation_summary)
        self._worker.start()

    def _on_generar_done(self, ok, path):
        self._set_busy(False)
        self.pbar.setFormat("%p%")
        if ok:
            self.btn_preview.setEnabled(True)
            self.btn_preview.setVisible(True)
            self.status_msg.emit("✅ Shapefiles generados correctamente")
            StyledMessageBox.information(self, "✅  Proceso completado",
                f"Shapefiles generados en:\n{os.path.dirname(path)}")
            if self._ventana_preview and self._ventana_preview.isVisible():
                self._ventana_preview.set_report_ready(True)
        else:
            self.status_msg.emit("❌ Error al generar shapefiles")

    def _on_polygons_ready(self, pts_list: list):
        self._last_polygons_data = pts_list
        # Señal para el panel de herramientas GIS (lista de anillos)
        try:
            self.shapefile_generated.emit(pts_list)
        except Exception:
            pass
        # Habilitar y alimentar el panel GIS embebido
        try:
            if hasattr(self, "gis_tools"):
                self.gis_tools.set_panel_enabled(bool(pts_list))
                if pts_list:
                    self.gis_tools.set_polygons(pts_list)
                    self.status_msg.emit(
                        "🧰 Panel de Herramientas GIS habilitado.")
        except Exception:
            pass
        if pts_list and _PREFS.get("preview_enabled", True):
            if self._ventana_preview and self._ventana_preview.isVisible():
                self._ventana_preview.preview_panel.load_polygons(pts_list)
                # Propagar al panel GIS de la ventana si lo expone
                if hasattr(self._ventana_preview, "set_gis_polygons"):
                    self._ventana_preview.set_gis_polygons(pts_list)

    def highlight_excel_row(self, excel_row: int):
        """Slot conectado a GisToolsPanel.highlight_row.

        Este panel no tiene una tabla editable (la entrada es por ruta de
        archivo), por lo que se informa la fila en el log y la barra de estado
        en lugar de resaltar una celda inexistente.
        """
        try:
            self.log.info(f"📍 Revisar fila Excel #{excel_row} (origen del error de validación).")
        except Exception:
            pass
        self.status_msg.emit(f"📍 Error de validación en fila Excel #{excel_row}")

    def _on_report_data(self, data: dict):
        self._report_data = data
        if self._ventana_preview and self._ventana_preview.isVisible():
            self._ventana_preview.update_report_data(data)

    def _on_validation_summary(self, results: list):
        """Guarda y propaga los resultados de validación del worker."""
        self._validation_results = results
        # Panel GIS embebido
        try:
            if hasattr(self, "gis_tools"):
                self.gis_tools.set_validation_results(results)
        except Exception:
            pass
        if (self._ventana_preview and self._ventana_preview.isVisible()
                and hasattr(self._ventana_preview, "set_gis_validation")):
            self._ventana_preview.set_gis_validation(results)

    def _on_gis_log(self, msg: str, level: str):
        """Reenvía mensajes del panel GIS al log/estado del panel."""
        try:
            lvl = (level or "info").lower()
            if lvl in ("err", "error"):
                self.log.error(msg)
            elif lvl in ("warn", "warning"):
                self.log.warn(msg)
            elif lvl in ("ok", "success"):
                self.log.success(msg) if hasattr(self.log, "success") else self.log.info(msg)
            else:
                self.log.info(msg)
        except Exception:
            pass

    def toggle_gis_panel(self, visible: bool = None):
        """Muestra u oculta el panel lateral de Herramientas GIS."""
        if not hasattr(self, "gis_tools"):
            return
        if visible is None:
            visible = not self.gis_tools.isVisible()
        self.gis_tools.setVisible(visible)
        # Al desplegar Herramientas GIS, replegar la ventana de log para que no
        # la tape; así ambos paneles no compiten por el mismo espacio.
        if visible and hasattr(self, "overlay_log") and self.overlay_log.isVisible():
            self.overlay_log.hide_overlay()
        return visible

    def _abrir_ventana_verificacion(self):
        """Abre la ventana profesional de verificación geométrica con los
        polígonos leídos del Excel. Es el resultado central del paso
        «🔍 VERIFICAR EXCEL»."""
        pts = getattr(self, "_last_polygons_data", []) or []
        if not pts:
            StyledMessageBox.information(
                self, "✅  Verificación exitosa",
                "El Excel se verificó correctamente, pero no se pudieron "
                "extraer geometrías para el análisis detallado.\n\n"
                "Puede continuar con «▶ GENERAR SHAPEFILES».")
            return

        # Ventana ya abierta → refrescarla recreándola
        try:
            if self._ventana_verif is not None:
                self._ventana_verif.close()
        except Exception:
            pass

        meta = {
            "archivo": self.excel_le.text().strip(),
            "tol": self.tol_spin.value(),
            "crs": self.crs_cb.currentText(),
        }
        try:
            self._ventana_verif = VentanaVerificacion(
                parent=self, polygons=pts, meta=meta)
            self._ventana_verif.setWindowModality(
                Qt.WindowModality.NonModal)
            self._ventana_verif.regenerar_solicitado.connect(self._generar)
            self._ventana_verif.fila_excel_solicitada.connect(
                self.highlight_excel_row)
            self._ventana_verif.show()
            self._ventana_verif.raise_()
            self._ventana_verif.activateWindow()
        except Exception as e:
            self.log.error(f"No se pudo abrir la ventana de verificación: {e}")
            StyledMessageBox.warning(
                self, "Verificación",
                f"No se pudo abrir la ventana de verificación:\n{e}")

    def _abrir_ventana_preview(self):
        # Verificar que el Excel ya fue validado
        if not getattr(self, "_ver_ok", False) or not getattr(self, "_last_polygons_data", []):
            StyledMessageBox.warning(
                self, "Validación pendiente",
                "El Excel aún no ha sido validado.\n\n"
                "Para abrir la Vista Previa GIS primero debes ejecutar el paso "
                "🔍 VERIFICAR EXCEL y asegurarte de que la validación finalice "
                "sin errores."
            )
            return

        # Ventana ya abierta: traerla al frente
        if self._ventana_preview and self._ventana_preview.isVisible():
            self._ventana_preview.raise_()
            self._ventana_preview.activateWindow()
            return

        pts = getattr(self, "_last_polygons_data", [])
        self._ventana_preview = VentanaPreviewGIS(
            parent=self,
            polygons_data=pts,
            report_data=self._report_data,
        )
        # Permitir que el panel GIS embebido dibuje sobre el mapa de la ventana
        try:
            if hasattr(self, "gis_tools") and hasattr(self._ventana_preview, "preview_panel"):
                self.gis_tools.set_preview_panel(self._ventana_preview.preview_panel)
        except Exception:
            pass
        self._ventana_preview.show()

    def _generar_informe(self):
        if not self._report_data:
            StyledMessageBox.information(self, "Sin datos",
                "Primero genere los shapefiles para tener datos de informe.")
            return
        preview_b64 = ""
        try:
            if self._ventana_preview and getattr(self._ventana_preview, "preview_panel", None):
                preview_b64 = self._ventana_preview.preview_panel.get_image_base64()
            elif getattr(self, "_last_polygons_data", None):
                from widgets.preview_panel import PreviewPanel
                temp_panel = PreviewPanel()
                temp_panel.load_polygons(self._last_polygons_data)
                preview_b64 = temp_panel.get_image_base64()
        except Exception as e:
            self.log.file_log(f"⚠ No se pudo generar gráfico para el informe: {e}")
            preview_b64 = ""

        html = ReportGenerator.generate(self._report_data, preview_b64)
        path = ReportGenerator.save_and_open(html, self)
        if path:
            self.log.file_log(f"Informe generado: {os.path.basename(path)}")
            self.status_msg.emit(f"✅ Informe guardado: {os.path.basename(path)}")

    def _set_busy(self, busy: bool):
        self.btn_verificar.setEnabled(not busy)
        self.btn_generar.setEnabled(not busy and self._ver_ok)
        if busy:
            self.pbar.setFormat("⏳ Procesando…  %p%")

    def update_theme(self):
        if hasattr(self, "overlay_log"):
            self.overlay_log.update_theme()
        if self._ventana_preview and self._ventana_preview.isVisible():
            self._ventana_preview.update_theme()

    #  Proveedor para la exportación TXT de coordenadas (botón TXT del
    #  log). Devuelve los datos necesarios para que el LogWidget pueda
    #  exportar la hoja "Coord" del Excel ya verificado, usando como
    #  valores por defecto los configurados en la interfaz principal
    #  (carpeta de salida y nombre base).
    def _provide_txt_export_info(self) -> dict:
        excel_path = ""
        try:
            excel_path = self.excel_le.text().strip()
        except Exception:
            pass

        folder = ""
        try:
            folder = self.folder_le.text().strip()
        except Exception:
            pass

        basename = "PLANO01"
        try:
            basename = (self.name_le.text().strip() or "PLANO01")
        except Exception:
            pass

        verified = bool(getattr(self, "_ver_ok", False))

        return {
            "excel_path":       excel_path,
            "default_folder":   folder,
            "default_basename": basename,
            "verified":         verified,
        }