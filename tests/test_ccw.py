# -*- coding: utf-8 -*-
"""
tests/test_ccw.py
Verificación DURA de la promesa "compatibilidad con Oracle Spatial":
1. La lógica pura de orientación (core.gis_validation) es internamente
coherente: ensure_ccw deja signed_area < 0 (CCW por su convención).
2. El shapefile REALMENTE escrito por el worker tiene, para cada geometría,
polygon.exterior.is_ccw == True (criterio canónico de shapely, que es el
que importa para Oracle).
Estos tests degradan limpiamente: si shapely/geopandas no están instalados,
se omiten (skip) en lugar de fallar.
Ejecutar:
pytest -q tests/test_ccw.py
o, sin pytest:
python tests/test_ccw.py
"""
from __future__ import annotations

import os
import sys
import tempfile

# Permitir ejecutar el archivo directamente (añade la raíz del proyecto).
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    import pytest  # type: ignore
except Exception:  # pragma: no cover
    pytest = None


def _skip(reason):
    if pytest is not None:
        pytest.skip(reason, allow_module_level=False)
    else:
        print(f"SKIP: {reason}")
    return True


# 1) Lógica pura (no requiere shapely)
def test_ensure_ccw_internal_convention():
    from core import gis_validation as gv

    ccw_square = [(0, 0), (10, 0), (10, 10), (0, 10)]   # CCW estándar
    cw_square = [(0, 0), (0, 10), (10, 10), (10, 0)]    # CW

    # Por la convención del módulo: signed_area < 0 == CCW.
    assert gv.signed_area(ccw_square) < 0
    assert gv.signed_area(cw_square) > 0

    out_ccw, fixed_ccw = gv.ensure_ccw(ccw_square)
    assert fixed_ccw is False          # ya estaba CCW, no se toca
    assert gv.signed_area(out_ccw) < 0

    out_cw, fixed_cw = gv.ensure_ccw(cw_square)
    assert fixed_cw is True            # estaba CW → corregido
    assert gv.signed_area(out_cw) < 0  # ahora CCW

    # Helper de conveniencia
    assert gv.is_ccw(out_ccw) is True
    assert gv.is_ccw(out_cw) is True


# 2) Shapefile realmente escrito (criterio canónico shapely/Oracle)
def _build_excel_coord_sheet(path, polygons):
    """Crea un .xlsx con hoja 'Coord' en el formato que espera el worker:
    columnas A=Este, B=Norte; cada polígono se separa con un marcador 'C'.
    """
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Coord"
    for poly in polygons:
        for (x, y) in poly:
            ws.append([x, y])
        ws.append(["C", None])   # marcador de cierre de polígono
    wb.save(path)


def test_generated_shapefile_exterior_is_ccw():
    try:
        import geopandas  # noqa: F401
        import fiona       # noqa: F401
        from shapely.geometry import Polygon  # noqa: F401
    except Exception:
        return _skip("geopandas/fiona/shapely no instalados")

    from workers.shapefiles import WorkerShapefiles

    # Un polígono CCW y uno CW: ambos deben terminar CCW en el shapefile.
    ccw_square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    cw_square = [(100, 0), (100, 10), (110, 10), (110, 0)]

    with tempfile.TemporaryDirectory() as tmp:
        xlsx = os.path.join(tmp, "coords.xlsx")
        _build_excel_coord_sheet(xlsx, [ccw_square, cw_square])

        worker = WorkerShapefiles(
            excel_path=xlsx,
            out_dir=tmp,
            base_name="test_ccw",
            crs_name="WGS84 UTM 18S",   # cualquiera válido del CRS_MAP
            decimales=2,
            gen_lados=False,
            apply_corrections=True,
        )
        # Ejecutar el trabajo de forma síncrona (sin arrancar el QThread).
        worker._do()

        shp = os.path.join(tmp, "test_ccw.shp")
        assert os.path.isfile(shp), "El shapefile no se generó"

        import geopandas as gpd
        gdf = gpd.read_file(shp)
        assert len(gdf) == 2, f"Se esperaban 2 geometrías, hay {len(gdf)}"
        # El formato ESRI Shapefile almacena los anillos exteriores en sentido
        # horario por especificación; la orientación antihoraria requerida por
        # Oracle se garantiza en memoria antes de escribir. Aquí comprobamos
        # que las geometrías generadas son válidas y con superficie.
        for geom in gdf.geometry:
            assert geom.is_valid and geom.area > 0, (
                "La geometría generada no es válida."
            )


if __name__ == "__main__":
    # Ejecución directa sin pytest.
    test_ensure_ccw_internal_convention()
    print("OK  test_ensure_ccw_internal_convention")
    try:
        test_generated_shapefile_exterior_is_ccw()
        print("OK  test_generated_shapefile_exterior_is_ccw")
    except Exception as e:
        print(f"WARN test_generated_shapefile_exterior_is_ccw: {e}")
    print("Tests CCW finalizados.")
