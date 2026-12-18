#!/usr/bin/env python3
"""Servidor propio de Gestión de Obras.

Sirve la app (el mismo frontend que ya se usa) y su API, sin depender de ningún
servicio externo de hosting:

- ``GET/PUT /api/datos``      la base completa (un JSON), guardada en esta máquina.
- ``POST /api/archivos``      adjuntos, guardados en esta máquina.
- ``GET/POST /api/respaldo``  copia de la base para descargar y volver a importar.
- ``/api/usuarios``           altas, PIN y baja lógica (scrypt, sin texto plano).
- ``/api/sesion``             cookie firmada con HMAC, HttpOnly.
- ``/api/drive/*``            OAuth con Google y la carpeta «Gestión de Obras».

La base y los adjuntos viven en ``GO_DATOS`` (por defecto /var/lib/gestion-obras),
en la máquina de Oracle: ésa es la fuente de verdad. Drive es opcional y sólo
guarda una copia (se actualiza en cada guardado) y sirve para traer una base
existente cuando la copia local todavía está vacía.

Sólo biblioteca estándar: no necesita pip ni node en la VM.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import re
import unicodedata
import secrets
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PUBLICO = AQUI / "public"

# El lector de PDF usa un módulo .mjs; sin esto se sirve como binario y el
# navegador no lo ejecuta como worker.
mimetypes.add_type("text/javascript", ".mjs")

MAX_DATOS = 64 * 1024 * 1024
MAX_ARCHIVO = 30 * 1024 * 1024
MAX_PIN = 8
MIN_PIN = 4
DIAS_SESION = 180
SCOPES = "openid email https://www.googleapis.com/auth/drive"

PAGINA_RESPALDO = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Respaldo · Gestión de Obras</title>
<style>
 body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;padding:24px;background:#f6f7f9;color:#111}
 main{max-width:640px;margin:0 auto}
 h1{font-size:22px;margin:0 0 8px}
 p{line-height:1.5}
 .tarjeta{background:#fff;border:1px solid #d8dce3;border-radius:12px;padding:18px;margin:16px 0}
 button{font:inherit;padding:12px 16px;border-radius:10px;border:1px solid #1f4e79;background:#1f4e79;color:#fff;width:100%}
 button:disabled{opacity:.5}
 input[type=file]{width:100%;margin:0 0 12px}
 .nota{font-size:14px;color:#555}
 #estado{min-height:1.4em;font-weight:600}
</style>
</head>
<body>
<main>
<h1>Respaldo de la base</h1>
<p class="nota">La base de Gestión de Obras está guardada en el servidor de Oracle.
Esta copia es un archivo JSON que podés bajar y guardar donde quieras.</p>
<div class="tarjeta">
  <button id="bajar">Descargar copia</button>
  <p class="nota">Se descarga como <code>gestion-obras-FECHA.json</code>.</p>
</div>
<div class="tarjeta">
  <strong>Traer la base que está en Drive</strong>
  <p class="nota">Si la cuenta de Google conectada tiene una base en la carpeta
  «Gestión de Obras», se copia acá y reemplaza la actual.</p>
  <button id="desdeDrive">Traer de Drive</button>
</div>
<div class="tarjeta">
  <label for="archivo"><strong>Restaurar una copia</strong></label>
  <input id="archivo" type="file" accept="application/json,.json">
  <button id="subir" disabled>Importar y reemplazar la base actual</button>
  <p class="nota">Reemplaza la base del servidor por la del archivo. No se puede deshacer.</p>
</div>
<p id="estado"></p>
<p class="nota"><a href="/">Volver a la app</a></p>
</main>
<script>
const estado = document.getElementById('estado');
document.getElementById('bajar').onclick = () => { location.href = '/api/respaldo'; };
const archivo = document.getElementById('archivo');
const subir = document.getElementById('subir');
archivo.onchange = () => { subir.disabled = !archivo.files.length; };
document.getElementById('desdeDrive').onclick = async () => {
  if (!confirm('¿Reemplazar la base actual por la que está en Drive?')) return;
  estado.textContent = 'Trayendo de Drive...';
  try {
    const respuesta = await fetch('/api/respaldo/desde-drive', {method: 'POST'});
    const datos = await respuesta.json().catch(() => ({}));
    if (!respuesta.ok) throw new Error(datos.error || 'No se pudo traer de Drive.');
    estado.textContent = 'Listo: base traída de Drive (' + datos.actualizado + '). Abrí la app para verla.';
  } catch (error) {
    estado.textContent = 'Error: ' + error.message;
  }
};
subir.onclick = async () => {
  subir.disabled = true;
  estado.textContent = 'Importando...';
  try {
    const texto = await archivo.files[0].text();
    const respuesta = await fetch('/api/respaldo', {
      method: 'POST', headers: {'content-type': 'application/json'}, body: texto
    });
    const datos = await respuesta.json().catch(() => ({}));
    if (!respuesta.ok) throw new Error(datos.error || 'No se pudo importar.');
    estado.textContent = 'Listo: base restaurada (' + datos.actualizado + '). Abrí la app para verla.';
  } catch (error) {
    estado.textContent = 'Error: ' + error.message;
  } finally {
    subir.disabled = false;
  }
};
</script>
</body>
</html>
"""
CARPETA_DRIVE = "Gestión de Obras"
BASE_DRIVE = "base-gestion-obras.json"


# --------------------------------------------------------------------------- #
# Utilidades
# --------------------------------------------------------------------------- #


def ahora_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".000Z"


def leer_json(ruta: Path, defecto):
    try:
        with ruta.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return defecto


def escribir_json(ruta: Path, datos) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    with temporal.open("w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(temporal, ruta)
    try:
        os.chmod(ruta, 0o600)
    except OSError:
        pass


def hash_pin(pin: str, sal: bytes | None = None) -> dict:
    sal = sal or secrets.token_bytes(16)
    derivada = hashlib.scrypt(pin.encode("utf-8"), salt=sal, n=16384, r=8, p=1, dklen=32)
    return {
        "algoritmo": "scrypt",
        "sal": sal.hex(),
        "hash": derivada.hex(),
        "n": 16384,
        "r": 8,
        "p": 1,
    }


def verificar_pin(pin: str, guardado: dict) -> bool:
    try:
        derivada = hashlib.scrypt(
            pin.encode("utf-8"),
            salt=bytes.fromhex(guardado["sal"]),
            n=int(guardado.get("n", 16384)),
            r=int(guardado.get("r", 8)),
            p=int(guardado.get("p", 1)),
            dklen=32,
        )
    except (KeyError, ValueError):
        return False
    return hmac.compare_digest(derivada.hex(), guardado.get("hash", ""))


def normalizar_nombre(texto: str) -> str:
    """Nombre comparable: sin mayúsculas, sin tildes y con un solo espacio."""
    limpio = " ".join(str(texto or "").split()).casefold()
    return "".join(c for c in unicodedata.normalize("NFKD", limpio) if not unicodedata.combining(c))


def normalizar_email(texto: str) -> str:
    return str(texto or "").strip().lower()


def email_valido(texto: str) -> bool:
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", texto))


class Config:
    """Configuración tomada del entorno (systemd pasa /etc/gestion-obras/app.env)."""

    def __init__(self, entorno=None, datos=None):
        e = os.environ if entorno is None else entorno
        self.puerto = int(e.get("GO_PUERTO", "8030"))
        self.host = e.get("GO_HOST", "127.0.0.1")
        self.origen = e.get("GO_ORIGEN_PUBLICO", "").rstrip("/")
        self.datos = Path(datos or e.get("GO_DATOS", "/var/lib/gestion-obras"))
        self.cliente_id = e.get("GOOGLE_CLIENT_ID", "").strip()
        self.cliente_secreto = e.get("GOOGLE_CLIENT_SECRET", "").strip()
        self.carpeta = e.get("GO_DRIVE_CARPETA", CARPETA_DRIVE)
        self.base_nombre = e.get("GO_DRIVE_BASE", BASE_DRIVE)
        self.secreto = e.get("GO_SESION_SECRETO", "").strip()

    def asegurar(self) -> None:
        self.datos.mkdir(parents=True, exist_ok=True)
        if not self.secreto:
            ruta = self.datos / "sesion.key"
            if ruta.exists():
                self.secreto = ruta.read_text(encoding="utf-8").strip()
            else:
                self.secreto = secrets.token_urlsafe(48)
                ruta.write_text(self.secreto + "\n", encoding="utf-8")
                os.chmod(ruta, 0o600)
        (self.datos / "archivos").mkdir(exist_ok=True)

    @property
    def redirect_uri(self) -> str:
        return f"{self.origen}/api/drive/callback"

    @property
    def drive_listo(self) -> bool:
        return bool(self.cliente_id and self.cliente_secreto and self.origen)


# --------------------------------------------------------------------------- #
# Datos locales: usuarios, base y archivos
# --------------------------------------------------------------------------- #


class Almacen:
    def __init__(self, config: Config):
        self.config = config
        self._candado = threading.Lock()
        self.usuarios_ruta = config.datos / "usuarios.json"
        self.base_ruta = config.datos / "base.json"
        self.archivos_ruta = config.datos / "archivos.json"
        self.drive_ruta = config.datos / "drive.json"

    # --- usuarios -----------------------------------------------------------
    def usuarios(self) -> list[dict]:
        return leer_json(self.usuarios_ruta, {"usuarios": []}).get("usuarios", [])

    def guardar_usuarios(self, usuarios: list[dict]) -> None:
        escribir_json(self.usuarios_ruta, {"usuarios": usuarios})

    def buscar_usuario(self, nombre: str) -> dict | None:
        buscado = normalizar_nombre(nombre)
        for usuario in self.usuarios():
            if normalizar_nombre(usuario.get("nombre")) == buscado:
                return usuario
        return None

    def usuario_por_id(self, identificador: str) -> dict | None:
        for usuario in self.usuarios():
            if usuario.get("id") == identificador:
                return usuario
        return None

    def crear_usuario(self, nombre: str, pin: str, admin: bool, pendiente: bool = False, email: str = "") -> dict:
        with self._candado:
            usuarios = self.usuarios()
            primero = not usuarios
            existente = self.buscar_usuario(nombre)
            if existente:
                if existente.get("pendiente"):
                    raise ValueError("Ya hay un pedido con ese nombre. Esperá a que el administrador lo acepte.")
                raise ValueError("Ya hay un usuario con ese nombre.")
            usuario = {
                "id": uuid.uuid4().hex[:12],
                "nombre": " ".join(nombre.split()),
                "pin": hash_pin(pin),
                "admin": True if primero else bool(admin),
                "activo": True,
                "pendiente": False if primero else bool(pendiente),
                "email": normalizar_email(email),
                "creado": ahora_iso(),
            }
            usuarios.append(usuario)
            self.guardar_usuarios(usuarios)
            return usuario

    def actualizar_usuario(self, identificador: str, cambios: dict) -> dict:
        with self._candado:
            usuarios = self.usuarios()
            for usuario in usuarios:
                if usuario.get("id") != identificador:
                    continue
                if "pin" in cambios:
                    usuario["pin"] = hash_pin(cambios["pin"])
                if "activo" in cambios:
                    usuario["activo"] = bool(cambios["activo"])
                if "pendiente" in cambios:
                    usuario["pendiente"] = bool(cambios["pendiente"])
                if "email" in cambios:
                    usuario["email"] = normalizar_email(cambios["email"])
                if "admin" in cambios:
                    usuario["admin"] = bool(cambios["admin"])
                self.guardar_usuarios(usuarios)
                return usuario
        raise ValueError("No existe ese usuario.")

    # --- base ---------------------------------------------------------------
    def base_local(self) -> dict | None:
        datos = leer_json(self.base_ruta, None)
        if not datos or "db" not in datos:
            return None
        return {"db": datos["db"], "actualizado": datos.get("actualizado", "")}

    def guardar_base_local(self, db, actualizado: str | None = None) -> str:
        with self._candado:
            marca = actualizado or ahora_iso()
            escribir_json(self.base_ruta, {"db": db, "actualizado": marca})
            return marca

    # --- archivos -----------------------------------------------------------
    def archivos(self) -> list[dict]:
        return leer_json(self.archivos_ruta, {"archivos": []}).get("archivos", [])

    def archivo(self, identificador: str) -> dict | None:
        for archivo in self.archivos():
            if archivo.get("id") == identificador:
                return archivo
        return None

    def guardar_archivo(self, datos: bytes, nombre: str, tipo: str, usuario: str) -> dict:
        identificador = uuid.uuid4().hex[:16]
        ruta = self.config.datos / "archivos" / identificador
        with self._candado:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(datos)
            os.chmod(ruta, 0o600)
            archivos = self.archivos()
            registro = {
                "id": identificador,
                "nombre": nombre,
                "tipo": tipo,
                "bytes": len(datos),
                "subidoPor": usuario,
                "fecha": ahora_iso(),
            }
            archivos.append(registro)
            escribir_json(self.archivos_ruta, {"archivos": archivos})
        return registro

    def ruta_archivo(self, identificador: str) -> Path:
        return self.config.datos / "archivos" / identificador

    # --- drive --------------------------------------------------------------
    def drive(self) -> dict:
        return leer_json(self.drive_ruta, {})

    def guardar_drive(self, datos: dict) -> None:
        escribir_json(self.drive_ruta, datos)

    def olvidar_drive(self) -> None:
        try:
            self.drive_ruta.unlink()
        except FileNotFoundError:
            pass


# --------------------------------------------------------------------------- #
# Google Drive
# --------------------------------------------------------------------------- #


class ErrorDrive(Exception):
    """Falla de Drive con un mensaje que se le puede mostrar al usuario."""


class Drive:
    def __init__(self, config: Config, almacen: Almacen):
        self.config = config
        self.almacen = almacen
        self._candado = threading.Lock()
        self._acceso = ""
        self._vence = 0.0

    # --- estado -------------------------------------------------------------
    def conectado(self) -> bool:
        return bool(self.almacen.drive().get("refresh_token"))

    def estado(self) -> dict:
        datos = self.almacen.drive()
        return {
            "listo": self.config.drive_listo,
            "conectado": bool(datos.get("refresh_token")),
            "cuenta": datos.get("cuenta", ""),
            "actualizado": datos.get("actualizado", ""),
            "redirectUri": self.config.redirect_uri,
            "carpeta": self.config.carpeta,
        }

    def url_autorizacion(self, estado: str) -> str:
        parametros = {
            "client_id": self.config.cliente_id,
            "redirect_uri": self.config.redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "login_hint": self.almacen.drive().get("cuenta", ""),
            "state": estado,
        }
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(parametros)

    def canjear(self, codigo: str) -> dict:
        respuesta = self._post_form(
            "https://oauth2.googleapis.com/token",
            {
                "code": codigo,
                "client_id": self.config.cliente_id,
                "client_secret": self.config.cliente_secreto,
                "redirect_uri": self.config.redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if "error" in respuesta:
            raise ErrorDrive(
                respuesta.get("error_description") or respuesta.get("error") or "Google rechazó la autorización."
            )
        token = respuesta["refresh_token"]
        cuenta = respuesta.get("id_token", "")
        correo = ""
        if cuenta:
            try:
                trozos = cuenta.split(".")
                relleno = "=" * (-len(trozos[1]) % 4)
                datos = json.loads(base64.urlsafe_b64decode(trozos[1] + relleno))
                correo = datos.get("email", "")
            except Exception:
                correo = ""
        self._acceso = respuesta.get("access_token", "")
        self._vence = time.time() + int(respuesta.get("expires_in", 3600))
        self.almacen.guardar_drive(
            {
                "refresh_token": token,
                "cuenta": correo,
                "actualizado": ahora_iso(),
            }
        )
        self._carpeta_id()
        return {"cuenta": correo}

    # --- base de la app ------------------------------------------------------
    def leer_base(self) -> dict | None:
        if not self.conectado():
            return None
        archivo = self._buscar(self.config.base_nombre, carpeta=self._carpeta_id())
        if not archivo:
            return None
        contenido = self._bajar(archivo["id"])
        try:
            datos = json.loads(contenido.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ErrorDrive("El archivo de Drive no es una base válida de la app.")
        if not isinstance(datos, dict) or "db" not in datos:
            raise ErrorDrive("El archivo de Drive no tiene el formato de la app.")
        return {"db": datos["db"], "actualizado": datos.get("actualizado", "")}

    def guardar_base(self, db, actualizado: str) -> str:
        if not self.conectado():
            return ""
        cuerpo = json.dumps({"db": db, "actualizado": actualizado}, ensure_ascii=False).encode("utf-8")
        archivo = self._buscar(self.config.base_nombre, carpeta=self._carpeta_id())
        if archivo:
            self._subir(cuerpo, archivo_id=archivo["id"], nombre=self.config.base_nombre, tipo="application/json")
        else:
            archivo = self._subir(
                cuerpo,
                nombre=self.config.base_nombre,
                tipo="application/json",
                carpeta=self._carpeta_id(),
            )
        return archivo.get("webViewLink", "")

    def subir_adjunto(self, datos: bytes, nombre: str, tipo: str) -> dict:
        subido = self._subir(datos, nombre=nombre, tipo=tipo, carpeta=self._carpeta_id())
        return {
            "id": subido.get("id", ""),
            "nombre": nombre,
            "url": subido.get("webViewLink", ""),
        }

    # --- internos -----------------------------------------------------------
    def _token(self) -> str:
        with self._candado:
            if self._acceso and time.time() < self._vence - 60:
                return self._acceso
            datos = self.almacen.drive()
            token = datos.get("refresh_token")
            if not token:
                raise ErrorDrive("Drive no está conectado.")
            respuesta = self._post_form(
                "https://oauth2.googleapis.com/token",
                {
                    "client_id": self.config.cliente_id,
                    "client_secret": self.config.cliente_secreto,
                    "refresh_token": token,
                    "grant_type": "refresh_token",
                },
            )
            if "error" in respuesta:
                raise ErrorDrive(
                    "Google no renovó el permiso ("
                    + (respuesta.get("error_description") or respuesta.get("error", ""))
                    + "). Volvé a conectar Drive desde Configuración."
                )
            self._acceso = respuesta.get("access_token", "")
            self._vence = time.time() + int(respuesta.get("expires_in", 3600))
            return self._acceso

    @staticmethod
    def _post_form(url: str, campos: dict) -> dict:
        datos = urllib.parse.urlencode(campos).encode("utf-8")
        pedido = urllib.request.Request(url, data=datos, method="POST")
        pedido.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urllib.request.urlopen(pedido, timeout=30) as respuesta:
                return json.loads(respuesta.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            try:
                return json.loads(error.read().decode("utf-8"))
            except Exception:
                return {"error": f"HTTP {error.code}"}
        except urllib.error.URLError as error:
            return {"error": str(error.reason)}

    def _pedido(self, url: str, metodo: str = "GET", cuerpo: bytes | None = None, tipo: str | None = None) -> bytes:
        pedido = urllib.request.Request(url, data=cuerpo, method=metodo)
        pedido.add_header("Authorization", "Bearer " + self._token())
        if tipo:
            pedido.add_header("Content-Type", tipo)
        try:
            with urllib.request.urlopen(pedido, timeout=60) as respuesta:
                return respuesta.read()
        except urllib.error.HTTPError as error:
            detalle = error.read().decode("utf-8", "replace")[:400]
            raise ErrorDrive(f"Drive respondió {error.code}: {detalle}")
        except urllib.error.URLError as error:
            raise ErrorDrive(f"No se pudo hablar con Drive: {error.reason}")

    def _buscar(self, nombre: str, carpeta: str | None = None, tipo: str | None = None) -> dict | None:
        partes = [f"name = '{nombre.replace(chr(39), chr(92) + chr(39))}'", "trashed = false"]
        if carpeta:
            partes.append(f"'{carpeta}' in parents")
        if tipo:
            partes.append(f"mimeType = '{tipo}'")
        consulta = urllib.parse.urlencode(
            {
                "q": " and ".join(partes),
                "fields": "files(id,name,webViewLink,mimeType)",
                "pageSize": "5",
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
        )
        respuesta = json.loads(self._pedido("https://www.googleapis.com/drive/v3/files?" + consulta))
        archivos = respuesta.get("files") or []
        return archivos[0] if archivos else None

    def _carpeta_id(self) -> str:
        encontrada = self._buscar(self.config.carpeta, tipo="application/vnd.google-apps.folder")
        if encontrada:
            return encontrada["id"]
        return self._crear_carpeta(self.config.carpeta)

    def _crear_carpeta(self, nombre: str) -> str:
        metadatos = json.dumps(
            {"name": nombre, "mimeType": "application/vnd.google-apps.folder"}, ensure_ascii=False
        ).encode("utf-8")
        creada = json.loads(
            self._pedido(
                "https://www.googleapis.com/drive/v3/files?fields=id,name",
                metodo="POST",
                cuerpo=metadatos,
                tipo="application/json; charset=UTF-8",
            )
        )
        return creada["id"]

    def _bajar(self, archivo_id: str) -> bytes:
        return self._pedido(f"https://www.googleapis.com/drive/v3/files/{archivo_id}?alt=media")

    def _subir(
        self,
        datos: bytes,
        nombre: str,
        tipo: str,
        carpeta: str | None = None,
        archivo_id: str | None = None,
    ) -> dict:
        frontera = "go" + uuid.uuid4().hex
        metadatos = {"name": nombre}
        if carpeta:
            metadatos["parents"] = [carpeta]
        cuerpo = b"".join(
            [
                f"--{frontera}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode("utf-8"),
                json.dumps(metadatos, ensure_ascii=False).encode("utf-8"),
                f"\r\n--{frontera}\r\nContent-Type: {tipo}\r\n\r\n".encode("utf-8"),
                datos,
                f"\r\n--{frontera}--\r\n".encode("utf-8"),
            ]
        )
        if archivo_id:
            url = (
                f"https://www.googleapis.com/upload/drive/v3/files/{archivo_id}"
                "?uploadType=multipart&fields=id,name,webViewLink"
            )
            return json.loads(self._pedido(url, metodo="PATCH", cuerpo=cuerpo, tipo=f"multipart/related; boundary={frontera}"))
        url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,webViewLink"
        return json.loads(self._pedido(url, metodo="POST", cuerpo=cuerpo, tipo=f"multipart/related; boundary={frontera}"))


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, direccion, handler, config: Config):
        super().__init__(direccion, handler)
        self.config = config
        self.almacen = Almacen(config)
        self.drive = Drive(config, self.almacen)
        self.estados: dict[str, float] = {}
        self.intentos: dict[str, list[float]] = {}


class Manejador(BaseHTTPRequestHandler):
    server: Servidor
    protocol_version = "HTTP/1.1"
    server_version = "GestionDeObras"
    sys_version = ""

    # --- infraestructura ----------------------------------------------------
    def log_message(self, formato: str, *args) -> None:  # pragma: no cover - ruido
        print(f"[{self.log_date_time_string()}] {self.address_string()} {formato % args}", flush=True)

    @property
    def config(self) -> Config:
        return self.server.config

    @property
    def almacen(self) -> Almacen:
        return self.server.almacen

    @property
    def drive(self) -> Drive:
        return self.server.drive

    def _cabeceras(self, tipo: str, largo: int, extra: dict | None = None) -> None:
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(largo))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        for clave, valor in (extra or {}).items():
            self.send_header(clave, valor)

    def _json(self, estado: int, datos) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(estado)
        self._cabeceras("application/json; charset=utf-8", len(cuerpo), {"Cache-Control": "no-store"})
        self.end_headers()
        self.wfile.write(cuerpo)

    def _bytes(self, estado: int, cuerpo: bytes, tipo: str, extra: dict | None = None) -> None:
        self.send_response(estado)
        self._cabeceras(tipo, len(cuerpo), extra)
        self.end_headers()
        self.wfile.write(cuerpo)

    def _error(self, estado: int, mensaje: str) -> None:
        self._json(estado, {"error": mensaje})

    def _cuerpo(self, limite: int) -> bytes:
        largo = int(self.headers.get("content-length") or 0)
        if largo > limite:
            raise ValueError("El contenido es demasiado grande.")
        return self.rfile.read(largo) if largo else b""

    def _json_cuerpo(self, limite: int = MAX_DATOS):
        crudo = self._cuerpo(limite)
        if not crudo:
            return {}
        try:
            return json.loads(crudo.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("El contenido enviado no es JSON válido.")

    # --- sesión -------------------------------------------------------------
    def _firmar(self, usuario_id: str, vence: int) -> str:
        mensaje = f"{usuario_id}.{vence}".encode("utf-8")
        firma = hmac.new(self.config.secreto.encode("utf-8"), mensaje, hashlib.sha256).hexdigest()
        return f"{usuario_id}.{vence}.{firma}"

    def _sesion(self) -> dict | None:
        crudo = self.headers.get("cookie") or ""
        for trozo in crudo.split(";"):
            nombre, _, valor = trozo.strip().partition("=")
            if nombre != "go_sesion" or not valor:
                continue
            partes = valor.split(".")
            if len(partes) != 3:
                return None
            usuario_id, vence, firma = partes
            mensaje = f"{usuario_id}.{vence}".encode("utf-8")
            esperada = hmac.new(self.config.secreto.encode("utf-8"), mensaje, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(firma, esperada):
                return None
            if int(vence) < int(time.time()):
                return None
            usuario = self.almacen.usuario_por_id(usuario_id)
            if not usuario or not usuario.get("activo", True):
                return None
            return usuario
        return None

    def _exigir_sesion(self) -> dict | None:
        usuario = self._sesion()
        if not usuario:
            self._error(401, "Sesión vencida. Volvé a entrar.")
            return None
        return usuario

    def _cookie(self, usuario: dict) -> str:
        vence = int(time.time()) + DIAS_SESION * 86400
        valor = self._firmar(usuario["id"], vence)
        partes = [
            f"go_sesion={valor}",
            "Path=/",
            "HttpOnly",
            "SameSite=Lax",
            f"Max-Age={DIAS_SESION * 86400}",
        ]
        if self.config.origen.startswith("https://"):
            partes.append("Secure")
        return "; ".join(partes)

    @staticmethod
    def _publico(usuario: dict) -> dict:
        return {
            "id": usuario.get("id", ""),
            "nombre": usuario.get("nombre", ""),
            "admin": bool(usuario.get("admin")),
            "activo": bool(usuario.get("activo", True)),
            "pendiente": bool(usuario.get("pendiente")),
            "email": usuario.get("email", ""),
        }

    def _demasiados_intentos(self) -> bool:
        ip = self.client_address[0]
        ahora = time.time()
        previos = [m for m in self.server.intentos.get(ip, []) if ahora - m < 600]
        self.server.intentos[ip] = previos
        return len(previos) >= 12

    def _anotar_intento(self) -> None:
        self.server.intentos.setdefault(self.client_address[0], []).append(time.time())

    # --- rutas --------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._atender("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._atender("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._atender("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._atender("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._atender("DELETE")

    def do_HEAD(self) -> None:  # noqa: N802
        self._atender("HEAD")

    def _atender(self, metodo: str) -> None:
        partes = urllib.parse.urlsplit(self.path)
        ruta = urllib.parse.unquote(partes.path)
        consulta = urllib.parse.parse_qs(partes.query)
        try:
            if ruta.startswith("/api/"):
                self._api(metodo, ruta, consulta)
            elif ruta == "/health":
                self._json(
                    200,
                    {
                        "ok": True,
                        "usuarios": len(self.almacen.usuarios()),
                        "drive": self.drive.estado(),
                        "base": bool(self.almacen.base_local()),
                    },
                )
            elif ruta == "/respaldo" and metodo in ("GET", "HEAD"):
                self._respaldo_pagina(metodo)
            elif metodo in ("GET", "HEAD"):
                self._estatico(ruta, metodo)
            else:
                self._error(405, "Método no permitido.")
        except ValueError as error:
            self._error(400, str(error))
        except ErrorDrive as error:
            self._error(502, str(error))
        except BrokenPipeError:
            pass
        except Exception:  # pragma: no cover - se registra para diagnosticar
            traceback.print_exc()
            self._error(500, "Error interno del servidor.")

    def _api(self, metodo: str, ruta: str, consulta: dict) -> None:
        if ruta == "/api/sesion":
            if metodo == "GET":
                return self._sesion_get()
            if metodo == "POST":
                return self._sesion_post()
            if metodo == "DELETE":
                return self._salir()
        if ruta == "/api/usuarios":
            if metodo == "GET":
                return self._usuarios_get()
            if metodo == "POST":
                return self._usuarios_post()
        if ruta == "/api/usuarios/solicitud":
            if metodo == "POST":
                return self._usuarios_solicitud()
            return self._error(405, "Método no permitido.")
        if ruta.startswith("/api/usuarios/"):
            return self._usuarios_patch(metodo, ruta.rsplit("/", 1)[-1])
        if ruta == "/api/datos":
            if metodo == "GET":
                return self._datos_get()
            if metodo == "PUT":
                return self._datos_put()
        if ruta == "/api/respaldo":
            if metodo == "GET":
                return self._respaldo_get()
            if metodo in ("POST", "PUT"):
                return self._respaldo_post()
        if ruta == "/api/respaldo/desde-drive":
            if metodo == "POST":
                return self._respaldo_desde_drive()
        if ruta == "/api/archivos":
            if metodo == "POST":
                return self._archivos_post()
        if ruta.startswith("/api/archivos/"):
            if metodo == "GET":
                return self._archivos_get(ruta.rsplit("/", 1)[-1])
        if ruta == "/api/drive/estado":
            return self._json(200, self.drive.estado())
        if ruta == "/api/drive/iniciar":
            return self._drive_iniciar(consulta)
        if ruta == "/api/drive/callback":
            return self._drive_callback(consulta)
        if ruta == "/api/drive/prueba":
            return self._drive_prueba(metodo)
        if ruta == "/api/drive/desconectar":
            return self._drive_desconectar(metodo)
        self._error(404, "No existe esa ruta.")

    # --- sesión -------------------------------------------------------------
    def _sesion_get(self) -> None:
        usuario = self._sesion()
        self._json(
            200,
            {
                "usuario": self._publico(usuario) if usuario else None,
                "hayUsuarios": bool(self.almacen.usuarios()),
                "usuarios": [
                    {"id": u.get("id", ""), "nombre": u.get("nombre", "")}
                    for u in self.almacen.usuarios()
                    if u.get("activo", True) and not u.get("pendiente")
                ],
            },
        )

    def _sesion_post(self) -> None:
        if self._demasiados_intentos():
            return self._error(429, "Demasiados intentos. Esperá unos minutos.")
        datos = self._json_cuerpo(4096)
        nombre = str(datos.get("nombre") or "").strip()
        pin = str(datos.get("pin") or "")
        usuario = self.almacen.buscar_usuario(nombre)
        if not usuario:
            self._anotar_intento()
            return self._error(
                401,
                "Ese nombre no está dado de alta. Fijate si lleva tilde o pedíselo al administrador.",
            )
        if usuario.get("pendiente"):
            return self._error(403, "Tu usuario está pendiente de que el administrador lo acepte.")
        if not usuario.get("activo", True):
            self._anotar_intento()
            return self._error(401, "Ese usuario está dado de baja. Pedile al administrador que lo active.")
        if not verificar_pin(pin, usuario.get("pin", {})):
            self._anotar_intento()
            return self._error(401, "El PIN no es correcto.")
        self.server.intentos.pop(self.client_address[0], None)
        self.send_response(200)
        cuerpo = json.dumps({"usuario": self._publico(usuario)}, ensure_ascii=False).encode("utf-8")
        self._cabeceras(
            "application/json; charset=utf-8",
            len(cuerpo),
            {"Cache-Control": "no-store", "Set-Cookie": self._cookie(usuario)},
        )
        self.end_headers()
        self.wfile.write(cuerpo)

    def _salir(self) -> None:
        self.send_response(200)
        partes = ["go_sesion=", "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=0"]
        if self.config.origen.startswith("https://"):
            partes.append("Secure")
        self._cabeceras(
            "application/json; charset=utf-8",
            2,
            {"Cache-Control": "no-store", "Set-Cookie": "; ".join(partes)},
        )
        self.end_headers()
        self.wfile.write(b"{}")

    # --- usuarios -----------------------------------------------------------
    def _usuarios_get(self) -> None:
        usuario = self._exigir_sesion()
        if not usuario:
            return
        self._json(200, {"usuarios": [self._publico(u) for u in self.almacen.usuarios()]})

    def _usuarios_post(self) -> None:
        usuario_sesion = self._sesion()
        hay_usuarios = bool(self.almacen.usuarios())
        if hay_usuarios:
            if not usuario_sesion:
                return self._error(401, "Sesión vencida. Volvé a entrar.")
            if not usuario_sesion.get("admin"):
                return self._error(403, "Sólo el administrador puede dar de alta usuarios.")
        datos = self._json_cuerpo(4096)
        nombre = " ".join(str(datos.get("nombre") or "").split())
        pin = str(datos.get("pin") or "")
        email = normalizar_email(datos.get("email") or "")
        if not nombre:
            return self._error(400, "Falta el nombre.")
        if email and not email_valido(email):
            return self._error(400, "Revisá el Gmail: tiene que ser algo@algo.com.")
        if not re.fullmatch(r"\d{%d,%d}" % (MIN_PIN, MAX_PIN), pin):
            return self._error(400, f"El PIN tiene que tener entre {MIN_PIN} y {MAX_PIN} números.")
        try:
            nuevo = self.almacen.crear_usuario(nombre, pin, bool(datos.get("admin")), email=email)
        except ValueError as error:
            return self._error(409, str(error))
        self._json(200, {"usuario": self._publico(nuevo)})

    def _usuarios_solicitud(self) -> None:
        if self._demasiados_intentos():
            return self._error(429, "Demasiados intentos. Esperá unos minutos.")
        datos = self._json_cuerpo(4096)
        nombre = " ".join(str(datos.get("nombre") or "").split())
        pin = str(datos.get("pin") or "")
        email = normalizar_email(datos.get("email") or "")
        if len(nombre) < 3:
            return self._error(400, "Poné tu nombre y apellido.")
        if email and not email_valido(email):
            return self._error(400, "Revisá el Gmail: tiene que ser algo@algo.com.")
        if not re.fullmatch(r"\d{%d,%d}" % (MIN_PIN, MAX_PIN), pin):
            return self._error(400, f"El PIN tiene que tener entre {MIN_PIN} y {MAX_PIN} números.")
        self._anotar_intento()
        try:
            self.almacen.crear_usuario(nombre, pin, False, pendiente=True, email=email)
        except ValueError as error:
            return self._error(409, str(error))
        self._json(200, {"ok": True, "mensaje": "Pedido enviado. El administrador tiene que aceptarte."})

    def _usuarios_patch(self, metodo: str, identificador: str) -> None:
        usuario_sesion = self._exigir_sesion()
        if not usuario_sesion:
            return
        if metodo != "PATCH":
            return self._error(405, "Método no permitido.")
        objetivo = self.almacen.usuario_por_id(identificador)
        if not objetivo:
            return self._error(404, "No existe ese usuario.")
        cambios: dict = {}
        datos = self._json_cuerpo(4096)
        if "pin" in datos:
            pin = str(datos.get("pin") or "")
            if not re.fullmatch(r"\d{%d,%d}" % (MIN_PIN, MAX_PIN), pin):
                return self._error(400, f"El PIN tiene que tener entre {MIN_PIN} y {MAX_PIN} números.")
            if identificador != usuario_sesion["id"] and not usuario_sesion.get("admin"):
                return self._error(403, "Sólo el administrador puede cambiar el PIN de otra persona.")
            cambios["pin"] = pin
        if "activo" in datos:
            if not usuario_sesion.get("admin"):
                return self._error(403, "Sólo el administrador puede activar o dar de baja usuarios.")
            if identificador == usuario_sesion["id"] and not datos.get("activo"):
                return self._error(400, "No podés darte de baja a vos mismo.")
            cambios["activo"] = bool(datos.get("activo"))
        if "pendiente" in datos:
            if not usuario_sesion.get("admin"):
                return self._error(403, "Sólo el administrador puede aceptar usuarios.")
            cambios["pendiente"] = bool(datos["pendiente"])
        if "email" in datos:
            email = normalizar_email(datos.get("email") or "")
            if email and not email_valido(email):
                return self._error(400, "Revisá el Gmail: tiene que ser algo@algo.com.")
            if identificador != usuario_sesion["id"] and not usuario_sesion.get("admin"):
                return self._error(403, "Sólo el administrador puede cambiar el Gmail de otra persona.")
            cambios["email"] = email
        if not cambios:
            return self._error(400, "No hay cambios para aplicar.")
        self._json(200, {"usuario": self._publico(self.almacen.actualizar_usuario(identificador, cambios))})

    # --- datos --------------------------------------------------------------
    def _datos_get(self) -> None:
        if not self._exigir_sesion():
            return
        base = self.almacen.base_local()
        if not base and self.drive.conectado():
            try:
                base = self.drive.leer_base()
                if base:
                    self.almacen.guardar_base_local(base["db"], base.get("actualizado"))
                    self.log_message("Se trajo la base de Drive a la copia local.")
            except ErrorDrive as error:
                self.log_message("Drive no respondió al leer la base: %s", error)
                base = None
        if not base:
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(200, {"db": base["db"], "actualizado": base.get("actualizado", "")})

    def _datos_put(self) -> None:
        if not self._exigir_sesion():
            return
        datos = self._json_cuerpo()
        if "db" not in datos:
            return self._error(400, "Falta el campo db.")
        marca = self.almacen.guardar_base_local(datos["db"])
        if self.drive.conectado():
            try:
                self.drive.guardar_base(datos["db"], marca)
            except ErrorDrive as error:
                self.log_message("No se pudo guardar en Drive (queda la copia local): %s", error)
        self._json(200, {"actualizado": marca})

    # --- respaldo -----------------------------------------------------------
    def _respaldo_get(self) -> None:
        if not self._exigir_sesion():
            return
        base = self.almacen.base_local() or {"db": {}, "actualizado": ""}
        cuerpo = json.dumps(
            {
                "app": "gestion-obras",
                "exportado": ahora_iso(),
                "actualizado": base.get("actualizado", ""),
                "db": base.get("db", {}),
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        archivo = "gestion-obras-" + time.strftime("%Y-%m-%d") + ".json"
        self._bytes(
            200,
            cuerpo,
            "application/json; charset=utf-8",
            {"Content-Disposition": f'attachment; filename="{archivo}"', "Cache-Control": "no-store"},
        )

    def _respaldo_post(self) -> None:
        usuario = self._exigir_sesion()
        if not usuario:
            return
        if not usuario.get("admin"):
            return self._error(403, "Sólo el administrador puede importar una copia.")
        datos = self._json_cuerpo()
        base = datos.get("db") if isinstance(datos, dict) else None
        if base is None and isinstance(datos, dict) and "obras" in datos:
            base = datos
        if not isinstance(base, dict) or not base:
            return self._error(400, "El archivo no parece una base de Gestión de Obras.")
        marca = self.almacen.guardar_base_local(base)
        en_drive = False
        if self.drive.conectado():
            try:
                self.drive.guardar_base(base, marca)
                en_drive = True
            except ErrorDrive as error:
                self.log_message("No se pudo copiar la importación a Drive: %s", error)
        self.log_message("Base importada desde un respaldo.")
        self._json(200, {"actualizado": marca, "drive": en_drive})

    def _respaldo_desde_drive(self) -> None:
        usuario = self._exigir_sesion()
        if not usuario:
            return
        if not usuario.get("admin"):
            return self._error(403, "Sólo el administrador puede traer la copia de Drive.")
        if not self.drive.conectado():
            return self._error(400, "Drive no está conectado.")
        base = self.drive.leer_base()
        if not base:
            return self._error(404, "No hay ninguna base en Drive para traer.")
        marca = self.almacen.guardar_base_local(base["db"], base.get("actualizado"))
        self.log_message("Base traída de Drive por pedido del administrador.")
        obras = base["db"].get("obras") if isinstance(base["db"], dict) else None
        self._json(200, {"actualizado": marca, "obras": len(obras) if isinstance(obras, list) else None})

    def _respaldo_pagina(self, metodo: str) -> None:
        if not self._exigir_sesion():
            return
        cuerpo = PAGINA_RESPALDO.encode("utf-8")
        self.send_response(200)
        self._cabeceras("text/html; charset=utf-8", len(cuerpo), {"Cache-Control": "no-store"})
        self.end_headers()
        if metodo != "HEAD":
            self.wfile.write(cuerpo)

    # --- archivos -----------------------------------------------------------
    def _archivos_post(self) -> None:
        usuario = self._exigir_sesion()
        if not usuario:
            return
        nombre = self.headers.get("x-nombre") or "documento.pdf"
        nombre = urllib.parse.unquote(nombre).strip() or "documento.pdf"
        tipo = (self.headers.get("content-type") or "application/pdf").split(";")[0].strip()
        datos = self._cuerpo(MAX_ARCHIVO)
        if not datos:
            return self._error(400, "El archivo llegó vacío.")
        registro = self.almacen.guardar_archivo(datos, nombre, tipo, usuario.get("nombre", ""))
        if self.drive.conectado():
            try:
                self.drive.subir_adjunto(datos, nombre, tipo)
            except ErrorDrive as error:
                self.log_message("No se pudo dejar copia del adjunto en Drive: %s", error)
        url = f"{self.config.origen}/api/archivos/{registro['id']}" if self.config.origen else f"/api/archivos/{registro['id']}"
        self._json(200, {"id": registro["id"], "nombre": registro["nombre"], "url": url})

    def _archivos_get(self, identificador: str) -> None:
        if not self._exigir_sesion():
            return
        registro = self.almacen.archivo(identificador)
        if not registro:
            return self._error(404, "No está ese archivo.")
        ruta = self.almacen.ruta_archivo(identificador)
        if not ruta.exists():
            return self._error(404, "El archivo ya no está en el servidor.")
        nombre = urllib.parse.quote(registro.get("nombre", "documento.pdf"))
        self._bytes(
            200,
            ruta.read_bytes(),
            registro.get("tipo") or "application/octet-stream",
            {"Content-Disposition": f'inline; filename="{nombre}"', "Cache-Control": "private, max-age=600"},
        )

    # --- drive --------------------------------------------------------------
    def _drive_iniciar(self, consulta: dict) -> None:
        if not self.config.drive_listo:
            return self._error(
                503,
                "Faltan GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET en el servidor: sin eso no se puede conectar Drive.",
            )
        estado = secrets.token_urlsafe(16)
        self.server.estados[estado] = time.time()
        self.server.estados = {k: v for k, v in self.server.estados.items() if time.time() - v < 900}
        self.send_response(302)
        self.send_header("Location", self.drive.url_autorizacion(estado))
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _drive_callback(self, consulta: dict) -> None:
        def volver(parametros: str) -> None:
            self.send_response(302)
            self.send_header("Location", f"/?{parametros}")
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        if consulta.get("error"):
            return volver(
                urllib.parse.urlencode({"drive": "error", "motivo": consulta.get("error", [""])[0]})
            )
        estado = (consulta.get("state") or [""])[0]
        if not estado or estado not in self.server.estados:
            return volver(urllib.parse.urlencode({"drive": "error", "motivo": "La autorización venció. Probá de nuevo."}))
        self.server.estados.pop(estado, None)
        codigo = (consulta.get("code") or [""])[0]
        if not codigo:
            return volver(urllib.parse.urlencode({"drive": "error", "motivo": "Google no devolvió el código."}))
        try:
            resultado = self.drive.canjear(codigo)
        except ErrorDrive as error:
            return volver(urllib.parse.urlencode({"drive": "error", "motivo": str(error)[:200]}))
        if self.almacen.base_local():
            try:
                base = self.almacen.base_local()
                if not self.drive.leer_base():
                    self.drive.guardar_base(base["db"], base.get("actualizado", ahora_iso()))
            except ErrorDrive as error:
                self.log_message("No se pudo subir la copia local al conectar Drive: %s", error)
        volver(urllib.parse.urlencode({"drive": "ok", "cuenta": resultado.get("cuenta", "")}))

    def _drive_prueba(self, metodo: str) -> None:
        if not self._exigir_sesion():
            return
        if metodo != "POST":
            return self._error(405, "Método no permitido.")
        if not self.drive.conectado():
            return self._error(400, "Drive no está conectado.")
        base = self.almacen.base_local()
        marca = base.get("actualizado", ahora_iso()) if base else ahora_iso()
        url = self.drive.guardar_base(base["db"] if base else {"obras": [], "personal": [], "archivos": []}, marca)
        self._json(200, {"carpeta": self.config.carpeta, "url": url})

    def _drive_desconectar(self, metodo: str) -> None:
        if not self._exigir_sesion():
            return
        if metodo != "POST":
            return self._error(405, "Método no permitido.")
        self.almacen.olvidar_drive()
        self._json(200, {"ok": True})

    # --- estáticos ----------------------------------------------------------
    def _estatico(self, ruta: str, metodo: str) -> None:
        relativa = ruta.lstrip("/") or "index.html"
        if any(parte.startswith(".") for parte in relativa.split("/")):
            return self._error(404, "No existe.")
        destino = (PUBLICO / relativa).resolve()
        if PUBLICO.resolve() not in destino.parents and destino != PUBLICO.resolve():
            return self._error(404, "No existe.")
        if destino.is_dir():
            destino = destino / "index.html"
        if not destino.is_file():
            if "." in relativa.rsplit("/", 1)[-1]:
                return self._error(404, "No existe.")
            destino = PUBLICO / "index.html"
            if not destino.is_file():
                return self._error(500, "Falta public/index.html en el servidor.")
        tipo = mimetypes.guess_type(destino.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "application/json", "image/svg+xml"):
            if tipo.startswith("text/") or tipo == "application/json":
                tipo += "; charset=utf-8"
        cache = "no-store" if destino.name in ("index.html", "sw.js", "manifest.webmanifest") else "public, max-age=31536000, immutable"
        if destino.name in (
            "favicon-rojo.svg",
            "apple-touch-icon-rojo.png",
            "icon-192-rojo.png",
            "icon-512-rojo.png",
            "icon-maskable-512-rojo.png",
        ):
            cache = "public, max-age=86400"
        cuerpo = destino.read_bytes()
        self.send_response(200)
        self._cabeceras(tipo, len(cuerpo), {"Cache-Control": cache})
        self.end_headers()
        if metodo != "HEAD":
            self.wfile.write(cuerpo)


# --------------------------------------------------------------------------- #
# Arranque
# --------------------------------------------------------------------------- #


def crear_servidor(config: Config | None = None, direccion: tuple[str, int] | None = None) -> Servidor:
    config = config or Config()
    config.asegurar()
    return Servidor(direccion or (config.host, config.puerto), Manejador, config)


def main() -> None:  # pragma: no cover - lo arranca systemd
    config = Config()
    servidor = crear_servidor(config)
    print(f"Gestión de Obras escuchando en http://{config.host}:{config.puerto}", flush=True)
    print(f"Origen público: {config.origen or '(sin configurar)'}", flush=True)
    print(f"Datos en: {config.datos}", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()


if __name__ == "__main__":  # pragma: no cover
    main()
