# -*- coding: utf-8 -*-
"""Tests de la lógica geoespacial del Geoportal (geoportal/gis_core.py)."""
from __future__ import annotations

import json

import pytest
import geopandas as gpd
from shapely.geometry import (LineString, MultiLineString, MultiPoint,
                              MultiPolygon, Point, Polygon, shape)

from geoportal import gis_core as gc


CUAD_UTM = Polygon([(580000, 8540000), (580100, 8540000),
                    (580100, 8540100), (580000, 8540100)])
CUAD_4326_A = Polygon([(-74.20, -13.15), (-74.19, -13.15),
                       (-74.19, -13.14), (-74.20, -13.14)])
CUAD_4326_B = Polygon([(-74.195, -13.15), (-74.185, -13.15),
                       (-74.185, -13.14), (-74.195, -13.14)])


# catálogo
def test_epsg_de_catalogo_y_fallback():
    assert gc.epsg_de("WGS84", "18S") == 32718
    assert gc.epsg_de("PSAD56", "17S") == 24877
    assert gc.epsg_de("MARTE", "99Z") == 32718


def test_crs_metrico_para_ya_proyectado():
    gdf = gpd.GeoDataFrame(geometry=[CUAD_UTM], crs=32718)
    out = gc.crs_metrico_para(gdf)
    assert out.crs.to_epsg() == 32718


def test_crs_metrico_para_geografico_elige_utm():
    gdf = gpd.GeoDataFrame(geometry=[CUAD_4326_A], crs=4326)
    out = gc.crs_metrico_para(gdf)
    assert out.crs.to_epsg() == 32718  # zona 18 Sur


def test_crs_metrico_para_sin_crs_lanza():
    gdf = gpd.GeoDataFrame(geometry=[CUAD_4326_A])
    with pytest.raises(Exception):
        gc.crs_metrico_para(gdf)


# vértices
@pytest.mark.parametrize("geom, esperado", [
    (CUAD_UTM, 5),
    (MultiPolygon([CUAD_UTM]), 5),
    (LineString([(0, 0), (1, 1), (2, 0)]), 3),
    (MultiLineString([[(0, 0), (1, 1)], [(2, 2), (3, 3)]]), 4),
    (Point(0, 0), 1),
    (MultiPoint([(0, 0), (1, 1)]), 2),
    (None, 0),
])
def test_contar_vertices(geom, esperado):
    assert gc._contar_vertices(geom) == esperado


def test_contar_vertices_poligono_con_hueco():
    exterior = [(0, 0), (10, 0), (10, 10), (0, 10)]
    hueco = [(4, 4), (6, 4), (6, 6), (4, 6)]
    assert gc._contar_vertices(Polygon(exterior, [hueco])) == 10


def test_contar_vertices_tipo_desconocido():
    class Falso:
        geom_type = "Raro"
        is_empty = False
    assert gc._contar_vertices(Falso()) == 0


# lados
def test_lados_metricos_cuadrado():
    lados = gc._lados_metricos(CUAD_UTM)
    assert lados == [100.0, 100.0, 100.0, 100.0]


def test_lados_metricos_multipolygon_toma_mayor():
    chico = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    lados = gc._lados_metricos(MultiPolygon([chico, CUAD_UTM]))
    assert lados[0] == 100.0


def test_lados_metricos_no_poligono():
    assert gc._lados_metricos(Point(0, 0)) == []


# métricas
def test_anadir_metricas_completa_columnas():
    gdf = gpd.GeoDataFrame(geometry=[CUAD_4326_A], crs=4326)
    out = gc.anadir_metricas(gdf)
    fila = out.iloc[0]
    assert fila["area_m2"] > 0
    assert fila["perim_m"] > 0
    assert fila["area_ha"] == pytest.approx(fila["area_m2"] / 10_000, rel=1e-6)
    assert fila["n_vertices"] == 5
    assert isinstance(fila["lados_m"], list) and len(fila["lados_m"]) == 4
    assert fila["nombre"] == "Entidad 1"


def test_anadir_metricas_respeta_nombre_existente():
    gdf = gpd.GeoDataFrame({"nombre": ["Lote 7"]},
                           geometry=[CUAD_4326_A], crs=4326)
    out = gc.anadir_metricas(gdf)
    assert out.iloc[0]["nombre"] == "Lote 7"


# lectura
def test_leer_archivo_geojson(tmp_path):
    ruta = tmp_path / "capa.geojson"
    gpd.GeoDataFrame({"n": [1]}, geometry=[CUAD_4326_A], crs=4326) \
        .to_file(ruta, driver="GeoJSON")
    gdf = gc._leer_archivo(str(ruta))
    assert len(gdf) == 1


def test_leer_archivo_zip_shapefile(tmp_path):
    import zipfile
    gpd.GeoDataFrame({"n": [1]}, geometry=[CUAD_4326_A], crs=4326) \
        .to_file(tmp_path / "capa.shp")
    zpath = tmp_path / "capa.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for f in tmp_path.glob("capa.*"):
            if f.suffix != ".zip":
                z.write(f, f.name)
    gdf = gc._leer_archivo(str(zpath))
    assert len(gdf) == 1


def test_cargar_capa_a_4326_reproyecta(tmp_path):
    ruta = tmp_path / "capa_utm.geojson"
    gpd.GeoDataFrame({"n": [1]}, geometry=[CUAD_UTM], crs=32718) \
        .to_file(ruta, driver="GeoJSON")
    out = gc.cargar_capa_a_4326(str(ruta))
    assert out.crs.to_epsg() == 4326
    assert out.iloc[0]["area_m2"] == pytest.approx(10_000, rel=0.01)


def test_cargar_capa_a_4326_asigna_crs_si_falta(tmp_path):
    # Shapefile sin .prj → gdf.crs None → se asigna el datum+zona indicado.
    gpd.GeoDataFrame({"n": [1]}, geometry=[CUAD_UTM], crs=32718) \
        .to_file(tmp_path / "capa.shp")
    (tmp_path / "capa.prj").unlink()
    out = gc.cargar_capa_a_4326(str(tmp_path / "capa.shp"),
                                datum="WGS84", zona="18S")
    assert out.crs.to_epsg() == 4326


# demo
def test_cargar_demo_geojson_falta_archivo(monkeypatch, tmp_path):
    monkeypatch.setattr(gc, "DATOS_DIR", tmp_path)
    with pytest.raises(FileNotFoundError):
        gc.cargar_demo_geojson()


def test_cargar_demo_geojson_ok(monkeypatch, tmp_path):
    (tmp_path / "demo_4326.geojson").write_text('{"a": 1}', encoding="utf-8")
    monkeypatch.setattr(gc, "DATOS_DIR", tmp_path)
    assert json.loads(gc.cargar_demo_geojson()) == {"a": 1}


# ubicación
def test_campo_devuelve_primer_candidato_no_vacio():
    props = {"NOMBDEP": "AYACUCHO", "NOMBPROV": "", "otro": 1}
    assert gc._campo(props, "NOMBDEP") == "AYACUCHO"
    assert gc._campo(props, "NOMBPROV", "otro") == 1
    assert gc._campo(props, "NO_EXISTE") is None


def _distritos_falsos():
    return gpd.GeoDataFrame(
        {"NOMBDEP": ["AYACUCHO"], "NOMBPROV": ["HUAMANGA"],
         "NOMBDIST": ["AYACUCHO"]},
        geometry=[Polygon([(-74.4, -13.4), (-74.0, -13.4),
                           (-74.0, -13.0), (-74.4, -13.0)])], crs=4326)


def test_ubicacion_administrativa_con_distritos(monkeypatch):
    monkeypatch.setattr(gc, "_cargar_distritos_peru", _distritos_falsos)
    feature = {"type": "Feature",
               "geometry": CUAD_4326_A.__geo_interface__}
    res = gc.ubicacion_administrativa(feature)
    assert res["encontrado"] is True
    assert res["departamento"] == "AYACUCHO"
    assert res["provincia"] == "HUAMANGA"
    assert res["distrito"] == "AYACUCHO"
    assert res["distritos"] and res["distritos"][0]["area_m2"] > 0


def test_ubicacion_administrativa_fuera_de_cobertura(monkeypatch):
    monkeypatch.setattr(gc, "_cargar_distritos_peru", _distritos_falsos)
    lejos = Polygon([(10, 50), (10.01, 50), (10.01, 50.01), (10, 50.01)])
    feature = {"geometry": lejos.__geo_interface__}
    res = gc.ubicacion_administrativa(feature)
    assert res == {"encontrado": False, "distritos": []}


def test_ubicacion_administrativa_por_centroide(monkeypatch):
    # Sin intersección de área pero con el centroide dentro de un distrito:
    # se responde por contención del centroide.
    distritos = _distritos_falsos()

    def _sin_overlay(*a, **k):
        import geopandas as gpd
        return gpd.GeoDataFrame(geometry=[], crs=4326)

    monkeypatch.setattr(gc, "_cargar_distritos_peru", lambda: distritos)
    import geopandas as gpd
    monkeypatch.setattr(gpd, "overlay", _sin_overlay)
    feature = {"geometry": CUAD_4326_A.__geo_interface__}
    res = gc.ubicacion_administrativa(feature)
    assert res["encontrado"] is True
    assert res["departamento"] == "AYACUCHO"


def test_cargar_distritos_local(monkeypatch, tmp_path):
    gdf = _distritos_falsos()
    ruta = tmp_path / "peru_distrital_simple.geojson"
    gdf.to_file(ruta, driver="GeoJSON")
    monkeypatch.setattr(gc, "DATOS_DIR", tmp_path)
    monkeypatch.setattr(gc, "_DISTRITOS_CACHE", None)
    out = gc._cargar_distritos_peru()
    assert len(out) == 1
    # segunda llamada usa la caché
    assert gc._cargar_distritos_peru() is out
    monkeypatch.setattr(gc, "_DISTRITOS_CACHE", None)


# solapes
def test_lados_de_anillo():
    lados = gc._lados_de_anillo([(0, 0), (3, 0), (3, 4), (0, 0)])
    assert len(lados) == 3
    assert lados[0] == (1, (0, 0), (3, 0))
    assert lados[2][0] == 3


def test_lados_cerca_de_identifica_lado():
    a = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])
    b = Polygon([(8, 2), (14, 2), (14, 8), (8, 8)])
    inter = a.intersection(b)
    lados = gc._lados_cerca_de(inter, a)
    assert isinstance(lados, list) and lados
    assert all({"lado", "long_solape_m"} <= set(d) for d in lados)


def test_analizar_superposiciones_sin_solape():
    lejos = Polygon([(-74.10, -13.15), (-74.09, -13.15),
                     (-74.09, -13.14), (-74.10, -13.14)])
    feats = [
        {"geometry": g.__geo_interface__, "properties": {"id": i}}
        for i, g in enumerate([CUAD_4326_A, lejos], 1)
    ]
    assert gc.analizar_superposiciones(feats) == []


def test_analizar_superposiciones_resultado_completo():
    feats = [
        {"geometry": CUAD_4326_A.__geo_interface__,
         "properties": {"id": 1, "nombre": "A"}},
        {"geometry": CUAD_4326_B.__geo_interface__,
         "properties": {"id": 2, "nombre": "B"}},
    ]
    res = gc.analizar_superposiciones(feats)
    assert len(res) == 1
    s = res[0]
    assert s["a_indice"] == 1 and s["b_indice"] == 2
    assert s["area_ha"] == pytest.approx(s["area_m2"] / 10_000, rel=1e-3)
    assert s["geometria"] is not None
    assert isinstance(s["a_id"], int)  # serializable (no numpy int64)
    assert json.dumps(s)  # todo el resultado debe ser JSON serializable


def test_geom_solape_4326_error_devuelve_none():
    assert gc._geom_solape_4326(object(), 32718) is None


# rutas
def test_base_recursos_en_desarrollo():
    assert gc._base_recursos().name == "geoportal"


def test_base_recursos_congelado(monkeypatch, tmp_path):
    monkeypatch.setattr(gc.sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(gc.sys, "frozen", True, raising=False)
    base = gc._base_recursos()
    assert str(tmp_path) in str(base)


def test_base_escritura_congelado(monkeypatch, tmp_path):
    exe = tmp_path / "suite.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(gc.sys, "frozen", True, raising=False)
    monkeypatch.setattr(gc.sys, "executable", str(exe))
    assert gc._base_escritura() == tmp_path
