"""Acceso provisional de pruebas. No publicar sin autenticación robusta."""
import os
import secrets
from fastapi import Header, HTTPException

def require_operator(authorization: str | None = Header(default=None)):
    expected = os.getenv("GO_APP_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(503, "Acceso de G.O. sin configurar")
    prefix = "Bearer "
    submitted = authorization[len(prefix):] if authorization and authorization.startswith(prefix) else ""
    if not secrets.compare_digest(submitted, expected):
        raise HTTPException(401, "Credencial incorrecta", headers={"WWW-Authenticate": "Bearer"})
    return True
