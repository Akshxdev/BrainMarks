from fastapi.testclient import TestClient
from brainmarks.config import Settings
from brainmarks.main import create_app


def test_health_endpoint():
    settings = Settings(
        port=8008,
        privacy_mode="strict",
        llm_model="llama3.2:3b",
        embedding_model="all-MiniLM-L6-v2"
    )
    app = create_app(settings)
    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "ok"
    assert data["version"] == "0.1.0"
    assert data["privacy_mode"] == "strict"
    assert data["llm_model"] == "llama3.2:3b"
    assert data["embedding_model"] == "all-MiniLM-L6-v2"
    assert data["llm_base_url"] == "http://localhost:11434/v1"
