# -*- coding: utf-8 -*-
import os
import math
import traceback
import geopandas as gpd
from shapely.geometry import Point, Polygon
from PySide6.QtCore import QThread, Signal
from config.colors import CRS_MAP, _NUM_VERT_CIRCULO, _CIRCLE_ANGLES
from core.utils import round_bd, slugify

class WorkerCirculo(QThread):
    log_signal   = Signal(str, str)
    progress     = Signal(int)
    finished_sig = Signal(bool, str)

    def __init__(self, east, north, crs_name, out_dir, base_name, radio=0.25):
        super().__init__()
        self.east      = east
        self.north     = north
        self.crs_epsg  = CRS_MAP.get(crs_name, "EPSG:32718")
        self.out_dir   = out_dir
        self.base_name = base_name
        self.radio     = radio

    def run(self):
        try:
            self._do()
        except Exception:
            self.log_signal.emit(f"ERROR:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, "")

    def _do(self):
        L = self.log_signal
        L.emit("Iniciando generación del círculo…", "info")
        L.emit(f"Centro X    : {self.east:.4f} m", "data")
        L.emit(f"Centro Y    : {self.north:.4f} m", "data")
        L.emit(f"Radio       : {self.radio:.4f} m", "data")
        L.emit(f"Diámetro    : {self.radio*2:.4f} m", "data")
        L.emit(f"CRS         : {self.crs_epsg}", "data")
        L.emit(f"Vértices    : {_NUM_VERT_CIRCULO:,} (alta precisión)", "info")
        self.progress.emit(20)

        pts = [
            (self.east  + self.radio * math.cos(a),
             self.north + self.radio * math.sin(a))
            for a in _CIRCLE_ANGLES
        ]
        circle = Polygon(pts)
        area   = circle.area
        perim  = circle.length
        self.progress.emit(50)

        out_path = os.path.join(self.out_dir, f"{self.base_name}.shp")
        gdf = gpd.GeoDataFrame([{
            "X_CENTRO": self.east,
            "Y_CENTRO": self.north,
            "RADIO_M":  self.radio,
            "DIAM_M":   self.radio * 2,
            "AREA_M2":  round_bd(area, 6),
            "PERIM_M":  round_bd(perim, 6),
            "N_VERT":   _NUM_VERT_CIRCULO,
            "geometry": circle,
        }], crs=self.crs_epsg)
        gdf.to_file(out_path, encoding="utf-8")
        self.progress.emit(90)

        area_teorica  = math.pi * self.radio ** 2
        perim_teorica = 2 * math.pi * self.radio
        err_area  = abs(area - area_teorica)
        err_perim = abs(perim - perim_teorica)

        L.emit("DATOS DE VERIFICACIÓN DEL CÍRCULO", "summary_signal")
        L.emit(f"  Centro Este (X)     :  {self.east:>18.4f} m", "data")
        L.emit(f"  Centro Norte (Y)    :  {self.north:>18.4f} m", "data")
        L.emit(f"  Radio               :  {self.radio:>18.4f} m", "data")
        L.emit(f"  Diámetro            :  {self.radio*2:>18.4f} m", "data")
        L.emit(f"  Área teórica (π·r²) :  {area_teorica:>18.6f} m²", "info")
        L.emit(f"  Área real           :  {area:>18.6f} m²", "ok")
        L.emit(f"  Error de área       :  {err_area:>18.8f} m²", "ok")
        L.emit(f"  Perím. teórico      :  {perim_teorica:>18.6f} m", "info")
        L.emit(f"  Perím. real         :  {perim:>18.6f} m", "ok")
        L.emit(f"  Error de perím.     :  {err_perim:>18.8f} m", "ok")
        L.emit(f"  Carpeta de salida   :  {self.out_dir}", "folder")
        L.emit(f"  Archivo generado    :  {os.path.basename(out_path)}", "file")

        self.progress.emit(100)
        self.finished_sig.emit(True, out_path)


