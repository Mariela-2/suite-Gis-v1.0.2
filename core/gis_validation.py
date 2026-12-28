# -*- coding: utf-8 -*-
"""
core/gis_validation.py
Lógica PURA de validación y corrección de geometrías de polígonos.

No depende de PySide6 ni de matplotlib; solo de shapely (opcionalmente).
Permite reutilizarla desde el worker, desde el panel y desde tests.

Si shapely no está disponible, las funciones que lo necesitan degradan
limpiamente; las funciones de álgebra pura siguen funcionando sin dependencias.

Estructura del dict de resultado por polígono (compatible con la señal
`validation_result` del worker):

    {
        "polygon_index": int,        # 1-based
        "letter": str,               # A, B, C, ...
        "excel_row": int,            # fila aproximada en el Excel (con offset)
        "duplicates_removed": int,
        "duplicate_positions": list[int],
        "orientation_fixed": bool,
        "self_intersection": bool,
        "self_intersection_fixed": bool,
        "overlap_with": list[int],   # índices (1-based) de otros polígonos
        "overlap_areas": dict[int, float],
        "degenerate": bool,          # menos de 3 vértices distintos / área 0
        "valid_final": bool,
        "n_vertices_final": int,
        "area": float,
        "perimeter": float,
        "geometry_wkt": str,         # WKT de la geometría final
        "messages": list[(nivel, texto)],   # nivel ∈ {"ok","warn","err","info"}
    }
"""

from __future__ import annotations

import math
from typing import List, Tuple, Optional, Dict, Any

# Dependencia opcional: shapely
try:
    from shapely.geometry import Polygon, LineString  # noqa: F401
    from shapely.validation import explain_validity     # noqa: F401
    _HAS_SHAPELY = True
except Exception:  # pragma: no cover - entorno sin shapely
    Polygon = None          # type: ignore
    LineString = None       # type: ignore
    explain_validity = None  # type: ignore
    _HAS_SHAPELY = False


# Tolerancia para considerar dos vértices "duplicados" (en metros, coordenadas UTM).
# Reducida a 0.00001 m para detectar solo duplicados prácticamente coincidentes.
DUP_TOLERANCE = 0.00001
OVERLAP_MIN_AREA = 0.0001   # m² — área mínima para reportar superposición

# Precisión para Oracle Spatial:
# SDO_TOLERANCE recomendado = 5 × 10^-(N+1) para N decimales en las coordenadas.
# Con 5 decimales en UTM → SDO_TOLERANCE = 0.000005.
ORACLE_DEFAULT_DECIMALS = 5


def oracle_sdo_tolerance(decimals: int) -> float:
    """
    Devuelve el SDO_TOLERANCE recomendado por Oracle Spatial para coordenadas
    con `decimals` posiciones decimales: 5 × 10^-(decimals+1).

    Ejemplos
    --------
    >>> oracle_sdo_tolerance(0)
    0.5
    >>> oracle_sdo_tolerance(4)
    5e-05
    >>> oracle_sdo_tolerance(5)
    5e-06
    """
    d = max(0, int(decimals))
    return 5.0 * (10.0 ** (-(d + 1)))


def snap_ring_to_decimals(ring: List["Point"], decimals: int) -> List["Point"]:
    """
    Redondea cada vértice de un anillo a `decimals` posiciones decimales.

    Cuantiza la geometría a la misma rejilla de precisión que usará Oracle
    Spatial, evitando falsas superposiciones por ruido de coma flotante.
    """
    d = max(0, int(decimals))
    return [(round(float(x), d), round(float(y), d)) for (x, y) in ring]


Point = Tuple[float, float]


# Helpers de álgebra pura (no requieren shapely)
def _poly_letter(idx: int) -> str:
    """1→A, 2→B, …, 27→AA. Duplicado local para no acoplar con core.utils."""
    letters = []
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _strip_closing_point(pts: List[Point]) -> List[Point]:
    """Devuelve los vértices SIN el punto de cierre repetido (si existe)."""
    if len(pts) >= 2 and _dist(pts[0], pts[-1]) < DUP_TOLERANCE:
        return list(pts[:-1])
    return list(pts)


def remove_consecutive_duplicates(
    pts: List[Point], tol: float = DUP_TOLERANCE
) -> Tuple[List[Point], List[int]]:
    """
    Validación A — elimina vértices duplicados consecutivos.

    Compara cada vértice con el siguiente; si la distancia < tol → duplicado.
    También trata el cierre (último ↔ primero) como consecutivo.

    Devuelve (lista_limpia, posiciones_eliminadas) donde las posiciones son
    índices 0-based dentro de la lista de entrada (sin punto de cierre).
    """
    base = _strip_closing_point(pts)
    if len(base) <= 1:
        return base, []

    cleaned: List[Point] = [base[0]]
    removed_positions: List[int] = []
    for i in range(1, len(base)):
        if _dist(base[i], cleaned[-1]) < tol:
            removed_positions.append(i)
        else:
            cleaned.append(base[i])

    # Cierre: si el último coincide con el primero, eliminar el último.
    if len(cleaned) >= 2 and _dist(cleaned[0], cleaned[-1]) < tol:
        removed_positions.append(len(base) - 1)
        cleaned = cleaned[:-1]

    return cleaned, sorted(set(removed_positions))


def signed_area(pts: List[Point]) -> float:
    """
    Validación B (parte 1) — área con signo (fórmula del trapecio / Gauss).

        área_signo = Σ (x[i+1]-x[i]) * (y[i+1]+y[i]) / 2

    Convención usada aquí (coherente con ``ensure_ccw``):
        > 0  → sentido HORARIO  (clockwise)
        < 0  → sentido ANTIHORARIO (counter-clockwise)

    NOTA: el signo es el opuesto al de la fórmula shoelace clásica (donde >0 = CCW).
    Como ``ensure_ccw`` usa este mismo ``signed_area``, la lógica interna es coherente.
    Para garantía dura frente a Oracle, también se aplica ``shapely.ops.orient``
    en el momento de escribir el shapefile (workers/shapefiles.py).
    """
    base = _strip_closing_point(pts)
    n = len(base)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x1, y1 = base[i]
        x2, y2 = base[(i + 1) % n]
        s += (x2 - x1) * (y2 + y1)
    return s / 2.0


def ensure_ccw(pts: List[Point]) -> Tuple[List[Point], bool]:
    """
    Validación B (parte 2) — corrige orientación a ANTIHORARIO.

    Oracle Spatial requiere anillos exteriores en sentido antihorario.
    Si el área con signo > 0 (horario) → invierte la lista.

    Devuelve (lista, corregido?).
    """
    base = _strip_closing_point(pts)
    if len(base) < 3:
        return base, False
    if signed_area(base) > 0:  # horario → invertir
        return list(reversed(base)), True
    return base, False


def is_ccw(pts: List[Point]) -> bool:
    """Devuelve True si el anillo está en sentido ANTIHORARIO según la
    convención de este módulo (signed_area < 0).

    Para garantía canónica frente a Oracle se usa shapely.ops.orient en el
    worker de shapefiles.
    """
    base = _strip_closing_point(pts)
    if len(base) < 3:
        return False
    return signed_area(base) < 0


def polygon_area_perimeter(pts: List[Point]) -> Tuple[float, float]:
    """Área (valor absoluto) y perímetro de un anillo, sin shapely."""
    base = _strip_closing_point(pts)
    n = len(base)
    if n < 3:
        return 0.0, 0.0
    area = abs(signed_area(base))
    perim = 0.0
    for i in range(n):
        perim += _dist(base[i], base[(i + 1) % n])
    return area, perim


def centroid(pts: List[Point]) -> Point:
    """Centroide geométrico de un anillo (sin shapely)."""
    base = _strip_closing_point(pts)
    n = len(base)
    if n == 0:
        return (0.0, 0.0)
    if n < 3:
        cx = sum(p[0] for p in base) / n
        cy = sum(p[1] for p in base) / n
        return (cx, cy)
    a = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = base[i]
        x1, y1 = base[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    a *= 0.5
    if abs(a) < 1e-12:
        cx = sum(p[0] for p in base) / n
        cy = sum(p[1] for p in base) / n
        return (cx, cy)
    cx /= (6 * a)
    cy /= (6 * a)
    return (cx, cy)


def bounding_box(pts: List[Point]) -> Tuple[float, float, float, float]:
    """(minx, miny, maxx, maxy)."""
    base = _strip_closing_point(pts)
    if not base:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [p[0] for p in base]
    ys = [p[1] for p in base]
    return (min(xs), min(ys), max(xs), max(ys))


def compactness(area: float, perimeter: float) -> float:
    """Índice de compacidad de Polsby-Popper: 4π·A / P²  (1.0 = círculo)."""
    if perimeter <= 0:
        return 0.0
    return (4.0 * math.pi * area) / (perimeter * perimeter)


def n_distinct_vertices(pts: List[Point], tol: float = DUP_TOLERANCE) -> int:
    """Cuenta vértices distintos (descartando casi-duplicados)."""
    base = _strip_closing_point(pts)
    distinct: List[Point] = []
    for p in base:
        if all(_dist(p, q) >= tol for q in distinct):
            distinct.append(p)
    return len(distinct)


# Helpers que usan shapely (auto-intersección, overlaps, WKT)
def to_wkt(pts: List[Point]) -> str:
    """WKT del polígono. Usa shapely si está; si no, lo arma a mano."""
    base = _strip_closing_point(pts)
    if len(base) < 3:
        return "POLYGON EMPTY"
    if _HAS_SHAPELY:
        try:
            ring = list(base) + [base[0]]
            return Polygon(ring).wkt
        except Exception:
            pass
    ring = list(base) + [base[0]]
    coords = ", ".join(f"{x} {y}" for x, y in ring)
    return f"POLYGON (({coords}))"


def check_and_fix_self_intersection(
    pts: List[Point],
) -> Tuple[List[Point], bool, bool, Optional[str]]:
    """
    Validación C — detecta auto-intersecciones y trata de corregirlas.

    Devuelve (pts_corregidos, tenia_interseccion, fue_corregido, motivo).
    Sin shapely → no se puede evaluar (tenia=False, corregido=False).
    """
    base = _strip_closing_point(pts)
    if not _HAS_SHAPELY or len(base) < 3:
        return base, False, False, None
    try:
        poly = Polygon(list(base) + [base[0]])
    except Exception as e:
        return base, False, False, f"No se pudo construir el polígono: {e}"

    if poly.is_simple and poly.is_valid:
        return base, False, False, None

    # Tiene problema. Intentar corrección con buffer(0).
    try:
        fixed = poly.buffer(0)
    except Exception as e:
        return base, True, False, f"buffer(0) falló: {e}"

    if fixed.is_empty:
        return base, True, False, "La corrección produjo geometría vacía."

    geom = fixed
    if geom.geom_type == "MultiPolygon":
        # Quedarse con el polígono de mayor área.
        geom = max(geom.geoms, key=lambda g: g.area)

    if geom.geom_type != "Polygon" or geom.is_empty:
        return base, True, False, "No se obtuvo un polígono simple tras corregir."

    new_pts = [(float(x), float(y)) for x, y in geom.exterior.coords]
    new_pts = _strip_closing_point(new_pts)
    return new_pts, True, True, None


def _build_overlap_polys(rings):
    """Convierte cada anillo en un Polygon shapely reparado (o None)."""
    polys = []
    for r in rings:
        base = _strip_closing_point(r)
        try:
            p = Polygon(list(base) + [base[0]]) if len(base) >= 3 else None
            if p is not None and not p.is_valid:
                p = p.buffer(0)
        except Exception:
            p = None
        polys.append(p)
    return polys


def _overlap_area(pi, pj, min_area: float):
    """Área de superposición real entre dos polígonos, o None si no hay
    superposición relevante (solo bordes que se tocan, geometrías vacías,
    o área menor a la tolerancia)."""
    if pi is None or pj is None or pi.is_empty or pj.is_empty:
        return None
    try:
        if pi.intersects(pj) and not pi.touches(pj):
            inter = pi.intersection(pj)
            area = float(getattr(inter, "area", 0.0))
            if area > min_area:
                return area
    except Exception:
        return None
    return None


def detect_overlaps(
    rings: List[List[Point]],
    min_area: float = OVERLAP_MIN_AREA,
    excluded_indices: Optional[set] = None,
) -> Dict[int, Dict[int, float]]:
    """
    Validación D — detecta superposiciones reales (no solo bordes que se tocan).

    `rings` es una lista 0-based de anillos. Devuelve un dict:
        { i_1based: { j_1based: area_superposicion, ... }, ... }

    `excluded_indices`: conjunto de índices 0-based excluidos de la comparación
        (por ejemplo, la matriz en una lotización para comparar solo lote↔lote).

    Sin shapely → dict vacío.
    """
    overlaps: Dict[int, Dict[int, float]] = {}
    if not _HAS_SHAPELY or len(rings) < 2:
        return overlaps
    excluded_indices = excluded_indices or set()

    polys = _build_overlap_polys(rings)

    for i in range(len(polys)):
        if i in excluded_indices:
            continue
        for j in range(i + 1, len(polys)):
            if j in excluded_indices:
                continue
            area = _overlap_area(polys[i], polys[j], min_area)
            if area is not None:
                overlaps.setdefault(i + 1, {})[j + 1] = area
                overlaps.setdefault(j + 1, {})[i + 1] = area
    return overlaps


def _detectar_duplicados_y_degeneracion(raw, idx, letter, dup_tolerance,
                                        messages):
    """Validaciones A (duplicados consecutivos) y E (mínimo 3 vértices).
    Devuelve (deduped, dup_positions, degenerate)."""
    deduped, dup_positions = remove_consecutive_duplicates(raw, dup_tolerance)
    if dup_positions:
        messages.append((
            "warn",
            f"Polígono {idx} [{letter}]: se eliminaron "
            f"{len(dup_positions)} vértice(s) duplicado(s) en posiciones "
            f"{dup_positions}.",
        ))
    n_dist = n_distinct_vertices(deduped, dup_tolerance)
    degenerate = n_dist < 3
    if degenerate:
        messages.append((
            "err",
            f"Polígono {idx} [{letter}]: degenerado — solo {n_dist} "
            "vértice(s) distinto(s) (se requieren ≥ 3).",
        ))
    return deduped, dup_positions, degenerate


def _corregir_orientacion(work, idx, letter, apply_corrections, messages):
    """Validación B: fuerza la orientación antihoraria (CCW). Devuelve
    (work, orientation_fixed)."""
    ccw, orientation_fixed = ensure_ccw(work)
    if orientation_fixed and apply_corrections:
        work = ccw
    if orientation_fixed:
        messages.append((
            "info",
            f"Polígono {idx} [{letter}]: orientación corregida de "
            "HORARIO a ANTIHORARIO.",
        ))
    return work, orientation_fixed


def _reasegurar_ccw(work, idx, letter, messages):
    """buffer(0) puede devolver el anillo en sentido HORARIO; se re-asegura
    la orientación ANTIHORARIA (CCW) que requiere Oracle."""
    try:
        work, _reccw = ensure_ccw(work)
        if _reccw:
            messages.append((
                "info",
                f"Polígono {idx} [{letter}]: orientación "
                "re-corregida a ANTIHORARIO tras buffer(0).",
            ))
    except Exception:
        pass
    return work


def _corregir_autointerseccion(work, idx, letter, apply_corrections,
                               messages):
    """Validación C: detecta y corrige auto-intersecciones con buffer(0).
    Devuelve (work, self_int, self_int_fixed)."""
    fixed_pts, self_int, self_int_fixed, reason = \
        check_and_fix_self_intersection(work)
    if self_int and self_int_fixed:
        messages.append((
            "warn",
            f"Polígono {idx} [{letter}]: auto-intersección detectada "
            "y corregida con buffer(0).",
        ))
        if apply_corrections:
            work = fixed_pts
            work = _reasegurar_ccw(work, idx, letter, messages)
    elif self_int and not self_int_fixed:
        messages.append((
            "err",
            f"Polígono {idx} [{letter}]: auto-intersección detectada y "
            "NO se pudo corregir automáticamente"
            + (f" ({reason})." if reason else "."),
        ))
    return work, self_int, self_int_fixed


def _mensajes_superposicion(idx, letter, ov_map, messages):
    """Añade a `messages` los avisos de superposición del polígono."""
    if not ov_map:
        return
    _area_dec = 8
    for j, ar in sorted(ov_map.items()):
        messages.append((
            "warn",
            f"Polígono {idx} [{letter}] se superpone con polígono "
            f"{j} [{_poly_letter(j)}] — área de superposición: "
            f"{ar:,.{_area_dec}f} m².",
        ))


def _ensamblar_resultado(work, meta, overlaps):
    """Combina la limpieza por polígono con las superposiciones y calcula
    el veredicto final (valid_final) y las métricas del polígono."""
    idx = meta["idx"]
    letter = meta["letter"]
    messages = meta["messages"]

    ov_map = overlaps.get(idx, {})
    _mensajes_superposicion(idx, letter, ov_map, messages)

    area, perim = polygon_area_perimeter(work)
    n_final = n_distinct_vertices(work)
    degenerate_area = (not meta["degenerate"]) and n_final >= 3 and area <= 0
    if degenerate_area:
        messages.append((
            "err",
            f"Polígono {idx} [{letter}]: degenerado — área nula "
            "(vértices colineales o geometría sin superficie).",
        ))
    valid_final = (
        not meta["degenerate"]
        and not degenerate_area
        and n_final >= 3
        and area > 0
        and not (meta["self_intersection"] and not meta["self_intersection_fixed"])
    )

    if valid_final and not messages:
        messages.append((
            "ok",
            f"Polígono {idx} [{letter}]: válido — sin observaciones.",
        ))
    elif valid_final:
        messages.append((
            "ok",
            f"Polígono {idx} [{letter}]: válido tras correcciones.",
        ))

    return {
        "polygon_index": idx,
        "letter": letter,
        "excel_row": meta["excel_row"],
        "duplicates_removed": meta["duplicates_removed"],
        "duplicate_positions": meta["duplicate_positions"],
        "orientation_fixed": meta["orientation_fixed"],
        "self_intersection": meta["self_intersection"],
        "self_intersection_fixed": meta["self_intersection_fixed"],
        "overlap_with": sorted(ov_map.keys()),
        "overlap_areas": ov_map,
        "degenerate": meta["degenerate"],
        "valid_final": valid_final,
        "n_vertices_final": n_final,
        "area": area,
        "perimeter": perim,
        "geometry_wkt": to_wkt(work),
        "messages": messages,
    }


def _anillo_final(work, dup_tolerance):
    """Geometría final entregada (cerrada para el consumidor)."""
    if work and len(work) >= 3:
        closed = list(work)
        if _dist(closed[0], closed[-1]) >= dup_tolerance:
            closed = closed + [closed[0]]
        return closed
    return list(work)


def _limpiar_poligono(raw, idx, excel_row, dup_tolerance, apply_corrections):
    """Primera pasada de un polígono: duplicados (A), degeneración (E),
    orientación (B) y auto-intersección (C). Devuelve (anillo, meta)."""
    letter = _poly_letter(idx)
    messages: List[Tuple[str, str]] = []

    deduped, dup_positions, degenerate = _detectar_duplicados_y_degeneracion(
        raw, idx, letter, dup_tolerance, messages)

    work = list(deduped)
    orientation_fixed = False
    self_int = False
    self_int_fixed = False
    if not degenerate:
        work, orientation_fixed = _corregir_orientacion(
            work, idx, letter, apply_corrections, messages)
        work, self_int, self_int_fixed = _corregir_autointerseccion(
            work, idx, letter, apply_corrections, messages)

    meta = {
        "idx": idx,
        "letter": letter,
        "excel_row": excel_row,
        "duplicates_removed": len(dup_positions),
        "duplicate_positions": dup_positions,
        "orientation_fixed": orientation_fixed,
        "self_intersection": self_int,
        "self_intersection_fixed": self_int_fixed,
        "degenerate": degenerate,
        "messages": messages,
    }
    return work, meta


# Validador completo de un conjunto de polígonos
def validate_polygons(
    polygons: List[List[Point]],
    *,
    apply_corrections: bool = True,
    dup_tolerance: float = DUP_TOLERANCE,
    overlap_tolerance: float = OVERLAP_MIN_AREA,
    excel_header_offset: int = 1,
    excel_rows_start: Optional[List[int]] = None,
    skip_overlap_with_first: bool = False,
    overlap_exclude_indices: Optional[set] = None,
    coord_decimals: Optional[int] = None,
) -> Tuple[List[List[Point]], List[Dict[str, Any]]]:
    """
    Ejecuta TODAS las validaciones (A→E) sobre la lista de polígonos.

    Parámetros
    ----------
    polygons : lista de anillos [(x,y), ...]  (cerrados o no)
    apply_corrections : si True, devuelve geometrías corregidas; si False,
                        solo reporta.
    dup_tolerance : tolerancia para duplicados.
    excel_header_offset : nº de filas de cabecera antes del primer vértice.
    excel_rows_start : lista opcional con la fila Excel real donde empieza
                       cada polígono (1-based).
    skip_overlap_with_first : si True, excluye el primer polígono de la
                       detección de superposición (útil para lotizaciones).
    overlap_exclude_indices : índices 0-based adicionales a excluir de la
                       detección de superposición.
    coord_decimals : si se indica, las coordenadas se redondean antes de
                       detectar superposiciones (coherencia con Oracle Spatial).

    Devuelve
    --------
    (geometrias_finales, resultados) — `resultados` es la lista de dicts
    descrita en el docstring del módulo, lista para emitir por señal.
    """
    final_rings: List[List[Point]] = []
    results: List[Dict[str, Any]] = []

    # Primera pasada: limpieza + orientación + auto-intersección por polígono.
    cleaned_rings: List[List[Point]] = []
    per_poly_meta: List[Dict[str, Any]] = []

    for idx0, raw in enumerate(polygons):
        if excel_rows_start and idx0 < len(excel_rows_start):
            excel_row = int(excel_rows_start[idx0])
        else:
            excel_row = excel_header_offset + 1  # fallback razonable
        work, meta = _limpiar_poligono(raw, idx0 + 1, excel_row,
                                       dup_tolerance, apply_corrections)
        cleaned_rings.append(work)
        per_poly_meta.append(meta)

    # Segunda pasada: overlaps (necesita el conjunto completo ya limpio).
    # Construimos el conjunto de índices a excluir de la comparación.
    _excl: set = set()
    if skip_overlap_with_first:
        _excl.add(0)
    if overlap_exclude_indices:
        _excl.update(int(i) for i in overlap_exclude_indices)

    # Si se pidió precisión concreta (Oracle Spatial), cuantizamos las coordenadas.
    if coord_decimals is not None:
        rings_for_overlap = [snap_ring_to_decimals(r, coord_decimals)
                             for r in cleaned_rings]
    else:
        rings_for_overlap = cleaned_rings

    overlaps = detect_overlaps(rings_for_overlap, min_area=overlap_tolerance,
                               excluded_indices=_excl or None)

    # Ensamblar resultados.
    for idx0, work in enumerate(cleaned_rings):
        meta = per_poly_meta[idx0]
        results.append(_ensamblar_resultado(work, meta, overlaps))
        final_rings.append(_anillo_final(work, dup_tolerance))

    return final_rings, results
