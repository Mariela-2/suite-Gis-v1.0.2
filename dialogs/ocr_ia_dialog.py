# -*- coding: utf-8 -*-
"""
Diálogo «OCR / IA».
Muestra al usuario un prompt optimizado para que un modelo de IA (Qwen)
extraiga, a partir de la imagen de un plano catastral, las tablas de
coordenadas en formato CSV listo para pegar en el Excel que alimenta a Suite
GIS.
Organización de prompts:
Un selector interactivo permite elegir entre los distintos tipos de
prompt disponibles:
• Polígonos en General
• Solo Coordenadas
• Lotizaciones
Al seleccionar un tipo, el editor de texto y el botón «Copiar Prompt» se
actualizan automáticamente con el prompt correspondiente.
Funcionalidades:
• Selector de tipo de prompt mediante tarjetas seleccionables.
• Vista del prompt completo en un editor de solo-lectura con scroll.
• Botón «Copiar Prompt» con feedback visual al portapapeles.
• Botón «Abrir Qwen Chat» que lanza el navegador predeterminado.
• Diseño moderno, coherente con el resto de Suite GIS.
"""
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QFont
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                                QPushButton, QFrame, QPlainTextEdit,
                                QSizePolicy, QButtonGroup)

from config.colors import C
from core.icon import create_app_icon
from core.scaling import sc, scf, screen_info
from dialogs.ocr_prompts import OCR_PROMPTS, QWEN_URL


# Compatibilidad: algunos módulos externos importaban PROMPT_OCR_IA / QWEN_URL
# desde este archivo. Se mantienen como alias para no romper esas referencias.
PROMPT_OCR_IA = OCR_PROMPTS[0]["prompt"]


class _PromptCard(QPushButton):
    """Tarjeta seleccionable (checkable) que representa un tipo de prompt."""

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.key = item["key"]
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(sc(58))
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setToolTip(item["desc"])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(sc(12), sc(8), sc(12), sc(8))
        lay.setSpacing(sc(2))

        top = QLabel(f"{item['icon']}  {item['title']}")
        top.setStyleSheet(
            f"font-weight: 800; font-size: {scf(10)}pt; background: transparent;"
        )
        top.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        desc = QLabel(item["desc"])
        desc.setWordWrap(True)
        desc.setStyleSheet(
            f"color: {C['text_dim']}; font-size: {scf(8)}pt; background: transparent;"
        )
        desc.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        lay.addWidget(top)
        lay.addWidget(desc)


class DlgOcrIA(QDialog):
    """Ventana «OCR / IA»: selector de prompt + copia al portapapeles + IA."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🤖  OCR / IA — Suite GIS v1.0.2")
        self.setWindowIcon(create_app_icon())

        # Permitir maximizar / minimizar y redimensionar libremente la ventana
        # (por defecto un QDialog no muestra los botones de maximizar/minimizar).
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowType.WindowMinimizeButtonHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        # El tamaño se controla con setMinimumSize más abajo; sin tope superior
        # para que el usuario pueda agrandar la ventana arrastrando sus bordes.
        self.setSizeGripEnabled(True)

        # Prompt activo (por defecto, el primero del catálogo).
        self._prompts = list(OCR_PROMPTS)
        self._active_key = self._prompts[0]["key"]
        self._cards: list[_PromptCard] = []

        # Tamaño responsivo
        sw, sh, _, _, _ = screen_info()
        self.resize(min(sc(860), int(sw * 0.85)), min(sc(720), int(sh * 0.85)))
        self.setMinimumSize(sc(660), sc(520))

        # Layout principal
        lay = QVBoxLayout(self)
        lay.setSpacing(0)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(self._build_header())
        lay.addWidget(self._build_body(), stretch=1)
        lay.addWidget(self._build_footer())

        self._apply_style()

        # Seleccionar la tarjeta inicial.
        if self._cards:
            self._cards[0].setChecked(True)
            self._on_prompt_selected(self._active_key)

    # Texto del prompt activo
    def _active_prompt_text(self) -> str:
        for item in self._prompts:
            if item["key"] == self._active_key:
                return item["prompt"]
        return self._prompts[0]["prompt"]

    # CABECERA
    def _build_header(self) -> QFrame:
        hdr = QFrame()
        hdr.setObjectName("ocr_header")
        hdr.setStyleSheet(f"""
            QFrame#ocr_header {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {C['panel2']}, stop:1 {C['panel']});
                border-bottom: 2px solid {C['accent']};
            }}
        """)
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(sc(22), sc(14), sc(22), sc(14))
        h_lay.setSpacing(sc(14))

        icon = QLabel("🤖")
        icon.setStyleSheet(f"font-size: {scf(28)}pt;")

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("OCR / IA — Extracción de coordenadas con IA")
        title.setStyleSheet(
            f"font-size: {scf(15)}pt; font-weight: 800; color: {C['text']};"
        )
        sub = QLabel("Convierta planos catastrales en CSV listo para Suite GIS")
        sub.setStyleSheet(f"font-size: {scf(9)}pt; color: #94A3B8;")
        title_box.addWidget(title)
        title_box.addWidget(sub)

        h_lay.addWidget(icon)
        h_lay.addLayout(title_box)
        h_lay.addStretch()

        badge = QLabel("  v1.0.2  ")
        badge.setStyleSheet(
            f"background: {C['accent']}; color: white; font-weight: 800; "
            f"font-size: {scf(8.5)}pt; padding: 4px 10px; border-radius: 10px;"
        )
        h_lay.addWidget(badge)
        return hdr

    # CUERPO
    def _build_body(self) -> QFrame:
        body = QFrame()
        body.setObjectName("ocr_body")
        body.setStyleSheet(f"QFrame#ocr_body {{ background: {C['bg']}; }}")
        b_lay = QVBoxLayout(body)
        b_lay.setContentsMargins(sc(22), sc(16), sc(22), sc(10))
        b_lay.setSpacing(sc(12))

        # Selector de tipo de prompt
        b_lay.addWidget(self._build_prompt_selector())

        # Tarjeta de pasos rápidos
        steps = QFrame()
        steps.setObjectName("ocr_card")
        steps.setStyleSheet(
            f"QFrame#ocr_card {{ background: {C['card_bg']}; "
            f"border: 1px solid {C['border']}; "
            f"border-left: 4px solid {C['accent2']}; "
            f"border-radius: 10px; }}"
        )
        s_lay = QVBoxLayout(steps)
        s_lay.setContentsMargins(sc(14), sc(10), sc(14), sc(10))
        s_lay.setSpacing(sc(6))
        s_title = QLabel("📋  Cómo usar el OCR / IA")
        s_title.setStyleSheet(
            f"color: {C['accent2']}; font-weight: 800; font-size: {scf(10.5)}pt;"
        )
        s_lay.addWidget(s_title)

        for n, txt in [
            ("1", "Elija el tipo de prompt según el plano que va a procesar."),
            ("2", "Pulse «Copiar Prompt» para copiar las instrucciones al portapapeles."),
            ("3", "Pulse «Abrir Qwen Chat», adjunte la imagen del plano y pegue el prompt."),
            ("4", "Copie el CSV generado y péguelo en su Excel para Suite GIS."),
        ]:
            row = QHBoxLayout()
            row.setSpacing(sc(10))
            num = QLabel(n)
            num.setFixedSize(sc(24), sc(24))
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setStyleSheet(
                f"background: {C['accent']}; color: white; font-weight: 800; "
                f"font-size: {scf(9.5)}pt; border-radius: {sc(12)}px;"
            )
            desc = QLabel(txt)
            desc.setWordWrap(True)
            desc.setStyleSheet(
                f"color: {C['text']}; font-size: {scf(9.5)}pt;"
            )
            row.addWidget(num)
            row.addWidget(desc, stretch=1)
            wrap = QFrame()
            wrap.setLayout(row)
            s_lay.addWidget(wrap)

        b_lay.addWidget(steps)

        # Etiqueta del prompt (dinámica según selección)
        self.lbl_prompt = QLabel("📝  Prompt predefinido para la IA")
        self.lbl_prompt.setStyleSheet(
            f"color: {C['text']}; font-weight: 800; font-size: {scf(10.5)}pt; "
            "padding-top: 4px;"
        )
        b_lay.addWidget(self.lbl_prompt)

        # Editor de texto (solo lectura)
        self.txt_prompt = QPlainTextEdit()
        self.txt_prompt.setPlainText(self._active_prompt_text())
        self.txt_prompt.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(scf(8.8))
        self.txt_prompt.setFont(mono)
        self.txt_prompt.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Expanding)
        self.txt_prompt.setStyleSheet(f"""
            QPlainTextEdit {{
                background: {C['panel2']};
                color: {C['text']};
                border: 1px solid {C['border']};
                border-radius: 8px;
                padding: 10px;
                selection-background-color: {C['accent']};
            }}
        """)
        b_lay.addWidget(self.txt_prompt, stretch=1)

        # Botones de acción
        actions = QHBoxLayout()
        actions.setSpacing(sc(10))

        self.btn_copy = QPushButton("📋  Copiar Prompt")
        self.btn_copy.setObjectName("btn_primary")
        self.btn_copy.setMinimumHeight(sc(38))
        self.btn_copy.setMinimumWidth(sc(180))
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.setToolTip("Copia el prompt seleccionado al portapapeles del sistema")
        self.btn_copy.clicked.connect(self._copy_prompt)

        self.btn_open = QPushButton("🌐  Abrir Qwen Chat")
        self.btn_open.setObjectName("btn_secondary")
        self.btn_open.setMinimumHeight(sc(38))
        self.btn_open.setMinimumWidth(sc(180))
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.setToolTip(f"Abre {QWEN_URL} en su navegador predeterminado")
        self.btn_open.clicked.connect(self._open_qwen)

        actions.addWidget(self.btn_copy)
        actions.addWidget(self.btn_open)
        actions.addStretch()

        # Etiqueta de feedback (mensaje «¡Copiado!»)
        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setStyleSheet(
            f"color: {C.get('ok', '#22C55E')}; font-weight: 700; "
            f"font-size: {scf(9.5)}pt;"
        )
        actions.addWidget(self.lbl_feedback)

        b_lay.addLayout(actions)
        return body

    # SELECTOR DE PROMPTS (tarjetas seleccionables)
    def _build_prompt_selector(self) -> QFrame:
        wrap = QFrame()
        wrap.setObjectName("ocr_selector")
        wrap.setStyleSheet(
            f"QFrame#ocr_selector {{ background: {C['card_bg']}; "
            f"border: 1px solid {C['border']}; border-radius: 10px; }}"
        )
        outer = QVBoxLayout(wrap)
        outer.setContentsMargins(sc(14), sc(10), sc(14), sc(12))
        outer.setSpacing(sc(8))

        title = QLabel("🧩  Seleccione el tipo de prompt")
        title.setStyleSheet(
            f"color: {C['accent']}; font-weight: 800; font-size: {scf(10.5)}pt; "
            "background: transparent;"
        )
        outer.addWidget(title)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(sc(10))

        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        for item in self._prompts:
            card = _PromptCard(item)
            card.setObjectName("prompt_card")
            self._cards.append(card)
            self._btn_group.addButton(card)
            card.clicked.connect(
                lambda _checked=False, k=item["key"]: self._on_prompt_selected(k)
            )
            cards_row.addWidget(card, stretch=1)

        outer.addLayout(cards_row)
        return wrap

    # PIE
    def _build_footer(self) -> QFrame:
        foot = QFrame()
        foot.setStyleSheet(
            f"background: {C['bg']}; border-top: 1px solid {C['border']};"
        )
        f_lay = QHBoxLayout(foot)
        f_lay.setContentsMargins(sc(20), sc(10), sc(20), sc(10))

        link_info = QLabel(
            f"🔗  Plataforma de IA: <a href='{QWEN_URL}' "
            f"style='color:{C['accent']}; text-decoration:none;'>{QWEN_URL}</a>"
        )
        link_info.setOpenExternalLinks(True)
        link_info.setStyleSheet(
            f"color: {C['text_dim']}; font-size: {scf(8.5)}pt;"
        )
        f_lay.addWidget(link_info)
        f_lay.addStretch()

        btn_close = QPushButton("✖  Cerrar")
        btn_close.setObjectName("btn_close_ocr")
        btn_close.setFixedWidth(sc(130))
        btn_close.setMinimumHeight(sc(34))
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        # Efecto hover en rojo (comportamiento estándar de ventanas modernas).
        btn_close.setStyleSheet(f"""
            QPushButton#btn_close_ocr {{
                background: {C['panel2']};
                color: {C['text']};
                font-weight: 700;
                font-size: {scf(9.5)}pt;
                border: 1.5px solid {C['border']};
                border-radius: 8px;
                padding: 6px 14px;
            }}
            QPushButton#btn_close_ocr:hover {{
                background: {C.get('danger', '#DC2626')};
                color: #FFFFFF;
                border: 1.5px solid {C.get('danger', '#DC2626')};
            }}
            QPushButton#btn_close_ocr:pressed {{
                background: #B91C1C;
                border: 1.5px solid #B91C1C;
            }}
        """)
        btn_close.clicked.connect(self.close)
        f_lay.addWidget(btn_close)
        return foot

    # ESTILO
    def _apply_style(self):
        self.setStyleSheet(self.styleSheet() + f"""
            QPushButton#btn_primary {{
                background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
                    stop:0 {C['accent']}, stop:1 {C.get('accent_dark', C['accent'])});
                color: white;
                font-weight: 800;
                font-size: {scf(10)}pt;
                border: none;
                border-radius: 8px;
                padding: 8px 18px;
            }}
            QPushButton#btn_primary:hover {{
                background: {C['accent']};
            }}
            QPushButton#btn_primary:pressed {{
                background: {C.get('accent_dark', C['accent'])};
            }}
            QPushButton#btn_secondary {{
                background: {C['panel2']};
                color: {C['text']};
                font-weight: 700;
                font-size: {scf(10)}pt;
                border: 1.5px solid {C['accent']};
                border-radius: 8px;
                padding: 8px 18px;
            }}
            QPushButton#btn_secondary:hover {{
                background: {C['panel']};
                border: 1.5px solid {C.get('accent2', C['accent'])};
            }}
            QPushButton#prompt_card {{
                background: {C['panel2']};
                color: {C['text']};
                border: 1.5px solid {C['border']};
                border-radius: 9px;
                text-align: left;
            }}
            QPushButton#prompt_card:hover {{
                border: 1.5px solid {C['accent2']};
                background: {C['panel']};
            }}
            QPushButton#prompt_card:checked {{
                border: 2px solid {C.get('celeste_border', C['accent'])};
                background: {C.get('celeste', C['panel'])};
            }}
            QPushButton#prompt_card:checked:hover {{
                border: 2px solid {C.get('celeste_border', C['accent'])};
                background: {C.get('celeste', C['panel'])};
            }}
        """)

    # ACCIONES
    def _on_prompt_selected(self, key: str):
        """Cambia el prompt activo y refresca el editor de solo-lectura."""
        self._active_key = key
        # Sincronizar el estado «checked» de las tarjetas (por si se llamó
        # programáticamente y no desde un click).
        for card in self._cards:
            card.setChecked(card.key == key)
        # Actualizar editor + etiqueta.
        title = next((it["title"] for it in self._prompts if it["key"] == key),
                     "")
        if hasattr(self, "txt_prompt"):
            self.txt_prompt.setPlainText(self._active_prompt_text())
            self.txt_prompt.verticalScrollBar().setValue(0)
        if hasattr(self, "lbl_prompt"):
            self.lbl_prompt.setText(f"📝  Prompt — {title}")
        if hasattr(self, "lbl_feedback"):
            self.lbl_feedback.setText("")

    def _copy_prompt(self):
        """Copia el prompt activo al portapapeles y muestra feedback."""
        cb = QGuiApplication.clipboard()
        cb.setText(self._active_prompt_text())
        title = next((it["title"] for it in self._prompts
                      if it["key"] == self._active_key), "")
        self.lbl_feedback.setStyleSheet(
            f"color: {C.get('ok', '#22C55E')}; font-weight: 700; "
            f"font-size: {scf(9.5)}pt;"
        )
        self.lbl_feedback.setText(f"✅  ¡Prompt «{title}» copiado!")
        QTimer.singleShot(2500, lambda: self.lbl_feedback.setText(""))

    def _open_qwen(self):
        """Abre la plataforma de IA en el navegador predeterminado del SO."""
        opened = QDesktopServices.openUrl(QUrl(QWEN_URL))
        if opened:
            self.lbl_feedback.setStyleSheet(
                f"color: {C.get('ok', '#22C55E')}; font-weight: 700; "
                f"font-size: {scf(9.5)}pt;"
            )
            self.lbl_feedback.setText("🌐  Abriendo Qwen Chat en su navegador…")
        else:
            self.lbl_feedback.setText("⚠  No se pudo abrir el navegador.")
            self.lbl_feedback.setStyleSheet(
                f"color: {C.get('warn', '#F59E0B')}; font-weight: 700; "
                f"font-size: {scf(9.5)}pt;"
            )
        QTimer.singleShot(3000, lambda: self.lbl_feedback.setText(""))
