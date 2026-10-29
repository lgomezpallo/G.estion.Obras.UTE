"""Clasificación local de PDFs: sin Router, sin inferencia paga, sin asociación tácita."""
from contextlib import contextmanager
import json
import uuid

from fastapi.testclient import TestClient
from go_ute import attachments, db, router
from go_ute.app import app
from go_ute.auth import require_operator, verify_origin
from go_ute.document_analysis import analyze


def _fake_pdf(monkeypatch, *texts):
    import pypdf
    class Page:
        def __init__(self, text): self.text = text
        def extract_text(self): return self.text
    class Reader:
        is_encrypted = False
        def __init__(self, stream, strict=False):
            assert stream.read(5) == b"%PDF-"
            self.pages = [Page(t) for t in texts]
    monkeypatch.setattr(pypdf, "PdfReader", Reader)


def test_pdf_classifies_memoria_with_page_provenance(monkeypatch):
    _fake_pdf(monkeypatch, "MEMORIA DESCRIPTIVA\nUbicación: Av. Rivadavia y Rodríguez Peña\nPresupuesto: 1093")
    result = analyze(b"%PDF-1.7", "pdf")
    assert result["tipo"] == "memoria_descriptiva"
    assert result["campos"]["presupuesto"] == {
        "valor": "1093", "pagina": 1, "estado": "propuesto"}
    assert "rivadavia" in result["campos"]["direccion"]["valor"]
    assert result["version"] == 1


def test_pdf_classifies_permit_and_budget_independently(monkeypatch):
    _fake_pdf(monkeypatch, "PERMISO DE APERTURA\nPermiso Nro: A-12345\n", "Pto 1093")
    result = analyze(b"%PDF-1.7", "pdf")
    assert result["tipo"] == "permiso"
    assert result["campos"]["presupuesto"]["pagina"] == 2
    assert result["campos"]["numero_permiso"]["valor"] == "a-12345"


def test_conflicting_budgets_are_not_suggested(monkeypatch):
    _fake_pdf(monkeypatch, "MEMORIA DESCRIPTIVA\nPresupuesto: 1093\nPresupuesto: 1190")
    result = analyze(b"%PDF-1.7", "pdf")
    assert "presupuesto" not in result["campos"]
    assert any("contradictorios" in note for note in result["advertencias"])


def test_scanned_images_are_not_classified_by_filename():
    result = analyze(b"\x89PNG\r\n\x1a\n", "png")
    assert result["tipo"] == "sin_clasificar"
    assert result["metodo"] == "imagen_sin_ocr"
    assert result["campos"] == {}


def test_stage_persists_original_and_provisional_analysis_without_router(monkeypatch):
    _fake_pdf(monkeypatch, "MEMORIA DESCRIPTIVA\nPresupuesto: 1093")
    statements = []
    class Conn:
        def execute(self, sql, params): statements.append((sql, params))
    @contextmanager
    def connection():
        yield Conn()
    monkeypatch.setattr(db, "connection", connection)
    monkeypatch.setattr(router, "answer", lambda *a: (_ for _ in ()).throw(AssertionError("No Router")))
    result = attachments.stage(b"%PDF-1.7", "memoria.pdf")
    assert uuid.UUID(result["id"])
    assert result["analisis"]["tipo"] == "memoria_descriptiva"
    assert len(statements) == 1
    sql, params = statements[0]
    assert "analisis" in sql and "::jsonb" in sql
    assert params[-1] == b"%PDF-1.7"
    assert json.loads(params[-2])["campos"]["presupuesto"]["valor"] == "1093"


def test_upload_only_proposes_and_does_not_link_work(monkeypatch):
    monkeypatch.setattr(attachments, "stage", lambda *a: {
        "id": str(uuid.uuid4()), "nombre": "memoria.pdf", "formato": "pdf",
        "analisis": {"tipo": "memoria_descriptiva",
                     "campos": {"presupuesto": {"valor": "1093", "pagina": 1}}}
    })
    app.dependency_overrides[require_operator] = lambda: True
    app.dependency_overrides[verify_origin] = lambda: True
    try:
        r = TestClient(app).post("/api/attachments",
                                 content=b"%PDF-1.7",
                                 headers={"X-GO-Filename": "memoria.pdf"})
        assert r.status_code == 200
        assert r.json()["phase"] == "attachment_pending"
        assert "sin verificar asociación" in r.json()["reply"]
        assert r.json()["analisis"]["campos"]["presupuesto"]["valor"] == "1093"
    finally:
        app.dependency_overrides.clear()
