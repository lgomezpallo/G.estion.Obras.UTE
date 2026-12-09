#!/usr/bin/env python3
"""Cambia el PIN de un usuario de la app en la VM (uso de emergencia).

Lo llama el workflow ``recuperar-acceso.yml``: recibe en
``/tmp/go-acceso.json`` un objeto ``{"nombre": "...", "pin": "1234"}``, busca
el usuario sin distinguir mayúsculas ni espacios de más, guarda el PIN con el
mismo formato scrypt que usa ``app/servidor.py`` y deja una copia de respaldo
de ``usuarios.json``.

También imprime los nombres dados de alta, para ver el nombre exacto.

Sólo biblioteca estándar. Se ejecuta con ``sudo`` en la VM.
"""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import pwd
import shutil
import secrets
import sys
import time
import unicodedata

DATOS = pathlib.Path(os.environ.get("GO_DATOS", "/var/lib/gestion-obras"))
USUARIOS = DATOS / "usuarios.json"
ENTRADA = pathlib.Path("/tmp/go-acceso.json")


def normalizar(texto: str) -> str:
    limpio = " ".join(str(texto or "").split()).casefold()
    return "".join(c for c in unicodedata.normalize("NFKD", limpio) if not unicodedata.combining(c))


def hash_pin(pin: str) -> dict:
    sal = secrets.token_bytes(16)
    derivada = hashlib.scrypt(pin.encode("utf-8"), salt=sal, n=16384, r=8, p=1, dklen=32)
    return {
        "algoritmo": "scrypt",
        "sal": sal.hex(),
        "hash": derivada.hex(),
        "n": 16384,
        "r": 8,
        "p": 1,
    }


def main() -> int:
    pedido = json.loads(ENTRADA.read_text(encoding="utf-8"))
    nombre = str(pedido.get("nombre") or "").strip()
    pin = str(pedido.get("pin") or "")

    datos = json.loads(USUARIOS.read_text(encoding="utf-8")) if USUARIOS.exists() else {"usuarios": []}
    usuarios = datos.get("usuarios", [])
    print("Usuarios dados de alta:", ", ".join(str(u.get("nombre")) for u in usuarios) or "(ninguno)")

    usuario = next((u for u in usuarios if normalizar(u.get("nombre")) == normalizar(nombre)), None)
    if usuario is None:
        print(f"::error::No hay ningún usuario llamado «{nombre}». Mirá la lista de arriba y repetí con el nombre exacto.")
        return 3
    if not (pin.isdigit() and 4 <= len(pin) <= 8):
        print("::error::El PIN tiene que ser de 4 a 8 números.")
        return 4

    usuario["pin"] = hash_pin(pin)
    usuario["activo"] = True

    if USUARIOS.exists():
        respaldo = USUARIOS.with_name(USUARIOS.name + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(USUARIOS, respaldo)
        print("Respaldo:", respaldo.name)

    temporal = USUARIOS.with_name(USUARIOS.name + ".tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(temporal, 0o600)
    try:
        dueno = pwd.getpwnam("obras")
        os.chown(temporal, dueno.pw_uid, dueno.pw_gid)
    except KeyError:
        pass
    os.replace(temporal, USUARIOS)
    print(f"PIN nuevo guardado para «{usuario.get('nombre')}». Ya podés entrar con ese PIN.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
