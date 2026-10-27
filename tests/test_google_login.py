import pytest
from fastapi import HTTPException
from go_ute.google_login import verify_google_identity

def test_google_disabled_without_allowlist(monkeypatch):
    monkeypatch.setenv("GO_GOOGLE_CLIENT_ID","test-client")
    monkeypatch.delenv("GO_ALLOWED_GOOGLE_SUBS",raising=False)
    with pytest.raises(HTTPException) as e:
        verify_google_identity("not-a-real-token")
    assert e.value.status_code==503
