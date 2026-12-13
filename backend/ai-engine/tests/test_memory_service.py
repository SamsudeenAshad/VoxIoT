from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_knowledge_and_memory_api_end_to_end(tmp_path: Path) -> None:
    kb_dir = tmp_path / "knowledge"
    state_db = tmp_path / "state.sqlite3"
    cfg = Settings(
        AI_CONNECT_GATEWAY=False,
        STT_PROVIDER="mock",
        LLM_PROVIDER="mock",
        TTS_PROVIDER="mock",
        OKF_KNOWLEDGE_DIR=kb_dir,
        LOCAL_STATE_DB=state_db,
        RAG_ENABLED=False,
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        # Write a new OKF concept via dashboard API
        put_resp = client.put(
            "/api/knowledge/file",
            json={
                "path": "projects/smart-home.md",
                "content": (
                    "---\n"
                    "type: project\n"
                    "title: Smart Home Automation\n"
                    "description: Voice-controlled lighting and climate sensors\n"
                    "tags: [smart-home, esp32]\n"
                    "---\n\n# Smart Home\nControlled through VoxIoT.\n"
                ),
            },
        )
        assert put_resp.status_code == 200

        # Tree must validate cleanly and include the new concept
        tree_resp = client.get("/api/knowledge/tree")
        assert tree_resp.status_code == 200
        tree = tree_resp.json()
        assert tree["valid"] is True
        assert any(f["concept_id"] == "projects/smart-home" for f in tree["files"])

        # Chat turn should retrieve OKF citations and persist episodic history
        chat_resp = client.post(
            "/api/chat",
            json={"text": "Remind me to test Smart Home lighting", "session_id": "mem-test"},
        )
        assert chat_resp.status_code == 200
        chat_body = chat_resp.json()
        assert any(c["source_type"] == "okf" for c in chat_body["citations"])

        # Verify episodic store recorded the turn
        hist_resp = client.get("/api/memory/history", params={"session_id": "mem-test"})
        assert hist_resp.status_code == 200
        assert len(hist_resp.json()["turns"]) >= 1
