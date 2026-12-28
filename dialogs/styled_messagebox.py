# -*- coding: utf-8 -*-
"""
dialogs/styled_messagebox.py
MessageBox personalizado con tema oscuro consistente con el resto de la
aplicación. Reemplaza a QMessageBox para mejorar la legibilidad (los
QMessageBox por defecto se renderizaban con fondo blanco en Windows,
ilegibles bajo el tema oscuro de Suite GIS).
Ofrece:
• Tema oscuro coherente con C[*] de config.colors
• Iconos grandes a la izquierda (✅ ⚠ ❌ ℹ ❓)
• Botones con estilo de la app
• API estática estilo QMessageBox (info, warning, error, question, success)
Uso:
from dialogs.styled_messagebox import StyledMessageBox
StyledMessageBox.information(self, "Título", "Mensaje")
StyledMessageBox.warning(self, "Aviso", "Mensaje")
StyledMessageBox.critical(self, "Error", "Mensaje")
StyledMessageBox.success(self, "Hecho", "Operación completada")
ok = StyledMessageBox.question(self, "Confirmar", "¿Continuar?")
"""
from __future__ import annotations
from typing import Optional, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QFont
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QTextEdit, QSizePolicy, QWidget,
)

try:
    from config.colors import C
except Exception:  # fallback paleta mínima
    C = {
        "panel":     "#1A2535",
        "panel2":    "#1E2D40",
        "input":     "#141F2E",
        "accent":    "#3B82F6",
        "accent2":   "#10B981",
        "danger":    "#EF4444",
        "warn":      "#F59E0B",
        "success":   "#22C55E",
        "text":      "#F1F5F9",
        "text_dim":  "#94A3B8",
        "text_muted":"#64748B",
        "border":    "#2D3F55",
    }

try:
    from core.scaling import sc, scf
except Exception:
    def sc(v): return int(v)
    def scf(v): return float(v)


class StyledMessageBox(QDialog):
    """MessageBox personalizado con tema oscuro."""

    # Constantes de tipo. Los nombres llevan el prefijo TYPE_ para no
    # coincidir (ignorando mayúsculas) con los métodos de clase
    # information/success/warning/error/question.
    TYPE_INFO     = "info"
    TYPE_WARNING  = "warning"
    TYPE_ERROR    = "error"
    TYPE_SUCCESS  = "success"
    TYPE_QUESTION = "question"

    # Alias retro-compatible (INFO no choca con ningún método de clase).
    INFO = TYPE_INFO

    _ICONS = {
        TYPE_INFO:     ("ℹ",  C.get("accent",  "#3B82F6")),
        TYPE_WARNING:  ("⚠",  C.get("warn",    "#F59E0B")),
        TYPE_ERROR:    ("❌", C.get("danger",  "#EF4444")),
        TYPE_SUCCESS:  ("✅", C.get("success", "#22C55E")),
        TYPE_QUESTION: ("❓", C.get("accent",  "#3B82F6")),
    }

    def __init__(self,
                 parent: Optional[QWidget] = None,
                 title: str = "Mensaje",
                 message: str = "",
                 box_type: str = TYPE_INFO,
                 detail: Optional[str] = None,
                 buttons: Optional[List[Tuple[str, str]]] = None):
        """
        Parameters
        ----------
        title    : Título de la ventana.
        message  : Mensaje principal (admite saltos de línea con \\n).
        box_type : Uno de StyledMessageBox.TYPE_INFO / TYPE_WARNING / TYPE_ERROR /
                   TYPE_SUCCESS / TYPE_QUESTION.
        detail   : Texto adicional opcional mostrado en un área desplazable.
        buttons  : Lista de tuplas (label, role) donde role ∈
                   {"ok", "cancel", "accent", "danger", "warn", "success"}.
                   Si es None se usa solo "Aceptar".
                   El último botón se selecciona como default.
        """
        super().__init__(parent)
        self._result_role: Optional[str] = None
        self._box_type = box_type if box_type in self._ICONS else self.TYPE_INFO

        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(sc(420))
        self.setMaximumWidth(sc(720))
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)

        self._apply_root_style()
        self._build_ui(title, message, detail, buttons)

    # Estilo raíz
    def _apply_root_style(self):
        self.setStyleSheet(f"""
            QDialog {{
                background: {C.get('panel', '#1A2535')};
                border: 1px solid {C.get('border', '#2D3F55')};
                border-radius: 10px;
            }}
            QLabel {{
                color: {C.get('text', '#F1F5F9')};
                background: transparent;
            }}
            QTextEdit {{
                background: {C.get('input', '#141F2E')};
                color: {C.get('text', '#F1F5F9')};
                border: 1px solid {C.get('border', '#2D3F55')};
                border-radius: 6px;
                padding: 6px;
                font-family: Consolas, monospace;
                font-size: 8.5pt;
            }}
        """)

    # Construcción de la UI
    def _build_ui(self, title: str, message: str,
                  detail: Optional[str],
                  buttons: Optional[List[Tuple[str, str]]]):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(sc(0), sc(0), sc(0), sc(0))
        outer.setSpacing(0)

        # Header coloreado por tipo
        icon_char, accent = self._ICONS[self._box_type]
        header = QFrame()
        header.setStyleSheet(f"""
            QFrame {{
                background: {self._header_bg(accent)};
                border: none;
                border-top-left-radius: 10px;
                border-top-right-radius: 10px;
                border-bottom: 1px solid {C.get('border', '#2D3F55')};
            }}
        """)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(sc(16), sc(12), sc(16), sc(12))
        hl.setSpacing(sc(12))

        icon_lbl = QLabel(icon_char)
        icon_lbl.setStyleSheet(f"color:{accent}; font-size:{scf(22)}pt; font-weight:800; background:transparent;")
        icon_lbl.setFixedWidth(sc(34))
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(icon_lbl)

        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(f"color:{accent}; font-size:{scf(11.5)}pt; font-weight:800; background:transparent;")
        title_lbl.setWordWrap(True)
        hl.addWidget(title_lbl, stretch=1)

        outer.addWidget(header)

        # Cuerpo con el mensaje
        body = QFrame()
        body.setStyleSheet(f"QFrame {{ background:{C.get('panel', '#1A2535')}; border:none; }}")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(sc(20), sc(16), sc(20), sc(10))
        bl.setSpacing(sc(10))

        msg_lbl = QLabel(message)
        msg_lbl.setStyleSheet(f"color:{C.get('text', '#F1F5F9')}; font-size:{scf(10)}pt; line-height:1.4;")
        msg_lbl.setWordWrap(True)
        msg_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        msg_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bl.addWidget(msg_lbl)

        if detail:
            det = QTextEdit()
            det.setReadOnly(True)
            det.setPlainText(detail)
            det.setMinimumHeight(sc(80))
            det.setMaximumHeight(sc(200))
            bl.addWidget(det)

        outer.addWidget(body, stretch=1)

        # Barra de botones
        btn_bar = QFrame()
        btn_bar.setStyleSheet(f"""
            QFrame {{
                background: {C.get('panel2', '#1E2D40')};
                border: none;
                border-bottom-left-radius: 10px;
                border-bottom-right-radius: 10px;
                border-top: 1px solid {C.get('border', '#2D3F55')};
            }}
        """)
        bbl = QHBoxLayout(btn_bar)
        bbl.setContentsMargins(sc(14), sc(10), sc(14), sc(10))
        bbl.setSpacing(sc(8))
        bbl.addStretch()

        if not buttons:
            buttons = [("Aceptar", "ok")]

        for idx, (label, role) in enumerate(buttons):
            b = QPushButton(label)
            b.setStyleSheet(self._btn_style(role))
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setMinimumHeight(sc(32))
            b.setMinimumWidth(sc(100))
            b.clicked.connect(lambda _=False, r=role: self._on_clicked(r))
            if idx == len(buttons) - 1:
                b.setDefault(True)
                b.setAutoDefault(True)
            bbl.addWidget(b)

        outer.addWidget(btn_bar)

    def _header_bg(self, accent: str) -> str:
        """Fondo del header: gradiente sutil basado en el color del icono."""
        return (
            "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            f"stop:0 {C.get('panel2', '#1E2D40')}, "
            f"stop:1 {C.get('panel', '#1A2535')})"
        )

    def _btn_style(self, role: str) -> str:
        roles = {
            "ok":      (C.get("accent2",  "#10B981"), "#FFFFFF", C.get("success", "#22C55E")),
            "accent":  (C.get("accent",   "#3B82F6"), "#FFFFFF", "#2563EB"),
            "danger":  (C.get("danger",   "#EF4444"), "#FFFFFF", "#DC2626"),
            "warn":    (C.get("warn",     "#F59E0B"), "#0F1923", "#D97706"),
            "success": (C.get("success",  "#22C55E"), "#FFFFFF", "#16A34A"),
            "cancel":  (C.get("input",    "#141F2E"),
                        C.get("text",     "#F1F5F9"),
                        C.get("border",   "#2D3F55")),
        }
        bg, fg, hover = roles.get(role, roles["cancel"])
        return f"""
            QPushButton {{
                background:{bg};
                color:{fg};
                border:1px solid {C.get('border', '#2D3F55')};
                border-radius:6px;
                padding:6px 16px;
                font-size:{scf(9.5)}pt;
                font-weight:700;
            }}
            QPushButton:hover  {{ background:{hover}; }}
            QPushButton:pressed{{ background:{bg};   padding-top:7px; }}
            QPushButton:focus  {{ outline:none; border:1px solid {C.get('accent', '#3B82F6')}; }}
        """

    def _on_clicked(self, role: str):
        self._result_role = role
        if role == "cancel":
            self.reject()
        else:
            self.accept()

    # API estática (drop-in para QMessageBox)
    @classmethod
    def information(cls, parent, title: str, message: str, detail: Optional[str] = None) -> str:
        dlg = cls(parent, title, message, cls.TYPE_INFO, detail=detail,
                  buttons=[("Aceptar", "ok")])
        dlg.exec()
        return dlg._result_role or "ok"

    @classmethod
    def success(cls, parent, title: str, message: str, detail: Optional[str] = None) -> str:
        dlg = cls(parent, title, message, cls.TYPE_SUCCESS, detail=detail,
                  buttons=[("Aceptar", "success")])
        dlg.exec()
        return dlg._result_role or "ok"

    @classmethod
    def warning(cls, parent, title: str, message: str, detail: Optional[str] = None) -> str:
        dlg = cls(parent, title, message, cls.TYPE_WARNING, detail=detail,
                  buttons=[("Aceptar", "warn")])
        dlg.exec()
        return dlg._result_role or "ok"

    @classmethod
    def critical(cls, parent, title: str, message: str, detail: Optional[str] = None) -> str:
        dlg = cls(parent, title, message, cls.TYPE_ERROR, detail=detail,
                  buttons=[("Aceptar", "danger")])
        dlg.exec()
        return dlg._result_role or "ok"

    # Alias: muchos sitios usan .error / .warn
    error = critical

    @classmethod
    def question(cls, parent, title: str, message: str,
                 ok_label: str = "Aceptar",
                 cancel_label: str = "Cancelar") -> bool:
        """Devuelve True si el usuario aceptó, False si canceló."""
        dlg = cls(parent, title, message, cls.TYPE_QUESTION,
                  buttons=[(cancel_label, "cancel"), (ok_label, "ok")])
        dlg.exec()
        return dlg._result_role == "ok"

    @classmethod
    def confirm_destructive(cls, parent, title: str, message: str,
                            confirm_label: str = "Continuar",
                            cancel_label: str = "Cancelar") -> bool:
        """Diálogo de confirmación para acciones destructivas (rojo)."""
        dlg = cls(parent, title, message, cls.TYPE_WARNING,
                  buttons=[(cancel_label, "cancel"), (confirm_label, "danger")])
        dlg.exec()
        return dlg._result_role == "danger"
