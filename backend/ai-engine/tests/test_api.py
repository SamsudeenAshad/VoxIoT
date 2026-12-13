from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_providers_and_chat_endpoints() -> None:
    cfg = Settings(
        AI_CONNECT_GATEWAY=False,
        STT_PROVIDER="mock",
        LLM_PROVIDER="mock",
        TTS_PROVIDER="mock",
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_prov = client.get("/api/providers")
        assert r_prov.status_code == 200
        assert r_prov.json()["llm"]["active"] == "mock"

        r_chat = client.post(
            "/api/chat",
            json={"text": "Give me a quick status check", "session_id": "api-test", "speak": True},
        )
        assert r_chat.status_code == 200
        body = r_chat.json()
        assert body["audio_bytes_sent"] > 0
        assert "online" in body["assistant_text"].lower()
