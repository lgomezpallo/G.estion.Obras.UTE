import pytest
from fastapi import HTTPException
from go_ute.auth import new_session,require_operator

def test_passkey_session_only_owner(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","x"*64)
    assert require_operator(new_session("owner"))=="owner"
    with pytest.raises(HTTPException):
        require_operator(new_session("another-user"))

def test_webapp_no_google_button():
    from go_ute.web import HTML
    assert "Ingresar con huella" in HTML
    assert "Registrar este teléfono" in HTML
    assert "accounts.google.com/gsi/client" not in HTML

def test_webauthn_requires_https(monkeypatch):
    from go_ute.passkeys import _origin
    monkeypatch.delenv("GO_PUBLIC_ORIGIN",raising=False)
    with pytest.raises(HTTPException):
        _origin()
