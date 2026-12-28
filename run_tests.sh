#!/usr/bin/env bash
# Suite GIS v1.0.2 — ejecución reproducible de la batería de tests con cobertura.
#
# Uso:
#   bash run_tests.sh          → corre toda la suite y genera coverage.xml
#   bash run_tests.sh -k gis   → filtra tests (argumentos extra van a pytest)
#
# Requisitos: Python 3.10+, PySide6, geopandas, shapely, pyproj, fiona,
# openpyxl, matplotlib, flask, flask-wtf, ezdxf, pytest, pytest-cov.
set -euo pipefail
cd "$(dirname "$0")"

# Backend gráfico sin ventana y matplotlib sin display (CI / servidores).
export QT_QPA_PLATFORM=offscreen
export MPLBACKEND=Agg

python3 -m pytest tests/ \
    --cov \
    --cov-report=term-missing \
    --cov-report=xml:coverage.xml \
    "$@"
