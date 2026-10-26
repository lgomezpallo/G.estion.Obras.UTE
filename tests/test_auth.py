import time
import pytest
from fastapi import HTTPException
from go_ute.auth import make_password_hash, verify_password, new_session, require_operator

def test_hash_no_plaintext():
    h=make_password_hash("una clave muy larga")
    assert "una clave muy larga" not in h
    assert verify_password("una clave muy larga",h)
    assert not verify_password("incorrecta",h)

def test_signed_cookie(monkeypatch):
    monkeypatch.setenv("GO_SESSION_SECRET","s"*64)
    cookie=new_session()
    assert require_operator(cookie)
    with pytest.raises(HTTPException):
        require_operator(cookie[:-1]+"A")

def test_no_session():
    with pytest.raises(HTTPException):
        require_operator(None)
