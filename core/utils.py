# -*- coding: utf-8 -*-
import re
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal


def _poly_letter(idx: int) -> str:
    """Devuelve la letra del polígono: 1→A, 2→B, …, 26→Z, 27→AA…"""
    letters = []
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def round_bd(valor: float, decimales: int = 2) -> float:
    q = Decimal(10) ** -decimales
    return float(Decimal(str(valor)).quantize(q, rounding=ROUND_HALF_EVEN))


def ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


def ts_full() -> str:
    return datetime.now().strftime("%d/%m/%Y %H:%M:%S")


def coord_float(txt: str) -> float:
    return float(txt.strip().replace(",", "."))


def slugify(txt: str) -> str:
    return re.sub(r"[^a-zA-Z0-9 _-]", "_", txt) or "poligono"
