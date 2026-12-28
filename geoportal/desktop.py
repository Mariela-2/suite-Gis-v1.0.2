"""
desktop.py — GeoTaller Pro (PySide6) — versión robusta para PySide6 6.11
"""
from __future__ import annotations

import os
import socket
import sys
import time
from threading import Thread

# Flags de Chromium ANTES de importar Qt. Para PySide6 6.11 (Chromium nuevo)
# lo más estable en Windows es ANGLE/D3D11 con respaldo a software.
_flags = [
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
    "--use-gl=angle",
    "--use-angle=d3d11",
]
if os.environ.get("GEOTALLER_FORZAR_SOFTWARE") == "1":
    # Modo 100% software (WARP): funciona aunque la GPU no sirva.
    _flags = [
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
        "--disable-gpu",
        "--use-gl=angle",
        "--use-angle=d3d11-warp",
    ]
_prev = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (_prev + " " + " ".join(_flags)).strip()
os.environ.setdefault("GEOTALLER_DESKTOP", "1")

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox, QStatusBar
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

try:
    from .app import app as flask_app       # modo paquete (geoportal.desktop)
except ImportError:                          # pragma: no cover - script suelto
    from app import app as flask_app

HOST = "127.0.0.1"


def _puerto_libre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _esperar_servidor(host: str, port: int, timeout: float = 12.0) -> bool:
    fin = time.time() + timeout
    while time.time() < fin:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex((host, port)) == 0:
                return True
        time.sleep(0.15)
    return False


def _arrancar_flask(port: int):
    flask_app.run(host=HOST, port=port, debug=False,
                  use_reloader=False, threaded=True)


class VentanaEscritorio(QMainWindow):
    def __init__(self, url: str):
        super().__init__()
        self.setWindowTitle("Visor Mapa Base — Escritorio")
        self.resize(1360, 880)

        self.view = QWebEngineView()
        self._configurar_motor_web()
        self.view.load(QUrl(url))
        self.setCentralWidget(self.view)

        # Aviso si el render se cae. Firma SIN anotaciones de tipo para
        # evitar el TypeError de conversión en PySide6 6.11.


        self._crear_toolbar()
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage(f"Servidor local: {url}")

    def _configurar_motor_web(self):
        s = self.view.settings()
        attr = QWebEngineSettings.WebAttribute
        for a in (
            attr.LocalContentCanAccessRemoteUrls,
            attr.LocalContentCanAccessFileUrls,
            attr.JavascriptEnabled,
            attr.JavascriptCanAccessClipboard,
            attr.WebGLEnabled,
            attr.Accelerated2dCanvasEnabled,
            attr.ScreenCaptureEnabled,
        ):
            s.setAttribute(a, True)

    def _render_caido(self, *args):
        # *args evita el error de conversión de tipos de PySide6 6.11.
        QMessageBox.warning(
            self, "Render del mapa",
            "El motor del mapa (WebGL) se cerró.\n\n"
            "Ejecuta forzando el modo software:\n"
            "  set GEOTALLER_FORZAR_SOFTWARE=1 && python desktop.py\n"
            "y pulsa «Recargar».",
        )

    def _crear_toolbar(self):
        tb = self.addToolBar("Navegación")
        tb.setMovable(False)
        for texto, fn in [
            ("↻  Recargar", self.view.reload),
            ("🏠  Inicio", lambda: self.view.load(self.view.url())),
        ]:
            a = QAction(texto, self)
            a.triggered.connect(fn)
            tb.addAction(a)


def main():
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)

    port = _puerto_libre()
    Thread(target=_arrancar_flask, args=(port,), daemon=True).start()

    app = QApplication(sys.argv)

    if not _esperar_servidor(HOST, port):
        QMessageBox.critical(None, "Error",
                             "No se pudo iniciar el servidor local.")
        sys.exit(1)

    # Direccion de bucle local explicita: el visor solo es accesible
    # desde este mismo equipo.
    ventana = VentanaEscritorio(f"http://127.0.0.1:{port}")
    ventana.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
