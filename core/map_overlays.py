# -*- coding: utf-8 -*-
"""
core/map_overlays.py — Overlays GIS reutilizables para ejes de matplotlib.

Provee: marco de coordenadas en los 4 lados, barra de escala y flecha de norte.
Funciones puras sobre `ax`, sin dependencias de PySide6. Compartidas por la
vista interactiva (preview_panel.py) y el export PNG (workers/gis_io.py).
"""
from __future__ import annotations

import math


def nice_interval(span: float, target_divisions: int = 8) -> float:
    """Intervalo 'bonito' (1/2/2.5/5/10·10^n) para grillas y escala."""
    if span <= 0:
        return 1.0
    raw = span / max(1, target_divisions)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def apply_coord_frame(ax, *, font_size: int = 9,
                      tick_color: str = "#334155",
                      spine_color: str = "#64748B",
                      label_size: int | None = None) -> None:
    """Etiquetas de coordenadas en los 4 lados, horizontales, sin notación
    científica.

    Parámetros
    ----------
    label_size : int | None
        Tamaño de fuente EXPLÍCITO (en pt) para las etiquetas numéricas de
        las coordenadas. Si es ``None`` (comportamiento histórico) se deriva
        de ``font_size`` como ``font_size - 2``.
        para poder fijar 9 pt en «Ver mapa» y «Comparar» sin alterar el resto
        de llamadas ni la distribución del mapa.
    """
    from matplotlib.ticker import FuncFormatter, MaxNLocator

    _lbl = int(label_size) if label_size is not None else max(5, font_size - 2)
    ax.tick_params(colors=tick_color, labelsize=_lbl)
    for spine in ax.spines.values():
        spine.set_edgecolor(spine_color)
        spine.set_linewidth(1.2)

    fmt = FuncFormatter(lambda v, pos: f"{v:,.0f}")
    ax.xaxis.set_major_formatter(fmt)
    ax.yaxis.set_major_formatter(fmt)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6))
    ax.yaxis.set_major_locator(MaxNLocator(nbins=6))

    ax.tick_params(axis="both",
                   top=True, bottom=True, left=True, right=True,
                   labeltop=True, labelbottom=True,
                   labelleft=True, labelright=True,
                   direction="in", length=4)
    for t in ax.get_xticklabels(which="both"):
        t.set_rotation(0)
        t.set_ha("center")
    for t in ax.get_yticklabels(which="both"):
        t.set_rotation(0)


def draw_scalebar(ax, *, font_size: int = 9, text_color: str = "#111827"):
    """Barra de escala con dos segmentos alternados negro/blanco."""
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    span = x1 - x0
    bar = nice_interval(span, target_divisions=6)
    bx = x0 + span * 0.05
    by = y0 + (y1 - y0) * 0.05
    h = (y1 - y0) * 0.012
    seg = bar / 2.0
    import matplotlib.pyplot as plt
    artists = []
    for k, col in enumerate(["#111827", "#F8FAFC"]):
        r = ax.add_patch(plt.Rectangle((bx + k * seg, by), seg, h,
                                       facecolor=col, edgecolor="#111827",
                                       linewidth=0.8, zorder=20))
        artists.append(r)
    artists.append(ax.text(bx, by + h * 1.6, "0", color=text_color,
                           fontsize=max(5, font_size - 3), ha="center", zorder=21))
    artists.append(ax.text(bx + bar, by + h * 1.6, f"{bar:,.0f} m",
                           color=text_color,
                           fontsize=max(5, font_size - 3), ha="center", zorder=21))
    return artists


def draw_north(ax):
    """Flecha de norte simple (compass) dibujada vectorialmente — no requiere
    imágenes externas, ideal para export estático."""
    from matplotlib.patches import FancyArrow
    # Posición en fracción de ejes (arriba-derecha)
    x = 0.93
    y = 0.86
    dy = 0.08
    arrow = FancyArrow(x, y - dy, 0, dy, transform=ax.transAxes,
                       width=0.004, head_width=0.022, head_length=0.028,
                       length_includes_head=True, color="#111827", zorder=22)
    ax.add_patch(arrow)
    ax.text(x, y + 0.012, "N", transform=ax.transAxes, ha="center",
            va="bottom", fontsize=11, fontweight="bold",
            color="#111827", zorder=23)
