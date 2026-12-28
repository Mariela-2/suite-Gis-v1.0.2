# -*- coding: utf-8 -*-
import os
from datetime import datetime
from PySide6.QtCore import Qt
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QColor, QCursor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QFrame,
                                QLabel, QLineEdit, QPlainTextEdit, QToolButton,
                                QFileDialog, QMessageBox, QToolTip)
from config.colors import C
from core.utils import ts, _poly_letter


class LogWidget(QWidget):
    """Consola de actividad avanzada: colores, búsqueda, exportar, contador."""

    LOG_TYPES = {
        "ok":    ("✅", "#22C55E"),
        "err":   ("❌", "#EF4444"),
        "info":  ("ℹ️ ", "#60A5FA"),
        "warn":  ("⚠️ ", "#F59E0B"),
        "title": ("◈ ", "#A78BFA"),
        "sep":   ("──", "#334155"),
        "data":  ("▸ ", "#38BDF8"),
        "start": ("▶ ", "#34D399"),
        "end":   ("■ ", "#94A3B8"),
        "file":  ("📄", "#D1A514"),
        "folder":("📁", "#DFB323"),
        "poly":  ("⬡ ", "#818CF8"),
        "metric":("📐", "#F472B6"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._session_start = datetime.now()
        self._event_count = 0
        self._auto_scroll = True
        # Proveedor opcional para exportación TXT de coordenadas.
        # Si está asignado a un callable, el botón TXT exportará la hoja
        # "Coord" del Excel verificado en lugar del log de actividad.
        # Firma esperada:
        #   provider() -> dict con claves:
        #     "excel_path"     (str)  ruta al .xlsx verificado
        #     "default_folder" (str)  carpeta de salida por defecto
        #     "default_basename"(str) nombre base por defecto (sin extensión)
        #     "verified"       (bool) True si el Excel ya fue verificado y
        #                              tiene hoja "Coord"
        self.txt_export_provider = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)

        # Barra de herramientas del log
        toolbar = QFrame()
        toolbar.setObjectName("log_toolbar")
        toolbar.setFixedHeight(36)
        tb_lay = QHBoxLayout(toolbar)
        tb_lay.setContentsMargins(6, 2, 6, 2)
        tb_lay.setSpacing(4)

        # Contador de eventos
        self._counter_lbl = QLabel("0 eventos")
        self._counter_lbl.setObjectName("event_counter")
        tb_lay.addWidget(self._counter_lbl)
        tb_lay.addSpacing(6)

        # Búsqueda rápida
        self._search_le = QLineEdit()
        self._search_le.setPlaceholderText("🔍 Buscar en log…")
        self._search_le.setMaximumWidth(200)
        self._search_le.setMaximumHeight(24)
        self._search_le.textChanged.connect(self._do_search)
        self._search_le.setStyleSheet(
            "border-radius:12px; padding:2px 10px; font-size:8.5pt;"
        )
        self._search_le.setToolTip("Búsqueda en tiempo real en el registro")
        tb_lay.addWidget(self._search_le)
        tb_lay.addStretch()

        # Botón limpiar
        btn_clear = QToolButton()
        btn_clear.setText("🧹 Limpiar")
        btn_clear.setToolTip("Limpiar todo el registro de actividad")
        btn_clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_clear.clicked.connect(self.clear_log)
        tb_lay.addWidget(btn_clear)

        # Exportar TXT
        btn_txt = QToolButton()
        btn_txt.setText("📤 TXT")
        btn_txt.setToolTip("Exportar coordenadas de la hoja «Coord» como archivo .txt")
        btn_txt.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_txt.clicked.connect(self._export_txt)
        tb_lay.addWidget(btn_txt)


        layout.addWidget(toolbar)

        # Área de texto
        self._text = QPlainTextEdit()
        self._text.setReadOnly(True)
        self._text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._text.setMinimumHeight(60)
        layout.addWidget(self._text, stretch=1)

        # Almacenar entradas para exportación CSV
        self._log_entries: list[tuple] = []  # (timestamp, tipo, mensaje)

    # Métodos internos
    def _append_colored(self, text: str, hex_color: str, icon: str = ""):
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(hex_color))
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        line = f"[{ts()}] {icon} {text}\n" if icon.strip() else f"[{ts()}]  {text}\n"
        cursor.insertText(line, fmt)
        self._text.setTextCursor(cursor)
        if self._auto_scroll:
            self._text.ensureCursorVisible()
        self._event_count += 1
        self._counter_lbl.setText(f"{self._event_count} eventos")
        self._log_entries.append((ts(), icon.strip() or "info", text))

    def _append_plain(self, text: str, hex_color: str):
        """Sin timestamp (para separadores y bloques)."""
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(hex_color))
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text + "\n", fmt)
        self._text.setTextCursor(cursor)
        if self._auto_scroll:
            self._text.ensureCursorVisible()

    def _do_search(self, term: str):
        if not term.strip():
            self._search_le.setStyleSheet(
                "border-radius:12px; padding:2px 10px; font-size:8.5pt;")
            return
        cursor = self._text.document().find(term)
        if not cursor.isNull():
            self._text.setTextCursor(cursor)
            self._search_le.setStyleSheet(
                "border-radius:12px; padding:2px 10px; font-size:8.5pt;"
                "border:1.5px solid #22C55E;")
        else:
            self._search_le.setStyleSheet(
                "border-radius:12px; padding:2px 10px; font-size:8.5pt;"
                "border:1.5px solid #EF4444;")

    def _export_txt(self):
        """
        Exporta el contenido de la hoja "Coord" del Excel verificado a un
        archivo .txt en el formato:

            PL
            <Este>,<Norte>
            ...
            C

        Las coordenadas se escriben con 4 decimales y los polígonos se
        separan respetando los marcadores PL/C presentes en la hoja
        "Coord" generada durante la verificación.

        Si no hay proveedor registrado (txt_export_provider == None) o el
        Excel todavía no ha sido verificado, se conserva el comportamiento
        anterior y se exporta el log de actividad como respaldo.
        """
        # Fallback: exportar el log si no hay proveedor configurado
        if not callable(self.txt_export_provider):
            return self._export_log_txt_legacy()

        datos = self._datos_para_exportar()
        if datos is None:
            return
        excel_path, default_folder, default_basename = datos

        rows = self._leer_hoja_coord(excel_path)
        if rows is None:
            return
        if not rows:
            StyledMessageBox.warning(self, "Hoja «Coord» vacía",
                "La hoja «Coord» no contiene datos para exportar.")
            return

        out_path = self._preguntar_destino_txt(
            excel_path, default_folder, default_basename)
        if not out_path:
            return

        lines = self._lineas_txt(rows)
        if not lines:
            return

        if self._escribir_txt(out_path, lines):
            try:
                self.ok(f"Coordenadas exportadas a TXT: {os.path.basename(out_path)}")
                self.file_log(out_path)
            except Exception:
                pass
            StyledMessageBox.success(self, "Exportación completada",
                "Las coordenadas se exportaron correctamente.\n\n"
                f"Archivo: {os.path.basename(out_path)}\n"
                f"Carpeta: {os.path.dirname(out_path)}")

    def _datos_para_exportar(self):
        """Obtiene y valida los datos del panel para la exportación.
        Devuelve (excel_path, default_folder, default_basename) o None."""
        try:
            info = self.txt_export_provider() or {}
        except Exception as e:
            StyledMessageBox.error(self, "Error",
                f"No se pudieron obtener los datos de la interfaz:\n{e}")
            return None
        verified = bool(info.get("verified", False))
        excel_path = (info.get("excel_path") or "").strip()
        if not verified or not excel_path or not os.path.isfile(excel_path):
            StyledMessageBox.warning(self, "Excel no verificado",
                "Debe verificar el archivo Excel antes de exportar las "
                "coordenadas.\n\nUse el botón «Verificar Excel» y vuelva a "
                "intentarlo.")
            return None
        return (excel_path,
                (info.get("default_folder") or "").strip(),
                (info.get("default_basename") or "PLANO01").strip())

    def _preguntar_destino_txt(self, excel_path, default_folder,
                               default_basename):
        """Pide al usuario la ruta del TXT. Devuelve None si cancela."""
        try:
            from dialogs.export_coord_txt_dialog import ExportCoordTxtDialog
        except Exception as e:
            StyledMessageBox.error(self, "Error",
                f"No se pudo abrir el diálogo de exportación:\n{e}")
            return None
        # Carpeta por defecto: la del panel; si está vacía, la del Excel.
        if not default_folder:
            default_folder = os.path.dirname(excel_path)
        return ExportCoordTxtDialog.ask(
            self, default_folder=default_folder,
            default_basename=default_basename)

    def _lineas_txt(self, rows):
        """Construye las líneas del TXT y avisa si no hay polígonos válidos."""
        try:
            lines = self._build_coord_txt_lines(rows)
        except Exception as e:
            StyledMessageBox.error(self, "Error",
                f"No se pudo procesar la hoja «Coord»:\n{e}")
            return []
        if not lines:
            StyledMessageBox.warning(self, "Sin datos",
                "No se encontraron polígonos válidos en la hoja «Coord».")
        return lines

    def _leer_hoja_coord(self, excel_path):
        """Lee las filas de la hoja «Coord». Devuelve None si hubo error."""
        try:
            import openpyxl
            wb = openpyxl.load_workbook(excel_path, data_only=True, read_only=True)
            if "Coord" not in wb.sheetnames:
                wb.close()
                StyledMessageBox.warning(self, "Hoja «Coord» no encontrada",
                    "El archivo Excel no contiene la hoja «Coord».\n\n"
                    "Verifique el Excel nuevamente para regenerarla.")
                return None
            ws = wb["Coord"]
            rows = list(ws.iter_rows(values_only=True))
            wb.close()
            return rows
        except Exception as e:
            StyledMessageBox.error(self, "Error al leer Excel",
                f"No se pudo leer la hoja «Coord»:\n{e}")
            return None

    def _escribir_txt(self, out_path, lines):
        """Escribe las líneas en disco. Devuelve True si se guardó bien."""
        try:
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines) + "\n")
            return True
        except PermissionError:
            StyledMessageBox.error(self, "Error de permisos",
                "No se puede escribir el archivo (¿está abierto en otra "
                f"aplicación?):\n{out_path}")
        except Exception as e:
            StyledMessageBox.error(self, "Error al guardar",
                f"No se pudo guardar el archivo:\n{e}")
        return False

    # Construcción del TXT a partir de la hoja Coord
    @staticmethod
    def _build_coord_txt_lines(rows) -> list[str]:
        """
        Convierte las filas de la hoja "Coord" en líneas del archivo TXT.

        La hoja "Coord" tiene la siguiente estructura por polígono:
            Fila i      : ("PL", None)
            Fila i+1..  : (este_float, norte_float)
            Fila i+k    : ("C",  None)

        Devuelve una lista de líneas en el formato:
            PL
            <Este_4dec>,<Norte_4dec>
            ...
            C
        """
        estado = {"in_poly": False, "verts": 0}
        out: list[str] = []
        for row in rows:
            if row is None or len(row) == 0:
                continue
            a = row[0]
            b = row[1] if len(row) > 1 else None
            marcador = a.strip().upper() if isinstance(a, str) else ""
            if marcador in ("PL", "C"):
                LogWidget._procesar_marcador(marcador, estado, out)
            elif estado["in_poly"] and a is not None and b is not None:
                LogWidget._agregar_vertice(a, b, estado, out)

        # Cerrar el último polígono si quedó abierto.
        if estado["in_poly"] and estado["verts"] > 0:
            out.append("C")
        return out

    @staticmethod
    def _procesar_marcador(marcador, estado, out):
        """Procesa un marcador PL o C actualizando el estado del recorrido."""
        if marcador == "PL":
            # Si el polígono anterior quedó sin cerrar, se cierra primero.
            if estado["in_poly"] and estado["verts"] > 0:
                out.append("C")
            out.append("PL")
            estado["in_poly"] = True
            estado["verts"] = 0
        elif estado["in_poly"]:
            out.append("C")
            estado["in_poly"] = False
            estado["verts"] = 0

    @staticmethod
    def _agregar_vertice(a, b, estado, out):
        """Agrega la línea de un vértice con 4 decimales, si es numérico."""
        try:
            este = float(a)
            norte = float(b)
        except (ValueError, TypeError):
            return
        out.append(f"{este:.4f},{norte:.4f}")
        estado["verts"] += 1

    # Exportación legada del log (respaldo)
    def _export_log_txt_legacy(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar registro como TXT",
            f"log_gis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
            "Archivos de texto (*.txt)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._text.toPlainText())
                QToolTip.showText(self.mapToGlobal(self.rect().center()),
                    f"✅ Log exportado: {os.path.basename(path)}", self, self.rect(), 3000)
            except Exception as e:
                StyledMessageBox.warning(self, "Error", f"No se pudo exportar:\n{e}")


    # API pública
    def ok(self, msg):
        self._append_colored(msg, C["log_ok"], "✅")

    def err(self, msg):
        self._append_colored(msg, C["log_err"], "❌")

    def info(self, msg):
        self._append_colored(msg, C["log_info"], "ℹ️")

    def warn(self, msg):
        self._append_colored(msg, C["log_warn"], "⚠️")

    def title(self, msg):
        sep = "─" * max(50, len(msg) + 4)
        self._append_plain(f"\n{sep}", C["log_sep"])
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(C["log_title"]))
        bold_font = QFont()
        bold_font.setBold(True)
        bold_font.setPointSize(10)
        fmt.setFont(bold_font)
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(f"  ◈  {msg}\n", fmt)
        self._text.setTextCursor(cursor)
        self._append_plain(sep, C["log_sep"])

    def section(self, msg):
        self._append_colored(f"── {msg} ──", C["log_title"], "")

    def poly_header(self, poly_idx: int, n_verts: int):
        letter = _poly_letter(poly_idx)
        sep = "·" * 48
        self._append_plain(sep, C["log_sep"])
        fmt = QTextCharFormat()
        fmt.setForeground(QColor("#818CF8"))
        bold_font = QFont()
        bold_font.setBold(True)
        fmt.setFont(bold_font)
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(f"  [POLÍGONO {poly_idx}  →  Prefijo: {letter}x]   {n_verts} vértices\n", fmt)
        self._text.setTextCursor(cursor)

    def side_label(self, poly_idx: int, side_idx: int, length: float, dec: int = 4):
        letter = _poly_letter(poly_idx)
        label = f"{letter}{side_idx}"
        self._append_colored(
            f"  {label:>4}  =  {length:>12.{dec}f} m",
            C["log_info"], "▸"
        )

    def data(self, msg):
        self._append_colored(msg, "#38BDF8", "▸")

    def file_log(self, msg):
        self._append_colored(msg, "#B45309", "📄")

    def folder_log(self, msg):
        self._append_colored(msg, "#B45309", "📁")

    def summary_block(self, titulo: str, items: list):
        self._append_plain("\n" + "═" * 52, C["log_sep"])
        fmt_t = QTextCharFormat()
        fmt_t.setForeground(QColor(C["log_title"]))
        bold_font = QFont()
        bold_font.setBold(True)
        fmt_t.setFont(bold_font)
        cursor = self._text.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(f"  📊  {titulo}\n", fmt_t)
        self._text.setTextCursor(cursor)
        self._append_plain("═" * 52, C["log_sep"])
        for key, val, tag in items:
            color = {"ok": C["log_ok"], "err": C["log_err"],
                     "info": C["log_info"], "warn": C["log_warn"],
                     "file": "#B45309", "folder": "#B45309"}.get(tag, C["log_info"])
            icon = {"ok": "✅", "err": "❌", "info": "  ", "warn": "⚠️",
                    "file": "📄", "folder": "📁"}.get(tag, "  ")
            self._append_colored(f"  {key:<22} {val}", color, icon)
        self._append_plain("═" * 52 + "\n", C["log_sep"])

    def lm(self, msg: str, tag: str = "info"):
        getattr(self, tag, self.info)(msg)

    def clear_log(self):
        self._text.clear()
        self._session_start = datetime.now()
        self._event_count = 0
        self._log_entries.clear()
        self._counter_lbl.setText("0 eventos")

    # Para compatibilidad con toPlainText() directo (usado en export)
    def toPlainText(self):
        return self._text.toPlainText()

    def setMinimumHeight(self, h):
        self._text.setMinimumHeight(max(0, h - 36))

    def arrow(self, msg):
        self._append_colored(msg, C["log_info"], "→")

    def check(self, msg):
        self._append_colored(msg, C["log_ok"], "✔")

    def cross(self, msg):
        self._append_colored(msg, C["log_err"], "✘")

    def separator(self, msg):
        self._append_plain(f"══  {msg}", C["log_sep"])

    def step_header(self, msg):
        self._append_plain(f"══  {msg}", C["log_title"])



