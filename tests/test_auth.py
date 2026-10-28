import pytest
from fastapi import HTTPException
from go_ute.auth import new_session, require_operator

def test_signed_cookie_bound_to_owner(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    cookie=new_session("owner")
    assert require_operator(cookie)=="owner"
    prefix, signature = cookie.rsplit(".", 1)
    altered = ("A" if signature[0] != "A" else "B") + signature[1:]
    with pytest.raises(HTTPException):
        require_operator(prefix + "." + altered)

def test_session_rejected_after_secret_rotation(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    cookie=new_session("owner")
    monkeypatch.setenv("GO_SESSION_SECRET","t"*64)
    with pytest.raises(HTTPException):
        require_operator(cookie)

def test_non_owner_rejected(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    with pytest.raises(HTTPException):
        require_operator(new_session("another-subject"))

def test_no_session():
    with pytest.raises(HTTPException):
        require_operator(None)

def test_malformed_base64_session_is_unauthorized(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET", "s" * 64)
    with pytest.raises(HTTPException) as exc:
        require_operator("123.b3duZXI.A")
    assert exc.value.status_code == 401


def test_malformed_cookie_over_http_returns_401(monkeypatch):
    from fastapi.testclient import TestClient
    from go_ute.app import app

    monkeypatch.setenv("GO_SESSION_SECRET", "s" * 64)
    response = TestClient(app).get("/api/session", cookies={"go_session": "123.b3duZXI.A"})
    assert response.status_code == 401
