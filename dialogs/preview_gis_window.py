# -*- coding: utf-8 -*-
import math
from PySide6.QtCore import Qt, QTimer
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor, QColor, QBrush
from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout,
                                QGridLayout, QFormLayout, QWidget, QLabel,
                                QFrame, QGroupBox, QScrollArea, QSplitter,
                                QComboBox, QCheckBox, QSpinBox, QDoubleSpinBox,
                                QPushButton, QToolButton, QMessageBox,
                                QTreeWidget, QTreeWidgetItem)
from config.colors import C
from core.styles import build_stylesheet, _set_pointer, _add_tooltip
from core.icon import create_app_icon
from core.scaling import sc, screen_info
from core.utils import _poly_letter
from widgets.preview_panel import PreviewPanel
from widgets.gis_tools_panel import GisToolsPanel
from reports.report_generator import ReportGenerator


class VentanaPreviewGIS(QDialog):
    """
    Ventana emergente profesional de previsualización GIS.
    Incluye:
      - Previsualización matplotlib interactiva y redimensionable
      - Selector de polígonos (ver/ocultar individualmente)
      - Cotas, áreas y perímetros por polígono (ocultables)
      - Resumen en vivo detallado con scroll
      - Controles de leyenda, tamaño de fuente y colores
      - Informe HTML integrado
      - Ventana maximizable y reajustable
    """

    def __init__(self, parent=None, polygons_data=None, report_data=None,
                 lote_meta=None):
        super().__init__(parent)
        self.setWindowTitle("🗺  Vista Previa GIS — Suite GIS v1.0.2")
        self.setWindowIcon(create_app_icon())
        sw, sh, _, _, _ = screen_info()
        self.setMinimumSize(min(sc(1000), int(sw * 0.85)), min(sc(680), int(sh * 0.80)))
        self.resize(min(sc(1280), int(sw * 0.92)), min(sc(820), int(sh * 0.92)))
        self.setWindowFlags(
            Qt.WindowType.Window |
            Qt.WindowType.WindowMinMaxButtonsHint |
            Qt.WindowType.WindowCloseButtonHint
        )
        self._polygons_data  = polygons_data or []
        self._report_data    = report_data or {}
        # — metadatos de lotización (SOLO lotizaciones)
        # Lista PARALELA a _polygons_data. Cada elemento None (matriz / sin
        # meta) o dict {manzana, lote_num, mz_color_fill, mz_color_edge,
        # mz_index}. Si viene poblada, la sección «Polígonos Visibles» se
        # muestra como árbol Manzana ▸ Lotes en cascada.
        self._lote_meta      = list(lote_meta) if lote_meta else []
        self._has_lote_tree  = bool(self._lote_meta)
        self._poly_visible   = {}   # {idx: bool}
        self._show_cotas     = True
        self._show_areas     = True
        self._show_perims    = True
        self._report_ready   = bool(report_data)
        self._build_ui()
        if self._polygons_data:
            self._init_polygon_controls()
            self._refresh_preview()
            self._refresh_resumen()
        QTimer.singleShot(0, self._force_canvas_resize)



    # Construcción de interfaz
    def _build_ui(self):
        self.setStyleSheet(build_stylesheet(C))
        main_lay = QVBoxLayout(self)
        main_lay.setSpacing(0)
        main_lay.setContentsMargins(0, 0, 0, 0)

        # Header
        hdr = QFrame()
        hdr.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            f"stop:0 {C['panel2']}, stop:1 {C['panel']});"
            f"border-bottom: 2px solid {C['accent']}; padding: 4px 0;"
        )
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(16, 8, 16, 8)
        icon_lbl = QLabel("🗺")
        icon_lbl.setStyleSheet("font-size: 22pt;")
        t1 = QLabel("PREVISUALIZACIÓN GIS")
        t1.setStyleSheet(
            f"font-size: 13pt; font-weight: 900; color: {C['accent']}; letter-spacing: 0.5px;"
        )
        t2 = QLabel("Análisis visual interactivo de polígonos · Cotas · Áreas · Perímetros · Informe HTML")
        t2.setStyleSheet(f"font-size: 8.5pt; color: {C['text_dim']};")
        txt_v = QVBoxLayout()
        txt_v.setSpacing(2)
        txt_v.addWidget(t1)
        txt_v.addWidget(t2)
        hdr_lay.addWidget(icon_lbl)
        hdr_lay.addSpacing(10)
        hdr_lay.addLayout(txt_v)
        hdr_lay.addStretch()

        # Botón informe HTML en el header
        self.btn_html = QPushButton("📄  Generar Informe HTML")
        self.btn_html.setObjectName("btn_accent2")
        self.btn_html.setMinimumHeight(34)
        self.btn_html.setEnabled(self._report_ready)
        self.btn_html.clicked.connect(self._generar_informe)
        _set_pointer(self.btn_html)
        _add_tooltip(self.btn_html,
            "Generar informe HTML profesional completo\n"
            "Disponible tras generar los shapefiles")
        hdr_lay.addWidget(self.btn_html)






        # Nuevo botón para pantalla completa del gráfico
        self.btn_fullscreen = QPushButton("⛶  Pantalla completa")
        self.btn_fullscreen.setObjectName("btn_dark")
        self.btn_fullscreen.setMinimumHeight(34)
        self.btn_fullscreen.setFixedWidth(150)
        self.btn_fullscreen.clicked.connect(self.toggle_fullscreen_graph)
        _set_pointer(self.btn_fullscreen)
        _add_tooltip(self.btn_fullscreen, "Mostrar solo el gráfico a pantalla completa\nPresione ESC para salir")
        hdr_lay.addSpacing(6)
        hdr_lay.addWidget(self.btn_fullscreen)



        main_lay.addWidget(hdr)

        # Splitter principal: izquierda (controles) | derecha (preview + resumen)
        splitter_main = QSplitter(Qt.Orientation.Horizontal)
        splitter_main.setChildrenCollapsible(False)
        splitter_main.setHandleWidth(6)
        main_lay.addWidget(splitter_main, stretch=1)

        # Panel izquierdo: controles
        left_panel = QWidget()
        self.left_panel = left_panel   # Guardar referencia
        left_panel.setMinimumWidth(260)
        left_panel.setMaximumWidth(380)
        left_lay = QVBoxLayout(left_panel)
        left_lay.setSpacing(8)
        left_lay.setContentsMargins(10, 10, 6, 10)

        # Sección: selección de polígonos
        grp_polys = QGroupBox("⬡  Polígonos Visibles")
        grp_polys.setStyleSheet(
            f"QGroupBox {{ border: 1.5px solid {C['border']}; border-radius: 10px;"
            f" margin-top: 14px; padding: 12px 10px 10px 10px; background: {C['panel']}; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px;"
            f" padding: 2px 8px; background: {C['panel']}; color: {C['accent']};"
            f" font-weight: 700; font-size: 9pt; }}"
        )
        polys_lay = QVBoxLayout(grp_polys)
        polys_lay.setSpacing(4)
        polys_lay.setContentsMargins(6, 8, 6, 8)

        # Botones "Todos / Ninguno"
        btn_row = QHBoxLayout()
        btn_all = QPushButton("✔ Todos")
        btn_all.setObjectName("btn_small")
        btn_all.setFixedHeight(26)
        btn_all.clicked.connect(self._select_all_polys)
        btn_none = QPushButton("✘ Ninguno")
        btn_none.setObjectName("btn_small")
        btn_none.setFixedHeight(26)
        btn_none.setStyleSheet(
            f"QPushButton {{ background: {C['border']}; color: {C['text']};"
            f" border-radius: 5px; padding: 2px 8px; font-size: 8.5pt; }}"
        )
        btn_none.clicked.connect(self._select_no_polys)
        btn_row.addWidget(btn_all)
        btn_row.addWidget(btn_none)
        btn_row.addStretch()
        polys_lay.addLayout(btn_row)

        # ScrollArea para checkboxes de polígonos
        self._poly_scroll = QScrollArea()
        self._poly_scroll.setWidgetResizable(True)
        # Altura mínima y máxima mayores. Se ven más polígonos sin recortar
        self._poly_scroll.setMinimumHeight(300)
        self._poly_scroll.setMaximumHeight(420)
        # Desplazamiento más suave y barra siempre disponible cuando hace falta
        self._poly_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._poly_scroll.verticalScrollBar().setSingleStep(12)
        self._poly_scroll.setStyleSheet(
            f"QScrollArea {{ border: 1px solid {C['border']}; border-radius: 6px;"
            f" background: {C['input']}; }}"
        )
        self._poly_chk_container = QWidget()
        self._poly_chk_lay = QVBoxLayout(self._poly_chk_container)
        self._poly_chk_lay.setSpacing(3)
        self._poly_chk_lay.setContentsMargins(6, 4, 6, 4)
        self._poly_scroll.setWidget(self._poly_chk_container)
        polys_lay.addWidget(self._poly_scroll)
        left_lay.addWidget(grp_polys)

        # Sección: Anotaciones en Mapa (en el panel izquierdo, encima de Apariencia)
        grp_anot = QGroupBox("📐  Anotaciones en Mapa")
        self.grp_anot = grp_anot   # referencia para ocultar en pantalla completa
        grp_anot.setStyleSheet(
            f"QGroupBox {{ border: 1.5px solid {C['border']}; border-radius: 10px;"
            f" margin-top: 14px; padding: 12px 10px 10px 10px; background: {C['panel']}; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px;"
            f" padding: 2px 8px; background: {C['panel']}; color: {C['accent2']};"
            f" font-weight: 700; font-size: 9pt; }}"
        )
        anot_lay = QVBoxLayout(grp_anot)
        anot_lay.setSpacing(6)
        anot_lay.setContentsMargins(8, 8, 8, 8)

        self.chk_verts   = QCheckBox("📍 Mostrar vértices")
        self.chk_nums    = QCheckBox("🔢 Numeración de vértices")
        self.chk_cotas   = QCheckBox("📏 Cotas (longitud de lados)")
        self.chk_areas   = QCheckBox("🗾 Área por polígono")
        self.chk_perims  = QCheckBox("⭕ Perímetro por polígono")
        self.chk_legend  = QCheckBox("🏷 Mostrar leyenda")

        for chk, default in [
            (self.chk_verts,  False),
            (self.chk_nums,   False),
            (self.chk_cotas,  False),
            (self.chk_areas,  False),
            (self.chk_perims, False),
            # «Mostrar leyenda» desmarcada por defecto.
            (self.chk_legend, False),
        ]:
            chk.setChecked(default)
            chk.setStyleSheet(f"color: {C['text']}; font-size: 9pt;")
            chk.stateChanged.connect(self._refresh_preview)
            anot_lay.addWidget(chk)

        left_lay.addWidget(grp_anot)

        # Sección: apariencia
        grp_estilo = QGroupBox("🎨  Apariencia del Gráfico  (clic para desplegar)")
        grp_estilo.setCheckable(True)   # el título actúa como botón de despliegue
        grp_estilo.setChecked(False)    # inicia COLAPSADO (oculto)
        grp_estilo.setStyleSheet(
            f"QGroupBox {{ border: 1.5px solid {C['border']}; border-radius: 10px;"
            f" margin-top: 14px; padding: 12px 10px 10px 10px; background: {C['panel']}; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px;"
            f" padding: 2px 8px; background: {C['panel']}; color: {C['accent3']};"
            f" font-weight: 700; font-size: 9pt; }}"
        )
        # Contenedor interno que se oculta/expande al pulsar el título.
        self._estilo_body = QWidget()
        grp_estilo_outer = QVBoxLayout(grp_estilo)
        grp_estilo_outer.setContentsMargins(0, 0, 0, 0)
        grp_estilo_outer.addWidget(self._estilo_body)

        est_lay = QFormLayout(self._estilo_body)
        est_lay.setSpacing(8)
        est_lay.setContentsMargins(8, 10, 8, 8)

        # Acordeón: mostrar el cuerpo sólo cuando el grupo está marcado.
        self._estilo_body.setVisible(False)
        def _toggle_estilo(checked):
            self._estilo_body.setVisible(checked)
        grp_estilo.toggled.connect(_toggle_estilo)

        def mk_lbl(t):
            l = QLabel(t)
            l.setStyleSheet(f"color: {C['text_dim']}; font-size: 8.5pt;")
            return l

        self.spin_font = QSpinBox()
        self.spin_font.setRange(5, 20)
        # tamaño de fuente por defecto del gráfico = 9 pt.
        self.spin_font.setValue(9)
        self.spin_font.setSuffix(" pt")
        self.spin_font.setFixedWidth(80)
        self.spin_font.valueChanged.connect(self._refresh_preview)
        est_lay.addRow(mk_lbl("Tamaño fuente:"), self.spin_font)

        self.spin_lw = QDoubleSpinBox()
        self.spin_lw.setRange(0.5, 5.0)
        self.spin_lw.setValue(1.5)
        self.spin_lw.setSingleStep(0.5)
        self.spin_lw.setSuffix(" px")
        self.spin_lw.setFixedWidth(80)
        self.spin_lw.valueChanged.connect(self._refresh_preview)
        est_lay.addRow(mk_lbl("Grosor de borde:"), self.spin_lw)

        self.spin_alpha = QDoubleSpinBox()
        self.spin_alpha.setRange(0.1, 1.0)
        self.spin_alpha.setValue(0.5)
        self.spin_alpha.setSingleStep(0.1)
        self.spin_alpha.setFixedWidth(80)
        self.spin_alpha.valueChanged.connect(self._refresh_preview)
        est_lay.addRow(mk_lbl("Transparencia:"), self.spin_alpha)

        self.spin_dpi = QSpinBox()
        self.spin_dpi.setRange(72, 300)
        self.spin_dpi.setValue(120)
        self.spin_dpi.setSuffix(" DPI")
        self.spin_dpi.setSingleStep(24)
        self.spin_dpi.setFixedWidth(80)
        self.spin_dpi.valueChanged.connect(self._refresh_preview)
        est_lay.addRow(mk_lbl("Resolución (DPI):"), self.spin_dpi)

        self.combo_cmap = QComboBox()
        self.combo_cmap.addItems(["Azul/Verde (GIS)", "Cálido", "Morado/Naranja", "Monocromático"])
        self.combo_cmap.currentIndexChanged.connect(self._refresh_preview)
        est_lay.addRow(mk_lbl("Paleta de colores:"), self.combo_cmap)

        left_lay.addWidget(grp_estilo)
        left_lay.addStretch()

        # Botón guardar PNG
        btn_save_png = QPushButton("💾  Guardar PNG")
        btn_save_png.setMinimumHeight(36)
        btn_save_png.clicked.connect(self._save_png)
        _set_pointer(btn_save_png)
        left_lay.addWidget(btn_save_png)

        splitter_main.addWidget(left_panel)

        # Panel derecho: preview + resumen
        right_panel = QWidget()
        right_lay   = QVBoxLayout(right_panel)
        right_lay.setSpacing(0)
        right_lay.setContentsMargins(6, 0, 0, 0)

        self.splitter_v = QSplitter(Qt.Orientation.Vertical)
        self.splitter_v.setChildrenCollapsible(False)
        self.splitter_v.setHandleWidth(6)

        # Contenedor del canvas con dock flotante de Anotaciones
        from PySide6.QtWidgets import QStackedLayout
        canvas_container = QWidget()
        canvas_container.setObjectName("canvas_container")
        # Usamos QVBoxLayout + posicionamiento absoluto del dock encima
        canvas_outer_lay = QVBoxLayout(canvas_container)
        canvas_outer_lay.setContentsMargins(0, 0, 0, 0)
        canvas_outer_lay.setSpacing(0)

        # Sub-panel superior: previsualización
        self.preview_panel = PreviewPanel()
        canvas_outer_lay.addWidget(self.preview_panel)

        # Dock flotante: Anotaciones en Mapa (solo activo en pantalla completa)
        self.annot_dock = QFrame(canvas_container)
        self.annot_dock.setObjectName("annot_dock")
        self.annot_dock.setStyleSheet(
            f"QFrame#annot_dock {{ background: {C['panel']}; border: 1.5px solid {C['border']};"
            f" border-radius: 10px; }}"
            f"QCheckBox {{ color: {C['text']}; font-size: 9pt; padding: 2px 0; }}"
            f"QLabel {{ color: {C['text']}; }}"
        )
        self.annot_dock.setFixedWidth(220)
        self.annot_dock.setVisible(False)   # oculto por defecto; solo se muestra en pantalla completa

        dock_lay = QVBoxLayout(self.annot_dock)
        dock_lay.setContentsMargins(10, 6, 10, 10)
        dock_lay.setSpacing(4)

        # Barra de título del dock con botón colapsar
        dock_hdr = QHBoxLayout()
        dock_title = QLabel("📐 Anotaciones en Mapa")
        dock_title.setStyleSheet(
            f"font-weight: 800; font-size: 9pt; color: {C['accent2']}; background: transparent;"
        )
        dock_hdr.addWidget(dock_title)
        dock_hdr.addStretch()
        self.btn_collapse_dock = QToolButton()
        self.btn_collapse_dock.setText("◀")
        self.btn_collapse_dock.setFixedSize(20, 20)
        self.btn_collapse_dock.setStyleSheet(
            f"QToolButton {{ background: transparent; color: {C['text']};"
            f" border: none; font-size: 10pt; }}"
            f"QToolButton:hover {{ color: {C['accent']}; }}"
        )
        self.btn_collapse_dock.clicked.connect(self._toggle_annot_dock)
        dock_hdr.addWidget(self.btn_collapse_dock)
        dock_lay.addLayout(dock_hdr)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C['border']};")
        dock_lay.addWidget(sep)

        # NO se mueven los checkboxes aquí: deben permanecer visibles en el
        # panel izquierdo (grp_anot). Solo se reubican al dock flotante cuando
        # se activa la pantalla completa (ver toggle_fullscreen_graph).
        dock_lay.addStretch()
        self.annot_dock.adjustSize()

        # Botón para mostrar el dock cuando está colapsado (se pega a la izquierda del canvas)
        self.btn_show_dock = QToolButton(canvas_container)
        self.btn_show_dock.setText("▶")
        self.btn_show_dock.setFixedSize(22, 80)
        self.btn_show_dock.setToolTip("Mostrar Anotaciones en Mapa")
        self.btn_show_dock.setStyleSheet(
            f"QToolButton {{ background: {C['panel']}; color: {C['text']};"
            f" border: 1.5px solid {C['border']}; border-left: none;"
            f" border-radius: 0 8px 8px 0; font-size: 11pt; }}"
            f"QToolButton:hover {{ background: {C['panel2']}; color: {C['accent']}; }}"
        )
        self.btn_show_dock.clicked.connect(self._toggle_annot_dock)
        self.btn_show_dock.setVisible(False)

        # Posicionar dock y botón al resize
        canvas_container.resizeEvent = self._on_canvas_container_resize

        self.splitter_v.addWidget(canvas_container)

        # Sub-panel inferior: resumen en vivo
        resumen_widget = QWidget()
        self.resumen_widget = resumen_widget   # Guardar referencia
        resumen_widget.setStyleSheet(
            f"background: {C['panel']}; border-top: 1px solid {C['border']};"
        )
        resumen_lay = QVBoxLayout(resumen_widget)
        resumen_lay.setSpacing(0)
        resumen_lay.setContentsMargins(0, 0, 0, 0)

        # Toolbar del resumen
        res_tb = QFrame()
        res_tb.setObjectName("log_toolbar")
        res_tb.setFixedHeight(36)
        res_tb_lay = QHBoxLayout(res_tb)
        res_tb_lay.setContentsMargins(10, 2, 10, 2)
        res_lbl = QLabel("📊  RESUMEN — Detalle por polígono")
        res_lbl.setStyleSheet(
            f"font-weight: 700; font-size: 9pt; color: {C['accent3']}; background: transparent;"
        )
        res_tb_lay.addWidget(res_lbl)
        res_tb_lay.addStretch()
        btn_refresh_res = QToolButton()
        btn_refresh_res.setText("🔄 Actualizar")
        btn_refresh_res.clicked.connect(self._refresh_resumen)
        btn_refresh_res.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        res_tb_lay.addWidget(btn_refresh_res)
        resumen_lay.addWidget(res_tb)

        # Área de resumen con scroll
        self._resumen_scroll = QScrollArea()
        self._resumen_scroll.setWidgetResizable(True)
        self._resumen_scroll.setMinimumHeight(180)
        self._resumen_scroll.setStyleSheet(
            f"QScrollArea {{ background: {C['log_bg']}; border: none; }}"
        )
        self._resumen_content = QWidget()
        self._resumen_content.setStyleSheet(f"background: {C['log_bg']};")
        self._resumen_lay_inner = QVBoxLayout(self._resumen_content)
        self._resumen_lay_inner.setSpacing(8)
        self._resumen_lay_inner.setContentsMargins(10, 10, 10, 10)
        self._resumen_scroll.setWidget(self._resumen_content)
        resumen_lay.addWidget(self._resumen_scroll, stretch=1)

        self.splitter_v.addWidget(resumen_widget)
        self.splitter_v.setStretchFactor(0, 1)   # Panel del gráfico se estira
        self.splitter_v.setStretchFactor(1, 0)   # Resumen no se estira
        self.splitter_v.setSizes([600, 200])     # Tamaños iniciales (puedes ajustar)
        # Evitar que el resumen desaparezca completamente
        resumen_widget.setMinimumHeight(150)

        right_lay.addWidget(self.splitter_v)
        splitter_main.addWidget(right_panel)

        # Panel lateral derecho: Herramientas GIS
        # Requerimiento: el panel «HERRAMIENTAS GIS» debe quedar
        # COMPLETAMENTE OCULTO en la ventana de Previsualización GIS: no
        # visible y no desplazable por el usuario. Se conserva el objeto en
        # memoria (self.gis_tools) porque otros métodos le envían datos
        # (set_polygons / set_validation_results), pero NO se añade al
        # splitter y se mantiene oculto, de modo que no ocupe ni un píxel de
        # la interfaz ni pueda mostrarse al arrastrar.
        self.gis_tools = GisToolsPanel()
        self.gis_tools.set_preview_panel(self.preview_panel)
        self.gis_tools.highlight_row.connect(self._on_gis_highlight_row)
        self.gis_tools.layers_updated.connect(self._on_gis_layers_updated)
        self.gis_tools.log_message.connect(self._on_gis_log)
        # NO se agrega al splitter_main: permanece como widget huérfano
        # (sin padre visible) y oculto.
        self.gis_tools.hide()

        # Proporciones iniciales: [controles] [preview]
        # (el panel de Herramientas GIS ya no forma parte del layout).
        splitter_main.setSizes([sc(320), sc(980)])
        # NOTA: se eliminó la segunda llamada splitter_main.setSizes([300, 960])
        # que pisaba la proporción de 3 paneles fijada arriba con sc(...).

    # Inicialización de controles de polígonos
    def _init_polygon_controls(self):
        """Crea el selector de polígonos.

        • Lotización (): árbol jerárquico Manzana ▸ Lotes (cascada).
        • Resto de módulos: lista plana de checkboxes (comportamiento clásico).
        """
        if self._has_lote_tree:
            self._init_polygon_tree()
        else:
            self._init_polygon_flat_list()

    def _init_polygon_flat_list(self):
        """Crea un checkbox por cada polígono detectado (comportamiento
        clásico para «Polígonos desde Excel»)."""
        colors_edge = ["#3B82F6", "#10B981", "#8B5CF6", "#F59E0B", "#06B6D4",
                       "#EF4444", "#84CC16", "#F97316", "#EC4899", "#14B8A6"]
        # Limpiar
        while self._poly_chk_lay.count():
            item = self._poly_chk_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._poly_checkboxes = []

        for i, pts in enumerate(self._polygons_data):
            letter = _poly_letter(i + 1)
            color  = colors_edge[i % len(colors_edge)]
            n_v    = len(pts)
            chk = QCheckBox(f" Polígono {i+1}  [{letter}]  —  {n_v} vértices")
            chk.setChecked(True)
            chk.setStyleSheet(
                f"color: {color}; font-size: 9pt; font-weight: 600; padding: 2px 0;"
            )
            self._poly_visible[i] = True
            idx_cap = i
            chk.stateChanged.connect(
                lambda state, idx=idx_cap: self._toggle_poly(idx, state)
            )
            self._poly_chk_lay.addWidget(chk)
            self._poly_checkboxes.append(chk)
        self._poly_chk_lay.addStretch()

    # árbol jerárquico Manzana ▸ Lotes
    def _init_polygon_tree(self):
        """Construye el árbol en cascada Manzana ▸ Lotes para lotizaciones.

        Comportamiento:
          • Cada manzana se puede expandir/contraer.
          • Al desmarcar una manzana se desmarcan todos sus lotes; al marcarla
            se vuelven a mostrar (cascada padre→hijos).
          • Cada lote puede activarse/desactivarse individualmente.
        La visibilidad efectiva se mantiene en self._poly_visible[idx_global],
        que es lo que consume _refresh_preview (sin tocar el filtro existente).
        """
        # Vaciar el layout del scroll y colocar dentro un QTreeWidget.
        while self._poly_chk_lay.count():
            item = self._poly_chk_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._poly_checkboxes = []      # se mantiene por compatibilidad
        self._mz_tree_items = {}        # manzana -> QTreeWidgetItem
        self._lote_tree_items = {}      # idx_global -> QTreeWidgetItem

        tree = QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setIndentation(sc(14))
        tree.setAnimated(True)
        tree.setStyleSheet(
            f"QTreeWidget {{ background: {C['input']}; border: none;"
            f" color: {C['text']}; font-size: 9pt; outline: 0; }}"
            f"QTreeWidget::item {{ padding: 3px 2px; }}"
        )
        self._poly_tree = tree

        # Agrupar índices GLOBALES por manzana, preservando el ORDEN del Excel.
        orden_mz = []
        grupos: dict = {}
        for idx, meta in enumerate(self._lote_meta):
            if not meta:
                continue
            mz = str(meta.get("manzana", "")).strip() or "—"
            if mz not in grupos:
                grupos[mz] = []
                orden_mz.append(mz)
            grupos[mz].append(idx)

        # Marca de reentrada para no disparar la cascada durante cambios
        # programáticos.
        self._tree_guard = False

        for mz in orden_mz:
            idxs = grupos[mz]
            # Color de la manzana (tomado del primer lote del grupo).
            edge = self._lote_meta[idxs[0]].get("mz_color_edge", C['accent'])
            mz_item = QTreeWidgetItem(tree)
            mz_item.setText(0, f"🟦 Manzana {mz}   ({len(idxs)})")
            mz_item.setFlags(mz_item.flags()
                             | Qt.ItemFlag.ItemIsUserCheckable)
            mz_item.setCheckState(0, Qt.CheckState.Checked)
            mz_item.setForeground(0, QBrush(QColor(edge)))
            f = mz_item.font(0)
            f.setBold(True)
            mz_item.setFont(0, f)
            mz_item.setData(0, Qt.ItemDataRole.UserRole, ("mz", mz))
            mz_item.setExpanded(True)
            self._mz_tree_items[mz] = mz_item

            for idx in idxs:
                meta = self._lote_meta[idx]
                ln = meta.get("lote_num")
                ln_txt = str(ln) if ln is not None else "?"
                lote_item = QTreeWidgetItem(mz_item)
                lote_item.setText(0, f"Lote {ln_txt}")
                lote_item.setFlags(lote_item.flags()
                                   | Qt.ItemFlag.ItemIsUserCheckable)
                lote_item.setCheckState(0, Qt.CheckState.Checked)
                lote_item.setForeground(0, QBrush(QColor(edge)))
                lote_item.setData(0, Qt.ItemDataRole.UserRole, ("lote", idx))
                self._poly_visible[idx] = True
                self._lote_tree_items[idx] = lote_item

        tree.itemChanged.connect(self._on_tree_item_changed)
        # doble clic sobre un lote sin Manzana/Lote abre el
        # asistente para completarlos también desde la Visualización GIS.
        tree.itemDoubleClicked.connect(self._on_lote_tree_double_clicked)
        self._lote_tree_widget = tree
        self._poly_chk_lay.addWidget(tree)

    def _propagar_manzana_a_lotes(self, item, checked):
        """Al marcar o desmarcar una manzana, replica el estado en sus lotes."""
        for j in range(item.childCount()):
            child = item.child(j)
            child.setCheckState(
                0, Qt.CheckState.Checked if checked
                else Qt.CheckState.Unchecked)
            cd = child.data(0, Qt.ItemDataRole.UserRole)
            if cd and cd[0] == "lote":
                self._poly_visible[cd[1]] = checked

    @staticmethod
    def _sincronizar_estado_manzana(parent):
        """Ajusta el tri-estado de la manzana según sus lotes marcados."""
        if parent is None:
            return
        total = parent.childCount()
        marcados = sum(
            1 for j in range(total)
            if parent.child(j).checkState(0) == Qt.CheckState.Checked)
        if marcados == 0:
            parent.setCheckState(0, Qt.CheckState.Unchecked)
        elif marcados == total:
            parent.setCheckState(0, Qt.CheckState.Checked)
        else:
            parent.setCheckState(0, Qt.CheckState.PartiallyChecked)

    def _on_tree_item_changed(self, item, column):
        """Aplica la cascada Manzana→Lotes y actualiza la visibilidad."""
        if getattr(self, "_tree_guard", False):
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, ref = data
        checked = (item.checkState(0) == Qt.CheckState.Checked)

        self._tree_guard = True
        try:
            if kind == "mz":
                self._propagar_manzana_a_lotes(item, checked)
            else:
                self._poly_visible[ref] = checked
                self._sincronizar_estado_manzana(item.parent())
        finally:
            self._tree_guard = False

        self._refresh_preview()
        self._refresh_resumen()

    # asignar Manzana/Lote desde la Visualización GIS
    def set_mz_lote_callback(self, cb):
        """Registra un callback que el panel usa para persistir la asignación
        de Manzana/Lote (en la app y en el Excel). Firma esperada:
        ``cb(idx_global, nueva_manzana, nuevo_lote) -> bool`` (True si se
        aplicó correctamente)."""
        self._mz_lote_callback = cb

    def _manzanas_conocidas(self):
        """Devuelve la lista de nombres de manzana ya registrados, sin repetir."""
        manzanas = []
        for m in self._lote_meta:
            mz = str(m.get("manzana", "") or "").strip()
            if mz and mz not in manzanas:
                manzanas.append(mz)
        return manzanas

    def _aplicar_mz_lote(self, item, meta, idx, nueva_mz, nuevo_lote):
        """Persiste la asignación de Manzana/Lote y actualiza el árbol."""
        cb = getattr(self, "_mz_lote_callback", None)
        if callable(cb):
            try:
                cb(idx, nueva_mz, nuevo_lote)
            except Exception:
                pass
        meta["manzana"] = nueva_mz
        meta["lote_num"] = nuevo_lote
        ln_txt = str(nuevo_lote) if nuevo_lote is not None else "?"
        item.setText(0, f"Lote {ln_txt}")
        self._refresh_resumen()

    def _on_lote_tree_double_clicked(self, item, column):
        """Abre el asistente de Manzana/Lote para el lote pulsado."""
        if item is None:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data or data[0] != "lote":
            return
        idx = data[1]
        meta = self._lote_meta[idx] if 0 <= idx < len(self._lote_meta) else None
        if meta is None:
            return
        mz_actual = str(meta.get("manzana", "") or "").strip()
        lote_actual = meta.get("lote_num", None)
        try:
            from dialogs.asignar_mz_lote_dialog import pedir_mz_lote
        except Exception:
            return
        res = pedir_mz_lote(
            self,
            manzana=mz_actual,
            lote=lote_actual,
            manzanas_existentes=self._manzanas_conocidas(),
            titulo_registro=f"Lote {lote_actual if lote_actual is not None else '?'} "
                            f"(Manzana {mz_actual or '—'})",
        )
        if res is not None:
            nueva_mz, nuevo_lote = res
            self._aplicar_mz_lote(item, meta, idx, nueva_mz, nuevo_lote)

    def _toggle_poly(self, idx: int, state):
        # Sincronización del estado del checkbox
        # stateChanged emite un entero/enum de Qt (Unchecked=0, Partially=1,
        # Checked=2). bool(enum) es frágil entre versiones de PySide6, así que
        # comparamos explícitamente contra Qt.CheckState.Checked.value.
        try:
            checked = (int(state) == Qt.CheckState.Checked.value)
        except Exception:
            checked = bool(state)
        self._poly_visible[idx] = checked
        self._refresh_preview()
        self._refresh_resumen()

    def _select_all_polys(self):
        if getattr(self, "_has_lote_tree", False):
            self._set_all_tree(True)
            return
        for chk in self._poly_checkboxes:
            chk.setChecked(True)

    def _select_no_polys(self):
        if getattr(self, "_has_lote_tree", False):
            self._set_all_tree(False)
            return
        for chk in self._poly_checkboxes:
            chk.setChecked(False)

    def _set_all_tree(self, checked: bool):
        """marca/desmarca TODAS las manzanas (y en cascada sus lotes)
        en el árbol, con un único refresco final."""
        tree = getattr(self, "_poly_tree", None)
        if tree is None:
            return
        self._tree_guard = True
        try:
            st = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            for mz, mz_item in self._mz_tree_items.items():
                mz_item.setCheckState(0, st)
                for j in range(mz_item.childCount()):
                    child = mz_item.child(j)
                    child.setCheckState(0, st)
                    cd = child.data(0, Qt.ItemDataRole.UserRole)
                    if cd and cd[0] == "lote":
                        self._poly_visible[cd[1]] = checked
        finally:
            self._tree_guard = False
        self._refresh_preview()
        self._refresh_resumen()

    # Refresco de previsualización matplotlib
    def _refresh_preview(self):
        if not self.preview_panel:
            return
        # Sincronizar opciones de anotación
        self.preview_panel._show_cotas   = self.chk_cotas.isChecked()
        self.preview_panel._show_areas   = self.chk_areas.isChecked()
        self.preview_panel._show_perims  = self.chk_perims.isChecked()
        self.preview_panel._show_legend  = self.chk_legend.isChecked()
        self.preview_panel._font_size    = self.spin_font.value()
        self.preview_panel._line_width   = self.spin_lw.value()
        self.preview_panel._alpha        = self.spin_alpha.value()
        self.preview_panel._dpi          = self.spin_dpi.value()
        self.preview_panel._cmap_idx     = self.combo_cmap.currentIndex()
        # Los checkboxes de vértices y numeración se manejan desde el preview panel mismo
        # Pero podemos forzar la sincronización:
        self.preview_panel.chk_verts.setChecked(self.chk_verts.isChecked())
        self.preview_panel.chk_nums.setChecked(self.chk_nums.isChecked())
       
        # Recargar polígonos conservando el zoom/pan actual si está activo.
        # además de la geometría visible, se construye la
        # lista PARALELA de metadatos (meta de cada polígono visible) para que
        # el panel pinte color/número por manzana. Para módulos sin lotización
        # esta lista queda vacía y el render es el clásico.
        visible = []
        visible_meta = []
        for i, pts in enumerate(self._polygons_data):
            if not self._poly_visible.get(i, True):
                continue
            visible.append(pts)
            if self._has_lote_tree:
                m = self._lote_meta[i] if i < len(self._lote_meta) else None
                visible_meta.append(m)
        meta_arg = visible_meta if self._has_lote_tree else []

        if getattr(self.preview_panel, "_zoom_active", False):
            self.preview_panel.update_annotations_keep_zoom(visible, meta_arg)
        elif not visible:
            # Sin polígonos visibles y sin zoom: usar también la ruta que
            # limpia el lienzo (load_polygons/_refresh retornan temprano si la
            # lista está vacía y dejarían el dibujo anterior visible).
            self.preview_panel.update_annotations_keep_zoom(visible, meta_arg)
        else:
            self.preview_panel.load_polygons(visible, meta_arg)

    # Resumen en vivo
    _COLORES_BORDE = ["#3B82F6", "#10B981", "#8B5CF6", "#F59E0B", "#06B6D4",
                      "#EF4444", "#84CC16", "#F97316", "#EC4899", "#14B8A6"]

    def _limpiar_resumen(self):
        """Vacía el panel de resumen antes de reconstruirlo."""
        while self._resumen_lay_inner.count():
            item = self._resumen_lay_inner.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _mk_stat(self, label, value, color=None):
        """Crea un bloque etiqueta-valor para el encabezado del resumen."""
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(2)
        l.setContentsMargins(4, 4, 4, 4)
        lb = QLabel(label)
        lb.setStyleSheet(f"color: {C['text_muted']}; font-size: 7.5pt; text-transform: uppercase;")
        vb = QLabel(str(value))
        vb.setStyleSheet(
            f"color: {color or C['text']}; font-size: 11pt; font-weight: 800;"
        )
        l.addWidget(lb)
        l.addWidget(vb)
        return w

    def _resumen_encabezado(self, visible_count):
        """Agrega la tarjeta con los totales de polígonos y visibles."""
        hdr_card = QFrame()
        hdr_card.setStyleSheet(
            f"QFrame {{ background: {C['panel2']}; border: 1px solid {C['accent']};"
            f" border-left: 4px solid {C['accent']}; border-radius: 8px; padding: 4px; }}"
        )
        hdr_grid = QGridLayout(hdr_card)
        hdr_grid.setSpacing(6)
        hdr_grid.setContentsMargins(12, 8, 12, 8)
        hdr_grid.addWidget(self._mk_stat("Polígonos totales", len(self._polygons_data), C['accent']), 0, 0)
        hdr_grid.addWidget(self._mk_stat("Visibles", visible_count, C['accent2']), 0, 1)
        self._resumen_lay_inner.addWidget(hdr_card)

    def _color_tarjeta(self, i):
        """Color de borde de la tarjeta i: por manzana en lotización,
        si no, cíclico clásico."""
        colores = self._COLORES_BORDE
        if self._has_lote_tree and i < len(self._lote_meta):
            meta = self._lote_meta[i]
            if meta:
                return meta.get("mz_color_edge", colores[i % len(colores)])
        return colores[i % len(colores)]

    @staticmethod
    def _metricas_poligono(pts):
        """Calcula área, perímetro y validez del polígono."""
        from shapely.geometry import Polygon as ShapelyPoly
        try:
            poly_sh = ShapelyPoly(pts)
            return poly_sh.area, poly_sh.length, poly_sh.is_valid
        except Exception:
            return 0.0, 0.0, False

    @staticmethod
    def _lados_poligono(pts):
        """Devuelve la longitud de cada lado del polígono."""
        sides = []
        for j in range(len(pts)):
            p1 = pts[j]
            p2 = pts[(j + 1) % len(pts)]
            dx = p2[0] - p1[0]
            dy = p2[1] - p1[1]
            sides.append(math.sqrt(dx * dx + dy * dy))
        return sides

    def _mk_metric(self, label, value, unit="", color=None):
        """Crea un bloque de métrica para la tarjeta de un polígono."""
        w = QWidget()
        w.setStyleSheet(
            f"background: {C['panel2']}; border-radius: 6px; padding: 2px;"
        )
        l = QVBoxLayout(w)
        l.setSpacing(1)
        l.setContentsMargins(8, 5, 8, 5)
        lb = QLabel(label)
        lb.setStyleSheet(
            f"color: {C['text_muted']}; font-size: 7.5pt; background: transparent;"
        )
        vb = QLabel(f"{value}  {unit}")
        vb.setStyleSheet(
            f"color: {color or C['text']}; font-weight: 700;"
            " font-size: 9.5pt; background: transparent;"
        )
        l.addWidget(lb)
        l.addWidget(vb)
        return w

    def _fila_titulo_tarjeta(self, titulo, color, visible, valid):
        """Construye la fila de título de la tarjeta con sus insignias."""
        title_row = QHBoxLayout()
        t_icon = QLabel(titulo)
        t_icon.setStyleSheet(
            f"color: {color}; font-size: 10.5pt; font-weight: 800;"
        )
        vis_badge = QLabel("● Visible" if visible else "○ Oculto")
        vis_badge.setStyleSheet(
            f"color: {C['success'] if visible else C['text_muted']};"
            " font-size: 8pt; font-weight: 700; padding: 2px 6px;"
            f" background: {C['panel2']}; border-radius: 8px;"
        )
        valid_badge = QLabel("✔ Válido" if valid else "⚠ Inválido")
        valid_badge.setStyleSheet(
            f"color: {C['success'] if valid else C['danger']};"
            " font-size: 8pt; font-weight: 700;"
        )
        title_row.addWidget(t_icon)
        title_row.addStretch()
        title_row.addWidget(valid_badge)
        title_row.addSpacing(8)
        title_row.addWidget(vis_badge)
        return title_row

    def _grid_metricas(self, n_v, area, perim, sides):
        """Construye la grilla de métricas de la tarjeta."""
        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(6)
        metrics_grid.addWidget(self._mk_metric("Vértices", n_v, "", C['accent']), 0, 0)
        metrics_grid.addWidget(self._mk_metric("Área (m²)", f"{area:,.4f}", "m²", C['accent2']), 0, 1)
        metrics_grid.addWidget(self._mk_metric("Área (ha)", f"{area/10000:,.6f}", "ha", C['accent2']), 0, 2)
        metrics_grid.addWidget(self._mk_metric("Perímetro", f"{perim:,.4f}", "m", C['accent3']), 1, 0)
        if sides:
            metrics_grid.addWidget(self._mk_metric("Lado mín.", f"{min(sides):,.4f}", "m", C['warn']), 1, 1)
            metrics_grid.addWidget(self._mk_metric("Lado máx.", f"{max(sides):,.4f}", "m", C['warn']), 1, 2)
        return metrics_grid

    def _agregar_cotas(self, card_lay, sides, letter, color):
        """Agrega a la tarjeta la lista de cotas de cada lado."""
        sep_line = QFrame()
        sep_line.setFrameShape(QFrame.Shape.HLine)
        sep_line.setStyleSheet(f"color: {C['border']};")
        card_lay.addWidget(sep_line)
        cotas_lbl = QLabel("📏  Cotas de lados:")
        cotas_lbl.setStyleSheet(
            f"color: {C['text_dim']}; font-size: 8pt; font-weight: 700;"
        )
        card_lay.addWidget(cotas_lbl)
        cotas_row = QHBoxLayout()
        cotas_row.setSpacing(4)
        for j, side_len in enumerate(sides):
            side_lbl = QLabel(f"{letter}{j+1}: {side_len:.3f}m")
            side_lbl.setStyleSheet(
                f"background: {C['input']}; color: {color}; font-size: 8pt;"
                " font-weight: 600; padding: 2px 6px; border-radius: 4px;"
                f" border: 1px solid {C['border']};"
            )
            cotas_row.addWidget(side_lbl)
        cotas_row.addStretch()
        card_lay.addLayout(cotas_row)

    def _add_poly_card(self, i, pts, titulo=None):
        """Construye y agrega la tarjeta de detalle del polígono i.
        Devuelve (area, perim, n_v, visible) para acumular totales."""
        visible = self._poly_visible.get(i, True)
        letter  = _poly_letter(i + 1)
        color   = self._color_tarjeta(i)
        n_v     = len(pts)
        area, perim, valid = self._metricas_poligono(pts)
        sides = self._lados_poligono(pts)

        card = QFrame()
        opacity = "1.0" if visible else "0.4"
        card.setStyleSheet(
            f"QFrame {{ background: {C['panel']}; border: 1px solid {C['border']};"
            f" border-left: 4px solid {color}; border-radius: 8px;"
            f" opacity: {opacity}; }}"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setSpacing(6)
        card_lay.setContentsMargins(12, 8, 12, 8)
        card_lay.addLayout(self._fila_titulo_tarjeta(
            titulo or f"⬡  Polígono {i+1}  [{letter}]", color, visible, valid))
        card_lay.addLayout(self._grid_metricas(n_v, area, perim, sides))
        if self.chk_cotas.isChecked():
            self._agregar_cotas(card_lay, sides, letter, color)

        self._resumen_lay_inner.addWidget(card)
        return area, perim, n_v, visible

    def _mz_header(self, mz, edge, n_lotes):
        """Encabezado de grupo de Manzana, con el color de la manzana."""
        head = QFrame()
        head.setStyleSheet(
            f"QFrame {{ background: {C['panel2']};"
            f" border: 1px solid {edge}; border-left: 5px solid {edge};"
            f" border-radius: 8px; padding: 2px; }}"
        )
        hl = QHBoxLayout(head)
        hl.setContentsMargins(12, 7, 12, 7)
        lbl = QLabel(f"🟦  Manzana {mz}")
        lbl.setStyleSheet(
            f"color: {edge}; font-size: 11pt; font-weight: 900;"
            " background: transparent;"
        )
        cnt = QLabel(f"{n_lotes} lote(s)")
        cnt.setStyleSheet(
            f"color: {C['text_muted']}; font-size: 8.5pt; font-weight: 700;"
            " background: transparent;"
        )
        hl.addWidget(lbl)
        hl.addStretch()
        hl.addWidget(cnt)
        self._resumen_lay_inner.addWidget(head)

    def _agrupar_por_manzana(self):
        """Agrupa los índices de polígonos por manzana, en orden de aparición.
        Devuelve (orden_mz, grupos, sin_meta)."""
        orden_mz = []
        grupos: dict = {}
        sin_meta = []
        for i in range(len(self._polygons_data)):
            meta = self._lote_meta[i] if i < len(self._lote_meta) else None
            if not meta:
                sin_meta.append(i)
                continue
            mz = str(meta.get("manzana", "")).strip() or "—"
            if mz not in grupos:
                grupos[mz] = []
                orden_mz.append(mz)
            grupos[mz].append(i)
        return orden_mz, grupos, sin_meta

    def _sumar_si_visible(self, totales, resultado):
        """Acumula área, perímetro y vértices cuando la tarjeta es visible."""
        a, p, nv, vis = resultado
        if vis:
            totales[0] += a
            totales[1] += p
            totales[2] += nv

    def _tarjetas_lotizacion(self, totales):
        """Genera las tarjetas agrupadas Manzana ▸ Lotes (modo lotización).
        El orden replica el del árbol y el Excel; la matriz va al final."""
        orden_mz, grupos, sin_meta = self._agrupar_por_manzana()
        for mz in orden_mz:
            idxs = grupos[mz]
            self._mz_header(mz, self._color_tarjeta(idxs[0]), len(idxs))
            for i in idxs:
                meta = self._lote_meta[i]
                ln = meta.get("lote_num")
                ln_txt = str(ln) if ln is not None else "?"
                self._sumar_si_visible(totales, self._add_poly_card(
                    i, self._polygons_data[i],
                    titulo=f"⬡  Lote {ln_txt}   ·   Mz {mz}"))
        if sin_meta:
            self._mz_header("—", C['accent'], len(sin_meta))
            for i in sin_meta:
                self._sumar_si_visible(
                    totales, self._add_poly_card(i, self._polygons_data[i]))

    def _tarjetas_clasicas(self, totales):
        """Genera una tarjeta por polígono en secuencia (modo clásico)."""
        for i, pts in enumerate(self._polygons_data):
            self._sumar_si_visible(totales, self._add_poly_card(i, pts))

    def _tot_item(self, label, value):
        """Crea un bloque etiqueta-valor para la tarjeta de totales."""
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(1)
        l.setContentsMargins(6, 4, 6, 4)
        lb = QLabel(label)
        lb.setStyleSheet(f"color: {C['text_muted']}; font-size: 7.5pt;")
        vb = QLabel(value)
        vb.setStyleSheet(f"color: {C['text']}; font-weight: 700; font-size: 10pt;")
        l.addWidget(lb)
        l.addWidget(vb)
        return w

    def _tarjeta_totales(self, visible_count, totales):
        """Agrega la tarjeta final con los totales de los polígonos visibles."""
        total_area, total_perim, total_verts = totales
        total_card = QFrame()
        total_card.setStyleSheet(
            f"QFrame {{ background: {C['panel2']}; border: 1.5px solid {C['accent2']};"
            f" border-radius: 8px; padding: 4px; }}"
        )
        tot_lay = QGridLayout(total_card)
        tot_lay.setSpacing(8)
        tot_lay.setContentsMargins(14, 10, 14, 10)
        t_lbl = QLabel("📊  TOTALES (polígonos visibles)")
        t_lbl.setStyleSheet(
            f"color: {C['accent2']}; font-weight: 800; font-size: 10pt; grid-column: span 3;"
        )
        tot_lay.addWidget(t_lbl, 0, 0, 1, 3)
        tot_lay.addWidget(self._tot_item("Polígonos visibles", str(visible_count)), 1, 0)
        tot_lay.addWidget(self._tot_item("Área total (m²)", f"{total_area:,.4f}"), 1, 1)
        tot_lay.addWidget(self._tot_item("Área total (ha)", f"{total_area/10000:,.6f}"), 1, 2)
        tot_lay.addWidget(self._tot_item("Perímetro total (m)", f"{total_perim:,.4f}"), 2, 0)
        tot_lay.addWidget(self._tot_item("Total vértices", str(total_verts)), 2, 1)
        self._resumen_lay_inner.addWidget(total_card)

    def _refresh_resumen(self):
        """Genera el panel de resumen detallado con datos de cada polígono."""
        self._limpiar_resumen()

        if not self._polygons_data:
            lbl = QLabel("⚠  Sin datos de polígonos. Genere los shapefiles primero.")
            lbl.setStyleSheet(f"color: {C['warn']}; font-size: 9pt; padding: 10px;")
            self._resumen_lay_inner.addWidget(lbl)
            return

        visible_count = sum(1 for v in self._poly_visible.values() if v)
        self._resumen_encabezado(visible_count)

        totales = [0.0, 0.0, 0]
        if self._has_lote_tree and self._lote_meta:
            self._tarjetas_lotizacion(totales)
        else:
            self._tarjetas_clasicas(totales)

        self._tarjeta_totales(visible_count, totales)
        self._resumen_lay_inner.addStretch()

    # Guardar PNG
    def _save_png(self):
        self.preview_panel._save_image()

    # Habilitar informe HTML tras generar shapefiles
    def set_report_ready(self, ready: bool):
        self._report_ready = ready
        self.btn_html.setEnabled(ready)

    # Actualizar datos desde el panel principal
    def update_report_data(self, data: dict):
        self._report_data = data
        self._report_ready = bool(data)
        self.btn_html.setEnabled(self._report_ready)

    def apply_lote_meta(self, polygons_data: list, lote_meta: list):
        """reinyecta geometría + metadatos de lotización en
        una ventana YA abierta (p. ej. al regenerar) y reconstruye el árbol
        Manzana ▸ Lotes y el gráfico coloreado por manzana."""
        self._polygons_data = polygons_data or []
        self._lote_meta = list(lote_meta) if lote_meta else []
        self._has_lote_tree = bool(self._lote_meta)
        self._poly_visible = {}
        try:
            self._init_polygon_controls()
            self._refresh_preview()
            self._refresh_resumen()
        except Exception:
            pass

    # Generar informe HTML
    def _generar_informe(self):
        if not self._report_data:
            StyledMessageBox.information(self, "Sin datos",
                "Primero genere los shapefiles para tener datos de informe.")
            return
        preview_b64 = ""
        try:
            preview_b64 = self.preview_panel.get_image_base64()
        except Exception:
            preview_b64 = ""
        html = ReportGenerator.generate(self._report_data, preview_b64)
        path = ReportGenerator.save_and_open(html, self)
        if path:
            StyledMessageBox.information(self, "✅  Informe generado",
                f"Informe HTML guardado y abierto:\n{path}")
            
            
    def update_theme(self):
        """Actualiza el tema de la previsualización."""
        self.setStyleSheet(build_stylesheet(C))
        if hasattr(self, 'preview_panel'):
            self.preview_panel.update_theme()
        #if hasattr(self, 'gis_tools'):

    # Integración con GisToolsPanel
    def set_gis_polygons(self, rings: list, names=None):
        """Carga/actualiza las geometrías en el panel de herramientas GIS."""
        if hasattr(self, "gis_tools"):
            self.gis_tools.set_polygons(rings, names)

    def set_gis_validation(self, results: list):
        """Inyecta resultados de validación calculados por el worker."""
        if hasattr(self, "gis_tools"):
            self.gis_tools.set_validation_results(results)

    def _on_gis_highlight_row(self, excel_row: int):
        """Reenvía la petición de resaltar fila Excel al panel padre."""
        parent = self.parent()
        if parent is not None and hasattr(parent, "highlight_excel_row"):
            parent.highlight_excel_row(excel_row)

    def _on_gis_layers_updated(self, layers: list):
        """Las capas importadas cambiaron — el panel ya redibuja sobre el
        preview; aquí solo se podría actualizar el resumen si hiciera falta."""
        pass

    def _on_gis_log(self, msg: str, level: str):
        """Registra mensajes del panel GIS (silencioso si no hay log)."""
        # La ventana no tiene log propio; se ignora de forma segura.
        pass


    def toggle_fullscreen_graph(self):
        """Alterna el modo pantalla completa del gráfico.
        - Normal: Anotaciones en Mapa está en el panel izquierdo (grp_anot).
        - Pantalla completa: grp_anot se oculta con el left_panel; el dock
          flotante sobre el canvas toma el control con los mismos checkboxes.
        """
        if not hasattr(self, '_fullscreen_graph'):
            self._fullscreen_graph = False

        chks = [self.chk_verts, self.chk_nums, self.chk_cotas,
                self.chk_areas, self.chk_perims, self.chk_legend]

        if self._fullscreen_graph:
            # Salir de pantalla completa
            # 1. Ocultar dock flotante
            self.annot_dock.setVisible(False)
            self.btn_show_dock.setVisible(False)
            # 2. Devolver checkboxes al grp_anot del left_panel
            anot_lay = self.grp_anot.layout()
            for chk in chks:
                anot_lay.addWidget(chk)
                chk.setStyleSheet(f"color: {C['text']}; font-size: 9pt;")
            # 3. Restaurar paneles
            self.left_panel.setVisible(True)
            self.resumen_widget.setVisible(True)
            if hasattr(self, 'splitter_v'):
                self.splitter_v.setSizes([600, 200])
            self.showNormal()
            self._fullscreen_graph = False
            self.btn_fullscreen.setText("⛶  Pantalla completa")
        else:
            # Entrar en pantalla completa
            # 1. Mover checkboxes al dock flotante
            dock_lay = self.annot_dock.layout()
            for chk in chks:
                dock_lay.addWidget(chk)
                chk.setStyleSheet(f"color: {C['text']}; font-size: 9pt;")
            # 2. Mostrar dock flotante
            self.annot_dock.setVisible(True)
            self.btn_show_dock.setVisible(False)
            self.btn_collapse_dock.setText("◀")
            # 3. Ocultar paneles laterales
            self.left_panel.setVisible(False)
            self.resumen_widget.setVisible(False)
            if hasattr(self, 'splitter_v'):
                self.splitter_v.setSizes([1, 0])
            self.showFullScreen()
            self._fullscreen_graph = True
            self.btn_fullscreen.setText("⊠  Minimizar vista")

        # Reposicionar dock y resize canvas
        QTimer.singleShot(120, self._reposition_dock)
        QTimer.singleShot(100, self._force_canvas_resize)

    def _toggle_annot_dock(self):
        """Colapsa o expande el panel flotante de Anotaciones en Mapa."""
        if self.annot_dock.isVisible():
            self.annot_dock.setVisible(False)
            self.btn_show_dock.setVisible(True)
            self.btn_collapse_dock.setText("▶")
        else:
            self.annot_dock.setVisible(True)
            self.btn_show_dock.setVisible(False)
            self.btn_collapse_dock.setText("◀")
        self._reposition_dock()

    def _reposition_dock(self):
        """Posiciona el dock y el botón de mostrar en el canvas_container."""
        if not hasattr(self, 'annot_dock'):
            return
        # Buscar canvas_container (padre del annot_dock)
        cont = self.annot_dock.parent()
        if cont is None:
            return
        h = cont.height()
        if self.annot_dock.isVisible():
            dock_h = min(self.annot_dock.sizeHint().height(), h - 20)
            self.annot_dock.resize(220, max(dock_h, 200))
            # Centrado verticalmente en la izquierda del canvas
            top = max(10, (h - self.annot_dock.height()) // 2)
            self.annot_dock.move(8, top)
            self.annot_dock.raise_()
        if self.btn_show_dock.isVisible():
            btn_h = self.btn_show_dock.height()
            self.btn_show_dock.move(0, max(10, (h - btn_h) // 2))
            self.btn_show_dock.raise_()

    def _on_canvas_container_resize(self, event):
        """Reposiciona el dock al cambiar el tamaño del contenedor."""
        QTimer.singleShot(30, self._reposition_dock)
        # llamar resizeEvent original del widget base
        QWidget.resizeEvent(self.annot_dock.parent(), event)

    

    def _force_canvas_resize(self):
        """Fuerza el redimensionamiento completo del canvas y su contenido."""
        if not hasattr(self, 'preview_panel'):
            return
        pp = self.preview_panel
        if not hasattr(pp, 'canvas') or not hasattr(pp, 'figure'):
            return
        canvas = pp.canvas
        # Procesar eventos pendientes para que Qt actualice geometría real
        QApplication.processEvents()
        w = canvas.width()
        h = canvas.height()
        if w > 10 and h > 10:
            dpi = pp.figure.dpi
            pp.figure.set_size_inches(w / dpi, h / dpi, forward=False)
            if pp._polygons_data:
                pp._refresh()
            else:
                pp.figure.tight_layout()
                canvas.draw_idle()


    def resizeEvent(self, event):
        """Actualiza el canvas cuando se redimensiona la ventana."""
        super().resizeEvent(event)
        QTimer.singleShot(150, self._force_canvas_resize)
        QTimer.singleShot(160, self._reposition_dock)


    def keyPressEvent(self, event):
        """Manejar tecla Escape para salir del modo pantalla completa del gráfico."""
        if event.key() == Qt.Key_Escape and hasattr(self, '_fullscreen_graph') and self._fullscreen_graph:
            self.toggle_fullscreen_graph()
        else:
            super().keyPressEvent(event)
            