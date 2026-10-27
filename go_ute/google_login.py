"""Google ID token: validar firma, emisor, audiencia y cuenta autorizada."""
import os
from fastapi import HTTPException

def verify_google_identity(token: str) -> dict:
    client_id = os.getenv("GO_GOOGLE_CLIENT_ID", "").strip()
    allowed = {x.strip() for x in os.getenv("GO_ALLOWED_GOOGLE_SUBS", "").split(",") if x.strip()}
    if not client_id or not allowed:
        raise HTTPException(503, "Google no está configurado para G.O.")
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests
        claims = id_token.verify_oauth2_token(token, requests.Request(), client_id)
    except Exception:
        raise HTTPException(401, "No se pudo verificar la identidad con Google")
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise HTTPException(401, "Emisor de identidad inválido")
    if claims.get("sub") not in allowed:
        raise HTTPException(403, "Esta cuenta de Google no está habilitada para G.O.")
    if claims.get("email_verified") is not True:
        raise HTTPException(403, "Cuenta de Google sin correo verificado")
    return {"sub": claims["sub"], "email": claims.get("email", "")}
