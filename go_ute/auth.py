"""Sesión independiente de G.O.; contraseña PBKDF2 y cookie firmada, sin token en JS."""
import base64
import hashlib
import hmac
import os
import secrets
import time
from fastapi import Cookie, Header, HTTPException

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

def make_password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)
    return "pbkdf2_sha256:600000:" + _b64(salt) + ":" + _b64(digest)

def verify_password(password: str, encoded: str) -> bool:
    try:
        algo, count, salt, digest = encoded.split(":")
        if algo != "pbkdf2_sha256" or int(count) < 600_000:
            return False
        raw_salt = base64.urlsafe_b64decode(salt + "=" * (-len(salt) % 4))
        expected = base64.urlsafe_b64decode(digest + "=" * (-len(digest) % 4))
        calculated = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), raw_salt, int(count))
        return hmac.compare_digest(calculated, expected)
    except (ValueError, TypeError, KeyError):
        return False

def _secret() -> bytes:
    secret = os.getenv("GO_SESSION_SECRET", "")
    if len(secret) < 48:
        raise HTTPException(503, "Sesiones sin configurar")
    return secret.encode("utf-8")

def new_session(subject: str) -> str:
    """Cookie autenticada ligada al Google sub; no aceptar sesiones anónimas."""
    if not subject or len(subject) > 256:
        raise HTTPException(401, "Identidad inválida")
    stamp = str(int(time.time()))
    payload = _b64(subject.encode("utf-8"))
    signed = f"go-ute:v2:{stamp}:{payload}"
    signature = hmac.new(_secret(), signed.encode("utf-8"), hashlib.sha256).digest()
    return stamp + "." + payload + "." + _b64(signature)

def require_operator(go_session: str | None = Cookie(default=None)):
    if not go_session:
        raise HTTPException(401, "Iniciá sesión con Google")
    try:
        stamp, payload, signature = go_session.split(".", 2)
        issued = int(stamp)
        now = int(time.time())
        if issued > now + 60 or now - issued > 8 * 3600:
            raise ValueError("sesión vencida")
        signed = f"go-ute:v2:{stamp}:{payload}"
        expected = hmac.new(_secret(), signed.encode("utf-8"), hashlib.sha256).digest()
        supplied = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if not hmac.compare_digest(supplied, expected):
            raise ValueError("firma inválida")
        subject = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8")
        allowed = {x.strip() for x in os.getenv("GO_ALLOWED_GOOGLE_SUBS", "").split(",") if x.strip()}
        if not subject or subject not in allowed:
            raise ValueError("cuenta no autorizada")
    except (ValueError, TypeError, UnicodeDecodeError):
        raise HTTPException(401, "Sesión inválida o vencida")
    return subject

def verify_origin(origin: str | None = Header(default=None)):
    expected = os.getenv("GO_PUBLIC_ORIGIN", "").rstrip("/")
    if not expected or not expected.startswith("https://"):
        raise HTTPException(503, "Origen HTTPS sin configurar")
    if origin != expected:
        raise HTTPException(403, "Origen no autorizado")
    return True
