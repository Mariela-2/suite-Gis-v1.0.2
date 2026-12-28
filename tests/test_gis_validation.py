# -*- coding: utf-8 -*-
"""
Tests de la logica pura de validacion y correccion de poligonos
(core/gis_validation.py). Cubre algebra de anillos, orientacion,
deteccion de duplicados, superposiciones y el validador completo.
"""
from __future__ import annotations

import math

import pytest

from core import gis_validation as gv


# Geometrias de apoyo
CCW_SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10)]      # antihorario estandar
CW_SQUARE = [(0, 0), (0, 10), (10, 10), (10, 0)]       # horario
TRIANGLE = [(0, 0), (4, 0), (0, 3)]


def test_oracle_sdo_tolerance_valores_conocidos():
    assert gv.oracle_sdo_tolerance(0) == pytest.approx(0.5)
    assert gv.oracle_sdo_tolerance(4) == pytest.approx(5e-05)
    assert gv.oracle_sdo_tolerance(5) == pytest.approx(5e-06)


def test_oracle_sdo_tolerance_negativos_se_ajustan_a_cero():
    assert gv.oracle_sdo_tolerance(-3) == pytest.approx(0.5)


def test_snap_ring_to_decimals_redondea_cada_vertice():
    ring = [(1.234567, 2.345678), (3.111111, 4.999999)]
    out = gv.snap_ring_to_decimals(ring, 2)
    assert out == [(1.23, 2.35), (3.11, 5.0)]


def test_snap_ring_to_decimals_decimales_negativos():
    out = gv.snap_ring_to_decimals([(12.0, 34.0)], -1)
    assert out == [(12.0, 34.0)]


def test_poly_letter_secuencia():
    assert gv._poly_letter(1) == "A"
    assert gv._poly_letter(26) == "Z"
    assert gv._poly_letter(27) == "AA"
    assert gv._poly_letter(28) == "AB"


def test_dist_pitagoras():
    assert gv._dist((0, 0), (3, 4)) == pytest.approx(5.0)


def test_strip_closing_point_quita_cierre_repetido():
    closed = CCW_SQUARE + [CCW_SQUARE[0]]
    assert gv._strip_closing_point(closed) == CCW_SQUARE


def test_strip_closing_point_sin_cierre_no_altera():
    assert gv._strip_closing_point(CCW_SQUARE) == CCW_SQUARE


def test_remove_consecutive_duplicates_detecta_repetidos():
    pts = [(0, 0), (0, 0), (10, 0), (10, 10), (0, 10)]
    clean, removed = gv.remove_consecutive_duplicates(pts)
    assert clean == CCW_SQUARE
    assert removed == [1]


def test_remove_consecutive_duplicates_cierre_igual_al_inicio():
    pts = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    clean, removed = gv.remove_consecutive_duplicates(pts)
    # El punto de cierre repetido se descarta antes de comparar, de modo que
    # la lista limpia es el cuadrado sin cierre y no se reporta ninguna
    # posicion como duplicada.
    assert clean == CCW_SQUARE
    assert removed == []


def test_remove_consecutive_duplicates_lista_minima():
    clean, removed = gv.remove_consecutive_duplicates([(1, 1)])
    assert clean == [(1, 1)]
    assert removed == []


def test_signed_area_signo_por_convencion():
    # Convencion del modulo: <0 == CCW, >0 == CW.
    assert gv.signed_area(CCW_SQUARE) < 0
    assert gv.signed_area(CW_SQUARE) > 0


def test_signed_area_menos_de_tres_vertices_es_cero():
    assert gv.signed_area([(0, 0), (1, 1)]) == 0.0


def test_ensure_ccw_corrige_horario():
    out, fixed = gv.ensure_ccw(CW_SQUARE)
    assert fixed is True
    assert gv.signed_area(out) < 0


def test_ensure_ccw_no_toca_antihorario():
    out, fixed = gv.ensure_ccw(CCW_SQUARE)
    assert fixed is False
    assert out == CCW_SQUARE


def test_ensure_ccw_degenerado():
    out, fixed = gv.ensure_ccw([(0, 0), (1, 1)])
    assert fixed is False


def test_is_ccw():
    assert gv.is_ccw(CCW_SQUARE) is True
    assert gv.is_ccw(CW_SQUARE) is False
    assert gv.is_ccw([(0, 0), (1, 1)]) is False


def test_polygon_area_perimeter_cuadrado():
    area, perim = gv.polygon_area_perimeter(CCW_SQUARE)
    assert area == pytest.approx(100.0)
    assert perim == pytest.approx(40.0)


def test_polygon_area_perimeter_degenerado():
    assert gv.polygon_area_perimeter([(0, 0), (1, 1)]) == (0.0, 0.0)


def test_centroid_cuadrado():
    cx, cy = gv.centroid(CCW_SQUARE)
    assert cx == pytest.approx(5.0)
    assert cy == pytest.approx(5.0)


def test_centroid_vacio():
    assert gv.centroid([]) == (0.0, 0.0)


def test_centroid_dos_puntos_promedia():
    cx, cy = gv.centroid([(0, 0), (4, 0)])
    assert (cx, cy) == pytest.approx((2.0, 0.0))


def test_centroid_colineal_cae_a_promedio():
    cx, cy = gv.centroid([(0, 0), (1, 0), (2, 0)])
    assert cy == pytest.approx(0.0)


def test_bounding_box():
    assert gv.bounding_box(CCW_SQUARE) == (0, 0, 10, 10)


def test_bounding_box_vacio():
    assert gv.bounding_box([]) == (0.0, 0.0, 0.0, 0.0)


def test_compactness_circulo_aproximado():
    # Un poligono regular con muchos lados se acerca a 1.
    n = 200
    r = 5.0
    ring = [(r * math.cos(2 * math.pi * i / n),
             r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    area, perim = gv.polygon_area_perimeter(ring)
    assert gv.compactness(area, perim) == pytest.approx(1.0, abs=0.01)


def test_compactness_perimetro_cero():
    assert gv.compactness(10.0, 0.0) == 0.0


def test_n_distinct_vertices():
    pts = [(0, 0), (0, 0), (10, 0), (10, 10)]
    assert gv.n_distinct_vertices(pts) == 3


def test_to_wkt_valido():
    wkt = gv.to_wkt(CCW_SQUARE)
    assert wkt.startswith("POLYGON")


def test_to_wkt_degenerado():
    assert gv.to_wkt([(0, 0), (1, 1)]) == "POLYGON EMPTY"


def test_check_and_fix_self_intersection_valido():
    pts, had, fixed, reason = gv.check_and_fix_self_intersection(CCW_SQUARE)
    assert had is False
    assert fixed is False
    assert reason is None


def test_check_and_fix_self_intersection_lazo():
    # Un "moño" clasico (bowtie) que se auto-intersecta.
    bowtie = [(0, 0), (10, 10), (10, 0), (0, 10)]
    pts, had, fixed, reason = gv.check_and_fix_self_intersection(bowtie)
    assert had is True


def test_detect_overlaps_solapados():
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5, 5), (15, 5), (15, 15), (5, 15)]
    overlaps = gv.detect_overlaps([a, b])
    assert 1 in overlaps and 2 in overlaps
    assert overlaps[1][2] == pytest.approx(25.0, abs=0.1)


def test_detect_overlaps_separados():
    a = [(0, 0), (1, 0), (1, 1), (0, 1)]
    b = [(100, 100), (101, 100), (101, 101), (100, 101)]
    assert gv.detect_overlaps([a, b]) == {}


def test_detect_overlaps_excluye_indices():
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5, 5), (15, 5), (15, 15), (5, 15)]
    overlaps = gv.detect_overlaps([a, b], excluded_indices={0})
    assert overlaps == {}


def test_detect_overlaps_un_solo_anillo():
    assert gv.detect_overlaps([CCW_SQUARE]) == {}


def test_validate_polygons_limpio():
    finals, results = gv.validate_polygons([CCW_SQUARE])
    assert len(results) == 1
    r = results[0]
    assert r["valid_final"] is True
    assert r["letter"] == "A"
    assert r["area"] == pytest.approx(100.0)
    assert r["n_vertices_final"] == 4


def test_validate_polygons_corrige_orientacion():
    finals, results = gv.validate_polygons([CW_SQUARE])
    assert results[0]["orientation_fixed"] is True
    assert results[0]["valid_final"] is True


def test_validate_polygons_degenerado():
    finals, results = gv.validate_polygons([[(0, 0), (1, 1)]])
    assert results[0]["degenerate"] is True
    assert results[0]["valid_final"] is False


def test_validate_polygons_con_duplicados():
    pts = [(0, 0), (0, 0), (10, 0), (10, 10), (0, 10)]
    finals, results = gv.validate_polygons([pts])
    assert results[0]["duplicates_removed"] >= 1
    assert results[0]["valid_final"] is True


def test_validate_polygons_detecta_superposicion():
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5, 5), (15, 5), (15, 15), (5, 15)]
    finals, results = gv.validate_polygons([a, b])
    assert results[0]["overlap_with"] == [2]
    assert results[1]["overlap_with"] == [1]


def test_validate_polygons_skip_overlap_with_first():
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5, 5), (15, 5), (15, 15), (5, 15)]
    finals, results = gv.validate_polygons(
        [a, b], skip_overlap_with_first=True)
    assert results[0]["overlap_with"] == []


def test_validate_polygons_excel_rows_start():
    finals, results = gv.validate_polygons(
        [CCW_SQUARE], excel_rows_start=[42])
    assert results[0]["excel_row"] == 42


def test_validate_polygons_sin_correcciones():
    finals, results = gv.validate_polygons(
        [CW_SQUARE], apply_corrections=False)
    # Reporta la correccion pero no altera la geometria devuelta.
    assert results[0]["orientation_fixed"] is True


def test_validate_polygons_wkt_presente():
    finals, results = gv.validate_polygons([CCW_SQUARE])
    assert results[0]["geometry_wkt"].startswith("POLYGON")


def test_validate_polygons_coord_decimals():
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5.000001, 5), (15, 5), (15, 15), (5, 15)]
    finals, results = gv.validate_polygons([a, b], coord_decimals=3)
    assert results[0]["overlap_with"] == [2]


def test_to_wkt_sin_shapely(monkeypatch):
    # Fuerza la rama de construccion manual del WKT (sin shapely).
    monkeypatch.setattr(gv, "_HAS_SHAPELY", False)
    wkt = gv.to_wkt(CCW_SQUARE)
    assert wkt.startswith("POLYGON ((")
    assert wkt.count(",") == 4  # 5 vertices cerrando el anillo


def test_check_self_intersection_sin_shapely(monkeypatch):
    monkeypatch.setattr(gv, "_HAS_SHAPELY", False)
    pts, had, fixed, reason = gv.check_and_fix_self_intersection(CCW_SQUARE)
    assert had is False and fixed is False


def test_detect_overlaps_sin_shapely(monkeypatch):
    monkeypatch.setattr(gv, "_HAS_SHAPELY", False)
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]
    b = [(5, 5), (15, 5), (15, 15), (5, 15)]
    assert gv.detect_overlaps([a, b]) == {}


def test_validate_polygons_corrige_autointerseccion():
    # Un "mono" (bowtie) se detecta y corrige con buffer(0).
    bowtie = [(0, 0), (10, 10), (10, 0), (0, 10)]
    finals, results = gv.validate_polygons([bowtie])
    r = results[0]
    assert r["self_intersection"] is True


def test_validate_polygons_area_nula_colineal():
    # Tres vertices distintos pero colineales: area nula -> degenerado por area.
    colineal = [(0, 0), (5, 0), (10, 0)]
    finals, results = gv.validate_polygons([colineal])
    r = results[0]
    assert r["valid_final"] is False
