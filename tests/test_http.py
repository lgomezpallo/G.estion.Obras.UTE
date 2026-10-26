from fastapi.testclient import TestClient
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin

client=TestClient(app)

def test_health():
    assert client.get("/health").json()["service"]=="go-ute"

def test_interface():
    assert "Gestión de Obras UTE" in client.get("/").text

def test_protegido_sin_configuracion():
    assert client.post("/api/chat",json={"message":"hola"}).status_code in (401,503)

def test_nunca_afirma_guardado(monkeypatch):
    from go_ute import db
    monkeypatch.setattr(db,"propose",lambda candidate:"test-uuid")
    app.dependency_overrides[require_operator]=lambda: True
    app.dependency_overrides[verify_origin]=lambda: True
    try:
        data=client.post("/api/chat",json={"message":"Hoy excavaron en la obra 1184"}).json()
        assert data["phase"]=="pending"
        assert "Todavía no hay cambios" in data["reply"]
    finally:
        app.dependency_overrides.clear()

def test_nunca_inventa_historial(monkeypatch):
    from go_ute import db
    class BadConnection:
        def __enter__(self): raise RuntimeError("postgres unavailable")
        def __exit__(self,*args): pass
    monkeypatch.setattr(db,"connection",lambda:BadConnection())
    app.dependency_overrides[require_operator]=lambda: True
    app.dependency_overrides[verify_origin]=lambda: True
    try:
        data=client.post("/api/chat",json={"message":"Qué hicieron en la obra 1184?"}).json()
        assert data["phase"]=="database_unavailable"
    finally:
        app.dependency_overrides.clear()
