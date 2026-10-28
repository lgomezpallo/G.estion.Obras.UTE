"""Autenticación sin proveedores: passkeys WebAuthn y alta inicial con código de un solo uso."""
import base64
import hashlib
import os
import secrets
import time
from fastapi import HTTPException
from webauthn import (
    generate_registration_options, verify_registration_response,
    generate_authentication_options, verify_authentication_response,
    options_to_json,
)
from webauthn.helpers.structs import (
    UserVerificationRequirement, AuthenticatorSelectionCriteria,
    ResidentKeyRequirement,
)

def _origin():
    origin=os.getenv("GO_PUBLIC_ORIGIN","")
    if not origin.startswith("https://"):
        raise HTTPException(503,"Falta configurar HTTPS de G.O.")
    return origin.rstrip("/")

def _rp():
    from urllib.parse import urlparse
    host=urlparse(_origin()).hostname
    if not host:
        raise HTTPException(503,"Dominio de G.O. inválido")
    return host

def _db():
    import psycopg
    return psycopg.connect(os.environ["GO_DATABASE_URL"],connect_timeout=5)

def _bytes(value):
    return base64.urlsafe_b64decode(value+"="*(-len(value)%4))

def bootstrap_allowed(conn,code):
    if not isinstance(code,str) or len(code)<24:
        return False
    hashed=hashlib.sha256(code.encode()).hexdigest()
    row=conn.execute("SELECT secret_hash FROM go_auth_bootstrap WHERE id=1 AND used_at IS NULL FOR UPDATE").fetchone()
    return bool(row and secrets.compare_digest(row[0],hashed))

def register_options(code):
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor
    with _db() as conn:
        if not bootstrap_allowed(conn,code):
            raise HTTPException(403,"Código de activación inválido o ya utilizado")
        challenge=secrets.token_bytes(32)
        opts=generate_registration_options(
            rp_id=_rp(),rp_name="Gestión de Obras UTE",
            user_id=b"go-ute-owner",user_name="Propietario G.O.",
            user_display_name="Propietario G.O.",
            challenge=challenge,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.REQUIRED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(id=r[0])
                for r in conn.execute("SELECT credential_id FROM go_auth_credentials")
            ],
        )
        conn.execute("INSERT INTO go_auth_challenges (id,kind,challenge,expires_at) VALUES (%s,'register',%s,now()+interval '5 minutes')", (hashlib.sha256(challenge).hexdigest(),challenge))
        import json
        return json.loads(options_to_json(opts))

def register_finish(code,credential):
    from webauthn.helpers.structs import RegistrationCredential
    from pydantic import TypeAdapter
    # El servidor valida challenge y dominio, nunca confía en el navegador.
    with _db() as conn:
        if not bootstrap_allowed(conn,code):
            raise HTTPException(403,"Código de activación no válido")
        try:
            parsed=TypeAdapter(RegistrationCredential).validate_python(credential)
            client_data=_bytes(credential["response"]["clientDataJSON"])
            import json
            challenge=_bytes(json.loads(client_data)["challenge"])
            challenge_id=hashlib.sha256(challenge).hexdigest()
            row=conn.execute("SELECT challenge FROM go_auth_challenges WHERE id=%s AND kind='register' AND expires_at>now() FOR UPDATE",(challenge_id,)).fetchone()
            if not row: raise ValueError("challenge vencido")
            result=verify_registration_response(
                credential=parsed,expected_challenge=row[0],
                expected_rp_id=_rp(),expected_origin=_origin(),
                require_user_verification=True,
            )
        except Exception:
            raise HTTPException(401,"No se pudo verificar la passkey")
        conn.execute("INSERT INTO go_auth_credentials (credential_id,public_key,sign_count) VALUES (%s,%s,%s)",
                     (result.credential_id,result.credential_public_key,result.sign_count))
        conn.execute("DELETE FROM go_auth_challenges WHERE id=%s",(challenge_id,))
        conn.execute("UPDATE go_auth_bootstrap SET used_at=now() WHERE id=1 AND used_at IS NULL")
    return True

def authentication_options():
    with _db() as conn:
        from webauthn.helpers.structs import PublicKeyCredentialDescriptor
        creds=[PublicKeyCredentialDescriptor(id=r[0]) for r in conn.execute("SELECT credential_id FROM go_auth_credentials")]
        if not creds:
            raise HTTPException(503,"No hay dispositivos registrados")
        challenge=secrets.token_bytes(32)
        opts=generate_authentication_options(
            rp_id=_rp(),challenge=challenge,
            allow_credentials=creds,
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        conn.execute("INSERT INTO go_auth_challenges (id,kind,challenge,expires_at) VALUES (%s,'login',%s,now()+interval '5 minutes')",
                     (hashlib.sha256(challenge).hexdigest(),challenge))
        import json
        return json.loads(options_to_json(opts))

def authentication_finish(credential):
    from webauthn.helpers.structs import AuthenticationCredential
    from pydantic import TypeAdapter
    import json
    with _db() as conn:
        try:
            parsed=TypeAdapter(AuthenticationCredential).validate_python(credential)
            raw_id=_bytes(credential["rawId"])
            row=conn.execute("SELECT public_key,sign_count FROM go_auth_credentials WHERE credential_id=%s FOR UPDATE",(raw_id,)).fetchone()
            if not row: raise ValueError("credencial desconocida")
            challenge=_bytes(json.loads(_bytes(credential["response"]["clientDataJSON"]))["challenge"])
            challenge_id=hashlib.sha256(challenge).hexdigest()
            pending=conn.execute("SELECT challenge FROM go_auth_challenges WHERE id=%s AND kind='login' AND expires_at>now() FOR UPDATE",(challenge_id,)).fetchone()
            if not pending: raise ValueError("challenge vencido")
            result=verify_authentication_response(
                credential=parsed,expected_challenge=pending[0],
                expected_rp_id=_rp(),expected_origin=_origin(),
                credential_public_key=row[0],credential_current_sign_count=row[1],
                require_user_verification=True,
            )
        except Exception:
            raise HTTPException(401,"No se pudo verificar el acceso biométrico")
        conn.execute("UPDATE go_auth_credentials SET sign_count=%s,last_used_at=now() WHERE credential_id=%s",(result.new_sign_count,raw_id))
        conn.execute("DELETE FROM go_auth_challenges WHERE id=%s",(challenge_id,))
    return True
