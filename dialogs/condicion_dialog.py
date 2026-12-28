# -*- coding: utf-8 -*-
"""
Diálogo de asignación de destino por lote.
Editor moderno del campo «DESTINO» de la lotización.
Este módulo añade, ÚNICAMENTE para el módulo «Lotización», la posibilidad de
completar el campo «Condición» de los lotes antes de generar el shapefile,
sin alterar ninguna otra funcionalidad del sistema.
Contiene dos componentes:
1. CondicionChooserDialog
Cuadro de diálogo (3 opciones) que se muestra cuando hay lotes con la
columna «Condición» vacía:
• Omitir campo "Condición
• Completar condiciones
• Cancelar
2. CondicionEditorDialog
Ventana moderna, redimensionable y maximizable, con:
• TreeView jerárquico (Manzana ▸ Lotes) con colores por manzana.
• Buscador inteligente en tiempo real (Manzana / Lote / Manzana-Lote).
• Asignación rápida por lote, por manzana o a TODAS las manzanas.
• ComboBox editable con valores predefinidos + valores personalizados
reutilizables durante la sesión.
• Panel lateral de edición (Manzana, Lote, Área, Destino).
• Edición directa del «Destino» desde la propia tabla.
• Indicadores visuales de estado (🟢 asignada · 🔴 falta · 🟡 editado).
• Barra de progreso de completado (n/total y porcentaje).
• Validación: no permite exportar hasta que TODOS los lotes tengan
condición, e indica cuántos faltan y permite ir directamente a ellos.
La ventana es de alto rendimiento: sólo se refresca la fila modificada (no se
recarga todo el árbol en cada cambio) y el filtro del buscador oculta/expone
filas sin reconstruir el modelo.
NOTA: el campo «Condición» del Excel se corresponde con la columna F
(DESTINO) de las cabeceras de lote ya leídas por workers/lotizacion.py.
"""
from __future__ import annotations

from typing import List, Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QBrush, QFont, QCursor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QTreeWidget, QTreeWidgetItem, QComboBox, QLineEdit, QWidget, QSplitter,
    QProgressBar, QHeaderView, QSizePolicy, QAbstractItemView,
    QStyledItemDelegate, QCheckBox,
)

try:
    from config.colors import C
except Exception:  # fallback mínimo
    C = {
        "panel": "#1A2535", "panel2": "#1E2D40", "input": "#141F2E",
        "accent": "#3B82F6", "accent2": "#10B981", "accent3": "#8B5CF6",
        "danger": "#EF4444", "warn": "#F59E0B", "success": "#22C55E",
        "text": "#F1F5F9", "text_dim": "#94A3B8", "text_muted": "#64748B",
        "border": "#2D3F55", "bg": "#0F1923",
    }

try:
    from core.scaling import sc, scf
except Exception:
    def sc(v): return int(v)
    def scf(v): return float(v)


# Valores predefinidos solicitados para la lista desplegable de «Destino».
# Todos los valores predeterminados se muestran en MAYÚSCULAS.
CONDICIONES_BASE = [
    "VIVIENDA", "COMERCIO", "RECREACIÓN", "EDUCACIÓN", "SALUD",
    "PARQUE", "ÁREA VERDE", "EQUIPAMIENTO", "INDUSTRIA", "OTROS",
]

# Roles de datos personalizados de los items del árbol.
_ROLE_KIND = Qt.ItemDataRole.UserRole          # "manzana" | "lote"
_ROLE_IDX  = Qt.ItemDataRole.UserRole + 1       # índice en la lista de attrs
_ROLE_MZ   = Qt.ItemDataRole.UserRole + 2       # manzana (str)

# Paleta de colores de encabezado por manzana (se cicla).
_MZ_COLORS = [
    "#3B82F6", "#10B981", "#8B5CF6", "#F59E0B", "#EF4444",
    "#06B6D4", "#EC4899", "#84CC16", "#F97316", "#14B8A6",
]


class CondicionChooserDialog(QDialog):
    """
    Cuadro de diálogo con tres opciones cuando hay lotes sin «Condición».

    Resultado disponible en `self.result_role`:
        "omitir"    → omitir el campo Condición
        "completar" → abrir el editor para completar
        "cancel"    → cancelar
    """

    def __init__(self, parent=None, n_faltantes: int = 0, n_total: int = 0):
        super().__init__(parent)
        self.result_role: str = "cancel"
        self.setWindowTitle("Campo «Destino» incompleto")
        self.setModal(True)
        self.setMinimumWidth(sc(480))
        self.setWindowFlags(self.windowFlags()
                            | Qt.WindowType.WindowStaysOnTopHint)
        self._build(n_faltantes, n_total)
        self.setStyleSheet(f"""
            QDialog {{ background:{C.get('panel', '#1A2535')};
                       border:1px solid {C.get('border', '#2D3F55')};
                       border-radius:10px; }}
            QLabel {{ color:{C.get('text', '#F1F5F9')}; background:transparent; }}
        """)

    def _build(self, n_faltantes: int, n_total: int):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        header = QFrame()
        header.setStyleSheet(
            f"QFrame {{ background:{C.get('panel2', '#1E2D40')}; "
            "border-top-left-radius:10px; border-top-right-radius:10px; "
            f"border-bottom:1px solid {C.get('border', '#2D3F55')}; }}")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(sc(16), sc(12), sc(16), sc(12))
        ic = QLabel("⚠")
        ic.setStyleSheet(f"color:{C.get('warn', '#F59E0B')}; "
                         f"font-size:{scf(22)}pt; font-weight:800;")
        ic.setFixedWidth(sc(34))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(ic)
        ti = QLabel("Se detectaron lotes sin el campo «Destino»")
        ti.setStyleSheet(f"color:{C.get('warn', '#F59E0B')}; "
                         f"font-size:{scf(11.5)}pt; font-weight:800;")
        ti.setWordWrap(True)
        hl.addWidget(ti, stretch=1)
        outer.addWidget(header)

        # Body
        body = QFrame()
        body.setStyleSheet(f"QFrame {{ background:{C.get('panel', '#1A2535')}; "
                           f"border:none; }}")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(sc(20), sc(16), sc(20), sc(12))
        bl.setSpacing(sc(10))

        if n_total:
            sub = (f"{n_faltantes} de {n_total} lote(s) no tienen un "
                   "destino asignado.")
        else:
            sub = f"{n_faltantes} lote(s) no tienen un destino asignado."
        l1 = QLabel(sub)
        l1.setStyleSheet(f"color:{C.get('text', '#F1F5F9')}; "
                         f"font-size:{scf(10)}pt;")
        l1.setWordWrap(True)
        bl.addWidget(l1)

        l2 = QLabel("¿Qué desea hacer?")
        l2.setStyleSheet(f"color:{C.get('text_dim', '#94A3B8')}; "
                         f"font-size:{scf(9.5)}pt; font-weight:600;")
        bl.addWidget(l2)
        outer.addWidget(body, stretch=1)

        # Botones
        bar = QFrame()
        bar.setStyleSheet(
            f"QFrame {{ background:{C.get('panel2', '#1E2D40')}; "
            f"border-top:1px solid {C.get('border', '#2D3F55')}; "
            "border-bottom-left-radius:10px; "
            f"border-bottom-right-radius:10px; }}")
        bbl = QHBoxLayout(bar)
        bbl.setContentsMargins(sc(14), sc(10), sc(14), sc(10))
        bbl.setSpacing(sc(8))

        b_cancel = self._mk_btn("Cancelar", "cancel")
        b_cancel.clicked.connect(lambda: self._choose("cancel"))
        bbl.addWidget(b_cancel)
        bbl.addStretch()
        b_omit = self._mk_btn("Omitir Campo", "warn")
        b_omit.clicked.connect(lambda: self._choose("omitir"))
        bbl.addWidget(b_omit)
        b_fill = self._mk_btn("Completar Campo", "ok")
        b_fill.setDefault(True)
        b_fill.clicked.connect(lambda: self._choose("completar"))
        bbl.addWidget(b_fill)
        outer.addWidget(bar)

    def _mk_btn(self, label: str, role: str) -> QPushButton:
        roles = {
            "ok":     (C.get("accent2", "#10B981"), "#FFFFFF", C.get("success", "#22C55E")),
            "warn":   (C.get("warn", "#F59E0B"), "#0F1923", "#D97706"),
            "cancel": (C.get("input", "#141F2E"), C.get("text", "#F1F5F9"),
                       C.get("border", "#2D3F55")),
        }
        bg, fg, hover = roles.get(role, roles["cancel"])
        b = QPushButton(label)
        b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b.setMinimumHeight(sc(32))
        b.setStyleSheet(f"""
            QPushButton {{ background:{bg}; color:{fg};
                border:1px solid {C.get('border', '#2D3F55')};
                border-radius:6px; padding:6px 16px;
                font-size:{scf(9.5)}pt; font-weight:700; }}
            QPushButton:hover {{ background:{hover}; }}
        """)
        return b

    def _choose(self, role: str):
        self.result_role = role
        if role == "cancel":
            self.reject()
        else:
            self.accept()


class _DestinoDelegate(QStyledItemDelegate):
    """
    Delegate que permite editar el campo «Destino» (columna 3) DIRECTAMENTE
    desde la tabla mediante un ComboBox editable.

    • Solo la columna 3 es editable; el resto permanece de solo lectura.
    • El ComboBox ofrece los destinos predefinidos/personalizados y admite
      texto libre. El valor se normaliza a MAYÚSCULAS al confirmar.
    • El editor obtiene la lista de destinos en vivo desde el diálogo padre,
      de modo que refleje siempre los valores disponibles.
    """

    DESTINO_COL = 3

    def __init__(self, editor_dialog):
        super().__init__(editor_dialog)
        self._dlg = editor_dialog

    def createEditor(self, parent, option, index):
        if index.column() != self.DESTINO_COL:
            return None
        cb = QComboBox(parent)
        cb.setEditable(True)
        cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        cb.addItem("")
        try:
            cb.addItems(list(self._dlg._condiciones))
        except Exception:
            pass
        # Autocompletado insensible a mayúsculas y por subcadena.
        try:
            from PySide6.QtWidgets import QCompleter
            comp = cb.completer()
            if comp is not None:
                comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                comp.setFilterMode(Qt.MatchFlag.MatchContains)
                comp.setCompletionMode(
                    QCompleter.CompletionMode.PopupCompletion)
        except Exception:
            pass
        return cb

    def setEditorData(self, editor, index):
        val = index.data(Qt.ItemDataRole.EditRole) or ""
        editor.setCurrentText(str(val))

    def setModelData(self, editor, model, index):
        value = editor.currentText().strip().upper()
        model.setData(index, value, Qt.ItemDataRole.EditRole)


class CondicionEditorDialog(QDialog):
    """
    Editor jerárquico moderno para completar el campo «Condición».

    Parameters
    ----------
    attrs : lista de dicts de lote (se EDITA en sitio una copia interna).
            Cada item: {manzana, lote, destino, excel_row, sheet, area?, frente?}
            `destino` es la «Condición».
    """

    def __init__(self, parent=None, attrs: Optional[List[Dict]] = None,
                 modo_revision: bool = False):
        super().__init__(parent)
        # modo REVISIÓN
        # Cuando `modo_revision` es True el editor se abre de forma
        # voluntaria (no porque falten Destinos) para MODIFICAR cualquier
        # atributo (Manzana, Lote, Destino). En este modo se permite
        # confirmar aunque queden Destinos vacíos (previa confirmación).
        self._modo_revision = bool(modo_revision)
        # Copia de trabajo (no se toca la lista original hasta aceptar).
        self._attrs: List[Dict] = [dict(a) for a in (attrs or [])]
        # Valores ORIGINALES del Destino, para marcar `_destino_editado`
        # solo cuando el usuario cambia deliberadamente un valor que ya
        # existía (así el Excel se sobrescribe únicamente en esos casos).
        self._orig_destino: Dict[int, str] = {
            i: str(a.get("destino", "") or "").strip()
            for i, a in enumerate(self._attrs)
        }
        # Conjunto dinámico de condiciones (predefinidas + personalizadas).
        self._condiciones: List[str] = list(CONDICIONES_BASE)
        for a in self._attrs:
            d = str(a.get("destino", "")).strip()
            if d and d not in self._condiciones:
                self._condiciones.append(d)
        # Índices de lote ya editados en esta sesión (para el 🟡).
        self._editados: set[int] = set()
        # Mapa idx → QTreeWidgetItem (para refrescar sólo la fila modificada).
        self._lote_items: Dict[int, QTreeWidgetItem] = {}
        # Color asignado a cada manzana.
        self._mz_color: Dict[str, str] = {}
        # Guarda contra reentradas de itemChanged durante refrescos
        # programáticos (edición directa de la celda «Destino»).
        self._suppress_item_changed: bool = False

        self.setWindowTitle(
            "Editar atributos de los lotes — Manzana · Lote · Destino"
            if self._modo_revision else "Completar Destino de los Lotes")
        self.setModal(True)
        # Ventana redimensionable y maximizable.
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.setSizeGripEnabled(True)
        self.resize(sc(1040), sc(640))
        self.setMinimumSize(sc(780), sc(480))

        self._apply_style()
        self._build_ui()
        self._populate_tree()
        self._refresh_progress()

    # Estilo global del editor
    def _apply_style(self):
        # Líneas de cuadrícula tipo MS Project: filas con separadores
        # horizontales y verticales sutiles, encabezado marcado, branch
        # lines del árbol y filas alternas para máxima legibilidad.
        grid = C.get('border', '#2D3F55')
        grid_soft = C.get('panel2', '#1E2D40')
        self.setStyleSheet(f"""
            QDialog {{ background:{C.get('bg', '#0F1923')}; }}
            QLabel  {{ color:{C.get('text', '#F1F5F9')}; background:transparent; }}
            QTreeWidget {{
                background:{C.get('input', '#141F2E')};
                alternate-background-color:{grid_soft};
                color:{C.get('text', '#F1F5F9')};
                border:1px solid {grid};
                border-radius:8px;
                outline:none;
                font-size:{scf(9.5)}pt;
                /* Líneas verticales entre columnas (estilo hoja de cálculo) */
                gridline-color:{grid};
                show-decoration-selected:1;
            }}
            QTreeWidget::item {{
                height:{sc(26)}px;
                padding:1px 6px;
                /* Línea horizontal inferior en cada fila (tipo Project) */
                border-bottom:1px solid {grid};
                /* Línea vertical derecha por celda */
                border-right:1px solid {grid};
            }}
            QTreeWidget::item:selected {{
                background:{C.get('accent', '#3B82F6')}; color:#FFFFFF; }}
            /* Al pasar el cursor sobre un lote, el fondo
               usa un tinte suave del color de acento y el texto CONSERVA su
               color (no se vuelve blanco), garantizando legibilidad tanto en
               modo claro como oscuro. */
            QTreeWidget::item:hover:!selected {{
                background:{C.get('celeste', '#1E3A5F')};
                color:{C.get('text', '#F1F5F9')}; }}
            /* Branch lines del árbol (Manzana ▸ Lote).
               Se OCULTA el indicador de expansión nativo de Qt
               porque ahora se dibuja un chevron «∧/∨» SIEMPRE visible dentro
               del propio texto de la manzana (ver _update_manzana_counter). */
            QTreeWidget::branch {{
                border-image:none; image:none;
            }}
            QTreeWidget::branch:has-children:!has-siblings:closed,
            QTreeWidget::branch:closed:has-children:has-siblings,
            QTreeWidget::branch:open:has-children:!has-siblings,
            QTreeWidget::branch:open:has-children:has-siblings {{
                border-image:none; image:none;
            }}
            QHeaderView::section {{
                background:{grid_soft};
                color:{C.get('text_dim', '#94A3B8')};
                border:none;
                border-right:1px solid {grid};
                border-bottom:2px solid {C.get('accent', '#3B82F6')};
                padding:6px 8px; font-weight:700; font-size:{scf(9)}pt; }}
            QComboBox, QLineEdit {{
                background:{C.get('input', '#141F2E')};
                color:{C.get('text', '#F1F5F9')};
                border:1px solid {grid};
                border-radius:6px; padding:5px 8px; font-size:{scf(9.5)}pt; }}
            QComboBox:focus, QLineEdit:focus {{
                border:1px solid {C.get('accent', '#3B82F6')}; }}
            QComboBox QAbstractItemView {{
                background:{C.get('panel', '#1A2535')};
                color:{C.get('text', '#F1F5F9')};
                selection-background-color:{C.get('accent', '#3B82F6')};
                border:1px solid {grid}; }}
            QProgressBar {{
                background:{C.get('input', '#141F2E')};
                border:1px solid {grid};
                border-radius:6px; text-align:center;
                color:{C.get('text', '#F1F5F9')}; font-weight:700;
                font-size:{scf(9)}pt; height:{sc(20)}px; }}
            QProgressBar::chunk {{
                background:qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {C.get('accent2', '#10B981')},
                    stop:1 {C.get('success', '#22C55E')});
                border-radius:5px; }}
            QSplitter::handle {{ background:{grid}; }}
            QSplitter::handle:hover {{ background:{C.get('accent', '#3B82F6')}; }}
        """)

    # Construcción de la interfaz
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(sc(12), sc(12), sc(12), sc(12))
        root.setSpacing(sc(8))

        root.addWidget(self._build_toolbar())

        # Splitter principal: árbol (izq) + panel de edición (der), ajustable.
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_tree_panel())
        split.addWidget(self._build_side_panel())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([sc(700), sc(320)])
        root.addWidget(split, stretch=1)

        root.addWidget(self._build_footer())

    def _build_toolbar(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(
            f"QFrame {{ background:{C.get('panel', '#1A2535')}; "
            f"border:1px solid {C.get('border', '#2D3F55')}; "
            f"border-radius:8px; }}")
        h = QHBoxLayout(bar)
        h.setContentsMargins(sc(10), sc(8), sc(10), sc(8))
        h.setSpacing(sc(8))

        # Buscador inteligente
        lbl = QLabel("🔎")
        lbl.setStyleSheet(f"font-size:{scf(12)}pt;")
        h.addWidget(lbl)
        self.search_le = QLineEdit()
        self.search_le.setPlaceholderText(
            "Buscar… (ej.: A · A-05 · Manzana B · B-12 · Lote 25 · mz b lt 3)")
        self.search_le.setClearButtonEnabled(True)
        self.search_le.setMinimumWidth(sc(240))
        self.search_le.textChanged.connect(self._on_search)
        # Enter salta al primer resultado visible.
        self.search_le.returnPressed.connect(self._goto_first_match)
        h.addWidget(self.search_le, stretch=1)

        # Contador de coincidencias en vivo (estilo profesional).
        self.match_lbl = QLabel("")
        self.match_lbl.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(8.5)}pt; "
            "font-weight:700; padding:0 4px;")
        self.match_lbl.setMinimumWidth(sc(90))
        h.addWidget(self.match_lbl)

        # Combo de condición + botones de asignación masiva
        h.addWidget(self._vline())
        h.addWidget(self._dim_label("Asignar:"))
        self.bulk_cb = self._make_condicion_combo()
        self.bulk_cb.setMinimumWidth(sc(170))
        h.addWidget(self.bulk_cb)

        b_mz = self._tool_btn("▸ A manzana", C.get("accent", "#3B82F6"))
        b_mz.setToolTip("Aplica el destino seleccionado a TODOS los lotes "
                        "de la manzana actualmente seleccionada.")
        b_mz.clicked.connect(self._assign_to_manzana)
        h.addWidget(b_mz)

        b_all = self._tool_btn("▣ A todas", C.get("accent3", "#8B5CF6"))
        b_all.setToolTip("Aplica el destino seleccionado a TODOS los lotes "
                         "de TODAS las manzanas del proyecto.")
        b_all.clicked.connect(self._assign_to_all)
        h.addWidget(b_all)

        h.addWidget(self._vline())

        # Para garantizar buena legibilidad en modo claro y oscuro.
        b_exp = self._tool_btn("⊞ Expandir", C.get("accent", "#3B82F6"))
        b_exp.clicked.connect(lambda: self.tree.expandAll())
        h.addWidget(b_exp)
        b_col = self._tool_btn("⊟ Contraer", C.get("accent", "#3B82F6"))
        b_col.clicked.connect(lambda: self.tree.collapseAll())
        h.addWidget(b_col)
        return bar

    def _build_tree_panel(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(sc(6))

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Manzana / Lote", "Estado", "Área (m²)",
                                   "Destino"])
        # Filas alternas + decoración de raíz para aspecto de hoja tipo Project.
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(sc(18))
        self.tree.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setUniformRowHeights(True)   # rendimiento
        self.tree.setAnimated(False)
        self.tree.setExpandsOnDoubleClick(True)
        self.tree.itemSelectionChanged.connect(self._on_tree_selection)
        # doble clic sobre un lote que NO tenga Manzana, Lote o
        # ambos abre una ventana emergente moderna para completarlos.
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        # Al expandir o contraer una manzana se actualiza el chevron
        # «∧/∨» del texto para que el indicador nunca desaparezca.
        self.tree.itemExpanded.connect(self._on_item_toggled)
        self.tree.itemCollapsed.connect(self._on_item_toggled)
        # Edición directa de la celda «Destino» (columna 3).
        # Se instala un delegate de ComboBox editable y se habilitan los
        # disparadores de edición (doble clic / Enter / clic sostenido).
        self._destino_delegate = _DestinoDelegate(self)
        # Se instala en TODO el árbol: el delegate solo crea editor para la
        # columna 3 (Destino) y devuelve None en el resto, de modo que las
        # demás columnas permanecen de solo lectura aunque el item tenga el
        # flag ItemIsEditable.
        self.tree.setItemDelegate(self._destino_delegate)
        self.tree.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked)
        self.tree.itemChanged.connect(self._on_item_changed)
        hdr = self.tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setHighlightSections(False)
        hdr.setStretchLastSection(False)
        v.addWidget(self.tree, stretch=1)

        # Leyenda de estados
        leg = QLabel("🟢 Destino asignado    🔴 Falta destino    "
                     "🟡 Editado recientemente")
        leg.setStyleSheet(f"color:{C.get('text_dim', '#94A3B8')}; "
                          f"font-size:{scf(8.5)}pt;")
        v.addWidget(leg)
        return w

    def _build_side_panel(self) -> QWidget:
        w = QFrame()
        w.setStyleSheet(
            f"QFrame {{ background:{C.get('panel', '#1A2535')}; "
            f"border:1px solid {C.get('border', '#2D3F55')}; "
            f"border-radius:8px; }}")
        v = QVBoxLayout(w)
        v.setContentsMargins(sc(14), sc(12), sc(14), sc(12))
        v.setSpacing(sc(8))

        title = QLabel("Panel de edición")
        title.setStyleSheet(f"color:{C.get('accent', '#3B82F6')}; "
                            f"font-size:{scf(11)}pt; font-weight:800;")
        v.addWidget(title)

        self.sp_manzana = self._field_row(v, "Manzana")
        self.sp_lote    = self._field_row(v, "Lote")
        self.sp_area    = self._field_row(v, "Área (m²)")
        # El campo «Frente» no se utiliza y se elimina por
        # completo de la interfaz.

        v.addSpacing(sc(6))
        cl = QLabel("Destino")
        cl.setStyleSheet(f"color:{C.get('text_dim', '#94A3B8')}; "
                         f"font-size:{scf(9)}pt; font-weight:600;")
        v.addWidget(cl)
        self.sp_cond_cb = self._make_condicion_combo()
        self.sp_cond_cb.currentTextChanged.connect(self._on_side_cond_changed)
        v.addWidget(self.sp_cond_cb)

        b_apply = self._tool_btn("✔ Asignar a este lote",
                                 C.get("accent2", "#10B981"))
        b_apply.setMinimumHeight(sc(30))
        b_apply.clicked.connect(self._assign_to_selected_lote)
        v.addWidget(b_apply)

        v.addStretch()
        self.sp_hint = QLabel("Seleccione un lote en el árbol para editarlo.")
        self.sp_hint.setWordWrap(True)
        self.sp_hint.setStyleSheet(f"color:{C.get('text_muted', '#64748B')}; "
                                   f"font-size:{scf(8.5)}pt;")
        v.addWidget(self.sp_hint)
        self._set_side_enabled(False)
        return w

    def _build_footer(self) -> QWidget:
        bar = QFrame()
        bar.setStyleSheet(
            f"QFrame {{ background:{C.get('panel', '#1A2535')}; "
            f"border:1px solid {C.get('border', '#2D3F55')}; "
            f"border-radius:8px; }}")
        h = QHBoxLayout(bar)
        h.setContentsMargins(sc(12), sc(8), sc(12), sc(8))
        h.setSpacing(sc(10))

        self.progress_lbl = QLabel("Destinos completados")
        self.progress_lbl.setStyleSheet(
            f"color:{C.get('text_dim', '#94A3B8')}; font-size:{scf(9)}pt; "
            "font-weight:600;")
        h.addWidget(self.progress_lbl)

        self.pbar = QProgressBar()
        self.pbar.setMinimumWidth(sc(220))
        self.pbar.setMaximum(100)
        h.addWidget(self.pbar, stretch=1)

        b_next = self._tool_btn("➜ Ir al pendiente", C.get("warn", "#F59E0B"),
                                dark_text=True)
        b_next.setToolTip("Selecciona el siguiente lote sin destino.")
        b_next.clicked.connect(self._goto_next_pending)
        h.addWidget(b_next)

        h.addWidget(self._vline())

        # «Aplicar también al Excel»
        # Cuando permanece marcada (por defecto), además de actualizar la
        # información dentro de la aplicación, el valor del «Destino» se
        # escribe en las celdas VACÍAS de la columna correspondiente del
        # Excel original, de modo que en cargas posteriores ya estén
        # completas. Solo rellena celdas vacías: nunca sobrescribe un valor
        # existente en el archivo.
        self.chk_apply_excel = QCheckBox("Aplicar también al Excel")
        self.chk_apply_excel.setChecked(True)  # seleccionada por defecto
        self.chk_apply_excel.setToolTip(
            "Escribe el «Destino» en las celdas vacías del Excel original "
            "(columna F) para no volver a llenarlas la próxima vez.\n"
            "No sobrescribe valores ya existentes en el archivo.")
        self.chk_apply_excel.setStyleSheet(
            f"QCheckBox {{ color:{C.get('text', '#F1F5F9')}; "
            f"font-size:{scf(9)}pt; font-weight:600; }}")
        h.addWidget(self.chk_apply_excel)

        h.addWidget(self._vline())
        b_cancel = self._tool_btn("Cancelar", C.get("input", "#141F2E"))
        b_cancel.setMinimumWidth(sc(90))
        b_cancel.clicked.connect(self.reject)
        h.addWidget(b_cancel)

        self.b_export = self._tool_btn("✔ Aplicar y exportar",
                                       C.get("accent2", "#10B981"))
        self.b_export.setMinimumWidth(sc(150))
        self.b_export.setMinimumHeight(sc(30))
        self.b_export.clicked.connect(self._on_accept)
        h.addWidget(self.b_export)
        return bar

    # Helpers de construcción
    def _field_row(self, layout: QVBoxLayout, label: str) -> QLineEdit:
        lbl = QLabel(label)
        lbl.setStyleSheet(f"color:{C.get('text_dim', '#94A3B8')}; "
                          f"font-size:{scf(9)}pt; font-weight:600;")
        layout.addWidget(lbl)
        le = QLineEdit()
        le.setReadOnly(True)
        layout.addWidget(le)
        return le

    def _make_condicion_combo(self) -> QComboBox:
        from PySide6.QtWidgets import QCompleter
        from PySide6.QtCore import Qt as _Qt
        cb = QComboBox()
        cb.setEditable(True)
        cb.addItem("")  # opción vacía inicial
        cb.addItems(self._condiciones)
        cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        cb.setMinimumHeight(sc(28))
        # Autocompletado profesional: insensible a mayúsculas y por subcadena.
        comp = cb.completer()
        if comp is not None:
            comp.setCaseSensitivity(_Qt.CaseSensitivity.CaseInsensitive)
            comp.setFilterMode(_Qt.MatchFlag.MatchContains)
            comp.setCompletionMode(
                QCompleter.CompletionMode.PopupCompletion)
        return cb

    def _dim_label(self, text: str) -> QLabel:
        l = QLabel(text)
        # Se usa el color de texto principal (alto
        # contraste) en lugar de un gris tenue, para que etiquetas como
        # «Asignar:» —junto a «A manzana» / «A todas»— sean perfectamente
        # legibles en modo claro y oscuro.
        l.setStyleSheet(f"color:{C.get('text', '#F1F5F9')}; "
                        f"font-size:{scf(9)}pt; font-weight:700;")
        return l

    def _vline(self) -> QFrame:
        ln = QFrame()
        ln.setFrameShape(QFrame.Shape.VLine)
        ln.setStyleSheet(f"color:{C.get('border', '#2D3F55')};")
        return ln

    def _tool_btn(self, label: str, bg: str, dark_text: bool = False
                  ) -> QPushButton:
        fg = "#0F1923" if dark_text else "#FFFFFF"
        b = QPushButton(label)
        b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b.setMinimumHeight(sc(26))
        b.setStyleSheet(f"""
            QPushButton {{ background:{bg}; color:{fg};
                border:1px solid {C.get('border', '#2D3F55')};
                border-radius:6px; padding:4px 12px;
                font-size:{scf(9)}pt; font-weight:700; }}
            QPushButton:hover {{ border:1px solid {C.get('accent', '#3B82F6')};
                background:{C.get('btn_hover', '#2563EB') if bg == C.get('accent', '#3B82F6') else bg}; }}
            QPushButton:disabled {{ background:{C.get('input', '#141F2E')};
                color:{C.get('text_muted', '#64748B')}; }}
        """)
        return b

    # Poblar el árbol
    def _populate_tree(self):
        self.tree.clear()
        self._lote_items.clear()

        # Agrupar índices por manzana, preservando el orden de aparición.
        grupos: Dict[str, List[int]] = {}
        for i, a in enumerate(self._attrs):
            mz = str(a.get("manzana", "") or "—").strip() or "—"
            grupos.setdefault(mz, []).append(i)

        for gi, (mz, idxs) in enumerate(grupos.items()):
            color = _MZ_COLORS[gi % len(_MZ_COLORS)]
            self._mz_color[mz] = color
            mz_item = QTreeWidgetItem(self.tree)
            mz_item.setText(0, f"📁 Manzana {mz}")
            mz_item.setData(0, _ROLE_KIND, "manzana")
            mz_item.setData(0, _ROLE_MZ, mz)
            f = QFont()
            f.setBold(True)
            mz_item.setFont(0, f)
            mz_item.setForeground(0, QBrush(QColor(color)))
            # Encabezado coloreado (fondo tenue por manzana).
            bg = QColor(color)
            bg.setAlpha(38)
            for col in range(4):
                mz_item.setBackground(col, QBrush(bg))

            for idx in idxs:
                a = self._attrs[idx]
                lote_item = QTreeWidgetItem(mz_item)
                lote_item.setData(0, _ROLE_KIND, "lote")
                lote_item.setData(0, _ROLE_IDX, idx)
                lote_item.setData(0, _ROLE_MZ, mz)
                # La celda «Destino» (columna 3) es editable
                # directamente desde la tabla, sin depender del panel derecho.
                lote_item.setFlags(lote_item.flags()
                                   | Qt.ItemFlag.ItemIsEditable)
                self._lote_items[idx] = lote_item
                self._refresh_lote_item(idx)

            mz_item.setExpanded(True)
            self._update_manzana_counter(mz_item)

    def _refresh_lote_item(self, idx: int):
        """Refresca SÓLO la fila del lote `idx` (alto rendimiento)."""
        item = self._lote_items.get(idx)
        if item is None:
            return
        a = self._attrs[idx]
        lote = a.get("lote", "")
        # Lote vacío (None) → se muestra sin valor, evitando «Lote None».
        lote_disp = "" if lote is None else lote
        cond = str(a.get("destino", "")).strip()
        area = a.get("area", None)

        # Evita reentradas de itemChanged mientras se actualiza el texto.
        self._suppress_item_changed = True
        try:
            item.setText(0, f"📄 Lote {lote_disp}")
            if cond:
                estado = "🟡 Editado" if idx in self._editados else "🟢 Asignada"
                color = C.get("warn", "#F59E0B") if idx in self._editados \
                    else C.get("success", "#22C55E")
            else:
                estado = "🔴 Falta"
                color = C.get("danger", "#EF4444")
            item.setText(1, estado)
            item.setForeground(1, QBrush(QColor(color)))
            if area in (None, ""):
                area_txt = ""
            elif _is_num(area):
                area_txt = f"{float(area):,.2f}"
            else:
                area_txt = str(area)
            item.setText(2, area_txt)
            item.setText(3, cond)
            cond_color = C.get("text", "#F1F5F9") if cond \
                else C.get("text_muted", "#64748B")
            item.setForeground(3, QBrush(QColor(cond_color)))
        finally:
            self._suppress_item_changed = False

    def _update_manzana_counter(self, mz_item: QTreeWidgetItem):
        mz = mz_item.data(0, _ROLE_MZ)
        total = 0
        faltan = 0
        for j in range(mz_item.childCount()):
            ch = mz_item.child(j)
            idx = ch.data(0, _ROLE_IDX)
            if idx is None:
                continue
            total += 1
            if not str(self._attrs[idx].get("destino", "")).strip():
                faltan += 1
        suffix = f"  ({total - faltan}/{total})"
        if faltan:
            suffix += f"  · {faltan} pendiente(s)"
        # Indicador de expansión SIEMPRE visible.
        #   • Lotes desplegados  → «∧»
        #   • Lotes ocultos      → «∨»
        # El glifo se antepone al texto de la manzana y nunca desaparece.
        chevron = "∧" if mz_item.isExpanded() else "∨"
        self._suppress_item_changed = True
        try:
            mz_item.setText(0, f"{chevron}  📁 Manzana {mz}{suffix}")
            mz_item.setText(1, "🔴" if faltan else "🟢")
        finally:
            self._suppress_item_changed = False

    def _on_item_toggled(self, item: QTreeWidgetItem):
        """Refresca el chevron «∧/∨» cuando se expande o contrae una manzana."""
        if item is not None and item.data(0, _ROLE_KIND) == "manzana":
            self._update_manzana_counter(item)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int):
        """
        Edición directa de la celda «Destino» (columna 3).

        Cuando el usuario escribe el destino directamente en la tabla, se
        normaliza a MAYÚSCULAS, se guarda en los atributos, se
        registra como destino reutilizable y se actualizan estado, contador
        de manzana, panel lateral y barra de progreso — sin depender del
        panel derecho.
        """
        if self._suppress_item_changed:
            return
        if column != 3:
            return
        if item is None or item.data(0, _ROLE_KIND) != "lote":
            return
        idx = item.data(0, _ROLE_IDX)
        if idx is None:
            return
        value = item.text(3).strip().upper()
        # Si no cambió nada respecto al valor almacenado, no hacemos trabajo.
        if value == str(self._attrs[idx].get("destino", "")).strip().upper():
            # Aun así normalizamos visualmente a mayúsculas si difiere el caso.
            if item.text(3) != value:
                self._refresh_lote_item(idx)
            return
        self._remember_condicion(value)
        self._set_condicion(idx, value)
        self._refresh_progress()
        # Si el lote editado es el seleccionado, sincroniza el panel lateral.
        sel = self.tree.selectedItems()
        if sel and sel[0] is item:
            self.sp_cond_cb.blockSignals(True)
            self.sp_cond_cb.setCurrentText(value)
            self.sp_cond_cb.blockSignals(False)

    # Buscador inteligente
    @staticmethod
    def _strip_accents(s: str) -> str:
        import unicodedata
        return "".join(c for c in unicodedata.normalize("NFD", s)
                       if unicodedata.category(c) != "Mn")

    def _normalize_query(self, text: str) -> List[str]:
        """Convierte la consulta del usuario en tokens normalizados.

        Tolera: «A-05», «A 05», «Manzana B», «MZ B», «Lote 25», «Lt 25»,
        «mz b lt 3», acentos y mayúsculas. Los números pierden los ceros a la
        izquierda para casar con los lotes almacenados como enteros.
        """
        q = self._strip_accents(text.strip().lower())
        # Elimina palabras-guía y normaliza separadores a espacios.
        for w in ("manzana", "mz.", "mz", "lote", "lt.", "lt", "lot"):
            q = q.replace(w, " ")
        for sep in ("-", "_", "/", ".", ",", ":", "·", "#"):
            q = q.replace(sep, " ")
        tokens = []
        for t in q.split():
            if not t:
                continue
            tokens.append((t.lstrip("0") or "0") if t.isdigit() else t)
        return tokens

    def _reapply_search(self):
        """
        Reaplica el filtro de búsqueda con el texto actual para que
        los resultados reflejen SIEMPRE el estado vigente de la información
        (p. ej. tras asignar un destino o filtrar por destino). Es idempotente
        y barato: si no hay texto, restaura la vista completa.
        """
        try:
            self._on_search(self.search_le.text())
        except Exception:
            pass


    @staticmethod
    def _token_coincide(t, mz, lote, lote_nz, cond):
        """Evalúa si un token de búsqueda coincide con un lote.

        Reglas de coincidencia:
          Token numérico: coincidencia exacta con el número de lote.
          Token de 1 o 2 letras (nombre de manzana, ej. "A", "AA"):
          coincidencia exacta con el nombre de la manzana.
          Token de 3 letras o más: subcadena dentro de la manzana, sus
          combinaciones manzana-lote y el destino.
        """
        if t.isdigit():
            t_nz = t.lstrip("0") or t
            return (t == lote or t_nz == lote_nz
                    or t == lote_nz or t_nz == lote)
        if len(t) <= 2:
            return t == mz
        campos = {mz, lote, lote_nz, lote.zfill(2),
                  f"{mz}{lote_nz}", f"{mz}-{lote_nz}"}
        blob = " ".join(campos) + " " + cond
        return t in blob

    def _lote_visible(self, ch, mz, tokens):
        """Decide si un lote del árbol debe mostrarse para la búsqueda."""
        idx = ch.data(0, _ROLE_IDX)
        a = self._attrs[idx]
        _lote_v = a.get("lote", "")
        lote = self._strip_accents(
            str("" if _lote_v is None else _lote_v).lower())
        cond = self._strip_accents(str(a.get("destino", "")).lower())
        lote_nz = lote.lstrip("0") or lote
        return all(self._token_coincide(t, mz, lote, lote_nz, cond)
                   for t in tokens)

    def _filtrar_manzana(self, mz_item, q, tokens):
        """Aplica el filtro a una manzana y devuelve cuántos lotes se ven."""
        mz = self._strip_accents(
            str(mz_item.data(0, _ROLE_MZ) or "").lower())
        visibles = 0
        for j in range(mz_item.childCount()):
            ch = mz_item.child(j)
            visible = (not q) or (not tokens) or self._lote_visible(ch, mz, tokens)
            ch.setHidden(not visible)
            if visible:
                visibles += 1
        mz_item.setHidden(visibles == 0 and bool(q))
        if visibles and q:
            mz_item.setExpanded(True)
        return visibles

    def _actualizar_contador(self, q, total_match):
        """Refresca la etiqueta con el número de resultados de la búsqueda."""
        if not q:
            self.match_lbl.setText("")
        elif total_match == 0:
            self.match_lbl.setText("sin resultados")
            self.match_lbl.setStyleSheet(
                f"color:{C.get('danger', '#EF4444')}; font-size:{scf(8.5)}pt; "
                "font-weight:700; padding:0 4px;")
        else:
            self.match_lbl.setText(
                f"{total_match} resultado" + ("s" if total_match != 1 else ""))
            self.match_lbl.setStyleSheet(
                f"color:{C.get('accent2', '#10B981')}; font-size:{scf(8.5)}pt; "
                "font-weight:700; padding:0 4px;")

    def _on_search(self, text: str):
        """Filtra el árbol de manzanas y lotes según el texto buscado."""
        q = self._strip_accents(text.strip().lower())
        tokens = self._normalize_query(text)
        total_match = 0
        for i in range(self.tree.topLevelItemCount()):
            total_match += self._filtrar_manzana(
                self.tree.topLevelItem(i), q, tokens)
        self._actualizar_contador(q, total_match)

    def _goto_first_match(self):
        """Selecciona y desplaza al primer lote visible (Enter en el buscador)."""
        for i in range(self.tree.topLevelItemCount()):
            mz_item = self.tree.topLevelItem(i)
            if mz_item.isHidden():
                continue
            for j in range(mz_item.childCount()):
                ch = mz_item.child(j)
                if not ch.isHidden():
                    mz_item.setExpanded(True)
                    self.tree.setCurrentItem(ch)
                    self.tree.scrollToItem(ch)
                    return

    # Selección en el árbol
    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int):
        """— al hacer doble clic sobre un LOTE que no tenga
        Manzana, Lote o ambos, abre la ventana emergente moderna para
        completarlos. En cualquier otro caso, no interfiere con la edición
        normal (la celda «Destino» sigue siendo editable con doble clic)."""
        if item is None:
            return
        kind = item.data(0, _ROLE_KIND)
        if kind != "lote":
            return
        idx = item.data(0, _ROLE_IDX)
        if idx is None:
            return
        a = self._attrs[idx]
        falta_mz = not str(a.get("manzana", "") or "").strip()
        falta_lote = a.get("lote", None) is None
        # Si el doble clic fue sobre la columna «Destino» (3) y NO falta
        # Manzana/Lote, se respeta la edición directa del destino.
        if column == 3 and not (falta_mz or falta_lote):
            return
        # Solo abrimos el asistente cuando realmente falta Manzana o Lote,
        # salvo que el usuario haga doble clic en la primera columna (título),
        # en cuyo caso también permitimos corregir valores existentes.
        if not (falta_mz or falta_lote) and column != 0:
            return
        self._abrir_asignar_mz_lote(idx)

    def _abrir_asignar_mz_lote(self, idx: int):
        """Abre el diálogo de asignación de Manzana/Lote para el lote `idx`
        y aplica el resultado en memoria (y marca para escribir en Excel)."""
        try:
            from dialogs.asignar_mz_lote_dialog import pedir_mz_lote
        except Exception:  # pragma: no cover
            return
        a = self._attrs[idx]
        # Manzanas existentes (para sugerir en el combo).
        manzanas = []
        for at in self._attrs:
            mz = str(at.get("manzana", "") or "").strip()
            if mz and mz not in manzanas:
                manzanas.append(mz)
        fila = a.get("excel_row", "")
        hoja = a.get("sheet", "")
        desc = f"Lote (fila {fila}" + (f", hoja «{hoja}»" if hoja else "") + ")"
        res = pedir_mz_lote(
            self,
            manzana=str(a.get("manzana", "") or ""),
            lote=a.get("lote", None),
            manzanas_existentes=manzanas,
            titulo_registro=desc,
        )
        if res is None:
            return
        nueva_mz, nuevo_lote = res
        cambio_mz = str(a.get("manzana", "") or "") != nueva_mz
        cambio_lote = a.get("lote", None) != nuevo_lote
        if not (cambio_mz or cambio_lote):
            return
        a["manzana"] = nueva_mz
        a["lote"] = nuevo_lote
        # Marcar que estos campos deben escribirse en el Excel (celdas B/D).
        a["_mz_lote_editado"] = True
        self._editados.add(idx)
        # Reconstruir el árbol para reflejar el posible cambio de manzana
        # (el lote podría moverse a otro grupo) y reseleccionar el lote.
        self._populate_tree()
        self._refresh_progress()
        it = self._lote_items.get(idx)
        if it is not None:
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)

    def _on_tree_selection(self):
        items = self.tree.selectedItems()
        if not items:
            self._set_side_enabled(False)
            return
        it = items[0]
        kind = it.data(0, _ROLE_KIND)
        if kind != "lote":
            self._set_side_enabled(False)
            self.sp_hint.setText(
                "Manzana seleccionada. Use «▸ A manzana» para asignar la "
                "destino a todos sus lotes, o seleccione un lote.")
            return
        idx = it.data(0, _ROLE_IDX)
        a = self._attrs[idx]
        self.sp_manzana.setText(str(a.get("manzana", "")))
        _lote_sp = a.get("lote", "")
        self.sp_lote.setText("" if _lote_sp is None else str(_lote_sp))
        area = a.get("area", "")
        self.sp_area.setText(
            f"{float(area):,.2f}" if _is_num(area) else str(area or ""))
        cond = str(a.get("destino", "")).strip()
        self.sp_cond_cb.blockSignals(True)
        self.sp_cond_cb.setCurrentText(cond)
        self.sp_cond_cb.blockSignals(False)
        self._set_side_enabled(True)
        self.sp_hint.setText(f"Editando MZ {a.get('manzana', '')} · "
                             f"Lote {a.get('lote', '') if a.get('lote') is not None else ''}.")

    def _set_side_enabled(self, on: bool):
        for w in (self.sp_cond_cb,):
            w.setEnabled(on)

    def _on_side_cond_changed(self, _text: str):
        # Solo refleja el valor; se confirma con «Asignar a este lote».
        pass

    # Asignaciones
    def _remember_condicion(self, value: str):
        v = value.strip().upper()
        if v and v not in self._condiciones:
            self._condiciones.append(v)
            # Reutilizable durante la sesión: añadir a todos los combos.
            for cb in (self.bulk_cb, self.sp_cond_cb):
                if cb.findText(v) < 0:
                    cb.addItem(v)

    def _mark_destino_edit(self, idx: int, value: str):
        """Marca `_destino_editado` si el nuevo valor difiere del ORIGINAL
        leído del Excel; esto permite sobrescribir la celda F del Excel
        únicamente cuando la modificación fue deliberada."""
        try:
            orig = self._orig_destino.get(idx, "")
            nuevo = str(value or "").strip()
            if orig and nuevo != orig:
                self._attrs[idx]["_destino_editado"] = True
            elif nuevo == orig:
                self._attrs[idx].pop("_destino_editado", None)
        except Exception:
            pass

    def _set_condicion(self, idx: int, value: str):
        # Todos los valores de «Destino» se almacenan y muestran en
        # MAYÚSCULAS de forma consistente (predeterminados y personalizados).
        value = value.strip().upper()
        self._mark_destino_edit(idx, value)      # rastreo de edición
        self._attrs[idx]["destino"] = value
        if value:
            self._editados.add(idx)
        self._refresh_lote_item(idx)
        item = self._lote_items.get(idx)
        if item is not None and item.parent() is not None:
            self._update_manzana_counter(item.parent())

    def _assign_to_selected_lote(self):
        items = self.tree.selectedItems()
        if not items or items[0].data(0, _ROLE_KIND) != "lote":
            return
        idx = items[0].data(0, _ROLE_IDX)
        value = self.sp_cond_cb.currentText().strip()
        if not value:
            return
        self._remember_condicion(value)
        self._set_condicion(idx, value)
        self._refresh_progress()

    def _assign_to_manzana(self):
        value = self.bulk_cb.currentText().strip()
        if not value:
            return
        items = self.tree.selectedItems()
        mz_item = None
        if items:
            it = items[0]
            if it.data(0, _ROLE_KIND) == "manzana":
                mz_item = it
            elif it.parent() is not None:
                mz_item = it.parent()
        if mz_item is None:
            self.sp_hint.setText("Seleccione una manzana (o un lote de ella) "
                                 "para aplicar el destino a toda la manzana.")
            return
        self._remember_condicion(value)
        for j in range(mz_item.childCount()):
            idx = mz_item.child(j).data(0, _ROLE_IDX)
            if idx is not None:
                self._set_condicion(idx, value)
        self._update_manzana_counter(mz_item)
        self._refresh_progress()

    def _assign_to_all(self):
        value = self.bulk_cb.currentText().strip()
        if not value:
            return
        self._remember_condicion(value)
        for idx in range(len(self._attrs)):
            self._set_condicion(idx, value)
        for i in range(self.tree.topLevelItemCount()):
            self._update_manzana_counter(self.tree.topLevelItem(i))
        self._refresh_progress()

    # Progreso y validación
    def _pending_indices(self) -> List[int]:
        return [i for i, a in enumerate(self._attrs)
                if not str(a.get("destino", "")).strip()]

    def _refresh_progress(self):
        total = len(self._attrs)
        pend = len(self._pending_indices())
        done = total - pend
        pct = int(round(done / total * 100)) if total else 100
        self.pbar.setValue(pct)
        self.progress_lbl.setText(
            f"Destinos completados   {done} / {total} lotes"
            + (f"   ·   faltan {pend}" if pend else "   ·   ¡completo!"))
        # En modo REVISIÓN el botón de confirmación permanece
        # habilitado aunque queden Destinos vacíos (se pide confirmación al
        # aceptar); en el flujo clásico se exige completar todos.
        self.b_export.setEnabled(pend == 0 or self._modo_revision)
        # El buscador refleja siempre el estado actual tras cualquier
        # modificación (si hay un filtro de búsqueda por destino activo).
        if getattr(self, "search_le", None) is not None and \
                self.search_le.text().strip():
            self._reapply_search()

    def _goto_next_pending(self):
        pend = self._pending_indices()
        if not pend:
            return
        item = self._lote_items.get(pend[0])
        if item is not None:
            if item.parent() is not None:
                item.parent().setExpanded(True)
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    # Aceptar / exportar
    def _on_accept(self):
        pend = self._pending_indices()
        if pend and self._modo_revision:
            # Modo revisión: se permite confirmar con Destinos
            # vacíos, previa confirmación explícita del usuario.
            from dialogs.styled_messagebox import StyledMessageBox
            cont = StyledMessageBox.question(
                self, "Destinos vacíos",
                f"Hay {len(pend)} lote(s) con el campo «Destino» vacío.\n\n"
                "¿Desea confirmar los cambios de todas formas? El atributo "
                "se exportará vacío para esos registros.",
                ok_label="Sí, confirmar",
                cancel_label="No, seguir editando",
            )
            if not cont:
                self._goto_next_pending()
                return
            self.accept()
            return
        if pend:
            from dialogs.styled_messagebox import StyledMessageBox
            faltan = []
            for idx in pend:
                a = self._attrs[idx]
                faltan.append(f"  • MZ {a.get('manzana', '—')} · "
                              f"Lote {a.get('lote') if a.get('lote') is not None else '—'} "
                              f"(fila Excel {a.get('excel_row', '—')})")
            StyledMessageBox.warning(
                self, "Destinos incompletos",
                f"Existen {len(pend)} lote(s) sin el campo «Destino». "
                "Complete todos los registros antes de continuar.",
                detail="Lotes pendientes:\n" + "\n".join(faltan))
            self._goto_next_pending()
            return
        self.accept()

    # API pública
    def edited_attrs(self) -> List[Dict]:
        """Devuelve la lista de attrs con el campo `destino` actualizado."""
        return [dict(a) for a in self._attrs]

    def apply_to_excel(self) -> bool:
        """True si el usuario dejó marcada la casilla
        «Aplicar también al Excel» (escribir el Destino en las celdas vacías
        del Excel original). Por defecto está marcada."""
        try:
            return bool(self.chk_apply_excel.isChecked())
        except Exception:
            return False


def _is_num(v) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False
