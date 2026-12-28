# -*- coding: utf-8 -*-
"""Tests de la configuracion de colores, CRS y preferencias."""
from __future__ import annotations

import math

import pytest

from config import colors
from config import epsg_list


def test_temas_tienen_las_mismas_claves():
    assert set(colors.DARK.keys()) == set(colors.LIGHT.keys())


def test_C_es_copia_de_un_tema():
    assert isinstance(colors.C, dict)
    assert colors.C["accent"] in (colors.LIGHT["accent"], colors.DARK["accent"])


def test_crs_map_valores_epsg():
    for nombre, code in colors.CRS_MAP.items():
        assert code.startswith("EPSG:")


def test_crs_cascade_solo_lista_combinaciones_validas():
    for datum, hemis_map in colors.CRS_CASCADE.items():
        for hemis, zona_map in hemis_map.items():
            for zona, nombre in zona_map.items():
                assert nombre in colors.CRS_MAP


def test_crs_name_from_cascade_valido():
    nombre = colors.crs_name_from_cascade("WGS84", colors._HEMISFERIO_SUR, "18")
    assert nombre == "UTM WGS84 Zona 18S"


def test_crs_name_from_cascade_zona_entera():
    nombre = colors.crs_name_from_cascade("WGS84", colors._HEMISFERIO_SUR, 18)
    assert nombre == "UTM WGS84 Zona 18S"


def test_crs_name_from_cascade_invalido():
    assert colors.crs_name_from_cascade("NADA", "X", "99") is None


def test_hemisferio_sur_constante():
    assert colors._HEMISFERIO_SUR == "Sur (S)"


def test_circle_angles_precomputados():
    assert len(colors._CIRCLE_ANGLES) == colors._NUM_VERT_CIRCULO
    assert colors._CIRCLE_ANGLES[0] == pytest.approx(0.0)
    paso = 2 * math.pi / colors._NUM_VERT_CIRCULO
    assert colors._CIRCLE_ANGLES[1] == pytest.approx(paso)


def test_save_pref_actualiza_diccionario():
    colors.save_pref("preview_color", "#123456")
    assert colors._PREFS["preview_color"] == "#123456"


def test_load_prefs_no_lanza():
    # Sin QSettings persistente valido, la funcion degrada sin excepciones.
    colors.load_prefs()


def test_save_pref_persistente_ida_y_vuelta(qapp):
    # Una clave de ruta persistente se guarda y se recupera con load_prefs.
    colors.save_pref("output_folder", "/tmp/salida_gis_test")
    # Alterar el valor en memoria y recargar desde QSettings.
    colors._PREFS["output_folder"] = ""
    colors.load_prefs()
    assert colors._PREFS["output_folder"] == "/tmp/salida_gis_test"


def test_save_pref_no_persistente_solo_memoria(qapp):
    colors.save_pref("anim_enabled", False)
    assert colors._PREFS["anim_enabled"] is False


def test_epsg_order_placeholder():
    assert epsg_list.EPSG_ORDER == []
