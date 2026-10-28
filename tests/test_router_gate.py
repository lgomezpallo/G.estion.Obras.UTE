"""El Router grande no debe recibir datos antes de validación explícita."""
import pytest
from go_ute import router

def test_router_fails_closed_by_default(monkeypatch):
    monkeypatch.delenv("GO_ROUTER_ENABLED", raising=False)
    monkeypatch.setenv("GO_ROUTER_TOKEN", "configured-but-not-approved")
    def forbidden(*args, **kwargs):
        raise AssertionError("No debe haber ninguna solicitud HTTP")
    monkeypatch.setattr(router.httpx, "post", forbidden)
    with pytest.raises(router.RouterUnavailable, match="pending_validation"):
        router.answer([{"role": "user", "content": "obra 1190"}])

def test_router_mock_when_explicitly_enabled(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    observed = {}
    class Reply:
        status_code = 200
        def json(self):
            return {"ok": True, "text": "Respuesta simulada"}
    def fake_post(url, **kwargs):
        observed.update({"url": url, **kwargs})
        return Reply()
    monkeypatch.setattr(router.httpx, "post", fake_post)
    assert router.answer([{"role": "user", "content": "Estado de obra"}]) == "Respuesta simulada"
    assert observed["url"] == "http://127.0.0.1:8010/route"
    assert observed["json"]["application_name"] == "go-ute"
    assert observed["json"]["required_capabilities"] == ["chat"]
