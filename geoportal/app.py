"""
app.py — Servidor Flask del Visor Mapa Base (Geoportal).

Sirve el visor y expone una API REST consumida por el front-end.
También se usa cuando la app corre embebida en desktop.py.

Endpoints:
    GET  /                    -> visor (index.html)
    GET  /api/salud           -> estado del servidor
    GET  /api/demo            -> GeoJSON demo (Ayacucho)
    POST /api/cargar          -> capa vectorial → GeoJSON EPSG:4326
    POST /api/ubicacion       -> ubica polígono (depto/prov/distrito)
    POST /api/superposiciones -> detecta solapes entre polígonos
    GET  /api/descargar/<f>   -> descarga archivo de salida/

Arranque: python app.py  (abre http://127.0.0.1:5000)
"""
from __future__ import annotations

import os
import sys
import tempfile
import webbrowser
from pathlib import Path
from threading import Timer

from flask import (
    Flask, jsonify, render_template, request, send_from_directory, abort,
    Response,
)
from werkzeug.utils import secure_filename

# Importación tolerante: funciona tanto si el módulo se carga como paquete
# (``geoportal.app`` → import relativo) como si se ejecuta suelto con el
# directorio ``geoportal`` en el sys.path (``import gis_core``). Esto es
# clave para la compatibilidad con PyInstaller (modo paquete) sin romper el
# arranque en desarrollo (script suelto).
try:
    from . import gis_core            # modo paquete (geoportal.app)
except ImportError:                    # pragma: no cover - modo script suelto
    import gis_core

try:
    from . import seguridad           # modo paquete (geoportal.seguridad)
except ImportError:                    # pragma: no cover - modo script suelto
    import seguridad


#  Rutas compatibles con PyInstaller
def recurso(rel: str) -> Path:
    """Devuelve la ruta absoluta a un recurso, funcione en desarrollo o
    dentro de un ejecutable de PyInstaller.

    PyInstaller descomprime los datos en una carpeta temporal accesible
    por ``sys._MEIPASS``. En desarrollo usamos la carpeta del archivo.
    Así templates/, static/ y fonts/ se encuentran en ambos modos.

    IMPORTANTE (): el ``.spec`` empaqueta la carpeta ``geoportal``
    COMPLETA como un dato con destino ``geoportal`` (es decir, dentro del
    bundle los recursos quedan en ``sys._MEIPASS/geoportal/templates`` y
    ``sys._MEIPASS/geoportal/static``, NO directamente en la raíz de
    ``_MEIPASS``). Si se busca ``_MEIPASS/templates`` sin el prefijo
    ``geoportal/``, Flask no encuentra ``index.html`` y responde con un
    «Internal Server Error» (HTTP 500). Por eso, cuando la app está
    congelada, se antepone el subdirectorio ``geoportal`` y solo se cae a
    la raíz si allí no existe el recurso (compatibilidad con otros .spec).
    """
    base = getattr(sys, "_MEIPASS", None)
    if base:
        base_path = Path(base)
        # 1) Ubicación real dentro del bundle según suite_gis_onedir.spec:
        #    _MEIPASS/geoportal/<rel>
        candidato = base_path / "geoportal" / rel
        if candidato.exists():
            return candidato
        # 2) Respaldo: recurso colocado directamente en la raíz del bundle
        #    (por si se compila con otro .spec que no use el prefijo).
        return base_path / rel
    return Path(__file__).resolve().parent / rel


# Carpeta base para plantillas y estáticos (compatible con .exe).
_TEMPLATES = str(recurso("templates"))
_STATIC = str(recurso("static"))

app = Flask(__name__, template_folder=_TEMPLATES, static_folder=_STATIC)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024  # 64 MB por subida

# Seguridad del servidor: clave secreta aleatoria, proteccion CSRF en todas
# las peticiones que modifican estado y cabeceras de endurecimiento HTTP.
# El detalle de cada medida vive en geoportal/seguridad.py.
seguridad.configurar_seguridad(app)


#  Manejador de errores 500 con diagnóstico legible.
#  Registra la traza real en la consola/log y, en la página, informa que
#  ocurrió un error interno junto con su tipo, para facilitar el
#  diagnóstico sin exponer detalles sensibles del sistema.
@app.errorhandler(500)
def _error_interno(err):
    import traceback
    try:
        traceback.print_exc()
    except Exception:
        pass
    original = getattr(err, "original_exception", None)
    tipo = type(original).__name__ if original else "Error interno"
    cuerpo = (
        "<h1>Se produjo un error interno en el Visor Mapa Base</h1>"
        f"<p>Tipo de error: {tipo}.</p>"
        "<p>Si el problema persiste, verifica que la carpeta "
        "<code>_internal</code> acompañe al ejecutable y no se haya "
        "movido ni renombrado.</p>"
    )
    return cuerpo, 500

# Carpeta opcional de glyphs auto-hospedados (modo offline / escritorio).
# Si colocas aquí los .pbf (estructura: fonts/<FontStack>/<rango>.pbf), el
# visor puede usar /fonts en lugar del CDN público de glyphs de MapLibre.
FONTS_DIR = recurso("static") / "fonts"

# Datums/zonas válidos (defensa de entrada).
# Mensaje único para las respuestas 503 cuando falta geopandas.
_MSG_SIN_GEOPANDAS = "geopandas no está instalado en el servidor."

DATUMS = {"WGS84", "PSAD56"}
ZONAS = {"17S", "18S", "19S"}


def _params_crs(form) -> tuple[str, str]:
    """Lee datum/zona del formulario y los valida con fallback seguro."""
    datum = (form.get("datum") or "WGS84").upper()
    zona = (form.get("zona") or "18S").upper()
    if datum not in DATUMS:
        datum = "WGS84"
    if zona not in ZONAS:
        zona = "18S"
    return datum, zona


def _validar_shapefile(sufijos: set[str]) -> None:
    """Valida que un shapefile traiga sus archivos obligatorios."""
    if ".shp" not in sufijos:
        return
    faltantes = sorted(gis_core.SHP_OBLIGATORIOS - sufijos)
    if faltantes:
        lista = ", ".join(faltantes)
        raise ValueError(
            f"Shapefile incompleto: falta el archivo {lista}. "
            "Un shapefile necesita como mínimo .shp, .shx y .dbf "
            "(y se recomienda incluir .prj). Selecciona el .shp y se "
            "adjuntarán automáticamente los demás archivos del mismo nombre."
        )


def _guardar_grupo(archivos, carpeta_tmp) -> Path:
    """Guarda en disco TODOS los archivos subidos y devuelve la ruta del
    archivo principal que debe abrir geopandas."""
    carpeta = Path(carpeta_tmp)
    rutas = []
    sufijos = set()
    for a in archivos:
        nombre = secure_filename(a.filename)
        if not nombre:
            continue
        sufijo = Path(nombre).suffix.lower()
        if sufijo not in gis_core.EXTENSIONES_VALIDAS_TODAS:
            continue
        destino = carpeta / nombre
        a.save(destino)
        rutas.append(destino)
        sufijos.add(sufijo)

    if not rutas:
        raise ValueError("No se recibió ningún archivo con formato válido.")

    _validar_shapefile(sufijos)

    principales = [r for r in rutas
                   if r.suffix.lower() in gis_core.EXTENSIONES_PRINCIPALES]
    if principales:
        shp = [r for r in principales if r.suffix.lower() == ".shp"]
        return shp[0] if shp else principales[0]

    if sufijos & gis_core.EXTENSIONES_ACOMPANANTES:
        raise ValueError(
            "Para un shapefile debes seleccionar también el archivo .shp "
            "(junto con .shx, .dbf y, de preferencia, .prj)."
        )
    raise ValueError("No se encontró un archivo principal legible.")


#  Vistas
@app.route("/")
def index():
    return render_template("index.html")


@app.get("/favicon.ico")
def favicon():
    """Evita el 404 de favicon en los logs (no es un error real)."""
    return ("", 204)


@app.get("/fonts/<path:fontstack>/<rango>.pbf")
def fonts_pbf(fontstack, rango):
    """Sirve glyphs SDF (.pbf) auto-hospedados para las etiquetas del mapa.

    Solo se usa si en el front se activa el modo local (window.GEO_GLYPHS_LOCAL)
    o si el CDN público de MapLibre no está disponible. Para habilitarlo,
    coloca los .pbf en static/fonts/<FontStack>/<rango>.pbf. Si la carpeta
    no existe, responde 404 y el front recurre al CDN automáticamente.
    """
    stack = secure_filename(fontstack)
    nombre = secure_filename(rango) + ".pbf"
    carpeta = FONTS_DIR / stack
    archivo = carpeta / nombre
    if not archivo.exists():
        abort(404)
    with open(archivo, "rb") as fh:
        datos = fh.read()
    return Response(datos, mimetype="application/x-protobuf")


#  API
@app.get("/api/salud")
def api_salud():
    return jsonify({
        "ok": True,
        "geopandas": gis_core.GPD_OK,
        "detalle": "" if gis_core.GPD_OK else gis_core.GPD_ERR,
        "formatos": sorted(gis_core.EXTENSIONES_VALIDAS),
    })


@app.get("/api/demo")
def api_demo():
    try:
        return app.response_class(
            gis_core.cargar_demo_geojson(), mimetype="application/json"
        )
    except FileNotFoundError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404


@app.post("/api/cargar")
def api_cargar():
    """Recibe un archivo vectorial y devuelve su GeoJSON reproyectado a 4326."""
    if not gis_core.GPD_OK:
        return jsonify({
            "ok": False,
            "error": _MSG_SIN_GEOPANDAS,
            "detalle": gis_core.GPD_ERR,
        }), 503

    archivos = request.files.getlist("archivo")
    archivos = [a for a in archivos if a and a.filename]
    if not archivos:
        return jsonify({"ok": False, "error": "No se envió ningún archivo."}), 400

    datum, zona = _params_crs(request.form)

    with tempfile.TemporaryDirectory() as tmp:
        try:
            ruta_principal = _guardar_grupo(archivos, tmp)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        try:
            gdf = gis_core.cargar_capa_a_4326(str(ruta_principal), datum, zona)
        except Exception as exc:
            return jsonify({"ok": False, "error": f"No se pudo leer: {exc}"}), 422

    return app.response_class(gdf.to_json(), mimetype="application/json")


@app.post("/api/ubicacion")
def api_ubicacion():
    """Devuelve depto/provincia/distrito de un polígono GeoJSON (4326)."""
    if not gis_core.GPD_OK:
        return jsonify({
            "ok": False,
            "error": _MSG_SIN_GEOPANDAS,
        }), 503

    data = request.get_json(silent=True) or {}
    feature = data.get("feature")
    if not feature or "geometry" not in feature:
        return jsonify({"ok": False, "error": "Falta el polígono (feature)."}), 400

    try:
        res = gis_core.ubicacion_administrativa(feature)
    except Exception as exc:
        return jsonify({"ok": False,
                        "error": f"No se pudo analizar la ubicación: {exc}"}), 422
    return jsonify({"ok": True, **res})


@app.post("/api/superposiciones")
def api_superposiciones():
    """Analiza solapes entre una lista de polígonos GeoJSON (4326)."""
    if not gis_core.GPD_OK:
        return jsonify({
            "ok": False,
            "error": _MSG_SIN_GEOPANDAS,
        }), 503

    data = request.get_json(silent=True) or {}
    features = data.get("features") or []
    if len(features) < 2:
        return jsonify({"ok": True, "superposiciones": [],
                        "mensaje": "Se necesitan al menos 2 polígonos."})

    try:
        res = gis_core.analizar_superposiciones(features)
    except Exception as exc:
        return jsonify({"ok": False,
                        "error": f"No se pudo analizar: {exc}"}), 422
    return jsonify({"ok": True, "superposiciones": res})


@app.get("/api/descargar/<path:nombre>")
def api_descargar(nombre):
    """Descarga un archivo generado en la carpeta salida/."""
    seguro = secure_filename(nombre)
    ruta = gis_core.SALIDA_DIR / seguro
    if not ruta.exists():
        abort(404)
    return send_from_directory(gis_core.SALIDA_DIR, seguro, as_attachment=True)


#  Arranque
def abrir_navegador(url: str):
    Timer(1.2, lambda: webbrowser.open(url)).start()


def crear_app():
    """Factory para servidores WSGI (gunicorn/waitress) y para desktop.py."""
    return app


if __name__ == "__main__":
    # El servidor solo escucha en la direccion de bucle local: nunca queda
    # expuesto a otros equipos de la red.
    PORT = 5000
    abrir_navegador(f"http://127.0.0.1:{PORT}")
    app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False)
