# -*- coding: utf-8 -*-
"""Tests del arranque in-process (inproc) y de la app de escritorio del
Geoportal. QtWebEngine no está disponible en el entorno de CI, por lo que
desktop.py se prueba con módulos QtWebEngine sustituidos (stubs)."""
from __future__ import annotations

import socket
import sys
import types
import urllib.request

import pytest

from geoportal import inproc


# inproc
def test_puerto_libre_es_valido():
    p = inproc._puerto_libre()
    assert 1024 <= p <= 65535


def test_cargar_flask_app():
    app = inproc._cargar_flask_app()
    assert app.name.endswith("app")


def test_iniciar_servidor_idempotente_y_responde():
    url1 = inproc.iniciar_servidor()
    url2 = inproc.iniciar_servidor()   # segunda llamada: misma URL
    assert url1 == url2
    assert url1.startswith("http://127.0.0.1:")
    assert inproc.esperar_servidor(timeout=15) is True
    assert inproc.url_actual() == url1
    with urllib.request.urlopen(f"{url1}/api/salud", timeout=10) as r:
        assert r.status == 200


def test_esperar_servidor_sin_puerto(monkeypatch):
    monkeypatch.setattr(inproc, "_port", None)
    monkeypatch.setattr(inproc, "_url", None)
    assert inproc.esperar_servidor(timeout=0.2) is False
    assert inproc.url_actual() is None


def test_servir_con_fallback_flask(monkeypatch):
    """Sin waitress, _servir usa app.run con reloader desactivado."""
    llamadas = {}

    class AppFalsa:
        def run(self, **kw):
            llamadas.update(kw)

    import builtins
    real_import = builtins.__import__

    def sin_waitress(name, *a, **k):
        if name == "waitress":
            raise ImportError("sin waitress")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", sin_waitress)
    inproc._servir(AppFalsa(), 5099)
    assert llamadas["port"] == 5099
    assert llamadas["use_reloader"] is False
    assert llamadas["debug"] is False


# desktop
@pytest.fixture()
def desktop_mod(qapp, monkeypatch):
    """Importa geoportal.desktop con QtWebEngine sustituido por stubs."""
    from PySide6.QtWidgets import QWidget

    class _VistaFalsa(QWidget):
        def __init__(self, *a, **k):
            super().__init__()
            self._urls = []

        def setUrl(self, url):
            self._urls.append(url)

        def load(self, url):
            self._urls.append(url)

        def url(self):
            return self._urls[-1] if self._urls else None

        def settings(self):
            class _S:
                def setAttribute(self, *a):
                    pass
            return _S()

        def reload(self):
            self._urls.append("reload")

        class _Sig:
            def connect(self, *a):
                pass
        renderProcessTerminated = _Sig()
        loadFinished = _Sig()

    core = types.ModuleType("PySide6.QtWebEngineCore")

    class _Settings:
        class WebAttribute:
            LocalContentCanAccessRemoteUrls = 1
            LocalContentCanAccessFileUrls = 2
            JavascriptEnabled = 3
            JavascriptCanAccessClipboard = 4
            LocalStorageEnabled = 5
            WebGLEnabled = 6
            Accelerated2dCanvasEnabled = 7
            ShowScrollBars = 8
            PluginsEnabled = 9
            ScrollAnimatorEnabled = 10
            ScreenCaptureEnabled = 11
    core.QWebEngineSettings = _Settings

    widgets = types.ModuleType("PySide6.QtWebEngineWidgets")
    widgets.QWebEngineView = _VistaFalsa

    monkeypatch.setitem(sys.modules, "PySide6.QtWebEngineCore", core)
    monkeypatch.setitem(sys.modules, "PySide6.QtWebEngineWidgets", widgets)
    sys.modules.pop("geoportal.desktop", None)
    import geoportal.desktop as d
    yield d
    sys.modules.pop("geoportal.desktop", None)


def test_desktop_puerto_libre(desktop_mod):
    assert 1024 <= desktop_mod._puerto_libre() <= 65535


def test_desktop_esperar_servidor_falso(desktop_mod):
    # Puerto reservado pero sin servidor: debe agotar el timeout.
    assert desktop_mod._esperar_servidor("127.0.0.1", 1, timeout=0.3) is False


def test_desktop_esperar_servidor_ok(desktop_mod):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        assert desktop_mod._esperar_servidor("127.0.0.1", port,
                                             timeout=3) is True
    finally:
        srv.close()


def test_ventana_escritorio_construccion(desktop_mod, qapp, monkeypatch):
    v = desktop_mod.VentanaEscritorio("http://127.0.0.1:5001")
    assert v.windowTitle()
    assert v.view is not None
    avisos = []
    monkeypatch.setattr(desktop_mod.QMessageBox, "warning",
                        lambda *a, **k: avisos.append(a))
    v._render_caido()
    assert len(avisos) == 1
    v.close()
