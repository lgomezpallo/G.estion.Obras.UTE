"""Pruebas aisladas de WebAuthn: sin llaves reales ni llamadas externas."""
import base64
import hashlib
import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from go_ute.auth import new_session, require_operator
from go_ute import passkeys


def _b64(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def test_passkey_session_only_owner(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET", "x" * 64)
    assert require_operator(new_session("owner")) == "owner"
    with pytest.raises(HTTPException):
        require_operator(new_session("another-user"))


def test_webapp_no_google_button():
    from go_ute.web import HTML
    assert "Ingresar con huella" in HTML
    assert "Registrar este teléfono" in HTML
    assert "accounts.google.com/gsi/client" not in HTML


@pytest.mark.parametrize("origin", ["", "http://go.example", "https://go.example/path",
    "https://go.example/?x=1", "https://user:pass@go.example", "https://go.example:444"])
def test_webauthn_rejects_invalid_origin(monkeypatch, origin):
    monkeypatch.setenv("GO_PUBLIC_ORIGIN", origin)
    with pytest.raises(HTTPException):
        passkeys._origin()


def test_webauthn_accepts_valid_origin(monkeypatch):
    monkeypatch.setenv("GO_PUBLIC_ORIGIN", "https://go.example/")
    assert passkeys._origin() == "https://go.example"


class FakeConn:
    def __init__(self, challenge, raw_id, found=True):
        self.challenge = challenge
        self.raw_id = raw_id
        self.found = found
        self.operations = []
        self.result = None

    def execute(self, sql, params=None):
        self.operations.append((sql, params))
        if "FROM go_auth_credentials" in sql:
            self.result = (b"public-key", 4) if params == (self.raw_id,) else None
        elif "FROM go_auth_challenges" in sql:
            self.result = (self.challenge,) if self.found else None
        else:
            self.result = None
        return self

    def fetchone(self):
        return self.result


def test_login_verifies_challenge_origin_and_counter(monkeypatch):
    challenge = b"c" * 32
    credential_id = b"id-123"
    credential = {
        "id": _b64(credential_id), "rawId": _b64(credential_id), "type": "public-key",
        "response": {"clientDataJSON": _b64(json.dumps({"challenge": _b64(challenge)}).encode())}
    }
    conn = FakeConn(challenge, credential_id)

    @contextmanager
    def fake_db():
        yield conn

    monkeypatch.setattr(passkeys, "_db", fake_db)
    monkeypatch.setenv("GO_PUBLIC_ORIGIN", "https://go.example")
    observed = {}

    def verify(**kwargs):
        observed.update(kwargs)
        return SimpleNamespace(new_sign_count=5)

    monkeypatch.setattr(passkeys, "verify_authentication_response", verify)
    assert passkeys.authentication_finish(credential) is True
    assert observed["credential"] == credential
    assert observed["expected_challenge"] == challenge
    assert observed["expected_origin"] == "https://go.example"
    assert observed["expected_rp_id"] == "go.example"
    assert observed["require_user_verification"] is True
    assert observed["credential_current_sign_count"] == 4
    assert any("UPDATE go_auth_credentials" in sql and params[0] == 5 for sql, params in conn.operations)
    assert any("DELETE FROM go_auth_challenges" in sql for sql, _ in conn.operations)


def test_login_rejects_expired_or_replayed_challenge(monkeypatch):
    challenge = b"c" * 32
    credential_id = b"id-123"
    conn = FakeConn(challenge, credential_id, found=False)

    @contextmanager
    def fake_db():
        yield conn

    monkeypatch.setattr(passkeys, "_db", fake_db)
    monkeypatch.setenv("GO_PUBLIC_ORIGIN", "https://go.example")
    credential = {
        "rawId": _b64(credential_id),
        "response": {"clientDataJSON": _b64(json.dumps({"challenge": _b64(challenge)}).encode())}
    }
    with pytest.raises(HTTPException) as exc:
        passkeys.authentication_finish(credential)
    assert exc.value.status_code == 401
    assert not any("UPDATE go_auth_credentials" in sql for sql, _ in conn.operations)


def test_registration_options_use_real_webauthn_library(monkeypatch):
    """Contrato py-webauthn real: desafío, dominio y verificación obligatoria."""
    class RegisterConn:
        def __init__(self):
            self.operations = []
        def execute(self, sql, params=None):
            self.operations.append((sql, params))
            return self
        def __iter__(self):
            return iter([])
    conn = RegisterConn()

    @contextmanager
    def fake_db():
        yield conn

    monkeypatch.setattr(passkeys, "_db", fake_db)
    monkeypatch.setattr(passkeys, "bootstrap_allowed", lambda _conn, _code: True)
    monkeypatch.setenv("GO_PUBLIC_ORIGIN", "https://go.example")
    opts = passkeys.register_options("temporary-code-for-test-only-123456789")
    assert opts["rp"]["id"] == "go.example"
    assert opts["authenticatorSelection"]["userVerification"] == "required"
    assert opts["authenticatorSelection"]["residentKey"] == "required"
    assert len(passkeys._bytes(opts["challenge"])) == 32
    assert any("INSERT INTO go_auth_challenges" in sql for sql, _ in conn.operations)
