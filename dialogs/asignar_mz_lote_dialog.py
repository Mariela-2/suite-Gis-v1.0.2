# -*- coding: utf-8 -*-
"""
asignar_mz_lote_dialog.py — Asignar Manzana y Lote
===========================================================

Ventana emergente MODERNA para completar la **Manzana** y/o el **Lote** de
un registro de Lotización que no los tenga asignados (requisito «Mejora
importante»).

Se reutiliza desde dos lugares:

  1. «Agregar Destino» (CondicionEditorDialog): al hacer doble clic sobre
     el título de un lote que no tenga Manzana, Lote o ambos.
  2. La Visualización GIS de Lotización (preview): mediante el mismo
     diálogo, invocado desde la ventana del visor.

Diseño
------
- Cabecera con degradado, icono y subtítulo contextual.
- Campo **Manzana**: combo editable con las manzanas ya existentes en el
  proyecto (se puede elegir una o escribir una nueva).
- Campo **Lote**: entrada de TEXTO (máx. 5 caracteres, admite «1A», «1AB»)
  con opción «sin lote».
- Resalta en color suave los campos que faltaban originalmente.
- Botones «Guardar cambios» / «Cancelar».

La ventana NO escribe en Excel por sí misma: devuelve los valores elegidos
mediante :meth:`resultado`. El llamador decide cómo persistirlos (en la
app y, si corresponde, en el Excel).
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QCursor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QComboBox, QLineEdit, QCheckBox, QWidget, QSizePolicy)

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


class AsignarMzLoteDialog(QDialog):
    """Diálogo modal para asignar Manzana + Lote a un registro.

    Parameters
    ----------
    parent : QWidget | None
    manzana : str
        Valor actual de la manzana (cadena vacía si falta).
    lote : int | None
        Valor actual del lote (None si falta).
    manzanas_existentes : list[str]
        Manzanas ya presentes en el proyecto, para el combo de sugerencias.
    titulo_registro : str
        Texto descriptivo del registro (p. ej. «Lote (fila 42)»), se muestra
        en el subtítulo.
    """

    def __init__(self, parent=None, manzana: str = "", lote: Optional[object] = None,
                 manzanas_existentes: Optional[List[str]] = None,
                 titulo_registro: str = ""):
        super().__init__(parent)
        self._mz_orig = str(manzana or "").strip()
        self._lote_orig = lote
        self._faltaba_mz = (self._mz_orig == "")
        self._faltaba_lote = (lote is None)
        self._manzanas = [m for m in (manzanas_existentes or []) if str(m).strip()]
        self._titulo_registro = titulo_registro
        self._resultado: Optional[Tuple[str, Optional[int]]] = None

        self.setWindowTitle("Asignar Manzana y Lote")
        self.setModal(True)
        self.setMinimumWidth(sc(430))
        self._build_ui()
        self._apply_style()

    # Construcción de la interfaz
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Cabecera con degradado
        header = QFrame()
        header.setObjectName("mzl_header")
        header.setFixedHeight(sc(74))
        hl = QVBoxLayout(header)
        hl.setContentsMargins(sc(18), sc(12), sc(18), sc(10))
        hl.setSpacing(sc(2))
        ttl = QLabel("🧩  Completar Manzana y Lote")
        ttl.setObjectName("mzl_title")
        hl.addWidget(ttl)
        sub_txt = self._titulo_registro or "Asigne la manzana y el número de lote."
        sub = QLabel(sub_txt)
        sub.setObjectName("mzl_sub")
        sub.setWordWrap(True)
        hl.addWidget(sub)
        root.addWidget(header)

        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(sc(18), sc(16), sc(18), sc(8))
        bl.setSpacing(sc(12))

        # Campo Manzana
        bl.addWidget(self._campo_label(
            "Manzana", faltaba=self._faltaba_mz))
        self.cmb_manzana = QComboBox()
        self.cmb_manzana.setEditable(True)
        self.cmb_manzana.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.cmb_manzana.addItems(self._manzanas)
        # Colocar el valor actual (si lo hay) como texto editable.
        if self._mz_orig:
            self.cmb_manzana.setCurrentText(self._mz_orig)
        else:
            self.cmb_manzana.setCurrentText("")
        self.cmb_manzana.lineEdit().setPlaceholderText(
            "Seleccione o escriba una manzana (ej.: A, B, C…)")
        self.cmb_manzana.setObjectName(
            "mzl_faltante" if self._faltaba_mz else "mzl_ok")
        bl.addWidget(self.cmb_manzana)

        # Campo Lote
        bl.addWidget(self._campo_label(
            "Lote (texto, máx. 5 caracteres)", faltaba=self._faltaba_lote))
        lote_row = QHBoxLayout()
        lote_row.setSpacing(sc(10))
        # El LOTE es de tipo TEXTO (longitud máx. 5)
        # Admite valores alfanuméricos como «1A», «1AB», «12B», además de
        # números. Se valida con una expresión regular y se normaliza a
        # MAYÚSCULAS al guardar.
        self.txt_lote = QLineEdit()
        self.txt_lote.setMaxLength(5)
        self.txt_lote.setPlaceholderText("Ej.: 1, 1A, 12B…")
        try:
            from PySide6.QtGui import QRegularExpressionValidator
            from PySide6.QtCore import QRegularExpression
            self.txt_lote.setValidator(QRegularExpressionValidator(
                QRegularExpression(r"[A-Za-z0-9\-]{0,5}"), self))
        except Exception:
            pass
        self.txt_lote.setObjectName(
            "mzl_faltante" if self._faltaba_lote else "mzl_ok")
        self.txt_lote.setMinimumHeight(sc(30))
        self.txt_lote.setSizePolicy(QSizePolicy.Policy.Expanding,
                                    QSizePolicy.Policy.Fixed)
        if self._lote_orig is not None:
            self.txt_lote.setText(str(self._lote_orig))
        lote_row.addWidget(self.txt_lote, stretch=1)

        self.chk_sin_lote = QCheckBox("Sin lote")
        self.chk_sin_lote.setToolTip(
            "Marque esta casilla si el registro no debe tener lote.")
        self.chk_sin_lote.setChecked(self._lote_orig is None)
        self.chk_sin_lote.toggled.connect(self._on_sin_lote_toggled)
        lote_row.addWidget(self.chk_sin_lote)
        bl.addLayout(lote_row)
        self._on_sin_lote_toggled(self.chk_sin_lote.isChecked())

        # Nota informativa
        nota = QLabel(
            "Los cambios se aplicarán en la aplicación y, si corresponde, "
            "se completarán automáticamente las celdas vacías del Excel.")
        nota.setObjectName("mzl_nota")
        nota.setWordWrap(True)
        bl.addWidget(nota)

        root.addWidget(body)

        # Botonera
        footer = QFrame()
        footer.setObjectName("mzl_footer")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(sc(18), sc(10), sc(18), sc(12))
        fl.setSpacing(sc(10))
        fl.addStretch()

        b_cancel = QPushButton("Cancelar")
        b_cancel.setObjectName("mzl_btn_cancel")
        b_cancel.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b_cancel.clicked.connect(self.reject)
        fl.addWidget(b_cancel)

        b_save = QPushButton("✔  Guardar cambios")
        b_save.setObjectName("mzl_btn_save")
        b_save.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        b_save.setDefault(True)
        b_save.clicked.connect(self._on_guardar)
        fl.addWidget(b_save)

        root.addWidget(footer)

    def _campo_label(self, texto: str, faltaba: bool) -> QLabel:
        suf = "  ·  (faltaba)" if faltaba else ""
        lbl = QLabel(texto + suf)
        lbl.setObjectName("mzl_faltaba_lbl" if faltaba else "mzl_field_lbl")
        return lbl

    def _on_sin_lote_toggled(self, sin: bool):
        self.txt_lote.setEnabled(not sin)

    # Estilo
    def _apply_style(self):
        accent = C.get("accent", "#3B82F6")
        accent2 = C.get("accent2", "#10B981")
        accent3 = C.get("accent3", "#8B5CF6")
        panel = C.get("panel", "#1A2535")
        inp = C.get("input", "#141F2E")
        border = C.get("border", "#2D3F55")
        text = C.get("text", "#F1F5F9")
        dim = C.get("text_dim", "#94A3B8")
        warn = C.get("warn", "#F59E0B")
        self.setStyleSheet(f"""
            QDialog {{ background:{panel}; }}
            #mzl_header {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 {accent}, stop:1 {accent3});
            }}
            #mzl_title {{ color:#FFFFFF; font-size:{scf(13)}pt; font-weight:800; }}
            #mzl_sub {{ color:rgba(255,255,255,0.90); font-size:{scf(9)}pt; }}
            #mzl_footer {{ background:{panel};
                border-top:1px solid {border}; }}
            #mzl_field_lbl {{ color:{dim}; font-size:{scf(9)}pt; font-weight:700; }}
            #mzl_faltaba_lbl {{ color:{warn}; font-size:{scf(9)}pt; font-weight:800; }}
            #mzl_nota {{ color:{C.get('text_muted', '#64748B')};
                font-size:{scf(8.3)}pt; }}
            QComboBox, QLineEdit {{
                background:{inp}; color:{text};
                border:1.5px solid {border}; border-radius:7px;
                padding:6px 10px; font-size:{scf(10)}pt; min-height:{sc(28)}px;
            }}
            QComboBox:focus, QLineEdit:focus {{ border:1.5px solid {accent}; }}
            QComboBox#mzl_faltante, QLineEdit#mzl_faltante {{
                border:1.5px solid {warn};
                background: rgba(245,158,11,0.10);
            }}
            QComboBox QAbstractItemView {{
                background:{inp}; color:{text};
                selection-background-color:{accent};
                border:1px solid {border};
            }}
            QCheckBox {{ color:{text}; font-size:{scf(9)}pt; }}
            QPushButton#mzl_btn_cancel {{
                background:{inp}; color:{text};
                border:1.5px solid {border}; border-radius:7px;
                padding:8px 16px; font-size:{scf(9.5)}pt; font-weight:600;
            }}
            QPushButton#mzl_btn_cancel:hover {{ border:1.5px solid {accent}; }}
            QPushButton#mzl_btn_save {{
                background:{accent2}; color:#FFFFFF;
                border:none; border-radius:7px;
                padding:8px 18px; font-size:{scf(9.5)}pt; font-weight:800;
            }}
            QPushButton#mzl_btn_save:hover {{ background:{accent}; }}
        """)

    # Lógica
    def _on_guardar(self):
        mz = self.cmb_manzana.currentText().strip()
        if not mz:
            # Manzana es obligatoria para poder identificar el lote.
            self.cmb_manzana.setFocus()
            self.cmb_manzana.setStyleSheet(
                self.cmb_manzana.styleSheet() +
                f"border:2px solid {C.get('danger', '#EF4444')};")
            return
        if self.chk_sin_lote.isChecked():
            lote_val: Optional[str] = None
        else:
            # LOTE como TEXTO normalizado (MAYÚSCULAS, sin espacios).
            lote_val = self.txt_lote.text().strip().replace(" ", "").upper()
            if not lote_val:
                self.txt_lote.setFocus()
                self.txt_lote.setStyleSheet(
                    self.txt_lote.styleSheet() +
                    f"border:2px solid {C.get('danger', '#EF4444')};")
                return
        self._resultado = (mz, lote_val)
        self.accept()

    # API pública
    def resultado(self) -> Optional[Tuple[str, Optional[str]]]:
        """Devuelve (manzana, lote_texto|None) si se guardó, o None si se canceló."""
        return self._resultado


def pedir_mz_lote(parent, manzana: str = "", lote: Optional[object] = None,
                  manzanas_existentes: Optional[List[str]] = None,
                  titulo_registro: str = "") -> Optional[Tuple[str, Optional[str]]]:
    """Atajo: abre el diálogo modal y devuelve (manzana, lote) o None.

    Uso::

        res = pedir_mz_lote(self, manzana="", lote=None,
                            manzanas_existentes=["A", "B", "C"],
                            titulo_registro="Lote (fila 42, hoja 'Coord')")
        if res is not None:
            nueva_mz, nuevo_lote = res
    """
    dlg = AsignarMzLoteDialog(
        parent, manzana=manzana, lote=lote,
        manzanas_existentes=manzanas_existentes,
        titulo_registro=titulo_registro)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.resultado()
    return None
