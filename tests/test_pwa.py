from go_ute.app import app
from fastapi.testclient import TestClient

def test_manifest_has_installable_icon():
    c=TestClient(app)
    m=c.get("/manifest.webmanifest").json()
    assert m["display"]=="standalone"
    assert m["icons"] and m["icons"][0]["src"]=="/icon.svg"

def test_icon_is_served():
    r=TestClient(app).get("/icon.svg")
    assert r.status_code==200
    assert "<svg" in r.text
    assert r.headers["content-type"].startswith("image/svg+xml")
