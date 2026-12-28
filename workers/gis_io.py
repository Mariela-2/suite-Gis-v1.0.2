# -*- coding: utf-8 -*-
"""
workers/gis_io.py — Workers (QThread) para operaciones de E/S GIS pesadas.

Incluye WorkerImportLayer (importa gpkg/geojson/shp/kml/csv/wkt) y
WorkerExportLayers (exporta a shp/gpkg/geojson/dxf/csv/kml).
Las dependencias (geopandas, fiona, ezdxf, simplekml, pyproj) se importan
de forma perezosa; si alguna falta, se reporta el error por señal.
"""

from __future__ import annotations

import os
import csv
import json
import traceback
from typing import List, Tuple, Optional, Dict, Any

from PySide6.QtCore import QThread, Signal

Point = Tuple[float, float]


#  Detección de dependencias (no fatal)
def _try(modname: str):
    try:
        return __import__(modname)
    except Exception:
        return None



def _habilitar_drivers_kml():
    """Habilita los drivers KML/LIBKML de fiona (necesarios para leer .kml)."""
    try:
        import fiona  # noqa: F401
        fiona.drvsupport.supported_drivers["KML"] = "rw"
        fiona.drvsupport.supported_drivers["LIBKML"] = "rw"
    except Exception:
        pass


#  WorkerImportLayer
class WorkerImportLayer(QThread):
    """Importa una capa vectorial externa y la entrega como lista de anillos.

    Señales:
        log_signal(str, str)        — (mensaje, nivel)
        finished_sig(bool, dict)    — (ok, payload)

    payload (cuando ok):
        {
            "name": str,                 # nombre de archivo / capa
            "rings": list[list[(x,y)]],  # anillos de polígonos / líneas
            "kind": str,                 # "polygon" | "line" | "point"
            "crs": str,                  # CRS detectado (o "")
            "n_features": int,
            "bbox": (minx,miny,maxx,maxy) | None,
        }
    """
    log_signal   = Signal(str, str)
    finished_sig = Signal(bool, dict)

    def __init__(self, path: str, *, layer: Optional[str] = None,
                 target_epsg: Optional[int] = None,
                 x_field: Optional[str] = None, y_field: Optional[str] = None,
                 wkt_text: Optional[str] = None):
        super().__init__()
        self.path        = path
        self.layer       = layer
        self.target_epsg = target_epsg
        self.x_field     = x_field
        self.y_field     = y_field
        self.wkt_text    = wkt_text

    # API
    def run(self):
        try:
            self._do()
        except Exception:
            self.log_signal.emit(
                f"Error importando capa:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, {})

    def _do(self):
        ext = os.path.splitext(self.path)[1].lower() if self.path else ""

        if self.wkt_text:
            self._import_wkt(self.wkt_text)
        elif ext in (".csv", ".txt"):
            self._import_csv(self.path)
        else:
            self._import_geo(self.path, ext)

    # WKT desde texto
    def _import_wkt(self, text: str):
        shp = _try("shapely")
        if shp is None:
            self.log_signal.emit("shapely no disponible para leer WKT.", "err")
            self.finished_sig.emit(False, {})
            return
        from shapely import wkt as shp_wkt
        from shapely.geometry import mapping  # noqa: F401
        rings: List[List[Point]] = []
        kind = "polygon"
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                g = shp_wkt.loads(line)
            except Exception as e:
                self.log_signal.emit(f"WKT inválido ignorado: {e}", "warn")
                continue
            rings.extend(self._geom_to_rings(g))
            if g.geom_type in ("LineString", "MultiLineString"):
                kind = "line"
            elif g.geom_type in ("Point", "MultiPoint"):
                kind = "point"
        if not rings:
            self.log_signal.emit("No se obtuvo ninguna geometría del WKT.", "warn")
            self.finished_sig.emit(False, {})
            return
        self.finished_sig.emit(True, {
            "name": "WKT", "rings": rings, "kind": kind,
            "crs": "", "n_features": len(rings),
            "bbox": self._bbox(rings),
        })

    # CSV con X,Y
    def _import_csv(self, path: str):
        pts: List[Point] = []
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(4096)
            f.seek(0)
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
            except Exception:
                dialect = csv.excel
            reader = csv.reader(f, dialect)
            rows = list(reader)
        if not rows:
            self.log_signal.emit("CSV vacío.", "warn")
            self.finished_sig.emit(False, {})
            return

        header = rows[0]
        xi, yi = self._guess_xy_columns(header)
        data_rows = rows[1:] if (xi is not None) else rows
        if xi is None:
            xi, yi = 0, 1  # asumir primeras dos columnas

        for r in data_rows:
            if len(r) <= max(xi, yi):
                continue
            try:
                x = float(str(r[xi]).replace(",", "."))
                y = float(str(r[yi]).replace(",", "."))
                pts.append((x, y))
            except ValueError:
                continue

        if not pts:
            self.log_signal.emit("No se leyeron coordenadas válidas del CSV.", "warn")
            self.finished_sig.emit(False, {})
            return

        self.log_signal.emit(f"CSV: {len(pts)} punto(s) leídos.", "ok")
        self.finished_sig.emit(True, {
            "name": os.path.basename(path), "rings": [pts], "kind": "point",
            "crs": "", "n_features": len(pts), "bbox": self._bbox([pts]),
        })

    def _guess_xy_columns(self, header: List[str]):
        hx = [h.strip().lower() for h in header]
        x_aliases = ("x", "este", "east", "lon", "long", "longitude", "e")
        y_aliases = ("y", "norte", "north", "lat", "latitude", "n")
        xi = next((i for i, h in enumerate(hx) if h in x_aliases), None)
        yi = next((i for i, h in enumerate(hx) if h in y_aliases), None)
        if xi is None or yi is None:
            return None, None
        return xi, yi

    # gpkg / geojson / shp / kml vía geopandas/fiona
    def _import_geo(self, path: str, ext: str):
        gpd = _try("geopandas")
        if gpd is None:
            self.log_signal.emit(
                "geopandas/fiona no disponibles: no se puede importar este "
                "formato. Instale: pip install geopandas fiona", "err")
            self.finished_sig.emit(False, {})
            return
        import geopandas as gpd  # type: ignore

        read_kwargs: Dict[str, Any] = {}
        if self.layer:
            read_kwargs["layer"] = self.layer
        if ext in (".kml", ".kmz"):
            _habilitar_drivers_kml()

        try:
            gdf = gpd.read_file(path, **read_kwargs)
        except Exception as e:
            self.log_signal.emit(f"No se pudo leer la capa: {e}", "err")
            self.finished_sig.emit(False, {})
            return

        if gdf.empty:
            self.log_signal.emit("La capa no contiene features.", "warn")
            self.finished_sig.emit(False, {})
            return

        crs_str = str(gdf.crs) if gdf.crs else ""

        # Reproyección automática si se pidió un EPSG destino.
        if self.target_epsg:
            try:
                gdf = gdf.to_crs(epsg=self.target_epsg)
                crs_str = f"EPSG:{self.target_epsg}"
                self.log_signal.emit(
                    f"Capa reproyectada a EPSG:{self.target_epsg}.", "info")
            except Exception as e:
                self.log_signal.emit(f"No se pudo reproyectar: {e}", "warn")

        rings, kind = self._extraer_rings(gdf)

        if not rings:
            self.log_signal.emit("No se extrajeron geometrías utilizables.", "warn")
            self.finished_sig.emit(False, {})
            return

        try:
            bounds = tuple(float(v) for v in gdf.total_bounds)
        except Exception:
            bounds = self._bbox(rings)

        self.log_signal.emit(
            f"Capa importada: {len(gdf)} feature(s), tipo {kind}, CRS {crs_str or '—'}.",
            "ok")
        self.finished_sig.emit(True, {
            "name": os.path.basename(path),
            "rings": rings, "kind": kind, "crs": crs_str,
            "n_features": int(len(gdf)), "bbox": bounds,
        })

    @classmethod
    def _extraer_rings(cls, gdf):
        """Convierte las geometrías del GeoDataFrame en anillos y deduce el
        tipo de capa (polygon/line/point)."""
        rings: List[List[Point]] = []
        kind = "polygon"
        for geom in gdf.geometry:
            if geom is None or geom.is_empty:
                continue
            rings.extend(cls._geom_to_rings(geom))
            gt = geom.geom_type
            if gt in ("LineString", "MultiLineString"):
                kind = "line"
            elif gt in ("Point", "MultiPoint"):
                kind = "point"
        return rings, kind

    # helpers de geometría
    @staticmethod
    def _geom_to_rings(geom) -> List[List[Point]]:
        out: List[List[Point]] = []
        gt = geom.geom_type
        try:
            if gt == "Polygon":
                out.append([(float(x), float(y)) for x, y in geom.exterior.coords])
            elif gt == "MultiPolygon":
                for g in geom.geoms:
                    out.append([(float(x), float(y)) for x, y in g.exterior.coords])
            elif gt == "LineString":
                out.append([(float(x), float(y)) for x, y in geom.coords])
            elif gt == "MultiLineString":
                for g in geom.geoms:
                    out.append([(float(x), float(y)) for x, y in g.coords])
            elif gt == "Point":
                out.append([(float(geom.x), float(geom.y))])
            elif gt == "MultiPoint":
                out.append([(float(p.x), float(p.y)) for p in geom.geoms])
        except Exception:
            pass
        return out

    @staticmethod
    def _bbox(rings: List[List[Point]]):
        xs, ys = [], []
        for r in rings:
            for x, y in r:
                xs.append(x)
                ys.append(y)
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))


#  Listar capas de un GeoPackage (rápido, en el worker o directo)
def list_gpkg_layers(path: str) -> List[str]:
    """Devuelve los nombres de capa de un .gpkg. [] si no se puede."""
    fiona = _try("fiona")
    if fiona is None:
        return []
    try:
        import fiona  # type: ignore
        return list(fiona.listlayers(path))
    except Exception:
        return []


#  WorkerExportLayers
class WorkerExportLayers(QThread):
    """Exporta las geometrías actuales (lista de anillos) a un formato.

    Señales:
        log_signal(str, str)
        finished_sig(bool, str)   — (ok, ruta_salida)
    """
    log_signal   = Signal(str, str)
    finished_sig = Signal(bool, str)

    SUPPORTED = ("shp", "gpkg", "geojson", "dxf", "csv", "kml")

    def __init__(self, rings: List[List[Point]], out_path: str, fmt: str, *,
                 src_epsg: Optional[int] = None, dst_epsg: Optional[int] = None,
                 names: Optional[List[str]] = None,
                 include_attrs: bool = True, dpi: int = 300,
                 extra_attrs: Optional[List[Optional[dict]]] = None):
        super().__init__()
        self.rings        = rings
        self.out_path     = out_path
        self.fmt          = fmt.lower().lstrip(".")
        self.src_epsg     = src_epsg
        self.dst_epsg     = dst_epsg
        self.names        = names
        self.include_attrs = include_attrs
        self.dpi          = dpi
        self.extra_attrs  = extra_attrs or []

    def run(self):
        try:
            if not self.rings:
                self.log_signal.emit("No hay geometrías para exportar.", "warn")
                self.finished_sig.emit(False, "")
                return
            fn = {
                "shp":     self._export_shp,
                "gpkg":    self._export_gpkg,
                "geojson": self._export_geojson,
                "dxf":     self._export_dxf,
                "csv":     self._export_csv,
                "kml":     self._export_kml,
            }.get(self.fmt)
            if fn is None:
                self.log_signal.emit(f"Formato no soportado: {self.fmt}", "err")
                self.finished_sig.emit(False, "")
                return
            fn()
        except Exception:
            self.log_signal.emit(
                f"Error exportando:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, "")

    # helpers
    def _name(self, i: int) -> str:
        if self.names and i < len(self.names):
            return self.names[i]
        return f"Poligono_{i + 1}"

    def _registro_poligono(self, i, poly):
        """Atributos del polígono i: id, nombre, métricas y extras."""
        rec = {"id": i + 1, "nombre": self._name(i)}
        if self.include_attrs:
            rec["area_m2"] = float(poly.area)
            rec["perim_m"] = float(poly.length)
        # Atributos adicionales provenientes de la transformación de CRS
        # o del módulo de lotización.
        if self.extra_attrs and i < len(self.extra_attrs):
            for k, v in (self.extra_attrs[i] or {}).items():
                rec[k] = v
        return rec

    def _build_geodataframe(self):
        """Construye el GeoDataFrame con los anillos y sus atributos."""
        gpd = _try("geopandas")
        if gpd is None:
            return None
        import geopandas as gpd  # type: ignore
        from shapely.geometry import Polygon  # type: ignore
        recs = []
        geoms = []
        for i, r in enumerate(self.rings):
            if len(r) < 3:
                continue
            poly = Polygon(r)
            recs.append(self._registro_poligono(i, poly))
            geoms.append(poly)
        if not geoms:
            return None
        crs = f"EPSG:{self.src_epsg}" if self.src_epsg else None
        gdf = gpd.GeoDataFrame(recs, geometry=geoms, crs=crs)
        if self.dst_epsg and self.src_epsg and self.dst_epsg != self.src_epsg:
            try:
                gdf = gdf.to_crs(epsg=self.dst_epsg)
            except Exception as e:
                self.log_signal.emit(f"No se pudo reproyectar: {e}", "warn")
        return gdf

    # Shapefile (5 archivos: .shp .shx .dbf .prj .cpg)
    def _export_shp(self):
        gdf = self._build_geodataframe()
        if gdf is None:
            self.log_signal.emit("geopandas no disponible para Shapefile.", "err")
            self.finished_sig.emit(False, ""); return
        try:
            from workers.lotizacion import _shp_safe_columns
            gdf = _shp_safe_columns(gdf)
            gdf.to_file(self.out_path, driver="ESRI Shapefile", encoding="utf-8")
            base = os.path.splitext(self.out_path)[0]
            extras = [f"{base}{e}" for e in (".shx",".dbf",".prj",".cpg") if os.path.exists(f"{base}{e}")]
            self.log_signal.emit(
                f"Shapefile creado: {os.path.basename(self.out_path)} "
                f"(+ {len(extras)} archivo(s) complementarios)", "ok")
            self.finished_sig.emit(True, self.out_path)
        except Exception as e:
            self.log_signal.emit(f"Error creando Shapefile: {e}", "err")
            self.finished_sig.emit(False, "")

    # GeoPackage
    def _export_gpkg(self):
        gdf = self._build_geodataframe()
        if gdf is None:
            self.log_signal.emit("geopandas no disponible para GeoPackage.", "err")
            self.finished_sig.emit(False, "")
            return
        gdf.to_file(self.out_path, driver="GPKG", layer="poligonos")
        self.log_signal.emit(f"GeoPackage creado: {os.path.basename(self.out_path)}", "ok")
        self.finished_sig.emit(True, self.out_path)

    # GeoJSON
    def _export_geojson(self):
        gdf = self._build_geodataframe()
        if gdf is not None:
            try:
                if self.dst_epsg in (4326, None) and gdf.crs is not None:
                    gdf = gdf.to_crs(epsg=4326)
            except Exception:
                pass
            gdf.to_file(self.out_path, driver="GeoJSON")
            self.log_signal.emit(
                f"GeoJSON creado: {os.path.basename(self.out_path)}", "ok")
            self.finished_sig.emit(True, self.out_path)
            return
        # Fallback sin geopandas: GeoJSON crudo (coordenadas tal cual).
        features = []
        for i, r in enumerate(self.rings):
            if len(r) < 3:
                continue
            ring = list(r)
            if ring[0] != ring[-1]:
                ring = ring + [ring[0]]
            features.append({
                "type": "Feature",
                "properties": {"id": i + 1, "nombre": self._name(i)},
                "geometry": {"type": "Polygon",
                             "coordinates": [[[x, y] for x, y in ring]]},
            })
        fc = {"type": "FeatureCollection", "features": features}
        with open(self.out_path, "w", encoding="utf-8") as f:
            json.dump(fc, f, ensure_ascii=False, indent=2)
        self.log_signal.emit(
            "GeoJSON creado (modo básico, sin reproyección).", "warn")
        self.finished_sig.emit(True, self.out_path)

    # DXF
    @staticmethod
    def _sanitize_dxf_layer_name(name: str, idx: int) -> str:
        """
        Sanitiza el nombre de capa para que sea válido en DXF.
        DXF prohíbe: < > / \\ " : ; ? * | = ' y caracteres de control.
        Máximo recomendado: 255 caracteres. Convertimos a ASCII seguro.
        """
        if not name:
            return f"Poligono_{idx + 1}"
        try:
            s = str(name)
        except Exception:
            return f"Poligono_{idx + 1}"
        # Reemplazo de caracteres prohibidos por guión bajo
        forbidden = '<>/\\":;?*|=\'`,'
        out = []
        for ch in s:
            o = ord(ch)
            if ch in forbidden or o < 32 or o == 127:
                out.append("_")
            else:
                out.append(ch)
        safe = "".join(out).strip()
        # Evitar nombres que arrancan/terminan con espacio o que están vacíos
        safe = safe.strip(" .")
        if not safe:
            safe = f"Poligono_{idx + 1}"
        # Truncar por seguridad
        if len(safe) > 200:
            safe = safe[:200]
        return safe

    def _reproject_rings_for_dxf(self):
        """
        Devuelve self.rings reproyectados de src_epsg → dst_epsg si ambos
        están definidos y son distintos. Si no hay reproyección posible
        (pyproj ausente, falta algún EPSG o son iguales) devuelve self.rings
        sin tocar. Nunca lanza excepción — en caso de fallo loguea el error
        y devuelve los anillos originales.
        """
        try:
            if not self.src_epsg or not self.dst_epsg:
                return self.rings
            if int(self.src_epsg) == int(self.dst_epsg):
                return self.rings
            try:
                from pyproj import Transformer  # type: ignore
            except Exception:
                self.log_signal.emit(
                    "pyproj no disponible: el DXF se exportará en el CRS de "
                    "origen (sin reproyectar).", "warn")
                return self.rings
            tr = Transformer.from_crs(
                f"EPSG:{int(self.src_epsg)}",
                f"EPSG:{int(self.dst_epsg)}",
                always_xy=True,
            )
            new_rings = []
            for r in self.rings:
                if not r:
                    new_rings.append(r)
                    continue
                xs = [float(p[0]) for p in r]
                ys = [float(p[1]) for p in r]
                xs2, ys2 = tr.transform(xs, ys)
                new_rings.append(list(zip(xs2, ys2)))
            return new_rings
        except Exception:
            self.log_signal.emit(
                "Reproyección para DXF falló; se exportará en CRS de origen.",
                "warn")
            return self.rings

    @staticmethod
    def _limpiar_anillo_dxf(r):
        """Convierte los vértices a (float, float) válidos, descarta
        NaN/Inf, deduplica consecutivos idénticos (típico en Lotización
        cuando se comparten esquinas) y cierra el anillo."""
        import math
        clean: List[Tuple[float, float]] = []
        for p in r:
            try:
                x = float(p[0])
                y = float(p[1])
            except Exception:
                continue
            if math.isnan(x) or math.isnan(y) or \
               math.isinf(x) or math.isinf(y):
                continue
            if clean and clean[-1] == (x, y):
                continue
            clean.append((x, y))
        if len(clean) >= 3 and clean[0] != clean[-1]:
            clean.append(clean[0])
        return clean

    def _asegurar_capa_dxf(self, doc, i):
        """Registra la capa del polígono `i` en el documento DXF con un
        nombre saneado; si el nombre no es aceptado cae a uno genérico y,
        en último término, a la capa «0» (siempre existe)."""
        layer_name = self._sanitize_dxf_layer_name(self._name(i), i)
        if layer_name in doc.layers:
            return layer_name
        try:
            doc.layers.add(layer_name)
            return layer_name
        except Exception:
            layer_name = f"Poligono_{i + 1}"
        if layer_name in doc.layers:
            return layer_name
        try:
            doc.layers.add(layer_name)
            return layer_name
        except Exception:
            return "0"  # capa por defecto siempre existe

    def _export_dxf(self):
        """
        Exporta los anillos a un archivo DXF (AutoCAD R2010).

        Implementación endurecida para funcionar igual en script y en
        ejecutable PyInstaller, y para los tres flujos que la consumen:
        Polígonos desde Excel, Lotización y Revisión.

          • Importa ezdxf y submódulos de forma defensiva (con error real
            en log si falla en el .exe).
          • Reproyecta los anillos si src_epsg != dst_epsg (usa pyproj).
          • Convierte cada vértice a (float, float) descartando NaN/Inf.
          • Sanitiza nombres de capa (DXF tiene caracteres prohibidos).
          • Deduplica vértices consecutivos idénticos (Lotización a veces
            produce vértices que se repiten en esquinas compartidas).
          • Captura cualquier excepción del proceso y la reporta por la
            señal de log (sin esto, en modo console=False del .exe la
            excepción desaparecía y el usuario veía «no se pudo exportar»
            sin causa).
        """
        try:
            import ezdxf  # type: ignore
            # Submódulos que PyInstaller no siempre detecta de manera estática.
            import ezdxf.lldxf            # noqa: F401
            import ezdxf.entities         # noqa: F401
            import ezdxf.layouts          # noqa: F401
            import ezdxf.math             # noqa: F401
        except Exception as e:
            self.log_signal.emit(
                f"ezdxf no disponible o incompleto: {e}\n"
                "Instale/actualice con:  pip install --upgrade ezdxf", "err")
            self.finished_sig.emit(False, "")
            return

        try:
            # Con setup en False no se cargan estilos ni fuentes opcionales;
            # en ciertos bundles de PyInstaller esos recursos no existen y
            # harían que ezdxf.new() fallara silenciosamente.
            doc = ezdxf.new(dxfversion="R2010", setup=False)
            # Unidades en metros y sistema métrico, para que AutoCAD no
            # pregunte por unidades al abrir el archivo desde Lotización.
            try:
                doc.header["$INSUNITS"] = 6
                doc.header["$MEASUREMENT"] = 1
            except Exception:
                pass
            msp = doc.modelspace()

            # Reproyección opcional para todos los flujos (Lotización suele
            # pasar src_epsg=dst_epsg, así que será no-op; Revisión puede
            # pasar solo src_epsg, también no-op).
            rings_proj = self._reproject_rings_for_dxf()

            n_ok = 0
            for i, r in enumerate(rings_proj):
                if not r or len(r) < 3:
                    continue

                clean = self._limpiar_anillo_dxf(r)
                if len(clean) < 3:
                    continue

                layer_name = self._asegurar_capa_dxf(doc, i)

                # LWPOLYLINE cerrada — el entity nativo de AutoCAD para
                # polígonos. close=True hace que AutoCAD/Civil3D lo
                # reconozca como área cerrada (necesario para Lotización).
                msp.add_lwpolyline(
                    clean,
                    format="xy",
                    close=True,
                    dxfattribs={"layer": layer_name},
                )
                n_ok += 1

            if n_ok == 0:
                self.log_signal.emit(
                    "DXF: ningún polígono válido para exportar.", "err")
                self.finished_sig.emit(False, "")
                return

            # Asegurar carpeta destino
            out_dir = os.path.dirname(self.out_path)
            if out_dir and not os.path.isdir(out_dir):
                os.makedirs(out_dir, exist_ok=True)

            # Guardar con encoding tolerante a caracteres no-ASCII en rutas
            doc.saveas(self.out_path)
            self.log_signal.emit(
                f"DXF creado ({n_ok} polígono(s)): "
                f"{os.path.basename(self.out_path)}", "ok")
            self.finished_sig.emit(True, self.out_path)

        except Exception:
            # CRÍTICO en modo .exe (console=False) — sin este try las
            # excepciones de ezdxf desaparecían silenciosamente.
            self.log_signal.emit(
                f"Error generando DXF:\n{traceback.format_exc()}", "err")
            self.finished_sig.emit(False, "")

    # CSV WKT
    def _export_csv(self):
        from core.gis_validation import (polygon_area_perimeter, to_wkt)
        with open(self.out_path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "nombre", "wkt", "area_m2", "perimetro_m"])
            for i, r in enumerate(self.rings):
                if len(r) < 3:
                    continue
                area, perim = polygon_area_perimeter(r)
                w.writerow([i + 1, self._name(i), to_wkt(r),
                            f"{area:.4f}", f"{perim:.4f}"])
        self.log_signal.emit(f"CSV WKT creado: {os.path.basename(self.out_path)}", "ok")
        self.finished_sig.emit(True, self.out_path)

    # KML
    def _export_kml(self):
        sk = _try("simplekml")
        if sk is not None:
            import simplekml  # type: ignore
            kml = simplekml.Kml()
            for i, r in enumerate(self.rings):
                if len(r) < 3:
                    continue
                ring = list(r)
                if ring[0] != ring[-1]:
                    ring = ring + [ring[0]]
                pol = kml.newpolygon(name=self._name(i))
                pol.outerboundaryis = [(x, y) for x, y in ring]
                pol.description = f"Polígono {i + 1}"
            kml.save(self.out_path)
            self.log_signal.emit(f"KML creado: {os.path.basename(self.out_path)}", "ok")
            self.finished_sig.emit(True, self.out_path)
            return
        # Fallback con geopandas + fiona driver KML.
        gdf = self._build_geodataframe()
        if gdf is None:
            self.log_signal.emit(
                "Ni simplekml ni geopandas disponibles para KML.", "err")
            self.finished_sig.emit(False, "")
            return
        try:
            import fiona  # type: ignore
            fiona.drvsupport.supported_drivers["KML"] = "rw"
            gdf.to_file(self.out_path, driver="KML")
            self.log_signal.emit(f"KML creado (fiona): {os.path.basename(self.out_path)}", "ok")
            self.finished_sig.emit(True, self.out_path)
        except Exception as e:
            self.log_signal.emit(f"No se pudo crear KML: {e}", "err")
            self.finished_sig.emit(False, "")

    # PNG alta resolución
    def _export_png(self):
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except Exception:
            self.log_signal.emit("matplotlib no disponible para PNG.", "err")
            self.finished_sig.emit(False, "")
            return

        from core import map_overlays as mo

        fig, ax = plt.subplots(figsize=(10, 10))
        ax.set_facecolor("#FFFFFF")

        all_xs, all_ys = [], []
        for i, r in enumerate(self.rings):
            if len(r) < 2:
                continue
            ring = list(r)
            if len(ring) >= 3 and ring[0] != ring[-1]:
                ring = ring + [ring[0]]
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            all_xs += xs
            all_ys += ys
            ax.fill(xs, ys, alpha=0.30, zorder=2)
            ax.plot(xs, ys, linewidth=1.6, zorder=3)
            # Etiqueta (nombre/letra) en el centroide.
            try:
                src = ring[:-1]
                cxp = sum(p[0] for p in src) / len(src)
                cyp = sum(p[1] for p in src) / len(src)
                ax.text(cxp, cyp, self._name(i), ha="center", va="center",
                        fontsize=9, fontweight="bold", color="#111827", zorder=4,
                        bbox={"boxstyle": "round,pad=0.2", "fc": "#FFFFFF",
                              "ec": "#334155", "alpha": 0.85})
            except Exception:
                pass

        ax.set_aspect("equal", "box")

        # Límites con padding proporcional (como la vista interactiva)
        if all_xs and all_ys:
            x_min, x_max = min(all_xs), max(all_xs)
            y_min, y_max = min(all_ys), max(all_ys)
            x_pad = (x_max - x_min) * 0.08 or 1.0
            y_pad = (y_max - y_min) * 0.08 or 1.0
            ax.set_xlim(x_min - x_pad, x_max + x_pad)
            ax.set_ylim(y_min - y_pad, y_max + y_pad)

        # Overlays GIS profesionales (coords + escala + norte)
        ax.grid(True, color="#CBD5E1", linewidth=0.6, linestyle="--",
                alpha=0.6, zorder=0)
        mo.apply_coord_frame(ax, font_size=9)
        mo.draw_scalebar(ax, font_size=9)
        mo.draw_north(ax)

        ax.set_xlabel("Este (X) m", fontsize=9, color="#334155")
        ax.set_ylabel("Norte (Y) m", fontsize=9, color="#334155")
        ax.set_title(f"{len(self.rings)} polígono(s)  ·  coordenadas y norte",
                     fontsize=11, color="#111827")

        fig.tight_layout()
        fig.savefig(self.out_path, dpi=self.dpi, facecolor="#FFFFFF")
        plt.close(fig)
        self.log_signal.emit(
            f"PNG (con coordenadas y norte) creado a {self.dpi} DPI: "
            f"{os.path.basename(self.out_path)}", "ok")
        self.finished_sig.emit(True, self.out_path)
