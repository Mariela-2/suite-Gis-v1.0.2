# -*- coding: utf-8 -*-
import os
import traceback
import openpyxl
import geopandas as gpd
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import orient  # garantía canónica de orientación (CCW exterior)
from PySide6.QtCore import QThread, Signal
from config.colors import CRS_MAP
from core.utils import round_bd, slugify, _poly_letter, ts, ts_full
from workers.lotizacion import _shp_safe_columns
from workers.shp_schema import write_shapefile


class WorkerShapefiles(QThread):
    log_signal   = Signal(str, str)
    progress     = Signal(int)
    finished_sig = Signal(bool, str)
    polygons_ready = Signal(list)   # emite lista de (x,y) pts para previsualización
    report_data    = Signal(dict)   # emite datos para el informe HTML

    # Señales NUEVAS para integración con GisToolsPanel
    validation_result = Signal(dict)    # resultados de validación por polígono
    validation_summary = Signal(list)   # lista completa de dicts de validación
    row_error          = Signal(int, str)  # (fila_excel, mensaje_error)

    def __init__(self, excel_path, out_dir, base_name, crs_name,
                 decimales, gen_lados, apply_corrections: bool = True):
        super().__init__()
        self.excel_path = excel_path
        self.out_dir    = out_dir
        self.base_name  = base_name
        self.crs_epsg   = CRS_MAP.get(crs_name, "EPSG:32718")
        self.crs_name   = crs_name
        self.decimales  = decimales
        self.gen_lados  = gen_lados
        self.apply_corrections = apply_corrections
        self._errors    = []
        self._warnings  = []
        self._poly_rows = []
        self._validation_results = []

    def run(self):
        try:
            self._do()
        except Exception:
            self.log_signal.emit(f"ERROR:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, "")

    @staticmethod
    def _cerrar_anillo(cur, cur_start_row, row_idx, polygons_data,
                       excel_rows_start, log, sufijo):
        """Cierra el anillo en curso si tiene al menos 3 vértices."""
        if len(cur) >= 3:
            polygons_data.append(cur[:])
            excel_rows_start.append(cur_start_row or row_idx)
            log.emit(f"Polígono #{len(polygons_data)} {sufijo}", "ok")

    def _read_polygons(self, ws, log):
        """Lee los bloques PL/…/C de la hoja Coord como listas de puntos.

        Devuelve (polygons_data, excel_rows_start), donde el segundo valor
        es la fila Excel (1-based) del primer vértice de cada polígono."""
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
            if s == "PL":
                self._cerrar_anillo(cur, cur_start_row, row_idx,
                                    polygons_data, excel_rows_start, log,
                                    "detectado (marcador PL)")
                cur = []
                cur_start_row = None
                continue
            if s == "C":
                self._cerrar_anillo(cur, cur_start_row, row_idx,
                                    polygons_data, excel_rows_start, log,
                                    "cerrado (marcador C)")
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

    def _validar_geometrias(self, polygons_data, excel_rows_start, log):
        """Ejecuta la validación/corrección de geometrías y publica los
        resultados por las señales. Devuelve las geometrías (corregidas
        si `apply_corrections` está activo)."""
        try:
            from core import gis_validation as gv
            log.emit("Ejecutando validación de geometrías…", "info")
            finals, val_results = gv.validate_polygons(
                polygons_data,
                apply_corrections=self.apply_corrections,
                excel_rows_start=excel_rows_start,
            )
            self._validation_results = val_results
            for vr in val_results:
                self.validation_result.emit(vr)
                if not vr.get("valid_final", True):
                    self.row_error.emit(
                        int(vr.get("excel_row", 0)),
                        f"Polígono {vr['polygon_index']} inválido tras validación.")
                for level, msg in vr.get("messages", []):
                    tag = {"err": "err", "warn": "warn",
                           "ok": "ok", "info": "info"}.get(level, "info")
                    log.emit(f"  {msg}", tag)
            self.validation_summary.emit(val_results)
            if self.apply_corrections and finals:
                # Usar las geometrías corregidas para la exportación.
                polygons_data = [list(r) for r in finals]
                log.emit("Correcciones aplicadas a las geometrías.", "ok")
        except Exception as e:
            log.emit(f"⚠ Validación omitida (error: {e})", "warn")
        return polygons_data

    def _procesar_poligono(self, idx, pts, total, dec, dec_ha, rows_poly,
                           rows_lados, log):
        """Convierte un anillo de puntos en filas de atributos (polígono y
        lados), acumula el resumen y publica el detalle por el log."""
        if (abs(pts[0][0]-pts[-1][0]) > 0.001 or
                abs(pts[0][1]-pts[-1][1]) > 0.001):
            pts.append(pts[0])
        n = len(pts) - 1
        letter = _poly_letter(idx)
        poly = Polygon(pts)
        # Garantía DURA de orientación para Oracle Spatial:
        # shapely.ops.orient(poly, sign=1.0) deja el anillo EXTERIOR en
        # sentido antihorario (CCW) y los huecos en horario (CW), que es
        # exactamente lo que Oracle Spatial espera.
        try:
            poly = orient(poly, sign=1.0)
        except Exception as _e:
            log.emit(f"⚠️ No se pudo forzar orientación CCW en polígono {idx}: {_e}", "warn")
        if not poly.is_valid:
            log.emit(f"⚠️ POLÍGONO {idx} [{letter}x] GEOMETRÍA INVÁLIDA (autointersección o degenerado)", "warn")
            self._warnings.append(f"Polígono {idx} [{letter}x]: geometría inválida")
        area  = poly.area
        perim = poly.length
        area_ha = area / 10000.0

        self._poly_rows.append({
            "id": idx, "letter": letter,
            "area": area, "area_ha": area_ha,
            "perim": perim, "n_verts": n, "valid": poly.is_valid,
        })

        rows_poly.append({
            # POLI_ID: String de longitud 4 con relleno de ceros —
            # "0001", "0002", …
            "POLI_ID":  f"{idx:04d}",
            "PREFIJO":  letter,
            "AREA_M2":  self._poly_rows[-1]["area"],
            "AREA_HA":  self._poly_rows[-1]["area_ha"],
            "PERIM_M":  self._poly_rows[-1]["perim"],
            "N_VERT":   n,
            "geometry": poly,
        })

        if self.gen_lados:
            rows_lados.extend(self._filas_lados(pts, idx, n, letter, dec))

        # Log detallado del polígono generado
        log.emit(f"POLÍGONO {idx}  [{letter}x]  generado", "poly_header_signal")
        log.emit(f"  Área         :  {area:>14,.{dec}f} m²", "data")
        log.emit(f"  Área (ha)    :  {area_ha:>14,.{dec_ha}f} ha", "data")
        log.emit(f"  Perímetro    :  {perim:>14,.{dec}f} m", "data")
        log.emit(f"  Vértices     :  {n}", "data")

        log.emit("  Acotaciones: ver shapefile de lados (si se generó)", "info")

        self.progress.emit(10 + int(60 * idx / total))

    @staticmethod
    def _filas_lados(pts, idx, n, letter, dec):
        """Construye las filas de los LADOS (segmentos) de un polígono."""
        rows = []
        for i in range(n):
            p1, p2 = pts[i], pts[i+1]
            line = LineString([p1, p2])
            label = f"{letter}{i+1}"
            rows.append({
                "POLI_ID":   f"{idx:04d}",
                "LADO_ID":   i + 1,
                "ETIQUETA":  label,
                "LONG_M":    round_bd(line.length, dec),
                "ACOTACION": f"{label} = {line.length:.{dec}f} m",
                "geometry":  line,
            })
        return rows

    def _do(self):
        L = self.log_signal
        L.emit("Abriendo hoja 'Coord'…", "info")
        wb = openpyxl.load_workbook(self.excel_path, data_only=True)
        if "Coord" not in wb.sheetnames:
            L.emit("No existe hoja 'Coord'. Ejecute 'Verificar Excel' primero.", "err")
            self.finished_sig.emit(False, "")
            return
        ws = wb["Coord"]

        polygons_data, excel_rows_start = self._read_polygons(ws, L)

        if not polygons_data:
            L.emit("Sin polígonos válidos en hoja 'Coord'.", "warn")
            self.finished_sig.emit(False, "")
            return

        L.emit(f"{len(polygons_data)} polígono(s) listos para exportar.", "ok")
        L.emit(f"CRS: {self.crs_epsg}", "info")
        L.emit(f"Carpeta de salida: {self.out_dir}", "info")
        L.emit(f"Nombre base: {self.base_name}", "info")
        self.progress.emit(10)

        polygons_data = self._validar_geometrias(
            polygons_data, excel_rows_start, L)

        dec = self.decimales
        dec_ha = dec + 2

        poly_path = os.path.join(self.out_dir, f"{self.base_name}.shp")
        rows_poly  = []
        rows_lados = []

        for idx, pts in enumerate(polygons_data, 1):
            self._procesar_poligono(idx, pts, len(polygons_data), dec,
                                    dec_ha, rows_poly, rows_lados, L)

        gdf_poly = gpd.GeoDataFrame(rows_poly, crs=self.crs_epsg)
        gdf_poly = _shp_safe_columns(gdf_poly)
        # Escritura con ESQUEMA EXPLÍCITO: POLI_ID str:4, AREA_M2 /
        # AREA_HA / PERIM_M como Double de alta precisión y N_VERT como
        # Short Integer — ver workers/shp_schema.py.
        write_shapefile(gdf_poly, poly_path, log=L, geometry_type="Polygon")
        L.emit(f"Shapefile polígonos: {os.path.basename(poly_path)}", "file")

        lados_path = ""
        if self.gen_lados and rows_lados:
            lados_path = os.path.join(self.out_dir, f"{self.base_name}_lados.shp")
            gdf_lados = gpd.GeoDataFrame(rows_lados, crs=self.crs_epsg)
            gdf_lados = _shp_safe_columns(gdf_lados)
            write_shapefile(gdf_lados, lados_path, log=L,
                            geometry_type="LineString")
            L.emit(f"Shapefile lados: {os.path.basename(lados_path)}", "file")

        self.progress.emit(90)

        # Bloque resumen final
        items = [
            ("Polígonos creados",    str(len(polygons_data)), "ok"),
            ("CRS aplicado",         self.crs_epsg, "info"),
            ("Carpeta de salida",    self.out_dir, "folder"),
            (f"{os.path.basename(poly_path)}", "✔ generado", "ok"),
        ]
        if lados_path:
            items.append((f"{os.path.basename(lados_path)}", "✔ generado", "ok"))
        L.emit("RESUMEN DE GENERACIÓN", "summary_signal")
        for key, val, tag in items:
            L.emit(f"  {key:<28} {val}", tag)

        self.progress.emit(100)

        # Emitir datos de previsualización
        pts_list = [list(poly["geometry"].exterior.coords) for poly in rows_poly]
        self.polygons_ready.emit(pts_list)

        # Emitir datos para informe
        total_area  = sum(r["area"] for r in self._poly_rows)
        total_perim = sum(r["perim"] for r in self._poly_rows)
        self.report_data.emit({
            "excel_path": self.excel_path,
            "out_dir":    self.out_dir,
            "base_name":  self.base_name,
            "crs":        self.crs_name,
            "decimales":  self.decimales,
            "gen_lados":  self.gen_lados,
            "poly_count": len(polygons_data),
            "errors":     list(self._errors),
            "warnings":   list(self._warnings),
            "polygons":   list(self._poly_rows),
            "timestamp":  ts_full(),
            "total_area": total_area,
            "total_perim": total_perim,
        })

        self.finished_sig.emit(True, poly_path)


