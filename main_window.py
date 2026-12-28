# -*- coding: utf-8 -*-
import os
from PySide6.QtCore import Qt, QSize, QSettings, QTimer
from dialogs.styled_messagebox import StyledMessageBox
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                                QFrame, QLabel, QPushButton, QTabWidget,
                                QStatusBar, QMessageBox)
from config.colors import C, DARK, LIGHT, _PREFS, _MISSING
from core.styles import build_stylesheet, _set_pointer, _add_tooltip
from core.icon import create_app_icon
from core.scaling import sc, scf, screen_info
from panels.poligonos_panel import PanelPoligonos
from panels.circulo_panel import PanelCirculo
from panels.lotizacion_panel import PanelLotizacion
from panels.revision_panel import PanelRevision
from dialogs.config_dialog import DlgConfig
from dialogs.ayuda_dialog import DlgAyuda
from dialogs.acerca_de_dialog import DlgAcercaDe
from dialogs.ocr_ia_dialog import DlgOcrIA

# Clave de configuración de la tolerancia de validación.
_CFG_TOLERANCIA = "validacion/tolerancia"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Suite GIS v1.0.2")

        # Tamaños responsivos
        # Tamaño mínimo absoluto bajo (para que entre en cualquier laptop)
        self.setMinimumSize(sc(760), sc(620))

        # Tamaño inicial: 90% de la pantalla disponible, con un techo razonable
        screen_w, screen_h, _, _, _ = screen_info()
        init_w = min(sc(980), int(screen_w * 0.72))
        init_h = min(sc(950), int(screen_h * 0.92))
        self.resize(max(sc(760), init_w), max(sc(620), init_h))

        # Detectar automáticamente el tema activo en colors.py
        from config.colors import DARK as _DARK_REF
        self._dark = (C.get("bg") == _DARK_REF.get("bg"))
        self._settings = QSettings("SuiteGIS", "PoligonosGIS")
        self.setWindowIcon(create_app_icon())
        self._build_ui()
        self._build_menu()
        self._apply_theme()

        if _MISSING:
            QTimer.singleShot(400, self._warn_missing)

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        vlay = QVBoxLayout(central)
        vlay.setSpacing(0)
        vlay.setContentsMargins(0, 0, 0, 0)

        # Header principal
        hdr = QFrame()
        hdr.setFixedHeight(sc(56))
        hdr.setObjectName("main_header")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(sc(16), 0, sc(16), 0)

        # Icono en el header
        icon_pix = create_app_icon().pixmap(QSize(sc(34), sc(34)))
        icon_w = QLabel()
        icon_w.setPixmap(icon_pix)
        hdr_lay.addWidget(icon_w)
        hdr_lay.addSpacing(sc(10))

        self.lbl_title = QLabel("Suite GIS")
        self.lbl_title.setStyleSheet(
            f"font-size:{scf(14)}pt; font-weight:800; color:{C['text']}; letter-spacing:0.5px;")
        lbl_sub = QLabel("  Polígonos & Círculo  v1.0.2")
        lbl_sub.setStyleSheet(f"font-size:{scf(9)}pt; color:#64748B;")
        lbl_tech = QLabel("Python 3.10+  ·  PySide6  ·  geopandas  ·  shapely")
        lbl_tech.setStyleSheet(f"font-size:{scf(8)}pt; color:#475569;")

        hdr_lay.addWidget(self.lbl_title)
        hdr_lay.addWidget(lbl_sub)
        hdr_lay.addStretch()
        hdr_lay.addWidget(lbl_tech)
        hdr_lay.addSpacing(sc(16))

        vlay.addWidget(hdr)

        # Tabs
        self.tabs = QTabWidget()
        self.panel_poli = PanelPoligonos()
        # Restaurar la tolerancia de validación persistida (si existe), para
        # que el valor configurado se conserve entre sesiones.
        try:
            _tol_guardada = self._settings.value(_CFG_TOLERANCIA, None)
            if _tol_guardada is not None:
                self.panel_poli.tol_spin.setValue(float(_tol_guardada))
        except (TypeError, ValueError):
            pass
        self.panel_poli.tol_spin.valueChanged.connect(self._update_tol_status)

        self.panel_circ = PanelCirculo()
        self.panel_lotiz = PanelLotizacion()
        self.panel_rev = PanelRevision()
        self.tabs.addTab(self.panel_poli, "🗺  Polígonos desde Excel")
        self.tabs.addTab(self.panel_lotiz, "🧩  Lotización")
        self.tabs.addTab(self.panel_rev, "🔎  ocr")
        self.tabs.addTab(self.panel_rev, "🔎  Revisión")
        self.tabs.addTab(self.panel_circ, "⭕  Círculo configurable")
        self.tabs.tabBar().setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        vlay.addWidget(self.tabs, stretch=1)

        # Status bar avanzada
        self.status = QStatusBar()
        self.setStatusBar(self.status)

        # Widgets permanentes en la status bar
        st_style_ok   = f"color:#22C55E; font-weight:700; font-size:{scf(8.5)}pt; padding:0 {sc(6)}px;"
        st_style_sep  = f"color:#334155; padding:0 {sc(2)}px;"
        st_style_info = f"color:#94A3B8; font-size:{scf(8)}pt; padding:0 {sc(4)}px;"
        st_style_last = f"color:#64748B; font-size:{scf(8)}pt; padding:0 {sc(4)}px;"

        self._st_estado = QLabel("● Listo")
        self._st_estado.setStyleSheet(st_style_ok)
        self._st_sep1 = QLabel("|")
        self._st_sep1.setStyleSheet(st_style_sep)
        self._st_tol = QLabel("Tolerancia: 0.020 m")
        self._st_tol.setStyleSheet(st_style_info)
        self._st_sep2 = QLabel("|")
        self._st_sep2.setStyleSheet(st_style_sep)
        self._st_mem  = QLabel("RAM: —")
        self._st_mem.setStyleSheet(st_style_info)
        self._st_sep3 = QLabel("|")
        self._st_sep3.setStyleSheet(st_style_sep)
        self._st_ultimo = QLabel("Última acción: —")
        self._st_ultimo.setStyleSheet(st_style_last)

        self.status.addWidget(self._st_estado)
        self.status.addWidget(self._st_sep1)
        self.status.addWidget(self._st_tol)
        self.status.addWidget(self._st_sep2)
        self.status.addWidget(self._st_mem)
        self.status.addWidget(self._st_sep3)
        self.status.addPermanentWidget(self._st_ultimo)

        self.status.showMessage("✔  Suite GIS v1.0.2  —  Listo  |  Seleccione un módulo para comenzar")

        for p in (self.panel_poli, self.panel_circ, self.panel_lotiz, self.panel_rev):
            p.status_msg.connect(self._on_status_msg)

        # Alimentar automáticamente la pestaña Revisión cuando se generen
        # polígonos en «Polígonos desde Excel» o en «Lotización».
        try:
            self.panel_poli.shapefile_generated.connect(self.panel_rev.set_polygons)
            self.panel_lotiz.shapefile_generated.connect(self.panel_rev.set_polygons)
        except Exception:
            pass

        # Timer para actualizar RAM
        self._mem_timer = QTimer(self)
        self._mem_timer.timeout.connect(self._update_mem)
        self._mem_timer.start(5000)
        self._update_mem()

    def _on_status_msg(self, msg: str):
        self.status.showMessage(msg)
        ok_style   = f"color:#22C55E; font-weight:700; font-size:{scf(8.5)}pt; padding:0 {sc(6)}px;"
        err_style  = f"color:#EF4444; font-weight:700; font-size:{scf(8.5)}pt; padding:0 {sc(6)}px;"
        warn_style = f"color:#F59E0B; font-weight:700; font-size:{scf(8.5)}pt; padding:0 {sc(6)}px;"
        if "✅" in msg or "completad" in msg.lower() or "exitosa" in msg.lower():
            self._st_estado.setText("● OK")
            self._st_estado.setStyleSheet(ok_style)
        elif "❌" in msg or "error" in msg.lower():
            self._st_estado.setText("● Error")
            self._st_estado.setStyleSheet(err_style)
        elif "⏳" in msg or "procesand" in msg.lower() or "generand" in msg.lower():
            self._st_estado.setText("⏳ Procesando")
            self._st_estado.setStyleSheet(warn_style)
        else:
            self._st_estado.setText("● Listo")
            self._st_estado.setStyleSheet(ok_style)
        clean = msg.replace("✅","").replace("❌","").replace("⏳","").replace("⚠","").strip()
        if clean:
            self._st_ultimo.setText(f"Última: {clean[:50]}")

    def _update_tol_status(self, value):
        """Actualiza el texto de la tolerancia en la barra de estado."""
        self._st_tol.setText(f"Tolerancia: {value:.3f} m")

    def _update_mem(self):
        try:
            import psutil
            proc = psutil.Process(os.getpid())
            mb = proc.memory_info().rss / 1024 / 1024
            self._st_mem.setText(f"RAM: {mb:.1f} MB")
        except Exception:
            self._st_mem.setText("RAM: —")

    def _build_menu(self):
        mb = self.menuBar()

        m_file = mb.addMenu("&Archivo")
        m_file.addAction("📂  Abrir Excel…", self._open_excel_dialog)
        m_file.addAction("🔄  Nueva sesión",  self._nueva_sesion)
        m_file.addSeparator()
        m_file.addAction("✖  Salir", self.close)

        m_proc = mb.addMenu("&Proceso")
        m_proc.addAction("🔍  Verificar Excel",
                         lambda: self._switch_and(0, self.panel_poli._verificar))
        m_proc.addAction("▶  Generar Shapefiles",
                         lambda: self._switch_and(0, self.panel_poli._generar))
        m_proc.addSeparator()
        m_proc.addAction("⭕  Generar Círculo",
                         lambda: self._switch_and(3, self.panel_circ._generar))

        m_view = mb.addMenu("&Vista")
        m_view.addAction("🌗  Cambiar Tema",  self._toggle_theme)
        m_view.addSeparator()
        self._act_gis_panel = m_view.addAction(
            "🧰  Mostrar/ocultar Panel de Herramientas GIS",
            self._toggle_gis_panel)
        self._act_gis_panel.setCheckable(True)
        self._act_gis_panel.setChecked(True)
        m_view.addAction("🗺  Abrir Vista Previa GIS",
                         lambda: self._toggle_preview_action())
        m_view.addSeparator()
        m_view.addAction("🧹  Limpiar log Polígonos", self.panel_poli.log.clear_log)
        m_view.addAction("🧹  Limpiar log Círculo",   self.panel_circ.log.clear_log)

        m_tools = mb.addMenu("&Herramientas")
        m_tools.addAction("🧰  Panel de Herramientas GIS", self._show_gis_panel)
        m_tools.addSeparator()
        m_tools.addAction("🌐  Abrir Geoportal Web",
                          self._open_geoportal)
        m_tools.addSeparator()
        m_tools.addAction("⚙  Configuración avanzada", self._configuracion)
        m_tools.addSeparator()
        m_tools.addAction("💡  Activar/desactivar tooltips", self._toggle_tooltips)
        m_tools.addAction("🗺  Activar/desactivar previsualización", self._toggle_preview_setting)
        m_tools.addSeparator()
        m_tools.addAction("📦  Estado de librerías", self._estado_libs)

        m_help = mb.addMenu("A&yuda")
        m_help.addAction("📖  Guía de uso completa", lambda: DlgAyuda(self).exec())
        m_help.addSeparator()
        m_help.addAction("ℹ  Acerca de Suite GIS…", self._acerca_de)

        # Menú OCR / IA (al lado de Ayuda)
        m_ocr = mb.addMenu("&OCR/IA")
        m_ocr.addAction("🤖  Extraer coordenadas con IA…", self._abrir_ocr_ia)
        m_ocr.addSeparator()
        m_ocr.addAction("🌐  Abrir Qwen Chat en el navegador",
                        self._abrir_qwen_directo)

    # Acciones
    def _switch_and(self, tab_idx: int, fn):
        self.tabs.setCurrentIndex(tab_idx)
        fn()

    def _open_excel_dialog(self):
        self.tabs.setCurrentIndex(0)
        self.panel_poli._browse_excel()

    def _nueva_sesion(self):
        self.panel_poli._limpiar()
        self.panel_circ._limpiar()
        self.status.showMessage("🔄 Nueva sesión iniciada — todos los campos reiniciados")

    def _toggle_theme(self):
        self._dark = not self._dark
        C.update(DARK if self._dark else LIGHT)
        self._apply_theme()
        self.panel_poli.update_theme()
        self.panel_circ.update_theme()
        try:
            self.panel_lotiz.update_theme()
            self.panel_rev.update_theme()
        except Exception:
            pass

    def _apply_theme(self):
        self.setStyleSheet(build_stylesheet(C))
        # Actualizar color del título según tema activo
        self.lbl_title.setStyleSheet(
            f"font-size:{scf(14)}pt; font-weight:800; color:{C['text']}; letter-spacing:0.5px;")

    def _configuracion(self):
        p = self.panel_poli
        try:
            tol = p.tol_spin.value()
        except (ValueError, AttributeError):
            # Respaldo: usar el valor persistido en lugar de un 0.02 fijo.
            try:
                tol = float(self._settings.value(_CFG_TOLERANCIA, 0.02))
            except (TypeError, ValueError):
                tol = 0.02
        try:
            dec = int(p.dec_le.text())
        except ValueError:
            dec = 2

        # Panel de lotización (contiene "Dec. área"). Default 6 si no existe.
        p_lot = getattr(self, "panel_lotiz", None)
        try:
            area_dec = int(p_lot.area_dec_le.text()) if p_lot else 6
        except (ValueError, AttributeError):
            area_dec = 6

        # Decimales en hoja Excel (presentación/comparación). Persistido.
        try:
            dec_excel = int(self._settings.value("validacion/decimales_excel", 2))
        except (TypeError, ValueError):
            dec_excel = 2
        if dec_excel < 0 or dec_excel > 8:
            dec_excel = 2

        dlg = DlgConfig(self, tol, dec, area_dec, dec_excel)

        # ACTUALIZACIÓN EN TIEMPO REAL
        # Cada cambio en el diálogo aplica los valores de inmediato (sin
        # limpiar datos ni recargar el Excel). Si ya hay un Excel verificado,
        # se relanza la validación automáticamente para refrescar resultados.
        dlg.settingsChanged.connect(self._apply_live_config)

        if dlg.exec():
            tol_f, dec_f, area_dec_f, dec_excel_f = dlg.current_values()
            # Persistir definitivamente al guardar.
            self._persist_config(tol_f, dec_f, area_dec_f, dec_excel_f)
            self._apply_live_config(tol_f, dec_f, area_dec_f, dec_excel_f)
            self.status.showMessage(
                f"✔ Configuración guardada: tolerancia={tol_f:.3f} m  "
                f"decimales SHP={dec_f}  dec. área={area_dec_f}  "
                f"dec. Excel={dec_excel_f}")
        else:
            # Cancelado: el diálogo ya revirtió a los valores iniciales vía
            # settingsChanged; restauramos explícitamente por seguridad.
            self._apply_live_config(tol, dec, area_dec, dec_excel,
                                    revalidate=False)

    def _persist_config(self, tol, dec, area_dec, dec_excel):
        """Guarda la configuración en QSettings de forma robusta."""
        try:
            self._settings.setValue(_CFG_TOLERANCIA, float(tol))
            self._settings.setValue("validacion/decimales_excel", int(dec_excel))
            self._settings.sync()
        except Exception:
            pass

    def _apply_live_config(self, tol, dec, area_dec, dec_excel,
                           revalidate=True):
        """Aplica la configuración a las vistas de inmediato y, si procede,
        relanza la validación del Excel ya cargado (tiempo real).

        Es defensivo: cualquier fallo en una vista no afecta a las demás ni
        cierra la aplicación.
        """
        p = self.panel_poli
        # Tolerancia de perímetro / comparación.
        try:
            p.tol_spin.blockSignals(True)
            p.tol_spin.setValue(float(tol))
            p.tol_spin.blockSignals(False)
        except Exception:
            pass
        # Decimales del shapefile.
        try:
            p.dec_le.setText(str(int(dec)))
        except Exception:
            pass
        # Decimales en hoja Excel (atributo en vivo del panel).
        try:
            p.set_excel_decimals(int(dec_excel))
        except Exception:
            try:
                p._dec_excel = int(dec_excel)
            except Exception:
                pass
        # Dec. área (panel de lotización).
        p_lot = getattr(self, "panel_lotiz", None)
        if p_lot is not None:
            try:
                p_lot.area_dec_le.setText(str(int(area_dec)))
            except Exception:
                pass
        # Barra de estado.
        try:
            self._st_tol.setText(f"Tolerancia: {float(tol):.3f} m")
        except Exception:
            pass
        # Re-validación automática en caliente (si hay Excel verificado).
        if revalidate:
            try:
                p.revalidate_if_loaded()
            except Exception:
                pass

    def _estado_libs(self):
        def ver(mod):
            try:
                m = __import__(mod)
                return getattr(m, "__version__", "✅ instalado")
            except ImportError:
                return "❌ NO INSTALADO"

        libs = [
            ("PySide6",     ver("PySide6")),
            ("geopandas",   ver("geopandas")),
            ("shapely",     ver("shapely")),
            ("fiona",       ver("fiona")),
            ("pyproj",      ver("pyproj")),
            ("openpyxl",    ver("openpyxl")),
            ("matplotlib",  ver("matplotlib")),
        ]
        txt = "\n".join(f"  {n:<16} {v}" for n, v in libs)
        StyledMessageBox.information(self, "📦  Estado de librerías",
            f"Estado de las librerías instaladas:\n\n{txt}\n\n"
            "Para instalar todas:\n"
            "pip install PySide6 openpyxl geopandas shapely fiona pyproj")

    def _acerca_de(self):
        DlgAcercaDe(self).exec()

    def _abrir_ocr_ia(self):
        """Abre la ventana OCR / IA con el prompt y el acceso a la IA."""
        DlgOcrIA(self).exec()
        self.status.showMessage("🤖 Ventana OCR / IA cerrada")

    def _abrir_qwen_directo(self):
        """Atajo: abre directamente Qwen Chat en el navegador predeterminado."""
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        from dialogs.ocr_ia_dialog import QWEN_URL
        if QDesktopServices.openUrl(QUrl(QWEN_URL)):
            self.status.showMessage(f"🌐 Abriendo {QWEN_URL} en el navegador…")
        else:
            StyledMessageBox.warning(self, "OCR / IA",
                "No fue posible abrir el navegador predeterminado.\n"
                f"Visite manualmente: {QWEN_URL}")

    def _toggle_tooltips(self):
        _PREFS["tooltips_enabled"] = not _PREFS["tooltips_enabled"]
        state = "activados" if _PREFS["tooltips_enabled"] else "desactivados"
        self.status.showMessage(f"💡 Tooltips {state}  (reinicie para aplicar a todos los controles)")

    def _toggle_preview_setting(self):
        _PREFS["preview_enabled"] = not _PREFS["preview_enabled"]
        state = "activada" if _PREFS["preview_enabled"] else "desactivada"
        self.status.showMessage(f"🗺 Previsualización {state}")

    def _toggle_preview_action(self):
        self.tabs.setCurrentIndex(0)
        if hasattr(self.panel_poli, "btn_preview") and self.panel_poli.btn_preview.isVisible():
            self.panel_poli._abrir_ventana_preview()

    def _toggle_gis_panel(self):
        """Muestra u oculta el panel lateral de Herramientas GIS."""
        self.tabs.setCurrentIndex(0)
        if hasattr(self.panel_poli, "toggle_gis_panel"):
            visible = self.panel_poli.toggle_gis_panel()
            if hasattr(self, "_act_gis_panel"):
                self._act_gis_panel.setChecked(bool(visible))
            estado = "visible" if visible else "oculto"
            self.status.showMessage(f"🧰 Panel de Herramientas GIS {estado}")

    def _show_gis_panel(self):
        """Asegura que el panel GIS esté visible y trae la pestaña al frente."""
        self.tabs.setCurrentIndex(0)
        if hasattr(self.panel_poli, "toggle_gis_panel"):
            self.panel_poli.toggle_gis_panel(True)
            if hasattr(self, "_act_gis_panel"):
                self._act_gis_panel.setChecked(True)
            self.status.showMessage(
                "🧰 Panel de Herramientas GIS — genere shapefiles para habilitarlo")



    def _warn_missing(self):
        StyledMessageBox.critical(self, "❌  Librerías faltantes",
            "Las siguientes librerías no están instaladas:\n\n"
            + "\n".join(f"  • {m}" for m in _MISSING)
            + "\n\nInstale con:\n"
            "pip install PySide6 openpyxl geopandas shapely fiona pyproj matplotlib")
        

    def _open_geoportal(self):
        """Abre el «Visor Mapa Base» (Geoportal) en el navegador del sistema.

        El servidor Flask se arranca en un hilo daemon dentro del mismo
        proceso (módulo geoportal.inproc), evitando depender de un Python
        externo. La visualización se delega siempre al navegador
        predeterminado del sistema operativo.
        """
        try:
            # 1) Arrancar (idempotente) el servidor Flask en este proceso.
            from geoportal import inproc
            url = inproc.iniciar_servidor()
            if not inproc.esperar_servidor(timeout=12.0):
                raise RuntimeError(
                    "El servidor local del Geoportal no respondió a tiempo."
                )

            # 2) Abrir siempre en el navegador del sistema.
            import webbrowser
            webbrowser.open(url)
            self.status.showMessage(
                "🌐 Visor Mapa Base abierto en el navegador del sistema.")
        except Exception as e:
            StyledMessageBox.warning(
                self, "Geoportal",
                f"No se pudo abrir el Visor Mapa Base:\n{e}")