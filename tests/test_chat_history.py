"""Chat history must be persistent but never treated as confirmed work."""
from contextlib import contextmanager

from fastapi.testclient import TestClient
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin
from go_ute import db, router, flexible

client = TestClient(app)


def test_chat_history_requires_passkey_session():
    assert client.get("/api/chat/history").status_code in (401, 503)


def test_chat_turn_saved_after_simulated_router_reply(monkeypatch):
    saved = []
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: "Respuesta simulada, sin proveedor")
    monkeypatch.setattr(db, "save_chat_turn", lambda *args: saved.append(args))
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola, G.O."})
        assert response.status_code == 200
        result = response.json()
        assert result["phase"] == "conversation"
        assert result["history_saved"] is True
        assert saved == [("Hola, G.O.", "Respuesta simulada, sin proveedor", "conversation", None, None)]
    finally:
        app.dependency_overrides.clear()


def test_history_write_failure_never_claims_persistence(monkeypatch, caplog):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setattr(flexible, "context", lambda message: "{}")
    monkeypatch.setattr(router, "answer", lambda messages: "Respuesta simulada")
    def failed_write(*args):
        raise RuntimeError("PRIVATE_DATABASE_DSN_MUST_NOT_APPEAR")
    monkeypatch.setattr(db, "save_chat_turn", failed_write)
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        response = client.post("/api/chat", json={"message": "Hola"})
        assert response.status_code == 200
        assert response.json()["history_saved"] is False
        assert "PRIVATE_DATABASE_DSN_MUST_NOT_APPEAR" not in caplog.text
    finally:
        app.dependency_overrides.clear()


def test_authenticated_history_is_returned_from_postgresql_adapter(monkeypatch):
    turns = [{"message": "Consulta", "reply": "Respuesta", "phase": "conversation",
              "proposal_id": None}]
    monkeypatch.setattr(db, "read_chat_turns", lambda: turns)
    app.dependency_overrides[require_operator] = lambda: True
    try:
        response = client.get("/api/chat/history")
        assert response.status_code == 200
        assert response.json()["turns"] == turns
    finally:
        app.dependency_overrides.clear()


def test_history_unavailable_is_not_fabricated(monkeypatch):
    def failed_read():
        raise RuntimeError("database offline")
    monkeypatch.setattr(db, "read_chat_turns", failed_read)
    app.dependency_overrides[require_operator] = lambda: True
    try:
        response = client.get("/api/chat/history")
        assert response.status_code == 503
        assert response.json() == {"phase": "database_unavailable", "turns": []}
    finally:
        app.dependency_overrides.clear()


def test_postgresql_adapter_uses_parameterized_insert(monkeypatch):
    calls = []
    class Conn:
        def execute(self, query, params):
            calls.append((query, params))
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    db.save_chat_turn("Mensaje", "Respuesta", "conversation")
    assert len(calls) == 1
    assert "INSERT INTO go_chat_turns" in calls[0][0]
    assert calls[0][1] == ("Mensaje", "Respuesta", "conversation", None, None)


def test_postgresql_adapter_returns_oldest_first(monkeypatch):
    class Conn:
        def execute(self, query, params):
            assert "ORDER BY created_at DESC,id DESC" in query
            assert params == (2,)
            return self
        def fetchall(self):
            return [
                ("Nuevo", "R2", "conversation", None, None),
                ("Anterior", "R1", "pending", None, None),
            ]
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    result = db.read_chat_turns(2)
    assert [x["message"] for x in result] == ["Anterior", "Nuevo"]
    assert [x["phase"] for x in result] == ["pending", "conversation"]

def test_flexible_pending_is_linked_to_its_own_proposal_not_legacy_fk(monkeypatch):
    import uuid
    ref = str(uuid.uuid4())
    captured = []
    monkeypatch.setattr(db, "save_chat_turn", lambda *args: captured.append(args))
    from go_ute.app import _record_chat
    result = _record_chat("Novedad de obra", {
        "reply": "Propuesta pendiente", "phase": "flexible_pending", "proposal_id": ref,
    })
    assert result["history_saved"] is True
    assert captured == [("Novedad de obra", "Propuesta pendiente", "flexible_pending", None, ref)]


def test_flexible_reference_survives_history_adapter(monkeypatch):
    import uuid
    ref = uuid.uuid4()
    class Conn:
        def execute(self, query, params):
            assert "flexible_proposal_id" in query
            return self
        def fetchall(self):
            return [("Novedad", "Confirmar", "flexible_pending", None, ref)]
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    assert db.read_chat_turns(1)[0]["flexible_proposal_id"] == str(ref)
