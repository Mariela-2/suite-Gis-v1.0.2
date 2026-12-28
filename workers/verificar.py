# -*- coding: utf-8 -*-
"""
workers/verificar.py — Worker de VERIFICACIÓN del Excel de coordenadas.

Lee la primera hoja del Excel, calcula área/perímetro de cada conjunto de
coordenadas, compara contra la columna de distancias de referencia, escribe
los resultados (hoja de datos + hoja «Resumen») y genera la hoja «Coord»
con los marcadores PL/C que consumen los generadores de shapefiles.
"""
import os
import math

import openpyxl
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter
from PySide6.QtCore import QThread, Signal

from core.utils import round_bd


# Etiquetas de ENCABEZADO que NUNCA deben marcarse como error.
# Cubre variantes de Este/Norte/Distancia y textos de cabecera de tabla.
_HEADER_TOKENS = {
    "este", "norte", "este norte", "esten", "este (x)",
    "norte (y)", "coordenada este", "coordenada norte",
    "coordenadas", "coordenada", "coordenadas este",
    "coordenadas norte", "dist", "dista", "distancia",
    "distancias", "distancia (m)", "longitud", "lado", "lados",
    "vertice", "vértice", "vertices", "vértices", "punto",
    "puntos", "p", "x", "y", "x (este)", "y (norte)",
    "angulo interno", "ángulo interno", "angulo", "ángulo",
    "mz", "mz:", "lote", "lote:", "destino", "destino:",
    "manzana", "vivienda", "norte(y)", "este(x)",
}

# Palabras clave que identifican una celda de cabecera aunque el texto
# completo no coincida exactamente con un token conocido.
_HEADER_KEYWORDS = ("este", "norte", "dist", "coordenad", "vertice",
                    "vértice", "angulo", "ángulo", "longitud")


def _es_encabezado(v) -> bool:
    """True si el texto de la celda es claramente un ENCABEZADO
    (Este/Norte/Distancia/etc.) y por tanto NO es un dato."""
    if v is None:
        return False
    s = str(v).strip().lower()
    if s == "":
        return False
    s_norm = " ".join(s.split())
    if s_norm in _HEADER_TOKENS:
        return True
    return any(tok in s_norm for tok in _HEADER_KEYWORDS)


def _es_numerico(v) -> bool:
    """True si la celda está vacía o contiene un valor numérico."""
    if v is None:
        return True   # vacío no es "inválido", sólo ausente
    if isinstance(v, (int, float)):
        return True
    s = str(v).strip()
    if s == "":
        return True
    try:
        float(s.replace(",", "."))
        return True
    except (ValueError, TypeError):
        return False


def _celda_con_dato(val_e, val_f) -> bool:
    """True si ambas celdas tienen contenido numérico no vacío."""
    return (_es_numerico(val_e) and _es_numerico(val_f)
            and val_e is not None and val_f is not None
            and str(val_e).strip() != "" and str(val_f).strip() != "")


class WorkerVerificar(QThread):
    log_signal   = Signal(str, str)
    progress     = Signal(int)
    finished_sig = Signal(bool, int, list)   # parámetros compatibles con el panel
    polygons_ready = Signal(list)   # emite lista de polígonos (listas de puntos)
    # Lista de celdas con coordenadas inválidas (letras / símbolos).
    # Cada item: {"row": int, "col": str, "value": str}
    coord_warnings = Signal(list)

    def __init__(self, excel_path, col_ref, tolerancia, decimales,
                 col_este="E", col_norte="F", solo_coordenadas=False,
                 excel_decimales=None):
        super().__init__()
        self.excel_path = excel_path
        self.col_ref    = (col_ref or "C").upper().strip() or "C"
        self.col_este   = (col_este or "E").upper().strip() or "E"
        self.col_norte  = (col_norte or "F").upper().strip() or "F"
        self.tolerancia = tolerancia
        self.decimales  = decimales
        # Número de decimales con el que se MUESTRAN y COMPARAN los
        # resultados dentro del archivo Excel durante la validación. Es
        # independiente de los «decimales del shapefile» (self.decimales) y
        # se aplica con redondeo bancario (Banker's Rounding) de forma
        # consistente en todos los cálculos y comparaciones. Si no se
        # indica, se reutiliza el valor de `decimales`.
        try:
            self.excel_decimales = (int(excel_decimales)
                                    if excel_decimales is not None
                                    else int(decimales))
        except (TypeError, ValueError):
            self.excel_decimales = int(decimales) if decimales is not None else 2
        if self.excel_decimales < 0:
            self.excel_decimales = 0
        # Modo «Usar solo coordenadas»: el Excel solo trae Este/Norte (sin
        # columna de distancias de referencia). En este modo NO se exige la
        # columna de referencia ni se calcula la comparación de perímetro.
        self.solo_coordenadas = bool(solo_coordenadas)
        self.hoja_origen = None

    @staticmethod
    def _col_letter_to_index(letter: str) -> int:
        """Convierte 'A'→1, 'B'→2, ..., 'Z'→26, 'AA'→27, etc."""
        letter = (letter or "").upper().strip()
        n = 0
        for ch in letter:
            if not ('A' <= ch <= 'Z'):
                return 0
            n = n * 26 + (ord(ch) - ord('A') + 1)
        return n

    def run(self):
        try:
            self._do()
        except Exception:
            import traceback
            self.log_signal.emit(f"ERROR CRÍTICO:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, 0, [])

    # Redondeo bancario aplicado a los valores mostrados en el Excel
    def _rb(self, v):
        try:
            return round_bd(float(v), self.excel_decimales)
        except (TypeError, ValueError):
            return v

    def _formato_excel(self) -> str:
        """Formato numérico de celda según «Decimales en hoja Excel»."""
        dec = self.excel_decimales
        return ("0." + ("0" * dec)) if dec > 0 else "0"

    # Lectura de filas de datos
    def _leer_filas_datos(self, ws, este_col, norte_col, compare_col):
        """Precarga (fila, Este, Norte, Referencia) desde la hoja de datos."""
        cols = [este_col, norte_col]
        if compare_col:
            cols.append(compare_col)
        max_col_needed = max(cols)
        filas = []
        for row_idx, row in enumerate(
            ws.iter_rows(min_row=2, max_col=max_col_needed, values_only=True),
            start=2
        ):
            val_e = row[este_col - 1] if len(row) >= este_col else None
            val_f = row[norte_col - 1] if len(row) >= norte_col else None
            if compare_col and len(row) >= compare_col:
                val_c = row[compare_col - 1]
            else:
                val_c = None
            filas.append((row_idx, val_e, val_f, val_c))
        return filas

    @staticmethod
    def _tiene_coordenadas(filas_datos) -> bool:
        """True si existe al menos un par Este/Norte numérico."""
        for _, val_e, val_f, _ in filas_datos:
            if val_e is not None and val_f is not None:
                try:
                    float(val_e)
                    float(val_f)
                    return True
                except (ValueError, TypeError):
                    pass
        return False

    @staticmethod
    def _columna_ref_tiene_datos(filas_datos) -> bool:
        """True si la columna de referencia contiene algún número."""
        for _, _, _, val_c in filas_datos:
            if val_c is not None:
                try:
                    float(val_c)
                    return True
                except (ValueError, TypeError):
                    pass
        return False

    def _preparar_hoja_resumen(self, wb, hoja_resumen):
        """Crea (o limpia) la hoja Resumen y escribe sus encabezados."""
        if hoja_resumen in wb.sheetnames:
            ws_r = wb[hoja_resumen]
            ws_r.delete_rows(1, ws_r.max_row)
        else:
            ws_r = wb.create_sheet(hoja_resumen)
        # Modo «Usar solo coordenadas»: no existen perímetros de referencia,
        # por lo que se omiten las columnas «Perímetro Referencia»,
        # «Diferencia» y «Estado».
        if self.solo_coordenadas:
            headers = ["N°", "Conjunto", "Área", "Perímetro Calculado"]
        else:
            headers = ["N°", "Conjunto", "Área", "Perímetro Referencia",
                       "Perímetro Calculado", "Diferencia", "Estado"]
        for col, tit in enumerate(headers, 1):
            ws_r.cell(1, col).value = tit
        return ws_r

    @staticmethod
    def _fills():
        """Rellenos de celda usados por la validación."""
        return {
            "yellow": PatternFill(start_color="FFFF00", end_color="FFFF00",
                                  fill_type="solid"),
            "green":  PatternFill(start_color="90EE90", end_color="90EE90",
                                  fill_type="solid"),
            "red":    PatternFill(start_color="FF6B6B", end_color="FF6B6B",
                                  fill_type="solid"),
            "red_light": PatternFill(start_color="FFC9C9", end_color="FFC9C9",
                                     fill_type="solid"),
            "blue":   PatternFill(start_color="ADD8E6", end_color="ADD8E6",
                                  fill_type="solid"),
            "none":   PatternFill(fill_type=None),
        }

    @staticmethod
    def _primera_fila_datos(filas_datos):
        """Fila donde EMPIEZA la tabla de coordenadas (primer par numérico).
        Las filas anteriores son encabezados/títulos y no se evalúan."""
        for row_idx, val_e, val_f, _ in filas_datos:
            if _celda_con_dato(val_e, val_f):
                return row_idx
        return None

    @staticmethod
    def _filas_cabecera_lote(filas_datos):
        """Filas «cabecera de lote» (MZ/LOTE/DESTINO).

        Cada bloque de coordenadas va precedido por una fila
        «MZ … LOTE … DESTINO» situada DOS filas por encima del primer
        vértice. En esa fila, la columna del Norte contiene el DESTINO
        (texto libre) que NO debe marcarse como coordenada inválida.
        """
        bloque_inicio = set()
        prev_num = False
        for row_idx, val_e, val_f, _ in filas_datos:
            es_num = _celda_con_dato(val_e, val_f)
            if es_num and not prev_num:
                bloque_inicio.add(row_idx)
            prev_num = es_num
        return {r - 2 for r in bloque_inicio if r - 2 >= 1}

    def _marcar_coordenadas_invalidas(self, ws, filas_datos, este_col,
                                      norte_col, fill_yellow):
        """Marca en AMARILLO toda celda Este/Norte con contenido NO numérico
        (letras, símbolos, texto) y devuelve la lista de incidencias."""
        coord_invalidas = []
        este_letter = get_column_letter(este_col)
        norte_letter = get_column_letter(norte_col)
        primera_fila = self._primera_fila_datos(filas_datos)
        filas_cabecera = self._filas_cabecera_lote(filas_datos)

        for row_idx, val_e, val_f, _ in filas_datos:
            # Saltar lo anterior al inicio real de la tabla de coordenadas.
            if primera_fila is not None and row_idx < primera_fila:
                continue
            for val, col_num, col_letter in (
                (val_e, este_col, este_letter),
                (val_f, norte_col, norte_letter),
            ):
                self._marcar_celda_si_invalida(
                    ws, row_idx, val, col_num, col_letter,
                    norte_col, filas_cabecera, fill_yellow, coord_invalidas)
        return coord_invalidas

    @staticmethod
    def _marcar_celda_si_invalida(ws, row_idx, val, col_num, col_letter,
                                  norte_col, filas_cabecera, fill_yellow,
                                  coord_invalidas):
        """Pinta la celda y registra la incidencia si el valor no es numérico.
        La celda del Norte en una «cabecera de lote» contiene el DESTINO
        (texto libre), por lo que no se considera un error."""
        if val is None or str(val).strip() == "":
            return
        if _es_encabezado(val):
            return
        if col_num == norte_col and row_idx in filas_cabecera:
            return
        if not _es_numerico(val):
            ws.cell(row_idx, col_num).fill = fill_yellow
            coord_invalidas.append({
                "row":   row_idx,
                "col":   col_letter,
                "value": str(val),
            })

    def _informar_coordenadas_invalidas(self, coord_invalidas):
        """Publica en el log las celdas de coordenadas no numéricas."""
        if coord_invalidas:
            self.log_signal.emit(
                f"⚠ Se detectaron {len(coord_invalidas)} celda(s) de "
                "coordenadas con datos NO numéricos (marcadas en amarillo).",
                "cross"
            )
            for ci in coord_invalidas[:50]:
                self.log_signal.emit(
                    f"  • Celda {ci['col']}{ci['row']}: «{ci['value']}»",
                    "warn"
                )
            if len(coord_invalidas) > 50:
                self.log_signal.emit(
                    f"  … y {len(coord_invalidas) - 50} más.", "warn")
        # Notificar al panel (aunque sea lista vacía, para limpiar estado).
        self.coord_warnings.emit(list(coord_invalidas))

    @staticmethod
    def _limpiar_columna_diferencia(ws, n, fill_none):
        """Quita el fondo celeste de la columna «Diferencia» (K=11) en toda
        la franja de datos antes de recalcular, para que no sobreviva ningún
        resto de color en filas que ya no se vuelven a pintar."""
        for _r in range(2, n + 2):
            try:
                ws.cell(_r, 11).fill = fill_none
            except Exception:
                pass

    # Procesamiento de conjuntos
    @staticmethod
    def _buscar_inicio_conjunto(filas_datos, idx):
        """Avanza `idx` hasta la primera fila con Este/Norte numéricos."""
        n = len(filas_datos)
        while idx < n:
            _, val_e, val_f, _ = filas_datos[idx]
            if val_e is not None and val_f is not None:
                try:
                    float(val_e)
                    float(val_f)
                    return idx
                except (ValueError, TypeError):
                    idx += 1
            else:
                idx += 1
        return idx

    def _recolectar_vertices(self, ws, filas_datos, idx, este_col, norte_col,
                             fill_yellow):
        """Lee los vértices consecutivos de un conjunto.

        Devuelve (X, Y, distancias_ref, idx, errores_en_conjunto)."""
        n = len(filas_datos)
        X, Y, distancias_ref = [], [], []
        errores = False
        while idx < n:
            row_idx, val_e, val_f, val_c = filas_datos[idx]
            if val_e is None or val_f is None:
                idx += 1
                break
            try:
                x = float(val_e)
                y = float(val_f)
            except (ValueError, TypeError):
                ws.cell(row_idx, este_col).fill = fill_yellow
                ws.cell(row_idx, norte_col).fill = fill_yellow
                errores = True
                idx += 1
                break
            X.append(x)
            Y.append(y)
            if val_c is not None:
                try:
                    distancias_ref.append(self._rb(float(val_c)))
                except (ValueError, TypeError):
                    pass
            idx += 1
        return X, Y, distancias_ref, idx, errores

    def _calcular_geometria(self, X, Y, distancias_ref):
        """Área, perímetro y medidas perimétricas de un conjunto de puntos."""
        area = 0.0
        perimetro = 0.0
        perimetrico = []
        for j in range(len(X) - 1):
            area += X[j] * Y[j + 1] - X[j + 1] * Y[j]
            dist = self._rb(math.hypot(X[j + 1] - X[j], Y[j + 1] - Y[j]))
            perimetrico.append(dist)
            perimetro += dist
        area += X[-1] * Y[0] - X[0] * Y[-1]
        area = abs(area / 2.0)
        dist_cierre = self._rb(math.hypot(X[0] - X[-1], Y[0] - Y[-1]))
        perimetrico.append(dist_cierre)
        perimetro = self._rb(perimetro + dist_cierre)
        area = self._rb(area)
        perimetro_ref = self._rb(sum(distancias_ref)) if distancias_ref else None
        diferencia = 0.0
        coinciden = True
        if perimetro_ref is not None:
            diferencia = abs(perimetro - perimetro_ref)
            coinciden = diferencia <= self.tolerancia
        return {
            "area": area, "perimetro": perimetro, "perimetrico": perimetrico,
            "perimetro_ref": perimetro_ref, "diferencia": diferencia,
            "coinciden": coinciden,
        }

    def _escribir_encabezados_resultado(self, ws, start_row):
        """Escribe los títulos de las columnas de resultados (G en adelante)
        en la fila anterior al primer vértice del conjunto."""
        if start_row <= 1:
            return
        headers = [None, "Área", "Perímetro Total", "Medidas Perimétricas"]
        if not self.solo_coordenadas:
            headers.append("Diferencia")
        for col_idx, titulo in enumerate(headers, 7):
            if titulo is None:
                continue
            if ws.cell(start_row - 1, col_idx).value is None:
                ws.cell(start_row - 1, col_idx).value = titulo

    def _escribir_diferencia_segmento(self, ws, fila, val, compare_col,
                                      fills, coord_invalidas):
        """Escribe la columna «Diferencia» (K=11) de un segmento y colorea
        las discrepancias fuera de tolerancia."""
        comp_val = ws.cell(fila, compare_col).value
        ws.cell(fila, compare_col).fill = fills["none"]
        # El relleno se REINICIA SIEMPRE antes de evaluar el segmento; solo
        # se vuelve a pintar si el segmento sigue fuera de tolerancia.
        c_dif = ws.cell(fila, 11)
        c_dif.value = None
        c_dif.fill = fills["none"]
        if comp_val is None or str(comp_val).strip() == "":
            return
        try:
            ref_val = self._rb(float(comp_val))
        except (ValueError, TypeError):
            # Valor de DISTANCIA no numérico dentro de la tabla
            # (texto/símbolo) → error real: rojo claro.
            if not _es_encabezado(comp_val):
                ws.cell(fila, compare_col).fill = fills["red_light"]
                coord_invalidas.append({
                    "row":   fila,
                    "col":   get_column_letter(compare_col),
                    "value": str(comp_val),
                })
                self.log_signal.emit(
                    "  • Distancia inválida en "
                    f"{get_column_letter(compare_col)}{fila}: «{comp_val}»",
                    "warn")
            return
        dif_seg = self._rb(ref_val - val)
        # Cuando la diferencia es 0 NO se muestra el número; la celda
        # queda vacía. Solo se escribe un valor cuando es distinto de 0.
        if dif_seg != 0:
            c_dif = ws.cell(fila, 11)
            c_dif.value = dif_seg
            c_dif.number_format = self._formato_excel()
        if abs(ref_val - val) > self.tolerancia:
            ws.cell(fila, 10).fill = fills["blue"]
            ws.cell(fila, compare_col).fill = fills["blue"]
            ws.cell(fila, 11).fill = fills["blue"]

    def _escribir_resultados_conjunto(self, ws, start_row, geo, conjunto_number,
                                      compare_col, fills, coord_invalidas):
        """Escribe los resultados del conjunto en la hoja de datos
        (número, área, perímetro y medidas perimétricas por segmento)."""
        fmt = self._formato_excel()
        self._escribir_encabezados_resultado(ws, start_row)
        # Numeración consecutiva del conjunto (col G), formato de dos
        # dígitos: «Conjunto 01», «Conjunto 02», …
        ws.cell(start_row, 7).value = f"Conjunto {conjunto_number:02d}"
        c_area = ws.cell(start_row, 8)
        c_area.value = geo["area"]
        c_area.number_format = fmt
        c_perim = ws.cell(start_row, 9)
        c_perim.value = geo["perimetro"]
        c_perim.number_format = fmt

        for j, val in enumerate(geo["perimetrico"]):
            fila = start_row + j
            c_med = ws.cell(fila, 10)
            c_med.value = val
            c_med.number_format = fmt
            c_med.fill = fills["none"]
            # En modo «Usar solo coordenadas» no hay columna de referencia:
            # no se calcula ni escribe «Diferencia».
            if not compare_col:
                c_dif = ws.cell(fila, 11)
                c_dif.value = None
                c_dif.fill = fills["none"]
                continue
            self._escribir_diferencia_segmento(ws, fila, val, compare_col,
                                               fills, coord_invalidas)

        c_ptot = ws.cell(start_row + len(geo["perimetrico"]), 10)
        c_ptot.value = geo["perimetro"]
        c_ptot.number_format = fmt

    def _escribir_fila_resumen(self, ws_r, summary_row, conjunto_number, geo,
                               fills):
        """Escribe la fila del conjunto en la hoja «Resumen»."""
        fmt = self._formato_excel()
        ws_r.cell(summary_row, 1).value = conjunto_number
        ws_r.cell(summary_row, 2).value = f"Conjunto {conjunto_number:02d}"
        c_sa = ws_r.cell(summary_row, 3)
        c_sa.value = geo["area"]
        c_sa.number_format = fmt
        if self.solo_coordenadas:
            # N° | Conjunto | Área | Perím. Calc.
            c_sp = ws_r.cell(summary_row, 4)
            c_sp.value = geo["perimetro"]
            c_sp.number_format = fmt
            return
        # N° | Conjunto | Área | Perím. Ref. | Perím. Calc. | Dif. | Estado
        perimetro_ref = geo["perimetro_ref"]
        c_sr = ws_r.cell(summary_row, 4)
        if perimetro_ref is not None:
            c_sr.value = perimetro_ref
            c_sr.number_format = fmt
        else:
            c_sr.value = "N/A"
        c_sp = ws_r.cell(summary_row, 5)
        c_sp.value = geo["perimetro"]
        c_sp.number_format = fmt
        if perimetro_ref is None:
            ws_r.cell(summary_row, 6).value = "N/A"
            ws_r.cell(summary_row, 7).value = "N/A"
            return
        # Columna «Diferencia» = Perímetro Referencia − Perímetro Calculado,
        # con los decimales configurados (incluido el 0) y redondeo bancario.
        color_celda = fills["green"] if geo["coinciden"] else fills["red"]
        dif_total = self._rb(perimetro_ref - geo["perimetro"])
        cell_dif = ws_r.cell(summary_row, 6)
        # Normaliza «-0.0» a 0.0 para evitar «-0.00».
        cell_dif.value = dif_total + 0.0
        cell_dif.number_format = fmt
        cell_dif.fill = color_celda
        # Columna «Estado»: OK (verde) dentro de tolerancia; «Corregir»
        # (rojo) si la supera. Se evalúa sobre la diferencia REDONDEADA
        # (la que ve el usuario) para que «Diferencia» y «Estado» coincidan.
        dentro_tol = abs(dif_total) <= (self.tolerancia + 1e-9)
        cell_est = ws_r.cell(summary_row, 7)
        if dentro_tol:
            cell_est.value = "OK"
            cell_est.fill = fills["green"]
        else:
            cell_est.value = "Corregir"
            cell_est.fill = fills["red"]

    def _guardar_con_sufijo(self, wb, nombre_archivo, sufijo):
        """Guarda el Excel; si está bloqueado crea una copia con sufijo."""
        try:
            wb.save(nombre_archivo)
        except PermissionError:
            base, ext = os.path.splitext(nombre_archivo)
            nombre_alt = f"{base}{sufijo}{ext}"
            wb.save(nombre_alt)
            self.log_signal.emit(
                "No se pudo guardar sobre el original. "
                f"Se creó: {os.path.basename(nombre_alt)}", "warn")

    def _abrir_workbook_datos(self, nombre_archivo):
        """Abre el Excel en modo solo-datos con mensajes de error claros."""
        if not nombre_archivo or not os.path.exists(nombre_archivo):
            raise FileNotFoundError(
                f"No se encuentra el archivo: {nombre_archivo}")
        try:
            return openpyxl.load_workbook(nombre_archivo, data_only=True)
        except PermissionError:
            raise PermissionError(
                "El archivo está ABIERTO. Ciérralo y vuelve a intentar.")
        except Exception as e:
            raise RuntimeError(f"Error al abrir el archivo: {e}")

    def _resolver_columnas(self, ws):
        """Índices de columnas Este/Norte/Referencia según lo configurado."""
        este_col = self._col_letter_to_index(self.col_este) or 5
        norte_col = self._col_letter_to_index(self.col_norte) or 6
        if self.solo_coordenadas:
            # Modo «Usar solo coordenadas»: no existe columna de distancias
            # de referencia; se anula la comparación.
            compare_col = None
        else:
            try:
                col_str = (self.col_ref or "C").strip().upper() or "C"
                compare_col = ws[col_str + "1"].column
            except Exception:
                compare_col = 3
        return este_col, norte_col, compare_col

    def _do(self):
        nombre_archivo = self.excel_path
        hoja_resumen = "Resumen"

        wb = self._abrir_workbook_datos(nombre_archivo)
        try:
            self.hoja_origen = wb.sheetnames[0]
            hoja_datos = self.hoja_origen
            ws = wb[hoja_datos]

            este_col, norte_col, compare_col = self._resolver_columnas(ws)

            filas_datos = self._leer_filas_datos(ws, este_col, norte_col,
                                                 compare_col)
            if not filas_datos:
                raise ValueError(
                    "No se encontraron filas con datos en la hoja seleccionada.")

            if not self._tiene_coordenadas(filas_datos):
                # Mensaje dinámico: refleja las columnas realmente
                # configuradas (Este/Norte).
                raise ValueError(
                    "No se encontraron coordenadas numéricas en las columnas "
                    f"{self.col_este} (Este) y {self.col_norte} (Norte).")

            # Reabrir en modo editable para escribir resultados.
            wb.close()
            wb = None
            wb = openpyxl.load_workbook(nombre_archivo)
            ws = wb[hoja_datos]
            ws_r = self._preparar_hoja_resumen(wb, hoja_resumen)

            fills = self._fills()

            # Volver a precargar filas con el workbook de escritura.
            filas_datos = self._leer_filas_datos(ws, este_col, norte_col,
                                                 compare_col)
            n = len(filas_datos)

            coord_invalidas = self._marcar_coordenadas_invalidas(
                ws, filas_datos, este_col, norte_col, fills["yellow"])
            self._informar_coordenadas_invalidas(coord_invalidas)
            self._coord_invalidas = coord_invalidas

            columna_ref_tiene_datos = self._columna_ref_tiene_datos(filas_datos)

            self.progress.emit(10)
            self.log_signal.emit(
                f"Hojas encontradas: {', '.join(wb.sheetnames)}", "arrow")
            self.log_signal.emit(" — CALCULANDO GEOMETRÍA", "separator")
            self.log_signal.emit(
                f"Columnas: Este={self.col_este} · Norte={self.col_norte} · "
                f"Ref={self.col_ref} | Hoja: {hoja_datos} | "
                f"Tolerancia: ±{self.tolerancia} m",
                "arrow"
            )

            # En modo «Usar solo coordenadas» NO se exige columna de
            # referencia: el Excel únicamente contiene Este/Norte.
            if not columna_ref_tiene_datos and not self.solo_coordenadas:
                self.log_signal.emit(
                    f"⚠ La columna '{self.col_ref}' no contiene distancias "
                    "de referencia numéricas. Verifique que las distancias "
                    "estén en la columna correcta o seleccione otra columna "
                    "en 'Col. ref.' antes de continuar.",
                    "cross"
                )
                wb.close()
                wb = None
                self.finished_sig.emit(False, 0, [])
                return

            if compare_col:
                self._limpiar_columna_diferencia(ws, n, fills["none"])

            resultado = self._procesar_conjuntos(
                ws, ws_r, filas_datos, este_col, norte_col, compare_col,
                fills, coord_invalidas)

            self._guardar_con_sufijo(wb, nombre_archivo, "_resultado")

            # Crear hoja Coord con los marcadores PL/C.
            self._crear_hoja_coord(wb, nombre_archivo)

            # Emitir resumen final.
            self.log_signal.emit(
                f"Conjuntos OK: {resultado['ok']} | "
                f"Con errores: {resultado['con_errores']}", "arrow")
            if resultado["todos_ok"]:
                self.log_signal.emit(
                    "Todos los polígonos coinciden dentro de la tolerancia.",
                    "check")
            else:
                self.log_signal.emit(
                    "Hay discrepancias. Corrige el Excel y vuelve a intentar.",
                    "cross")

            # Emitir puntos para previsualización (si hay).
            if getattr(self, "_polygons_points", None):
                self.polygons_ready.emit(self._polygons_points)
            self.finished_sig.emit(resultado["todos_ok"], resultado["ok"], [])

        finally:
            if wb is not None:
                try:
                    wb.close()
                except Exception:
                    pass

    def _procesar_conjuntos(self, ws, ws_r, filas_datos, este_col, norte_col,
                            compare_col, fills, coord_invalidas):
        """Bucle principal: procesa cada conjunto de coordenadas y escribe
        resultados en la hoja de datos y en «Resumen»."""
        n = len(filas_datos)
        idx = 0
        todos_ok = True
        conjuntos_procesados = 0
        conjuntos_con_errores = 0
        self._polygons_points = []
        summary_row = 2
        conjunto_number = 1

        while idx < n:
            idx = self._buscar_inicio_conjunto(filas_datos, idx)
            if idx >= n:
                break

            start_row = filas_datos[idx][0]
            X, Y, distancias_ref, idx, errores = self._recolectar_vertices(
                ws, filas_datos, idx, este_col, norte_col, fills["yellow"])

            if errores:
                conjuntos_con_errores += 1
                self.log_signal.emit(
                    f"Conjunto {conjunto_number}: datos no numéricos "
                    "(marcados en amarillo)", "warn")
                conjunto_number += 1
                continue

            if len(X) >= 3:
                self._polygons_points.append(list(zip(X, Y)))
                geo = self._calcular_geometria(X, Y, distancias_ref)
                if not geo["coinciden"]:
                    todos_ok = False
                    conjuntos_con_errores += 1
                    dec = self.excel_decimales
                    self.log_signal.emit(
                        f"Conjunto {conjunto_number}: perímetro calculado = "
                        f"{geo['perimetro']:.{dec}f} m, "
                        f"referencia = {geo['perimetro_ref']:.{dec}f} m, "
                        f"diferencia = {geo['diferencia']:.{dec}f} m "
                        f"(tolerancia = {self.tolerancia} m)",
                        "cross")
                else:
                    conjuntos_procesados += 1

                self._escribir_resultados_conjunto(
                    ws, start_row, geo, conjunto_number, compare_col, fills,
                    coord_invalidas)
                self._escribir_fila_resumen(ws_r, summary_row,
                                            conjunto_number, geo, fills)
                summary_row += 1
                conjunto_number += 1
            else:
                self.log_signal.emit(
                    f"Fila {start_row}: solo {len(X)} puntos (mínimo 3)",
                    "warn")
                conjunto_number += 1

            # Emitir progreso acotado durante el cálculo.
            progreso = 10 + int(80 * idx / n)
            if progreso > 30:
                progreso = 30
            self.progress.emit(progreso)

        return {"todos_ok": todos_ok, "ok": conjuntos_procesados,
                "con_errores": conjuntos_con_errores}

    # Hoja Coord (PL / coordenadas / C)
    def _copiar_bloque_coord(self, ws_d, filas_origen, idx, fila_destino):
        """Copia un bloque de coordenadas a la hoja Coord con marcadores
        PL/C. Devuelve (idx, fila_destino) actualizados."""
        n = len(filas_origen)
        ws_d.cell(fila_destino, 1).value = "PL"
        fila_destino += 1
        while idx < n:
            _, v_e, v_f = filas_origen[idx]
            if v_e is None or v_f is None:
                idx += 1
                break
            try:
                ws_d.cell(fila_destino, 1).value = float(v_e)
                ws_d.cell(fila_destino, 2).value = float(v_f)
                fila_destino += 1
                idx += 1
            except (ValueError, TypeError):
                idx += 1
                break
        ws_d.cell(fila_destino, 1).value = "C"
        fila_destino += 1
        return idx, fila_destino

    @staticmethod
    def _ajustar_ancho_columnas(ws_d):
        """Ajusta el ancho de las columnas de la hoja Coord al contenido."""
        for col in ws_d.columns:
            max_len = 0
            col_letter = get_column_letter(col[0].column)
            for cell in col:
                try:
                    cell_len = len(str(cell.value)) if cell.value is not None else 0
                    if cell_len > max_len:
                        max_len = cell_len
                except Exception:
                    pass
            ws_d.column_dimensions[col_letter].width = max(max_len + 3, 10)

    def _crear_hoja_coord(self, wb, nombre_archivo):
        """Crea la hoja «Coord» con los bloques PL/C que consumen los
        generadores de shapefiles."""
        hoja_origen = self.hoja_origen
        if not hoja_origen:
            hoja_origen = wb.sheetnames[0]
        hoja_destino = "Coord"
        if hoja_origen not in wb.sheetnames:
            return
        ws_origen = wb[hoja_origen]

        if hoja_destino in wb.sheetnames:
            ws_d = wb[hoja_destino]
            ws_d.delete_rows(1, ws_d.max_row)
        else:
            ws_d = wb.create_sheet(hoja_destino)

        filas_origen = self._precargar_filas_coord(ws_origen)

        fila_destino = 1
        idx = 0
        n = len(filas_origen)
        while idx < n:
            _, val_e, val_f = filas_origen[idx]
            if not self._es_par_numerico(val_e, val_f):
                idx += 1
                continue
            idx, fila_destino = self._copiar_bloque_coord(
                ws_d, filas_origen, idx, fila_destino)

        self._ajustar_ancho_columnas(ws_d)
        self._guardar_con_sufijo(wb, nombre_archivo, "_final")

    def _precargar_filas_coord(self, ws_origen):
        """Lee las columnas configurables de Este/Norte de la hoja origen."""
        este_col = self._col_letter_to_index(self.col_este) or 5
        norte_col = self._col_letter_to_index(self.col_norte) or 6
        max_col = max(este_col, norte_col)
        filas_origen = []
        for row_idx, row in enumerate(
            ws_origen.iter_rows(min_row=2, max_col=max_col, values_only=True),
            start=2
        ):
            val_e = row[este_col - 1] if len(row) >= este_col else None
            val_f = row[norte_col - 1] if len(row) >= norte_col else None
            filas_origen.append((row_idx, val_e, val_f))
        while filas_origen and filas_origen[-1][1] is None:
            filas_origen.pop()
        return filas_origen

    @staticmethod
    def _es_par_numerico(val_e, val_f):
        """Indica si el par Este/Norte contiene dos valores numéricos."""
        if val_e is None or val_f is None:
            return False
        try:
            float(val_e)
            float(val_f)
            return True
        except (ValueError, TypeError):
            return False
