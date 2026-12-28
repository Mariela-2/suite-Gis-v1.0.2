/*
   GeoTaller Pro — lógica del visor (cliente) sobre MapLibre GL JS.
   Renderiza el mapa base satelital, dibuja y gestiona los polígonos
   cargados, calcula área y perímetro con Turf.js y expone las
   herramientas de selección, etiquetado, grilla y exportación.

   El backend Flask (app.py / gis_core.py) entrega GeoJSON en EPSG:4326,
   que MapLibre y Turf consumen de forma nativa.
   */
"use strict";

/*
   Seguridad: token CSRF entregado por el servidor en la pagina.
   Toda peticion que modifica estado (POST) reenvia este token en la
   cabecera X-CSRFToken; el servidor rechaza peticiones sin token valido.
   */
function tokenCsrf() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

/*
   Protocolo de tiles satelitales `esri://{z}/{x}/{y}`.
   Para cada tile: lo descarga y lo dibuja en un canvas; si es un tile
   gris de relleno (poca varianza de color) sube al tile padre (z-1) y
   recorta el cuadrante correspondiente para lograr overzoom, de modo
   que siempre se entrega una imagen real reescalada cuando hace falta.
   */
(function registrarProtocoloAntiGris() {
  if (typeof maplibregl === "undefined" || !maplibregl.addProtocol) return;

  // Plantilla real de tiles satelitales (Esri World Imagery, sin key).
  const TILE_TPL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
  // Cobertura nativa máxima a intentar; por encima siempre hay overzoom.
  const Z_MAX_FETCH = 18;
  // Hasta cuántos niveles subir buscando una imagen real.
  const MAX_SUBIDAS = 6;

  const _cacheReal = new Map();   // "z/x/y" -> true si es imagen real (memo)
  const _imgCache = new Map();    // "z/x/y" -> ImageBitmap/Canvas (memo)

  function urlDe(z, x, y) {
    return TILE_TPL.replaceAll("{z}", z).replaceAll("{x}", x).replaceAll("{y}", y);
  }

  // Descarga un tile y devuelve {canvas, esGris}. Cacheado.
  async function cargarTile(z, x, y) {
    const key = z + "/" + x + "/" + y;
    if (_imgCache.has(key)) return _imgCache.get(key);
    let res;
    try {
      const resp = await fetch(urlDe(z, x, y));
      if (!resp.ok) { res = { canvas: null, esGris: true }; _imgCache.set(key, res); return res; }
      const blob = await resp.blob();
      const bmp = await createImageBitmap(blob);
      const cv = document.createElement("canvas");
      cv.width = 256; cv.height = 256;
      const ctx = cv.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(bmp, 0, 0, 256, 256);
      const esGris = esPlaceholder(ctx.getImageData(0, 0, 256, 256));
      res = { canvas: cv, esGris };
    } catch (e) {
      res = { canvas: null, esGris: true };
    }
    _imgCache.set(key, res);
    return res;
  }

  // Detector del tile gris "Map data not yet available":
  // casi todos los píxeles son gris (R≈G≈B) y la varianza global es baja.
  function esPlaceholder(imgData) {
    const d = imgData.data;
    let sum = 0, sumSq = 0, grisCount = 0, sampled = 0;
    for (let i = 0; i < d.length; i += 16) {  // muestreo 1 de cada 4 px
      const r = d[i], g = d[i + 1], b = d[i + 2];
      const lum = (r + g + b) / 3;
      sum += lum; sumSq += lum * lum; sampled++;
      if (Math.abs(r - g) < 12 && Math.abs(g - b) < 12 && Math.abs(r - b) < 12) grisCount++;
    }
    const mean = sum / sampled;
    const varianza = sumSq / sampled - mean * mean;
    const fracGris = grisCount / sampled;
    return (fracGris > 0.92 && varianza < 350);
  }

  // Devuelve un canvas 256x256 con imagen REAL para z/x/y, haciendo
  // overzoom desde el primer ancestro que tenga foto (no gris).
  async function tileReal(z, x, y) {
    // Si el zoom pedido supera lo que sirve el proveedor, empieza ya en Z_MAX_FETCH.
    let zc = Math.min(z, Z_MAX_FETCH);
    let xc = x >> (z - zc), yc = y >> (z - zc);

    // 1) Buscar hacia arriba el primer tile NO gris.
    let subidas = 0, hallado = null, zf = zc, xf = xc, yf = yc;
    while (subidas <= MAX_SUBIDAS) {
      const t = await cargarTile(zf, xf, yf);
      if (t.canvas && !t.esGris) { hallado = t; break; }
      // subir al padre
      zf -= 1; xf = xf >> 1; yf = yf >> 1; subidas++;
      if (zf < 1) break;
    }
    if (!hallado || !hallado.canvas) {
      // Sin imagen real disponible: devolver el último tile (o transparente).
      const cv = document.createElement("canvas"); cv.width = 256; cv.height = 256;
      return cv;
    }

    // 2) Si el tile hallado ES el nivel pedido (zoom de vista normal), úsalo tal cual.
    if (zf === zc && zc === z) return hallado.canvas;

    // 3) OVERZOOM: recortar del tile ancestro el sub-cuadrante que cubre z/x/y
    //    y escalarlo a 256x256.
    const dz = z - zf;                 // niveles de diferencia
    const factor = Math.pow(2, dz);    // cuántos tiles del nivel z caben en el ancestro
    const subX = x - (xf * factor);    // posición del tile pedido dentro del ancestro
    const subY = y - (yf * factor);
    const sw = 256 / factor;           // tamaño del recorte en el ancestro
    const sx = subX * sw, sy = subY * sw;

    const out = document.createElement("canvas"); out.width = 256; out.height = 256;
    const octx = out.getContext("2d");
    octx.imageSmoothingEnabled = true;
    octx.imageSmoothingQuality = "high";
    octx.drawImage(hallado.canvas, sx, sy, sw, sw, 0, 0, 256, 256);
    return out;
  }

  // Registro del protocolo: MapLibre llamará a esto por cada tile "esri://".
  maplibregl.addProtocol("esri", async (params, abortController) => {
    // params.url = "esri://Z/X/Y"
    const m = /esri:\/\/(\d+)\/(\d+)\/(\d+)/.exec(params.url);
    if (!m) return { data: new Uint8Array(0) };
    const z = +m[1], x = +m[2], y = +m[3];
    try {
      const cv = await tileReal(z, x, y);
      const blob = await new Promise((res) => cv.toBlob(res, "image/png"));
      const buf = await blob.arrayBuffer();
      return { data: new Uint8Array(buf) };
    } catch (e) {
      // Ante cualquier fallo, no romper el render: tile transparente.
      const cv = document.createElement("canvas"); cv.width = 256; cv.height = 256;
      const blob = await new Promise((res) => cv.toBlob(res, "image/png"));
      const buf = await blob.arrayBuffer();
      return { data: new Uint8Array(buf) };
    }
  });
})();


/* ---------- Endpoints de las capas administrativas (Perú) ---------- */
const URL_PERU = {
  dep:  "https://raw.githubusercontent.com/juaneladio/peru-geojson/master/peru_departamental_simple.geojson",
  prov: "https://raw.githubusercontent.com/juaneladio/peru-geojson/master/peru_provincial_simple.geojson",
  dist: "https://raw.githubusercontent.com/juaneladio/peru-geojson/master/peru_distrital_simple.geojson",
};

/* ---------- Glyphs (fuentes SDF para etiquetas) ----------
   CAUSA DEL BUG "no salen etiquetas": el servidor de glyphs anterior
   (fonts.openmaptiles.org) requería token y devolvía 404, así que NINGÚN
   text-field se renderizaba. Usamos el servidor público de MapLibre, que
   no requiere token y publica "Noto Sans Regular" y "Noto Sans Bold".
   Si se define window.GEO_GLYPHS_LOCAL = true (modo escritorio/offline),
   se usa la ruta /fonts servida por Flask como respaldo. */
let GLYPHS_URL = (typeof window !== "undefined" && window.GEO_GLYPHS_LOCAL)
  ? "/fonts/{fontstack}/{range}.pbf"
  : "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf";
const GLYPHS_LOCAL = "/fonts/{fontstack}/{range}.pbf";

/* Font stacks que SÍ existen en el servidor de glyphs anterior. */
const FONT_BOLD = ["Noto Sans Bold"];
const FONT_REG  = ["Noto Sans Regular"];

/* ---------- Definición de mapas base (MapLibre style sources) -------
   Reproducimos los botones con tiles raster XYZ. data-bm en el HTML
   cambia a: satellite | hybrid | streets | topo.

   ╔═══════════════════════════════════════════════════════════════════╗
   ║  100 % LIBRE Y GRATIS — sin Google, sin API key, sin licencias     ║
   ╠═══════════════════════════════════════════════════════════════════╣
   ║  Todas las fuentes de abajo son de uso abierto/permitido y NO      ║
   ║  requieren clave ni pago:                                          ║
   ║   · Esri World Imagery  -> permitido en apps web (atribución).     ║
   ║   · OpenStreetMap       -> licencia ODbL (libre, con atribución).  ║
   ║   · OpenTopoMap         -> CC-BY-SA (libre, con atribución).       ║
   ║  No se usa ningún endpoint no oficial de Google.                   ║
   ╠═══════════════════════════════════════════════════════════════════╣
   ║  EL FIX del error "Map data not yet available" / pantalla gris:    ║
   ║  Esri NO devuelve 404 cuando no hay foto a ese zoom: devuelve un   ║
   ║  TILE GRIS real (200 OK). Por eso fijamos source.maxzoom = LÍMITE  ║
   ║  REAL de cobertura. Por encima, MapLibre hace OVERZOOM (reescala   ║
   ║  el último tile real) -> la imagen NUNCA desaparece, igual que     ║
   ║  Google Earth. maxZoom del MAPA = 20 (se sigue acercando).         ║
   ╚═══════════════════════════════════════════════════════════════════╝ */

/* Imagen satelital principal: Esri World Imagery vía el PROTOCOLO ANTI-GRIS
   (`esri://`). El protocolo detecta el tile gris y hace overzoom real desde
   el ancestro con foto -> NUNCA aparece "Map data not yet available", en
   ninguna zona ni a ningún zoom. Libre, sin API key, sin licencias. */
const ESRI_SAT_TILES = ["esri://{z}/{x}/{y}"];
/* Referencia (calles/etiquetas) transparente de Esri para el modo híbrido. */
const ESRI_REF_TILES = [
  "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
];
const ESRI_TRANSPORT_TILES = [
  "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}",
];

const BASEMAPS = {
  satellite: {
    label: "Satelital",
    // Vía protocolo anti-gris (overzoom real). maxzoom alto: el protocolo
    // garantiza imagen real reescalada, así que no hay tiles grises.
    tiles: ESRI_SAT_TILES,
    attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    overlayRef: false, maxzoom: 22,
  },
  // "hybrid" = satélite + referencia (calles/etiquetas) superpuesta. Libre.
  hybrid: {
    label: "Híbrido",
    tiles: ESRI_SAT_TILES,
    attribution: "Imagery © Esri · Ref. © Esri",
    overlayRef: true, maxzoom: 22,
    refTiles: ESRI_REF_TILES,
    refTiles2: ESRI_TRANSPORT_TILES,
    refMaxzoom: 18,
  },
  streets: {
    label: "Calles",
    // OpenStreetMap: libre (ODbL).
    tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
    attribution: "© OpenStreetMap contributors",
    overlayRef: false, maxzoom: 19,
  },
  topo: {
    label: "Topográfico",
    // OpenTopoMap: libre (CC-BY-SA). Cobertura de tiles hasta z17.
    tiles: [
      "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
      "https://b.tile.opentopomap.org/{z}/{x}/{y}.png",
      "https://c.tile.opentopomap.org/{z}/{x}/{y}.png",
    ],
    attribution: "© OpenTopoMap (CC-BY-SA) · © OpenStreetMap contributors",
    overlayRef: false, maxzoom: 17,
  },
};

/* ---------- Paleta para distinguir polígonos cargados ---------- */
const PALETA = [
  [0, 255, 136], [34, 211, 238], [255, 184, 0], [255, 99, 132],
  [167, 139, 250], [52, 211, 153], [251, 146, 60], [96, 165, 250],
  [244, 114, 182], [163, 230, 53],
];

/* ---------- Estado global de unidades ---------- */
const Unidades = { area: "m2", perim: "m" };

/* ---------- Configuración global de tipografía de etiquetas ----------
   Tamaño de fuente (pt) por defecto para TODAS las etiquetas dibujadas
   sobre el mapa (área/perímetro, lados, vértices y grilla). Por defecto
   14 pt, modificable desde Opciones avanzadas de la grilla. */
const LabelCfg = { size: 14 };

/* ---------- Toast ---------- */
function toast(msg, tipo, ms) {
  const t = document.getElementById("toast");
  t.className = "toast";
  void t.offsetWidth;            // reflow para reiniciar la animación
  t.className = "toast show" + (tipo ? " " + tipo : "");
  t.textContent = msg;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => {
    t.className = "toast" + (tipo ? " " + tipo : "");
  }, ms || 3000);
}

/* ---------- Formato numérico ---------- */
function num(n, dec) {
  if (n == null || Number.isNaN(n)) return "—";
  return Number(n).toLocaleString("es-PE", {
    minimumFractionDigits: dec, maximumFractionDigits: dec,
  });
}

/* ---------- Conversión y formato de área / perímetro ---------- */
function areaTxt(area_m2) {
  if (area_m2 == null) return "—";
  if (Unidades.area === "ha") return num(area_m2 / 1e4, 2) + " ha";
  if (Unidades.area === "km2") return num(area_m2 / 1e6, 2) + " km²";
  return num(area_m2, 2) + " m²";
}
function perimTxt(perim_m) {
  if (perim_m == null) return "—";
  if (Unidades.perim === "km") return num(perim_m / 1e3, 2) + " km";
  return num(perim_m, 2) + " m";
}

/* ---------- Detectar modo escritorio (puerto efímero de PySide6) ---------- */
(function detectarModo() {
  const badge = document.getElementById("modo-badge");
  const esLocal = location.hostname === "127.0.0.1" || location.hostname === "localhost";
  const puerto = Number(location.port || 80);
  if (esLocal && puerto !== 5000 && puerto > 1024) badge.textContent = "escritorio";
})();

function escaparHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/*
   Conversión geográfica -> UTM (esférica simplificada, WGS84).
   Conversión geográfica en JavaScript puro.
   */
function utmDe(lon, lat) {
  const zona = Math.floor((lon + 180) / 6) + 1;
  const lon0 = (zona - 1) * 6 - 180 + 3;
  const a = 6378137.0, e2 = 0.00669438, k0 = 0.9996;
  const rad = Math.PI / 180;
  const phi = lat * rad, lam = (lon - lon0) * rad;
  const N = a / Math.sqrt(1 - e2 * Math.sin(phi) ** 2);
  const T = Math.tan(phi) ** 2;
  const ep2 = e2 / (1 - e2);
  const C = ep2 * Math.cos(phi) ** 2;
  const A = Math.cos(phi) * lam;
  const M = a * ((1 - e2 / 4 - 3 * e2 * e2 / 64 - 5 * e2 ** 3 / 256) * phi
    - (3 * e2 / 8 + 3 * e2 * e2 / 32 + 45 * e2 ** 3 / 1024) * Math.sin(2 * phi)
    + (15 * e2 * e2 / 256 + 45 * e2 ** 3 / 1024) * Math.sin(4 * phi)
    - (35 * e2 ** 3 / 3072) * Math.sin(6 * phi));
  let easting = k0 * N * (A + (1 - T + C) * A ** 3 / 6
    + (5 - 18 * T + T * T + 72 * C - 58 * ep2) * A ** 5 / 120) + 500000;
  let northing = k0 * (M + N * Math.tan(phi) * (A * A / 2
    + (5 - T + 9 * C + 4 * C * C) * A ** 4 / 24
    + (61 - 58 * T + T * T + 600 * C - 330 * ep2) * A ** 6 / 720));
  if (lat < 0) northing += 10000000;
  return { este: easting, norte: northing, zona };
}

/*
   Detección de WebGL y mensaje de error claro
   */
function _probarWebGL() {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") || c.getContext("webgl")
      || c.getContext("experimental-webgl");
    return !!gl;
  } catch (e) { return false; }
}

function mostrarErrorWebGL() {
  const boot = document.getElementById("boot");
  const esEscritorio = (document.getElementById("modo-badge") || {}).textContent === "escritorio";
  const pasosEscritorio =
    "<ol style='text-align:left;margin:10px auto;max-width:520px;line-height:1.7'>"
    + "<li>Actualiza el controlador de tu tarjeta de video.</li>"
    + "<li>Vuelve a abrir la app forzando el modo software:"
    + "<br><b>Windows (CMD):</b> <code>set GEOTALLER_FORZAR_SOFTWARE=1 &amp;&amp; python desktop.py</code>"
    + "<br><b>PowerShell:</b> <code>$env:GEOTALLER_FORZAR_SOFTWARE=1; python desktop.py</code></li>"
    + "</ol>";
  const pasosWeb =
    "<ol style='text-align:left;margin:10px auto;max-width:520px;line-height:1.7'>"
    + "<li>Activa la aceleración por hardware en tu navegador.</li>"
    + "<li>Actualiza el controlador de tu tarjeta de video.</li>"
    + "<li>Prueba en Chrome o Edge actualizados.</li></ol>";
  if (boot) {
    boot.innerHTML =
      "<div style='max-width:600px;text-align:center;color:#e8eef7;padding:24px'>"
      + "<div style='font-size:38px;margin-bottom:8px'>🗺️⚠️</div>"
      + "<h2 style='margin:6px 0;color:#ffd400'>No se pudo iniciar el mapa (WebGL)</h2>"
      + "<p>Esta computadora no tiene WebGL disponible. MapLibre lo necesita "
      + "para dibujar el mapa.</p>"
      + (esEscritorio ? pasosEscritorio : pasosWeb)
      + "</div>";
    boot.style.display = "flex";
  }
}

/*
   Arranque
   */
function iniciar() {
  if (typeof maplibregl === "undefined") {
    // Si la librería no cargó (sin conexión / CDN caído).
    document.getElementById("boot-msg").textContent =
      "No se pudo descargar el SDK de mapas (MapLibre). Revisa tu conexión a internet.";
    return;
  }
  if (typeof turf === "undefined") {
    document.getElementById("boot-msg").textContent =
      "No se pudo descargar Turf.js. Revisa tu conexión a internet.";
    return;
  }

  /* ---------- Comprobación de WebGL (causa típica de "ventana en blanco")
     MapLibre necesita WebGL. Si no está disponible (GPU sin soporte, VM,
     escritorio remoto, drivers antiguos), avisamos con instrucciones en
     lugar de dejar la pantalla en blanco. */
  if (typeof maplibregl.supported === "function" && !maplibregl.supported()) {
    mostrarErrorWebGL();
    return;
  } else if (!_probarWebGL()) {
    mostrarErrorWebGL();
    return;
  }

  /* ---------- IDs de capas/fuentes admin ---------- */
  const ADMIN = {
    dep:  { src: "src-dep",  fill: "lyr-dep-fill",  line: "lyr-dep-line",  lbl: "lyr-dep-lbl"  },
    prov: { src: "src-prov", fill: "lyr-prov-fill", line: "lyr-prov-line", lbl: "lyr-prov-lbl" },
    dist: { src: "src-dist", fill: "lyr-dist-fill", line: "lyr-dist-line", lbl: "lyr-dist-lbl" },
  };
  /* IDs de las fuentes "GraphicsLayer" dinámicas. */
  const SRC = {
    relleno: "src-relleno",       // polígonos del usuario
    rellenoLine: "src-relleno",   // (mismo source, capa de borde distinta)
    anotPt: "src-anot-pt",        // puntos de anotación (vértices)
    anotTxt: "src-anot-txt",      // textos (área/lados/vértices)
    grilla: "src-grilla",         // líneas de grilla
    grillaTxt: "src-grilla-txt",  // etiquetas de grilla
    solapes: "src-solapes",       // superposiciones
  };
  const FEMPTY = { type: "FeatureCollection", features: [] };

  /*
     Estilo base inicial (satélite). Construimos un style mínimo y le
     añadimos el resto de capas en "load".
     */
  function styleBase(bmKey) {
    const bm = BASEMAPS[bmKey] || BASEMAPS.satellite;
    // maxzoom del source = nivel máximo de tiles REALES del proveedor.
    // Al declararlo, MapLibre hace OVERZOOM por encima (reescala el último
    // tile disponible) en vez de pedir tiles inexistentes -> nunca aparece
    // "Map data not yet available" ni la pantalla gris. La imagen sigue
    // visible (más suave), exactamente como Google Earth.
    const MAXZ = bm.maxzoom || 19;
    const sources = {
      "bm-base": {
        type: "raster", tiles: bm.tiles, tileSize: 256,
        minzoom: 0, maxzoom: MAXZ, attribution: bm.attribution,
      },
    };
    const layers = [{ id: "bm-base", type: "raster", source: "bm-base" }];
    if (bm.overlayRef && bm.refTiles) {
      const REFMAXZ = bm.refMaxzoom || MAXZ;
      sources["bm-ref"] = { type: "raster", tiles: bm.refTiles, tileSize: 256, minzoom: 0, maxzoom: REFMAXZ };
      layers.push({ id: "bm-ref", type: "raster", source: "bm-ref" });
      // Segunda capa de referencia opcional (transporte/calles de Esri).
      if (bm.refTiles2) {
        sources["bm-ref2"] = { type: "raster", tiles: bm.refTiles2, tileSize: 256, minzoom: 0, maxzoom: REFMAXZ };
        layers.push({ id: "bm-ref2", type: "raster", source: "bm-ref2" });
      }
    }
    return {
      version: 8,
      // Glyphs públicos de MapLibre (GitHub Pages, sin token, fiables).
      // OJO: el font stack DEBE existir en este servidor; usamos
      // "Noto Sans Regular" / "Noto Sans Bold", que sí están publicados.
      // En modo escritorio/sin internet, Flask sirve /fonts/ como respaldo
      // (ver app.py y la URL relativa de respaldo más abajo).
      glyphs: GLYPHS_URL,
      sources, layers,
    };
  }

  /* ---------- Crear el mapa ----------
     preserveDrawingBuffer:true es OBLIGATORIO para que
     getCanvas().toDataURL() devuelva la imagen (captura PNG). */
  const map = new maplibregl.Map({
    container: "viewDiv",
    style: styleBase("satellite"),
    center: [-74.22, -13.16],
    zoom: 7,
    // maxZoom = 20: seguimos acercando con OVERZOOM por encima de la
    // cobertura real de tiles (el último tile se reescala, nunca gris).
    // minZoom = 2 evita el "world wrap" en zoom muy bajo.
    maxZoom: 20,
    minZoom: 2,
    pitchWithRotate: false,
    dragRotate: true,
    preserveDrawingBuffer: true,
    attributionControl: false,
  });
  map.addControl(new maplibregl.NavigationControl({ showZoom: true, visualizePitch: false }), "top-left");
  map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");

  /* ---------- Parche de compatibilidad mapbox-gl-draw <-> MapLibre -------
     mapbox-gl-draw registra eventos táctiles con un 3.er argumento de
     opciones ({passive:true}) que MapLibre interpreta como lista de capas,
     provocando "filter is not a function" en dispositivos táctiles (p. ej.
     pantallas táctiles dentro de QWebEngineView). Normalizamos map.on para
     ignorar ese 3.er argumento cuando el 2.º ya es la función listener. */
  (function patchMapOn() {
    const origOn = map.on.bind(map);
    map.on = function (type, b, c) {
      if (typeof b === "function" && c && typeof c === "object") return origOn(type, b);
      return origOn(type, b, c);
    };
    const origOff = map.off ? map.off.bind(map) : null;
    if (origOff) {
      map.off = function (type, b, c) {
        if (typeof b === "function" && c && typeof c === "object") return origOff(type, b);
        return origOff(type, b, c);
      };
    }
  })();

  // Estado de mapa base activo (para reconstruir capas al cambiarlo).
  let basemapActual = "satellite";

  /*
     FALLBACK AUTOMÁTICO DE IMAGEN BASE  (robustez, todo 100% libre)
     Si los tiles de la capa principal fallan (red/bloqueo/CORS),
     MapLibre emite un evento "error" con sourceId === "bm-base".
     La primera vez que ocurra para el satélite/híbrido, cambiamos en
     caliente a OpenStreetMap (libre, ODbL) para que el usuario NO vea
     pantalla gris. No se usa ningún servicio con licencia/API key.
     */
  const _fallbackHecho = {};   // bmKey -> ya se aplicó el fallback
  function aplicarFallbackRaster() {
    // Solo para capas satelitales (las de calles/topo ya son libres y estables).
    if (basemapActual !== "satellite" && basemapActual !== "hybrid") return;
    if (_fallbackHecho[basemapActual]) return;
    _fallbackHecho[basemapActual] = true;
    try {
      const refStyle = map.getStyle();
      if (map.getLayer("bm-base")) map.removeLayer("bm-base");
      if (map.getSource("bm-base")) map.removeSource("bm-base");
      map.addSource("bm-base", {
        type: "raster",
        tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
        tileSize: 256, minzoom: 0, maxzoom: 19,
        attribution: "© OpenStreetMap contributors",
      });
      const primera = (refStyle.layers && refStyle.layers[0]) ? refStyle.layers[0].id : undefined;
      map.addLayer({ id: "bm-base", type: "raster", source: "bm-base" }, primera);
      toast("Imagen satelital no disponible: usando OpenStreetMap.", "warn", 4000);
    } catch (e) { /* si algo falla, no rompemos la app */ }
  }
  map.on("error", (ev) => {
    const sid = ev && (ev.sourceId || (ev.source && ev.source.id));
    if (sid === "bm-base") aplicarFallbackRaster();
  });


  /*
     Popups (sustituyen a popupTemplate de ArcGIS)
     */
  const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, maxWidth: "320px" });

  /*
     ALMACÉN DE POLÍGONOS  (geometry en GeoJSON 4326 nativo)
     */
  const Almacen = {
    items: [],
    activo: null,
    marcados: new Set(),
    colapsados: new Set(),
    _seq: 0,
    nuevoId() { return "poly_" + (++this._seq); },
    add(item) { this.items.push(item); },
    get(id) { return this.items.find((p) => p.id === id) || null; },
    remove(id) {
      const p = this.get(id);
      if (!p) return;
      const idx = this.items.findIndex((x) => x.id === id);
      this.items = this.items.filter((x) => x.id !== id);
      this.marcados.delete(id);
      if (this.activo === id) {
        if (this.items.length) {
          const nuevoIdx = Math.min(Math.max(idx, 0), this.items.length - 1);
          const sig = this.items[nuevoIdx];
          this.activo = sig ? sig.id : this.items[0].id;
        } else {
          this.activo = null;
        }
      } else if (this.activo && !this.get(this.activo)) {
        this.activo = this.items.length ? this.items[0].id : null;
      }
      sincronizarRelleno();
    },
    clear() {
      this.items = []; this.activo = null; this.marcados.clear();
      this.colapsados.clear(); this._seq = 0;
      sincronizarRelleno();
      setData(SRC.anotPt, FEMPTY); setData(SRC.anotTxt, FEMPTY);
      setData(SRC.solapes, FEMPTY);
    },
    seleccionados() { return this.items.filter((p) => this.marcados.has(p.id)); },
    grupos() {
      const orden = [];
      const mapa = Object.create(null);
      this.items.forEach((p) => {
        const g = p.grupo || "Sin archivo";
        if (!Object.prototype.hasOwnProperty.call(mapa, g)) { mapa[g] = []; orden.push(g); }
        mapa[g].push(p);
      });
      return orden.map((g) => ({ grupo: g, items: mapa[g] }));
    },
  };

  /* ---------- Helper: setData seguro sobre una fuente ---------- */
  function setData(srcId, fc) {
    const s = map.getSource(srcId);
    if (s) s.setData(fc);
  }

  /*
     Utilidades geométricas con Turf.js
     (reemplazan a geometryEngine.geodesicArea / geodesicLength)
     */
  function turfPolygon(rings) {
    // rings: array GeoJSON de anillos [[ [lon,lat], ... ], ...]
    return turf.polygon(rings);
  }

  function metricasDe(geomGeoJSON) {
    // geomGeoJSON: geometría GeoJSON {type:"Polygon", coordinates:[...]}.
    let area = 0, perim = 0, vtx = 0;
    try {
      const f = turf.feature(geomGeoJSON);
      area = turf.area(f);                              // m² (geodésica)
      // perímetro: longitud del anillo exterior (cerrado) en metros.
      const ext = geomGeoJSON.coordinates[0] || [];
      perim = turf.length(turf.lineString(ext), { units: "kilometers" }) * 1000;
    } catch (e) {}
    try {
      (geomGeoJSON.coordinates || []).forEach((r) => { vtx += Math.max(0, r.length - 1); });
    } catch (e) {}
    return { area_m2: Math.abs(area), perim_m: Math.abs(perim), vertices: vtx };
  }

  /*
     Registrar un polígono en el almacén + dibujarlo
     */
  function registrarPoligono(geomGeoJSON, nombre, propsExtra, grupo) {
    const id = Almacen.nuevoId();
    const color = PALETA[Almacen.items.length % PALETA.length];
    let m;
    if (propsExtra && propsExtra.area_m2 != null) {
      m = { area_m2: propsExtra.area_m2, perim_m: propsExtra.perim_m, vertices: propsExtra.vertices };
    } else {
      m = metricasDe(geomGeoJSON);
    }
    if (m.vertices == null) {
      let vtx = 0;
      try { (geomGeoJSON.coordinates || []).forEach((r) => { vtx += Math.max(0, r.length - 1); }); } catch (e) {}
      m.vertices = vtx;
    }

    const item = {
      id, nombre, geometry: geomGeoJSON, color,
      grupo: grupo || "Sin archivo",
      area_m2: m.area_m2, perim_m: m.perim_m, vertices: m.vertices,
      // Longitudes de cada lado en metros planos (UTM), calculadas en el
      // servidor con el MISMO criterio de ArcMap. Si no vienen (p. ej.
      // polígono dibujado a mano), quedan null y se calculan con Turf.
      lados_m: (propsExtra && Array.isArray(propsExtra.lados_m)) ? propsExtra.lados_m : null,
      opciones: { area: false, lados: false, vertices: false },
      // Apariencia editable en tiempo real (panel rápido "🎨"). Por
      // defecto usa el color de la paleta con 78% de transparencia,
      relleno: { hex: rgbAHex(color), alpha: 0.22 },
    };
    Almacen.add(item);
    return item;
  }

  /* Convierte [r,g,b] -> "#rrggbb" (para precargar el <input type=color>). */
  function rgbAHex(rgb) {
    return "#" + rgb.map((v) => Math.max(0, Math.min(255, Math.trunc(v))).toString(16).padStart(2, "0")).join("");
  }
  function hexARgb(hex) {
    const h = (hex || "#00ff88").replaceAll("#", "");
    return [Number.parseInt(h.substring(0, 2), 16) || 0,
            Number.parseInt(h.substring(2, 4), 16) || 0,
            Number.parseInt(h.substring(4, 6), 16) || 0];
  }

  /*
     "GraphicsLayer" de relleno: una sola fuente GeoJSON con TODOS los
     polígonos del usuario. El color por polígono se aplica con
     data-driven styling ("get","__rgba"). Reemplaza capaRelleno.
     */
  function rellenoFC() {
    // Requisito: en el mapa SOLO se muestran los polígonos SELECCIONADOS
    // (marcados) en la tabla "Polígonos cargados". Los no marcados se
    // ocultan del mapa aunque sigan en el almacén/tabla.
    return {
      type: "FeatureCollection",
      features: Almacen.items.filter((p) => Almacen.marcados.has(p.id)).map((p) => ({
        type: "Feature",
        id: p.id,
        properties: {
          __id: p.id,
          nombre: p.nombre,
          __fill: (() => {
            const rgb = p.relleno ? hexARgb(p.relleno.hex) : p.color;
            let a = p.relleno ? p.relleno.alpha : 0.22;
            // Resaltado suave: cuando la etiqueta de área/perímetro
            // está activa, se sube ligeramente la opacidad del relleno para
            // marcar visualmente el polígono con un tono suave, sin ocultar
            // el mapa base.
            if (p._realceEtiqueta) a = Math.min(0.45, Math.max(a, 0.30));
            return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
          })(),
          __line: (() => {
            const rgb = p.relleno ? hexARgb(p.relleno.hex) : p.color;
            return `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
          })(),
          __activo: p.id === Almacen.activo ? 1 : 0,
          area_txt: areaTxt(p.area_m2),
          perim_txt: perimTxt(p.perim_m),
          vertices: p.vertices,
        },
        geometry: p.geometry,
      })),
    };
  }
  function sincronizarRelleno() { setData(SRC.relleno, rellenoFC()); }

  /*
     Tabla lateral de polígonos (con multi-selección)
     (solo manipula el DOM y el Almacén)
     */
  const tablaBody = document.getElementById("tabla-body");
  const polyCount = document.getElementById("poly-count");
  const selActions = document.getElementById("sel-actions");

  function refrescarTabla() {
    polyCount.textContent = String(Almacen.items.length);
    tablaBody.innerHTML = "";
    if (!Almacen.items.length) {
      tablaBody.innerHTML =
        '<tr class="empty-row"><td colspan="6">Aún no hay polígonos. '
        + "Usa “Agregar capa” para cargar polígonos.</td></tr>";
      selActions.hidden = true;
      actualizarPanelSeleccion();
      actualizarLeyenda();
      return;
    }
    const grupos = Almacen.grupos();
    grupos.forEach((gr) => {
      const colapsado = Almacen.colapsados.has(gr.grupo);
      const idsGrupo = gr.items.map((p) => p.id);
      const marcadosEnGrupo = idsGrupo.filter((id) => Almacen.marcados.has(id)).length;
      const todosMarcados = marcadosEnGrupo === idsGrupo.length && idsGrupo.length > 0;

      const trG = document.createElement("tr");
      trG.className = "grupo-row" + (colapsado ? " colapsado" : "");
      const chkG = todosMarcados ? "checked" : "";
      const indet = marcadosEnGrupo > 0 && !todosMarcados;
      trG.innerHTML =
        `<td><input type="checkbox" class="grp-chk" ${chkG}></td>`
        + `<td colspan="2" class="grp-nombre">`
        + `<span class="grp-caret">${colapsado ? "▸" : "▾"}</span>`
        + `<span class="grp-ico">🗂</span>`
        + `<span class="grp-txt" title="${escaparHtml(gr.grupo)}">${escaparHtml(gr.grupo)}</span>`
        + `<span class="grp-badge">${gr.items.length}</span></td>`
        + `<td colspan="3" class="grp-meta">${gr.items.length === 1 ? "1 polígono" : gr.items.length + " polígonos"}</td>`;
      trG.addEventListener("click", (e) => {
        if (e.target.classList.contains("grp-chk")) return;
        if (colapsado) Almacen.colapsados.delete(gr.grupo);
        else Almacen.colapsados.add(gr.grupo);
        refrescarTabla();
      });
      const cg = trG.querySelector(".grp-chk");
      cg.indeterminate = indet;
      cg.addEventListener("change", (e) => {
        if (e.target.checked) idsGrupo.forEach((id) => Almacen.marcados.add(id));
        else idsGrupo.forEach((id) => Almacen.marcados.delete(id));
        refrescarTabla();
      });
      tablaBody.appendChild(trG);

      if (colapsado) return;

      gr.items.forEach((p) => {
        const tr = document.createElement("tr");
        tr.dataset.id = p.id;
        tr.className = "hijo-row";
        if (p.id === Almacen.activo) tr.classList.add("activo");
        if (Almacen.marcados.has(p.id)) tr.classList.add("marcado");
        const c = "rgb(" + p.color.join(",") + ")";
        const chk = Almacen.marcados.has(p.id) ? "checked" : "";
        tr.innerHTML =
          `<td><input type="checkbox" class="row-chk" ${chk}></td>`
          + '<td><span class="dot-color" style="background:' + c + '"></span></td>'
          + "<td class='nm sangria' title='" + escaparHtml(p.nombre) + "'>"
          + "<span class='sub-bullet'>•</span>" + escaparHtml(p.nombre) + "</td>"
          + "<td>" + areaTxt(p.area_m2) + "</td>"
          + "<td>" + perimTxt(p.perim_m) + "</td>"
          + "<td>" + p.vertices + "</td>"
          + '<td class="col-accion"><button class="row-del" title="Eliminar este polígono">🗑</button></td>';
        tr.addEventListener("click", (e) => {
          if (e.target.classList.contains("row-chk") || e.target.classList.contains("row-del")) return;
          activar(p.id, true);
        });
        tr.querySelector(".row-chk").addEventListener("change", (e) => {
          if (e.target.checked) Almacen.marcados.add(p.id);
          else Almacen.marcados.delete(p.id);
          refrescarTabla();
        });
        tr.querySelector(".row-del").addEventListener("click", (e) => {
          e.stopPropagation();
          if (!confirm('¿Eliminar el polígono "' + p.nombre + '"?')) return;
          eliminarPoligonoPorId(p.id);
        });
        tablaBody.appendChild(tr);
      });
    });
    selActions.hidden = Almacen.marcados.size === 0;
    // Requisito: el mapa refleja SOLO los polígonos marcados. Cada vez que
    // se refresca la tabla (que es donde cambia la selección) sincronizamos
    // el relleno y las anotaciones para mantener todo consistente.
    sincronizarRelleno();
    redibujarAnotaciones();
    actualizarPanelSeleccion();
    actualizarLeyenda();
    if (!document.getElementById("atrib-modal").hidden) refrescarTablaAtributos();
  }

  /*
     Activación + panel de opciones del polígono activo
     */
  const blockSel = document.getElementById("block-seleccion");
  const selInfo = document.getElementById("sel-info");
  const optArea = document.getElementById("opt-area");
  const optLados = document.getElementById("opt-lados");
  const optVertices = document.getElementById("opt-vertices");

  function activar(id, irAlMapa) {
    Almacen.activo = id;
    const p = Almacen.get(id);
    sincronizarRelleno();        // refresca el resaltado del activo
    if (p && irAlMapa) centrarEn(p);
    refrescarTabla();
    redibujarAnotaciones();
  }

  function centrarEn(p) { if (p) zoomA([p]); }

  function actualizarPanelSeleccion() {
    const p = Almacen.get(Almacen.activo);
    const btnEliminar = document.getElementById("btn-eliminar-sel");
    const btnZoomSel  = document.getElementById("btn-zoom-sel");
    const btnRenombrar = document.getElementById("btn-renombrar");

    if (!Almacen.items.length) {
      blockSel.hidden = true;
      const pe = document.getElementById("poly-estilo");
      if (pe) pe.hidden = true;
      return;
    }
    blockSel.hidden = false;

    const hayActivo = !!p;
    [btnEliminar, btnZoomSel, btnRenombrar].forEach((b) => { if (b) b.disabled = !hayActivo; });
    [optArea, optLados, optVertices].forEach((o) => { if (o) o.disabled = !hayActivo; });

    if (!hayActivo) {
      selInfo.innerHTML =
        "<div class='sel-vacio'>Selecciona un polígono en la tabla "
        + "para ver y editar sus dimensiones.</div>";
      if (optArea) optArea.checked = false;
      if (optLados) optLados.checked = false;
      if (optVertices) optVertices.checked = false;
      const pe = document.getElementById("poly-estilo");
      if (pe) pe.hidden = true;
      return;
    }

    const c = "rgb(" + p.color.join(",") + ")";
    selInfo.innerHTML =
      "<div class='sel-name'><span class='dot-color' style='background:" + c + "'></span>"
      + escaparHtml(p.nombre) + "</div>"
      + "<b>Área:</b> " + areaTxt(p.area_m2) + "<br>"
      + "<b>Perímetro:</b> " + perimTxt(p.perim_m) + "<br>"
      + "<b>Vértices:</b> " + p.vertices;
    optArea.checked = p.opciones.area;
    optLados.checked = p.opciones.lados;
    optVertices.checked = p.opciones.vertices;
    // Sincronizar el panel rápido de apariencia (color/transparencia).
    if (typeof sincronizarPanelEstilo === "function") sincronizarPanelEstilo();
  }

  /*
     Apariencia del polígono activo: color de relleno + transparencia
     Cambia en tiempo real las propiedades data-driven de la fuente
     compartida (rellenoFC) y aplica setData: no hay "un gráfico por
     polígono" como en ArcGIS, así que basta con recalcular la
     FeatureCollection y refrescar la fuente MapLibre.
     */
  const polyEstilo = document.getElementById("poly-estilo");
  const qpColor = document.getElementById("qp-color");
  const qpAlpha = document.getElementById("qp-alpha");
  const qpAlphaVal = document.getElementById("qp-alpha-val");

  function sincronizarPanelEstilo() {
    const p = Almacen.get(Almacen.activo);
    if (!polyEstilo || !p) { if (polyEstilo) polyEstilo.hidden = true; return; }
    polyEstilo.hidden = false;
    qpColor.value = p.relleno.hex;
    const pct = Math.round((1 - p.relleno.alpha) * 100);
    qpAlpha.value = pct;
    qpAlphaVal.textContent = pct + "%";
  }

  if (qpColor) qpColor.addEventListener("input", (e) => {
    const p = Almacen.get(Almacen.activo);
    if (!p) return;
    p.relleno.hex = e.target.value;
    sincronizarRelleno();
  });
  if (qpAlpha) qpAlpha.addEventListener("input", (e) => {
    const p = Almacen.get(Almacen.activo);
    if (!p) return;
    const pct = Number(e.target.value) || 0;
    p.relleno.alpha = 1 - pct / 100;
    qpAlphaVal.textContent = pct + "%";
    sincronizarRelleno();
  });

  [["opt-area", "area"], ["opt-lados", "lados"], ["opt-vertices", "vertices"]]
    .forEach(([elId, key]) => {
      document.getElementById(elId).addEventListener("change", (e) => {
        const p = Almacen.get(Almacen.activo);
        if (!p) return;
        p.opciones[key] = e.target.checked;
        redibujarAnotaciones();
      });
    });

  /*
     Anotaciones: área/perímetro, longitud de lados, vértices
     ArcGIS usaba símbolos de texto en una GraphicsLayer. Aquí
     generamos dos FeatureCollection: una de puntos (vértices) y otra
     de etiquetas de texto (symbol layer con text-field).
     */
  function anotarPoligono(p, fcPt, fcTxt) {
    const geom = p.geometry;
    const c = "rgb(" + p.color.join(",") + ")";
    const S = LabelCfg.size;   // tamaño base de fuente (pt) configurable

    // Etiqueta de área/perímetro en el centroide. Usa los valores del
    // servidor (planar UTM) que coinciden con ArcMap.
    if (p.opciones.area) {
      let cen;
      try { cen = turf.centroid(turf.feature(geom)).geometry; } catch (e) { cen = null; }
      if (cen) {
        fcTxt.features.push({
          type: "Feature",
          geometry: cen,
          properties: {
            label: "▣ " + areaTxt(p.area_m2) + "\n⟿ " + perimTxt(p.perim_m),
            color: "#ffffff", size: S + 2,
          },
        });
      }
    }

    const anillo = (geom.coordinates && geom.coordinates[0]) ? geom.coordinates[0] : null;
    if (!anillo) return;

    if (p.opciones.lados) {
      // Preferimos las longitudes PLANAS calculadas en el servidor (mismo
      // criterio que ArcMap). Si no están disponibles (polígono sin
      // métricas del backend), caemos a Turf como respaldo.
      const ladosServidor = Array.isArray(p.lados_m) ? p.lados_m : null;
      for (let i = 0; i < anillo.length - 1; i++) {
        const a = anillo[i], b = anillo[i + 1];
        let lon;
        if (ladosServidor && ladosServidor[i] != null) {
          lon = ladosServidor[i];
        } else {
          lon = 0;
          try { lon = turf.length(turf.lineString([a, b]), { units: "kilometers" }) * 1000; } catch (e) {}
        }
        const medio = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        const etiq = Unidades.perim === "km" && lon >= 1000
          ? (lon / 1000).toFixed(2) + " km" : lon.toFixed(2) + " m";
        fcTxt.features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: medio },
          properties: { label: "L" + (i + 1) + ": " + etiq, color: "#ffe066", size: S },
        });
      }
    }

    if (p.opciones.vertices) {
      for (let i = 0; i < anillo.length - 1; i++) {
        const v = anillo[i];
        fcPt.features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: v },
          properties: { color: c },
        });
        fcTxt.features.push({
          type: "Feature",
          geometry: { type: "Point", coordinates: v },
          properties: { label: "V" + (i + 1), color: "#9be7ff", size: Math.max(8, S - 1) },
        });
      }
    }
  }

  function redibujarAnotaciones() {
    const fcPt = { type: "FeatureCollection", features: [] };
    const fcTxt = { type: "FeatureCollection", features: [] };
    Almacen.items.forEach((p) => {
      // Solo se anotan (y se muestran) los polígonos marcados en la tabla.
      if (!Almacen.marcados.has(p.id)) return;
      if (p.opciones.area || p.opciones.lados || p.opciones.vertices) {
        anotarPoligono(p, fcPt, fcTxt);
      }
    });
    setData(SRC.anotPt, fcPt);
    setData(SRC.anotTxt, fcTxt);
  }

  /* ---------- Botones del panel del polígono activo ---------- */
  document.getElementById("btn-renombrar").addEventListener("click", () => {
    const p = Almacen.get(Almacen.activo);
    if (!p) return;
    const nuevo = prompt("Nuevo nombre del polígono:", p.nombre);
    if (nuevo && nuevo.trim()) {
      p.nombre = nuevo.trim();
      sincronizarRelleno();
      refrescarTabla();
      toast("Polígono renombrado.", "ok");
    }
  });
  document.getElementById("btn-zoom-sel").addEventListener("click", () => {
    const p = Almacen.get(Almacen.activo);
    if (p) centrarEn(p);
    else toast("No hay un polígono activo para centrar.", "warn");
  });
  /* Elimina un polígono por id y resincroniza tabla/anotaciones/grilla.
     Reutilizada por: botón "Eliminar polígono" del panel activo, el
     ícono 🗑 de cada fila de la tabla y el botón de la barra de
     herramientas principal (que además admite selección múltiple). */
  function eliminarPoligonoPorId(id) {
    Almacen.remove(id);
    refrescarTabla();
    redibujarAnotaciones();
    if (capaGrillaVisible()) {
      if (Almacen.items.length) { if (GrillaCfg.auto) dibujarGrilla(); }
      else quitarGrilla();
    }
  }

  document.getElementById("btn-eliminar-sel").addEventListener("click", () => {
    const p = Almacen.get(Almacen.activo);
    if (!p) { toast("No hay un polígono activo para eliminar.", "warn"); return; }
    if (!confirm('¿Eliminar el polígono "' + p.nombre + '"?')) return;
    eliminarPoligonoPorId(p.id);
    toast("Polígono eliminado.", "ok");
  });

  /* Elimina la selección marcada (checkboxes) o, si no hay ninguna
     marcada, el polígono activo. Usado por el botón "Eliminar
     polígono" de la barra principal. */
  function eliminarSeleccionOActivo() {
    const sel = Almacen.seleccionados();
    if (sel.length) {
      if (!confirm("¿Eliminar " + sel.length + " polígono(s) seleccionado(s)?")) return;
      sel.forEach((p) => eliminarPoligonoPorId(p.id));
      toast(sel.length + " polígono(s) eliminado(s).", "ok");
    } else {
      const p = Almacen.get(Almacen.activo);
      if (!p) return toast("Selecciona o marca un polígono para eliminar.", "warn");
      if (!confirm('¿Eliminar el polígono "' + p.nombre + '"?')) return;
      eliminarPoligonoPorId(p.id);
      toast("Polígono eliminado.", "ok");
    }
  }
  document.getElementById("btn-eliminar-poligono")
    .addEventListener("click", eliminarSeleccionOActivo);

  /* ---------- Acciones sobre los marcados (multi-selección) ---------- */
  document.getElementById("btn-sel-todos").addEventListener("click", () => {
    Almacen.items.forEach((p) => Almacen.marcados.add(p.id)); refrescarTabla();
  });
  document.getElementById("btn-sel-ninguno").addEventListener("click", () => {
    Almacen.marcados.clear(); refrescarTabla();
  });
  document.getElementById("btn-etiquetar-sel").addEventListener("click", () => {
    const sel = Almacen.seleccionados();
    if (!sel.length) return toast("Marca al menos un polígono en la tabla.", "warn");
    sel.forEach((p) => { p.opciones.area = true; p.opciones.lados = true; });
    redibujarAnotaciones();
    toast(sel.length + " polígono(s) etiquetado(s) con sus dimensiones.", "ok");
  });
  document.getElementById("btn-quitar-etiquetas").addEventListener("click", () => {
    const sel = Almacen.seleccionados();
    const objetivo = sel.length ? sel : Almacen.items;
    objetivo.forEach((p) => { p.opciones.area = false; p.opciones.lados = false; p.opciones.vertices = false; });
    redibujarAnotaciones();
    toast("Etiquetas retiradas.", "ok");
  });
  document.getElementById("btn-zoom-multi").addEventListener("click", () => zoomA(Almacen.seleccionados()));


  /*
     Acercar a un conjunto de entidades.
     ArcGIS exigía malabares con spatialReference / Extent.union(). Con
     MapLibre + Turf esto se SIMPLIFICA: todo está en 4326, calculamos
     el bbox combinado con turf.bbox y usamos map.fitBounds(). Para una
     única entidad diminuta, hacemos flyTo con zoom mínimo perceptible.
     */
  function zoomA(items) {
    if (!items || !items.length) return toast("Nada que acercar.", "warn");
    const fc = {
      type: "FeatureCollection",
      features: items.filter((p) => p && p.geometry).map((p) => turf.feature(p.geometry)),
    };
    if (!fc.features.length) return toast("Nada que acercar.", "warn");

    let bb;
    try { bb = turf.bbox(fc); } catch (e) { return toast("No se pudo calcular el área a acercar.", "warn"); }
    if (!bb || !Number.isFinite(bb[0]) || !Number.isFinite(bb[2])) return toast("No se pudo calcular el área a acercar.", "warn");

    const ancho = bb[2] - bb[0], alto = bb[3] - bb[1];
    if (ancho < 1e-7 && alto < 1e-7) {
      // Geometría casi puntual: centrar con zoom fijo.
      map.flyTo({ center: [(bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2], zoom: Math.max(map.getZoom(), 16), duration: 450 });
      return;
    }
    map.fitBounds([[bb[0], bb[1]], [bb[2], bb[3]]], { padding: 60, duration: 450, maxZoom: 17 });
  }

  /*
     Navegación por clic: 1 clic = ACERCAR, doble clic = ALEJAR.
     Desactivamos el doble-clic-zoom nativo.
     */
  const ZOOM_PASO = 1;
  let _clicTimer = null;
  map.doubleClickZoom.disable();

  function zoomEnPunto(lngLat, delta) {
    if (!lngLat) return;
    const z = Math.max(0, map.getZoom() + delta);
    map.flyTo({ center: lngLat, zoom: z, duration: 350 });
  }

  map.on("click", (e) => {
    if (modoMedicion) return;            // no interferir con la medición
    const lngLat = e.lngLat;
    // ¿Cayó sobre un polígono del usuario? -> activarlo (sin mover).
    const hits = map.queryRenderedFeatures(e.point, { layers: ["lyr-relleno-fill"] });
    clearTimeout(_clicTimer);
    _clicTimer = setTimeout(() => {
      if (hits && hits.length && hits[0].properties && hits[0].properties.__id) {
        activar(hits[0].properties.__id, false);
      }
      zoomEnPunto(lngLat, ZOOM_PASO);    // clic simple => ACERCAR
    }, 230);
  });
  map.on("dblclick", (e) => {
    if (modoMedicion) return;
    clearTimeout(_clicTimer);
    zoomEnPunto(e.lngLat, -ZOOM_PASO);   // doble clic => ALEJAR
  });

  /* ---------- Popups de polígonos del usuario ---------- */
  map.on("click", "lyr-relleno-fill", (e) => {
    if (modoMedicion) return;
    const f = e.features && e.features[0];
    if (!f) return;
    const pr = f.properties;
    popup.setLngLat(e.lngLat).setHTML(
      "<div style='font-size:13px;line-height:2'>"
      + "<b>" + escaparHtml(pr.nombre || "") + "</b><br>"
      + "<b>Área:</b> " + pr.area_txt + "<br>"
      + "<b>Perímetro:</b> " + pr.perim_txt + "<br>"
      + "<b>Vértices:</b> " + pr.vertices + "</div>"
    ).addTo(map);
  });

  /*
     Menú contextual (clic derecho) sobre un polígono del mapa
     Requisito: seleccionar un polígono individual, hacer clic derecho
     sobre él y elegir "Eliminar" (además de otras acciones rápidas).
     Como en el mapa solo se ven los polígonos marcados, el clic derecho
     acierta justamente sobre un polígono visible.
     */
  const ctxMenu = document.getElementById("ctx-menu");
  let _ctxTargetId = null;

  function cerrarCtxMenu() {
    if (ctxMenu) { ctxMenu.hidden = true; }
    _ctxTargetId = null;
  }

  function abrirCtxMenu(x, y, id) {
    if (!ctxMenu) return;
    _ctxTargetId = id;
    const p = Almacen.get(id);
    document.getElementById("ctx-title").textContent = p ? p.nombre : "Polígono";
    // Mostrar primero (oculto->visible) para medir su tamaño real.
    ctxMenu.hidden = false;
    const rect = ctxMenu.getBoundingClientRect();
    const vw = window.innerWidth, vh = window.innerHeight;
    let px = x, py = y;
    if (px + rect.width > vw - 8) px = vw - rect.width - 8;
    if (py + rect.height > vh - 8) py = vh - rect.height - 8;
    ctxMenu.style.left = Math.max(8, px) + "px";
    ctxMenu.style.top = Math.max(8, py) + "px";
  }

  // Clic derecho del navegador sobre el canvas del mapa.
  map.getCanvas().addEventListener("contextmenu", (ev) => {
    ev.preventDefault();
    const rect = map.getCanvas().getBoundingClientRect();
    const pt = [ev.clientX - rect.left, ev.clientY - rect.top];
    let feats = [];
    try {
      feats = map.queryRenderedFeatures(pt, { layers: ["lyr-relleno-fill"] });
    } catch (e) { feats = []; }
    if (!feats.length) { cerrarCtxMenu(); return; }
    const id = feats[0].properties && feats[0].properties.__id;
    if (!id) { cerrarCtxMenu(); return; }
    activar(id, false);   // seleccionar como activo (no centra el mapa)
    abrirCtxMenu(ev.clientX, ev.clientY, id);
  });

  // Cerrar el menú al hacer clic en cualquier otro sitio / al mover mapa.
  document.addEventListener("click", (e) => {
    if (ctxMenu && !ctxMenu.hidden && !ctxMenu.contains(e.target)) cerrarCtxMenu();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") cerrarCtxMenu(); });
  map.on("movestart", cerrarCtxMenu);
  map.on("zoomstart", cerrarCtxMenu);

  // Acciones del menú contextual.
  document.getElementById("ctx-activar").addEventListener("click", () => {
    if (_ctxTargetId) activar(_ctxTargetId, false);
    cerrarCtxMenu();
  });
  document.getElementById("ctx-zoom").addEventListener("click", () => {
    const p = _ctxTargetId ? Almacen.get(_ctxTargetId) : null;
    if (p) zoomA([p]);
    cerrarCtxMenu();
  });
  document.getElementById("ctx-etiquetar").addEventListener("click", () => {
    const p = _ctxTargetId ? Almacen.get(_ctxTargetId) : null;
    if (p) { p.opciones.area = true; redibujarAnotaciones(); actualizarPanelSeleccion();
      toast("Polígono etiquetado con área y perímetro.", "ok"); }
    cerrarCtxMenu();
  });
  document.getElementById("ctx-eliminar").addEventListener("click", () => {
    const id = _ctxTargetId;
    const p = id ? Almacen.get(id) : null;
    cerrarCtxMenu();
    if (!p) return;
    if (!confirm('¿Eliminar el polígono "' + p.nombre + '"?')) return;
    eliminarPoligonoPorId(id);
    toast("Polígono eliminado.", "ok");
  });

  /*
     Cargar GeoJSON -> N polígonos
     (la geometría ya es 4326; no hay que crear objetos Esri Polygon)
     */
  function agregarFeatures(gj, etiquetaOrigen) {
    if (typeof gj === "string") {
      try { gj = JSON.parse(gj); } catch (e) { toast("GeoJSON inválido.", "err"); return 0; }
    }
    const feats = gj.features || [];
    let agregados = 0, primer = null;
    const grupo = etiquetaOrigen || "Capa cargada";

    feats.forEach((f, idx) => {
      const g = f.geometry;
      if (!g) return;
      const props = f.properties || {};
      const baseNombre = props.nombre || props.NOMBRE || props.name
        || (etiquetaOrigen ? etiquetaOrigen + " " : "Polígono ") + (idx + 1);
      const extra = (props.area_m2 != null || props.area_km2 != null) ? {
        area_m2: props.area_m2 != null ? props.area_m2 : (props.area_km2 != null ? props.area_km2 * 1e6 : null),
        perim_m: props.perim_m != null ? props.perim_m : (props.perim_km != null ? props.perim_km * 1e3 : null),
        vertices: props.n_vertices != null ? props.n_vertices : null,
        lados_m: Array.isArray(props.lados_m) ? props.lados_m : null,
      } : null;

      if (g.type === "Polygon") {
        const it = registrarPoligono({ type: "Polygon", coordinates: g.coordinates }, baseNombre, extra, grupo);
        Almacen.marcados.add(it.id);
        if (!primer) primer = it; agregados++;
      } else if (g.type === "MultiPolygon") {
        g.coordinates.forEach((poly, k) => {
          const it = registrarPoligono({ type: "Polygon", coordinates: poly },
            baseNombre + (g.coordinates.length > 1 ? " (" + (k + 1) + ")" : ""), extra, grupo);
          Almacen.marcados.add(it.id);
          if (!primer) primer = it; agregados++;
        });
      }
    });

    if (agregados) {
      sincronizarRelleno();
      refrescarTabla();
      document.getElementById("chk-user").checked = true;
      setCapaUsuarioVisible(true);
      zoomA(Almacen.items);
      if (primer) activar(primer.id, false);
      if (GrillaCfg.auto && capaGrillaVisible()) dibujarGrilla();
    }
    return agregados;
  }

  /*
     API REST (Flask) — sin cambios de contrato
     */
  let SERVIDOR_OK = false, GPD_OK = false;

  async function comprobarServidor() {
    try {
      const r = await fetch("/api/salud");
      const j = await r.json();
      SERVIDOR_OK = j.ok; GPD_OK = j.geopandas;
      const est = document.getElementById("estado-servidor");
      est.textContent = GPD_OK
        ? "Servidor listo (geopandas activo)."
        : "Servidor activo, pero sin geopandas: solo demo.";
    } catch (e) {
      SERVIDOR_OK = false;
      document.getElementById("estado-servidor").textContent =
        "Sin servidor: solo búsqueda y capas del Perú.";
    }
  }

  const fileVector = document.getElementById("fileVector");
  const SHP_OBLIG = ["shx", "dbf"], SHP_OPC = ["prj", "cpg"];

  function validarSeleccionShp(files) {
    const exts = files.map((f) => f.name.split(".").pop().toLowerCase());
    if (!exts.includes("shp")) return { ok: true };
    const faltanOblig = SHP_OBLIG.filter((e) => !exts.includes(e));
    if (faltanOblig.length) {
      return { ok: false, msg: "Falta(n) el/los archivo(s) ." + faltanOblig.join(", .")
        + " del shapefile. Selecciona TODOS los archivos con el mismo nombre "
        + "(.shp, .shx, .dbf y .prj) a la vez." };
    }
    if (!exts.includes("prj"))
      toast("Aviso: el shapefile no incluye .prj; se usará el datum/zona elegido.", "warn", 4500);
    return { ok: true };
  }

  document.getElementById("btn-cargar").addEventListener("click", () => {
    if (!GPD_OK) return toast("El servidor no tiene geopandas instalado.", "warn", 4000);
    fileVector.value = ""; fileVector.click();
  });

  fileVector.addEventListener("change", async (e) => {
    const files = Array.from(e.target.files);
    if (!files.length) return;
    const chequeo = validarSeleccionShp(files);
    if (!chequeo.ok) { toast(chequeo.msg, "err", 6000); return; }

    const fd = new FormData();
    files.forEach((f) => fd.append("archivo", f, f.name));
    fd.append("datum", document.getElementById("datum-select").value);
    fd.append("zona", document.getElementById("zona-select").value);

    toast("Procesando en el servidor…");
    try {
      const r = await fetch("/api/cargar", {
        method: "POST", headers: { "X-CSRFToken": tokenCsrf() }, body: fd,
      });
      if (!r.ok) {
        let msg = "error";
        try { msg = (await r.json()).error || msg; } catch (e) {}
        throw new Error(msg);
      }
      const nombreBase = (files.find((f) => /\.(shp|gpkg|geojson|json|kml|zip)$/i.test(f.name)) || files[0])
        .name.replace(/\.[^.]+$/, "");
      const n = agregarFeatures(await r.text(), nombreBase);
      toast(n + ' polígono(s) agregado(s) de "' + nombreBase + '".', "ok", 4000);
    } catch (err) {
      toast("Error: " + err.message, "err", 5500);
    }
  });

  /*
     Cambios de unidades -> refrescar todo
     */
  document.getElementById("unidad-area").addEventListener("change", (e) => {
    Unidades.area = e.target.value; sincronizarRelleno(); refrescarTabla(); redibujarAnotaciones();
  });
  document.getElementById("unidad-perim").addEventListener("change", (e) => {
    Unidades.perim = e.target.value; sincronizarRelleno(); refrescarTabla(); redibujarAnotaciones();
  });

  /*
     Análisis: ubicación administrativa (contrato API idéntico)
     */
  const blockAnalisis = document.getElementById("block-analisis");
  const analisisSalida = document.getElementById("analisis-salida");

  function mostrarAnalisis(html) { blockAnalisis.hidden = false; analisisSalida.innerHTML = html; }

  function aGeojsonFeature(p) {
    return {
      type: "Feature",
      properties: { id: p.id, nombre: p.nombre },
      geometry: { type: "Polygon", coordinates: p.geometry.coordinates },
    };
  }

  async function analizarUbicacion() {
    const p = Almacen.get(Almacen.activo) || Almacen.items[0];
    if (!p) return toast("Primero carga o selecciona un polígono.", "warn");
    if (!GPD_OK) return toast("El servidor no tiene geopandas instalado.", "warn", 4000);
    mostrarAnalisis("<div class='ana-loading'>Analizando ubicación…</div>");
    try {
      const r = await fetch("/api/ubicacion", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": tokenCsrf() },
        body: JSON.stringify({ feature: aGeojsonFeature(p) }),
      });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "error");
      if (!j.encontrado) {
        mostrarAnalisis("<div class='ana-card'><b>" + escaparHtml(p.nombre) + "</b><br>"
          + "No se ubicó dentro del territorio peruano.</div>");
        return;
      }
      let html = "<div class='ana-card'><div class='ana-titulo'>📍 " + escaparHtml(p.nombre) + "</div>"
        + "<b>Departamento:</b> " + (j.departamento || "—") + "<br>"
        + "<b>Provincia:</b> " + (j.provincia || "—") + "<br>"
        + "<b>Distrito:</b> " + (j.distrito || "—");
      if (j.distritos && j.distritos.length > 1) {
        html += "<div class='ana-sub'>Abarca " + j.distritos.length + " distritos:</div><ul class='ana-lista'>";
        j.distritos.forEach((d) => {
          html += "<li>" + (d.distrito || "—") + " <i>(" + (d.provincia || "—")
            + ", " + (d.departamento || "—") + ")</i> — " + areaTxt(d.area_m2) + "</li>";
        });
        html += "</ul>";
      }
      html += "</div>";
      mostrarAnalisis(html);
      toast("Ubicación determinada.", "ok");
    } catch (err) {
      toast("Error de ubicación: " + err.message, "err", 5000);
    }
  }

  /*
     Análisis: superposiciones (servidor) + pintado con source dinámica.
     Como alternativa CLIENTE (cuando no hay geopandas), se podría usar
     turf.intersect; aquí mantenemos el contrato del servidor que ya
     devuelve lados implicados y longitudes, más completo.
     */
  let ultimasSuperp = [];

  async function analizarSuperposiciones(silencioso) {
    if (Almacen.items.length < 2)
      return toast("Necesitas al menos 2 polígonos para comparar.", "warn", 4000);
    if (!GPD_OK) return toast("El servidor no tiene geopandas instalado.", "warn", 4000);
    if (!silencioso) mostrarAnalisis("<div class='ana-loading'>Buscando superposiciones…</div>");
    setData(SRC.solapes, FEMPTY);
    try {
      const features = Almacen.items.map(aGeojsonFeature);
      const r = await fetch("/api/superposiciones", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": tokenCsrf() },
        body: JSON.stringify({ features }),
      });
      const j = await r.json();
      if (!j.ok) throw new Error(j.error || "error");
      ultimasSuperp = j.superposiciones || [];

      if (!ultimasSuperp.length) {
        mostrarAnalisis("<div class='ana-card ana-ok'>✔ Ningún polígono se superpone con otro.</div>");
        if (!silencioso) toast("Sin superposiciones.", "ok");
        return ultimasSuperp;
      }

      // Pintar cada solape como Feature en la source de solapes.
      const fcSol = { type: "FeatureCollection", features: [] };
      ultimasSuperp.forEach((s) => {
        if (!s.geometria_4326) return;
        const g = s.geometria_4326;
        if (g.type === "Polygon" || g.type === "MultiPolygon") {
          fcSol.features.push({ type: "Feature", geometry: g, properties: {} });
        }
      });
      setData(SRC.solapes, fcSol);

      let html = "<div class='ana-card'><div class='ana-titulo'>⧉ "
        + ultimasSuperp.length + " superposición(es) detectada(s)</div>";
      ultimasSuperp.forEach((s) => {
        const ladA = (s.lados_a || []).map((l) => "L" + l.lado).join(", ") || "—";
        const ladB = (s.lados_b || []).map((l) => "L" + l.lado).join(", ") || "—";
        html += "<div class='ana-superp'>"
          + "<b>#" + s.a_indice + " " + escaparHtml(s.a_nombre) + "</b> ⟷ "
          + "<b>#" + s.b_indice + " " + escaparHtml(s.b_nombre) + "</b><br>"
          + "Área compartida: " + areaTxt(s.area_m2) + "<br>"
          + "<span class='ana-pct'>" + s.pct_a + "% de #" + s.a_indice
          + " · " + s.pct_b + "% de #" + s.b_indice + "</span>"
          + "<span class='ana-lados'>Lados implicados — #" + s.a_indice + ": " + ladA
          + " · #" + s.b_indice + ": " + ladB + "</span></div>";
      });
      html += "</div>";
      mostrarAnalisis(html);
      if (!silencioso) toast(ultimasSuperp.length + " superposición(es) encontrada(s).", "warn", 4000);
      return ultimasSuperp;
    } catch (err) {
      toast("Error de análisis: " + err.message, "err", 5000);
      return [];
    }
  }

  /*
     Informe geoespacial (idéntico: solo arma HTML)
     */
  async function generarInforme() {
    if (!Almacen.items.length) return toast("No hay polígonos para informar.", "warn");
    const cont = document.getElementById("informe-contenido");
    cont.innerHTML = "<div class='ana-loading'>Generando informe…</div>";
    abrirModal("informe-modal");

    let sp = Array.isArray(ultimasSuperp) ? ultimasSuperp : [];
    if (Almacen.items.length >= 2 && GPD_OK) {
      try { const r = await analizarSuperposiciones(true); sp = Array.isArray(r) ? r : []; }
      catch (e) { sp = []; }
    }

    const fecha = new Date().toLocaleString("es-PE");
    let html = "<h2>Informe geoespacial — GeoTaller Pro</h2>"
      + "<div class='inf-meta'>Generado: " + fecha
      + " · Polígonos: " + Almacen.items.length
      + " · Unidades: área en " + Unidades.area + ", perímetro en " + Unidades.perim + "</div>";

    html += "<h3>1. Resumen de polígonos</h3><table><thead><tr>"
      + "<th>#</th><th>Nombre</th><th>Área</th><th>Perímetro</th><th>Vértices</th></tr></thead><tbody>";
    Almacen.items.forEach((p, i) => {
      html += "<tr><td>" + (i + 1) + "</td><td>" + escaparHtml(p.nombre) + "</td><td>"
        + areaTxt(p.area_m2) + "</td><td>" + perimTxt(p.perim_m) + "</td><td>"
        + p.vertices + "</td></tr>";
    });
    html += "</tbody></table>";

    html += "<h3>2. Análisis de superposiciones</h3>";
    if (!Array.isArray(sp) || !sp.length) {
      html += "<div class='inf-ok'>No se detectaron superposiciones entre los polígonos cargados.</div>";
    } else {
      html += "<div class='inf-alerta'>Se detectaron <b>" + sp.length + "</b> superposición(es). Detalle:</div>";
      html += "<table><thead><tr><th>Polígono A</th><th>Polígono B</th>"
        + "<th>Área común</th><th>% A</th><th>% B</th>"
        + "<th>Lado(s) en A</th><th>Lado(s) en B</th></tr></thead><tbody>";
      sp.forEach((s) => {
        const ladA = (s.lados_a || []).map((l) => "L" + l.lado + " (" + num(l.long_solape_m, 2) + " m)").join("; ") || "—";
        const ladB = (s.lados_b || []).map((l) => "L" + l.lado + " (" + num(l.long_solape_m, 2) + " m)").join("; ") || "—";
        html += "<tr><td>#" + s.a_indice + " " + escaparHtml(s.a_nombre) + "</td>"
          + "<td>#" + s.b_indice + " " + escaparHtml(s.b_nombre) + "</td>"
          + "<td>" + areaTxt(s.area_m2) + "</td>"
          + "<td>" + s.pct_a + "%</td><td>" + s.pct_b + "%</td>"
          + "<td>" + ladA + "</td><td>" + ladB + "</td></tr>";
      });
      html += "</tbody></table>";
      html += "<p class='inf-meta'>La superposición indica, para cada par de polígonos, "
        + "en qué número de polígono y por qué lado(s) se produce el contacto, "
        + "con la longitud aproximada del solape en cada lado.</p>";
    }
    cont.innerHTML = html;
  }

  document.getElementById("informe-imprimir").addEventListener("click", () => {
    const cont = document.getElementById("informe-contenido").innerHTML;
    const w = window.open("", "_blank");
    if (!w) {
      toast("El navegador bloqueó la ventana de impresión. "
        + "Permite las ventanas emergentes para este sitio.", "err", 6000);
      return;
    }
    w.document.write("<html><head><title>Informe GeoTaller Pro</title>"
      + "<style>body{font-family:Arial, sans-serif;padding:28px;color:#111}"
      + "table{width:100%;border-collapse:collapse;margin:8px 0;font-size:13px}"
      + "th,td{border:1px solid #999;padding:6px 9px;text-align:left}"
      + "th{background:#eee}h2{margin:0 0 4px}h3{color:#1d4ed8;margin-top:20px}"
      + ".inf-alerta{background:#fef3c7;border:1px solid #f59e0b;padding:10px;border-radius:6px}"
      + ".inf-ok{background:#dcfce7;border:1px solid #16a34a;padding:10px;border-radius:6px}"
      + ".inf-meta{color:#555;font-size:12px}</style></head><body>"
      + cont + "</body></html>");
    w.document.close(); w.focus();
    setTimeout(() => { try { w.print(); } catch (e) {} }, 400);
  });

  /*
     Tabla de atributos (modal grande)
     */
  const atribBody = document.getElementById("atrib-body");
  const atribResumen = document.getElementById("atrib-resumen");
  const atribCheckAll = document.getElementById("atrib-check-all");

  function refrescarTablaAtributos() {
    atribBody.innerHTML = "";
    let n = 0;
    Almacen.grupos().forEach((gr) => {
      const trG = document.createElement("tr");
      trG.className = "atrib-grupo";
      trG.innerHTML = `<td colspan="8"><span class="grp-ico">🗂</span> `
        + `<b>${escaparHtml(gr.grupo)}</b> <span class="grp-badge">${gr.items.length}</span></td>`;
      atribBody.appendChild(trG);

      gr.items.forEach((p) => {
        n++;
        const tr = document.createElement("tr");
        if (Almacen.marcados.has(p.id)) tr.classList.add("marcado");
        const c = "rgb(" + p.color.join(",") + ")";
        const chk = Almacen.marcados.has(p.id) ? "checked" : "";
        tr.innerHTML =
          `<td class="col-chk"><input type="checkbox" class="atrib-chk" ${chk}></td>`
          + "<td>" + n + "</td>"
          + '<td><span class="dot-color" style="background:' + c + '"></span></td>'
          + "<td class='sangria'>" + escaparHtml(p.nombre) + "</td>"
          + "<td>" + areaTxt(p.area_m2) + "</td>"
          + "<td>" + perimTxt(p.perim_m) + "</td>"
          + "<td>" + p.vertices + "</td>"
          + '<td class="col-accion"><button class="row-del" title="Eliminar este polígono">🗑</button></td>';
        tr.querySelector(".atrib-chk").addEventListener("change", (e) => {
          if (e.target.checked) Almacen.marcados.add(p.id);
          else Almacen.marcados.delete(p.id);
          refrescarTabla();
        });
        tr.querySelector(".row-del").addEventListener("click", (e) => {
          e.stopPropagation();
          if (!confirm('¿Eliminar el polígono "' + p.nombre + '"?')) return;
          eliminarPoligonoPorId(p.id);
          refrescarTablaAtributos();
        });
        tr.addEventListener("click", (e) => {
          if (e.target.classList.contains("atrib-chk") || e.target.classList.contains("row-del")) return;
          activar(p.id, true);
        });
        atribBody.appendChild(tr);
      });
    });
    atribResumen.textContent = Almacen.items.length + " polígono(s) · "
      + Almacen.marcados.size + " seleccionado(s)";
    atribCheckAll.checked = Almacen.items.length > 0 && Almacen.marcados.size === Almacen.items.length;
  }

  atribCheckAll.addEventListener("change", (e) => {
    if (e.target.checked) Almacen.items.forEach((p) => Almacen.marcados.add(p.id));
    else Almacen.marcados.clear();
    refrescarTabla();
  });
  document.getElementById("atrib-sel-todos").addEventListener("click", () => {
    Almacen.items.forEach((p) => Almacen.marcados.add(p.id)); refrescarTabla();
  });
  document.getElementById("atrib-sel-ninguno").addEventListener("click", () => {
    Almacen.marcados.clear(); refrescarTabla();
  });
  document.getElementById("atrib-etiquetar").addEventListener("click", () => {
    const sel = Almacen.seleccionados();
    if (!sel.length) return toast("Marca al menos un polígono.", "warn");
    sel.forEach((p) => { p.opciones.area = true; p.opciones.lados = true; });
    redibujarAnotaciones();
    toast(sel.length + " polígono(s) etiquetado(s).", "ok");
  });
  document.getElementById("atrib-zoom").addEventListener("click", () => {
    const sel = Almacen.seleccionados();
    zoomA(sel.length ? sel : Almacen.items);
  });
  document.getElementById("atrib-exportar-csv").addEventListener("click", () => {
    const sel = Almacen.seleccionados();
    const datos = sel.length ? sel : Almacen.items;
    if (!datos.length) return toast("Nada que exportar.", "warn");
    let csv = "n,nombre,area_m2,area_ha,area_km2,perim_m,perim_km,vertices\n";
    datos.forEach((p, i) => {
      csv += [i + 1, '"' + p.nombre.replace(/"/g, '""') + '"',
        p.area_m2.toFixed(2), (p.area_m2 / 1e4).toFixed(4), (p.area_m2 / 1e6).toFixed(6),
        p.perim_m.toFixed(2), (p.perim_m / 1e3).toFixed(4), p.vertices].join(",") + "\n";
    });
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = "atributos_geotaller.csv"; a.click();
    toast("CSV de atributos descargado.", "ok");
  });

  /*
     Grilla de coordenadas UTM (configurable).
     ArcGIS dibujaba Polyline + text en una GraphicsLayer. Aquí
     usamos dos sources: líneas (line layer) y etiquetas (symbol).
     */
  const GrillaCfg = {
    intervalo: 1000, grosor: 3, tipo: "solid",
    color: "#ffffff", etiquetas: true, auto: true,
  };
  let _grillaVisible = false;
  let _grillaTieneLineas = false;
  function capaGrillaVisible() { return _grillaVisible; }

  function dashArrayDe(tipo) {
    // MapLibre usa line-dasharray (en múltiplos del ancho de línea).
    return { solid: null, dash: [3, 2], dot: [1, 2], "dash-dot": [3, 2, 1, 2] }[tipo] || null;
  }

  function metrosBonitos(m) {
    const pot = Math.pow(10, Math.floor(Math.log10(m)));
    const f = m / pot;
    const mult = f >= 5 ? 5 : f >= 2 ? 2 : 1;
    return mult * pot;
  }

  function intervaloAuto(extentMetros) {
    const span = Math.max(extentMetros.ancho, extentMetros.alto);
    return metrosBonitos(span / 8) || 1000;
  }

  function bboxItems(items) {
    // bbox en 4326 [minLon,minLat,maxLon,maxLat]
    const fc = { type: "FeatureCollection", features: items.map((p) => turf.feature(p.geometry)) };
    return turf.bbox(fc);
  }

  function dibujarGrilla() {
    const fcLine = { type: "FeatureCollection", features: [] };
    const fcTxt = { type: "FeatureCollection", features: [] };

    const sel = Almacen.seleccionados().slice();
    const act = Almacen.get(Almacen.activo);
    if (act && !sel.some((p) => p.id === act.id)) sel.push(act);
    const items = sel.length ? sel : Almacen.items;
    if (!items.length) { toast("Carga un polígono para generar la grilla.", "warn"); return; }

    let bb;
    try { bb = bboxItems(items); } catch (e) { toast("No se pudo determinar el área de la grilla.", "warn"); return; }
    if (!bb || !Number.isFinite(bb[0])) { toast("No se pudo determinar el área de la grilla.", "warn"); return; }

    // Expandir ~12%.
    const dx = (bb[2] - bb[0]) * 0.06, dy = (bb[3] - bb[1]) * 0.06;
    const ext = { xmin: bb[0] - dx, ymin: bb[1] - dy, xmax: bb[2] + dx, ymax: bb[3] + dy };

    const sw = utmDe(ext.xmin, ext.ymin);
    const ne = utmDe(ext.xmax, ext.ymax);
    const anchoM = Math.abs(ne.este - sw.este);
    const altoM = Math.abs(ne.norte - sw.norte);

    let paso = GrillaCfg.intervalo;
    if (GrillaCfg.auto) {
      paso = intervaloAuto({ ancho: anchoM, alto: altoM });
      GrillaCfg.intervalo = paso;
      document.getElementById("g-intervalo").value = paso;
    }
    if (!paso || paso <= 0 || !Number.isFinite(paso)) paso = 1000;

    const MAX_LINEAS = 60, MIN_LINEAS = 4;
    function ajustarPaso(spanM) {
      if (spanM <= 0) return paso;
      let pasoX = paso, nLineas = spanM / pasoX, guard = 0;
      while (nLineas > MAX_LINEAS && guard++ < 20) { pasoX *= 2; nLineas = spanM / pasoX; }
      while (nLineas < MIN_LINEAS && pasoX > 10 && guard++ < 40) { pasoX /= 2; nLineas = spanM / pasoX; }
      return Math.max(10, metrosBonitos(pasoX) || pasoX);
    }
    paso = ajustarPaso(Math.max(anchoM, altoM));
    if (GrillaCfg.auto) { GrillaCfg.intervalo = paso; document.getElementById("g-intervalo").value = paso; }

    // Interpolación lineal UTM->lon/lat sobre la extensión (retícula visual).
    const dEste = (ne.este - sw.este) || 1;
    const dNorte = (ne.norte - sw.norte) || 1;
    const lonEn = (este) => ext.xmin + ((este - sw.este) / dEste) * (ext.xmax - ext.xmin);
    const latEn = (norte) => ext.ymin + ((norte - sw.norte) / dNorte) * (ext.ymax - ext.ymin);

    const e0 = Math.ceil(sw.este / paso) * paso;
    const n0 = Math.ceil(sw.norte / paso) * paso;

    let dibujadas = 0;
    for (let e = e0; e <= ne.este && dibujadas < 400; e += paso, dibujadas++) {
      const lon = lonEn(e);
      fcLine.features.push({ type: "Feature",
        geometry: { type: "LineString", coordinates: [[lon, ext.ymin], [lon, ext.ymax]] }, properties: {} });
      if (GrillaCfg.etiquetas) {
        const etqE = Math.round(e).toLocaleString("es-PE");
        // Borde inferior: empujar la etiqueta hacia adentro (abajo→arriba).
        fcTxt.features.push({ type: "Feature", geometry: { type: "Point", coordinates: [lon, ext.ymin] },
          properties: { label: etqE, offset: [0, 0.8] } });
        // Borde superior: empujar hacia adentro (arriba→abajo).
        fcTxt.features.push({ type: "Feature", geometry: { type: "Point", coordinates: [lon, ext.ymax] },
          properties: { label: etqE, offset: [0, -0.8] } });
      }
    }
    dibujadas = 0;
    for (let n = n0; n <= ne.norte && dibujadas < 400; n += paso, dibujadas++) {
      const lat = latEn(n);
      fcLine.features.push({ type: "Feature",
        geometry: { type: "LineString", coordinates: [[ext.xmin, lat], [ext.xmax, lat]] }, properties: {} });
      if (GrillaCfg.etiquetas) {
        const etqN = Math.round(n).toLocaleString("es-PE");
        // Borde izquierdo: empujar hacia adentro (izq→der).
        fcTxt.features.push({ type: "Feature", geometry: { type: "Point", coordinates: [ext.xmin, lat] },
          properties: { label: etqN, offset: [1.6, 0] } });
        // Borde derecho: empujar hacia adentro (der→izq).
        fcTxt.features.push({ type: "Feature", geometry: { type: "Point", coordinates: [ext.xmax, lat] },
          properties: { label: etqN, offset: [-1.6, 0] } });
      }
    }

    setData(SRC.grilla, fcLine);
    setData(SRC.grillaTxt, GrillaCfg.etiquetas ? fcTxt : FEMPTY);
    _grillaTieneLineas = fcLine.features.length > 0;

    // Aplicar estilo de línea (color/grosor/dash) en caliente.
    if (map.getLayer("lyr-grilla")) {
      map.setPaintProperty("lyr-grilla", "line-color", GrillaCfg.color);
      map.setPaintProperty("lyr-grilla", "line-width", GrillaCfg.grosor);
      const da = dashArrayDe(GrillaCfg.tipo);
      if (da) map.setPaintProperty("lyr-grilla", "line-dasharray", da);
      else map.setPaintProperty("lyr-grilla", "line-dasharray", [1]);
    }

    if (!fcLine.features.length) {
      toast("No se generaron líneas de grilla; prueba un intervalo menor.", "warn", 4500);
    }

    setGrillaVisible(true);
    document.getElementById("chk-grilla").checked = true;
    document.getElementById("ley-grilla-item").hidden = false;
    const leyLine = document.querySelector("#ley-grilla-item .ley-line");
    if (leyLine) leyLine.style.background = GrillaCfg.color;
    actualizarLeyenda();
  }

  function setGrillaVisible(v) {
    _grillaVisible = v;
    const vis = v ? "visible" : "none";
    if (map.getLayer("lyr-grilla")) map.setLayoutProperty("lyr-grilla", "visibility", vis);
    if (map.getLayer("lyr-grilla-txt")) map.setLayoutProperty("lyr-grilla-txt", "visibility", vis);
  }

  function quitarGrilla() {
    setData(SRC.grilla, FEMPTY); setData(SRC.grillaTxt, FEMPTY);
    _grillaTieneLineas = false;
    setGrillaVisible(false);
    document.getElementById("chk-grilla").checked = false;
    document.getElementById("ley-grilla-item").hidden = true;
  }

  /* Convierte una escala cartográfica 1:N a un intervalo de grilla "bonito"
     en metros. Regla práctica: intervalo ≈ N/10, redondeado a 1/2/5·10^k.
     Ej.: 1:10000 -> 1000 m; 1:5000 -> 500 m; 1:50000 -> 5000 m. */
  function intervaloDeEscala(escala) {
    const e = Number(escala);
    if (!e || e <= 0 || !Number.isFinite(e)) return GrillaCfg.intervalo;
    return Math.max(10, metrosBonitos(e / 10) || 1000);
  }

  function leerConfigGrilla() {
    GrillaCfg.intervalo = Math.max(10, Number(document.getElementById("g-intervalo").value) || 1000);
    GrillaCfg.grosor = Math.max(0.25, Number(document.getElementById("g-grosor").value) || 3);
    GrillaCfg.tipo = document.getElementById("g-tipo").value;
    GrillaCfg.color = document.getElementById("g-color").value;
    GrillaCfg.etiquetas = document.getElementById("g-etiquetas").value === "si";
    GrillaCfg.auto = document.getElementById("g-auto").checked;
    // Tamaño de fuente de etiquetas (afecta grilla y etiquetas generales).
    const f = Number(document.getElementById("g-fuente").value);
    if (f && f >= 6) LabelCfg.size = f;
    aplicarTamanoFuenteEtiquetas();
  }

  /* Aplica LabelCfg.size a las capas de texto (grilla + anotaciones). */
  function aplicarTamanoFuenteEtiquetas() {
    if (map.getLayer("lyr-grilla-txt"))
      map.setLayoutProperty("lyr-grilla-txt", "text-size", LabelCfg.size);
    // Las anotaciones (área/lados/vértices) usan "size" por feature; se
    // recalculan al redibujar para tomar el nuevo LabelCfg.size.
    redibujarAnotaciones();
  }

  document.getElementById("g-auto").addEventListener("change", (e) => {
    document.getElementById("g-intervalo").disabled = e.target.checked;
    document.getElementById("g-auto-hint").style.display = e.target.checked ? "block" : "none";
  });
  // Escala 1:N (modal) -> intervalo de paso + desactiva el ajuste automático.
  document.getElementById("g-escala").addEventListener("change", (e) => {
    const inter = intervaloDeEscala(e.target.value);
    document.getElementById("g-intervalo").value = inter;
    const gauto = document.getElementById("g-auto");
    gauto.checked = false;
    document.getElementById("g-intervalo").disabled = false;
    document.getElementById("g-auto-hint").style.display = "none";
    GrillaCfg.auto = false; GrillaCfg.intervalo = inter;
    if (capaGrillaVisible()) dibujarGrilla();
  });
  document.getElementById("g-aplicar").addEventListener("click", () => {
    leerConfigGrilla(); dibujarGrilla(); cerrarModal("grilla-modal");
    toast("Grilla UTM aplicada (paso " + GrillaCfg.intervalo + " m).", "ok");
  });
  document.getElementById("g-quitar").addEventListener("click", () => {
    quitarGrilla(); cerrarModal("grilla-modal"); toast("Grilla retirada.", "ok");
  });
  document.getElementById("chk-grilla").addEventListener("change", (e) => {
    const toolGrilla = document.getElementById("tool-grilla");
    const grillaRapidaEl = document.getElementById("grilla-rapida");
    if (e.target.checked) {
      if (!_grillaTieneLineas) dibujarGrilla(); else setGrillaVisible(true);
      document.getElementById("ley-grilla-item").hidden = false;
    } else {
      setGrillaVisible(false);
      document.getElementById("ley-grilla-item").hidden = true;
    }
    if (toolGrilla) {
      toolGrilla.setAttribute("aria-pressed", e.target.checked ? "true" : "false");
      toolGrilla.querySelector("span:last-child").textContent = e.target.checked ? "Ocultar Grilla" : "Mostrar Grilla";
    }
    if (grillaRapidaEl) grillaRapidaEl.hidden = !e.target.checked;
  });

  /* ---------- Redibujo dinámico de la grilla al navegar (auto) ---------- */
  let _grillaTimer = null;
  function programarRedibujoGrilla() {
    if (!_grillaVisible || !GrillaCfg.auto || !Almacen.items.length) return;
    clearTimeout(_grillaTimer);
    _grillaTimer = setTimeout(() => {
      if (_grillaVisible && GrillaCfg.auto) dibujarGrilla();
    }, 350);
  }
  map.on("moveend", programarRedibujoGrilla);

  /*
     Leyenda dinámica
     */
  function actualizarLeyenda() {
    const cont = document.getElementById("ley-poligonos");
    if (!cont) return;
    if (!Almacen.items.length) { cont.innerHTML = ""; return; }
    let html = "";
    Almacen.items.forEach((p, i) => {
      const c = "rgb(" + p.color.join(",") + ")";
      html += "<div class='ley-item'><span class='ley-dot' style='background:" + c
        + "'></span> #" + (i + 1) + " " + escaparHtml(p.nombre) + "</div>";
    });
    cont.innerHTML = html;
  }
  document.getElementById("ley-cerrar").addEventListener("click", () => {
    document.getElementById("leyenda").hidden = true;
  });

  /*
     Búsqueda local de ciudades del Perú (navegación animada flyTo)
     */
  const LUGARES = [
    { n: "Ayacucho", lat: -13.1588, lon: -74.2235, z: 12 },
    { n: "Lima", lat: -12.0464, lon: -77.0428, z: 11 },
    { n: "Cusco", lat: -13.5320, lon: -71.9675, z: 12 },
    { n: "Arequipa", lat: -16.4090, lon: -71.5375, z: 11 },
    { n: "Huancayo", lat: -12.0653, lon: -75.2049, z: 12 },
    { n: "Ica", lat: -14.0678, lon: -75.7286, z: 11 },
    { n: "Trujillo", lat: -8.1120, lon: -79.0288, z: 11 },
    { n: "Piura", lat: -5.1943, lon: -80.6328, z: 11 },
    { n: "Puno", lat: -15.8402, lon: -70.0219, z: 11 },
    { n: "Puerto Maldonado", lat: -12.5931, lon: -69.1891, z: 11 },
    { n: "Huancavelica", lat: -12.7833, lon: -74.9667, z: 12 },
    { n: "Abancay", lat: -13.6321, lon: -72.8814, z: 12 },
    { n: "Chachapoyas", lat: -6.2333, lon: -77.8667, z: 12 },
    { n: "Moyobamba", lat: -6.0392, lon: -76.9747, z: 12 },
    { n: "Iquitos", lat: -3.7437, lon: -73.2516, z: 11 },
    { n: "Tacna", lat: -18.0066, lon: -70.2463, z: 12 },
    { n: "Cajamarca", lat: -7.1638, lon: -78.5003, z: 12 },
    { n: "Huaraz", lat: -9.5278, lon: -77.5278, z: 12 },
  ];
  const inputBuscar = document.getElementById("buscar");
  const cajaRes = document.getElementById("resultados");
  inputBuscar.addEventListener("input", function () {
    const q = this.value.trim().toLowerCase();
    cajaRes.innerHTML = "";
    if (q.length < 2) return;
    LUGARES.filter((l) => l.n.toLowerCase().includes(q)).forEach((l) => {
      const d = document.createElement("li");
      d.className = "res-item"; d.textContent = l.n;
      d.onclick = () => {
        map.flyTo({ center: [l.lon, l.lat], zoom: l.z, duration: 1200 });
        cajaRes.innerHTML = ""; inputBuscar.value = l.n;
      };
      cajaRes.appendChild(d);
    });
  });

  /*
     Controles de capas admin + usuario
     */
  function setLayerVis(id, visible) {
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
  }
  function setAdminVisible(key, visible) {
    const a = ADMIN[key];
    [a.fill, a.line, a.lbl].forEach((id) => setLayerVis(id, visible));
  }
  function setCapaUsuarioVisible(visible) {
    ["lyr-relleno-fill", "lyr-relleno-line", "lyr-anot-pt", "lyr-anot-txt", "lyr-solapes-fill", "lyr-solapes-line"]
      .forEach((id) => setLayerVis(id, visible));
  }

  document.getElementById("chk-dep").onchange  = (e) => setAdminVisible("dep", e.target.checked);
  document.getElementById("chk-prov").onchange = (e) => setAdminVisible("prov", e.target.checked);
  document.getElementById("chk-dist").onchange = (e) => setAdminVisible("dist", e.target.checked);
  document.getElementById("chk-user").onchange = (e) => setCapaUsuarioVisible(e.target.checked);

  /*
     Mapas base intercambiables.
     map.setStyle() destruye las capas: por eso, tras cambiar el estilo
     base, reconstruimos TODAS las capas/datos del visor.
     */
  let _reconstruyendo = false;
  function cambiarBasemap(bmKey) {
    if (!BASEMAPS[bmKey] || _reconstruyendo) return;
    _reconstruyendo = true;
    basemapActual = bmKey;
    // Permitir que el fallback automático vuelva a evaluarse para el nuevo
    // estilo (setStyle recrea el source "bm-base" con los tiles originales).
    _fallbackHecho[bmKey] = false;
    map.setStyle(styleBase(bmKey));
    // setStyle borra todas las fuentes/capas; "idle" garantiza que el
    // nuevo estilo base ya está cargado antes de reconstruir las nuestras.
    map.once("idle", async () => {
      await reconstruirCapas();
      _reconstruyendo = false;
    });
  }

  document.querySelectorAll(".bm-btn").forEach((btn) => {
    btn.addEventListener("click", function () {
      cambiarBasemap(this.dataset.bm);
      document.querySelectorAll(".bm-btn").forEach((b) => b.classList.remove("active"));
      this.classList.add("active");
    });
  });

  /*
     Herramientas: MEDICIÓN con @mapbox/mapbox-gl-draw + Turf.js
     Reemplaza el Measurement widget de ArcGIS.
     - "Medir distancia": modo draw_line_string; al cambiar la geometría
       calculamos turf.length.
     - "Medir área": modo draw_polygon; calculamos turf.area + perímetro.
     El resultado se muestra en un toast y en un panel flotante #medicion-box.
     */
  let draw = null;
  let modoMedicion = null;   // null | "distance" | "area"

  // Caja flotante de resultado de medición.
  const medBox = document.createElement("div");
  medBox.id = "medicion-box";
  medBox.style.cssText =
    "position:absolute;top:64px;right:14px;z-index:30;background:rgba(13,18,28,.92);"
    + "color:#e8eef7;padding:10px 14px;border-radius:10px;font-size:13px;line-height:1.7;"
    + "box-shadow:0 6px 24px rgba(0,0,0,.4);max-width:240px;display:none;border:1px solid rgba(255,255,255,.12)";
  document.body.appendChild(medBox);

  function initDraw() {
    if (draw) return;
    draw = new MapboxDraw({
      displayControlsDefault: false,
      controls: {},
      // estilos básicos para que el dibujo de medición sea visible.
      styles: drawStyles(),
    });
    map.addControl(draw);
    map.on("draw.create", actualizarMedicion);
    map.on("draw.update", actualizarMedicion);
    map.on("draw.render", actualizarMedicion);
  }

  function actualizarMedicion() {
    if (!draw || !modoMedicion) return;
    const data = draw.getAll();
    if (!data.features.length) { medBox.style.display = "none"; return; }
    const f = data.features[data.features.length - 1];
    if (!f || !f.geometry) return;
    try {
      if (modoMedicion === "distance" && f.geometry.type === "LineString") {
        const m = turf.length(f, { units: "kilometers" }) * 1000;
        medBox.style.display = "block";
        medBox.innerHTML = "<b>Distancia</b><br>" + perimTxt(m)
          + (Unidades.perim !== "km" ? "<br>" + num(m / 1000, 3) + " km" : "");
      } else if (modoMedicion === "area" && f.geometry.type === "Polygon") {
        const area = turf.area(f);
        const ring = f.geometry.coordinates[0] || [];
        const per = ring.length > 1 ? turf.length(turf.lineString(ring), { units: "kilometers" }) * 1000 : 0;
        medBox.style.display = "block";
        medBox.innerHTML = "<b>Área</b><br>" + areaTxt(area)
          + "<br><b>Perímetro</b><br>" + perimTxt(per);
      }
    } catch (e) {}
  }

  function limpiarMedicion() {
    if (draw) draw.deleteAll();
    medBox.style.display = "none";
  }

  function drawStyles() {
    // Estilos mínimos de mapbox-gl-draw (puntos/líneas/relleno activos e inactivos).
    return [
      { id: "gl-draw-line", type: "line",
        filter: ["all", ["==", "$type", "LineString"], ["!=", "mode", "static"]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#22d3ee", "line-width": 3, "line-dasharray": [0.4, 2] } },
      { id: "gl-draw-polygon-fill", type: "fill",
        filter: ["all", ["==", "$type", "Polygon"], ["!=", "mode", "static"]],
        paint: { "fill-color": "#22d3ee", "fill-opacity": 0.12 } },
      { id: "gl-draw-polygon-stroke", type: "line",
        filter: ["all", ["==", "$type", "Polygon"], ["!=", "mode", "static"]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: { "line-color": "#22d3ee", "line-width": 2.5 } },
      { id: "gl-draw-vertex", type: "circle",
        filter: ["all", ["==", "meta", "vertex"], ["==", "$type", "Point"]],
        paint: { "circle-radius": 5, "circle-color": "#ffffff", "circle-stroke-color": "#22d3ee", "circle-stroke-width": 2 } },
    ];
  }

  const btnMedir = document.getElementById("btn-medir");
  const btnArea = document.getElementById("btn-area");

  btnMedir.addEventListener("click", function () {
    initDraw();
    if (modoMedicion === "distance") {
      modoMedicion = null; limpiarMedicion();
      try { draw.changeMode("simple_select"); } catch (e) {}
      this.classList.remove("active");
      this.innerHTML = '<span class="ic">∟</span> Medir distancia'; return;
    }
    modoMedicion = "distance"; limpiarMedicion();
    try { draw.changeMode("draw_line_string"); } catch (e) {}
    this.classList.add("active"); btnArea.classList.remove("active");
    btnArea.innerHTML = '<span class="ic">▱</span> Medir área';
    this.innerHTML = '<span class="ic">⏹</span> Detener medición';
    toast("Clic para medir distancia. Doble clic para terminar.");
  });
  btnArea.addEventListener("click", function () {
    initDraw();
    if (modoMedicion === "area") {
      modoMedicion = null; limpiarMedicion();
      try { draw.changeMode("simple_select"); } catch (e) {}
      this.classList.remove("active");
      this.innerHTML = '<span class="ic">▱</span> Medir área'; return;
    }
    modoMedicion = "area"; limpiarMedicion();
    try { draw.changeMode("draw_polygon"); } catch (e) {}
    this.classList.add("active"); btnMedir.classList.remove("active");
    btnMedir.innerHTML = '<span class="ic">∟</span> Medir distancia';
    this.innerHTML = '<span class="ic">⏹</span> Detener medición';
    toast("Dibuja un polígono para medir área y perímetro.");
  });

  document.getElementById("btn-zoom").addEventListener("click", () => zoomA(Almacen.items));
  document.getElementById("btn-ayacucho").addEventListener("click", () => {
    map.flyTo({ center: [-74.22, -13.16], zoom: 11, duration: 1200 }); toast("Yendo a Ayacucho.");
  });
  document.getElementById("btn-peru").addEventListener("click", () => {
    map.flyTo({ center: [-75.5, -9.2], zoom: 5, duration: 1200 }); toast("Vista general del Perú.");
  });

  /* ---------- Captura PNG (toDataURL) ----------
     MapLibre dibuja de forma asíncrona; forzamos un render y, en el
     siguiente frame, leemos el canvas (preserveDrawingBuffer:true). */
  function capturaPng() {
    map.once("render", () => {
      try {
        const url = map.getCanvas().toDataURL("image/png");
        const a = document.createElement("a");
        a.href = url; a.download = "VisorMapaBase_captura.png"; a.click();
        toast("Captura PNG descargada.", "ok");
      } catch (e) {
        toast("No se pudo capturar el mapa: " + e.message, "err", 5000);
      }
    });
    map.triggerRepaint();
  }

  document.getElementById("btn-limpiar").addEventListener("click", () => {
    Almacen.clear();
    refrescarTabla();
    analisisSalida.innerHTML = ""; blockAnalisis.hidden = true;
    quitarGrilla();
    limpiarMedicion();
    toast("Mapa limpio.", "ok");
  });

  /*
     Barra superior: panel toggle + menú avanzado
     */
  document.getElementById("tb-toggle-panel").addEventListener("click", () => {
    document.getElementById("panel").classList.toggle("oculto");
    // El contenedor del mapa cambia de tamaño: avisamos a MapLibre.
    setTimeout(() => map.resize(), 260);
  });

  /*
     Redimensionado del panel: arrastrar la manija derecha lo ensancha.
     El tamaño por defecto (296px) se mantiene; el usuario puede
     ensanchar hasta ~640px o volver a estrechar.
     */
  (function habilitarResizePanel() {
    const panel = document.getElementById("panel");
    const grip = document.getElementById("panel-resizer");
    if (!panel || !grip) return;
    const MIN = 264, MAX = 640;
    let arrastrando = false;

    function onMove(clientX) {
      const rect = panel.getBoundingClientRect();
      let w = clientX - rect.left;
      w = Math.max(MIN, Math.min(MAX, w));
      panel.style.width = w + "px";
    }
    function mover(ev) {
      if (!arrastrando) return;
      const x = ev.touches ? ev.touches[0].clientX : ev.clientX;
      onMove(x);
      ev.preventDefault();
    }
    function soltar() {
      if (!arrastrando) return;
      arrastrando = false;
      grip.classList.remove("activo");
      document.body.classList.remove("panel-resizing");
      // El área del mapa no cambia (panel flota encima), pero por si acaso.
      try { map.resize(); } catch (e) {}
    }
    grip.addEventListener("mousedown", (ev) => {
      arrastrando = true; grip.classList.add("activo");
      document.body.classList.add("panel-resizing"); ev.preventDefault();
    });
    grip.addEventListener("touchstart", (ev) => {
      arrastrando = true; grip.classList.add("activo");
      document.body.classList.add("panel-resizing");
    }, { passive: true });
    window.addEventListener("mousemove", mover);
    window.addEventListener("touchmove", mover, { passive: false });
    window.addEventListener("mouseup", soltar);
    window.addEventListener("touchend", soltar);
    // Doble clic en la manija: restablecer el ancho por defecto.
    grip.addEventListener("dblclick", () => { panel.style.width = "296px"; });
  })();

  const dropdown = document.getElementById("tb-dropdown");
  document.getElementById("tb-avanzado").addEventListener("click", (e) => {
    e.stopPropagation(); dropdown.hidden = !dropdown.hidden;
  });
  document.addEventListener("click", (e) => {
    if (!dropdown.hidden && !e.target.closest(".tb-menu")) dropdown.hidden = true;
  });
  dropdown.querySelectorAll(".tb-item").forEach((b) => {
    b.addEventListener("click", () => {
      dropdown.hidden = true;
      const act = b.dataset.act;
      if (act === "tabla-atributos") { refrescarTablaAtributos(); abrirModal("atrib-modal"); }
      else if (act === "superp") analizarSuperposiciones(false);
      else if (act === "informe") generarInforme();
      else if (act === "grilla") {
        // Presincronizar el modal con la configuración vigente.
        document.getElementById("g-intervalo").value = GrillaCfg.intervalo;
        document.getElementById("g-intervalo").disabled = GrillaCfg.auto;
        document.getElementById("g-grosor").value = GrillaCfg.grosor;
        document.getElementById("g-color").value = GrillaCfg.color;
        document.getElementById("g-tipo").value = GrillaCfg.tipo;
        document.getElementById("g-etiquetas").value = GrillaCfg.etiquetas ? "si" : "no";
        document.getElementById("g-auto").checked = GrillaCfg.auto;
        document.getElementById("g-fuente").value = LabelCfg.size;
        document.getElementById("g-auto-hint").style.display = GrillaCfg.auto ? "block" : "none";
        abrirModal("grilla-modal");
      }
      else if (act === "leyenda") {
        const ley = document.getElementById("leyenda"); ley.hidden = !ley.hidden;
      }
      else if (act === "ubicacion") analizarUbicacion();
      else if (act === "captura") capturaPng();
    });
  });
  document.getElementById("btn-abrir-tabla").addEventListener("click", () => {
    refrescarTablaAtributos(); abrirModal("atrib-modal");
  });

  /*
     CONGELAR — bloquea el desplazamiento (pan) del mapa pero conserva
     el ZOOM (rueda, botones +/-, doble clic, pellizco táctil).
     ArcGIS interceptaba "drag"/"key-down" a nivel de MapView; con
     MapLibre basta con deshabilitar los handlers de interacción
     dragPan/keyboard, que son independientes de los de zoom.
     */
  let _mapaCongelado = false;

  function aplicarCongelado(activo) {
    _mapaCongelado = activo;
    if (activo) { map.dragPan.disable(); map.keyboard.disable(); }
    else { map.dragPan.enable(); map.keyboard.enable(); }
    const vd = document.getElementById("viewDiv");
    if (vd) vd.classList.toggle("mapa-congelado", activo);
  }

  function toggleCongelar(btn) {
    const nuevo = !_mapaCongelado;
    aplicarCongelado(nuevo);
    if (btn) {
      btn.setAttribute("aria-pressed", nuevo ? "true" : "false");
      const txt = btn.querySelector("span:last-child");
      if (txt) txt.textContent = nuevo ? "Congelado ✓" : "Congelar";
    }
    toast(
      nuevo
        ? "Mapa CONGELADO: desplazamiento bloqueado. Solo puedes hacer zoom."
        : "Mapa DESCONGELADO: navegación libre habilitada.",
      nuevo ? "warn" : "ok", 3200
    );
  }

  /*
     HERRAMIENTAS PRINCIPALES (barra siempre visible)
     Reutilizan la lógica ya existente del visor.
     */

  // 1) Cargar polígonos -> abre el mismo selector de archivos que
  //    usa el botón "Agregar capa" del panel avanzado.
  document.getElementById("tool-cargar").addEventListener("click", () => {
    if (!GPD_OK) return toast("El servidor no tiene geopandas instalado.", "warn", 4000);
    fileVector.value = ""; fileVector.click();
  });

  // 2) Etiquetar área y perímetro (TOGGLE) -> sobre seleccionados o, si no
  //    hay selección, sobre TODOS los polígonos cargados.
  //    · Al ACTIVAR: enciende la etiqueta de área/perímetro del objetivo.
  //    · Al DESACTIVAR (todos ya etiquetados): apaga las etiquetas de área
  //      y perímetro de TODOS los polígonos cargados y, además, deselecciona
  //      automáticamente todos los polígonos (quedan sin marcar).
  document.getElementById("tool-etiquetar").addEventListener("click", () => {
    if (!Almacen.items.length) return toast("Primero carga al menos un polígono.", "warn");
    const sel = Almacen.seleccionados();
    const objetivo = sel.length ? sel : Almacen.items;
    // ¿Ya están todos los del objetivo con área activada? -> toggle OFF.
    const todosEtiquetados = objetivo.every((p) => p.opciones.area);
    if (todosEtiquetados) {
      // Apaga las etiquetas de área/perímetro y el resaltado suave en todos
      // los polígonos cargados, conservando la selección para que sigan
      // visibles en el mapa (el relleno solo dibuja los polígonos marcados).
      Almacen.items.forEach((p) => { p.opciones.area = false; p._realceEtiqueta = false; });
      redibujarAnotaciones();
      sincronizarRelleno();      // refresca el relleno sin tocar la selección
      actualizarPanelSeleccion();
      toast("Etiquetas de área y perímetro retiradas (los polígonos siguen visibles).", "ok");
      return;
    }
    // Al ACTIVAR: encender etiqueta + marcar con un color suave de resalte
    // para que se distinga visualmente qué polígonos están etiquetados.
    objetivo.forEach((p) => {
      p.opciones.area = true;
      p.opciones.lados = false;
      p.opciones.vertices = false;
      p._realceEtiqueta = true;   // resaltado suave activo
    });
    redibujarAnotaciones();
    sincronizarRelleno();        // aplica el color de resalte suave
    actualizarPanelSeleccion();
    toast(objetivo.length + " polígono(s) etiquetado(s) con área y perímetro.", "ok");
  });

  // 3) Mostrar / ocultar grilla (toggle) + panel de controles rápidos.
  const grillaRapida = document.getElementById("grilla-rapida");

  document.getElementById("tool-grilla").addEventListener("click", function () {
    const activar = this.getAttribute("aria-pressed") !== "true";
    const chk = document.getElementById("chk-grilla");
    if (activar) {
      if (!Almacen.items.length) {
        toast("Primero carga al menos un polígono para trazar la grilla.", "warn");
        return;
      }
      dibujarGrilla();
      grillaRapida.hidden = false;
      // Sincronizar controles rápidos con la configuración vigente.
      document.getElementById("qg-color").value = GrillaCfg.color;
      document.getElementById("qg-grosor").value = GrillaCfg.grosor;
      document.getElementById("qg-grosor-val").textContent = GrillaCfg.grosor + " px";
      document.getElementById("qg-fuente").value = LabelCfg.size;
      document.getElementById("qg-fuente-val").textContent = LabelCfg.size + " pt";
      document.getElementById("qg-alpha").value = 0;
      document.getElementById("qg-alpha-val").textContent = "0%";
    } else {
      quitarGrilla();
      grillaRapida.hidden = true;
    }
    if (chk) chk.checked = activar;
    this.setAttribute("aria-pressed", activar ? "true" : "false");
    this.querySelector("span:last-child").textContent = activar ? "Ocultar Grilla" : "Mostrar Grilla";
    toast(activar ? "Grilla UTM visible." : "Grilla UTM oculta.", "ok", 1800);
  });

  // Controles rápidos de la grilla: aplican cambios en tiempo real
  // usando setPaintProperty (mucho más barato que redibujar).
  document.getElementById("qg-color").addEventListener("input", (e) => {
    GrillaCfg.color = e.target.value;
    document.getElementById("g-color").value = e.target.value;
    if (map.getLayer("lyr-grilla")) map.setPaintProperty("lyr-grilla", "line-color", GrillaCfg.color);
    const leyLine = document.querySelector("#ley-grilla-item .ley-line");
    if (leyLine) leyLine.style.background = GrillaCfg.color;
  });
  document.getElementById("qg-grosor").addEventListener("input", (e) => {
    GrillaCfg.grosor = Number(e.target.value) || 1;
    document.getElementById("qg-grosor-val").textContent = GrillaCfg.grosor + " px";
    document.getElementById("g-grosor").value = GrillaCfg.grosor;
    if (map.getLayer("lyr-grilla")) map.setPaintProperty("lyr-grilla", "line-width", GrillaCfg.grosor);
  });
  document.getElementById("qg-alpha").addEventListener("input", (e) => {
    const pct = Number(e.target.value) || 0;
    const op = 1 - pct / 100;
    document.getElementById("qg-alpha-val").textContent = pct + "%";
    if (map.getLayer("lyr-grilla")) map.setPaintProperty("lyr-grilla", "line-opacity", op);
  });
  // Escala rápida 1:N -> recalcula intervalo y redibuja (desactiva auto).
  const qgEscala = document.getElementById("qg-escala");
  if (qgEscala) qgEscala.addEventListener("change", (e) => {
    const inter = intervaloDeEscala(e.target.value);
    GrillaCfg.auto = false; GrillaCfg.intervalo = inter;
    const gauto = document.getElementById("g-auto");
    if (gauto) { gauto.checked = false; }
    const gInt = document.getElementById("g-intervalo");
    if (gInt) { gInt.value = inter; gInt.disabled = false; }
    const gEsc = document.getElementById("g-escala");
    if (gEsc) gEsc.value = e.target.value;
    if (capaGrillaVisible()) dibujarGrilla();
  });
  // Tamaño de fuente rápido (afecta grilla + etiquetas generales).
  const qgFuente = document.getElementById("qg-fuente");
  if (qgFuente) qgFuente.addEventListener("input", (e) => {
    const f = Number(e.target.value) || 9;
    LabelCfg.size = f;
    document.getElementById("qg-fuente-val").textContent = f + " pt";
    const gF = document.getElementById("g-fuente");
    if (gF) gF.value = f;
    aplicarTamanoFuenteEtiquetas();
  });

  // 4) Acercar a capa.
  document.getElementById("tool-zoom-capa").addEventListener("click", () => {
    if (!Almacen.items.length) return toast("No hay polígonos cargados para acercar.", "warn");
    zoomA(Almacen.items);
  });

  // 5) Congelar (toggle de bloqueo de desplazamiento).
  document.getElementById("tool-congelar").addEventListener("click", function () {
    toggleCongelar(this);
  });

  /*
     MODO AVANZADO
     Por defecto la interfaz arranca en modo BÁSICO: solo se muestran
     las herramientas más usadas. Al activar el Modo Avanzado se
     revelan las secciones avanzadas del panel (Buscar lugar, Opciones
     de carga, Unidades de medida, Capas del Perú, Mapa base y
     Herramientas adicionales) y el menú "Más herramientas" de la
     barra superior.
     */
  let _modoAvanzado = false;
  const btnModo = document.getElementById("tb-modo-avanzado");
  const menuPro = document.getElementById("tb-menu-pro");
  const wrapAvanzado = document.getElementById("secciones-avanzadas");
  const wrapAvanzado2 = document.getElementById("secciones-avanzadas-2");
  const seccionesAvz = document.querySelectorAll(".adv-section");

  function aplicarModoAvanzado(activo) {
    _modoAvanzado = activo;
    if (wrapAvanzado) wrapAvanzado.hidden = !activo;
    if (wrapAvanzado2) wrapAvanzado2.hidden = !activo;
    seccionesAvz.forEach((s) => { s.hidden = !activo; });
    if (menuPro) menuPro.hidden = !activo;
    btnModo.setAttribute("aria-pressed", activo ? "true" : "false");
    btnModo.classList.toggle("activo", activo);
    const txt = btnModo.querySelector(".mode-txt");
    if (txt) txt.innerHTML = activo ? "Modo&nbsp;Avanzado: ON" : "Modo&nbsp;Avanzado: OFF";
    if (!activo) { const dd = document.getElementById("tb-dropdown"); if (dd) dd.hidden = true; }
  }

  btnModo.addEventListener("click", () => {
    aplicarModoAvanzado(!_modoAvanzado);
    toast(
      _modoAvanzado
        ? "Modo Avanzado activado: opciones adicionales disponibles."
        : "Modo Básico: interfaz simplificada.",
      "ok", 2600
    );
  });

  // Arranque en modo básico (avanzado oculto).
  aplicarModoAvanzado(false);

  /*
     Helpers de modales
     */
  function abrirModal(id) { document.getElementById(id).hidden = false; }
  function cerrarModal(id) { document.getElementById(id).hidden = true; }
  document.getElementById("atrib-cerrar").addEventListener("click", () => cerrarModal("atrib-modal"));
  document.getElementById("grilla-cerrar").addEventListener("click", () => cerrarModal("grilla-modal"));
  document.getElementById("informe-cerrar").addEventListener("click", () => cerrarModal("informe-modal"));
  document.querySelectorAll(".modal").forEach((m) => {
    m.addEventListener("click", (e) => { if (e.target === m) m.hidden = true; });
  });

  /*
     HUD: lat/lon + UTM en vivo + zoom + escala
     view.on("pointer-move") -> map.on("mousemove")
     view.watch("zoom"/"scale") -> map.on("zoom"/"move")
     */
  map.on("mousemove", (e) => {
    const lon = e.lngLat.lng, lat = e.lngLat.lat;
    document.getElementById("h-lat").textContent = lat.toFixed(5);
    document.getElementById("h-lon").textContent = lon.toFixed(5);
    const u = utmDe(lon, lat);
    document.getElementById("h-este").textContent = Math.round(u.este).toLocaleString("es-PE");
    document.getElementById("h-norte").textContent = Math.round(u.norte).toLocaleString("es-PE");
  });

  /* Escala 1:N a partir de la resolución de MapLibre.
     metros/pixel en el centro -> escala = metrosPorPixel * (96/0.0254). */
  function escalaActual() {
    // Densidad estándar ~96 dpi => 3779.5275591 px/m.
    const metrosPorPixel = metrosPorPixelCentro();
    return metrosPorPixel * (96 / 0.0254);
  }
  function metrosPorPixelCentro() {
    // Aproximación Web Mercator: 156543.03392 * cos(lat) / 2^zoom.
    const lat = map.getCenter().lat * Math.PI / 180;
    return 156543.03392804097 * Math.cos(lat) / Math.pow(2, map.getZoom());
  }

  function actualizarHudZoomEscala() {
    const z = map.getZoom();
    document.getElementById("h-zoom").textContent = z != null ? z.toFixed(1) : "—";
    const s = escalaActual();
    document.getElementById("h-scale").textContent = Math.round(s).toLocaleString("es-PE");
    actualizarEscala(s);
  }
  map.on("zoom", actualizarHudZoomEscala);
  map.on("move", actualizarHudZoomEscala);

  /* ---------- Rosa de los vientos sincronizada con la rotación ----------
     view.watch("rotation") -> map.on("rotate"). MapLibre expone
     map.getBearing() (grados, sentido horario). */
  const rosaRot = document.getElementById("rosa-rot");
  function actualizarRosa() {
    const b = map.getBearing() || 0;
    // La aguja apunta siempre al Norte real: gira en sentido contrario
    // al rumbo (bearing) de la cámara, como una brújula.
    rosaRot.setAttribute("transform", `rotate(${-b} 50 50)`);
  }
  map.on("rotate", actualizarRosa);
  document.getElementById("rosa").addEventListener("click", () => {
    map.easeTo({ bearing: 0, duration: 500 });
    toast("Mapa reorientado al Norte.", "ok", 2000);
  });

  /*
     Barra de escala personalizada
     */
  const escalaBox = document.createElement("div");
  escalaBox.id = "escala-box";
  document.body.appendChild(escalaBox);

  function actualizarEscala(scale) {
    if (!scale) return;
    const res = metrosPorPixelCentro();
    const anchoPx = 130;
    const metrosTotales = res * anchoPx;
    const segMetros = metrosBonitos(metrosTotales / 4);
    const total = segMetros * 4;
    const etiqueta = (v) => v >= 1000 ? (v / 1000) + " km" : v + " m";
    let segs = "";
    for (let i = 0; i < 4; i++) segs += `<div class="eb-seg ${i % 2 ? "off" : "on"}"></div>`;
    escalaBox.innerHTML =
      `<div class="eb-num"><span>Escala</span><b>1:${Math.round(scale).toLocaleString("es-PE")}</b></div>`
      + `<div class="eb-bar">${segs}</div>`
      + `<div class="eb-labels"><span>0</span><span>${etiqueta(segMetros * 2)}</span><span>${etiqueta(total)}</span></div>`;
  }

  /*
     Visibilidad por escala de las capas admin.
     ArcGIS usaba minScale/maxScale. MapLibre usa minzoom/maxzoom por
     capa, pero la equivalencia escala->zoom es directa:
       Departamentos: visibles hasta ~1:500.000  -> zoom <= 8 aprox.
       Provincias:    ~1:500.000 a 1:100.000      -> zoom 8 a 11
       Distritos:     > 1:100.000                 -> zoom >= 11
     Se aplican como minzoom/maxzoom al añadir las capas (abajo).
     */
  const ESCALA_ADMIN = {
    dep:  { minzoom: 0,  maxzoom: 8.5 },
    prov: { minzoom: 8.5, maxzoom: 11 },
    dist: { minzoom: 11, maxzoom: 24 },
  };

  // Cache del GeoJSON admin descargado (evita re-pedirlo a GitHub tras setStyle).
  const _adminCache = {};

  /*
     Carga de un GeoJSON admin y registro de sus capas (fill+line+label)
     */
  async function cargarAdmin(key, url, campoEtiqueta, colorLinea, anchoLinea, rellenoRGBA, tamLbl) {
    const a = ADMIN[key];
    const esc = ESCALA_ADMIN[key];
    let data;
    try {
      const r = await fetch(url);
      data = await r.json();
    } catch (e) {
      // Sin conexión a GitHub: la capa simplemente no aparece (no rompe).
      data = FEMPTY;
    }
    if (map.getSource(a.src)) return;     // ya estaba (tras setStyle)
    _adminCache[key] = data;              // cache para futuros setStyle
    map.addSource(a.src, { type: "geojson", data });

    map.addLayer({
      id: a.fill, type: "fill", source: a.src,
      minzoom: esc.minzoom, maxzoom: esc.maxzoom,
      paint: { "fill-color": rellenoRGBA, "fill-opacity": 1 },
    });
    map.addLayer({
      id: a.line, type: "line", source: a.src,
      minzoom: esc.minzoom, maxzoom: esc.maxzoom,
      paint: { "line-color": colorLinea, "line-width": anchoLinea },
    });
    map.addLayer({
      id: a.lbl, type: "symbol", source: a.src,
      minzoom: esc.minzoom, maxzoom: esc.maxzoom,
      layout: {
        "text-field": ["coalesce", ["get", campoEtiqueta], ""],
        "text-size": tamLbl, "text-font": FONT_BOLD,
        "symbol-placement": "point", "text-allow-overlap": false,
      },
      paint: { "text-color": "#ffffff", "text-halo-color": "#000000", "text-halo-width": 2 },
    });

    // Popups admin (clic).
    map.on("click", a.fill, (e) => {
      if (modoMedicion) return;
      const f = e.features && e.features[0];
      if (!f) return;
      const pr = f.properties || {};
      popup.setLngLat(e.lngLat).setHTML(popupAdminHTML(key, pr)).addTo(map);
    });
    map.on("mouseenter", a.fill, () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", a.fill, () => { map.getCanvas().style.cursor = ""; });
  }

  function popupAdminHTML(key, p) {
    if (key === "dep") {
      return "<div style='font-size:13px;line-height:2.1'>"
        + "<b>Departamento:</b> " + (p.NOMBDEP || "—") + "<br>"
        + "<b>Código ubigeo:</b> " + (p.FIRST_IDDP || "—") + "<br>"
        + "<b>Superficie (ha):</b> " + (p.HECTARES != null ? Number(p.HECTARES).toLocaleString("es-PE") : "—") + "<br>"
        + "<b>N.º de distritos:</b> " + (p.COUNT || "—") + "</div>";
    }
    if (key === "prov") {
      return "<div style='font-size:13px;line-height:2.1'>"
        + "<b>Provincia:</b> " + (p.NOMBPROV || "—") + "<br>"
        + "<b>Departamento:</b> " + (p.NOMBDEP || "—") + "<br>"
        + "<b>Código ubigeo:</b> " + (p.FIRST_IDPR || "—") + "<br>"
        + "<b>Superficie (ha):</b> " + (p.HECTARES != null ? Number(p.HECTARES).toLocaleString("es-PE") : "—") + "</div>";
    }
    const ha = p.HECTARES
      ? Number(p.HECTARES).toLocaleString("es-PE", { maximumFractionDigits: 0 }) + " ha" : "—";
    return '<div style="font-size:13px;line-height:2.1">'
      + "<b>Distrito:</b> " + (p.NOMBDIST || "—") + "<br>"
      + "<b>Provincia:</b> " + (p.NOMBPROV || "—") + "<br>"
      + "<b>Departamento:</b> " + (p.NOMBDEP || "—") + "<br>"
      + "<b>Código ubigeo:</b> " + (p.IDDIST || p.FIRST_IDDI || "—") + "<br>"
      + "<b>Superficie:</b> " + ha + "</div>";
  }

  /*
     Registrar todas las capas dinámicas del visor (relleno usuario,
     anotaciones, grilla, solapes). Se llama en "load" y tras setStyle.
     */
  function registrarCapasDinamicas() {
    // --- relleno de polígonos del usuario ---
    if (!map.getSource(SRC.relleno)) map.addSource(SRC.relleno, { type: "geojson", data: rellenoFC(), promoteId: "__id" });
    if (!map.getLayer("lyr-relleno-fill"))
      map.addLayer({ id: "lyr-relleno-fill", type: "fill", source: SRC.relleno,
        paint: { "fill-color": ["get", "__fill"], "fill-opacity": 1 } });
    if (!map.getLayer("lyr-relleno-line"))
      map.addLayer({ id: "lyr-relleno-line", type: "line", source: SRC.relleno,
        paint: { "line-color": ["get", "__line"],
          "line-width": ["case", ["==", ["get", "__activo"], 1], 3.5, 2] } });

    // --- solapes (superposiciones) ---
    if (!map.getSource(SRC.solapes)) map.addSource(SRC.solapes, { type: "geojson", data: FEMPTY });
    if (!map.getLayer("lyr-solapes-fill"))
      map.addLayer({ id: "lyr-solapes-fill", type: "fill", source: SRC.solapes,
        paint: { "fill-color": "rgba(239,68,68,0.45)" } });
    if (!map.getLayer("lyr-solapes-line"))
      map.addLayer({ id: "lyr-solapes-line", type: "line", source: SRC.solapes,
        paint: { "line-color": "rgb(239,68,68)", "line-width": 1.5 } });

    // --- grilla UTM ---
    if (!map.getSource(SRC.grilla)) map.addSource(SRC.grilla, { type: "geojson", data: FEMPTY });
    if (!map.getLayer("lyr-grilla"))
      map.addLayer({ id: "lyr-grilla", type: "line", source: SRC.grilla,
        layout: { visibility: _grillaVisible ? "visible" : "none" },
        paint: { "line-color": GrillaCfg.color, "line-width": GrillaCfg.grosor } });
    if (!map.getSource(SRC.grillaTxt)) map.addSource(SRC.grillaTxt, { type: "geojson", data: FEMPTY });
    if (!map.getLayer("lyr-grilla-txt"))
      map.addLayer({ id: "lyr-grilla-txt", type: "symbol", source: SRC.grillaTxt,
        layout: { visibility: _grillaVisible ? "visible" : "none",
          "text-field": ["get", "label"], "text-size": LabelCfg.size,
          "text-font": FONT_BOLD,
          // text-anchor NO admite expresión data-driven en MapLibre.
          // Usamos un ancla constante y desplazamos la etiqueta con un
          // text-offset data-driven (sí soportado) según el borde.
          "text-anchor": "center",
          "text-offset": ["coalesce", ["get", "offset"], ["literal", [0, 0]]],
          "text-allow-overlap": true },
        paint: { "text-color": "#ffffff", "text-halo-color": "#0a0f17", "text-halo-width": 2.5 } });

    // --- anotaciones: puntos (vértices) ---
    if (!map.getSource(SRC.anotPt)) map.addSource(SRC.anotPt, { type: "geojson", data: FEMPTY });
    if (!map.getLayer("lyr-anot-pt"))
      map.addLayer({ id: "lyr-anot-pt", type: "circle", source: SRC.anotPt,
        paint: { "circle-radius": 5, "circle-color": ["get", "color"],
          "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.4 } });

    // --- anotaciones: textos (área/lados/vértices) ---
    if (!map.getSource(SRC.anotTxt)) map.addSource(SRC.anotTxt, { type: "geojson", data: FEMPTY });
    if (!map.getLayer("lyr-anot-txt"))
      map.addLayer({ id: "lyr-anot-txt", type: "symbol", source: SRC.anotTxt,
        layout: { "text-field": ["get", "label"], "text-size": ["get", "size"],
          "text-font": FONT_BOLD,
          "text-allow-overlap": true, "text-anchor": "center" },
        paint: { "text-color": ["get", "color"], "text-halo-color": "#0a0f17", "text-halo-width": 3 } });
  }

  /*
     Reconstruir TODO tras un setStyle (cambio de mapa base)
     */
  let _adminCargado = false;
  async function reconstruirCapas() {
    // Las fuentes admin guardan su data; tras setStyle hay que recrearlas.
    // Releemos del cache si ya teníamos data; si no, recargamos.
    await cargarTodasAdmin();
    registrarCapasDinamicas();
    // Reaplicar datos dinámicos actuales.
    sincronizarRelleno();
    redibujarAnotaciones();
    if (_grillaVisible) dibujarGrilla();
    aplicarTamanoFuenteEtiquetas();
    // Respetar el estado de los checkboxes de capas.
    setAdminVisible("dep", document.getElementById("chk-dep").checked);
    setAdminVisible("prov", document.getElementById("chk-prov").checked);
    setAdminVisible("dist", document.getElementById("chk-dist").checked);
    setCapaUsuarioVisible(document.getElementById("chk-user").checked);
  }

  async function cargarTodasAdmin() {
    const defs = [
      ["dep",  URL_PERU.dep,  "NOMBDEP",  "#ffdc00", 2,   "rgba(0,0,0,0)", 11],
      ["prov", URL_PERU.prov, "NOMBPROV", "#00e5ff", 1,   "rgba(0,229,255,0.04)", 9],
      ["dist", URL_PERU.dist, "NOMBDIST", "#ff6b6b", 0.8, "rgba(255,107,107,0.06)", 10],
    ];
    for (const [key, url, campo, cl, w, fill, lbl] of defs) {
      const a = ADMIN[key];
      if (map.getSource(a.src)) continue;
      // Si ya teníamos cache, registramos directo; si no, descargamos.
      if (_adminCache[key]) {
        map.addSource(a.src, { type: "geojson", data: _adminCache[key] });
        registrarCapasAdminDesdeCache(key, campo, cl, w, fill, lbl);
      } else {
        await cargarAdmin(key, url, campo, cl, w, fill, lbl);
      }
    }
    _adminCargado = true;
  }

  function registrarCapasAdminDesdeCache(key, campo, cl, w, fill, lbl) {
    const a = ADMIN[key]; const esc = ESCALA_ADMIN[key];
    if (!map.getLayer(a.fill))
      map.addLayer({ id: a.fill, type: "fill", source: a.src, minzoom: esc.minzoom, maxzoom: esc.maxzoom,
        paint: { "fill-color": fill, "fill-opacity": 1 } });
    if (!map.getLayer(a.line))
      map.addLayer({ id: a.line, type: "line", source: a.src, minzoom: esc.minzoom, maxzoom: esc.maxzoom,
        paint: { "line-color": cl, "line-width": w } });
    if (!map.getLayer(a.lbl))
      map.addLayer({ id: a.lbl, type: "symbol", source: a.src, minzoom: esc.minzoom, maxzoom: esc.maxzoom,
        layout: { "text-field": ["coalesce", ["get", campo], ""], "text-size": lbl,
          "text-font": FONT_BOLD, "text-allow-overlap": false },
        paint: { "text-color": "#ffffff", "text-halo-color": "#000000", "text-halo-width": 2 } });
  }

  /*
     ARRANQUE: cuando el estilo base esté listo
     */
  map.on("load", async () => {
    try {
      await cargarTodasAdmin();
      registrarCapasDinamicas();
      // Estado inicial visibilidad usuario.
      setCapaUsuarioVisible(true);
      actualizarHudZoomEscala();
      actualizarRosa();

      document.getElementById("boot").style.display = "none";
      comprobarServidor();
      refrescarTabla();
      toast("Visor Mapa Base listo. Usa “Agregar capa” para cargar tus polígonos.", "ok", 4000);
    } catch (err) {
      document.getElementById("boot-msg").textContent = "Error al inicializar el mapa.";
      console.error(err);
    }
  });

  let _glyphsFallbackHecho = false;
  map.on("error", (e) => {
    const msg = e && e.error ? (e.error.message || String(e.error)) : "";
    // Si fallan los glyphs del CDN (offline / bloqueo), cambiamos a los
    // glyphs locales servidos por Flask (/fonts) y reconstruimos el estilo
    // una sola vez. Así las etiquetas siguen apareciendo en modo escritorio.
    if (!_glyphsFallbackHecho && /font|glyph/i.test(msg) && GLYPHS_URL !== GLYPHS_LOCAL) {
      _glyphsFallbackHecho = true;
      GLYPHS_URL = GLYPHS_LOCAL;
      try { if (map.setGlyphs) map.setGlyphs(GLYPHS_LOCAL); }
      catch (err) { /* algunas versiones requieren setStyle; lo hacemos abajo */ }
      try { cambiarBasemap(basemapActual); } catch (err) {}
      console.warn("Glyphs del CDN no disponibles; usando /fonts local.");
      return;
    }
    if (e && e.error) console.warn("MapLibre:", msg);
  });
}

window.addEventListener("load", iniciar);
