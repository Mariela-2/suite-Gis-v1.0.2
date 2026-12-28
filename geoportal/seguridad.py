"""
seguridad.py - Modulo de seguridad del Visor Mapa Base (Geoportal).

Centraliza la configuracion de seguridad del servidor Flask:

  1. Clave secreta criptografica: se genera una clave aleatoria de 256 bits
     por cada arranque del servidor. Al ser una aplicacion local de un solo
     usuario, la clave no necesita persistirse; una clave efimera evita que
     un secreto quede escrito en el codigo o en disco.
  2. Proteccion CSRF: todas las peticiones que modifican estado (POST, PUT,
     PATCH, DELETE) exigen un token CSRF valido. El token se entrega al
     visor dentro de la pagina principal y el front-end lo reenvia en la
     cabecera X-CSRFToken en cada peticion a la API.
  3. Cabeceras de endurecimiento: se aplican cabeceras HTTP que reducen la
     superficie de ataque del visor embebido (tipo de contenido, marcos,
     politica de referencia y politica de permisos).

El servidor solo escucha en la direccion de bucle local (127.0.0.1), por lo
que ningun equipo externo puede alcanzarlo; aun asi se aplica defensa en
profundidad con las medidas anteriores.
"""
from __future__ import annotations

import secrets

from flask_wtf.csrf import CSRFProtect

# Instancia unica de la proteccion CSRF, compartida por toda la aplicacion.
csrf = CSRFProtect()

# Cabeceras de endurecimiento aplicadas a todas las respuestas del servidor.
CABECERAS_SEGURAS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def generar_clave_secreta() -> str:
    """Genera una clave secreta aleatoria de 256 bits en hexadecimal.

    Usa el modulo estandar ``secrets``, disenado para material
    criptografico. La clave firma la sesion y los tokens CSRF.
    """
    return secrets.token_hex(32)


def configurar_seguridad(app) -> None:
    """Aplica toda la configuracion de seguridad sobre la aplicacion Flask.

    Define la clave secreta, activa la proteccion CSRF global y registra
    las cabeceras de endurecimiento en cada respuesta.
    """
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = generar_clave_secreta()
    # La cookie de sesion solo viaja por HTTP local y nunca es accesible
    # desde JavaScript; ambas opciones reducen el riesgo de robo de sesion.
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    app.config.setdefault("SESSION_COOKIE_SAMESITE", "Strict")
    # El token CSRF no caduca durante la sesion de trabajo del usuario:
    # la aplicacion de escritorio puede quedar abierta muchas horas.
    app.config.setdefault("WTF_CSRF_TIME_LIMIT", None)
    csrf.init_app(app)

    @app.after_request
    def _aplicar_cabeceras(resp):
        for nombre, valor in CABECERAS_SEGURAS.items():
            resp.headers.setdefault(nombre, valor)
        return resp
