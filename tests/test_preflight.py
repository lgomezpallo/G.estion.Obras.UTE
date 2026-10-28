from go_ute.preflight import inspect_config

def test_preflight_missing():
    assert len(inspect_config({})) == 5

def test_preflight_rejects_remote_http():
    d={"GO_DATABASE_URL":"postgresql://a@localhost/go","GO_ROUTER_URL":"http://router.example:8010",
        "GO_ROUTER_TOKEN":"x","GO_SESSION_SECRET":"y"*48,"GO_GOOGLE_CLIENT_ID":"test-client","GO_ALLOWED_GOOGLE_SUBS":"test-sub","GO_PUBLIC_ORIGIN":"https://go.example"}
    assert any("insegura" in e for e in inspect_config(d))

def test_preflight_accepts_loopback():
    d={"GO_DATABASE_URL":"postgresql://a@localhost/go","GO_ROUTER_URL":"http://127.0.0.1:8010",
        "GO_ROUTER_TOKEN":"x","GO_SESSION_SECRET":"y"*48,"GO_GOOGLE_CLIENT_ID":"test-client","GO_ALLOWED_GOOGLE_SUBS":"test-sub","GO_PUBLIC_ORIGIN":"https://go.example"}
    assert inspect_config(d)==[]
