from fastapi.testclient import TestClient
from go_ute.app import app
client=TestClient(app)
def test_health():
    assert client.get("/health").json()["service"]=="go-ute"
def test_interface():
    assert "Gestión de Obras UTE" in client.get("/").text
def test_nunca_afirma_guardado():
    data=client.post("/api/chat",json={"message":"Hoy excavaron en la obra 1184"}).json()
    assert data["phase"]=="pending"
    assert "no se guardó" in data["reply"]
def test_nunca_inventa_historial():
    data=client.post("/api/chat",json={"message":"Qué hicieron en la obra 1184?"}).json()
    assert data["phase"]=="database_pending"
