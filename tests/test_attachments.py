"""Adjuntos: tamaño, firma, autenticación, confirmación y ausencia de Router."""
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote
import uuid

import pytest
from fastapi.testclient import TestClient
from go_ute import attachments, db, router
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin

client = TestClient(app)


@pytest.mark.parametrize("payload,kind", [
    (b"%PDF-1.7\nhello", "pdf"),
    (b"\x89PNG\r\n\x1a\nbytes", "png"),
    (b"\xff\xd8\xffimage", "jpeg"),
])
def test_magic_signature_only(payload, kind):
    assert attachments.classify(payload) == kind


@pytest.mark.parametrize("payload", [b"", b"fake.pdf", b"<script>alert(1)</script>"])
def test_reject_unrecognized_or_empty(payload):
    with pytest.raises(attachments.InvalidAttachment):
        attachments.stage(payload, "archivo.pdf")


def test_reject_oversized_before_db(monkeypatch):
    monkeypatch.setattr(db, "connection", lambda: (_ for _ in ()).throw(AssertionError("No DB")))
    with pytest.raises(attachments.InvalidAttachment):
        attachments.stage(b"%PDF-" + b"x" * attachments.MAX_BYTES, "big.pdf")


def test_stage_uses_postgres_and_never_uses_router(monkeypatch):
    statements = []
    class Conn:
        def execute(self, sql, params):
            statements.append((sql, params))
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    monkeypatch.setattr(router, "answer", lambda *a: (_ for _ in ()).throw(AssertionError("No Router")))
    payload = b"%PDF-1.7\nno external processing"
    result = attachments.stage(payload, quote("../permiso.pdf"))
    assert result["nombre"] == "permiso.pdf"
    assert result["formato"] == "pdf"
    assert uuid.UUID(result["id"])
    assert len(statements) == 1
    assert "INSERT INTO go_adjuntos" in statements[0][0]
    assert statements[0][1][-1] == payload


def test_confirm_without_work_keeps_pending(monkeypatch):
    statements = []
    class Result:
        def __init__(self, row): self.row = row
        def fetchone(self): return self.row
    class Conn:
        def execute(self, sql, params):
            statements.append(sql)
            if "FROM go_adjuntos" in sql:
                return Result(("permiso.pdf", "pdf", "pendiente"))
            if "FROM obras" in sql:
                return Result((False,))
            return Result(None)
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    result = attachments.decide(str(uuid.uuid4()), True, "1190")
    assert result["phase"] == "attachment_association_missing"
    assert not any("UPDATE go_adjuntos" in sql for sql in statements)


def test_discard_erases_file_bytes(monkeypatch):
    statements = []
    class Result:
        def fetchone(self): return ("permiso.pdf", "pdf", "pendiente")
    class Conn:
        def execute(self, sql, params):
            statements.append(sql)
            return Result()
    @contextmanager
    def fake_connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", fake_connection)
    assert attachments.decide(str(uuid.uuid4()), False)["phase"] == "attachment_discarded"
    assert any("contenido=NULL" in sql for sql in statements)


def test_upload_without_session_is_denied():
    response = client.post(
        "/api/attachments", content=b"%PDF-1.7\n", headers={
            "Origin": "https://go-ute.duckdns.org", "X-GO-Filename": "permiso.pdf",
        },
    )
    assert response.status_code in (401, 503)


def test_upload_and_confirmation_are_authenticated_and_do_not_call_router(monkeypatch):
    monkeypatch.setattr(router, "answer", lambda *a: (_ for _ in ()).throw(AssertionError("No Router")))
    ref = str(uuid.uuid4())
    monkeypatch.setattr(attachments, "stage", lambda payload, name: {
        "id": ref, "formato": "pdf", "nombre": "permiso.pdf",
    })
    monkeypatch.setattr(attachments, "decide", lambda identifier, confirm, presupuesto: {
        "phase": "attachment_saved", "reply": "Guardado en PostgreSQL",
    })
    app.dependency_overrides[require_operator] = lambda: "owner"
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        result = client.post("/api/attachments", content=b"%PDF-1.7\n",
                             headers={"X-GO-Filename": "permiso.pdf"})
        assert result.status_code == 200
        assert result.json()["phase"] == "attachment_pending"
        assert result.json()["attachment_id"] == ref
        result = client.post("/api/attachments/decision",
                             json={"attachment_id": ref, "confirm": True})
        assert result.status_code == 200
        assert result.json()["phase"] == "attachment_saved"
    finally:
        app.dependency_overrides.clear()


def test_migration_is_idempotent_and_keeps_documents_private():
    sql = Path("migrations/003_attachments.sql").read_text()
    assert "CREATE TABLE IF NOT EXISTS go_adjuntos" in sql
    assert "contenido BYTEA" in sql
    assert "REFERENCES obras(presupuesto)" in sql
    assert "CREATE INDEX IF NOT EXISTS" in sql
