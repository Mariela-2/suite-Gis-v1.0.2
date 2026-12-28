# -*- coding: utf-8 -*-
"""
excel_writer.py — Escritura puntual de Manzana / Lote / Destino
=======================================================================

Utilidad ligera (solo depende de ``openpyxl``) para completar celdas del
Excel de Lotización desde la interfaz, sin necesidad de un worker en curso.

Esquema de columnas de la cabecera de lote (fijado por el proyecto):
    • Columna B → MANZANA
    • Columna D → LOTE
    • Columna F → DESTINO

La función respeta el criterio general del proyecto: **solo rellena celdas
vacías**, salvo que se solicite explícitamente sobrescribir (cuando el
usuario corrige un valor con el asistente de Manzana/Lote).

Devuelve un resultado estructurado para que la interfaz decida el mensaje:
    {"ok": bool, "escritos": int, "bloqueado": bool, "error": str|None}
"""
from __future__ import annotations

from typing import Optional, Dict


_MZ_COL, _LOTE_COL, _DEST_COL = "B", "D", "F"


def _archivo_bloqueado(path: str) -> bool:
    """True si el archivo está abierto/bloqueado por otra aplicación."""
    try:
        with open(path, "a+b"):
            return False
    except PermissionError:
        return True
    except Exception:
        return False


def _validar_entrada(res: Dict, excel_path, sheet, excel_row):
    """Valida los datos de ubicación y el estado del archivo. Si algo falla
    completa `res` con el motivo y devuelve None; si todo está bien devuelve
    el número de fila como entero."""
    if not excel_path or not sheet or not excel_row:
        res["error"] = "Faltan datos de ubicación (hoja/fila) del lote."
        return None
    # Si el Excel está abierto, no se intenta escribir.
    if _archivo_bloqueado(excel_path):
        res["bloqueado"] = True
        res["error"] = "El archivo de Excel está abierto."
        return None
    try:
        import openpyxl  # noqa: F401
    except Exception as e:  # pragma: no cover
        res["error"] = f"openpyxl no disponible: {e}"
        return None
    try:
        return int(excel_row)
    except (TypeError, ValueError):
        res["error"] = "Número de fila inválido."
        return None


def _set_cell(ws, row: int, col: str, value, sobrescribir: bool) -> bool:
    """Escribe `value` en la celda col+row si está vacía (o si se permite
    sobrescribir) y el valor cambió. Devuelve True si escribió."""
    cell = ws[f"{col}{row}"]
    existing = "" if cell.value is None else str(cell.value).strip()
    if existing and not sobrescribir:
        return False
    if str(existing) == str(value):
        return False
    cell.value = value
    return True


def escribir_celdas_lote(
    excel_path: str,
    sheet: str,
    excel_row: int,
    manzana: Optional[str] = None,
    lote: Optional[object] = None,
    destino: Optional[str] = None,
    sobrescribir: bool = True,
) -> Dict:
    """Escribe Manzana/Lote/Destino en la fila indicada del Excel.

    Parameters
    ----------
    excel_path : ruta del .xlsx original.
    sheet : nombre de la hoja donde vive la cabecera del lote.
    excel_row : número de fila (1-based) de la cabecera del lote.
    manzana, lote, destino : valores a escribir (None = no tocar esa celda).
    sobrescribir : si True, actualiza aunque la celda tenga valor previo
        (uso del asistente). Si False, solo rellena celdas vacías.

    Returns
    -------
    dict con claves: ok, escritos, bloqueado, error.
    """
    res = {"ok": False, "escritos": 0, "bloqueado": False, "error": None}
    row = _validar_entrada(res, excel_path, sheet, excel_row)
    if row is None:
        return res

    import openpyxl

    try:
        wb = openpyxl.load_workbook(excel_path)
        if sheet not in wb.sheetnames:
            wb.close()
            res["error"] = f"La hoja «{sheet}» no existe en el Excel."
            return res
        ws = wb[sheet]

        escritos = 0
        if manzana is not None and str(manzana).strip() and \
                _set_cell(ws, row, _MZ_COL, str(manzana).strip(),
                          sobrescribir):
            escritos += 1
        if lote is not None and _set_cell(ws, row, _LOTE_COL, lote,
                                          sobrescribir):
            escritos += 1
        if destino is not None and str(destino).strip() and \
                _set_cell(ws, row, _DEST_COL, str(destino).strip(),
                          sobrescribir):
            escritos += 1

        if escritos == 0:
            wb.close()
            res["ok"] = True   # nada que escribir no es un error
            return res

        try:
            wb.save(excel_path)
            res["ok"] = True
            res["escritos"] = escritos
        except PermissionError:
            # Se abrió entre la comprobación y el guardado.
            res["bloqueado"] = True
            res["error"] = "El archivo de Excel está abierto."
        finally:
            wb.close()
    except Exception as e:
        res["error"] = str(e)
    return res
