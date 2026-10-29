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


def test_chat_end_to_end_with_simulated_router_no_database_writes(monkeypatch):
    from go_ute import db, router, flexible
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    monkeypatch.setattr(db, "propose", lambda *args: (_ for _ in ()).throw(AssertionError("No DB write")))
    observed = {}
    class Reply:
        status_code = 200
        def json(self):
            return {"ok": True, "text": "Puedo consultar obras y proponer novedades."}
    def simulated_route(url, **kwargs):
        observed.update({"url": url, **kwargs})
        return Reply()
    monkeypatch.setattr(router.httpx, "post", simulated_route)
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola, qué podés hacer?"})
        assert response.status_code == 200
        assert response.json()["phase"] == "conversation"
        assert "consultar obras" in response.json()["reply"]
        assert observed["url"] == "http://127.0.0.1:8010/route"
        assert "Hola, qué podés hacer?" in observed["json"]["task"]
        assert observed["json"]["required_capabilities"] == ["chat"]
        assert observed["json"]["decompose"] is False
    finally:
        app.dependency_overrides.clear()


def test_chat_invalid_router_reply_is_safe_failure(monkeypatch):
    from go_ute import router, flexible
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    class Reply:
        status_code = 200
        def json(self):
            return ["not a valid Router envelope"]
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: Reply())
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola"})
        assert response.status_code == 200
        assert response.json()["phase"] == "router_unavailable"
        assert "No se modificaron datos" in response.json()["reply"]
    finally:
        app.dependency_overrides.clear()


def test_chat_router_disabled_reports_gate_without_network(monkeypatch):
    from go_ute import router
    monkeypatch.setenv("GO_ROUTER_ENABLED", "0")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "test-only-placeholder")
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No network when disabled")))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola, qué podés hacer?"})
        assert response.status_code == 200
        assert response.json()["phase"] == "router_disabled"
        assert "No se modificaron datos" in response.json()["reply"]
    finally:
        app.dependency_overrides.clear()



def test_decision_postgresql_failure_is_retryable_without_500(monkeypatch):
    from go_ute import db
    def unavailable(*args, **kwargs):
        raise RuntimeError("database unavailable")
    monkeypatch.setattr(db, "decide", unavailable)
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/proposals/decision", json={
            "proposal_id": "00000000-0000-4000-8000-000000000001",
            "confirm": True,
        })
        assert response.status_code == 200
        assert response.json()["phase"] == "database_unavailable"
        assert "PostgreSQL" in response.json()["reply"]
    finally:
        app.dependency_overrides.clear()



def test_chat_router_auth_rejection_is_diagnosable_without_leaking_token(monkeypatch, caplog):
    from go_ute import router, flexible
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "test-secret-must-never-be-logged")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    class Reply:
        status_code = 401
        def json(self):
            raise AssertionError("Do not parse unauthorized response")
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: Reply())
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        with caplog.at_level("WARNING"):
            response = client.post("/api/chat", json={"message": "Hola"})
        assert response.status_code == 200
        assert response.json()["phase"] == "router_unavailable"
        assert "autenticación" in response.json()["reply"]
        assert "GO_ROUTER_FAILURE reason=router_http_401" in caplog.text
        assert "test-secret-must-never-be-logged" not in caplog.text
    finally:
        app.dependency_overrides.clear()


def test_chat_router_contract_rejection_is_diagnosable(monkeypatch):
    from go_ute import router, flexible
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    class Reply:
        status_code = 422
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: Reply())
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola"})
        assert response.status_code == 200
        assert response.json()["phase"] == "router_unavailable"
        assert "formato" in response.json()["reply"]
    finally:
        app.dependency_overrides.clear()


def test_chat_work_registration_requires_explicit_confirmation(monkeypatch):
    from go_ute import db, router
    captured = []
    monkeypatch.setenv("GO_ROUTER_ENABLED", "0")
    monkeypatch.setattr(db, "propose", lambda candidate: (captured.append(candidate), "draft-test-id")[1])
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No Router request")))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Registrá la obra 1190 en Alsina 354"})
        assert response.status_code == 200
        assert response.json()["phase"] == "pending"
        assert response.json()["proposal_id"] == "draft-test-id"
        assert "todavía no fue registrada" in response.json()["reply"]
        assert captured[0]["tipo"] == "alta_obra"
        assert captured[0]["descripcion"] == "Alsina 354"
    finally:
        app.dependency_overrides.clear()
