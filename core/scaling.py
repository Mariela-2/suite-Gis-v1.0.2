# -*- coding: utf-8 -*-
"""
Sistema de escalado responsivo para la UI.

  ▸ Pantalla 1920×1080 (PC desktop FHD)   →  factor 1.00  (sin cambios)
  ▸ Pantalla 1600×900                     →  factor 0.83
  ▸ Pantalla 1366×768  (laptop típico)    →  factor 0.78  (clamp inferior)
  ▸ Pantalla 1280×720                     →  factor 0.78  (clamp inferior)

IMPORTANTE: las FUENTES escalan con raíz cuadrada del factor (más suave),
para que el texto siga siendo legible aún en pantallas pequeñas.
Ejemplo: factor 0.78 → fuente_factor = sqrt(0.78) ≈ 0.88.
"""
import math
from PySide6.QtGui import QGuiApplication

_BASE_WIDTH      = 1920
_BASE_HEIGHT     = 1080

# Píxeles: pueden escalar bastante (0.78 mínimo)
_MIN_SCALE       = 0.78
_MAX_SCALE       = 1.00

# Las fuentes nunca bajan de aquí (legibilidad)
_MIN_FONT_SCALE  = 0.88

# Cuando el factor base es menor a esto, se activa el modo "compact"
# (headers reducidos, etc.).
_COMPACT_THRESHOLD = 0.92

_SCALE_CACHE: float | None = None


def get_scale() -> float:
    """Factor base para PÍXELES (paddings, anchos, alturas)."""
    global _SCALE_CACHE
    if _SCALE_CACHE is not None:
        return _SCALE_CACHE

    screen = QGuiApplication.primaryScreen()
    if screen is None:
        _SCALE_CACHE = 1.0
        return _SCALE_CACHE

    geom = screen.availableGeometry()
    factor = min(geom.width() / _BASE_WIDTH, geom.height() / _BASE_HEIGHT)
    _SCALE_CACHE = max(_MIN_SCALE, min(factor, _MAX_SCALE))
    return _SCALE_CACHE


def get_scale_text() -> float:
    """Factor para FUENTES: más suave (raíz cuadrada del factor base)
    para que el texto siga siendo legible en pantallas pequeñas."""
    base = get_scale()
    if base >= 1.0:
        return 1.0
    # Raíz cuadrada suaviza la reducción del texto
    return max(_MIN_FONT_SCALE, math.sqrt(base))


def is_compact() -> bool:
    """Devuelve True si estamos en una pantalla pequeña (laptop).
    Útil para mostrar headers reducidos, esconder subtítulos, etc."""
    return get_scale() < _COMPACT_THRESHOLD


def sc(v) -> int:
    """Escala un valor entero (píxeles, anchos, márgenes, paddings)."""
    return max(1, int(round(float(v) * get_scale())))


def scf(v) -> float:
    """Escala un valor flotante (tamaños de fuente en pt) — escalado suave."""
    return round(float(v) * get_scale_text(), 1)


def screen_info() -> tuple:
    """Devuelve (ancho, alto, factor_píxeles, factor_fuentes, compact)."""
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return (1920, 1080, 1.0, 1.0, False)
    g = screen.availableGeometry()
    return (g.width(), g.height(), get_scale(), get_scale_text(), is_compact())


def reset_cache() -> None:
    """Permite forzar un recálculo (por ejemplo si el usuario cambia de monitor)."""
    global _SCALE_CACHE
    _SCALE_CACHE = None
