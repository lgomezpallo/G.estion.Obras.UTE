"""El Router grande no debe recibir datos antes de validación explícita."""
import os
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
    assert observed["trust_env"] is False
    assert observed["follow_redirects"] is False
    assert observed["json"]["application_name"] == "go-ute"
    assert observed["json"]["required_capabilities"] == ["chat"]
    assert observed["json"]["decompose"] is False


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500, 503])
def test_router_rejects_non_200_without_fallback(monkeypatch, status):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    calls = []
    class Reply:
        status_code = status
        def json(self):
            raise AssertionError("No se debe interpretar un error como respuesta")
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: (calls.append(1), Reply())[1])
    with pytest.raises(router.RouterUnavailable, match="router_http_" + str(status)):
        router.answer([{"role": "user", "content": "Prueba sin cambios"}])
    assert calls == [1]


@pytest.mark.parametrize("payload", [
    {"ok": False, "text": "Respuesta no autorizada"},
    {"ok": True, "text": ""},
    {"ok": True, "text": "   "},
    {"ok": True, "text": None},
    {"ok": True},
])
def test_router_rejects_invalid_response(monkeypatch, payload):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    class Reply:
        status_code = 200
        def json(self):
            return payload
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: Reply())
    with pytest.raises(router.RouterUnavailable, match="router_invalid_response"):
        router.answer([{"role": "user", "content": "Prueba"}])


def test_router_rejects_missing_token_without_network(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.delenv("GO_ROUTER_TOKEN", raising=False)
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("No HTTP")))
    with pytest.raises(router.RouterUnavailable, match="router_not_configured"):
        router.answer([{"role": "user", "content": "Prueba"}])


def test_router_connection_error_fails_closed(monkeypatch):
    import httpx
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    def connection_refused(*args, **kwargs):
        raise httpx.ConnectError("connection refused")
    monkeypatch.setattr(router.httpx, "post", connection_refused)
    with pytest.raises(router.RouterUnavailable, match="router_unavailable"):
        router.answer([{"role": "user", "content": "Prueba"}])


@pytest.mark.parametrize("unsafe_url", [
    "https://example.org/router",
    "http://127.0.0.1:9999",
    "http://localhost:8010@untrusted.example",
])
def test_router_never_sends_bearer_outside_authorized_loopback(monkeypatch, unsafe_url):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", unsafe_url)
    def forbidden(*args, **kwargs):
        raise AssertionError("La credencial no debe salir por HTTP")
    monkeypatch.setattr(router.httpx, "post", forbidden)
    with pytest.raises(router.RouterUnavailable, match="router_not_configured"):
        router.answer([{"role": "user", "content": "Prueba sin red"}])


@pytest.mark.parametrize("payload", [
    None, [], ["texto"], "texto", 42, {"ok": 1, "text": "No es booleano"},
])
def test_router_rejects_non_object_or_ambiguous_success_without_500(monkeypatch, payload):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "1")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "dummy-for-test")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    class Reply:
        status_code = 200
        def json(self):
            return payload
    monkeypatch.setattr(router.httpx, "post", lambda *args, **kwargs: Reply())
    with pytest.raises(router.RouterUnavailable, match="router_invalid_response"):
        router.answer([{"role": "user", "content": "Prueba simulada"}])


def test_probe_contract_uses_invalid_payload_even_when_chat_disabled(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_ENABLED", "0")
    monkeypatch.setenv("GO_ROUTER_TOKEN", "test-private-bearer")
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    calls = []
    class Reply:
        def __init__(self, status_code):
            self.status_code = status_code
    class Client:
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False
            assert kwargs["trust_env"] is False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def post(self, url, **kwargs):
            calls.append((url, kwargs))
            return Reply(422 if "Authorization" in kwargs.get("headers", {}) else 401)
    monkeypatch.setattr(router.httpx, "Client", Client)
    result = router.probe_contract()
    assert result == {"status": "verified", "anonymous_http": 401, "authorized_http": 422}
    assert len(calls) == 2
    assert all(url == "http://127.0.0.1:8010/route" for url, _ in calls)
    assert all(kwargs["json"] == {} for _, kwargs in calls)
    assert "test-private-bearer" not in str(result)
    assert os.environ["GO_ROUTER_ENABLED"] == "0"


@pytest.mark.parametrize("url", ["https://example.org", "http://127.0.0.1:9999", "http://localhost:8010@evil.test"])
def test_probe_never_sends_token_to_external_address(monkeypatch, url):
    monkeypatch.setenv("GO_ROUTER_URL", url)
    monkeypatch.setenv("GO_ROUTER_TOKEN", "test-private-bearer")
    monkeypatch.setattr(router.httpx, "Client", lambda **kwargs: (_ for _ in ()).throw(AssertionError("No HTTP")))
    assert router.probe_contract() == {"status": "unsafe_target"}


def test_probe_requires_token_and_does_not_enable_chat(monkeypatch):
    monkeypatch.setenv("GO_ROUTER_URL", "http://127.0.0.1:8010")
    monkeypatch.delenv("GO_ROUTER_TOKEN", raising=False)
    monkeypatch.delenv("GO_ROUTER_ENABLED", raising=False)
    monkeypatch.setattr(router.httpx, "Client", lambda **kwargs: (_ for _ in ()).throw(AssertionError("No HTTP")))
    assert router.probe_contract() == {"status": "missing_token"}
