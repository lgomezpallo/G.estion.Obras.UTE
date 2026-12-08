"""Pruebas del servidor propio de la app (sin red: no tocan Google)."""

import http.client
import json
import re
import threading
from urllib.parse import urlsplit

import pytest

from app.servidor import Config, crear_servidor


@pytest.fixture()
def app(tmp_path):
    config = Config(entorno={"GO_DATOS": str(tmp_path)}, datos=str(tmp_path))
    config.origen = ""
    servidor = crear_servidor(config, ("127.0.0.1", 0))
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        yield servidor, servidor.server_address[1]
    finally:
        servidor.shutdown()
        servidor.server_close()


def pedir(puerto, metodo, ruta, cuerpo=None, cookie=None, cabeceras=None):
    conexion = http.client.HTTPConnection("127.0.0.1", puerto, timeout=10)
    cabeceras = dict(cabeceras or {})
    if cookie:
        cabeceras["cookie"] = cookie
    datos = None
    if isinstance(cuerpo, (dict, list)):
        datos = json.dumps(cuerpo).encode("utf-8")
        cabeceras.setdefault("content-type", "application/json")
    elif isinstance(cuerpo, bytes):
        datos = cuerpo
    conexion.request(metodo, ruta, body=datos, headers=cabeceras)
    respuesta = conexion.getresponse()
    crudo = respuesta.read()
    devueltas = {k.lower(): v for k, v in respuesta.getheaders()}
    conexion.close()
    if crudo and devueltas.get("content-type", "").startswith("application/json"):
        return respuesta.status, json.loads(crudo.decode("utf-8")), devueltas
    return respuesta.status, crudo, devueltas


def entrar(puerto, nombre, pin):
    return pedir(puerto, "POST", "/api/sesion", {"nombre": nombre, "pin": pin})


def test_arranca_sin_usuarios(app):
    _, puerto = app
    estado, datos, _ = pedir(puerto, "GET", "/api/sesion")
    assert estado == 200
    assert datos == {"usuario": None, "hayUsuarios": False}


def test_primer_usuario_es_admin_y_entra(app):
    _, puerto = app
    estado, datos, _ = pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234", "admin": False})
    assert estado == 200
    assert datos["usuario"]["admin"] is True
    assert "pin" not in json.dumps(datos)

    estado, _, _ = pedir(puerto, "GET", "/api/usuarios")
    assert estado == 401

    estado, _, _ = entrar(puerto, "Ana", "9999")
    assert estado == 401

    estado, datos, cabeceras = entrar(puerto, "ana", "1234")
    assert estado == 200
    assert datos["usuario"]["nombre"] == "Ana"
    assert cabeceras["set-cookie"].startswith("go_sesion=")
    assert "HttpOnly" in cabeceras["set-cookie"]


def test_datos_de_ida_y_vuelta(app):
    _, puerto = app
    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    cookie = cabeceras["set-cookie"].split(";")[0]

    estado, _, _ = pedir(puerto, "GET", "/api/datos", cookie=cookie)
    assert estado == 204

    base = {"obras": [{"id": "o1", "pto": "1101"}], "personal": [], "archivos": []}
    estado, datos, _ = pedir(puerto, "PUT", "/api/datos", {"db": base}, cookie=cookie)
    assert estado == 200
    assert datos["actualizado"].endswith("Z")

    estado, datos, _ = pedir(puerto, "GET", "/api/datos", cookie=cookie)
    assert estado == 200
    assert datos["db"] == base

    estado, _, _ = pedir(puerto, "GET", "/api/datos")
    assert estado == 401


def test_archivos_quedan_en_disco_sin_drive(app):
    servidor, puerto = app
    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    cookie = cabeceras["set-cookie"].split(";")[0]

    estado, datos, _ = pedir(
        puerto,
        "POST",
        "/api/archivos",
        b"%PDF-1.4 prueba",
        cookie=cookie,
        cabeceras={"content-type": "application/pdf", "x-nombre": "parte%20de%20obra.pdf"},
    )
    assert estado == 200
    assert datos["nombre"] == "parte de obra.pdf"
    assert datos["url"].endswith("/api/archivos/" + datos["id"])
    assert (servidor.config.datos / "archivos" / datos["id"]).read_bytes() == b"%PDF-1.4 prueba"

    ruta = urlsplit(datos["url"]).path
    estado, contenido, _ = pedir(puerto, "GET", ruta, cookie=cookie)
    assert estado == 200
    assert contenido == b"%PDF-1.4 prueba"


def test_solo_el_admin_da_de_alta(app):
    _, puerto = app
    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    admin = cabeceras["set-cookie"].split(";")[0]

    estado, _, _ = pedir(puerto, "POST", "/api/usuarios", {"nombre": "Beto", "pin": "5678"}, cookie=admin)
    assert estado == 200

    _, _, cabeceras = entrar(puerto, "Beto", "5678")
    beto = cabeceras["set-cookie"].split(";")[0]
    estado, datos, _ = pedir(puerto, "POST", "/api/usuarios", {"nombre": "Caro", "pin": "1111"}, cookie=beto)
    assert estado == 403
    assert "administrador" in datos["error"]

    estado, datos, _ = pedir(puerto, "GET", "/api/usuarios", cookie=admin)
    assert estado == 200
    assert len(datos["usuarios"]) == 2


def test_baja_y_cambio_de_pin(app):
    _, puerto = app
    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    cookie = cabeceras["set-cookie"].split(";")[0]
    _, datos, _ = pedir(puerto, "GET", "/api/usuarios", cookie=cookie)
    identificador = datos["usuarios"][0]["id"]

    estado, _, _ = pedir(puerto, "PATCH", f"/api/usuarios/{identificador}", {"pin": "4321"}, cookie=cookie)
    assert estado == 200
    assert entrar(puerto, "Ana", "4321")[0] == 200

    estado, _, _ = pedir(puerto, "PATCH", f"/api/usuarios/{identificador}", {"activo": False}, cookie=cookie)
    assert estado == 400  # no puede darse de baja a sí mismo


def test_drive_sin_credenciales_lo_dice(app):
    _, puerto = app
    estado, datos, _ = pedir(puerto, "GET", "/api/drive/estado")
    assert estado == 200
    assert datos["listo"] is False
    assert datos["conectado"] is False
    assert datos["carpeta"] == "Gestión de Obras"
    assert datos["redirectUri"].endswith("/api/drive/callback")

    estado, datos, _ = pedir(puerto, "GET", "/api/drive/iniciar?volver=config")
    assert estado == 503
    assert "GOOGLE_CLIENT_ID" in datos["error"]


def test_sirve_la_app_y_los_assets(app):
    _, puerto = app
    estado, cuerpo, cabeceras = pedir(puerto, "GET", "/")
    assert estado == 200
    assert cabeceras["content-type"].startswith("text/html")
    assert b"<div id=\"root\">" in cuerpo
    assert b"/assets/index-" in cuerpo

    ruta_js = re.search(rb"/assets/index-[A-Za-z0-9_-]+\.js", cuerpo).group(0).decode()
    estado, cuerpo, cabeceras = pedir(puerto, "GET", ruta_js)
    assert estado == 200
    assert "immutable" in cabeceras["cache-control"]
    assert len(cuerpo) > 100000

    estado, _, _ = pedir(puerto, "GET", "/api/no-existe")
    assert estado == 404

    estado, _, cabeceras = pedir(puerto, "GET", "/obras/1101")
    assert estado == 200
    assert cabeceras["content-type"].startswith("text/html")


def test_health(app):
    _, puerto = app
    estado, datos, _ = pedir(puerto, "GET", "/health")
    assert estado == 200
    assert datos["ok"] is True
    assert datos["usuarios"] == 0


def test_respaldo_descarga_y_restaura(app):
    servidor, puerto = app
    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    cookie = cabeceras["set-cookie"].split(";")[0]

    base = {"obras": [{"id": "o1", "pto": "1101"}], "personal": [], "archivos": []}
    pedir(puerto, "PUT", "/api/datos", {"db": base}, cookie=cookie)

    estado, cuerpo, cabeceras = pedir(puerto, "GET", "/api/respaldo", cookie=cookie)
    assert estado == 200
    assert cabeceras["content-type"].startswith("application/json")
    assert "attachment" in cabeceras["content-disposition"]
    assert "gestion-obras-" in cabeceras["content-disposition"]
    respaldo = cuerpo if isinstance(cuerpo, dict) else json.loads(cuerpo.decode("utf-8"))
    assert respaldo["app"] == "gestion-obras"
    assert respaldo["db"] == base

    otra = {"obras": [], "personal": [{"id": "p1", "nombre": "Beto"}], "archivos": []}
    estado, datos, _ = pedir(puerto, "POST", "/api/respaldo", {"db": otra}, cookie=cookie)
    assert estado == 200
    _, datos, _ = pedir(puerto, "GET", "/api/datos", cookie=cookie)
    assert datos["db"] == otra
    assert (servidor.config.datos / "base.json").exists()

    estado, datos, _ = pedir(puerto, "POST", "/api/respaldo", {"cualquier": "cosa"}, cookie=cookie)
    assert estado == 400
    assert "base" in datos["error"]


def test_respaldo_pide_sesion_y_solo_el_admin_importa(app):
    _, puerto = app
    assert pedir(puerto, "GET", "/api/respaldo")[0] == 401
    assert pedir(puerto, "GET", "/respaldo")[0] == 401
    assert pedir(puerto, "POST", "/api/respaldo", {"db": {"obras": []}})[0] == 401

    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Ana", "pin": "1234"})
    _, _, cabeceras = entrar(puerto, "Ana", "1234")
    admin = cabeceras["set-cookie"].split(";")[0]

    estado, cuerpo, _ = pedir(puerto, "GET", "/respaldo", cookie=admin)
    assert estado == 200
    assert b"Respaldo de la base" in cuerpo

    pedir(puerto, "POST", "/api/usuarios", {"nombre": "Beto", "pin": "5678"}, cookie=admin)
    _, _, cabeceras = entrar(puerto, "Beto", "5678")
    beto = cabeceras["set-cookie"].split(";")[0]
    estado, datos, _ = pedir(puerto, "POST", "/api/respaldo", {"db": {"obras": []}}, cookie=beto)
    assert estado == 403
    assert "administrador" in datos["error"]

    estado, datos, _ = pedir(puerto, "POST", "/api/respaldo/desde-drive", cookie=beto)
    assert estado == 403
    assert pedir(puerto, "POST", "/api/respaldo/desde-drive")[0] == 401
    estado, datos, _ = pedir(puerto, "POST", "/api/respaldo/desde-drive", cookie=admin)
    assert estado == 400
    assert "Drive no está conectado" in datos["error"]
