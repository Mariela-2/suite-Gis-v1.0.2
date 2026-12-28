# -*- coding: utf-8 -*-
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
                                QTabWidget, QTabBar, QWidget, QLabel,
                                QScrollArea, QPushButton, QFrame)
from config.colors import C
from core.icon import create_app_icon
from core.scaling import sc, screen_info

# Encabezado de columna reutilizado en varias tablas de la guía.
_COL_SIMBOLO = "Símbolo"


class DlgAyuda(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("📖  Guía de uso – Suite GIS v1.0.2")
        # Tamaño responsivo: nunca más grande que el 85% de la pantalla
        sw, sh, _, _, _ = screen_info()
        self.resize(min(sc(820), int(sw * 0.85)), min(sc(640), int(sh * 0.85)))
        self.setMinimumSize(sc(640), sc(480))
        self.setWindowIcon(create_app_icon())

        lay = QVBoxLayout(self)
        lay.setSpacing(0)
        lay.setContentsMargins(0, 0, 0, 0)

        # Header del diálogo
        hdr = QFrame()
        hdr.setStyleSheet(f"""
            QFrame {{
                background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                    stop:0 {C['panel2']}, stop:1 {C['panel']});
                border-bottom: 2px solid {C['accent']};
                padding: 12px 20px;
            }}
        """)
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(20, 10, 20, 10)
        h_icon = QLabel("🗺")
        h_icon.setStyleSheet("font-size: 28pt;")
        h_title = QLabel("Guía de Uso — Suite GIS v1.0.2")
        h_title.setStyleSheet(f"font-size: 16pt; font-weight: 800; color: {C['text']};")
        h_sub = QLabel("Polígonos desde Excel · Círculo · Panel de Herramientas GIS · Shapefiles sin ArcPy")
        h_sub.setStyleSheet("font-size: 9pt; color: #94A3B8;")
        h_right = QVBoxLayout()
        h_right.addWidget(h_title)
        h_right.addWidget(h_sub)
        hdr_lay.addWidget(h_icon)
        hdr_lay.addSpacing(12)
        hdr_lay.addLayout(h_right)
        hdr_lay.addStretch()
        lay.addWidget(hdr)

        # Tabs de la guía
        tabs = QTabWidget()
        tabs.setStyleSheet("""
            QTabBar::tab { min-width: 130px; padding: 8px 16px; }
        """)
        lay.addWidget(tabs, stretch=1)

        # Tab 1: Introducción
        tab1 = QScrollArea()
        tab1.setWidgetResizable(True)
        w1 = QWidget()
        l1 = QVBoxLayout(w1)
        l1.setSpacing(16)
        l1.setContentsMargins(24, 20, 24, 20)

        l1.addWidget(self._section_title("¿Qué es Suite GIS?", "🏗"))
        l1.addWidget(self._card(
            "Suite GIS es una aplicación de escritorio para generar archivos Shapefile "
            "(.shp) a partir de coordenadas UTM almacenadas en Excel, sin necesidad de "
            "ArcGIS ni ArcPy. Compatible con QGIS, ArcGIS y cualquier software GIS estándar.",
            color=C['accent']
        ))

        l1.addWidget(self._section_title("Módulos disponibles", "📦"))
        mods = [
            ("🗺  Polígonos desde Excel",
             "Lee coordenadas de las columnas E y F, verifica perímetros con valores "
             "de referencia y genera shapefiles de polígonos y lados con etiquetas "
             "automáticas (A1, A2, B1, B2, etc.).", C['accent']),
            ("🧩  Lotización",
             "Genera shapefiles de lotes individuales a partir de un Excel con múltiples "
             "polígonos. Cada lote se exporta como una entidad independiente con sus "
             "atributos (MZ, LOTE, DESTINO, área, perímetro).", C['accent3']),
            ("🔎  Revisión",
             "Inspecciona y compara polígonos ya generados. Permite revisar geometrías, "
             "detectar inconsistencias y validar resultados antes de la entrega final.", C['warn']),
            ("⭕  Círculo configurable",
             "Genera un polígono circular de alta precisión centrado "
             "en coordenadas UTM. Útil para puntos de referencia o hitos geodésicos.", C['accent2']),
            ("🤖  OCR / IA  (nuevo)",
             "Convierte planos catastrales en imagen a CSV listo para Excel mediante una "
             "IA externa (Qwen). Vea la pestaña «🤖 OCR / IA» de esta guía.", C['accent']),
            ("📊  Hoja Resumen",
             "Se crea automáticamente en el Excel: muestra área, perímetro calculado, "
             "perímetro de referencia y estado (OK / NO COINCIDE) por polígono.", C['accent3']),
            ("🧰  Panel de Herramientas GIS",
             "Panel lateral derecho que se habilita al generar el shapefile. Permite "
             "validar geometrías, importar capas de referencia, exportar a múltiples "
             "formatos (GPKG, GeoJSON, DXF, KML, CSV, PNG) y calcular métricas y "
             "operaciones geométricas. Vea la pestaña «🧰 Herramientas GIS».", C['accent2']),
        ]
        for titulo, desc, color in mods:
            l1.addWidget(self._card_titled(titulo, desc, color))

        l1.addWidget(self._section_title("Requisitos del sistema", "⚙"))
        reqs = [
            ("Python 3.10+", "Lenguaje base de la aplicación"),
            ("PySide6",       "Interfaz gráfica"),
            ("geopandas",     "Exportación de shapefiles"),
            ("shapely",       "Cálculos de geometría"),
            ("fiona",         "Driver de escritura"),
            ("pyproj",        "Sistemas de coordenadas"),
            ("openpyxl",      "Lectura y escritura de Excel"),
        ]
        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setSpacing(8)
        for i, (lib, desc) in enumerate(reqs):
            lbl_lib = QLabel(f"  📦  {lib}")
            lbl_lib.setStyleSheet(f"color:{C['accent2']}; font-weight:700; font-size:9.5pt;"
                                   f"background:{C['panel2']}; border-radius:5px; padding:5px 10px;")
            lbl_desc = QLabel(desc)
            lbl_desc.setStyleSheet(f"color:{C['text_dim']}; font-size:9pt;")
            grid.addWidget(lbl_lib, i, 0)
            grid.addWidget(lbl_desc, i, 1)
        l1.addWidget(grid_w)
        l1.addStretch()
        tab1.setWidget(w1)
        tabs.addTab(tab1, "📋 Introducción")

        # Tab 2: Formato Excel
        tab2 = QScrollArea()
        tab2.setWidgetResizable(True)
        w2 = QWidget()
        l2 = QVBoxLayout(w2)
        l2.setSpacing(16)
        l2.setContentsMargins(24, 20, 24, 20)

        l2.addWidget(self._section_title("Estructura del archivo Excel", "📊"))
        l2.addWidget(self._card(
            "El archivo debe estar en formato .xlsx (no .xls). "
            "La primera hoja del libro es la que se procesa automáticamente.",
            color=C['warn']
        ))

        l2.addWidget(self._section_title("Columnas requeridas", "📌"))
        cols = [
            ("Columna E", "Coordenada ESTE (X) en metros UTM",  C['accent'],  "Obligatoria"),
            ("Columna F", "Coordenada NORTE (Y) en metros UTM", C['accent'],  "Obligatoria"),
            ("Columna C", "Longitud de lado de referencia (m)", C['accent2'], "Opcional"),
        ]
        for col, desc, color, req in cols:
            row_w = QFrame()
            row_w.setObjectName("card_frame")
            row_l = QHBoxLayout(row_w)
            lbl_col = QLabel(f"  {col}  ")
            lbl_col.setStyleSheet(f"background:{color}; color:white; font-weight:700; "
                                   "border-radius:5px; padding:4px 12px; font-size:10pt;")
            lbl_col.setFixedWidth(100)
            lbl_desc = QLabel(desc)
            lbl_desc.setStyleSheet(f"color:{C['text']}; font-size:9.5pt;")
            lbl_req = QLabel(req)
            lbl_req.setStyleSheet(f"color:{C['text_dim']}; font-size:8.5pt; font-style:italic;")
            row_l.addWidget(lbl_col)
            row_l.addWidget(lbl_desc)
            row_l.addStretch()
            row_l.addWidget(lbl_req)
            l2.addWidget(row_w)

        l2.addWidget(self._section_title("Separación de polígonos", "✂"))
        l2.addWidget(self._card(
            "Separe cada polígono con una o más filas vacías o con texto no numérico. "
            "Cada polígono requiere mínimo 3 vértices. "
            "El cierre se aplica automáticamente si el primer y último punto difieren.",
            color=C['accent3']
        ))

        l2.addWidget(self._section_title("Hojas generadas automáticamente", "📑"))
        hojas = [
            ("Resumen", "Métricas de cada polígono: área, perímetro, estado de verificación.", C['accent']),
            ("Coord",   "Coordenadas con marcadores PL (inicio) y C (cierre) por polígono.", C['accent2']),
        ]
        for nombre, desc, color in hojas:
            l2.addWidget(self._card_titled(f"📄 Hoja '{nombre}'", desc, color))

        l2.addStretch()
        tab2.setWidget(w2)
        tabs.addTab(tab2, "📊 Formato Excel")

        # Tab 3: Paso a paso
        tab3 = QScrollArea()
        tab3.setWidgetResizable(True)
        w3 = QWidget()
        l3 = QVBoxLayout(w3)
        l3.setSpacing(14)
        l3.setContentsMargins(24, 20, 24, 20)

        l3.addWidget(self._section_title("Flujo de trabajo — Polígonos", "🗺"))
        pasos_poli = [
            ("1", "Abrir Excel",
             "Vaya a Archivo → Abrir Excel o presione el botón «Examinar…» en la pestaña "
             "de Polígonos. Se carga el archivo .xlsx con coordenadas UTM.",
             C['accent']),
            ("2", "Configurar parámetros",
             "Ajuste: columna de referencia (ej: C), tolerancia (0.02 m por defecto), "
             "sistema de coordenadas (EPSG), nombre base del shapefile y carpeta de salida.",
             C['accent3']),
            ("3", "Verificar Excel",
             "Haga clic en «🔍 VERIFICAR EXCEL». Se calculará área y perímetro de cada "
             "polígono, se comparará con la referencia y se actualizará el Excel con hojas "
             "Resumen y Coord.",
             C['warn']),
            ("4", "Revisar resultado",
             "El registro de actividad muestra cada polígono con sus acotaciones (A1, A2, "
             "B1, B2…), área, perímetro y estado. Si hay errores, corrija el Excel.",
             C['accent2']),
            ("5", "Generar Shapefiles",
             "Si la verificación es exitosa, se habilita «▶ GENERAR SHAPEFILES». Haga clic "
             "para exportar <nombre>.shp y opcionalmente <nombre>_lados.shp con etiquetas.",
             C['accent2']),
            ("6", "Usar el Panel de Herramientas GIS",
             "Al generarse el shapefile, el panel lateral derecho «🧰 Herramientas GIS» se "
             "habilita. Desde sus pestañas VALIDAR, IMPORTAR, EXPORTAR y ANÁLISIS podrá "
             "revisar la geometría, traer capas de referencia, exportar a otros formatos y "
             "calcular métricas. (Vea la pestaña «🧰 Herramientas GIS» de esta guía.)",
             C['accent']),
        ]
        for num, titulo, desc, color in pasos_poli:
            l3.addWidget(self._step_card(num, titulo, desc, color))

        sep_line = QFrame()
        sep_line.setObjectName("separator_h")
        sep_line.setFrameShape(QFrame.Shape.HLine)
        l3.addWidget(sep_line)
        l3.addSpacing(8)

        l3.addWidget(self._section_title("Flujo de trabajo — Círculo", "⭕"))
        pasos_circ = [
            ("1", "Ingresar coordenadas",
             "Escriba las coordenadas Este (X) y Norte (Y) del centro del círculo en metros UTM.",
             C['accent']),
            ("2", "Configurar radio",
             "Ingrese el radio en metros (0.25 m = diámetro 0.5 m). Las métricas teóricas "
             "se actualizan en tiempo real.",
             C['accent3']),
            ("3", "Seleccionar CRS y salida",
             "Elija el sistema de coordenadas, la carpeta de salida y el nombre del archivo. "
             "El nombre se actualiza automáticamente según el CRS seleccionado.",
             C['warn']),
            ("4", "Generar círculo",
             "Haga clic en «⭕ GENERAR CÍRCULO». Se crea el shapefile de un circulo "
             "para máxima precisión geométrica.",
             C['accent2']),
        ]
        for num, titulo, desc, color in pasos_circ:
            l3.addWidget(self._step_card(num, titulo, desc, color))

        l3.addStretch()
        tab3.setWidget(w3)
        tabs.addTab(tab3, "🚀 Paso a paso")

        # Tab 4: Acotaciones
        tab4 = QScrollArea()
        tab4.setWidgetResizable(True)
        w4 = QWidget()
        l4 = QVBoxLayout(w4)
        l4.setSpacing(16)
        l4.setContentsMargins(24, 20, 24, 20)

        l4.addWidget(self._section_title("Sistema de etiquetas automáticas", "📐"))
        l4.addWidget(self._card(
            "Cada polígono recibe un prefijo de letra (A, B, C, ..., Z, AA, AB...) "
            "y sus lados se numeran secuencialmente. El sistema es totalmente automático "
            "y consistente entre el log, el Excel y el shapefile.",
            color=C['accent']
        ))

        l4.addWidget(self._section_title("Nomenclatura de acotaciones", "🏷"))

        # Tabla visual de nomenclatura
        ejemplos = [
            ("Polígono 1", "A", ["A1", "A2", "A3", "A4"], "12.20 m", "15.65 m", "9.80 m", "11.40 m"),
            ("Polígono 2", "B", ["B1", "B2", "B3", "B4"], "11.90 m", "16.65 m", "10.20 m", "13.75 m"),
            ("Polígono 3", "C", ["C1", "C2", "C3"],       "20.10 m", "18.30 m", "22.55 m", "—"),
        ]
        for poly_name, prefix, labels, l1v, l2v, l3v, l4v in ejemplos:
            card = QFrame()
            card.setObjectName("card_frame")
            card_lay = QVBoxLayout(card)
            card_lay.setSpacing(6)
            # Cabecera
            hdr2 = QLabel(f"  ⬡  {poly_name}  —  Prefijo: {prefix}x")
            hdr2.setStyleSheet(f"color:{C['accent']}; font-weight:700; font-size:10pt; "
                                f"background:{C['panel2']}; border-radius:5px; padding:5px 10px;")
            card_lay.addWidget(hdr2)
            # Lados
            vals = [l1v, l2v, l3v, l4v]
            row_h = QHBoxLayout()
            for i, (lbl, val) in enumerate(zip(labels, vals)):
                if val == "—":
                    continue
                lbl_w = QLabel(f"  {lbl}  =  {val}  ")
                lbl_w.setStyleSheet(
                    f"background:{C['panel']}; border: 1px solid {C['border']}; "
                    f"border-radius:6px; padding:5px 12px; color:{C['text']}; "
                    "font-family: 'Consolas', monospace; font-size:9.5pt;"
                )
                row_h.addWidget(lbl_w)
            row_h.addStretch()
            card_lay.addLayout(row_h)
            l4.addWidget(card)

        l4.addWidget(self._section_title("Continuación para muchos polígonos", "♾"))
        l4.addWidget(self._card(
            "El sistema continúa automáticamente:\n"
            "• Polígonos 1–26   → A, B, C, … Z\n"
            "• Polígonos 27–52  → AA, AB, AC, … AZ\n"
            "• Polígonos 53+    → BA, BB, … y así sucesivamente\n\n"
            "Las etiquetas aparecen en: Registro de actividad (log), "
            "columna J del Excel y campo ETIQUETA del shapefile de lados.",
            color=C['accent3']
        ))

        l4.addStretch()
        tab4.setWidget(w4)
        tabs.addTab(tab4, "📐 Acotaciones")

        # Tab GIS: Panel de Herramientas GIS
        tab_gis = QScrollArea()
        tab_gis.setWidgetResizable(True)
        wg = QWidget()
        lg = QVBoxLayout(wg)
        lg.setSpacing(16)
        lg.setContentsMargins(24, 20, 24, 20)

        lg.addWidget(self._section_title("¿Qué es el Panel de Herramientas GIS?", "🧰"))
        lg.addWidget(self._card(
            "Es un panel lateral profesional ubicado a la DERECHA de la pestaña "
            "«🗺 Polígonos desde Excel». Reúne cuatro grupos de herramientas para "
            "validar, importar, exportar y analizar las geometrías. Permanece visible "
            "en todo momento dentro de la interfaz principal: no necesita abrir otra ventana.",
            color=C['accent']
        ))

        lg.addWidget(self._section_title("¿Cómo se activa?", "🔓"))
        lg.addWidget(self._card(
            "El panel inicia DESHABILITADO y muestra el aviso «⏳ Esperando generar "
            "shapefile…». En cuanto ejecuta «▶ GENERAR SHAPEFILES» con éxito, el panel "
            "se habilita por completo (aviso «✅ Activo · shapefile generado») y se carga "
            "automáticamente con sus polígonos y la validación.",
            color=C['accent3']
        ))
        lg.addWidget(self._table(
            ["Estado", "Indicador", "Qué significa"],
            [["Deshabilitado", "⏳ Esperando…", "Aún no se generan shapefiles; los botones están atenuados."],
             ["Habilitado", "✅ Activo", "Shapefile generado; todas las herramientas disponibles."]],
            header_color=C['accent2']
        ))

        lg.addWidget(self._section_title("¿Dónde encontrarlo?", "📍"))
        lg.addWidget(self._table(
            ["Acceso", "Ruta", "Acción"],
            [["Menú Vista", "Vista → 🧰 Mostrar/ocultar Panel…", "Muestra u oculta el panel lateral."],
             ["Menú Herramientas", "Herramientas → 🧰 Panel de Herramientas GIS", "Lo trae al frente en la pestaña Polígonos."],
             ["Cabecera del panel", "Botón ◀ / ▶", "Colapsa o expande el panel."],
             ["Cabecera del panel", "Botón ⤢", "Ensancha o reduce el ancho del panel."]],
            header_color=C['accent']
        ))

        # Pestaña VALIDAR
        lg.addWidget(self._section_title("Pestaña  ✔ VALIDAR", "✔"))
        lg.addWidget(self._card(
            "Ejecuta una validación geométrica automática sobre cada polígono y muestra "
            "los hallazgos en un informe con colores y en una tabla detallada.",
            color=C['accent']
        ))
        lg.addWidget(self._legend([
            ("🔴", "Error", C['danger']),
            ("🟠", "Advertencia", C['warn']),
            ("🟢", "Correcto", C['accent2']),
        ]))
        lg.addWidget(self._table(
            ["Revisión", _COL_SIMBOLO, "Descripción"],
            [["Vértices duplicados", "🟠→🟢", "Detecta y elimina puntos consecutivos repetidos (tolerancia 0.001 m)."],
             ["Orientación", "🟠→🟢", "Corrige el sentido de giro a antihorario (estándar Oracle Spatial)."],
             ["Auto-intersección", "🔴/🟢", "Detecta lados que se cruzan e intenta repararlos (buffer 0)."],
             ["Superposición", "🟠", "Avisa si dos polígonos se solapan e indica el área común."],
             ["Polígono mínimo", "🔴", "Marca como degenerado un anillo con área cero o < 3 vértices."]],
            header_color=C['accent']
        ))
        lg.addWidget(self._card(
            "Botones disponibles:\n"
            "• 🔧 Corregir todo — aplica las correcciones y regenera el shapefile.\n"
            "• 📄 Exportar informe — guarda el reporte de validación en .txt o .html.\n"
            "• 📍 Ir a fila — señala en el registro la fila del Excel que originó el error.",
            color=C['accent3']
        ))

        # Pestaña IMPORTAR
        lg.addWidget(self._section_title("Pestaña  📥 IMPORTAR", "📥"))
        lg.addWidget(self._card(
            "Carga capas externas para visualizarlas como referencia sobre el mapa de la "
            "Vista Previa. Cada formato requiere su librería; si falta, el botón se "
            "deshabilita y el tooltip indica qué instalar.",
            color=C['accent']
        ))
        lg.addWidget(self._table(
            ["Formato", "Extensión", "Requiere", "Notas"],
            [["GeoPackage", ".gpkg", "geopandas", "Permite elegir capa si el archivo trae varias."],
             ["GeoJSON", ".geojson", "geopandas", "Estándar web; reproyectable a otro EPSG."],
             ["Shapefile", ".shp", "geopandas", "Incluye sus archivos .dbf/.shx/.prj."],
             ["KML", ".kml", "fiona", "Formato de Google Earth."],
             ["CSV de puntos", ".csv", "—", "Detecta columnas X/Y automáticamente."],
             ["WKT", "texto", "shapely", "Geometría pegada en texto plano."]],
            header_color=C['accent2']
        ))
        lg.addWidget(self._card(
            "Cada capa importada aparece en una lista con controles 👁 (ver/ocultar), "
            "🎨 (cambiar color) y 🗑 (eliminar). Puede reproyectar al EPSG que indique.",
            color=C['accent3']
        ))

        # Pestaña EXPORTAR
        lg.addWidget(self._section_title("Pestaña  📤 EXPORTAR", "📤"))
        lg.addWidget(self._card(
            "Exporta los polígonos generados a múltiples formatos GIS y de intercambio, "
            "con opciones de CRS de salida, atributos, corrección aplicada, prefijo de "
            "nombre y resolución para imágenes.",
            color=C['accent']
        ))
        lg.addWidget(self._table(
            ["Formato", "Extensión", "Requiere", "Uso típico"],
            [["GeoPackage", ".gpkg", "geopandas", "Formato moderno recomendado para QGIS/ArcGIS."],
             ["GeoJSON", ".geojson", "—*", "Mapas web y APIs."],
             ["AutoCAD DXF", ".dxf", "ezdxf", "Una capa por polígono para CAD."],
             ["CSV (WKT)", ".csv", "—", "Geometría en texto, abrible en Excel."],
             ["KML", ".kml", "—*", "Visualización en Google Earth."],
             ["Imagen", ".png", "matplotlib", "Captura del mapa a 150/300/600 DPI."]],
            header_color=C['accent']
        ))
        lg.addWidget(self._card(
            "(*) GeoJSON y KML tienen modo alternativo sin geopandas. La opción "
            "«Aplicar correcciones» exporta la geometría ya validada y corregida.",
            color=C['warn']
        ))

        # Pestaña ANÁLISIS
        lg.addWidget(self._section_title("Pestaña  📊 ANÁLISIS", "📊"))
        lg.addWidget(self._card(
            "Calcula métricas por polígono y permite operaciones geométricas entre ellos. "
            "Los resultados temporales se dibujan en color naranja sobre la Vista Previa.",
            color=C['accent']
        ))
        lg.addWidget(self._table(
            ["Métrica", _COL_SIMBOLO, "Descripción"],
            [["Área", "▦", "Superficie en m² (o unidades del CRS)."],
             ["Perímetro", "⊏", "Longitud total del contorno."],
             ["Compacidad", "⬡", "4πA/P²: cercano a 1 = casi circular."],
             ["Vértices", "•", "Número de puntos distintos del anillo."],
             ["Centroide", "✛", "Coordenadas (Cx, Cy) del centro geométrico."]],
            header_color=C['accent2']
        ))
        lg.addWidget(self._table(
            ["Operación", _COL_SIMBOLO, "Resultado"],
            [["Unión", "∪", "Combina dos polígonos en uno."],
             ["Intersección", "∩", "Zona común a ambos polígonos."],
             ["Diferencia", "A − B", "Parte de A que no está en B."],
             ["Diferencia simétrica", "⊕", "Lo que NO comparten ambos."],
             ["Buffer", "◯", "Anillo de influencia a la distancia indicada."]],
            header_color=C['accent']
        ))
        lg.addWidget(self._card(
            "Botones extra: 📄 Exportar métricas a CSV, ✛ Centroides, ▭ Bounding boxes "
            "y 🧹 Limpiar overlays. Las operaciones geométricas requieren la librería shapely.",
            color=C['accent3']
        ))

        lg.addWidget(self._section_title("Modo degradado (sin librerías)", "🛡"))
        lg.addWidget(self._card(
            "Si falta alguna librería opcional, la app NO se cierra: los botones que la "
            "necesitan quedan deshabilitados con un tooltip que indica el comando de "
            "instalación. Para habilitar todas las funciones:\n\n"
            "pip install geopandas shapely fiona pyproj ezdxf simplekml matplotlib",
            color=C['warn']
        ))

        lg.addStretch()
        tab_gis.setWidget(wg)
        tabs.addTab(tab_gis, "🧰 Herramientas GIS")

        # Tab OCR/IA: Extracción de coordenadas con IA
        tab_ocr = QScrollArea()
        tab_ocr.setWidgetResizable(True)
        wo = QWidget()
        lo = QVBoxLayout(wo)
        lo.setSpacing(16)
        lo.setContentsMargins(24, 20, 24, 20)

        lo.addWidget(self._section_title("¿Qué es OCR / IA?", "🤖"))
        lo.addWidget(self._card(
            "Es un módulo que aprovecha modelos de IA externos (Qwen) para extraer "
            "automáticamente tablas de coordenadas a partir de la imagen de un plano "
            "catastral, y devolverlas en formato CSV listo para pegarse en el Excel "
            "que alimenta a Suite GIS. Ahorra horas de transcripción manual.",
            color=C['accent']
        ))

        lo.addWidget(self._section_title("¿Cómo se accede?", "📍"))
        lo.addWidget(self._table(
            ["Acceso", "Ruta", "Acción"],
            [["Menú", "OCR/IA → 🤖 Extraer coordenadas con IA…",
              "Abre la ventana con el prompt y los botones de acción."],
             ["Menú", "OCR/IA → 🌐 Abrir Qwen Chat",
              "Atajo directo al chat de la IA en el navegador."]],
            header_color=C['accent']
        ))

        lo.addWidget(self._section_title("Flujo de trabajo recomendado", "🚀"))
        pasos_ocr = [
            ("1", "Abrir la ventana OCR / IA",
             "Desde el menú OCR/IA → «🤖 Extraer coordenadas con IA…». Se mostrará el "
             "prompt predefinido, optimizado para extraer tablas catastrales con MODO A "
             "(con MZ/LOTE/DESTINO) y MODO B (sin metadatos).",
             C['accent']),
            ("2", "Copiar el prompt",
             "Pulse «📋 Copiar Prompt». El texto se copia al portapapeles y un mensaje "
             "verde confirma la operación.",
             C['accent3']),
            ("3", "Abrir Qwen Chat",
             "Pulse «🌐 Abrir Qwen Chat». Se abre la dirección "
             "https://chat.qwen.ai/c/new-chat en su navegador predeterminado.",
             C['warn']),
            ("4", "Subir la imagen del plano",
             "En el chat, adjunte la imagen del plano catastral (PNG, JPG o PDF). "
             "Asegúrese de que las tablas de coordenadas sean legibles.",
             C['accent2']),
            ("5", "Pegar el prompt y enviar",
             "Pegue el prompt copiado (Ctrl+V) y envíe el mensaje. La IA devolverá el "
             "CSV con todas las tablas detectadas en la imagen.",
             C['accent']),
            ("6", "Copiar el CSV al Excel",
             "Seleccione el texto CSV de la respuesta, péguelo en una hoja de Excel "
             "(usando «Texto en columnas» con separador «;») y guarde como .xlsx. Ese "
             "archivo ya puede usarse en «🗺 Polígonos desde Excel» o «🧩 Lotización».",
             C['accent2']),
        ]
        for num, titulo, desc, color in pasos_ocr:
            lo.addWidget(self._step_card(num, titulo, desc, color))

        lo.addWidget(self._section_title("Modos de extracción", "🔀"))
        lo.addWidget(self._table(
            ["Modo", "Cuándo", "Primera línea del CSV"],
            [["MODO A",
              "La imagen tiene celdas MZ / LOTE / DESTINO escritas explícitamente.",
              "MZ;[valor];LOTE;[valor];DESTINO;[valor]"],
             ["MODO B",
              "La imagen NO tiene celdas separadas de MZ / LOTE / DESTINO.",
              "VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE"]],
            header_color=C['accent2']
        ))

        lo.addWidget(self._section_title("Recomendaciones de calidad", "💡"))
        lo.addWidget(self._card(
            "• Use imágenes nítidas y con buena resolución (idealmente ≥ 200 DPI).\n"
            "• Recorte la imagen a la zona del cuadro de datos técnicos cuando sea posible.\n"
            "• Verifique manualmente los decimales en coordenadas críticas (P, Q, R…).\n"
            "• Revise la columna Distancia: la IA puede aproximar si la imagen está borrosa.\n"
            "• Si la IA omite filas, repita la consulta indicando «Faltan filas, revisa».",
            color=C['accent3']
        ))

        lo.addWidget(self._section_title("Privacidad y datos", "🔒"))
        lo.addWidget(self._card(
            "La imagen y el prompt se envían al servicio externo Qwen Chat. Suite GIS "
            "NO almacena ni intercepta la información: la ventana solo facilita el "
            "envío. Revise los términos de uso de la IA antes de subir planos sensibles "
            "o información catastral confidencial.",
            color=C['warn']
        ))

        lo.addStretch()
        tab_ocr.setWidget(wo)
        tabs.addTab(tab_ocr, "🤖 OCR / IA")

        # Tab: Novedades v1.0.2
        tab_nov = QScrollArea()
        tab_nov.setWidgetResizable(True)
        w_nov = QWidget()
        ln = QVBoxLayout(w_nov)
        ln.setSpacing(14)
        ln.setContentsMargins(24, 20, 24, 20)

        ln.addWidget(self._section_title(
            "Novedades de la versión v1.0.2", "✨"))
        ln.addWidget(self._card(
            "Esta versión incorpora la asignación asistida de Manzana y Lote, "
            "el autocompletado del Excel, la actualización automática del "
            "informe de lotización y varias correcciones en el Visor Mapa "
            "Base. A continuación se explica cada novedad con ejemplos.",
            color=C['accent2']))

        # 1) Asignar Manzana y Lote
        ln.addWidget(self._section_title(
            "1 · Asignar Manzana y Lote a registros incompletos", "🧩"))
        ln.addWidget(self._card(
            "Cuando un lote no tiene asignada la Manzana, el Lote o ambos, "
            "ahora puede completarlos con un asistente moderno, desde dos "
            "lugares:", color=C['accent3']))
        ln.addWidget(self._step_card(
            "1", "Desde «Agregar Destino» (Completar Destino de los Lotes)",
            "Haga DOBLE CLIC sobre el título del lote que aparezca sin "
            "Manzana/Lote (marcado en 🔴). Se abrirá una ventana emergente "
            "para elegir o escribir la Manzana y el número de Lote.",
            C['accent']))
        ln.addWidget(self._step_card(
            "2", "Desde la Visualización GIS de Lotización",
            "En el árbol «Polígonos Visibles», haga DOBLE CLIC sobre el lote "
            "a corregir. Se abre el mismo asistente y el cambio se refleja al "
            "instante en el mapa y en el resumen.",
            C['accent3']))
        ln.addWidget(self._legend([
            ("🟢", "Manzana y Lote asignados", C['success']),
            ("🔴", "Falta Manzana o Lote", C['danger']),
            ("🟡", "Editado recientemente", C['warn']),
        ]))

        # 2) Autocompletado del Excel
        ln.addWidget(self._section_title(
            "2 · Autocompletado automático del Excel", "📊"))
        ln.addWidget(self._card(
            "Al guardar la asignación, la información se actualiza en la "
            "aplicación Y las celdas vacías correspondientes del Excel se "
            "completan automáticamente. Estas son las columnas afectadas:",
            color=C['accent']))
        ln.addWidget(self._table(
            ["Dato", "Columna del Excel", "Comportamiento"],
            [
                ["Manzana", "B", "Se escribe si está vacía; se corrige si usa el asistente"],
                ["Lote", "D", "Se escribe si está vacío; se corrige si usa el asistente"],
                ["Destino", "F", "Se rellena solo si la celda está vacía"],
            ],
            header_color=C['accent2']))
        ln.addWidget(self._card(
            "Ejemplo: si el lote de la fila 42 tenía la Manzana vacía y usted "
            "asigna «Manzana C, Lote 7», la aplicación escribirá «C» en la "
            "celda B42 y «7» en la D42 del archivo original.",
            color=C['accent3']))

        # 3) Aviso de Excel abierto
        ln.addWidget(self._section_title(
            "3 · Aviso cuando el Excel está abierto", "🔒"))
        ln.addWidget(self._card(
            "Si el archivo de Excel está abierto, no se puede guardar. En ese "
            "caso aparece un aviso claro pidiendo cerrarlo. Una vez cerrado, "
            "repita la operación y los cambios se guardarán correctamente.",
            color=C['warn']))

        # 4) Informe / resumen actualizado
        ln.addWidget(self._section_title(
            "4 · Resumen e informe siempre actualizados", "🔄"))
        ln.addWidget(self._card(
            "El panel «RESUMEN — Detalle por polígono» (antes «RESUMEN EN "
            "VIVO») y el informe HTML exportado de Lotización se actualizan "
            "automáticamente según las Manzanas y Lotes del Excel y los "
            "corregidos en el programa. Pulse «🔄 Actualizar» para forzar el "
            "recálculo en cualquier momento.",
            color=C['accent2']))

        # 5) Visor Mapa Base
        ln.addWidget(self._section_title(
            "5 · Correcciones del Visor Mapa Base (Geoportal)", "🗺"))
        ln.addWidget(self._table(
            ["Mejora", "Detalle"],
            [
                ["Etiquetas ↔ polígonos",
                 "Al quitar las etiquetas de área/perímetro, los polígonos ya NO desaparecen del mapa."],
                ["Resaltado suave",
                 "Al activar las etiquetas, el polígono se marca con un color suave para identificarlo."],
                ["Fuente por defecto",
                 "El tamaño de fuente de las etiquetas es ahora de 14 pt."],
                ["Integración .exe",
                 "El visor se abre integrado, sin depender de tener Python instalado."],
            ],
            header_color=C['accent']))

        ln.addStretch()
        tab_nov.setWidget(w_nov)
        tabs.addTab(tab_nov, "✨ Novedades v1.0.2")

        # Tab 5: Solución de problemas
        tab5 = QScrollArea()
        tab5.setWidgetResizable(True)
        w5 = QWidget()
        l5 = QVBoxLayout(w5)
        l5.setSpacing(14)
        l5.setContentsMargins(24, 20, 24, 20)

        l5.addWidget(self._section_title("Problemas frecuentes y soluciones", "🔧"))

        problemas = [
            ("❌  Shapefile ya existe",
             "Cambie el nombre base del shapefile o elimine el archivo anterior en la carpeta.",
             C['danger']),
            ("❌  Área / perímetro = 0",
             "Verifique que las coordenadas estén en metros (UTM), NO en grados decimales. "
             "Los valores UTM típicos para Perú están en el rango 6,000 m – 900,000 m.",
             C['danger']),
            ("⚠️  No se genera hoja 'Coord'",
             "El archivo debe estar en formato .xlsx (no .xls). Guarde el Excel en "
             "formato más reciente y vuelva a intentarlo.",
             C['warn']),
            ("⚠️  Error de geometría",
             "Compruebe que los vértices no estén duplicados y que no formen una "
             "geometría autointersectante (polígono con lados que se cruzan).",
             C['warn']),
            ("⚠️  REF. INCOMPLETA",
             "Algunas filas de la columna de referencia están vacías. Complete todos "
             "los valores de referencia o deje la columna en blanco para omitir verificación.",
             C['warn']),
            ("ℹ️  SIN REFERENCIA",
             "No se especificó columna de referencia o la columna indicada no existe. "
             "El shapefile se generará igualmente; el estado es informativo.",
             C['accent']),
            ("ℹ️  Librerías faltantes",
             "Instale las dependencias con:\n"
             "pip install PySide6 openpyxl geopandas shapely fiona pyproj",
             C['accent3']),
            ("ℹ️  El Panel GIS está atenuado",
             "Es normal antes de generar el shapefile. Ejecute «▶ GENERAR SHAPEFILES»; "
             "el panel pasará a «✅ Activo» y se habilitarán todas sus herramientas.",
             C['accent']),
            ("ℹ️  No veo el Panel de Herramientas GIS",
             "Actívelo desde el menú Vista → «🧰 Mostrar/ocultar Panel de Herramientas GIS» "
             "o desde Herramientas → «🧰 Panel de Herramientas GIS». Si está colapsado, "
             "pulse el botón ▶ de su cabecera para expandirlo.",
             C['accent']),
            ("⚠️  Botón de exportar/importar deshabilitado",
             "Falta la librería de ese formato. El tooltip del botón indica qué instalar "
             "(p. ej. ezdxf para DXF, simplekml para KML, geopandas para GPKG).",
             C['warn']),
        ]
        for titulo, desc, color in problemas:
            l5.addWidget(self._card_titled(titulo, desc, color))

        l5.addStretch()
        tab5.setWidget(w5)
        tabs.addTab(tab5, "🔧 Solución de problemas")

        # Botón cerrar
        btn_frame = QFrame()
        btn_frame.setStyleSheet(f"background:{C['bg']}; border-top: 1px solid {C['border']};")
        btn_lay = QHBoxLayout(btn_frame)
        btn_lay.setContentsMargins(20, 10, 20, 10)
        btn_lay.addStretch()
        btn = QPushButton("✖  Cerrar")
        btn.setFixedWidth(140)
        btn.setObjectName("btn_dark")
        btn.clicked.connect(self.close)
        btn_lay.addWidget(btn)
        lay.addWidget(btn_frame)

    # Helpers de construcción
    def _celda_cabecera(self, texto, columna, total, header_color):
        """Crea una celda de cabecera de tabla con esquinas redondeadas."""
        lbl = QLabel(f"  {texto}  ")
        radio_izq = 6 if columna == 0 else 0
        radio_der = 6 if columna == total - 1 else 0
        lbl.setStyleSheet(
            f"background:{header_color}; color:white; font-weight:800; "
            "font-size:9pt; padding:7px 8px; "
            f"border-top-left-radius:{radio_izq}px; "
            f"border-top-right-radius:{radio_der}px;")
        return lbl

    def _celda_dato(self, texto, columna, fondo):
        """Crea una celda de datos; la primera columna va en negrita."""
        lbl = QLabel(f"  {texto}  ")
        lbl.setWordWrap(True)
        weight = "700" if columna == 0 else "400"
        col = C['text'] if columna == 0 else C['text_dim']
        lbl.setStyleSheet(
            f"background:{fondo}; color:{col}; font-weight:{weight}; "
            "font-size:9pt; padding:6px 8px;")
        return lbl

    def _table(self, headers, rows, header_color=None):
        """Construye una tabla visual con cabecera coloreada y filas alternas."""
        header_color = header_color or C['accent']
        wrap = QFrame()
        wrap.setObjectName("card_frame")
        wrap.setStyleSheet(
            f"QFrame#card_frame {{ background:{C['card_bg']}; "
            f"border:1px solid {C['border']}; border-radius:8px; }}")
        g = QGridLayout(wrap)
        g.setSpacing(0)
        g.setContentsMargins(2, 2, 2, 2)
        for c, h in enumerate(headers):
            g.addWidget(self._celda_cabecera(h, c, len(headers), header_color), 0, c)
        for r, row in enumerate(rows, start=1):
            bg = C['panel'] if r % 2 else C['panel2']
            for c, cell in enumerate(row):
                g.addWidget(self._celda_dato(cell, c, bg), r, c)
        for c in range(len(headers)):
            g.setColumnStretch(c, 1)
        return wrap

    def _legend(self, items):
        """Fila de chips de leyenda: items = [(simbolo, texto, color), ...]."""
        wrap = QFrame()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(8)
        for sym, txt, color in items:
            chip = QLabel(f"  {sym}  {txt}  ")
            chip.setStyleSheet(
                f"background:{C['panel2']}; color:{C['text']}; "
                f"border-left:4px solid {color}; border-radius:6px; "
                "padding:5px 10px; font-size:9pt; font-weight:600;")
            row.addWidget(chip)
        row.addStretch()
        return wrap

    def _section_title(self, texto: str, icon: str = "") -> QLabel:
        lbl = QLabel(f"  {icon}  {texto}" if icon else f"  {texto}")
        lbl.setStyleSheet(
            f"font-size: 12pt; font-weight: 800; color: {C['text']};"
            "padding: 8px 4px 4px 4px; letter-spacing: 0.3px;"
        )
        return lbl

    def _card(self, texto: str, color: str = None) -> QFrame:
        card = QFrame()
        card.setObjectName("card_frame")
        border_color = color or C['border']
        card.setStyleSheet(
            f"QFrame#card_frame {{ background: {C['card_bg']}; "
            f"border-left: 4px solid {border_color}; "
            f"border-radius: 8px; padding: 4px; }}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lbl = QLabel(texto)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(f"color: {C['text']}; font-size: 9.5pt; line-height: 1.6;")
        lay.addWidget(lbl)
        return card

    def _card_titled(self, titulo: str, desc: str, color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("card_frame")
        card.setStyleSheet(
            f"QFrame#card_frame {{ background: {C['card_bg']}; "
            f"border: 1px solid {C['border']}; "
            f"border-left: 4px solid {color}; "
            f"border-radius: 8px; }}"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(5)
        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(f"color: {color}; font-weight: 700; font-size: 10pt;")
        lbl_d = QLabel(desc)
        lbl_d.setWordWrap(True)
        lbl_d.setStyleSheet(f"color: {C['text_dim']}; font-size: 9pt; line-height: 1.5;")
        lay.addWidget(lbl_t)
        lay.addWidget(lbl_d)
        return card

    def _step_card(self, num: str, titulo: str, desc: str, color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("card_frame")
        card.setStyleSheet(
            f"QFrame#card_frame {{ background: {C['card_bg']}; "
            f"border: 1px solid {C['border']}; border-radius: 10px; }}"
        )
        row = QHBoxLayout(card)
        row.setContentsMargins(10, 10, 14, 10)
        row.setSpacing(14)
        # Número
        num_lbl = QLabel(num)
        num_lbl.setFixedSize(38, 38)
        num_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        num_lbl.setStyleSheet(
            f"background: {color}; color: white; font-weight: 800; "
            "font-size: 14pt; border-radius: 19px;"
        )
        # Texto
        txt_w = QWidget()
        txt_l = QVBoxLayout(txt_w)
        txt_l.setSpacing(3)
        txt_l.setContentsMargins(0, 0, 0, 0)
        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(f"color: {C['text']}; font-weight: 700; font-size: 10pt;")
        lbl_d = QLabel(desc)
        lbl_d.setWordWrap(True)
        lbl_d.setStyleSheet(f"color: {C['text_dim']}; font-size: 9pt; line-height: 1.5;")
        txt_l.addWidget(lbl_t)
        txt_l.addWidget(lbl_d)
        row.addWidget(num_lbl)
        row.addWidget(txt_w, stretch=1)
        return card


