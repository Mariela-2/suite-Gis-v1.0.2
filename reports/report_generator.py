# -*- coding: utf-8 -*-
import os
import sys
import base64
import subprocess
import html as html_mod
from datetime import datetime
from PySide6.QtWidgets import QFileDialog, QMessageBox
from dialogs.styled_messagebox import StyledMessageBox
from config.colors import C
from core.utils import ts_full, round_bd, _poly_letter


class ReportGenerator:
    """Genera un informe HTML profesional del proceso de generación."""

    # Paleta de colores por manzana (consistente con la Vista Previa).
    _MZ_COLORS = ["#3B82F6", "#10B981", "#8B5CF6", "#F59E0B", "#06B6D4",
                  "#EF4444", "#84CC16", "#F97316", "#EC4899", "#14B8A6"]

    @staticmethod
    def _estado_fila(p):
        """Devuelve (color, texto) del estado de un polígono."""
        if p.get("valid", True):
            return "#22C55E", "✔ OK"
        return "#EF4444", "⚠ Revisar"

    @staticmethod
    def _filas_planas(polygons):
        """Filas de la tabla plana de polígonos (modo sin lotización)."""
        rows_html = ""
        for p in polygons:
            status_color, status_txt = ReportGenerator._estado_fila(p)
            rows_html += f"""
            <tr>
              <td>{html_mod.escape(str(p.get('id','')))}</td>
              <td>{html_mod.escape(str(p.get('letter','')))}</td>
              <td>{p.get('area', 0):,.4f}</td>
              <td>{p.get('area_ha', 0):,.6f}</td>
              <td>{p.get('perim', 0):,.4f}</td>
              <td>{p.get('n_verts', 0)}</td>
              <td style="color:{status_color}; font-weight:700;">{html_mod.escape(str(status_txt))}</td>
            </tr>"""
        return rows_html

    @staticmethod
    def _agrupar_lotes(lote_rows):
        """Agrupa los lotes por manzana preservando el orden de aparición."""
        orden_mz = []
        grupos = {}
        for p in lote_rows:
            mz = str(p.get("manzana", "")).strip() or "—"
            if mz not in grupos:
                grupos[mz] = []
                orden_mz.append(mz)
            grupos[mz].append(p)
        return orden_mz, grupos

    @staticmethod
    def _bloque_manzana(mz, filas, edge):
        """Tabla HTML con los lotes de una manzana y su subtotal."""
        sub_area = sum(float(p.get("area", 0) or 0) for p in filas)
        sub_perim = sum(float(p.get("perim", 0) or 0) for p in filas)
        filas_html = ""
        for p in filas:
            ln = p.get("lote")
            ln_txt = "" if ln in (None, "") else str(ln)
            status_color, status_txt = ReportGenerator._estado_fila(p)
            filas_html += f"""
            <tr>
              <td style="font-weight:700;">{html_mod.escape(ln_txt)}</td>
              <td>{html_mod.escape(str(p.get('letter','')))}</td>
              <td>{float(p.get('area',0) or 0):,.4f}</td>
              <td>{float(p.get('area_ha',0) or 0):,.6f}</td>
              <td>{float(p.get('perim',0) or 0):,.4f}</td>
              <td>{p.get('n_verts', 0)}</td>
              <td style="color:{status_color}; font-weight:700;">{html_mod.escape(status_txt)}</td>
            </tr>"""
        return f"""
        <div class="mz-block" style="border-left:5px solid {edge};">
          <div class="mz-head" style="color:{edge};">
            🟦 Manzana {html_mod.escape(str(mz))}
            <span class="mz-count">{len(filas)} lote(s)</span>
          </div>
          <table>
            <thead>
              <tr>
                <th>Lote</th><th>Prefijo</th><th>Área (m²)</th>
                <th>Área (ha)</th><th>Perímetro (m)</th>
                <th>Vértices</th><th>Estado</th>
              </tr>
            </thead>
            <tbody>{filas_html}</tbody>
            <tfoot>
              <tr>
                <td colspan="2" style="font-weight:700;color:{edge};">Subtotal Mz {html_mod.escape(str(mz))}</td>
                <td style="font-weight:700;">{sub_area:,.4f}</td>
                <td style="font-weight:700;">{sub_area/10000:,.6f}</td>
                <td style="font-weight:700;">{sub_perim:,.4f}</td>
                <td colspan="2"></td>
              </tr>
            </tfoot>
          </table>
        </div>"""

    @staticmethod
    def _bloque_matriz(matriz_rows):
        """Tabla HTML con los datos del polígono matriz, si existe."""
        if not matriz_rows:
            return ""
        mfilas = ""
        for p in matriz_rows:
            status_color, status_txt = ReportGenerator._estado_fila(p)
            mfilas += f"""
            <tr>
              <td>{html_mod.escape(str(p.get('letter','')))}</td>
              <td>{float(p.get('area',0) or 0):,.4f}</td>
              <td>{float(p.get('area_ha',0) or 0):,.6f}</td>
              <td>{float(p.get('perim',0) or 0):,.4f}</td>
              <td>{p.get('n_verts', 0)}</td>
              <td style="color:{status_color}; font-weight:700;">{html_mod.escape(status_txt)}</td>
            </tr>"""
        return f"""
        <div class="mz-block" style="border-left:5px solid #64748B;">
          <div class="mz-head" style="color:#94A3B8;">🔲 Matriz</div>
          <table>
            <thead>
              <tr><th>Prefijo</th><th>Área (m²)</th><th>Área (ha)</th>
                  <th>Perímetro (m)</th><th>Vértices</th><th>Estado</th></tr>
            </thead>
            <tbody>{mfilas}</tbody>
          </table>
        </div>"""

    @staticmethod
    def _detalle_lotizacion(polygons):
        """Sección con el detalle agrupado por Manzana ▸ Lote."""
        matriz_rows = [p for p in polygons
                       if str(p.get("tipo", "")).upper() == "MATRIZ"]
        lote_rows = [p for p in polygons
                     if str(p.get("tipo", "")).upper() != "MATRIZ"]
        orden_mz, grupos = ReportGenerator._agrupar_lotes(lote_rows)
        bloques = [
            ReportGenerator._bloque_manzana(
                mz, grupos[mz],
                ReportGenerator._MZ_COLORS[gi % len(ReportGenerator._MZ_COLORS)])
            for gi, mz in enumerate(orden_mz)
        ]
        matriz_html = ReportGenerator._bloque_matriz(matriz_rows)
        return f"""
        <div class="section">
          <h2>🧩 Detalle por Manzanas y Lotes</h2>
          <div class="info-row">
            <div class="info-item"><div class="info-key">Manzanas</div>
              <div class="info-val">{len(orden_mz)}</div></div>
            <div class="info-item"><div class="info-key">Lotes</div>
              <div class="info-val">{len(lote_rows)}</div></div>
          </div>
          {matriz_html}
          {''.join(bloques)}
        </div>"""

    @staticmethod
    def _seccion_imagen(preview_b64):
        """Sección con la imagen de previsualización o su aviso de ausencia."""
        if preview_b64:
            return f"""
            <div class="section">
              <h2>🗺 Previsualización de Geometrías</h2>
              <div style="text-align:center; margin:16px 0;">
                <img src="data:image/png;base64,{preview_b64}"
                     style="width:100%; max-width:1400px; height:auto;
                            image-rendering:auto; border-radius:10px;
                            border:1px solid #2D3F55; background:#0A1220;"
                     alt="Preview polígonos"/>
              </div>
            </div>"""
        return """
            <div class="section">
              <h2>🗺 Previsualización de Geometrías</h2>
              <p style="color:#94A3B8; text-align:center; padding:20px;">
                ⚠ No se pudo incluir el gráfico en este informe.
                Abra la ventana de previsualización y genere el informe nuevamente.
              </p>
            </div>"""

    @staticmethod
    def generate(data: dict, preview_b64: str = "") -> str:
        """
        data: {
          'excel_path': str,
          'out_dir': str,
          'base_name': str,
          'crs': str,
          'decimales': int,
          'gen_lados': bool,
          'poly_count': int,
          'errors': list[str],
          'warnings': list[str],
          'polygons': list[dict],  # [{id, area, perim, n_verts}]
          'timestamp': str,
          'total_area': float,
          'total_perim': float,
        }
        """
        ts_now = data.get("timestamp", ts_full())
        poly_count = data.get("poly_count", 0)
        errors = data.get("errors", [])
        warnings = data.get("warnings", [])
        polygons = data.get("polygons", [])

        #  Detección de LOTIZACIÓN: el informe agrupa por Manzana ▸ Lote
        #  cuando los polígonos traen datos de manzana o son de tipo LOTE,
        #  reflejando también las modificaciones hechas luego en el programa.
        es_lotizacion = any(
            (str(p.get("tipo", "")).upper() == "LOTE") or ("manzana" in p)
            for p in polygons
        )

        rows_html = ReportGenerator._filas_planas(polygons)
        lotizacion_html = (ReportGenerator._detalle_lotizacion(polygons)
                           if es_lotizacion else "")

        # Errores y advertencias
        errors_html = "".join(f"<li class='err'>{html_mod.escape(str(e))}</li>" for e in errors) or "<li style='color:#94A3B8'>Sin errores</li>"
        warns_html  = "".join(f"<li class='warn'>{html_mod.escape(str(w))}</li>" for w in warnings) or "<li style='color:#94A3B8'>Sin advertencias</li>"

        img_section = ReportGenerator._seccion_imagen(preview_b64)

        total_area = data.get("total_area", 0)
        dec = data.get("decimales", 2)

        # La tabla plana de polígonos solo se muestra cuando NO es una
        # lotización; en lotización, el detalle por Manzana ▸ Lote la
        # reemplaza para evitar duplicar la información.
        if es_lotizacion:
            tabla_plana_html = ""
        else:
            tabla_plana_html = f"""
  <!-- TABLA DE POLÍGONOS -->
  <div class="section">
    <h2>⬡ Detalle de Polígonos Generados</h2>
    <table>
      <thead>
        <tr>
          <th>#</th><th>Prefijo</th><th>Área (m²)</th>
          <th>Área (ha)</th><th>Perímetro (m)</th>
          <th>Vértices</th><th>Estado</th>
        </tr>
      </thead>
      <tbody>
        {rows_html}
      </tbody>
    </table>
  </div>"""

        html = f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Informe GIS — Suite GIS v1.0.2</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Segoe UI', Arial, sans-serif;
    background: #0F1923; color: #F1F5F9;
    font-size: 10pt; line-height: 1.6;
  }}
  .header {{
    background: linear-gradient(135deg, #1A2535 0%, #0D1520 100%);
    border-bottom: 3px solid #3B82F6;
    padding: 28px 40px 20px 40px;
    display: flex; align-items: center; gap: 20px;
  }}
  .header-icon {{ font-size: 44pt; }}
  .header-title h1 {{
    font-size: 20pt; font-weight: 900; color: #3B82F6;
    letter-spacing: 0.5px;
  }}
  .header-title p {{ color: #94A3B8; font-size: 9pt; margin-top: 4px; }}
  .badge {{
    background: #1E3A5F; color: #60A5FA;
    border: 1px solid #3B82F6; border-radius: 20px;
    padding: 4px 14px; font-size: 8pt; font-weight: 700;
    margin-left: 12px; vertical-align: middle;
  }}
  .content {{ max-width: 1000px; margin: 0 auto; padding: 24px 32px; }}
  .section {{
    background: #1A2535; border: 1px solid #2D3F55;
    border-radius: 12px; padding: 20px 24px; margin-bottom: 20px;
  }}
  .section h2 {{
    font-size: 11pt; font-weight: 800; color: #A78BFA;
    text-transform: uppercase; letter-spacing: 0.8px;
    margin-bottom: 14px; padding-bottom: 8px;
    border-bottom: 1px solid #2D3F55;
  }}
  .stats-grid {{
    display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 12px; margin-top: 12px;
  }}
  .stat-card {{
    background: #1E2D40; border: 1px solid #2D3F55;
    border-radius: 10px; padding: 14px 16px;
    border-left: 4px solid #3B82F6;
  }}
  .stat-card.green {{ border-left-color: #10B981; }}
  .stat-card.yellow {{ border-left-color: #F59E0B; }}
  .stat-card.red    {{ border-left-color: #EF4444; }}
  .stat-label {{ color: #64748B; font-size: 8pt; text-transform: uppercase; letter-spacing: 0.5px; }}
  .stat-value {{ color: #F1F5F9; font-size: 14pt; font-weight: 800; margin-top: 4px; }}
  table {{
    width: 100%; border-collapse: collapse; font-size: 9pt;
  }}
  th {{
    background: #1E2D40; color: #94A3B8; font-weight: 700;
    padding: 10px 12px; text-align: left;
    text-transform: uppercase; font-size: 7.5pt; letter-spacing: 0.5px;
    border-bottom: 2px solid #2D3F55;
  }}
  td {{
    padding: 9px 12px; border-bottom: 1px solid #1E2D40;
    color: #E2E8F0;
  }}
  tr:hover td {{ background: #1E2D40; }}
  .info-row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-top: 10px; }}
  .info-item {{
    background: #141F2E; border: 1px solid #2D3F55;
    border-radius: 8px; padding: 8px 14px; flex: 1; min-width: 200px;
  }}
  .info-key {{ color: #64748B; font-size: 8pt; }}
  .info-val {{ color: #F1F5F9; font-size: 9pt; font-weight: 600; margin-top: 2px; }}
  ul.log-list {{
    list-style: none; padding: 0;
  }}
  ul.log-list li {{
    padding: 6px 10px; border-radius: 6px; margin-bottom: 4px;
    font-size: 9pt; font-family: 'Consolas', monospace;
  }}
  li.err  {{ background: #3B1515; color: #FCA5A5; border-left: 3px solid #EF4444; }}
  li.warn {{ background: #3B2B00; color: #FDE68A; border-left: 3px solid #F59E0B; }}
  .mz-block {{
    background: #141F2E; border: 1px solid #2D3F55;
    border-radius: 10px; padding: 12px 14px; margin: 14px 0;
  }}
  .mz-head {{
    font-size: 12pt; font-weight: 900; margin-bottom: 8px;
    display: flex; align-items: center; gap: 10px;
  }}
  .mz-count {{
    color: #94A3B8; font-size: 8.5pt; font-weight: 700;
    background: #1E2D40; border-radius: 10px; padding: 2px 10px;
  }}
  .mz-block tfoot td {{
    background: #1E2D40; border-top: 2px solid #2D3F55;
  }}
  .footer {{
    text-align: center; color: #334155; font-size: 8pt;
    padding: 20px; border-top: 1px solid #1E2D40; margin-top: 10px;
  }}
  @media print {{
    body {{ background: white; color: black; }}
    .header {{ background: #1a237e; color: white; }}
    .section {{ background: white; border: 1px solid #ccc; color: black; }}
    .stat-card {{ background: #f5f5f5; color: black; }}
    td, th {{ color: black; border-color: #ddd; }}
  }}
</style>
</head>
<body>
<div class="header">
  <div class="header-icon">🗺</div>
  <div class="header-title">
    <h1>Suite GIS — Informe de Generación <span class="badge">v1.0.2</span></h1>
    <p>Polígonos & Shapefile · Generado: {ts_now}</p>
  </div>
</div>

<div class="content">

  <!-- RESUMEN GENERAL -->
  <div class="section">
    <h2>📊 Resumen del Proceso</h2>
    <div class="stats-grid">
      <div class="stat-card green">
        <div class="stat-label">Polígonos generados</div>
        <div class="stat-value">{poly_count}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Área total</div>
        <div class="stat-value">{total_area:,.{dec}f} m²</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Área total (ha)</div>
        <div class="stat-value">{total_area/10000:,.{dec+2}f} ha</div>
      </div>
      <div class="stat-card {'red' if errors else 'green'}">
        <div class="stat-label">Errores</div>
        <div class="stat-value">{len(errors)}</div>
      </div>
      <div class="stat-card {'yellow' if warnings else 'green'}">
        <div class="stat-label">Advertencias</div>
        <div class="stat-value">{len(warnings)}</div>
      </div>
    </div>
  </div>

  {img_section}

  {lotizacion_html}

  <!-- PARÁMETROS -->
  <div class="section">
    <h2>⚙ Parámetros del Proceso</h2>
    <div class="info-row">
      <div class="info-item">
        <div class="info-key">Archivo Excel</div>
        <div class="info-val">{os.path.basename(data.get('excel_path','—'))}</div>
      </div>
      <div class="info-item">
        <div class="info-key">Carpeta de salida</div>
        <div class="info-val">{data.get('out_dir','—')}</div>
      </div>
      <div class="info-item">
        <div class="info-key">Nombre base Shapefile</div>
        <div class="info-val">{data.get('base_name','—')}.shp</div>
      </div>
      <div class="info-item">
        <div class="info-key">Sistema de coordenadas (CRS)</div>
        <div class="info-val">{data.get('crs','—')}</div>
      </div>
      <div class="info-item">
        <div class="info-key">Decimales</div>
        <div class="info-val">{dec}</div>
      </div>
      <div class="info-item">
        <div class="info-key">Shapefile de lados</div>
        <div class="info-val">{'Sí' if data.get('gen_lados') else 'No'}</div>
      </div>
    </div>
  </div>



  {tabla_plana_html}

  <!-- ERRORES Y ADVERTENCIAS -->
  <div class="section">
    <h2>❌ Errores ({len(errors)})</h2>
    <ul class="log-list">{errors_html}</ul>
  </div>
  <div class="section">
    <h2>⚠ Advertencias ({len(warnings)})</h2>
    <ul class="log-list">{warns_html}</ul>
  </div>

</div>

<div class="footer">
  Suite GIS v1.0.2  ·  Python + PySide6 + geopandas + shapely  ·  Ayacucho, Perú  ·  {ts_now}
</div>
</body>
</html>"""
        return html

    @staticmethod
    def save_and_open(html: str, parent=None) -> str:
        """Guarda el HTML en un archivo temporal y lo abre en el navegador."""
        path, _ = QFileDialog.getSaveFileName(
            parent, "Guardar informe HTML",
            f"informe_gis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html",
            "Página HTML (*.html)")
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(html)
                # Abrir en navegador
                if sys.platform == "win32":
                    os.startfile(path)
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", path])
                else:
                    subprocess.Popen(["xdg-open", path])
                return path
            except Exception as e:
                StyledMessageBox.warning(parent, "Error", f"No se pudo guardar:\n{e}")
        return ""


