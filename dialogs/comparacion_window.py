# -*- coding: utf-8 -*-
"""
dialogs/comparacion_window.py
Ventana emergente de COMPARACIÓN: muestra lado a lado el gráfico
ANTES (con errores) y DESPUÉS (corregido).
"""
from __future__ import annotations
from typing import List, Tuple
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QFrame, QSplitter, QDialogButtonBox)
from PySide6.QtGui import QCursor
from config.colors import C

# Etiquetas de las verificaciones mostradas en la tabla comparativa.
_LBL_ORIENTACION = "Orientación"
_LBL_AUTOINTERSEC = "Auto-intersec."
_LBL_SUPERPOSICION = "Superposición"
try:
    from core.scaling import sc, scf
except Exception:
    def sc(x): return int(x)
    def scf(x): return float(x)


class VentanaComparacion(QDialog):
    """Ventana emergente que compara polígonos originales vs corregidos."""

    def __init__(self, parent=None,
                 rings_original: List[List[Tuple[float,float]]] = None,
                 rings_corrected: List[List[Tuple[float,float]]] = None,
                 validation_results: list = None,
                 names: List[str] = None):
        super().__init__(parent)
        self._orig    = rings_original or []
        self._corr    = rings_corrected or []
        self._val     = validation_results or []
        self._names   = names or [f"Polígono {i+1}" for i in range(len(self._orig))]
        self.setWindowTitle("🔍  Comparación: Con errores  vs  Corregido")
        self.setMinimumSize(sc(1100), sc(650))
        self.resize(sc(1280), sc(750))
        self.setStyleSheet(f"QDialog {{background:{C.get('bg','#0F1923')};}}")
        # Permitir maximizar, minimizar y redimensionar
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowMinimizeButtonHint
        )
        self.setSizeGripEnabled(True)
        # (módulo de Observación más dinámico)
        # Sincronización de vistas: al hacer zoom o pan en un mapa, el otro
        # replica el encuadre (activable con el botón «🔗 Sincronizar»).
        self._sync_views = True
        self._axes: list = []        # [ax_original, ax_corregido]
        self._canvases: list = []    # [canvas_original, canvas_corregido]
        self._sync_guard = False     # evita bucles de retroalimentación
        self._build()

    def _build(self):
        v = QVBoxLayout(self)
        v.setContentsMargins(sc(12), sc(10), sc(12), sc(10))
        v.setSpacing(sc(8))

        # Header
        hdr = QFrame()
        hdr.setStyleSheet(f"background:{C.get('panel','#1A2535')}; border-radius:{sc(6)}px; border:1px solid {C.get('border','#2D3F55')};")
        hh = QHBoxLayout(hdr)
        hh.setContentsMargins(sc(14), sc(8), sc(14), sc(8))
        lbl_t = QLabel("🔍  Comparación visual: errores vs correcciones")
        lbl_t.setStyleSheet(f"color:{C.get('accent','#3B82F6')}; font-weight:800; font-size:{scf(11)}pt;")
        n_err   = sum(1 for r in self._val if not r.get("valid_final",True))
        lbl_inf = QLabel(f"  {len(self._orig)} polígono(s)  ·  {n_err} con observaciones")
        lbl_inf.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; font-size:{scf(9)}pt;")
        hh.addWidget(lbl_t); hh.addWidget(lbl_inf); hh.addStretch()
        # Botón «Sincronizar vistas»: replica zoom/pan entre mapas.
        self._btn_sync = QPushButton("🔗  Sincronizar vistas")
        self._btn_sync.setCheckable(True)
        self._btn_sync.setChecked(True)
        self._btn_sync.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self._btn_sync.setToolTip(
            "Cuando está activo, el zoom y el desplazamiento aplicados en un\n"
            "mapa se replican automáticamente en el otro, facilitando la\n"
            "comparación punto a punto de las observaciones.")
        self._btn_sync.setStyleSheet(
            f"QPushButton {{background:{C.get('panel2','#1E2D40')};"
            f" color:{C.get('text','#F1F5F9')};"
            f" border:1px solid {C.get('border','#2D3F55')};"
            f" border-radius:{sc(5)}px; padding:{sc(4)}px {sc(12)}px;"
            f" font-weight:700;}}"
            f"QPushButton:checked {{background:{C.get('accent','#3B82F6')};"
            f" color:white; border:1px solid {C.get('accent','#3B82F6')};}}")
        self._btn_sync.toggled.connect(
            lambda on: setattr(self, "_sync_views", bool(on)))
        hh.addWidget(self._btn_sync)
        v.addWidget(hdr)

        # Etiquetas de panel
        lab_row = QHBoxLayout()
        def _panel_lbl(text, color):
            f = QFrame()
            f.setStyleSheet(f"background:{C.get('panel2','#1E2D40')}; border-radius:{sc(5)}px; border-left:4px solid {color};")
            lh = QHBoxLayout(f); lh.setContentsMargins(sc(10),sc(5),sc(10),sc(5))
            l = QLabel(text)
            l.setStyleSheet(f"color:{color}; font-weight:700; font-size:{scf(10)}pt;")
            lh.addWidget(l); return f
        lab_row.addWidget(_panel_lbl("⚠  Original (con errores/observaciones)", "#EF4444"), stretch=1)
        lab_row.addSpacing(sc(8))
        lab_row.addWidget(_panel_lbl("✅  Corregido (listo para exportar)", "#10B981"), stretch=1)
        v.addLayout(lab_row)

        # Splitter con dos mapas
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(sc(4))

        self._canvas_orig = self._build_map_widget(self._orig, "original")
        self._canvas_corr = self._build_map_widget(self._corr, "corrected")
        split.addWidget(self._canvas_orig)
        split.addWidget(self._canvas_corr)
        split.setStretchFactor(0,1); split.setStretchFactor(1,1)
        v.addWidget(split, stretch=1)

        # Leyenda de errores
        if self._val:
            leyenda = self._build_error_legend()
            v.addWidget(leyenda)

        # Botones
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(self.accept)
        btn_close = bb.button(QDialogButtonBox.StandardButton.Close)
        btn_close.setText("  Cerrar  ")
        btn_close.setStyleSheet(f"QPushButton {{background:{C.get('accent','#3B82F6')}; color:white; border-radius:{sc(5)}px; padding:{sc(5)}px {sc(20)}px; font-weight:700;}} QPushButton:hover {{background:{C.get('btn_hover','#2563EB')};}}")
        bb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        v.addWidget(bb)

    # Construcción de cada canvas matplotlib
    def _crear_toolbar_mapa(self, canvas, frame):
        """Crea la barra de navegación del mapa con el estilo de la suite."""
        from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
        toolbar = NavigationToolbar(canvas, frame)
        toolbar.setStyleSheet(
            f"QToolBar {{background:{C.get('panel2','#1E2D40')};"
            f" border:none; border-bottom:1px solid {C.get('border','#2D3F55')};"
            f" padding:2px; spacing:2px;}}"
            f"QToolButton {{background:transparent;"
            f" color:{C.get('text','#F1F5F9')}; border:none;"
            f" padding:3px 6px; border-radius:3px;}}"
            f"QToolButton:hover {{background:{C.get('accent','#3B82F6')}; color:white;}}"
            f"QToolButton:checked {{background:{C.get('accent','#3B82F6')}; color:white;}}"
            f"QLabel {{color:{C.get('text_dim','#94A3B8')}; font-size:8pt;}}"
        )
        return toolbar

    def _conectar_zoom_rueda(self, ax, canvas):
        """Activa el zoom con la rueda del mouse centrado en el cursor."""
        def _on_scroll(event, _ax=ax, _canvas=canvas):
            if event.inaxes != _ax:
                return
            base_scale = 1.2
            xdata, ydata = event.xdata, event.ydata
            cur_xlim = _ax.get_xlim(); cur_ylim = _ax.get_ylim()
            scale = 1/base_scale if event.button == 'up' else base_scale
            new_w = (cur_xlim[1]-cur_xlim[0])*scale
            new_h = (cur_ylim[1]-cur_ylim[0])*scale
            relx = (cur_xlim[1]-xdata)/(cur_xlim[1]-cur_xlim[0])
            rely = (cur_ylim[1]-ydata)/(cur_ylim[1]-cur_ylim[0])
            _ax.set_xlim([xdata-new_w*(1-relx), xdata+new_w*relx])
            _ax.set_ylim([ydata-new_h*(1-rely), ydata+new_h*rely])
            self._propagate_view(_ax)
            _canvas.draw_idle()
        canvas.mpl_connect('scroll_event', _on_scroll)

    def _conectar_pan_arrastre(self, ax, canvas):
        """Activa el desplazamiento del mapa arrastrando con el botón izquierdo."""
        _drag = {"on": False, "x": None, "y": None}

        def _on_press(event, _ax=ax, _d=_drag):
            if event.button == 1 and event.inaxes == _ax:
                _d["on"] = True
                _d["x"], _d["y"] = event.xdata, event.ydata

        def _on_release(event, _d=_drag):
            _d["on"] = False

        def _on_motion(event, _ax=ax, _canvas=canvas, _d=_drag):
            if not _d["on"] or event.inaxes != _ax or _d["x"] is None:
                return
            dx = _d["x"] - event.xdata
            dy = _d["y"] - event.ydata
            cx0, cx1 = _ax.get_xlim(); cy0, cy1 = _ax.get_ylim()
            _ax.set_xlim(cx0 + dx, cx1 + dx)
            _ax.set_ylim(cy0 + dy, cy1 + dy)
            self._propagate_view(_ax)
            _canvas.draw_idle()

        canvas.mpl_connect('button_press_event', _on_press)
        canvas.mpl_connect('button_release_event', _on_release)
        canvas.mpl_connect('motion_notify_event', _on_motion)

    def _dibujar_anillo(self, ax, ring, indice, color, mode):
        """Dibuja un polígono con su relleno, vértices, nombre y errores."""
        base = ring[:-1] if (len(ring) > 1 and ring[0] == ring[-1]) else ring
        xs = [p[0] for p in ring]; ys = [p[1] for p in ring]
        ax.fill(xs, ys, alpha=0.30, color=color, zorder=2)
        ax.plot(xs, ys, color=color, linewidth=1.8, zorder=3)
        ax.scatter([p[0] for p in base], [p[1] for p in base], s=18, color=color, zorder=4)
        if base:
            cx = sum(p[0] for p in base)/len(base)
            cy = sum(p[1] for p in base)/len(base)
            name = self._names[indice] if indice < len(self._names) else f"P{indice+1}"
            ax.text(cx, cy, name, ha="center", va="center", fontsize=9,
                    color=color, fontweight="bold", zorder=10,
                    bbox={"boxstyle": 'round,pad=0.2', "fc": 'white', "ec": color, "alpha": 0.8})
        if mode == "original" and indice < len(self._val):
            self._marcar_vertices_duplicados(ax, base, self._val[indice])

    def _marcar_vertices_duplicados(self, ax, base, resultado):
        """Rodea con un círculo rojo los vértices duplicados detectados."""
        for vpos in resultado.get("duplicate_positions", []) or []:
            if 0 <= vpos < len(base):
                ax.scatter([base[vpos][0]], [base[vpos][1]], s=120,
                           facecolor="none", edgecolor="#EF4444", linewidths=2, zorder=8)

    def _build_map_widget(self, rings, mode: str) -> QFrame:
        """Dibuja un mapa matplotlib con los anillos dados."""
        frame = QFrame()
        frame.setStyleSheet(f"QFrame {{background:{C.get('panel','#1A2535')}; border:1px solid {C.get('border','#2D3F55')}; border-radius:{sc(6)}px;}}")
        lay = QVBoxLayout(frame); lay.setContentsMargins(sc(4),sc(4),sc(4),sc(4))

        try:
            import matplotlib; matplotlib.use("QtAgg")
            import matplotlib.pyplot as plt
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
            from core import map_overlays as mo

            fig = plt.Figure(figsize=(5,4), facecolor="#FFFFFF")
            canvas = FigureCanvas(fig)
            lay.addWidget(self._crear_toolbar_mapa(canvas, frame))
            hint = QLabel("🖱  Use la rueda del mouse para zoom · arrastre con el botón 'Pan' para mover")
            hint.setStyleSheet(f"color:{C.get('text_muted','#64748B')}; font-size:7.5pt; font-style:italic; padding:1px 4px;")
            lay.addWidget(hint)
            ax = fig.add_subplot(111)
            ax.set_facecolor("#F8FAFC")
            self._conectar_zoom_rueda(ax, canvas)
            self._conectar_pan_arrastre(ax, canvas)

            # Registrar para la sincronización de vistas.
            self._axes.append(ax)
            self._canvases.append(canvas)

            colores = ["#3B82F6","#8B5CF6","#F59E0B","#EC4899","#06B6D4","#84CC16"]
            for i, ring in enumerate(rings):
                if ring:
                    self._dibujar_anillo(ax, ring, i, colores[i % len(colores)], mode)

            ax.set_aspect("equal","box")
            ax.grid(True, color="#CBD5E1", linewidth=0.5, linestyle="--", alpha=0.6)
            try:
                mo.apply_coord_frame(ax, font_size=7, label_size=9)
                mo.draw_north(ax)
            except Exception:
                pass
            fig.tight_layout(pad=0.5)
            lay.addWidget(canvas)
        except Exception as e:
            lbl = QLabel(f"No se pudo renderizar el mapa:\n{e}")
            lbl.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; padding:20px;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(lbl)
        return frame

    # sincronización de encuadre entre los dos mapas
    def _propagate_view(self, src_ax):
        """Replica los límites de `src_ax` en el otro mapa cuando la
        sincronización está activa. Protegido contra reentradas."""
        if not getattr(self, "_sync_views", False) or \
                getattr(self, "_sync_guard", False):
            return
        self._sync_guard = True
        try:
            xlim = src_ax.get_xlim(); ylim = src_ax.get_ylim()
            for ax, canvas in zip(self._axes, self._canvases):
                if ax is src_ax:
                    continue
                ax.set_xlim(xlim); ax.set_ylim(ylim)
                canvas.draw_idle()
        except Exception:
            pass
        finally:
            self._sync_guard = False

    def _build_error_legend(self) -> QFrame:
        """Construye una fila compacta con los tipos de error encontrados."""
        frame = QFrame()
        frame.setStyleSheet(f"background:{C.get('panel2','#1E2D40')}; border-radius:{sc(5)}px; border:1px solid {C.get('border','#2D3F55')};")
        lay = QHBoxLayout(frame); lay.setContentsMargins(sc(10),sc(6),sc(10),sc(6)); lay.setSpacing(sc(12))
        lbl_t = QLabel("Observaciones:"); lbl_t.setStyleSheet(f"color:{C.get('text_dim','#94A3B8')}; font-weight:700; font-size:{scf(8.5)}pt;")
        lay.addWidget(lbl_t)
        tipos_colores = {_LBL_ORIENTACION:"#F59E0B","Duplicados":"#EF4444",_LBL_AUTOINTERSEC:"#DC2626",_LBL_SUPERPOSICION:"#8B5CF6","OK":"#10B981"}
        conteos: dict = {}
        for r in self._val:
            if r.get("duplicates_removed"): conteos["Duplicados"] = conteos.get("Duplicados",0)+1
            if r.get("orientation_fixed"):  conteos[_LBL_ORIENTACION] = conteos.get(_LBL_ORIENTACION,0)+1
            if r.get("self_intersection"):  conteos[_LBL_AUTOINTERSEC] = conteos.get(_LBL_AUTOINTERSEC,0)+1
            if r.get("overlap_with"):       conteos[_LBL_SUPERPOSICION] = conteos.get(_LBL_SUPERPOSICION,0)+len(r["overlap_with"])
            if r.get("valid_final"):        conteos["OK"] = conteos.get("OK",0)+1
        for tipo, cnt in conteos.items():
            color = tipos_colores.get(tipo,"#64748B")
            lbl = QLabel(f"<span style='color:{color}; font-weight:700;'>●</span> {tipo}: <b>{cnt}</b>")
            lbl.setStyleSheet(f"color:{C.get('text','#F1F5F9')}; font-size:{scf(8.5)}pt;")
            lay.addWidget(lbl)
        lay.addStretch()
        return frame
    
    