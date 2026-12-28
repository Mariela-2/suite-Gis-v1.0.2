# -*- coding: utf-8 -*-
"""
geoportal.inproc — Arranque *in-process* del Geoportal (Flask)
==============================================================

Objetivo: abrir el «Visor Mapa Base» SIN lanzar un proceso
externo de Python y SIN depender de que la máquina destino tenga Python
instalado. El servidor Flask se levanta en un **hilo daemon** dentro del
MISMO proceso de Suite GIS.

Ventajas frente al enfoque anterior (subprocess ``python app.py``):
  • Funciona idéntico en el .exe de PyInstaller (onefile y onedir), ya
    que Flask, sus plantillas y estáticos van empaquetados y se importan
    en memoria; no se ejecuta ningún intérprete externo.
  • No requiere Python en la máquina del usuario final.
  • Un único puerto libre reservado dinámicamente evita choques.

Uso típico desde la app de escritorio::

    from geoportal.inproc import iniciar_servidor, esperar_servidor
    url = iniciar_servidor()          # arranca (idempotente) y devuelve URL
    esperar_servidor(timeout=12)      # bloquea hasta que responda
    # …abrir url en un QWebEngineView o en el navegador…
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Optional

_HOST = "127.0.0.1"

# Estado global del servidor (arranque idempotente: una sola instancia).
_lock = threading.Lock()
_thread: Optional[threading.Thread] = None
_port: Optional[int] = None
_url: Optional[str] = None


def _puerto_libre() -> int:
    """Reserva un puerto TCP libre en localhost y lo devuelve."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((_HOST, 0))
        return int(s.getsockname()[1])


def _cargar_flask_app():
    """Importa la instancia Flask de forma tolerante (paquete o suelto)."""
    try:
        from .app import app as flask_app       # modo paquete
    except ImportError:                          # pragma: no cover
        from app import app as flask_app         # modo script suelto
    return flask_app


def _servir(flask_app, port: int) -> None:
    """Bucle del servidor WSGI. Se prefiere *waitress* (robusto en
    producción y en el .exe); si no está disponible, se usa el servidor
    de desarrollo de Flask con *reloader* desactivado (obligatorio en un
    hilo secundario)."""
    try:
        from waitress import serve
        serve(flask_app, host=_HOST, port=port, threads=8,
              _quiet=True, clear_untrusted_proxy_headers=True)
    except Exception:
        # Respaldo: servidor de desarrollo de Flask/Werkzeug.
        flask_app.run(host=_HOST, port=port, debug=False,
                      use_reloader=False, threaded=True)


def iniciar_servidor() -> str:
    """Arranca el servidor si aún no está corriendo y devuelve su URL.

    Es **idempotente**: si ya se arrancó en este proceso, devuelve la URL
    existente sin volver a levantar nada.
    """
    global _thread, _port, _url
    with _lock:
        if _thread is not None and _thread.is_alive() and _url:
            return _url
        _port = _puerto_libre()
        # Direccion de bucle local explicita: el visor solo es accesible
        # desde este mismo equipo.
        _url = f"http://127.0.0.1:{_port}"
        flask_app = _cargar_flask_app()
        _thread = threading.Thread(
            target=_servir, args=(flask_app, _port),
            name="GeoportalFlask", daemon=True,
        )
        _thread.start()
        return _url


def esperar_servidor(timeout: float = 12.0) -> bool:
    """Bloquea hasta que el servidor acepte conexiones o venza el
    ``timeout``. Devuelve True si el servidor respondió."""
    if _port is None:
        return False
    fin = time.time() + timeout
    while time.time() < fin:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex((_HOST, _port)) == 0:
                return True
        time.sleep(0.15)
    return False


def url_actual() -> Optional[str]:
    """URL del servidor si ya fue arrancado en este proceso, o None."""
    return _url
