import pytest
from fastapi import HTTPException
from go_ute.auth import new_session, require_operator

def test_signed_cookie_bound_to_google_subject(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    monkeypatch.setenv("GO_ALLOWED_GOOGLE_SUBS","google-sub-123")
    cookie=new_session("google-sub-123")
    assert require_operator(cookie)=="google-sub-123"
    with pytest.raises(HTTPException):
        require_operator(cookie[:-1]+("A" if cookie[-1]!="A" else "B"))

def test_revoked_account_cannot_reuse_session(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    monkeypatch.setenv("GO_ALLOWED_GOOGLE_SUBS","google-sub-123")
    cookie=new_session("google-sub-123")
    monkeypatch.setenv("GO_ALLOWED_GOOGLE_SUBS","")
    with pytest.raises(HTTPException):
        require_operator(cookie)

def test_no_session():
    with pytest.raises(HTTPException):
        require_operator(None)
