# -*- coding: utf-8 -*-
"""Tests del servidor Flask del Geoportal (geoportal/app.py)."""
from __future__ import annotations

import io
import json
import os
import re

import pytest

from geoportal import app as app_mod
from geoportal import gis_core


def _token_csrf(c):
    """Obtiene el token CSRF real que el servidor entrega en la pagina."""
    pagina = c.get("/").data.decode("utf-8")
    encontrado = re.search(r'name="csrf-token" content="([^"]+)"', pagina)
    return encontrado.group(1) if encontrado else ""


@pytest.fixture()
def client():
    """Cliente de pruebas que reenvia el token CSRF en cada POST,
    igual que hace el front-end del visor."""
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        token = _token_csrf(c)
        post_original = c.post

        def post_con_token(*args, **kwargs):
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRFToken", token)
            return post_original(*args, headers=headers, **kwargs)

        c.post = post_con_token
        yield c


@pytest.fixture()
def client_sin_token():
    """Cliente de pruebas SIN token CSRF, para verificar el rechazo."""
    app_mod.app.config["TESTING"] = True
    with app_mod.app.test_client() as c:
        yield c


def _poligono(coords, props=None):
    return {"type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [coords]},
            "properties": props or {}}


CUAD_A = [[-74.20, -13.15], [-74.19, -13.15], [-74.19, -13.14],
          [-74.20, -13.14], [-74.20, -13.15]]
CUAD_B = [[-74.195, -13.15], [-74.185, -13.15], [-74.185, -13.14],
          [-74.195, -13.14], [-74.195, -13.15]]
CUAD_LEJOS = [[-74.10, -13.15], [-74.09, -13.15], [-74.09, -13.14],
              [-74.10, -13.14], [-74.10, -13.15]]


def _geojson_bytes():
    fc = {"type": "FeatureCollection",
          "features": [_poligono(CUAD_A, {"nombre": "A"})]}
    return json.dumps(fc).encode("utf-8")


# vistas
def test_index_devuelve_visor(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"maplibre" in r.data or b"viewDiv" in r.data


def test_favicon_sin_contenido(client):
    assert client.get("/favicon.ico").status_code == 204


def test_fonts_pbf_inexistente_da_404(client):
    assert client.get("/fonts/Roboto/0-255.pbf").status_code == 404


def test_fonts_pbf_existente_se_sirve(client, tmp_path, monkeypatch):
    carpeta = tmp_path / "fonts" / "Demo"
    carpeta.mkdir(parents=True)
    (carpeta / "0-255.pbf").write_bytes(b"PBFDATA")
    monkeypatch.setattr(app_mod, "FONTS_DIR", tmp_path / "fonts")
    r = client.get("/fonts/Demo/0-255.pbf")
    assert r.status_code == 200
    assert r.data == b"PBFDATA"
    assert r.mimetype == "application/x-protobuf"


def test_cabeceras_de_seguridad(client):
    r = client.get("/api/salud")
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "SAMEORIGIN"


# salud/demo
def test_api_salud(client):
    r = client.get("/api/salud")
    data = r.get_json()
    assert r.status_code == 200 and data["ok"] is True
    assert data["geopandas"] is True
    assert ".shp" in data["formatos"]


def test_api_demo_sin_archivo_da_404(client, monkeypatch):
    monkeypatch.setattr(gis_core, "DATOS_DIR", gis_core.DATOS_DIR / "no_existe")
    r = client.get("/api/demo")
    assert r.status_code == 404
    assert r.get_json()["ok"] is False


def test_api_demo_con_archivo(client, tmp_path, monkeypatch):
    (tmp_path / "demo_4326.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": []}),
        encoding="utf-8")
    monkeypatch.setattr(gis_core, "DATOS_DIR", tmp_path)
    r = client.get("/api/demo")
    assert r.status_code == 200
    assert r.get_json()["type"] == "FeatureCollection"


# cargar
def test_api_cargar_sin_archivos(client):
    r = client.post("/api/cargar", data={})
    assert r.status_code == 400
    assert "No se envió" in r.get_json()["error"]


def test_api_cargar_geojson_ok(client):
    data = {"archivo": (io.BytesIO(_geojson_bytes()), "capa.geojson"),
            "datum": "WGS84", "zona": "18S"}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 200
    fc = r.get_json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 1


def test_api_cargar_datum_invalido_usa_fallback(client):
    data = {"archivo": (io.BytesIO(_geojson_bytes()), "capa.geojson"),
            "datum": "MARTE", "zona": "99Z"}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 200


def test_api_cargar_extension_invalida(client):
    data = {"archivo": (io.BytesIO(b"hola"), "nota.txt")}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 400
    assert "formato válido" in r.get_json()["error"]


def test_api_cargar_shapefile_incompleto(client):
    data = {"archivo": (io.BytesIO(b"\x00" * 10), "capa.shp")}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 400
    assert "Shapefile incompleto" in r.get_json()["error"]


def test_api_cargar_solo_acompanantes(client):
    data = {"archivo": [(io.BytesIO(b"\x00"), "capa.dbf"),
                        (io.BytesIO(b"\x00"), "capa.shx")]}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 400
    assert "también el archivo .shp" in r.get_json()["error"]


def test_api_cargar_archivo_corrupto_da_422(client):
    data = {"archivo": (io.BytesIO(b"no es geojson"), "capa.geojson")}
    r = client.post("/api/cargar", data=data,
                    content_type="multipart/form-data")
    assert r.status_code == 422
    assert "No se pudo leer" in r.get_json()["error"]


def test_api_cargar_shapefile_completo(client, tmp_path):
    import geopandas as gpd
    from shapely.geometry import Polygon
    gdf = gpd.GeoDataFrame({"nombre": ["A"]},
                           geometry=[Polygon(CUAD_A)], crs=4326)
    shp = tmp_path / "capa.shp"
    gdf.to_file(shp)
    files = []
    for ext in (".shp", ".shx", ".dbf", ".prj"):
        p = tmp_path / f"capa{ext}"
        if p.exists():
            files.append((io.BytesIO(p.read_bytes()), p.name))
    r = client.post("/api/cargar", data={"archivo": files},
                    content_type="multipart/form-data")
    assert r.status_code == 200
    assert len(r.get_json()["features"]) == 1


# ubicación
def test_api_ubicacion_sin_feature(client):
    r = client.post("/api/ubicacion", json={})
    assert r.status_code == 400
    assert "Falta el polígono" in r.get_json()["error"]


def test_api_ubicacion_error_analisis(client, monkeypatch):
    def _boom(feature):
        raise ValueError("sin datos de distritos")
    monkeypatch.setattr(app_mod.gis_core, "ubicacion_administrativa", _boom)
    r = client.post("/api/ubicacion",
                    json={"feature": _poligono(CUAD_A)})
    assert r.status_code == 422


def test_api_ubicacion_ok(client, monkeypatch):
    monkeypatch.setattr(app_mod.gis_core, "ubicacion_administrativa",
                        lambda f: {"departamento": "AYACUCHO"})
    r = client.post("/api/ubicacion", json={"feature": _poligono(CUAD_A)})
    assert r.status_code == 200
    assert r.get_json()["departamento"] == "AYACUCHO"


# solapes
def test_api_superposiciones_pocos_poligonos(client):
    r = client.post("/api/superposiciones",
                    json={"features": [_poligono(CUAD_A)]})
    assert r.status_code == 200
    body = r.get_json()
    assert body["superposiciones"] == []
    assert "al menos 2" in body["mensaje"]


def test_api_superposiciones_detecta_solape(client):
    feats = [_poligono(CUAD_A, {"id": 1, "nombre": "A"}),
             _poligono(CUAD_B, {"id": 2, "nombre": "B"}),
             _poligono(CUAD_LEJOS, {"id": 3, "nombre": "C"})]
    r = client.post("/api/superposiciones", json={"features": feats})
    assert r.status_code == 200
    sups = r.get_json()["superposiciones"]
    assert len(sups) == 1
    s = sups[0]
    assert {s["a_nombre"], s["b_nombre"]} == {"A", "B"}
    assert s["area_m2"] > 0 and 0 < s["pct_a"] <= 100


def test_api_superposiciones_datos_invalidos_da_422(client):
    feats = [{"geometry": None}, {"geometry": None}]
    r = client.post("/api/superposiciones", json={"features": feats})
    assert r.status_code == 422


# descargar
def test_api_descargar_inexistente(client):
    assert client.get("/api/descargar/nada.zip").status_code == 404


def test_api_descargar_ok(client, tmp_path, monkeypatch):
    (tmp_path / "salida.txt").write_text("resultado", encoding="utf-8")
    monkeypatch.setattr(app_mod.gis_core, "SALIDA_DIR", tmp_path)
    r = client.get("/api/descargar/salida.txt")
    assert r.status_code == 200
    assert r.data == b"resultado"


# helpers
def test_params_crs_validos_e_invalidos():
    assert app_mod._params_crs({"datum": "psad56", "zona": "17s"}) == \
        ("PSAD56", "17S")
    assert app_mod._params_crs({}) == ("WGS84", "18S")
    assert app_mod._params_crs({"datum": "X", "zona": "99"}) == \
        ("WGS84", "18S")


def test_validar_shapefile_sin_shp_no_falla():
    app_mod._validar_shapefile({".geojson"})  # no lanza


def test_recurso_en_desarrollo_apunta_a_geoportal():
    ruta = app_mod.recurso("templates")
    assert ruta.name == "templates"
    assert ruta.exists()


def test_recurso_en_modo_congelado(tmp_path, monkeypatch):
    # Simula PyInstaller: recurso dentro de _MEIPASS/geoportal/
    (tmp_path / "geoportal" / "templates").mkdir(parents=True)
    monkeypatch.setattr(app_mod.sys, "_MEIPASS", str(tmp_path),
                        raising=False)
    ruta = app_mod.recurso("templates")
    assert str(tmp_path) in str(ruta)
    # respaldo a la raíz cuando el prefijo geoportal/ no existe
    ruta2 = app_mod.recurso("otro")
    assert ruta2 == tmp_path / "otro"


def test_error_500_devuelve_diagnostico():
    class ErrFalso(Exception):
        pass
    err = ErrFalso("prueba")
    err.original_exception = ValueError("causa raíz")
    with app_mod.app.test_request_context("/api/x"):
        cuerpo, codigo = app_mod._error_interno(err)
    assert codigo == 500
    assert "error interno" in cuerpo.lower()
    assert "ValueError" in cuerpo


def test_abrir_navegador_programa_timer(monkeypatch):
    llamadas = []
    monkeypatch.setattr(app_mod.webbrowser, "open",
                        lambda url: llamadas.append(url))

    class TimerInmediato:
        def __init__(self, delay, fn):
            self.fn = fn

        def start(self):
            self.fn()

    monkeypatch.setattr(app_mod, "Timer", TimerInmediato)
    app_mod.abrir_navegador("http://127.0.0.1:5000")
    assert llamadas == ["http://127.0.0.1:5000"]


def test_crear_app_devuelve_instancia():
    assert app_mod.crear_app() is app_mod.app


# seguridad CSRF
def test_post_sin_token_csrf_es_rechazado(client_sin_token):
    r = client_sin_token.post("/api/ubicacion", json={})
    assert r.status_code == 400


def test_post_con_token_csrf_es_aceptado(client):
    r = client.post("/api/ubicacion", json={})
    datos = r.get_json()
    assert r.status_code == 400 and datos["ok"] is False
    assert "feature" in datos["error"]


def test_pagina_entrega_token_csrf(client):
    pagina = client.get("/").data.decode("utf-8")
    assert 'name="csrf-token"' in pagina


def test_cabeceras_endurecidas_adicionales(client):
    r = client.get("/api/salud")
    assert r.headers.get("Referrer-Policy") == "same-origin"
    assert "geolocation=()" in r.headers.get("Permissions-Policy", "")


def test_generar_clave_secreta_es_aleatoria_y_larga():
    from geoportal import seguridad
    a = seguridad.generar_clave_secreta()
    b = seguridad.generar_clave_secreta()
    assert a != b and len(a) == 64
    int(a, 16)
