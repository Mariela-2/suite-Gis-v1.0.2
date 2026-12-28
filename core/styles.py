# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from config.colors import _PREFS
from core.scaling import sc, scf


def build_stylesheet(c: dict) -> str:
    """Construye el stylesheet completo aplicando el factor de escala
    automáticamente a TODOS los píxeles y tamaños de fuente."""
    return f"""
/* ─── BASE ─── */
QMainWindow, QDialog, QWidget {{
    background-color: {c['bg']};
    color: {c['text']};
    font-family: "Segoe UI", "Inter", "SF Pro Text", Arial, sans-serif;
    font-size: {scf(10)}pt;
    font-weight: 400;
}}

/* ─── TABS ─── */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    border-radius: 0px {sc(10)}px {sc(10)}px {sc(10)}px;
    background: {c['panel']};
    margin-top: -1px;
}}
QTabBar {{
    background: transparent;
    border: none;
}}
QTabBar::tab {{
    background: {c['tab_idle']};
    color: {c['text_dim']};
    padding: {sc(11)}px {sc(26)}px;
    border: 1px solid {c['border']};
    border-bottom: none;
    border-radius: {sc(9)}px {sc(9)}px 0px 0px;
    min-width: {sc(180)}px;
    font-weight: 600;
    font-size: {scf(10)}pt;
    margin-right: {sc(3)}px;
}}
QTabBar::tab:selected {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {c['tab_act']}, stop:1 #1D4ED8);
    color: #FFFFFF;
    border-color: {c['tab_act']};
    border-bottom: {sc(3)}px solid {c['accent2']};
    font-size: {scf(10.5)}pt;
    font-weight: 700;
}}
QTabBar::tab:hover:!selected {{
    background: {c['border']};
    color: {c['text']};
}}

/* ─── GROUP BOX ─── */
QGroupBox {{
    border: {sc(1.5)}px solid {c['border']};
    border-radius: {sc(12)}px;
    margin-top: {sc(16)}px;
    padding: {sc(16)}px {sc(14)}px {sc(12)}px {sc(14)}px;
    background: {c['panel']};
    font-weight: 700;
    font-size: {scf(9.5)}pt;
    color: {c['text_dim']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: {sc(14)}px;
    padding: {sc(2)}px {sc(10)}px;
    background: {c['panel']};
    border-radius: {sc(5)}px;
    color: {c['accent']};
    font-size: {scf(9)}pt;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}}

/* ─── INPUTS ─── */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {c['input']};
    color: {c['text']};
    border: {sc(1.5)}px solid {c['border']};
    border-radius: {sc(8)}px;
    padding: {sc(7)}px {sc(11)}px;
    selection-background-color: {c['accent']};
    font-size: {scf(10)}pt;
    min-height: {sc(23)}px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: {sc(2)}px solid {c['accent']};
    background: {c['panel2']};
    outline: none;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{
    border: {sc(1.5)}px solid {c['accent']};
}}
QComboBox:!editable {{
    color: {c['text']};
}}
QComboBox QAbstractItemView {{
    background: {c['panel']};
    color: {c['text']};
    selection-background-color: {c['accent']};
    border: 1px solid {c['border']};
    border-radius: {sc(8)}px;
    padding: {sc(4)}px;
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    padding: {sc(8)}px {sc(14)}px;
    border-radius: {sc(5)}px;
    min-height: {sc(28)}px;
}}
QComboBox QAbstractItemView::item:hover {{
    background: {c['border']};
}}
QComboBox QAbstractItemView::item:selected {{
    background: {c['accent']};
    color: #FFFFFF;
}}

/* ─── BOTONES GENERAL ─── */
QPushButton {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {c['accent']}, stop:1 #2563EB);
    color: white;
    border: none;
    border-radius: {sc(9)}px;
    padding: {sc(9)}px {sc(20)}px;
    font-weight: 700;
    font-size: {scf(9.5)}pt;
    letter-spacing: 0.3px;
    min-height: {sc(20)}px;
}}
QPushButton:hover {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #60A5FA, stop:1 {c['accent']});
}}
QPushButton:pressed {{
    background: #1D4ED8;
    padding-top: {sc(10)}px;
    padding-bottom: {sc(8)}px;
}}
QPushButton:disabled {{
    background: {c['border']};
    color: {c['text_muted']};
}}
QPushButton#btn_danger {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {c['danger']}, stop:1 #B91C1C);
}}
QPushButton#btn_danger:hover {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #F87171, stop:1 {c['danger']});
}}
QPushButton#btn_warn {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {c['warn']}, stop:1 #B45309);
    color: #0F172A;
}}
QPushButton#btn_warn:hover {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #FCD34D, stop:1 {c['warn']});
}}
QPushButton#btn_accent2 {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 {c['accent2']}, stop:1 #059669);
    color: {c['text_dim2']};
}}
QPushButton#btn_accent2:hover {{
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #34D399, stop:1 {c['accent2']});
    color: {c['text']};
}}
QPushButton#btn_accent2:disabled {{
    background: {c['border']};
    color: {c['text_muted']};
}}
QPushButton#btn_dark {{
    background: {c['border']};
    color: {c['text']};
    border: 1px solid {c['border2']};
}}
QPushButton#btn_dark:hover {{
    background: {c['border2']};
}}
QPushButton#btn_small {{
    padding: {sc(5)}px {sc(12)}px;
    font-size: {scf(8.5)}pt;
    border-radius: {sc(6)}px;
    min-height: {sc(16)}px;
}}
QPushButton#btn_icon {{
    background: transparent;
    border: 1px solid {c['border']};
    border-radius: {sc(7)}px;
    padding: {sc(5)}px {sc(10)}px;
    color: {c['text_dim']};
    font-size: {scf(9)}pt;
}}
QPushButton#btn_icon:hover {{
    background: {c['border']};
    color: {c['text']};
    border-color: {c['accent']};
}}

/* ─── PROGRESS BAR ─── */
/* ─── PROGRESS BAR ─── */
QProgressBar {{
    border: 1px solid {c['border']};
    border-radius: {sc(6)}px;
    background: {c['input']};
    height: {sc(14)}px;
    text-align: center;
    font-size: {scf(7.5)}pt;
    font-weight: 700;
    color: {c['text_dim']};
    letter-spacing: 0.5px;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
        stop:0 #1E40AF, stop:0.4 #2563EB, stop:0.7 #1D4ED8, stop:1 #1E3A8A);
    border-radius: {sc(5)}px;
    margin: {sc(1)}px;
}}

/* ─── LOG / TEXT AREAS ─── */
QPlainTextEdit, QTextEdit {{
    background: {c['log_bg']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: {sc(10)}px;
    font-family: "Cascadia Code", "Fira Code", "Consolas", "Courier New", monospace;
    font-size: {scf(9)}pt;
    line-height: 1.5;
    padding: {sc(8)}px;
    selection-background-color: {c['accent']};
}}

/* ─── LABELS ─── */
QLabel#title_label {{
    font-size: {scf(13)}pt;
    font-weight: 800;
    color: {c['accent']};
    padding: {sc(4)}px 0;
    letter-spacing: 0.5px;
}}
QLabel#subtitle_label {{
    font-size: {scf(12)}pt;
    font-weight: 700;
    color: {c['accent2']};
    padding: {sc(4)}px 0;
}}
QLabel#section_label {{
    font-size: {scf(9)}pt;
    font-weight: 700;
    color: {c['text_dim']};
    text-transform: uppercase;
    letter-spacing: 1px;
    padding: {sc(2)}px 0;
}}
QLabel#hint_label {{
    color: {c['warn']};
    font-size: {scf(8.5)}pt;
    font-style: italic;
}}
QLabel#metric_label {{
    color: {c['accent2']};
    font-weight: 700;
    font-size: {scf(11)}pt;
}}
QLabel#log_header {{
    font-size: {scf(9)}pt;
    font-weight: 800;
    color: {c['text_dim']};
    letter-spacing: 1px;
    padding: {sc(4)}px 0 {sc(2)}px 0;
    text-transform: uppercase;
}}
QLabel#status_ok {{
    color: {c['success']};
    font-weight: 700;
    font-size: {scf(9)}pt;
    padding: {sc(2)}px {sc(8)}px;
    border-radius: {sc(5)}px;
    background: transparent;
}}
QLabel#status_err {{
    color: {c['danger']};
    font-weight: 700;
    font-size: {scf(9)}pt;
}}
QLabel#event_counter {{
    color: {c['accent3']};
    font-size: {scf(8.5)}pt;
    font-weight: 700;
    padding: {sc(2)}px {sc(8)}px;
    background: {c['panel2']};
    border-radius: {sc(10)}px;
    border: 1px solid {c['border']};
}}

/* ─── CHECKBOX ─── */
QCheckBox {{
    color: {c['text']};
    spacing: {sc(8)}px;
    font-size: {scf(10)}pt;
}}
QCheckBox::indicator {{
    width: {sc(18)}px; height: {sc(18)}px;
    border: {sc(2)}px solid {c['border']};
    border-radius: {sc(5)}px;
    background: {c['input']};
}}
QCheckBox::indicator:checked {{
    background: {c['accent']};
    border-color: {c['accent']};
}}
QCheckBox::indicator:hover {{
    border-color: {c['accent']};
}}

/* ─── SCROLLBARS ─── */
QScrollBar:vertical {{
    background: {c['bg']};
    width: {sc(8)}px;
    border-radius: {sc(4)}px;
    margin: {sc(2)}px;
}}
QScrollBar::handle:vertical {{
    background: {c['border']};
    border-radius: {sc(4)}px;
    min-height: {sc(30)}px;
}}
QScrollBar::handle:vertical:hover {{
    background: {c['accent']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: {c['bg']};
    height: {sc(8)}px;
    border-radius: {sc(4)}px;
    margin: {sc(2)}px;
}}
QScrollBar::handle:horizontal {{
    background: {c['border']};
    border-radius: {sc(4)}px;
    min-width: {sc(30)}px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {c['accent']};
}}

/* ─── MENU ─── */
QMenuBar {{
    background: {c['hdr_bg']};
    color: {c['text']};
    border-bottom: 1px solid {c['border']};
    font-size: {scf(9.5)}pt;
    padding: {sc(2)}px {sc(4)}px;
}}
QMenuBar::item {{
    padding: {sc(5)}px {sc(12)}px;
    border-radius: {sc(5)}px;
}}
QMenuBar::item:selected {{
    background: {c['accent']};
    color: white;
}}
QMenu {{
    background: {c['panel']};
    color: {c['text']};
    border: 1px solid {c['border']};
    border-radius: {sc(10)}px;
    padding: {sc(6)}px;
}}
QMenu::item {{
    padding: {sc(8)}px {sc(20)}px {sc(8)}px {sc(14)}px;
    border-radius: {sc(6)}px;
    font-size: {scf(9.5)}pt;
}}
QMenu::item:selected {{
    background: {c['accent']};
    color: white;
}}
QMenu::separator {{
    height: 1px;
    background: {c['border']};
    margin: {sc(4)}px {sc(8)}px;
}}

/* ─── STATUS BAR ─── */
QStatusBar {{
    background: {c['hdr_bg']};
    color: {c['text_dim']};
    font-size: {scf(8.5)}pt;
    border-top: 1px solid {c['border']};
    padding: {sc(2)}px {sc(8)}px;
}}

/* ─── SPLITTER ─── */
QSplitter::handle {{
    background: {c['border']};
    border-radius: {sc(2)}px;
}}

/* ─── FRAME CARDS ─── */
QFrame#card_frame {{
    background: {c['card_bg']};
    border: 1px solid {c['border']};
    border-radius: {sc(10)}px;
    padding: {sc(8)}px;
}}
QFrame#separator_h {{
    background: {c['border']};
    border: none;
    max-height: 2px;
    min-height: 2px;
}}
QFrame#main_header {{
    background: {c['bg']};
    border-bottom: {sc(2)}px solid {c['accent']};
    border-radius: 0px;
}}
QFrame#log_toolbar {{
    background: {c['panel2']};
    border-bottom: 1px solid {c['border']};
    border-radius: {sc(8)}px {sc(8)}px 0px 0px;
    padding: {sc(3)}px {sc(6)}px;
}}
QFrame#log_container {{
    background: {c['log_bg']};
    border: {sc(1.5)}px solid {c['border']};
    border-radius: {sc(10)}px;
}}
QFrame#result_box {{
    background: {c['panel2']};
    border: {sc(1.5)}px solid {c['accent2']};
    border-radius: {sc(10)}px;
    padding: {sc(10)}px;
}}
QFrame#warning_box {{
    background: {c['panel2']};
    border: {sc(1.5)}px solid {c['warn']};
    border-left: {sc(5)}px solid {c['warn']};
    border-radius: {sc(8)}px;
}}
QFrame#info_card {{
    background: {c['card_bg']};
    border: 1px solid {c['border']};
    border-left: {sc(4)}px solid {c['accent']};
    border-radius: {sc(8)}px;
}}

/* ─── TOOLTIP ─── */
QToolTip {{
    background: {c['panel']};
    color: {c['text']};
    border: 1px solid {c['accent']};
    border-radius: {sc(8)}px;
    padding: {sc(8)}px {sc(12)}px;
    font-size: {scf(9)}pt;
    opacity: 240;
}}

/* ─── DIALOG ─── */
QDialog {{
    background: {c['bg']};
    border-radius: {sc(12)}px;
}}
QDialogButtonBox QPushButton {{
    min-width: {sc(90)}px;
}}

/* ─── TOOL BUTTON ─── */
QToolButton {{
    background: transparent;
    border: 1px solid {c['border']};
    border-radius: {sc(6)}px;
    padding: {sc(4)}px {sc(8)}px;
    color: {c['text_dim']};
    font-size: {scf(8.5)}pt;
}}
QToolButton:hover {{
    background: {c['border']};
    color: {c['text']};
    border-color: {c['accent']};
}}
QToolButton:pressed {{
    background: {c['accent']};
    color: white;
}}
"""


def _set_pointer(widget):
    """Aplica cursor tipo manito (pointer) a un widget interactivo."""
    widget.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))


def _add_tooltip(widget, text: str):
    """Tooltip profesional con texto descriptivo. Respeta configuración global."""
    widget.setToolTip(text if _PREFS.get("tooltips_enabled", True) else "")
