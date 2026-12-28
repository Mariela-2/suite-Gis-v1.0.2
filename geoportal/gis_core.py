"""
gis_core.py — Núcleo geoespacial del Geoportal.

Lógica GIS pura sin dependencias de UI ni Flask. Lee shapefiles, GeoPackage,
GeoJSON y KML; asigna/reproyecta CRS UTM (WGS84/PSAD56); calcula métricas
(área, perímetro, vértices) y analiza ubicación político-administrativa y
superposiciones entre polígonos.

geopandas es opcional: si no está, GPD_OK=False y la carga de capas queda
deshabilitada, pero el visor y el demo siguen funcionando.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Mensaje único cuando el stack geoespacial no está disponible.
_MSG_SIN_GEOPANDAS = "geopandas no está disponible."

try:
    import geopandas as gpd  # noqa: F401

    GPD_OK = True
    GPD_ERR = ""
except Exception as exc:  # pragma: no cover - depende del entorno
    GPD_OK = False
    GPD_ERR = str(exc)


#  Rutas base del proyecto (compatibles con PyInstaller)
def _base_recursos() -> Path:
    """Carpeta de recursos empaquetados (solo lectura).

    En un ejecutable de PyInstaller los datos incluidos viven en
    ``sys._MEIPASS`` (carpeta temporal). En desarrollo es la carpeta de
    este archivo. Se usa para recursos de SOLO LECTURA (p. ej. datos/).

    Al igual que en ``app.recurso``, el ``.spec`` empaqueta la
    carpeta ``geoportal`` con destino ``geoportal`` dentro del bundle, por
    lo que ``datos/`` termina en ``_MEIPASS/geoportal/datos``. Se devuelve
    esa ruta si existe; en caso contrario se cae a la raíz de ``_MEIPASS``
    (compatibilidad con otros empaquetados).
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        base_path = Path(base)
        candidato = base_path / "geoportal"
        if (candidato / "datos").exists() or (candidato / "templates").exists():
            return candidato
        return base_path
    return Path(__file__).resolve().parent


def _base_escritura() -> Path:
    """Carpeta ESCRIBIBLE para salidas.

    ``sys._MEIPASS`` es temporal y no debe usarse para escribir resultados
    que el usuario quiera conservar. Cuando la app está congelada, usamos
    la carpeta donde está el ejecutable; en desarrollo, la del proyecto.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = _base_recursos()
DATOS_DIR = BASE_DIR / "datos"
SALIDA_DIR = _base_escritura() / "salida"
try:
    SALIDA_DIR.mkdir(parents=True, exist_ok=True)
except Exception:
    pass


#  Catálogo de CRS soportados (datum + zona UTM Sur -> código EPSG)
#  WGS 84 / UTM:  17S=32717  18S=32718  19S=32719
#  PSAD 56 / UTM: 17S=24877  18S=24878  19S=24879
CRS_CATALOGO: dict[tuple[str, str], int] = {
    ("WGS84", "17S"): 32717,
    ("WGS84", "18S"): 32718,
    ("WGS84", "19S"): 32719,
    ("PSAD56", "17S"): 24877,
    ("PSAD56", "18S"): 24878,
    ("PSAD56", "19S"): 24879,
}

# Extensiones que geopandas abre directamente (archivo "principal").
EXTENSIONES_PRINCIPALES = {".shp", ".zip", ".gpkg", ".geojson", ".json", ".kml"}

# Archivos OBLIGATORIOS que acompañan a un shapefile.
SHP_OBLIGATORIOS = {".shx", ".dbf"}
# Archivos OPCIONALES (recomendados) de un shapefile.
SHP_OPCIONALES = {".prj", ".cpg"}
# Todos los acompañantes de un shapefile.
EXTENSIONES_ACOMPANANTES = SHP_OBLIGATORIOS | SHP_OPCIONALES

# Todas las extensiones que el servidor acepta recibir.
EXTENSIONES_VALIDAS_TODAS = EXTENSIONES_PRINCIPALES | EXTENSIONES_ACOMPANANTES

# Compatibilidad: el endpoint /api/salud sigue exponiendo este nombre.
EXTENSIONES_VALIDAS = EXTENSIONES_PRINCIPALES


def epsg_de(datum: str, zona: str) -> int:
    """Devuelve el código EPSG para un datum+zona, con fallback a WGS84 18S."""
    return CRS_CATALOGO.get((datum, zona), 32718)


def crs_metrico_para(gdf):
    """Devuelve un GeoDataFrame proyectado en metros adecuado para medir.

    Si la capa ya está proyectada, se usa tal cual. Si está en
    geográficas (lon/lat), se estima la zona UTM por el centroide para
    que las medidas en metros sean lo más fieles posible.
    """
    if gdf.crs and gdf.crs.is_projected:
        return gdf
    try:
        c = gdf.to_crs(4326).unary_union.centroid
        zona = int((c.x + 180) // 6) + 1
        epsg = 32700 + zona if c.y < 0 else 32600 + zona  # UTM S / N
        return gdf.to_crs(epsg)
    except Exception:
        return gdf.to_crs(32718)


#  Métricas
def _vertices_poligono(poly) -> int:
    """Vértices del anillo exterior más los de todos los anillos internos."""
    total = len(poly.exterior.coords)
    for anillo in poly.interiors:
        total += len(anillo.coords)
    return total


def _contar_vertices(geom) -> int:
    """Cuenta vértices de cualquier geometría (Polygon o MultiPolygon)."""
    if geom is None or geom.is_empty:
        return 0
    try:
        contadores = {
            "Polygon": _vertices_poligono,
            "MultiPolygon": lambda g: sum(_vertices_poligono(p)
                                          for p in g.geoms),
            "LineString": lambda g: len(g.coords),
            "LinearRing": lambda g: len(g.coords),
            "MultiLineString": lambda g: sum(len(p.coords) for p in g.geoms),
            "Point": lambda g: 1,
            "MultiPoint": lambda g: len(g.geoms),
        }
        contar = contadores.get(geom.geom_type)
        return int(contar(geom)) if contar else 0
    except Exception:
        return 0


def _lados_metricos(geom) -> list[float]:
    """Longitudes de cada lado del anillo exterior, en metros planos (UTM).

    Se calcula sobre la geometría YA proyectada a metros (igual criterio
    que ArcMap: distancia planar sobre el sistema proyectado), de modo que
    coincida con la tabla de segmentos de ArcMap para el mismo shapefile.
    Para MultiPolygon se toma el anillo exterior de la parte de mayor área.
    """
    try:
        gtype = geom.geom_type
        if gtype == "MultiPolygon":
            geom = max(geom.geoms, key=lambda g: g.area)
            gtype = "Polygon"
        if gtype != "Polygon":
            return []
        coords = list(geom.exterior.coords)
        lados = []
        for i in range(len(coords) - 1):
            (x1, y1), (x2, y2) = coords[i], coords[i + 1]
            d = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
            lados.append(round(float(d), 2))
        return lados
    except Exception:
        return []


def anadir_metricas(gdf):
    """Agrega columnas de métricas en unidades del SI.

    Columnas resultantes:
      - 'nombre'      : etiqueta legible.
      - 'area_m2'     : superficie en metros cuadrados (2 decimales).
      - 'perim_m'     : perímetro en metros (2 decimales).
      - 'area_ha'     : superficie en hectáreas (derivada).
      - 'area_km2'    : superficie en km² (derivada, compatibilidad).
      - 'perim_km'    : perímetro en km (derivada, compatibilidad).
      - 'lados_m'     : lista de longitudes de cada lado en metros planos
                        (coincide con la geometría medida en ArcMap).
      - 'n_vertices'  : número de vértices.

    IMPORTANTE (paridad con ArcMap): el área, el perímetro y las
    longitudes de los lados se miden sobre la geometría PROYECTADA en
    metros (UTM), que es exactamente el criterio planar de ArcMap. Así,
    al cargar el mismo shapefile en ArcMap y aquí, los valores coinciden.
    """
    gdf = gdf.copy()
    metrico = crs_metrico_para(gdf)
    try:
        area_m2 = metrico.geometry.area.values
        perim_m = metrico.geometry.length.values
        gdf["area_m2"] = [round(float(a), 2) for a in area_m2]
        gdf["perim_m"] = [round(float(p), 2) for p in perim_m]
        gdf["area_ha"] = [round(float(a) / 10_000.0, 4) for a in area_m2]
        gdf["area_km2"] = [round(float(a) / 1_000_000.0, 6) for a in area_m2]
        gdf["perim_km"] = [round(float(p) / 1_000.0, 4) for p in perim_m]
    except Exception:
        for col in ("area_m2", "perim_m", "area_ha", "area_km2", "perim_km"):
            gdf[col] = None
    try:
        # Lados en metros planos, calculados sobre la geometría proyectada.
        gdf["lados_m"] = [_lados_metricos(g) for g in metrico.geometry]
    except Exception:
        gdf["lados_m"] = [[] for _ in range(len(gdf))]
    try:
        gdf["n_vertices"] = [_contar_vertices(g) for g in gdf.geometry]
    except Exception:
        gdf["n_vertices"] = None
    if "nombre" not in gdf.columns:
        gdf["nombre"] = [f"Entidad {i + 1}" for i in range(len(gdf))]
    return gdf


#  Lectura
def _leer_archivo(ruta: str):
    """Lee un archivo vectorial. Soporta shapefile comprimido en .zip."""
    if not GPD_OK:
        raise RuntimeError(
            "geopandas no está disponible. Instala: "
            "pip install geopandas shapely fiona pyproj"
        )
    import geopandas as gpd

    ruta = str(ruta)
    if ruta.lower().endswith(".zip"):
        return gpd.read_file(f"zip://{ruta}")
    return gpd.read_file(ruta)


def cargar_capa_a_4326(ruta: str, datum: str = "WGS84", zona: str = "18S"):
    """Lee una capa, asegura su CRS y la reproyecta a EPSG:4326.

    - Si el archivo NO trae CRS, se le asigna el datum+zona indicados.
    - Si SÍ trae CRS, se respeta el original.
    Devuelve un GeoDataFrame en EPSG:4326 con métricas añadidas.
    """
    gdf = _leer_archivo(ruta)
    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=epsg_de(datum, zona))
    gdf = anadir_metricas(gdf)
    return gdf.to_crs(4326)


def cargar_demo_geojson() -> str:
    """Devuelve el contenido del GeoJSON demo (Ayacucho) como texto."""
    ruta = DATOS_DIR / "demo_4326.geojson"
    if not ruta.exists():
        raise FileNotFoundError("Falta datos/demo_4326.geojson")
    return ruta.read_text(encoding="utf-8")


#  Análisis avanzado: ubicación administrativa y superposiciones
# Capas distritales del Perú (incluyen NOMBDEP, NOMBPROV, NOMBDIST).
URL_DISTRITOS_PERU = (
    "https://raw.githubusercontent.com/juaneladio/peru-geojson/"
    "master/peru_distrital_simple.geojson"
)

# Cache en memoria de la capa distrital (se descarga una sola vez).
_DISTRITOS_CACHE = None


def _cargar_distritos_peru():
    """Descarga (y cachea) la capa distrital del Perú en EPSG:4326."""
    global _DISTRITOS_CACHE
    if _DISTRITOS_CACHE is not None:
        return _DISTRITOS_CACHE
    if not GPD_OK:
        raise RuntimeError(_MSG_SIN_GEOPANDAS)
    import geopandas as gpd

    local = DATOS_DIR / "peru_distrital_simple.geojson"
    fuente = str(local) if local.exists() else URL_DISTRITOS_PERU
    gdf = gpd.read_file(fuente)
    if gdf.crs is None:
        gdf = gdf.set_crs(epsg=4326)
    else:
        gdf = gdf.to_crs(4326)
    _DISTRITOS_CACHE = gdf
    return gdf


def _campo(props: dict, *candidatos):
    """Devuelve el primer campo no vacío entre varios nombres candidatos."""
    for c in candidatos:
        if c in props and props[c] not in (None, ""):
            return props[c]
    return None


def ubicacion_administrativa(geojson_feature: dict) -> dict:
    """Determina departamento/provincia/distrito de un polígono (4326)."""
    if not GPD_OK:
        raise RuntimeError(_MSG_SIN_GEOPANDAS)
    import geopandas as gpd
    from shapely.geometry import shape

    distritos = _cargar_distritos_peru()
    geom = shape(geojson_feature["geometry"])

    objetivo = gpd.GeoDataFrame(geometry=[geom], crs=4326)
    union = gpd.overlay(objetivo, distritos, how="intersection",
                        keep_geom_type=False)

    if union.empty:
        cen = geom.centroid
        hit = distritos[distritos.contains(cen)]
        if hit.empty:
            return {"encontrado": False, "distritos": []}
        fila = hit.iloc[0]
        props = fila.to_dict()
        return {
            "encontrado": True,
            "departamento": _campo(props, "NOMBDEP", "DEPARTAMEN"),
            "provincia": _campo(props, "NOMBPROV", "PROVINCIA"),
            "distrito": _campo(props, "NOMBDIST", "DISTRITO"),
            "distritos": [],
        }

    union_m = union.to_crs(32718)
    union["__area"] = union_m.geometry.area.values
    union = union.sort_values("__area", ascending=False)

    lista = []
    for _, fila in union.iterrows():
        props = fila.to_dict()
        lista.append({
            "departamento": _campo(props, "NOMBDEP", "DEPARTAMEN"),
            "provincia": _campo(props, "NOMBPROV", "PROVINCIA"),
            "distrito": _campo(props, "NOMBDIST", "DISTRITO"),
            "area_m2": round(float(fila["__area"]), 2),
            "area_ha": round(float(fila["__area"]) / 10_000.0, 4),
        })

    principal = lista[0]
    return {
        "encontrado": True,
        "departamento": principal["departamento"],
        "provincia": principal["provincia"],
        "distrito": principal["distrito"],
        "distritos": lista,
    }


def _lados_de_anillo(coords):
    """Genera la lista de segmentos (lado i = vértice i -> i+1, 1-based)."""
    lados = []
    for i in range(len(coords) - 1):
        lados.append((i + 1, coords[i], coords[i + 1]))
    return lados


def _lados_cerca_de(geom_inter, geom_poly):
    """Devuelve qué números de lado del polígono tocan la intersección.

    Compara cada segmento del anillo exterior del polígono con la zona de
    intersección: si el segmento la roza/penetra, se considera lado
    involucrado y se mide la longitud del solape.
    """
    from shapely.geometry import LineString, Polygon, MultiPolygon

    try:
        if isinstance(geom_poly, MultiPolygon):
            geom_poly = max(geom_poly.geoms, key=lambda g: g.area)
        ext = list(geom_poly.exterior.coords)
    except Exception:
        return []
    tol = 1.0  # ~1 m en CRS métrico
    buffer_inter = geom_inter.buffer(tol)
    involucrados = []
    for num, a, b in _lados_de_anillo(ext):
        seg = LineString([a, b])
        try:
            if seg.intersects(buffer_inter):
                solape = seg.intersection(buffer_inter)
                largo = solape.length if hasattr(solape, "length") else 0.0
                involucrados.append({
                    "lado": num,
                    "long_solape_m": round(float(largo), 2),
                })
        except Exception:
            continue
    involucrados.sort(key=lambda d: d["long_solape_m"], reverse=True)
    return involucrados


def _features_a_gdf(features):
    """Convierte la lista de features GeoJSON en un GeoDataFrame 4326 con
    columnas id / nombre / índice (1-based)."""
    from shapely.geometry import shape
    import geopandas as gpd

    geoms = []
    for k, f in enumerate(features):
        props = f.get("properties", {}) or {}
        geoms.append({
            "id": props.get("id", f.get("id")),
            "nombre": props.get("nombre", f"Polígono {k + 1}"),
            "indice": k + 1,
            "geom": shape(f["geometry"]),
        })

    return gpd.GeoDataFrame(
        {"id": [g["id"] for g in geoms],
         "nombre": [g["nombre"] for g in geoms],
         "indice": [g["indice"] for g in geoms]},
        geometry=[g["geom"] for g in geoms], crs=4326,
    )


def _geom_solape_4326(inter, epsg_m):
    """Reproyecta la zona de solape a 4326 para pintarla en el visor."""
    import geopandas as gpd
    try:
        return gpd.GeoSeries([inter], crs=epsg_m) \
            .to_crs(4326).iloc[0].__geo_interface__
    except Exception:
        return None


def _py(v):
    """Convierte escalares de numpy/pandas a tipos nativos serializables."""
    try:
        return v.item()
    except AttributeError:
        return v


def _analizar_par(gdf, metrico, areas, epsg_m, i, j):
    """Analiza la superposición entre los polígonos i y j (0-based).
    Devuelve el dict de resultado, o None si no se solapan."""
    gi, gj = metrico.geometry.iloc[i], metrico.geometry.iloc[j]
    if not gi.intersects(gj):
        return None
    inter = gi.intersection(gj)
    if inter.is_empty or getattr(inter, "area", 0) <= 0:
        return None
    area_inter = float(inter.area)
    return {
        "a_id": _py(gdf["id"].iloc[i]),
        "a_nombre": gdf["nombre"].iloc[i],
        "a_indice": int(gdf["indice"].iloc[i]),
        "b_id": _py(gdf["id"].iloc[j]),
        "b_nombre": gdf["nombre"].iloc[j],
        "b_indice": int(gdf["indice"].iloc[j]),
        "area_m2": round(area_inter, 2),
        "area_ha": round(area_inter / 10_000.0, 4),
        "pct_a": round(100.0 * area_inter / areas[i], 2) if areas[i] else 0,
        "pct_b": round(100.0 * area_inter / areas[j], 2) if areas[j] else 0,
        "lados_a": _lados_cerca_de(inter, gi),
        "lados_b": _lados_cerca_de(inter, gj),
        "geometria": _geom_solape_4326(inter, epsg_m),
    }


def analizar_superposiciones(features: list[dict]) -> list[dict]:
    """Analiza superposiciones entre una lista de polígonos (4326).

    Para cada par que se solapa devuelve:
      - identificación de AMBOS polígonos (id, nombre, índice 1-based),
      - área compartida en m² y ha,
      - porcentaje respecto a cada polígono,
      - QUÉ lados de cada polígono están implicados (1-based) y su solape,
      - la geometría de la zona de solape (4326) para pintarla.
    """
    if not GPD_OK:
        raise RuntimeError(_MSG_SIN_GEOPANDAS)

    gdf = _features_a_gdf(features)
    metrico = crs_metrico_para(gdf)
    epsg_m = metrico.crs.to_epsg() if metrico.crs else 32718

    areas = metrico.geometry.area.values
    resultados = []
    n = len(metrico)
    for i in range(n):
        for j in range(i + 1, n):
            res = _analizar_par(gdf, metrico, areas, epsg_m, i, j)
            if res is not None:
                resultados.append(res)
    return resultados
