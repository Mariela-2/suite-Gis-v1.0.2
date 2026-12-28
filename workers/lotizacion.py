# -*- coding: utf-8 -*-
"""
workers/lotizacion.py — Worker de LOTIZACIÓN.

Sigue el patrón QThread de workers/shapefiles.py con las mismas señales
públicas.

El shapefile de LOTES se escribe con el esquema:
    POLI_ID  LOTE  MANZANA  OBSERV  AREA_M2  PERIM_M  N_VERT

LOTE y MANZANA se leen del Excel de entrada buscando filas de cabecera tipo:
    Col B → Manzana,  Col D → Lote,  Col F → Destino

El primer polígono es la MATRIZ y se escribe en su propio shapefile.
Si las cabeceras están incompletas o no coinciden con los lotes, se emite
la señal `attribute_errors` con las filas a corregir.
"""
from __future__ import annotations

import os
import re
import traceback
from typing import List, Dict, Tuple, Optional

import openpyxl
import geopandas as gpd
from shapely.geometry import LineString, Polygon
from shapely.ops import orient
from PySide6.QtCore import QThread, Signal, QMutex, QWaitCondition

from config.colors import CRS_MAP
from core.utils import round_bd, _poly_letter, ts_full
from workers.shp_schema import write_shapefile


def _shp_safe_columns(gdf):
    """Garantiza nombres de columna válidos para el formato ESRI Shapefile.

    El driver ESRI Shapefile trunca los nombres de campo a 10 caracteres y
    emite un RuntimeWarning («Normalized/laundered field name»). Esta función
    acorta de forma controlada y única cualquier nombre > 10 caracteres
    ANTES de escribir, evitando truncados inesperados y avisos. La columna
    «geometry» nunca se altera. Es idempotente y no afecta a los datos.
    """
    try:
        rename = {}
        used = set()
        for col in gdf.columns:
            if col == gdf.geometry.name:
                continue
            name = str(col)
            if len(name) <= 10:
                used.add(name.upper())
                continue
            base = name[:10]
            cand = base
            k = 1
            # Evitar colisiones tras el recorte (p.ej. dos campos largos).
            while cand.upper() in used:
                suffix = str(k)
                cand = base[:10 - len(suffix)] + suffix
                k += 1
            used.add(cand.upper())
            rename[col] = cand
        if rename:
            gdf = gdf.rename(columns=rename)
    except Exception:
        # Nunca debe impedir el guardado: ante cualquier problema, se
        # devuelve el GeoDataFrame original sin modificar.
        return gdf
    return gdf


def _normalize_lote(raw) -> Optional[str]:
    """Normaliza el valor de LOTE leído del Excel a TEXTO.

    • None / "" → None (atributo vacío en el shapefile).
    • Números (int/float u «1.0» en texto) → representación entera «1».
    • Alfanuméricos («1a», « 1AB ») → MAYÚSCULAS sin espacios («1A», «1AB»).
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "":
        return None
    # Números que openpyxl entrega como float (1 → 1.0) o texto numérico.
    try:
        f = float(s)
        if f == int(f):
            return str(int(f))
        return s.upper()
    except (TypeError, ValueError):
        return s.replace(" ", "").upper()


#  Regex y constantes para la lectura de cabeceras de lote
# Detecta el texto inicial de cualquier fila de cabecera de lote, p.ej.
#   "1.-                      MZ:"
#   "12.-  MZ :"
#   "3 .- MZ:"
# Los patrones evitan cuantificadores ambiguos consecutivos (p. ej.
# «\s*:?\s*»), que provocan backtracking polinomial con entradas largas:
# el sufijo opcional «:» va agrupado con su espacio posterior.
_RE_HEADER_A = re.compile(r"^\s*\d+\s*\.\s*-.*MZ\s*(?::\s*)?$", re.IGNORECASE)
# En col C esperamos algo del estilo "LOTE:" / "LOTE"
_RE_HEADER_C = re.compile(r"^\s*LOTE\s*(?::\s*)?$", re.IGNORECASE)
# En col E esperamos algo del estilo "DESTINO:" / "DESTINO"
_RE_HEADER_E = re.compile(r"^\s*DESTINO\s*(?::\s*)?$", re.IGNORECASE)

# Nombres reservados de hojas que NO contienen las cabeceras
_RESERVED_SHEETS = {"Coord", "coord", "COORD"}

# Columnas del Excel donde vive cada atributo de la cabecera de lote.
_DEST_COL, _MZ_COL, _LOTE_COL = "F", "B", "D"


class WorkerLotizacion(QThread):
    log_signal   = Signal(str, str)
    progress     = Signal(int)
    finished_sig = Signal(bool, str)
    polygons_ready = Signal(list)
    report_data    = Signal(dict)

    # Señales de integración (idénticas a WorkerShapefiles)
    validation_result  = Signal(dict)
    validation_summary = Signal(list)
    row_error          = Signal(int, str)

    # Lista de incidencias en atributos de lote.
    # Cada item: {"excel_row": int, "sheet": str, "issue": str}
    attribute_errors = Signal(list)

    # Se emite cuando NO se detecta matriz en el Excel. El panel la usa para
    # deshabilitar el campo de nombre de la matriz y avisar al usuario de
    # DÓNDE está el problema.
    matriz_missing = Signal(str)   # mensaje explicativo
    # Se emite cuando el Excel está abierto y no se pudo guardar (para que
    # el panel muestre un aviso pidiendo cerrarlo).
    excel_locked_sig = Signal(str)

    # Datos obligatorios (MANZANA / LOTE) incompletos.
    # Se emite con la lista de incidencias y la lista de celdas a resaltar
    # en amarillo. El panel muestra un cuadro de confirmación
    # «¿Desea continuar de todas formas?» y responde con
    # set_continue_decision().
    # Cada incidencia: {"excel_row": int, "sheet": str, "issue": str}
    # Cada celda     : {"row": int, "col": str, "sheet": str}
    incomplete_data = Signal(list, list)

    # Campo «Condición» (DESTINO) incompleto en uno o más lotes.
    # Se emite ANTES de escribir el shapefile de lotes con:
    #   • lote_attrs : lista de dicts de lote (incluye 'area' calculada).
    #   • n_faltantes: cuántos lotes no tienen condición.
    # El panel muestra el cuadro de 3 opciones (Omitir / Completar /
    # Cancelar) y, si procede, el editor jerárquico; luego responde con
    # set_condicion_decision(role, edited_attrs).
    condicion_missing = Signal(list, int)

    def __init__(self, excel_path, out_dir, matriz_name, lotiz_name, crs_name,
                 decimales, gen_lados=False, apply_corrections: bool = True,
                 area_decimals: int | None = None,
                 oracle_decimals: int | None = None,
                 modo_excel: str = "auto",
                 revisar_atributos: bool = False):
        super().__init__()
        self.excel_path  = excel_path
        self.out_dir     = out_dir
        self.matriz_name = matriz_name
        self.lotiz_name  = lotiz_name
        # Modo de interpretación del Excel (elegido por el usuario)
        #   "matriz_lotes" → el PRIMER polígono es la MATRIZ y el resto lotes.
        #   "solo_lotes"   → TODOS los polígonos son lotes (no hay matriz).
        #   "auto"         → se deduce por las cabeceras.
        self.modo_excel  = (modo_excel or "auto").strip().lower()
        self.crs_epsg    = CRS_MAP.get(crs_name, "EPSG:32718")
        self.crs_name    = crs_name
        self.decimales   = decimales
        # Decimales para AREA_M2 / PERIMETRO_M (precisión del área).
        # Por defecto 5 (precisión sub-mm en UTM, compatible con Oracle).
        self.area_decimals = 5 if area_decimals is None else int(area_decimals)
        # Decimales a los que se cuantiza la GEOMETRÍA para que Oracle
        # Spatial no detecte falsas superposiciones. Por defecto coincide
        # con area_decimals (Oracle SDO_TOLERANCE = 5×10^-(N+1)).
        self.oracle_decimals = (self.area_decimals if oracle_decimals is None
                                else int(oracle_decimals))
        self.gen_lados   = gen_lados
        self.apply_corrections = apply_corrections
        # Si es True, el editor de atributos (Manzana · Lote · Destino) se
        # abre SIEMPRE antes de escribir el shapefile, aunque no falte
        # ningún dato — permite modificar valores existentes.
        self.revisar_atributos = bool(revisar_atributos)
        self._errors    = []
        self._warnings  = []
        self._poly_rows = []
        self._validation_results = []
        self._lote_attrs: List[Dict] = []  # rellena tras _read_lote_headers
        self._has_matriz = True
        # True si al escribir el Excel se detectó que estaba abierto o
        # bloqueado. El panel lo consulta para avisar al usuario.
        self._excel_locked: bool = False

        # Sincronización para el cuadro de confirmación de datos incompletos
        # (MANZANA / LOTE). El worker corre en un QThread y el diálogo debe
        # mostrarse en el hilo de la GUI; por eso se bloquea aquí hasta que
        # el panel responda con set_continue_decision().
        self._wait_mutex = QMutex()
        self._wait_cond  = QWaitCondition()
        self._continue_decision: Optional[bool] = None

        # Sincronización para el flujo del campo «Condición»
        #   role ∈ {"omitir", "completar"/"ok", "cancel"}
        #   _condicion_role     → decisión tomada por el usuario.
        #   _condicion_attrs    → attrs ya editados (cuando role indica
        #                         que se completaron las condiciones).
        #   _omit_condicion     → True si el shapefile NO debe incluir el
        #                         campo «Condición» (DESTINO).
        self._cond_mutex = QMutex()
        self._cond_cond  = QWaitCondition()
        self._condicion_role: Optional[str] = None
        self._condicion_attrs: Optional[List[Dict]] = None
        self._omit_condicion: bool = False
        # Si el usuario dejó marcada «Aplicar también al Excel», tras
        # completar los destinos se escriben en las celdas vacías de la
        # columna F del Excel original.
        self._apply_condicion_to_excel: bool = False

    #  PUNTO DE ENTRADA DEL THREAD
    def run(self):
        try:
            self._do()
        except Exception:
            self.log_signal.emit(f"ERROR:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, "")

    # Confirmación de datos incompletos (thread-safe)
    def set_continue_decision(self, cont: bool):
        """
        Lo invoca el panel (hilo GUI) tras mostrar el cuadro de confirmación
        de datos incompletos. Despierta al worker que está esperando.
        """
        self._wait_mutex.lock()
        self._continue_decision = bool(cont)
        self._wait_cond.wakeAll()
        self._wait_mutex.unlock()

    def _ask_continue_incomplete(self, errors: list, cells: list) -> bool:
        """
        Emite la señal `incomplete_data` y BLOQUEA el hilo del worker hasta
        que el panel responda mediante set_continue_decision(). Devuelve la
        decisión del usuario (True = continuar, False = cancelar).
        """
        self._wait_mutex.lock()
        self._continue_decision = None
        # Emitir fuera/dentro del lock da igual: la señal es asíncrona y la
        # respuesta llegará por set_continue_decision() con el mismo lock.
        self.incomplete_data.emit(list(errors), list(cells))
        while self._continue_decision is None:
            self._wait_cond.wait(self._wait_mutex)
        decision = bool(self._continue_decision)
        self._wait_mutex.unlock()
        return decision

    # Flujo del campo «Condición» (thread-safe)
    def set_condicion_decision(self, role: str,
                               edited_attrs: Optional[List[Dict]] = None,
                               apply_excel: bool = False):
        """
        Lo invoca el panel (hilo GUI) tras mostrar el cuadro de 3 opciones y,
        si procede, el editor jerárquico. Despierta al worker en espera.

        role : "omitir"    → exportar SIN el campo «Condición».
               "completar" → usar `edited_attrs` (todas con condición).
               "cancel"    → cancelar la generación.
        apply_excel : si es True y role == "completar", los destinos se
               escriben además en las celdas vacías de la columna F del
               Excel original.
        """
        self._cond_mutex.lock()
        self._condicion_role = (role or "cancel").strip().lower()
        self._condicion_attrs = edited_attrs
        self._apply_condicion_to_excel = bool(apply_excel)
        self._cond_cond.wakeAll()
        self._cond_mutex.unlock()

    def _ask_condicion(self, lote_attrs: List[Dict], n_faltantes: int) -> str:
        """
        Emite `condicion_missing` y BLOQUEA hasta que el panel responda con
        set_condicion_decision(). Devuelve el rol elegido. Si el usuario
        completó condiciones, los nuevos valores ya quedaron en
        `self._condicion_attrs`.
        """
        self._cond_mutex.lock()
        self._condicion_role = None
        self._condicion_attrs = None
        self.condicion_missing.emit(list(lote_attrs), int(n_faltantes))
        while self._condicion_role is None:
            self._cond_cond.wait(self._cond_mutex)
        role = self._condicion_role
        self._cond_mutex.unlock()
        return role

    #  LECTURA DE COORDENADAS (hoja "Coord")
    @staticmethod
    def _cerrar_anillo(cur, cur_start_row, row_idx, polygons_data,
                       excel_rows_start, log, sufijo):
        """Cierra el anillo en curso si tiene al menos 3 vértices."""
        if len(cur) >= 3:
            polygons_data.append(cur[:])
            excel_rows_start.append(cur_start_row or row_idx)
            log.emit(f"Polígono #{len(polygons_data)} {sufijo}", "ok")

    def _read_polygons(self, ws, log):
        """Lee los bloques PL/…/C de la hoja Coord como listas de puntos."""
        polygons_data = []
        excel_rows_start = []
        cur = []
        cur_start_row = None
        row_idx = 0
        for row in ws.iter_rows(min_row=1, max_col=2, values_only=True):
            row_idx += 1
            v1, v2 = row
            if v1 is None and v2 is None:
                continue
            s = str(v1).strip().upper() if v1 is not None else ""
            if s in ("PL", "C"):
                self._cerrar_anillo(cur, cur_start_row, row_idx,
                                    polygons_data, excel_rows_start, log,
                                    "detectado")
                cur = []
                cur_start_row = None
                continue
            try:
                pt = (float(v1), float(v2))
            except (TypeError, ValueError):
                continue
            if not cur:
                cur_start_row = row_idx
            cur.append(pt)
        self._cerrar_anillo(cur, cur_start_row, row_idx, polygons_data,
                            excel_rows_start, log, "— fin de archivo")
        return polygons_data, excel_rows_start

    #  LECTURA DE CABECERAS DE LOTE
    @staticmethod
    def _fila_es_cabecera(row) -> bool:
        """True si la fila del Excel tiene aspecto de cabecera de lote."""
        cell_a = "" if row[0] is None else str(row[0])
        cell_c = "" if len(row) < 3 or row[2] is None else str(row[2])
        cell_e = "" if len(row) < 5 or row[4] is None else str(row[4])
        return bool(_RE_HEADER_A.match(cell_a)) or (
            bool(_RE_HEADER_C.match(cell_c))
            and bool(_RE_HEADER_E.match(cell_e))
        )

    @staticmethod
    def _incidencias_cabecera(manzana, lote_val, destino, excel_row,
                              sheet_name, empty_cells) -> List[str]:
        """Incidencias de una cabecera y celdas vacías a resaltar."""
        row_issues: List[str] = []
        if not manzana:
            row_issues.append("MANZANA vacía (columna B)")
            empty_cells.append({"row": excel_row, "col": "B",
                                "sheet": sheet_name})
        if lote_val is None:
            row_issues.append("LOTE vacío (columna D)")
            empty_cells.append({"row": excel_row, "col": "D",
                                "sheet": sheet_name})
        if not destino:
            # DESTINO se reporta como aviso pero NO es dato obligatorio
            # (solo MANZANA y LOTE lo son).
            row_issues.append("DESTINO vacío (columna F)")
        return row_issues

    def _procesar_cabecera(self, row, excel_row, sheet_name, attrs, errors,
                           empty_cells):
        """Extrae Manzana/Lote/Destino de una fila de cabecera y registra
        las incidencias detectadas."""
        manzana_raw = row[1] if len(row) > 1 else None
        lote_raw    = row[3] if len(row) > 3 else None
        destino_raw = row[5] if len(row) > 5 else None

        manzana = "" if manzana_raw is None else str(manzana_raw).strip()
        destino = "" if destino_raw is None else str(destino_raw).strip()
        # LOTE es de tipo TEXTO: se admiten valores alfanuméricos como
        # «1A», «1AB», «12B», además de números. Distinción IMPORTANTE:
        #   • Celda vacía  → lote_val = None  (atributo vacío en el SHP)
        #   • Valor «0»    → lote_val = "0"   (atributo con valor 0)
        lote_val: Optional[str] = _normalize_lote(lote_raw)

        row_issues = self._incidencias_cabecera(
            manzana, lote_val, destino, excel_row, sheet_name, empty_cells)
        for iss in row_issues:
            errors.append({
                "excel_row": excel_row,
                "sheet":     sheet_name,
                "issue":     iss,
            })
        # Aun con datos faltantes se guarda el registro para no desalinear
        # el conteo cabeceras↔lotes. Se preserva el valor REAL: una celda
        # vacía queda como None (atributo vacío en el Shapefile), NO se
        # reemplaza por 0. Solo cuando el Excel contiene explícitamente «0»
        # el atributo será 0.
        attrs.append({
            "lote":      lote_val,
            "manzana":   manzana,
            "destino":   destino,
            "excel_row": excel_row,
            "sheet":     sheet_name,
            "incompleto": bool(row_issues),
        })

    @staticmethod
    def _detectar_duplicados(attrs, errors):
        """Detecta duplicados (misma MZ + LOTE) entre filas completas."""
        seen: Dict[Tuple[str, str], int] = {}
        for a in attrs:
            if a.get("incompleto"):
                continue
            key = (a["manzana"].upper(), str(a["lote"]).upper())
            if key in seen:
                errors.append({
                    "excel_row": a["excel_row"],
                    "sheet":     a["sheet"],
                    "issue":     (f"Duplicado: MZ {a['manzana']}, "
                                  f"LOTE {a['lote']} también aparece en la "
                                  f"fila {seen[key]}"),
                })
            else:
                seen[key] = a["excel_row"]

    def _read_lote_headers(self, wb, log) -> Tuple[List[Dict], List[Dict],
                                                   List[Dict]]:
        """
        Recorre todas las hojas no reservadas buscando cabeceras de lote
        con el patrón documentado.

        Devuelve:
            • attrs  → lista de dicts {lote, manzana, destino, excel_row,
                       sheet} en el ORDEN en que aparecen en el Excel.
            • errors → lista de dicts {excel_row, sheet, issue} con cada
                       problema detectado al parsear.
            • cells  → lista de dicts {row, col, sheet} con las celdas de
                       MANZANA (col B) y LOTE (col D) vacías que deben
                       resaltarse en AMARILLO.
        """
        attrs: List[Dict] = []
        errors: List[Dict] = []
        empty_cells: List[Dict] = []

        for sheet_name in wb.sheetnames:
            if sheet_name in _RESERVED_SHEETS:
                continue
            ws = wb[sheet_name]
            # Solo las 6 primeras columnas (A..F), donde vive la cabecera.
            for excel_row, row in enumerate(
                ws.iter_rows(min_row=1, max_col=6, values_only=True),
                start=1,
            ):
                if not self._fila_es_cabecera(row):
                    continue
                self._procesar_cabecera(row, excel_row, sheet_name, attrs,
                                        errors, empty_cells)

        self._detectar_duplicados(attrs, errors)

        log.emit(f"Cabeceras de lote detectadas: {len(attrs)} "
                 f"(incidencias: {len(errors)})", "info")
        return attrs, errors, empty_cells

    #  ESCRITURA DEL SHAPEFILE  (con esquema según `tipo`)
    def _preparar_anillo(self, pts, k, tipo, log):
        """Cierra el anillo, fuerza orientación CCW y calcula sus métricas.

        Devuelve (pts_cerrados, poly, n_vertices, letter)."""
        pts = list(pts)
        if (abs(pts[0][0] - pts[-1][0]) > 0.001 or
                abs(pts[0][1] - pts[-1][1]) > 0.001):
            pts.append(pts[0])
        n = len(pts) - 1
        letter = _poly_letter(k)
        poly = Polygon(pts)
        try:
            poly = orient(poly, sign=1.0)   # CCW exterior (Oracle)
        except Exception as e:
            log.emit(f"⚠️ No se pudo forzar CCW ({tipo} {k}): {e}", "warn")
        if not poly.is_valid:
            log.emit(f"⚠️ {tipo} {k} [{letter}] geometría inválida", "warn")
            self._warnings.append(f"{tipo} {k} [{letter}]: geometría inválida")
        return pts, poly, n, letter

    def _fila_lote(self, k, poly, n, lote_attrs):
        """Construye la fila de atributos de un LOTE."""
        # POLI_ID: String de longitud 4 con relleno de ceros ("0000",
        # "0001", …), uniforme entre módulos y compatible con Oracle.
        attr = (lote_attrs or [])[k - 1]
        manzana = attr["manzana"]
        lote_n  = attr["lote"]
        destino = attr["destino"]
        ad = self.area_decimals
        # LOTE es TEXTO — admite «1A», «1AB», «12B», etc. Distinción
        # «vacío» vs «0»: lote_n None → atributo vacío (null en el SHP);
        # lote_n == "0" → atributo con valor «0». NUNCA se convierte una
        # celda vacía en 0.
        lote_attr_val = None if lote_n is None else str(lote_n)
        # Texto legible para OBSERV: cadena vacía cuando el lote/mz están
        # vacíos, evitando mostrar «LOTE None».
        lote_txt = "" if lote_n is None else str(lote_n)
        obs_mz   = f"MZ {manzana}" if manzana else "MZ"
        obs_lote = f"LOTE {lote_txt}" if lote_txt != "" else "LOTE"
        row = {
            "POLI_ID":  f"{(k - 1):04d}",
            "LOTE":     lote_attr_val,
            "MANZANA":  manzana,
        }
        # El DESTINO no se escribe en una columna propia de la tabla de
        # atributos; se anexa al final de OBSERV → «MZ A, LOTE 1, VIVIENDA».
        # Si el usuario eligió «Omitir campo Condición» o el destino está
        # vacío, OBSERV queda solo como «MZ A, LOTE 1».
        obs = f"{obs_mz}, {obs_lote}"
        if (not self._omit_condicion) and destino and str(destino).strip():
            obs = f"{obs}, {str(destino).strip().upper()}"
        row["OBSERV"] = obs
        row["AREA_M2"] = round_bd(float(poly.area), ad)
        # «PERIM_M» es un nombre válido dentro del límite de 10 caracteres
        # del formato ESRI Shapefile, consistente con los demás módulos.
        row["PERIM_M"] = round_bd(float(poly.length), ad)
        row["N_VERT"] = n
        row["geometry"] = poly
        return row

    def _fila_matriz(self, k, poly, n, letter, tipo):
        """Construye la fila de atributos de la MATRIZ."""
        ad = self.area_decimals
        return {
            "TIPO":     tipo,
            "POLI_ID":  f"{k:04d}",
            "PREFIJO":  letter,
            "AREA_M2":  round_bd(float(poly.area), ad),
            "AREA_HA":  round_bd(float(poly.area / 10000.0), ad),
            "PERIM_M":  round_bd(float(poly.length), ad),
            "N_VERT":   n,
            "geometry": poly,
        }

    def _filas_lados(self, pts, k, n, letter, tipo):
        """Construye las filas de los LADOS (segmentos) de un polígono."""
        dec = self.decimales
        rows = []
        for i in range(n):
            line = LineString([pts[i], pts[i + 1]])
            label = f"{letter}{i + 1}"
            rows.append({
                "TIPO": tipo, "POLI_ID": f"{k:04d}", "LADO_ID": i + 1,
                "ETIQUETA": label,
                "LONG_M": round_bd(line.length, dec),
                "geometry": line,
            })
        return rows

    def _resumen_poligono(self, k, letter, tipo, poly, n, lote_attrs):
        """Fila de resumen (para el informe HTML) de un polígono."""
        area = poly.area
        fila = {
            "id": k, "letter": letter, "tipo": tipo,
            "area": area, "area_ha": area / 10000.0,
            "perim": poly.length, "n_verts": n, "valid": poly.is_valid,
        }
        # El resumen de LOTES incluye su Manzana y Lote, para que el
        # informe HTML pueda agruparlos por Manzana ▸ Lote igual que la
        # Vista Previa y el Resumen.
        if tipo == "LOTE":
            _attr = (lote_attrs or [])[k - 1] if (lote_attrs and
                                                  k - 1 < len(lote_attrs)) else {}
            fila["manzana"] = str(_attr.get("manzana", "")).strip()
            fila["lote"] = _attr.get("lote")
        return fila

    def _write_shapefile(self, rings, base_name, log, tipo,
                         lote_attrs: Optional[List[Dict]] = None):
        """
        rings      : lista de anillos (lista de puntos)
        base_name  : nombre del .shp (sin extensión)
        tipo       : "MATRIZ" o "LOTE"
        lote_attrs : sólo para tipo="LOTE" — lista paralela a `rings`
                     con dicts {lote, manzana, destino, ...}
        """
        if not rings:
            return "", []
        path = os.path.join(self.out_dir, f"{base_name}.shp")
        rows = []
        rows_lados = []
        summary_rows = []

        for k, pts in enumerate(rings, 1):
            pts, poly, n, letter = self._preparar_anillo(pts, k, tipo, log)
            summary_rows.append(
                self._resumen_poligono(k, letter, tipo, poly, n, lote_attrs))
            if tipo == "LOTE":
                rows.append(self._fila_lote(k, poly, n, lote_attrs))
            else:
                rows.append(self._fila_matriz(k, poly, n, letter, tipo))
            if self.gen_lados:
                rows_lados.extend(self._filas_lados(pts, k, n, letter, tipo))

        gdf = gpd.GeoDataFrame(rows, crs=self.crs_epsg)
        gdf = _shp_safe_columns(gdf)
        # Escritura con ESQUEMA EXPLÍCITO: POLI_ID str:4, LOTE/MANZANA
        # str:5, AREA_M2/PERIM_M Double de alta precisión y N_VERT Short
        # Integer — ver workers/shp_schema.py.
        write_shapefile(gdf, path, log=log, geometry_type="Polygon")
        log.emit(f"Shapefile {tipo}: {os.path.basename(path)}", "file")
        if self.gen_lados and rows_lados:
            lpath = os.path.join(self.out_dir, f"{base_name}_lados.shp")
            gdf_l = _shp_safe_columns(
                gpd.GeoDataFrame(rows_lados, crs=self.crs_epsg))
            write_shapefile(gdf_l, lpath, log=log, geometry_type="LineString")
            log.emit(f"Shapefile lados {tipo}: {os.path.basename(lpath)}",
                     "file")
        return path, summary_rows

    #  RESALTADO DE CELDAS OBLIGATORIAS VACÍAS (MANZANA / LOTE)
    def _highlight_empty_cells(self, cells: List[Dict], log) -> None:
        """
        Pinta en AMARILLO únicamente las celdas de MANZANA (col B) y LOTE
        (col D) que están vacías, en la hoja original donde se detectaron.
        Guarda el Excel preservando el resto del contenido.
        """
        if not cells:
            return
        try:
            from openpyxl.styles import PatternFill
            fill_yellow = PatternFill(start_color="FFFF00",
                                      end_color="FFFF00", fill_type="solid")
            wb = openpyxl.load_workbook(self.excel_path)
            for c in cells:
                sheet = c.get("sheet")
                if sheet not in wb.sheetnames:
                    continue
                ws = wb[sheet]
                col = str(c.get("col", "")).upper()
                row = int(c.get("row", 0))
                if col and row:
                    ws[f"{col}{row}"].fill = fill_yellow
            try:
                wb.save(self.excel_path)
            except PermissionError:
                base, ext = os.path.splitext(self.excel_path)
                alt = f"{base}_incompletos{ext}"
                wb.save(alt)
                log.emit("No se pudo guardar sobre el original; se creó "
                         f"«{os.path.basename(alt)}» con las celdas "
                         "resaltadas.", "warn")
            finally:
                wb.close()
            log.emit(f"{len(cells)} celda(s) de MANZANA/LOTE vacías "
                     "resaltadas en amarillo.", "warn")
        except Exception as e:
            log.emit(f"⚠ No se pudieron resaltar las celdas vacías: {e}",
                     "warn")

    def _excel_esta_bloqueado(self) -> bool:
        """Detecta si el Excel está abierto/bloqueado por otra aplicación
        (típicamente el propio Excel), lo que impediría guardar. Se prueba
        a abrir el archivo en modo append binario, que Windows rechaza con
        PermissionError si está en uso exclusivo."""
        try:
            with open(self.excel_path, "a+b"):
                return False
        except PermissionError:
            return True
        except Exception:
            # Ante cualquier otro problema no se trata como bloqueo aquí;
            # el guardado real informará el error concreto.
            return False

    @staticmethod
    def _actualizar_celda(ws, col, row, nuevo, permitir_sobrescribir) -> bool:
        """Escribe `nuevo` en la celda si está vacía o si se permite
        sobrescribir y el valor cambió. Devuelve True si escribió."""
        cell = ws[f"{col}{row}"]
        existing = "" if cell.value is None else str(cell.value).strip()
        if (not existing or permitir_sobrescribir) and \
                str(existing) != str(nuevo):
            cell.value = nuevo
            return True
        return False

    def _sync_attr_en_hoja(self, wb, a) -> int:
        """Sincroniza un attr (Manzana/Lote/Destino) con su fila del Excel.
        Devuelve cuántas celdas se escribieron."""
        sheet = a.get("sheet")
        row = a.get("excel_row")
        if not sheet or sheet not in wb.sheetnames or not row:
            return 0
        try:
            row = int(row)
        except (TypeError, ValueError):
            return 0
        ws = wb[sheet]
        escritos = 0
        editado_mzlote = bool(a.get("_mz_lote_editado"))
        # Destino (col F): se completa si la celda está vacía y se
        # SOBRESCRIBE cuando el usuario modificó el Destino deliberadamente
        # en el editor de atributos (marca `_destino_editado`).
        editado_destino = bool(a.get("_destino_editado"))
        destino = str(a.get("destino", "")).strip()
        if destino and self._actualizar_celda(ws, _DEST_COL, row, destino,
                                              editado_destino):
            escritos += 1
        # Manzana (col B)
        manzana = str(a.get("manzana", "") or "").strip()
        if manzana and self._actualizar_celda(ws, _MZ_COL, row, manzana,
                                              editado_mzlote):
            escritos += 1
        # Lote (col D)
        lote = a.get("lote", None)
        if lote is not None and self._actualizar_celda(ws, _LOTE_COL, row,
                                                       lote, editado_mzlote):
            escritos += 1
        return escritos

    def _write_destinos_to_excel(self, attrs: List[Dict], log) -> None:
        """
        Sincroniza el Excel ORIGINAL con los atributos de la aplicación:
          • «Destino»  → columna F
          • «Manzana»  → columna B
          • «Lote»     → columna D

        Reglas:
          1. Las celdas VACÍAS siempre se completan con el valor vigente.
          2. Las celdas con valor previo SOLO se sobrescriben cuando el
             usuario editó ese registro de forma deliberada en el editor
             (marcas `_mz_lote_editado` para B/D y `_destino_editado` para
             F).

        Cada attr aporta su ubicación exacta (`excel_row` + `sheet`).

        Si el archivo está abierto en Excel (bloqueado), NO se crea un
        archivo alterno silencioso: se marca ``self._excel_locked = True``
        y se avisa para que el usuario lo cierre y reintente.
        """
        if not attrs:
            return

        # Comprobación temprana de bloqueo (Excel abierto).
        self._excel_locked = False
        if self._excel_esta_bloqueado():
            self._excel_locked = True
            log.emit("⚠ El archivo de Excel está ABIERTO. Ciérrelo para "
                     "poder guardar la Manzana, el Lote y el Destino.",
                     "warn")
            try:
                self.excel_locked_sig.emit(self.excel_path)
            except Exception:
                pass
            return

        try:
            wb = openpyxl.load_workbook(self.excel_path)
            escritos = 0
            for a in attrs:
                escritos += self._sync_attr_en_hoja(wb, a)

            if escritos == 0:
                log.emit("Excel: no había celdas vacías por completar "
                         "(Manzana/Lote/Destino ya presentes).", "info")
                wb.close()
                return

            self._guardar_excel_sincronizado(wb, escritos, log)
        except Exception as e:
            log.emit(f"⚠ No se pudo escribir en el Excel: {e}", "warn")

    def _guardar_excel_sincronizado(self, wb, escritos, log):
        """Guarda el Excel sincronizado avisando si quedó bloqueado."""
        try:
            wb.save(self.excel_path)
            log.emit(f"Excel actualizado: {escritos} celda(s) completadas "
                     "(Manzana/Lote/Destino) en el archivo original.", "ok")
        except PermissionError:
            # El archivo se abrió entre la comprobación y el guardado. No
            # se crea archivo alterno: se avisa para cerrar.
            self._excel_locked = True
            log.emit("⚠ No se pudo guardar: el Excel está abierto. "
                     "Ciérrelo y vuelva a intentarlo para conservar los "
                     "cambios.", "warn")
            try:
                self.excel_locked_sig.emit(self.excel_path)
            except Exception:
                pass
        finally:
            wb.close()

    #  FLUJO PRINCIPAL
    def _confirmar_datos_obligatorios(self, attr_errors, empty_cells,
                                      log) -> bool:
        """Gestiona los datos obligatorios (MANZANA/LOTE) incompletos:
        resalta celdas, informa las filas y pregunta si continuar.
        Devuelve False si el usuario cancela."""
        obligatorios = [e for e in attr_errors
                        if ("MANZANA" in e["issue"].upper()
                            or "LOTE" in e["issue"].upper())]
        if empty_cells:
            self._highlight_empty_cells(empty_cells, log)

        if not obligatorios:
            return True
        filas = sorted({int(e["excel_row"]) for e in obligatorios
                        if e.get("excel_row")})
        log.emit("⚠ Datos incompletos (MANZANA/LOTE) en filas: "
                 f"{', '.join(map(str, filas))}", "warn")
        cont = self._ask_continue_incomplete(obligatorios, empty_cells)
        if not cont:
            log.emit("Proceso cancelado por el usuario "
                     "(datos incompletos).", "err")
            return False
        log.emit("El usuario eligió continuar pese a los datos "
                 "incompletos.", "warn")
        return True

    def _decidir_matriz(self, n_polys, n_headers, log):
        """Decide si el Excel contiene MATRIZ según el modo elegido por el
        usuario o, en modo «auto», por la convención de cabeceras."""
        if self.modo_excel == "solo_lotes":
            self._has_matriz = False
            log.emit("Modo seleccionado: SOLO LOTES "
                     "(todos los polígonos son lotes).", "info")
        elif self.modo_excel == "matriz_lotes":
            self._has_matriz = True
            log.emit("Modo seleccionado: MATRIZ + LOTES "
                     "(el primer polígono es la matriz).", "info")
        else:
            # Convención del modo "auto": el primer polígono es la matriz y
            # NO lleva cabecera MZ/LOTE/DESTINO; los lotes sí.
            #   • Si nº de cabeceras == nº de polígonos (>0) → no hay matriz.
            #   • En cualquier otro caso se asume que hay matriz.
            self._has_matriz = not (n_polys >= 1 and n_headers == n_polys
                                    and n_headers > 0)

        if not self._has_matriz and self.modo_excel != "solo_lotes":
            msg = ("No se detectó la tabla de coordenadas de la MATRIZ en "
                   "el Excel: todos los polígonos tienen cabecera de LOTE "
                   "(MZ/LOTE/DESTINO).\n\n"
                   "La generación continuará SOLO con los lotes. El campo "
                   "'Matriz (.shp)' se deshabilita porque no hay matriz que "
                   "escribir.\n\n"
                   "Si esto NO es lo correcto, agregue al inicio de la hoja "
                   "'Coord' el polígono de la matriz (sin cabecera de lote) "
                   "y vuelva a verificar.")
            log.emit("⚠ Matriz NO detectada: se generarán sólo los lotes.",
                     "warn")
            self.matriz_missing.emit(msg)
        elif not self._has_matriz:
            log.emit("Validación de superposición SOLO entre lotes "
                     "(no hay matriz).", "info")
        else:
            log.emit("La MATRIZ (primer polígono) se EXCLUYE del análisis "
                     "de superposición.", "info")

    def _validar_geometrias(self, polygons_data, excel_rows_start, log):
        """Ejecuta la validación geométrica (duplicados, orientación,
        auto-intersecciones y superposiciones lote↔lote). Devuelve las
        geometrías (corregidas si procede)."""
        # En lotización SIEMPRE se excluye la matriz de la detección de
        # superposición: sólo se verifican superposiciones LOTE↔LOTE.
        overlap_exclude = {0} if self._has_matriz else None
        try:
            from core import gis_validation as gv
            log.emit("Ejecutando validación de geometrías…", "info")
            log.emit(f"Precisión Oracle: {self.oracle_decimals} decimales "
                     "(SDO_TOLERANCE ≈ "
                     f"{gv.oracle_sdo_tolerance(self.oracle_decimals):g})",
                     "info")
            finals, val_results = gv.validate_polygons(
                polygons_data,
                apply_corrections=self.apply_corrections,
                excel_rows_start=excel_rows_start,
                skip_overlap_with_first=self._has_matriz,
                overlap_exclude_indices=overlap_exclude,
                coord_decimals=self.oracle_decimals,
            )
            self._validation_results = val_results
            for vr in val_results:
                self.validation_result.emit(vr)
                if not vr.get("valid_final", True):
                    self.row_error.emit(int(vr.get("excel_row", 0)),
                                        f"Polígono {vr['polygon_index']} "
                                        "inválido.")
                for level, msg in vr.get("messages", []):
                    log.emit(f"  {msg}",
                             level if level in ("err", "warn", "ok", "info")
                             else "info")
            self.validation_summary.emit(val_results)
            if self.apply_corrections and finals:
                polygons_data = [list(r) for r in finals]
                log.emit("Correcciones aplicadas a las geometrías.", "ok")
        except Exception as e:
            log.emit(f"⚠ Validación omitida (error: {e})", "warn")
        return polygons_data

    @staticmethod
    def _filtrar_errores_estructurales(attr_errors, lote_attrs, n_lotes):
        """Deja solo los errores ESTRUCTURALES (conteo de cabeceras vs
        lotes, duplicados). Las incidencias de MANZANA/LOTE ya fueron
        resueltas vía el cuadro de confirmación y el «DESTINO vacío» lo
        gestiona el flujo del editor de condiciones."""
        errores = [e for e in attr_errors
                   if not ("MANZANA" in e["issue"].upper()
                           or "DESTINO" in e["issue"].upper()
                           or ("LOTE" in e["issue"].upper()
                               and "DUPLICADO" not in e["issue"].upper()))]

        if n_lotes == 0 and lote_attrs:
            errores.append({
                "excel_row": lote_attrs[0]["excel_row"],
                "sheet":     lote_attrs[0]["sheet"],
                "issue":     "Se encontraron cabeceras de lote pero el Excel "
                             "no contiene polígonos de lote.",
            })
        elif n_lotes > 0 and len(lote_attrs) != n_lotes:
            errores.append({
                "excel_row": 0,
                "sheet":     "—",
                "issue":     (f"Se detectaron {n_lotes} polígonos de lote, "
                              f"pero {len(lote_attrs)} cabecera(s) válidas "
                              "con MZ/LOTE/DESTINO. Verifique que cada lote "
                              "tenga su cabecera correspondiente."),
            })
        return errores

    def _reportar_errores_estructurales(self, attr_errors, log):
        """Publica los errores estructurales y notifica al panel."""
        log.emit(f"❌ {len(attr_errors)} incidencia(s) en cabeceras de lote.",
                 "err")
        for e in attr_errors:
            log.emit(f"  • Hoja '{e['sheet']}' fila {e['excel_row']}: "
                     f"{e['issue']}", "err")
            if e["excel_row"]:
                self.row_error.emit(int(e["excel_row"]), e["issue"])
        self.attribute_errors.emit(attr_errors)

    @staticmethod
    def _adjuntar_areas(lotes_rings, lote_attrs, area_decimals):
        """Adjunta el área calculada a cada attr (para el editor visual)."""
        for i, ring in enumerate(lotes_rings):
            try:
                pts = list(ring)
                if pts and pts[0] != pts[-1]:
                    pts = pts + [pts[0]]
                lote_attrs[i]["area"] = round(
                    float(Polygon(pts).area), area_decimals)
            except Exception:
                lote_attrs[i]["area"] = ""

    def _aplicar_attrs_editados(self, lote_attrs):
        """Aplica TODOS los cambios del editor (Destino y también
        Manzana/Lote corregidos), conservando el orden y los metadatos."""
        edited = self._condicion_attrs
        if not edited or len(edited) != len(lote_attrs):
            return
        for i, e in enumerate(edited):
            lote_attrs[i]["destino"] = str(e.get("destino", "")).strip()
            lote_attrs[i]["manzana"] = str(e.get("manzana", "") or "").strip()
            lote_attrs[i]["lote"] = e.get("lote", None)
            if e.get("_mz_lote_editado"):
                lote_attrs[i]["_mz_lote_editado"] = True
            if e.get("_destino_editado"):
                lote_attrs[i]["_destino_editado"] = True
        self._lote_attrs = lote_attrs

    def _resolver_condicion_completada(self, lote_attrs, log) -> bool:
        """Gestiona el resultado del editor cuando el usuario COMPLETÓ los
        atributos. Devuelve False si debe cancelarse la exportación."""
        if self._condicion_attrs:
            self._aplicar_attrs_editados(lote_attrs)
        aun_faltan = [a for a in lote_attrs
                      if not str(a.get("destino", "")).strip()]
        if aun_faltan and not self.revisar_atributos:
            log.emit("Aún existen lotes sin «Condición»; se cancela "
                     "la exportación.", "err")
            return False
        if aun_faltan:
            log.emit(f"⚠ {len(aun_faltan)} lote(s) quedaron sin "
                     "«Condición»; el atributo se exporta vacío "
                     "para esos registros.", "warn")
        else:
            log.emit("Atributos confirmados por el usuario.", "ok")
        # Si la casilla «Aplicar también al Excel» quedó marcada, se
        # sincroniza el Excel original: celdas VACÍAS se completan y las
        # editadas deliberadamente se sobrescriben con el nuevo valor.
        if self._apply_condicion_to_excel:
            self._write_destinos_to_excel(lote_attrs, log)
        return True

    def _flujo_condicion(self, lotes_rings, lote_attrs, n_lotes, log) -> bool:
        """Valida el campo «Condición» (DESTINO) antes de escribir. Si falta
        en uno o más lotes (o el usuario pidió revisar atributos), muestra
        el editor con las opciones Omitir / Completar / Cancelar.
        Devuelve False si el usuario cancela la generación."""
        if not (lotes_rings and lote_attrs and len(lote_attrs) == n_lotes):
            return True

        self._adjuntar_areas(lotes_rings, lote_attrs, self.area_decimals)

        faltantes = [a for a in lote_attrs
                     if not str(a.get("destino", "")).strip()]
        # El editor de atributos no depende de que existan celdas de
        # Destino vacías: si el usuario activó «Revisar/editar atributos»,
        # el editor se abre SIEMPRE y permite modificar Manzana, Lote y
        # Destino de cualquier registro.
        if not (faltantes or self.revisar_atributos):
            return True

        if faltantes:
            log.emit(f"⚠ {len(faltantes)} lote(s) sin el campo "
                     "«Condición».", "warn")
        else:
            log.emit("Revisión de atributos solicitada por el usuario "
                     "(Manzana · Lote · Destino).", "info")
        role = self._ask_condicion(lote_attrs, len(faltantes))
        if role == "cancel":
            log.emit("Proceso cancelado por el usuario "
                     "(editor de atributos).", "err")
            return False
        if role == "omitir":
            self._omit_condicion = True
            log.emit("El usuario eligió OMITIR el campo «Condición»: "
                     "el shapefile no incluirá dicho campo.", "warn")
            return True
        # "completar" / "ok"
        return self._resolver_condicion_completada(lote_attrs, log)

    def _emitir_resumen(self, lotes_rings, lotes_path, log):
        """Publica el bloque de resumen final en el log."""
        log.emit("RESUMEN DE LOTIZACIÓN", "summary_signal")
        if self._has_matriz:
            log.emit("  Matriz                        "
                     f"{self.matriz_name}.shp", "ok")
        else:
            log.emit("  Matriz                        (no incluida)", "warn")
        if lotes_path:
            log.emit(f"  Lotes ({len(lotes_rings)})                  "
                     f"{self.lotiz_name}.shp", "ok")
        log.emit(f"  CRS aplicado                  {self.crs_epsg}", "info")
        log.emit(f"  Decimales de área             {self.area_decimals}",
                 "info")
        log.emit(f"  Carpeta de salida             {self.out_dir}", "folder")

    def _emitir_reporte(self, polygons_data):
        """Emite los datos del informe HTML y la previsualización."""
        # Previsualización: matriz + lotes juntos (anillos cerrados).
        pts_list = [list(r) if (r and r[0] == r[-1]) else list(r) + [r[0]]
                    for r in polygons_data]
        self.polygons_ready.emit(pts_list)

        total_area  = sum(r["area"]  for r in self._poly_rows)
        total_perim = sum(r["perim"] for r in self._poly_rows)
        self.report_data.emit({
            "excel_path":  self.excel_path,
            "out_dir":     self.out_dir,
            "base_name":   self.lotiz_name,
            "matriz_name": self.matriz_name,
            "has_matriz":  self._has_matriz,
            "crs":         self.crs_name,
            "decimales":   self.decimales,
            "area_decimals": self.area_decimals,
            "oracle_decimals": self.oracle_decimals,
            "gen_lados":   self.gen_lados,
            "poly_count":  len(polygons_data),
            "errors":      list(self._errors),
            "warnings":    list(self._warnings),
            "polygons":    list(self._poly_rows),
            "lote_attrs":  list(self._lote_attrs),
            "timestamp":   ts_full(),
            "total_area":  total_area,
            "total_perim": total_perim,
        })

    def _do(self):
        log = self.log_signal
        log.emit("Abriendo hoja 'Coord'…", "info")
        wb = openpyxl.load_workbook(self.excel_path, data_only=True)
        if "Coord" not in wb.sheetnames:
            log.emit("No existe hoja 'Coord'. Ejecute 'Verificar Excel' "
                     "primero.", "err")
            self.finished_sig.emit(False, "")
            return
        ws = wb["Coord"]

        polygons_data, excel_rows_start = self._read_polygons(ws, log)
        if not polygons_data:
            log.emit("Sin polígonos válidos en hoja 'Coord'.", "warn")
            self.finished_sig.emit(False, "")
            return

        log.emit(f"{len(polygons_data)} polígono(s) leídos.", "ok")
        log.emit(f"CRS: {self.crs_epsg}", "info")
        self.progress.emit(10)

        # Leer cabeceras MZ / LOTE / DESTINO (antes de validar geometría
        # para poder decidir si hay matriz o no).
        lote_attrs, attr_errors, empty_cells = self._read_lote_headers(wb, log)
        self._lote_attrs = lote_attrs

        n_polys = len(polygons_data)
        n_headers = len(lote_attrs)

        # Datos obligatorios incompletos (MANZANA / LOTE): se indican las
        # filas exactas, se resaltan en AMARILLO las celdas vacías y se
        # pregunta «¿Desea continuar de todas formas?». Si responde NO se
        # cancela sin generar ningún gráfico ni shapefile.
        if not self._confirmar_datos_obligatorios(attr_errors, empty_cells,
                                                  log):
            self.finished_sig.emit(False, "")
            return

        self._decidir_matriz(n_polys, n_headers, log)

        polygons_data = self._validar_geometrias(polygons_data,
                                                 excel_rows_start, log)

        # Separar MATRIZ vs LOTES
        if self._has_matriz:
            matriz_ring = [polygons_data[0]]
            lotes_rings = polygons_data[1:]
        else:
            matriz_ring = []
            lotes_rings = polygons_data[:]
        n_lotes = len(lotes_rings)
        if self._has_matriz:
            log.emit(f"Matriz: 1 polígono → «{self.matriz_name}.shp»", "info")
        else:
            log.emit("Matriz: (ninguna) — el Excel no contiene matriz.",
                     "info")
        log.emit(f"Lotes : {n_lotes} polígono(s) → «{self.lotiz_name}.shp»",
                 "info")
        self.progress.emit(30)

        attr_errors = self._filtrar_errores_estructurales(
            attr_errors, lote_attrs, n_lotes)
        if attr_errors:
            self._reportar_errores_estructurales(attr_errors, log)
            self.finished_sig.emit(False, "")
            return

        self.progress.emit(45)

        if not self._flujo_condicion(lotes_rings, lote_attrs, n_lotes, log):
            self.finished_sig.emit(False, "")
            return

        #  Escritura de shapefiles
        matriz_path = ""
        matriz_summary = []
        if self._has_matriz and matriz_ring:
            matriz_path, matriz_summary = self._write_shapefile(
                matriz_ring, self.matriz_name, log, "MATRIZ")
        else:
            log.emit("No se escribe shapefile de matriz (no hay matriz).",
                     "warn")
        self.progress.emit(70)

        lotes_path = ""
        lotes_summary = []
        if lotes_rings:
            lotes_path, lotes_summary = self._write_shapefile(
                lotes_rings, self.lotiz_name, log, "LOTE",
                lote_attrs=lote_attrs)
        else:
            log.emit("No hay lotes (el Excel solo contenía la matriz).",
                     "warn")
        self.progress.emit(90)

        self._poly_rows = matriz_summary + lotes_summary

        self._emitir_resumen(lotes_rings, lotes_path, log)
        self.progress.emit(100)

        self._emitir_reporte(polygons_data)

        # Apunta al shapefile de lotes si existe; si no, a la matriz.
        self.finished_sig.emit(True, lotes_path or matriz_path)
