# -*- coding: utf-8 -*-
import math

# Verificación temprana de dependencias
_MISSING = []
try:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
except ImportError:
    _MISSING.append("openpyxl")
try:
    import geopandas as gpd
    from shapely.geometry import LineString, Point, Polygon
except ImportError:
    _MISSING.append("geopandas / shapely")
try:
    import fiona  # noqa: F401
except ImportError:
    _MISSING.append("fiona")
try:
    from pyproj import CRS  # noqa: F401
except ImportError:
    _MISSING.append("pyproj")

DARK = {
    "bg":        "#0F1923",
    "panel":     "#1A2535",
    "panel2":    "#1E2D40",
    "input":     "#141F2E",
    "accent":    "#3B82F6",
    "accent2":   "#10B981",
    "accent3":   "#8B5CF6",
    "danger":    "#EF4444",
    "warn":      "#F59E0B",
    "success":   "#22C55E",
    "text":      "#F1F5F9",
    "text_dim":  "#94A3B8",
    "text_dim2": "#B8C0CA",
    "text_muted":"#64748B",
    "border":    "#2D3F55",
    "border2":   "#374151",
    "log_bg":    "#0A1220",
    "log_ok":    "#22C55E",
    "log_err":   "#EF4444",
    "log_info":  "#60A5FA",
    "log_warn":  "#F59E0B",
    "log_title": "#A78BFA",
    "log_sep":   "#334155",
    "tab_act":   "#3B82F6",
    "tab_idle":  "#1A2535",
    "btn_hover": "#2563EB",
    "hdr_bg":    "#0D1520",
    "card_bg":   "#1E2D40",
    "shadow":    "#000000",
    "celeste":   "#1E3A5F",
    "celeste_border": "#3B82F6",
}
LIGHT = {
    "bg":        "#F0F4F8",
    "panel":     "#FFFFFF",
    "panel2":    "#F8FAFF",
    "input":     "#EEF2FF",
    "accent":    "#3B82F6",
    "accent2":   "#059669",
    "accent3":   "#7C3AED",
    "danger":    "#DC2626",
    "warn":      "#F59E0B",
    "success":   "#16A34A",
    "text":      "#0F172A",
    "text_dim":  "#475569",
    "text_dim2": "#3C4249",
    "text_muted":"#94A3B8",
    "border":    "#CBD5E1",
    "border2":   "#E2E8F0",
    "log_bg":    "#F8FAFC",
    "log_ok":    "#16A34A",
    "log_err":   "#DC2626",
    "log_info":  "#2563EB",
    "log_warn":  "#D97706",
    "log_title": "#7C3AED",
    "log_sep":   "#E2E8F0",
    "tab_act":   "#3B82F6",
    "tab_idle":  "#E8EFFE",
    "btn_hover": "#2563EB",
    "hdr_bg":    "#D7E2F0",
    "card_bg":   "#FFFFFF",
    "shadow":    "#94A3B8",
    "celeste":   "#DBEAFE",
    "celeste_border": "#93C5FD",
}

# Tema activo de la interfaz. Cambiar a "dark" para el modo oscuro.
_THEME = "light"
C: dict = dict(DARK if _THEME == "dark" else LIGHT)


# Sistemas de coordenadas soportados (ordenados por código EPSG)
CRS_MAP = {
    "PSAD56 UTM Zona 17S":  "EPSG:24877",
    "PSAD56 UTM Zona 18S":  "EPSG:24878",
    "PSAD56 UTM Zona 19S":  "EPSG:24879",
    "UTM WGS84 Zona 17S":   "EPSG:32717",
    "UTM WGS84 Zona 18S":   "EPSG:32718",
    "UTM WGS84 Zona 19S":   "EPSG:32719",
    "SIRGAS 2000 / UTM Zona 18S": "EPSG:31978",
    "SIRGAS 2000 / UTM Zona 19S": "EPSG:31979",
}

# Etiqueta única del hemisferio disponible (todas las zonas del proyecto
# corresponden al hemisferio sur).
_HEMISFERIO_SUR = "Sur (S)"

# Estructura jerárquica para selección en cascada (datum->hemisferio->zona)
# Sólo se listan combinaciones VÁLIDAS (las que existen en CRS_MAP).
#   datum -> hemisferio -> {zona: nombre_en_CRS_MAP}
CRS_CASCADE = {
    "PSAD56": {
        _HEMISFERIO_SUR: {
            "17": "PSAD56 UTM Zona 17S",
            "18": "PSAD56 UTM Zona 18S",
            "19": "PSAD56 UTM Zona 19S",
        },
    },
    "WGS84": {
        _HEMISFERIO_SUR: {
            "17": "UTM WGS84 Zona 17S",
            "18": "UTM WGS84 Zona 18S",
            "19": "UTM WGS84 Zona 19S",
        },
    },
    "SIRGAS 2000": {
        _HEMISFERIO_SUR: {
            "18": "SIRGAS 2000 / UTM Zona 18S",
            "19": "SIRGAS 2000 / UTM Zona 19S",
        },
    },
}

def crs_name_from_cascade(datum: str, hemisferio: str, zona: str) -> str | None:
    """Devuelve el nombre de CRS (clave de CRS_MAP) para la combinación
    datum/hemisferio/zona, o None si la combinación no es válida."""
    try:
        return CRS_CASCADE[datum][hemisferio][str(zona)]
    except KeyError:
        return None
    

_NUM_VERT_CIRCULO = 1500
_CIRCLE_ANGLES = [math.radians(360.0 / _NUM_VERT_CIRCULO * i)
                  for i in range(_NUM_VERT_CIRCULO)]

# Configuración global de nuevas funciones
_PREFS = {
    "tooltips_enabled":   True,   # Ayuda contextual activa
    "preview_enabled":    True,   # Previsualización activa
    "anim_enabled":       True,   # Animaciones activas
    "preview_vertices":   True,   # Mostrar vértices en preview
    "preview_numbering":  True,   # Numeración de vértices
    "preview_color":      "#3B82F6",  # Color relleno polígonos
    "preview_edge_color": "#60A5FA",  # Color borde
    "output_folder":      "",         # Última carpeta de salida (persistente)
    "last_excel_dir":     "",         # Última carpeta de Excel abierto (persistente)
}

# Persistencia de rutas con QSettings
# Solo se persisten las claves de RUTA (no las de estilo/sesión) para
# recordar la última ubicación usada entre ejecuciones del programa.
_PERSIST_KEYS = ("output_folder", "last_excel_dir")


def load_prefs():
    """Carga desde QSettings las rutas persistentes hacia _PREFS.
    Se llama una vez al iniciar la aplicación."""
    try:
        from PySide6.QtCore import QSettings
        s = QSettings("SuiteGIS", "PoligonosGIS")
        for k in _PERSIST_KEYS:
            v = s.value(f"paths/{k}", "", str)
            if v:
                _PREFS[k] = v
    except Exception:
        pass


def save_pref(key, value):
    """Actualiza _PREFS[key] y lo guarda en QSettings si es una ruta
    persistente. Uso: save_pref('last_excel_dir', carpeta)."""
    _PREFS[key] = value
    if key in _PERSIST_KEYS:
        try:
            from PySide6.QtCore import QSettings
            s = QSettings("SuiteGIS", "PoligonosGIS")
            s.setValue(f"paths/{key}", value)
        except Exception:
            pass