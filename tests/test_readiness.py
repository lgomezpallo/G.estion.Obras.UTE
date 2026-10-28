import os
from fastapi.testclient import TestClient
from go_ute.app import app
from go_ute.readiness import inspect_configuration
from go_ute.auth import require_operator

def test_no_apto_para_publicar(monkeypatch):
    monkeypatch.delenv("GO_SESSION_SECRET", raising=False)
    monkeypatch.delenv("GO_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("GO_PUBLIC_ORIGIN", raising=False)
    monkeypatch.setenv("GO_ROUTER_TOKEN", "router-configurado")
    monkeypatch.setenv("GO_DATABASE_URL", "postgresql://localhost/go_ute")
    result=inspect_configuration()
    assert result["production_auth_ready"] is False

def test_readiness_requiere_autorizacion():
    client=TestClient(app)
    assert client.get("/api/readiness").status_code in (401,503)

def test_readiness_no_finge_bd(monkeypatch):
    from go_ute import app as module
    module.app.dependency_overrides[require_operator] = lambda: True
    monkeypatch.setattr(module,"inspect_database", lambda: {"database_reachable":False,"tables_ready":False})
    try:
        response=TestClient(module.app).get("/api/readiness")
        assert response.status_code==200
        assert response.json()["ready"] is False
    finally:
        module.app.dependency_overrides.clear()


def test_readiness_does_not_approve_external_router(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "https://untrusted.example")
    assert inspect_configuration()["router_configured"] is False
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    assert inspect_configuration()["router_configured"] is True
