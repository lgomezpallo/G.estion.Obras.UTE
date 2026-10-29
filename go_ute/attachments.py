"""Recepción limitada de adjuntos, sin inferencia ni exposición pública de archivos.

Los bytes se guardan en PostgreSQL como borrador hasta una confirmación explícita.
No se interpreta contenido ni se infiere una obra a partir del nombre del archivo.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from urllib.parse import unquote

from . import db
from .document_analysis import analyze

MAX_BYTES = 5 * 1024 * 1024
_FORMATS = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpeg": "image/jpeg",
}


class InvalidAttachment(ValueError):
    pass


def clean_name(encoded: str | None) -> str:
    if not encoded or len(encoded) > 1024:
        raise InvalidAttachment("Nombre de archivo inválido.")
    name = unquote(encoded).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch not in "\r\n\t")
    name = name.strip(" .")
    if not name or len(name) > 180:
        raise InvalidAttachment("Nombre de archivo inválido.")
    return name


def classify(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    raise InvalidAttachment("Solo se aceptan PDF, PNG y JPG reconocidos por su firma.")


def stage(data: bytes, encoded_name: str | None) -> dict[str, str]:
    if not data or len(data) > MAX_BYTES:
        raise InvalidAttachment("El archivo debe tener entre 1 byte y 5 MB.")
    name = clean_name(encoded_name)
    kind = classify(data)
    identifier = uuid.uuid4()
    digest = hashlib.sha256(data).hexdigest()
    analysis = analyze(data, kind)
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO go_adjuntos (id,nombre,formato,tamano,sha256,analisis,contenido) "
            "VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s)",
            (identifier, name, kind, len(data), digest, json.dumps(analysis, ensure_ascii=False), data),
        )
    return {"id": str(identifier), "formato": kind, "nombre": name, "analisis": analysis}


def decide(identifier: str, confirm: bool, presupuesto: str | None = None) -> dict[str, str]:
    try:
        ref = uuid.UUID(identifier)
    except (ValueError, TypeError, AttributeError):
        raise InvalidAttachment("Identificador de adjunto inválido.")
    budget = (presupuesto or "").strip()
    if budget and not re.fullmatch(r"\d{3,6}", budget):
        raise InvalidAttachment("Número de presupuesto inválido.")
    with db.connection() as conn:
        row = conn.execute(
            "SELECT nombre,formato,estado FROM go_adjuntos WHERE id=%s FOR UPDATE",
            (ref,),
        ).fetchone()
        if not row:
            return {"phase": "attachment_missing", "reply": "No encuentro ese adjunto."}
        name, kind, state = row
        if state != "pendiente":
            return {"phase": "attachment_resolved", "reply": "El adjunto ya fue resuelto; no se duplicó."}
        if not confirm:
            conn.execute(
                "UPDATE go_adjuntos SET estado='descartado',contenido=NULL WHERE id=%s",
                (ref,),
            )
            return {"phase": "attachment_discarded", "reply": "Adjunto descartado; se eliminaron sus bytes."}
        if budget:
            exists = conn.execute(
                "SELECT EXISTS (SELECT 1 FROM obras WHERE presupuesto=%s)", (budget,)
            ).fetchone()[0]
            if not exists:
                return {
                    "phase": "attachment_association_missing",
                    "reply": "La obra indicada no existe. El archivo sigue pendiente de confirmación.",
                }
        conn.execute(
            "UPDATE go_adjuntos SET estado='confirmado',presupuesto=%s WHERE id=%s",
            (budget or None, ref),
        )
        suffix = f" asociado a obra {budget}" if budget else " sin asociar todavía a una obra"
        return {
            "phase": "attachment_saved",
            "reply": f"Adjunto {name} ({kind}) confirmado y guardado en PostgreSQL{suffix}.",
        }
