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
    assert data["version"] == __import__("brainmarks").__version__
    assert data["privacy_mode"] == "strict"
    assert data["llm_model"] == "llama3.2:3b"
    assert data["embedding_model"] == "all-MiniLM-L6-v2"
    assert data["llm_base_url"] == "http://localhost:11434/v1"
    # #311: health exposes embedding_ready (lazy model load)
    assert "embedding_ready" in data


def test_cors_preflight_and_headers():
    settings = Settings(port=8008, privacy_mode="strict")
    app = create_app(settings)
    client = TestClient(app)

    # 1. Preflight OPTIONS request from allowed dev origin
    headers = {
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type"
    }
    res = client.options("/health", headers=headers)
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"

    # 2. GET request with Origin header
    get_res = client.get("/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert get_res.status_code == 200
    assert get_res.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

    # 3. Disallowed external origin should NOT echo access-control-allow-origin
    bad_res = client.get("/health", headers={"Origin": "http://malicious-external-site.com"})
    assert bad_res.headers.get("access-control-allow-origin") is None
