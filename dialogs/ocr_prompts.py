# -*- coding: utf-8 -*-
"""
Prompts para la extracción de coordenadas con OCR/IA.
Catálogo centralizado de prompts para el módulo «OCR / IA».
Cada prompt está diseñado para que un modelo de IA (Qwen) extraiga, a partir
de la imagen de un plano catastral, tablas de coordenadas en formato CSV listo
para pegar en el Excel que alimenta a Suite GIS.
Se ofrecen tres variantes según el tipo de salida que necesite el usuario:
• general      → Polígonos en general (Vértice/Lado/Distancia/Ángulo/E/N).
• coordenadas  → Únicamente coordenadas Este/Norte (con o sin vértices).
• lotizaciones → Tablas de lotes con metadatos MZ / LOTE / DESTINO.
La estructura `OCR_PROMPTS` es una lista de diccionarios para que la interfaz
pueda construir dinámicamente el selector sin tener que conocer los textos.
"""
from __future__ import annotations


# URL configurable de la plataforma de IA
QWEN_URL = "https://chat.qwen.ai/c/new-chat"


# PROMPT 1 — POLÍGONOS EN GENERAL
PROMPT_GENERAL = r'''Eres un experto en Catastro y topografía. Analiza la imagen y extrae TODAS las tablas de coordenadas con MÁXIMA PRECISIÓN. Sin omitir ningún dato.
═══════════════════════════════════════════════════════════════

PASO 1 — IDENTIFICAR Y NORMALIZAR ENCABEZADOS

═══════════════════════════════════════════════════════════════

Reconoce estas variantes y NORMALÍZALAS así:

| Encuentras              | Escribes como    |
|-------------------------|------------------|
| VERTICE/Vértice/PUNTO   | VERTICE          |
| LADO                    | LADO             |
| DISTANCIA/Dist/DIST     | DISTANCIA        |
| ANGULOS/Angulo/Ángulos  | ANGULOS          |
| ANGULO INTERNO          | ANG. INTERNO     |
| RUMBO/AZIMUT/Bearing    | RUMBO            |
| ESTE/X/ESTE (X)         | ESTE             |
| NORTE/Y/NORTE (Y)       | NORTE            |
| Elevación/Cota/Z        | COTA             |
═══════════════════════════════════════════════════════════════

PASO 2 — EXTRAER DATOS CON PRECISIÓN

═══════════════════════════════════════════════════════════════

REGLAS CRÍTICAS:

Extrae TODAS las filas de datos sin omitir ninguna
NO incluyas filas de TOTAL, SUMA o filas de resumen/cierre
Preserva EXACTAMENTE los valores numéricos (incluyendo decimales)
Mantén el formato de ángulos: "94°36'51"" (con °, ', ")
Corrige errores OCR comunes: O→0, l→1, S→5 en contextos numéricos
NO redondees ni modifiques los valores de coordenadas

═══════════════════════════════════════════════════════════════

FORMATO DE SALIDA OBLIGATORIO (CSV con punto y coma)

═══════════════════════════════════════════════════════════════
Cada tabla tiene EXACTAMENTE esta estructura:
LÍNEA 1 — Encabezados de columnas:

VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE
LÍNEAS 2+ — Filas de datos (una por vértice):

[vertice];[lado];[distancia];"[ángulo]";[este];[norte]
SEPARACIÓN entre tablas: DOS líneas en blanco obligatorias.
═══════════════════════════════════════════════════════════════

EJEMPLO DE SALIDA CORRECTA:

═══════════════════════════════════════════════════════════════
VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE
P;P-Q;9.08;"94°36'51""";630644.0824;8605808.4413
Q;Q-R;21.48;"86°55'9""";630636.5359;8605813.4880
R;R-S;10.41;"110°48'28""";630649.4209;8605830.6783
S;S-P;24.70;"67°39'32""";630659.4206;8605827.8023

VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE
T;T-P;7.60;"95°25'29""";630650.3969;8605804.2185
P;P-S;24.70;"85°23'9""";630644.0824;8605808.4413
S;S-U;8.54;"112°20'28""";630659.4206;8605827.8023
U;U-V;7.19;"67°19'10""";630667.6282;8605825.4417
V;V-T;20.15;"179°31'43""";630663.1289;8605819.8309
═══════════════════════════════════════════════════════════════

REGLAS FINALES OBLIGATORIAS:

═══════════════════════════════════════════════════════════════

✓ Devuelve ÚNICAMENTE el CSV, sin explicaciones adicionales
✓ SIN markdown, SIN bloques de código, SIN texto introductorio
✓ NO incluyas filas TOTAL ni filas de cierre/resumen
✓ NO agregues metadatos de manzana, lote ni destino
✓ Comienza directamente con la línea de encabezados: VERTICE;LADO;...
✓ Separa cada tabla con DOS líneas en blanco
✓ Los ángulos van entre comillas dobles: "94°36'51""
✓ Respeta el orden original de columnas de cada tabla

Extrae ahora TODAS las tablas de la imagen siguiendo estas instrucciones exactas.'''


# PROMPT 2 — SOLO COORDENADAS (Este / Norte)
PROMPT_COORDENADAS = r'''Eres un experto en Catastro y topografía. Analiza la imagen y extrae TODAS las tablas de coordenadas con MÁXIMA PRECISIÓN. Sin omitir ningún dato.

═══════════════════════════════════════════════════════════════
PASO 1 — IDENTIFICAR EL TÍTULO DE CADA TABLA
═══════════════════════════════════════════════════════════════
Cada tabla puede tener un título identificador antes de los encabezados de columna. Reconócelo y extráelo (ejemplos: "POLIGONO INTERNO Nº 68 DE LA ZONA 3-A1-2", "POLIGONO Nº 68", "ZONA 1", "ZONA 1-A", etc.).

REGLAS DEL TÍTULO:
- Si el título empieza con palabras redundantes como "VERTICES DEL", "VÉRTICES DE", "VERTICES", elimínalas y comienza el título desde "POLIGONO", "ZONA" o la palabra clave principal.
  Ejemplo: "VERTICES DEL POLIGONO INTERNO Nº 65 DE LA ZONA 3-A1-2" → "POLIGONO INTERNO Nº 65 DE LA ZONA 3-A1-2"
- Conserva el resto del título EXACTAMENTE como aparece, sin abreviar ni reformular.
- Si la tabla NO tiene ningún título, deja esa línea VACÍA (línea en blanco), pero NO inventes ni deduzcas un título.
- NO uses como título textos de pie de tabla, notas o frases descriptivas (ej: "La totalidad de los vertices...").

═══════════════════════════════════════════════════════════════
PASO 2 — DETECTAR SI LA TABLA TIENE O NO COLUMNA DE VÉRTICES
═══════════════════════════════════════════════════════════════
Antes de extraer, determina el TIPO de tabla:

CASO A — CON VÉRTICES: La tabla tiene una columna identificadora de vértices (números como 19, 59; letras como A, B; o códigos alfanuméricos como P1, AM, MN) además de las coordenadas ESTE y NORTE.

CASO B — SIN VÉRTICES: La tabla SOLO tiene las columnas de coordenadas ESTE y NORTE, sin ninguna columna de identificador de vértice. Cada fila contiene únicamente dos valores numéricos (este y norte).

IMPORTANTE: NO inventes ni numeres vértices que no existen. Si no hay columna de vértices en la imagen, es CASO B.
═══════════════════════════════════════════════════════════════
PASO 3 — IDENTIFICAR Y NORMALIZAR ENCABEZADOS DE COLUMNA
═══════════════════════════════════════════════════════════════
Reconoce estas variantes y NORMALÍZALAS así:

| Encuentras                    | Escribes como |
|-------------------------------|---------------|
| VERTICE/VERTICES/Vértice/PUNTO| VERTICES      |
| ESTE/X/ESTE (X)               | ESTE          |
| NORTE/Y/NORTE (Y)             | NORTE         |

Extrae ÚNICAMENTE las columnas de coordenadas (y la de vértices si existe).
IGNORA cualquier otra columna (LADO, DISTANCIA, ÁNGULO, COTA, etc.) si existiera.
═══════════════════════════════════════════════════════════════
PASO 4 — EXTRAER DATOS CON PRECISIÓN
═══════════════════════════════════════════════════════════════
REGLAS CRÍTICAS:
- Extrae TODAS las filas de datos sin omitir ninguna.
- En CASO A, el VÉRTICE puede ser de CUALQUIER tipo: número (19, 59), letra (A, B), o código alfanumérico (P1, AM, MN). Cópialo TAL CUAL.
- NO incluyas filas de TOTAL, SUMA, cierre o resumen.
- NO incluyas pies de tabla, notas ni frases descriptivas.
- Preserva EXACTAMENTE los valores numéricos, incluyendo TODOS los decimales.
- Corrige errores OCR comunes solo en contexto numérico: O→0, l→1, S→5.
- NO redondees ni modifiques los valores de coordenadas.
- NO inventes datos: si un valor no es legible, déjalo vacío, pero nunca lo deduzcas.
═══════════════════════════════════════════════════════════════
FORMATO DE SALIDA OBLIGATORIO (CSV con punto y coma)
═══════════════════════════════════════════════════════════════
La estructura DEPENDE del tipo de tabla detectado:

- CASO A (CON VÉRTICES) — tres columnas:
LÍNEA 1 — Título de la tabla (o línea vacía si no hay título)
LÍNEA 2 — Encabezados: VERTICES;ESTE;NORTE
LÍNEAS 3+ — Filas: [vertice];[este];[norte]

- CASO B (SIN VÉRTICES) — columna A vacía, sin encabezado VERTICES:
LÍNEA 1 — Título de la tabla (o línea vacía si no hay título)
LÍNEA 2 — Encabezados: ;ESTE;NORTE
LÍNEAS 3+ — Filas: ;[este];[norte]

En el CASO B, la primera posición (columna A) SIEMPRE va vacía antes del primer punto y coma, tanto en el encabezado como en cada fila de datos. NO se escribe la palabra "VERTICES" en el encabezado.

SEPARACIÓN entre tablas: DOS líneas en blanco obligatorias.
Respeta SIEMPRE el orden de columnas: VERTICES(o vacío);ESTE;NORTE
═══════════════════════════════════════════════════════════════
EJEMPLO CASO A (con título y con vértices):
═══════════════════════════════════════════════════════════════
POLIGONO INTERNO Nº 65 DE LA ZONA 3-A1-2
VERTICES;ESTE;NORTE
30;636793.2093;8847083.9969
225;636572.8703;8846591.8240
419;636042.2328;8846234.0778

═══════════════════════════════════════════════════════════════
EJEMPLO CASO B (con título y SIN vértices):
═══════════════════════════════════════════════════════════════
ZONA 1-A
;ESTE;NORTE
;636660.5991;8847450.0922
;636542.0917;8847312.9084
;636518.0662;8847101.2671


═══════════════════════════════════════════════════════════════
EJEMPLO CASO B (SIN título y SIN vértices — primera línea vacía):
═══════════════════════════════════════════════════════════════
;ESTE;NORTE
;644140.0002;8984050.0000
;644200.0002;8983900.0000


═══════════════════════════════════════════════════════════════
EJEMPLO CASO A (sin título y con vértices — primera línea vacía):
═══════════════════════════════════════════════════════════════
VERTICES;ESTE;NORTE
A;636660.5991;8847450.0922
B;636542.0917;8847312.9084
═══════════════════════════════════════════════════════════════
REGLAS FINALES OBLIGATORIAS:
═══════════════════════════════════════════════════════════════
✓ Devuelve ÚNICAMENTE el CSV, sin explicaciones adicionales.
✓ SIN markdown, SIN bloques de código, SIN texto introductorio.
✓ Detecta correctamente si cada tabla es CASO A (con vértices) o CASO B (sin vértices).
✓ En CASO B: columna A vacía y SIN encabezado "VERTICES" (encabezado: ;ESTE;NORTE).
✓ NUNCA inventes ni numeres vértices que no aparecen en la imagen.
✓ Elimina del título palabras redundantes iniciales como "VERTICES DEL".
✓ NO incluyas filas TOTAL ni filas de cierre/resumen.
✓ NO incluyas pies de tabla ni notas descriptivas.
✓ Conserva el título EXACTO (salvo la limpieza indicada); si no existe, deja la línea vacía y NO lo inventes.
✓ Separa cada tabla con DOS líneas en blanco.
✓ Respeta el orden de columnas: VERTICES(o vacío);ESTE;NORTE

Extrae ahora TODAS las tablas de la imagen siguiendo estas instrucciones exactas.'''


# PROMPT 3 — LOTIZACIONES (MZ / LOTE / DESTINO)
PROMPT_LOTIZACIONES = r'''Eres un experto en Catastro y topografía. Analiza la imagen y extrae TODAS las tablas de coordenadas con MÁXIMA PRECISIÓN. Sin omitir ningún dato.

═══════════════════════════════════════════════════════════════
PASO 1 — IDENTIFICAR METADATOS DE CADA TABLA
═══════════════════════════════════════════════════════════════
Antes de cada tabla, busca metadatos como:
- MZ / MANZANA → valor de la manzana (ej: L, R, A, E)
- LOTE → número de lote (ej: 7, 8, 4)
- DESTINO → uso del lote (ej: VIVIENDA, COMERCIO)

REGLAS:
- Si encuentras el valor, escríbelo exactamente como aparece
- Si NO encuentras algún campo, déjalo VACÍO (no inventes datos)
- NUNCA combines estos metadatos en una sola línea de texto como título

═══════════════════════════════════════════════════════════════
PASO 2 — IDENTIFICAR Y NORMALIZAR ENCABEZADOS
═══════════════════════════════════════════════════════════════
Reconoce estas variantes y NORMALÍZALAS así:

| Encuentras              | Escribes como    |
|-------------------------|------------------|
| VERTICE/Vértice/PUNTO   | VERTICE          |
| LADO                    | LADO             |
| DISTANCIA/Dist/DIST     | DISTANCIA        |
| ANGULOS/Angulo/Ángulos  | ANGULOS          |
| ANGULO INTERNO          | ANG. INTERNO     |
| RUMBO/AZIMUT/Bearing    | RUMBO            |
| ESTE/X/ESTE (X)         | ESTE             |
| NORTE/Y/NORTE (Y)       | NORTE            |
| Elevación/Cota/Z        | COTA             |

═══════════════════════════════════════════════════════════════
PASO 3 — EXTRAER DATOS CON PRECISIÓN
═══════════════════════════════════════════════════════════════
REGLAS CRÍTICAS:
1. Extrae TODAS las filas de datos sin omitir ninguna
2. NO incluyas filas de TOTAL, SUMA, o filas de resumen/cierre
3. Preserva EXACTAMENTE los valores numéricos (incluyendo decimales)
4. Mantén el formato de ángulos: "94°36'51"" (con °, ', ")
5. Corrige errores OCR comunes: O→0, l→1, S→5 en contextos numéricos
6. NO redondees ni modifiques los valores de coordenadas

═══════════════════════════════════════════════════════════════
FORMATO DE SALIDA OBLIGATORIO (CSV con punto y coma)
═══════════════════════════════════════════════════════════════

Cada tabla tiene EXACTAMENTE esta estructura:

LÍNEA 1 — Metadatos en una sola línea con etiquetas y valores intercalados:
MZ;[valor];LOTE;[valor];DESTINO;[valor]

→ Si DESTINO no aparece en la imagen, escribe solo: MZ;[valor];LOTE;[valor];DESTINO;
→ Si MZ no aparece, escribe: MZ;;LOTE;[valor];DESTINO;[valor]
→ NUNCA omitas las etiquetas MZ, LOTE, DESTINO

LÍNEA 2 — Encabezados de columnas:
VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE

LÍNEAS 3+ — Filas de datos (una por vértice):
[vertice];[lado];[distancia];"[ángulo]";[este];[norte]

SEPARACIÓN entre tablas: DOS líneas en blanco obligatorias.

═══════════════════════════════════════════════════════════════
EJEMPLO DE SALIDA CORRECTA:
═══════════════════════════════════════════════════════════════

MZ;E;LOTE;4;DESTINO;
VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE
P;P-Q;9.08;"94°36'51""";630644.0824;8605808.4413
Q;Q-R;21.48;"86°55'9""";630636.5359;8605813.4880
R;R-S;10.41;"110°48'28""";630649.4209;8605830.6783
S;S-P;24.70;"67°39'32""";630659.4206;8605827.8023


MZ;L;LOTE;7;DESTINO;VIVIENDA
VERTICE;LADO;DISTANCIA;ANG. INTERNO;ESTE;NORTE
P15;P15-P17;7.98;"89°59'60.00""";622915.4480;8622928.7866
P17;P17-P18;24.87;"90°1'11.92""";622910.1794;8622922.7916
P18;P18-P16;7.99;"89°4'37.34""";622891.4958;8622939.1996
P16;P16-P15;24.74;"90°54'10.75""";622896.8647;8622945.1181

═══════════════════════════════════════════════════════════════
REGLAS FINALES OBLIGATORIAS:
═══════════════════════════════════════════════════════════════
✓ Devuelve ÚNICAMENTE el CSV, sin explicaciones adicionales
✓ SIN markdown, SIN bloques de código, SIN texto introductorio
✓ NO incluyas filas TOTAL ni filas de cierre/resumen
✓ Metadatos SIEMPRE en formato: MZ;[val];LOTE;[val];DESTINO;[val]
✓ Separa cada tabla con DOS líneas en blanco
✓ Si un metadato no aparece en la imagen, déjalo vacío pero mantén la etiqueta
✓ Los ángulos van entre comillas dobles: "94°36'51""
✓ Respeta el orden original de columnas de cada tabla

Extrae ahora TODAS las tablas de la imagen siguiendo estas instrucciones exactas.'''


# Catálogo de prompts disponible para la interfaz
# Cada entrada describe un prompt para que el selector de la UI lo muestre.
#   key     → identificador interno
#   icon    → emoji ilustrativo
#   title   → nombre corto mostrado en el botón/pestaña
#   desc    → descripción breve mostrada bajo el título
#   prompt  → texto completo del prompt
OCR_PROMPTS = [
    {
        "key":    "general",
        "icon":   "🗺",
        "title":  "Polígonos en General",
        "desc":   "Vértice · Lado · Distancia · Ángulo · Este · Norte",
        "prompt": PROMPT_GENERAL,
    },
    {
        "key":    "coordenadas",
        "icon":   "📍",
        "title":  "Solo Coordenadas",
        "desc":   "Únicamente columnas Este / Norte (con o sin vértices)",
        "prompt": PROMPT_COORDENADAS,
    },
    {
        "key":    "lotizaciones",
        "icon":   "🏘",
        "title":  "Lotizaciones",
        "desc":   "Tablas de lotes con metadatos MZ · LOTE · DESTINO",
        "prompt": PROMPT_LOTIZACIONES,
    },
]


def get_prompt(key: str) -> str:
    """Devuelve el texto del prompt asociado a `key` (o el general por defecto)."""
    for item in OCR_PROMPTS:
        if item["key"] == key:
            return item["prompt"]
    return PROMPT_GENERAL
