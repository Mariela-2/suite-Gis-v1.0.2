# -*- coding: utf-8 -*-
"""
Pestaña "Lotización".

Extiende el panel de Polígonos para procesar planos de lotización:
escucha la señal `attribute_errors` del WorkerLotizacion y muestra un
StyledMessageBox con la lista exacta de filas del Excel que el usuario
debe corregir (MZ, LOTE o DESTINO faltante, duplicado o no numérico).
Si el worker termina con error de atributos, el panel limpia el estado
ocupado y mantiene el log abierto para que el usuario revise.
"""
import os
from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (QLabel, QLineEdit, QWidget, QHBoxLayout,
                               QSizePolicy)
from dialogs.styled_messagebox import StyledMessageBox
from config.colors import C
from core.scaling import sc, scf
from core.utils import slugify, ts_full
from panels.poligonos_panel import PanelPoligonos
from workers.lotizacion import WorkerLotizacion


class PanelLotizacion(PanelPoligonos):

    def __init__(self, parent=None):
        super().__init__(parent)
        # El sistema trabaja ÚNICAMENTE con lotes. El modo
        # «matriz_lotes» fue eliminado de la interfaz.
        self._modo_excel = "solo_lotes"
        self._swap_name_row()
        self._add_attrs_editor_toggle()
        # El modo «Usar solo coordenadas» no aplica a la lotización (que
        # trabaja con lotes y metadatos). Se oculta para evitar confusión.
        try:
            if hasattr(self, "chk_solo_coord"):
                self.chk_solo_coord.blockSignals(True)
                self.chk_solo_coord.setChecked(False)
                self.chk_solo_coord.blockSignals(False)
                self._solo_coord = False
                self.chk_solo_coord.hide()
                if hasattr(self, "_lbl_solo_coord_title"):
                    self._lbl_solo_coord_title.hide()
                if hasattr(self, "_lbl_solo_coord_hint"):
                    self._lbl_solo_coord_hint.hide()
        except Exception:
            pass
        # Título propio de la pestaña Lotización para diferenciarla del
        # módulo "Polígonos desde Excel".
        if hasattr(self, "_title_label") and self._title_label is not None:
            self._title_label.setText("GENERADOR DE POLÍGONOS DE LOTES")

    # Selección de archivo Excel con elección de contenido
    def _browse_excel(self):
        """
        Sobrescribe la selección de Excel del panel base para confirmar, antes
        de procesar, la carga del archivo. El sistema trabaja
        únicamente con LOTES.
        """
        from PySide6.QtWidgets import QFileDialog
        from config.colors import save_pref
        p, _ = QFileDialog.getOpenFileName(
            self, "Seleccionar archivo Excel", self._last_dir,
            "Archivos Excel (*.xlsx *.xls)")
        if not p:
            return

        # Cuadro de diálogo informativo: el sistema trabaja SOLO con
        # lotes.
        confirmado = self._preguntar_modo_excel()
        if not confirmado:
            # El usuario cerró/canceló el diálogo → no se carga el archivo.
            return
        # El modo siempre es «solo_lotes»: todos los polígonos son lotes.
        self._modo_excel = "solo_lotes"

        self.excel_le.setText(p)
        self._last_dir = os.path.dirname(p)
        save_pref("last_excel_dir", self._last_dir)
        self._ver_ok = False
        self.btn_generar.setEnabled(False)
        self.chk_lados.setEnabled(False)

        # Aplicar el modo a la interfaz (el campo de matriz permanece oculto).
        self._aplicar_modo_excel_ui()

        etiqueta = "Solo Lotes"
        self.log.arrow("Sistema listo. Archivo Excel cargado para "
                       "lotización.")
        self.log.arrow(f"Archivo seleccionado: {os.path.basename(p)}")
        self.log.arrow(f"Contenido indicado: {etiqueta}.")
        self.log.arrow("Ejecute 'Verificar Excel' antes de generar "
                       "shapefiles.")
        self.pbar.setValue(0)

    def _preguntar_modo_excel(self):
        """
        Muestra el cuadro de diálogo informativo del contenido del Excel.

        El sistema trabaja ÚNICAMENTE con lotes: todos
        los polígonos del Excel se tratan como lotes y se verifica la
        superposición entre todos ellos. La opción «Matriz y Lotes» fue
        eliminada.

        Devuelve True si el usuario confirma la carga, o False si cancela.
        """
        dlg = StyledMessageBox(
            self,
            title="Contenido del Excel",
            message=("El archivo Excel se procesará como LOTES.\n\n"
                     "• Todos los polígonos del Excel se tratan como lotes.\n"
                     "• Se verifica la superposición entre todos ellos.\n\n"
                     "¿Desea continuar con la carga del archivo?"),
            box_type=StyledMessageBox.TYPE_QUESTION,
            buttons=[
                ("Cancelar",  "cancel"),
                ("Aceptar", "ok"),
            ],
        )
        dlg.exec()
        return dlg._result_role == "ok"

    def _aplicar_modo_excel_ui(self):
        """
        Ajusta la interfaz según el modo. El sistema trabaja
        ÚNICAMENTE con lotes, por lo que el campo de nombre de la matriz
        permanece SIEMPRE oculto y deshabilitado (no aplica).
        """
        try:
            if hasattr(self, "_matriz_widget") and self._matriz_widget is not None:
                self._matriz_widget.setVisible(False)
            self.matriz_le.setEnabled(False)
        except Exception:
            pass

    # Reemplazar la fila 3 del grid de parámetros
    def _swap_name_row(self):
        grid = getattr(self, "_params_grid", None)
        if grid is None:
            return

        for col in range(grid.columnCount()):
            it = grid.itemAtPosition(3, col)
            if it is not None and it.widget() is not None:
                w = it.widget()
                grid.removeWidget(w)
                w.hide()
                w.deleteLater()

        self.name_le = QLineEdit("PLANO01")
        self.name_le.hide()

        def _lbl(text):
            l = QLabel(text)
            l.setStyleSheet(
                f"color:{C.get('text_dim','#94A3B8')}; "
                f"font-size:{scf(9)}pt; font-weight:600;"
            )
            return l

        self.matriz_le = QLineEdit("MATRIZ01")
        self.matriz_le.setPlaceholderText("Matriz (.shp)")
        self.matriz_le.setMinimumHeight(sc(23))
        self.matriz_le.setSizePolicy(QSizePolicy.Policy.Expanding,
                                     QSizePolicy.Policy.Fixed)
        self.matriz_le.setToolTip(
            "Nombre del shapefile que contendrá el PRIMER polígono "
            "del Excel (la matriz)."
        )

        self.lotiz_le = QLineEdit("LOTIZACION01")
        self.lotiz_le.setPlaceholderText("Lotización (.shp)")
        self.lotiz_le.setMinimumHeight(sc(23))
        self.lotiz_le.setSizePolicy(QSizePolicy.Policy.Expanding,
                                    QSizePolicy.Policy.Fixed)
        self.lotiz_le.setToolTip(
            "Nombre del shapefile que contendrá el RESTO de polígonos "
            "(los lotes)."
        )

        # Campo configurable: decimales del ÁREA (precisión)
        # Por defecto 5 decimales. Define la precisión de AREA_M2/PERIMETRO_M
        # y la cuantización de la geometría para Oracle Spatial
        # (SDO_TOLERANCE = 5×10^-(N+1); para N=5 → 0.000005).
        self.area_dec_le = QLineEdit("8")
        self.area_dec_le.setFixedWidth(sc(45))
        self.area_dec_le.setMaxLength(2)
        self.area_dec_le.setToolTip(
            "Decimales para el ÁREA y la geometría.\n"
            "Recomendado: 5 (compatible con Oracle Spatial, "
            "SDO_TOLERANCE = 0.000005).\n"
            "A mayor número de decimales, menor riesgo de falsas "
            "superposiciones en Oracle."
        )

        container = QWidget()
        h = QHBoxLayout(container)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(sc(10))

        # Campo de la MATRIZ ELIMINADO de la interfaz
        # El sistema trabaja únicamente con lotes, por lo que ya no se
        # muestra ni se solicita el nombre del shapefile de la matriz.
        # Se conserva `self.matriz_le` como widget oculto (no añadido al
        # layout) para mantener compatibilidad con el resto del código que
        # aún lo referencia, pero el usuario nunca lo ve ni lo edita.
        self.matriz_le.hide()
        self.matriz_le.setEnabled(False)
        self._matriz_widget = None

        wr = QWidget()
        hr = QHBoxLayout(wr)
        hr.setContentsMargins(0, 0, 0, 0)
        hr.setSpacing(sc(6))
        hr.addWidget(_lbl("Lotización (.shp):"))
        hr.addWidget(self.lotiz_le, stretch=1)

        wd = QWidget()
        hd = QHBoxLayout(wd)
        hd.setContentsMargins(0, 0, 0, 0)
        hd.setSpacing(sc(6))
        # Campo "Dec. área" OCULTO del panel principal
        # Se conserva self.area_dec_le operativo, se edita desde el menú
        # Var ▸ Configuración avanzada ▸ "Ver más"
        self.area_dec_le.hide()

        # Sólo se muestra el campo de Lotización (ocupa todo el ancho).
        h.addWidget(wr, stretch=1)
        h.addWidget(wd, stretch=0)

        grid.addWidget(_lbl("Nombres de salida:"), 3, 0)
        grid.addWidget(container, 3, 1, 1, 2)

    # editor de atributos integrado
    def _add_attrs_editor_toggle(self):
        """Añade al panel la casilla «Revisar/editar atributos antes de
        generar». Cuando está activa, el editor de atributos (Manzana ·
        Lote · Destino) se abre SIEMPRE antes de escribir el shapefile —
        no solo cuando existen celdas de Destino vacías — y los cambios se
        sincronizan con el Excel original."""
        from PySide6.QtWidgets import QCheckBox
        grid = getattr(self, "_params_grid", None)
        if grid is None:
            return
        self.chk_editar_attrs = QCheckBox(
            "  Revisar/editar atributos antes de generar "
            "(Manzana · Lote · Destino)")
        self.chk_editar_attrs.setChecked(False)
        self.chk_editar_attrs.setCursor(
            QCursor(Qt.CursorShape.PointingHandCursor))
        self.chk_editar_attrs.setToolTip(
            "Abre el editor de atributos ANTES de generar el shapefile,\n"
            "aunque no falte ningún dato. Permite modificar la Manzana,\n"
            "el Lote y el Destino de cualquier registro; los cambios se\n"
            "aplican a la tabla de atributos y se escriben también en las\n"
            "celdas del Excel original (columnas B, D y F).")
        grid.addWidget(self.chk_editar_attrs, 7, 0, 1, 3)

    # Generación
    def _generar(self):
        if not getattr(self, "_ver_ok", False):
            StyledMessageBox.warning(self, "Verificación requerida",
                                "Primero ejecute '🔍 Verificar Excel'.")
            return
        ep = self.excel_le.text().strip()
        fd = self.folder_le.text().strip()
        matriz = slugify(self.matriz_le.text().strip()) or "matriz"
        lotiz  = slugify(self.lotiz_le.text().strip()) or "lotizacion"
        crs = self.crs_cb.currentText()
        try:
            dec = int(self.dec_le.text())
        except ValueError:
            dec = 2
        # Decimales del ÁREA (precisión). Configurable; por defecto 5.
        # Se toma del campo `area_dec_le` si existe en el panel; si no, 5.
        try:
            area_dec = int(self.area_dec_le.text())
        except (ValueError, AttributeError):
            area_dec = 5
        area_dec = max(0, min(area_dec, 12))
        if not fd or not os.path.isdir(fd):
            StyledMessageBox.warning(self, "Carpeta inválida",
                                "Seleccione una carpeta de salida válida.")
            return
        if self._modo_excel != "solo_lotes" and matriz == lotiz:
            StyledMessageBox.warning(self, "Nombres duplicados",
                                "El nombre de la matriz y el de la lotización "
                                "deben ser diferentes.")
            return

        # Re-habilitar el campo matriz al iniciar SOLO si el modo lo usa
        # (en «Solo Lotes» permanece oculto/deshabilitado intencionalmente).
        try:
            if self._modo_excel != "solo_lotes":
                self.matriz_le.setEnabled(True)
        except Exception:
            pass

        if not self.overlay_log.isVisible():
            self.overlay_log.show_overlay()

        self.pbar.setValue(0)
        self.log.clear_log()
        self.log.title("GENERAR LOTIZACIÓN")
        self.log.info(f"Excel      : {os.path.basename(ep)}")
        self.log.info(f"CRS        : {crs}")
        self.log.info(f"Lotización : {lotiz}.shp")
        self.log.info(f"Carpeta    : {fd}")
        self.log.info(f"Decimales  : {dec}")
        self.log.info(f"Dec. área  : {area_dec}")
        self.log.info(f"Fecha/hora : {ts_full()}")
        self.status_msg.emit("⏳ Generando lotización…")
        self._set_busy(True)

        revisar_attrs = bool(getattr(self, "chk_editar_attrs", None)
                             and self.chk_editar_attrs.isChecked())
        if revisar_attrs:
            self.log.info("Editor de atributos: se abrirá antes de generar "
                          "(revisión solicitada).")
        self._worker = WorkerLotizacion(
            ep, fd, matriz, lotiz, crs, dec,
            gen_lados=self.chk_lados.isChecked(),
            area_decimals=area_dec,
            modo_excel=self._modo_excel,
            revisar_atributos=revisar_attrs)
        self._worker.log_signal.connect(self._dispatch_log)
        self._worker.progress.connect(self.pbar.setValue)
        self._worker.finished_sig.connect(self._on_generar_done)
        self._worker.polygons_ready.connect(self._on_polygons_ready)
        self._worker.report_data.connect(self._on_report_data)
        self._worker.validation_summary.connect(self._on_validation_summary)
        # NUEVA conexión: errores de atributos MZ/LOTE/DESTINO
        self._worker.attribute_errors.connect(self._on_attribute_errors)
        # NUEVA conexión: aviso de matriz ausente
        self._worker.matriz_missing.connect(self._on_matriz_missing)
        # NUEVA conexión: datos obligatorios incompletos (confirmación)
        self._worker.incomplete_data.connect(self._on_incomplete_data)
        # NUEVA conexión: campo «Condición» incompleto (3 opciones + editor)
        self._worker.condicion_missing.connect(self._on_condicion_missing)
        # aviso cuando el Excel está abierto y no se puede
        # guardar la Manzana/Lote/Destino.
        self._worker.excel_locked_sig.connect(self._on_excel_locked)
        self._worker.start()

    # Handler del aviso de MATRIZ ausente
    def _on_matriz_missing(self, mensaje: str):
        """
        Se invoca cuando el worker detecta que el Excel NO contiene la tabla
        de coordenadas de la matriz. Deshabilita el campo de nombre de la
        matriz (no hay matriz que escribir) y avisa al usuario indicando
        dónde está el problema.
        """
        try:
            self.matriz_le.setEnabled(False)
            self.matriz_le.setToolTip(
                "Deshabilitado: el Excel no contiene la matriz "
                "(todos los polígonos son lotes)."
            )
        except Exception:
            pass
        StyledMessageBox.warning(
            self,
            "Matriz no detectada",
            "No se encontró la tabla de coordenadas de la MATRIZ en el Excel.",
            detail=mensaje,
        )

    # aviso de Excel abierto/bloqueado
    def _on_excel_locked(self, ruta: str):
        """Se invoca cuando el worker no pudo guardar porque el Excel está
        abierto. Muestra un aviso pidiendo cerrarlo para conservar los
        cambios (Manzana/Lote/Destino)."""
        import os
        nombre = os.path.basename(ruta) if ruta else "el archivo de Excel"
        StyledMessageBox.warning(
            self,
            "Cierre el Excel para guardar",
            f"No se pudieron guardar los cambios porque «{nombre}» está "
            "abierto en Excel.",
            detail="Cierre el archivo de Excel y vuelva a ejecutar la "
                   "operación. Una vez cerrado, los cambios de Manzana, "
                   "Lote y Destino se guardarán correctamente en el archivo "
                   "original.",
        )

    # Handler del MessageBox de errores de atributo
    def _on_attribute_errors(self, errors: list):
        """
        Muestra un StyledMessageBox moderno con la lista detallada de
        filas Excel a corregir.  Se invoca desde la señal
        `attribute_errors` del WorkerLotizacion.
        """
        if not errors:
            return

        # Mensaje principal — corto y claro
        n = len(errors)
        if n == 1:
            head = ("Falta información en la tabla de atributos de la "
                    "lotización.\n\nSe detectó 1 fila del Excel que debes "
                    "corregir antes de generar el shapefile.")
        else:
            head = ("Falta información en la tabla de atributos de la "
                    f"lotización.\n\nSe detectaron {n} incidencias en el "
                    "Excel que debes corregir antes de generar el "
                    "shapefile.")

        # Detalle — agrupado y formateado tipo tabla
        # Ordenamos por hoja + fila para que sea fácil de seguir
        errs_sorted = sorted(
            errors,
            key=lambda e: (str(e.get("sheet", "")), int(e.get("excel_row", 0))),
        )
        lines = ["Hoja            Fila    Detalle",
                 "──────────────  ──────  ──────────────────────────────────"]
        for e in errs_sorted:
            sheet = str(e.get("sheet", "—"))[:14].ljust(14)
            row   = (str(e.get("excel_row", 0)) if e.get("excel_row") else "—").rjust(6)
            issue = str(e.get("issue", "")).strip()
            lines.append(f"{sheet}  {row}  {issue}")
        lines.append("")
        lines.append("Sugerencia: abre el Excel, ve a las filas indicadas y "
                     "completa las columnas:")
        lines.append("   • Columna B → MANZANA (p. ej. A, B, C…)")
        lines.append("   • Columna D → LOTE (número entero, p. ej. 1, 2, 3…)")
        lines.append("   • Columna F → DESTINO (p. ej. VIVIENDA, RECREACIÓN…)")
        lines.append("")
        lines.append("Luego vuelve a ejecutar 'Verificar Excel' y 'Generar'.")
        detail = "\n".join(lines)

        StyledMessageBox.warning(
            self,
            "Atributos de lotización incompletos",
            head,
            detail=detail,
        )

    # Handler: datos obligatorios incompletos (MANZANA / LOTE)
    def _on_incomplete_data(self, errors: list, cells: list):
        """
        Se invoca cuando el worker detecta filas con MANZANA o LOTE vacíos.
        Las celdas ya fueron resaltadas en amarillo en el Excel por el worker.
        Muestra el cuadro de confirmación «¿Desea continuar de todas formas?»
        y comunica la decisión al worker para que continúe o cancele.
        """
        filas = sorted({int(e.get("excel_row", 0)) for e in (errors or [])
                        if e.get("excel_row")})
        filas_txt = ", ".join(str(f) for f in filas) if filas else "—"

        # Detalle tipo tabla con cada incidencia
        lines = ["Fila    Detalle",
                 "──────  ───────────────────────────────────────"]
        for e in sorted(errors or [],
                        key=lambda x: int(x.get("excel_row", 0))):
            row = str(e.get("excel_row", "—")).rjust(6)
            lines.append(f"{row}  {str(e.get('issue', '')).strip()}")
        lines.append("")
        lines.append("Las celdas vacías de MANZANA (columna B) y LOTE "
                     "(columna D) se resaltaron en AMARILLO dentro del Excel.")
        cont = StyledMessageBox.confirm_destructive(
            self,
            "Datos incompletos",
            f"Se encontraron datos incompletos en las filas {filas_txt}.\n\n"
            "¿Desea continuar de todas formas?",
            confirm_label="Sí, continuar",
            cancel_label="No, cancelar",
        )

        # Comunicar la decisión al worker (despierta su hilo en espera).
        try:
            if self._worker is not None:
                self._worker.set_continue_decision(bool(cont))
        except Exception:
            pass

    # Handler: campo «Condición» incompleto (3 opciones + editor)
    def _on_condicion_missing(self, lote_attrs: list, n_faltantes: int):
        """
        Se invoca cuando el worker detecta lotes sin el campo «Condición».
        Muestra el cuadro de 3 opciones y, si el usuario elige «Completar
        condiciones», abre el editor jerárquico moderno. Finalmente comunica
        la decisión al worker mediante set_condicion_decision().
        """
        from dialogs.condicion_dialog import (CondicionChooserDialog,
                                              CondicionEditorDialog)
        n_total = len(lote_attrs)

        # revisión voluntaria de atributos
        # Si NO falta ningún Destino (n_faltantes == 0) la señal llegó porque
        # el usuario activó «Revisar/editar atributos»: se abre directamente
        # el editor en MODO REVISIÓN (sin el cuadro de 3 opciones, que solo
        # tiene sentido cuando hay datos faltantes).
        modo_revision = (n_faltantes == 0)
        if modo_revision:
            role = "completar"
        else:
            chooser = CondicionChooserDialog(self, n_faltantes, n_total)
            chooser.exec()
            role = chooser.result_role

        edited = None
        apply_excel = False
        if role == "completar":
            editor = CondicionEditorDialog(self, lote_attrs,
                                           modo_revision=modo_revision)
            if editor.exec():
                edited = editor.edited_attrs()
                apply_excel = editor.apply_to_excel()
                role = "completar"
            else:
                # El usuario cerró/canceló el editor → se cancela todo.
                role = "cancel"

        # Comunicar la decisión al worker (despierta su hilo en espera).
        try:
            if self._worker is not None:
                self._worker.set_condicion_decision(role, edited, apply_excel)
        except Exception:
            pass

    def _limpiar(self):
        super()._limpiar()
        try:
            # El sistema trabaja siempre con lotes.
            self._modo_excel = "solo_lotes"
            self.matriz_le.setText("MATRIZ01")
            self.matriz_le.setEnabled(False)
            self.matriz_le.hide()
            self.lotiz_le.setText("LOTIZACION01")
            self.area_dec_le.setText("8")
            # La interfaz no incluye un bloque de matriz; no se
            # vuelve a mostrar.
            if hasattr(self, "_matriz_widget") and self._matriz_widget is not None:
                self._matriz_widget.setVisible(False)
        except Exception:
            pass

    # Previsualización GIS con árbol Manzana ▸ Lotes
    # Paleta de colores distintivos por manzana (se cicla). Cada manzana
    # conserva su color en TODOS sus lotes para reforzar la identificación.
    _MZ_PALETTE = [
        ("#1E3A5F", "#3B82F6"),   # azul
        ("#1A3A2A", "#10B981"),   # verde
        ("#3B1F5E", "#8B5CF6"),   # violeta
        ("#3B2A0F", "#F59E0B"),   # ámbar
        ("#0F2B3B", "#06B6D4"),   # cian
        ("#3B1A0F", "#EF4444"),   # rojo
        ("#2A3B0F", "#84CC16"),   # lima
        ("#3B230F", "#F97316"),   # naranja
        ("#3B0F2A", "#EC4899"),   # rosa
        ("#0F3B34", "#14B8A6"),   # teal
    ]

    def _build_lote_meta(self):
        """Construye la lista de metadatos de lotización PARALELA a
        `_last_polygons_data`. Devuelve [] si no procede (sin datos), en cuyo
        caso la Previsualización se comporta como en «Polígonos desde Excel».

        Alineación:
          • `report_data["lote_attrs"]` está en el ORDEN del Excel y es
            paralela a los lotes.
          • En `_last_polygons_data` los lotes van precedidos por la matriz
            cuando `has_matriz` es True (un único polígono al inicio).
        """
        data = getattr(self, "_report_data", None) or {}
        lote_attrs = data.get("lote_attrs") or []
        pts = getattr(self, "_last_polygons_data", []) or []
        if not lote_attrs or not pts:
            return []

        has_matriz = bool(data.get("has_matriz", False))
        offset = 1 if has_matriz else 0

        # Solo aplicamos el árbol si el conteo cuadra exactamente
        # (matriz + lotes == polígonos). Si no cuadra, no arriesgamos un
        # desalineado: se cae al comportamiento clásico.
        if offset + len(lote_attrs) != len(pts):
            return []

        # Asignar un color estable por manzana (según orden de aparición).
        mz_color = {}
        mz_order = []
        for a in lote_attrs:
            mz = str(a.get("manzana", "")).strip() or "—"
            if mz not in mz_color:
                idx = len(mz_order) % len(self._MZ_PALETTE)
                fill, edge = self._MZ_PALETTE[idx]
                mz_color[mz] = (fill, edge, len(mz_order))
                mz_order.append(mz)

        meta = [None] * len(pts)   # matriz (si existe) queda None
        for k, a in enumerate(lote_attrs):
            mz = str(a.get("manzana", "")).strip() or "—"
            fill, edge, mz_idx = mz_color[mz]
            lote_num = a.get("lote")
            meta[offset + k] = {
                "manzana":       mz,
                "lote_num":      lote_num,
                "mz_color_fill": fill,
                "mz_color_edge": edge,
                "mz_index":      mz_idx,
                # Ubicación exacta en el Excel (para escribir Manzana/Lote
                # desde la Visualización GIS).
                "excel_row":     a.get("excel_row"),
                "sheet":         a.get("sheet"),
                "_attr_idx":     k,
            }
        # Referencias para el callback de asignación de Manzana/Lote desde
        # la Visualización GIS.
        self._preview_lote_attrs = lote_attrs
        self._preview_offset = offset
        return meta

    # persistir Manzana/Lote desde la Visualización GIS
    def _on_preview_asignar_mz_lote(self, idx_global: int, nueva_mz: str,
                                    nuevo_lote) -> bool:
        """Callback invocado por la ventana de Previsualización al asignar
        Manzana/Lote a un lote. Actualiza los datos en memoria y completa las
        celdas del Excel (columnas B/D). Devuelve True si se aplicó bien."""
        try:
            lote_attrs = getattr(self, "_preview_lote_attrs", None)
            offset = getattr(self, "_preview_offset", 0)
            if not lote_attrs:
                return False
            k = int(idx_global) - int(offset)
            if k < 0 or k >= len(lote_attrs):
                return False
            a = lote_attrs[k]

            # 1) Actualizar en memoria (app).
            a["manzana"] = str(nueva_mz or "").strip()
            a["lote"] = nuevo_lote
            # Marca de edición deliberada: permite que la celda del
            # Excel se sobrescriba aunque ya tuviera un valor previo.
            a["_mz_lote_editado"] = True

            # 2) Escribir en el Excel (columnas B/D), sobrescribiendo porque
            #    es una corrección deliberada del usuario.
            from workers.excel_writer import escribir_celdas_lote
            res = escribir_celdas_lote(
                excel_path=getattr(self, "_excel_path", "")
                            or self.excel_le.text().strip(),
                sheet=a.get("sheet"),
                excel_row=a.get("excel_row"),
                manzana=a.get("manzana"),
                lote=a.get("lote"),
                sobrescribir=True,
            )
            if res.get("bloqueado"):
                # avisar para cerrar el Excel.
                self._on_excel_locked(
                    getattr(self, "_excel_path", "") or self.excel_le.text())
                return False
            if not res.get("ok"):
                StyledMessageBox.warning(
                    self, "No se pudo guardar en el Excel",
                    "No se pudieron escribir la Manzana/Lote en el Excel.",
                    detail=str(res.get("error") or ""))
                return False
            return True
        except Exception as e:
            try:
                StyledMessageBox.warning(
                    self, "Asignar Manzana/Lote",
                    "Ocurrió un problema al asignar la Manzana/Lote.",
                    detail=str(e))
            except Exception:
                pass
            return False

    def _on_report_data(self, data: dict):
        # Comportamiento base (guarda datos y actualiza el informe HTML).
        super()._on_report_data(data)
        # si la Previsualización está abierta y estamos en
        # lotización, reconstruir el árbol Manzana ▸ Lotes y el gráfico
        # coloreado con los metadatos recién calculados. En este punto tanto
        # `_last_polygons_data` como `report_data["lote_attrs"]` ya están
        # actualizados (el worker emite report_data tras polygons_ready).
        try:
            win = getattr(self, "_ventana_preview", None)
            if win is not None and win.isVisible() and \
                    hasattr(win, "apply_lote_meta"):
                meta = self._build_lote_meta()
                if meta:
                    win.apply_lote_meta(
                        list(getattr(self, "_last_polygons_data", [])), meta)
        except Exception:
            pass

    def _abrir_ventana_preview(self):
        # Reutiliza las mismas validaciones que la clase base, pero además
        # inyecta los metadatos de lotización () para activar el árbol
        # Manzana ▸ Lotes y el coloreado por manzana en el gráfico.
        from dialogs.preview_gis_window import VentanaPreviewGIS

        if not getattr(self, "_ver_ok", False) or \
                not getattr(self, "_last_polygons_data", []):
            StyledMessageBox.warning(
                self, "Validación pendiente",
                "El Excel aún no ha sido validado.\n\n"
                "Para abrir la Vista Previa GIS primero debes ejecutar el paso "
                "🔍 VERIFICAR EXCEL y asegurarte de que la validación finalice "
                "sin errores."
            )
            return

        if self._ventana_preview and self._ventana_preview.isVisible():
            self._ventana_preview.raise_()
            self._ventana_preview.activateWindow()
            return

        pts = getattr(self, "_last_polygons_data", [])
        lote_meta = self._build_lote_meta()
        self._ventana_preview = VentanaPreviewGIS(
            parent=self,
            polygons_data=pts,
            report_data=self._report_data,
            lote_meta=lote_meta,
        )
        # permitir asignar Manzana/Lote con doble clic en el
        # árbol de la Visualización GIS y persistirlo en la app + Excel.
        try:
            if hasattr(self._ventana_preview, "set_mz_lote_callback"):
                self._ventana_preview.set_mz_lote_callback(
                    self._on_preview_asignar_mz_lote)
        except Exception:
            pass
        try:
            if hasattr(self, "gis_tools") and \
                    hasattr(self._ventana_preview, "preview_panel"):
                self.gis_tools.set_preview_panel(
                    self._ventana_preview.preview_panel)
        except Exception:
            pass
        self._ventana_preview.show()