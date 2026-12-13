from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
from typing import Any

import pytest
import websockets

from app.config import Settings
from app.gateway_client import GatewayBridgeClient
from app.knowledge.service import PersonalMemoryService
from app.pipeline.orchestrator import VoicePipelineOrchestrator
from app.providers.llm import MockLLMProvider
from app.providers.stt import MockSTTProvider
from app.providers.tts import MockTTSProvider


@pytest.mark.asyncio
async def test_e2e_gateway_ws_voice_turn_and_okf_consolidation(tmp_path: Path) -> None:
    """Verifies real WebSocket full-duplex binary PCM + JSON control flow + OKF persistence."""
    kb_dir = tmp_path / "knowledge"
    state_db = tmp_path / "state.sqlite3"
    received_events: list[dict[str, Any]] = []
    received_audio = bytearray()
    turn_done = asyncio.Event()

    async def mock_gateway(ws: Any) -> None:
        # 1. Wait for ai-engine device.hello
        hello_raw = await asyncio.wait_for(ws.recv(), timeout=5.0)
        hello = json.loads(hello_raw)
        assert hello["type"] == "device.hello"
        assert hello["payload"]["device_id"] == "ai-engine"
        received_events.append(hello)

        # 2. Simulate Laptop Audio Bridge sending speech.start -> PCM -> speech.end
        await ws.send(
            json.dumps(
                {
                    "type": "speech.start",
                    "ts": "2026-12-14T00:00:00Z",
                    "source": "laptop-bridge",
                    "session_id": "e2e",
                    "turn_id": "e2e-turn-1",
                    "payload": {"sample_rate": 16000},
                }
            )
        )
        await ws.send(b"MOCK_TEXT:Remind me to wire the INMP441 microphone to ESP32")
        await ws.send(
            json.dumps(
                {
                    "type": "speech.end",
                    "ts": "2026-12-14T00:00:01Z",
                    "source": "laptop-bridge",
                    "session_id": "e2e",
                    "turn_id": "e2e-turn-1",
                    "payload": {"sample_rate": 16000},
                }
            )
        )

        # 3. Collect streamed JSON events and binary TTS PCM chunks until assistant.text.final
        async for msg in ws:
            if isinstance(msg, bytes):
                received_audio.extend(msg)
            else:
                env = json.loads(msg)
                received_events.append(env)
                if env["type"] == "assistant.text.final":
                    turn_done.set()
                    break

    async with websockets.serve(mock_gateway, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        cfg = Settings(
            GATEWAY_WS_URL=f"ws://127.0.0.1:{port}/ws/ai",
            AI_CONNECT_GATEWAY=True,
            STT_PROVIDER="mock",
            LLM_PROVIDER="mock",
            TTS_PROVIDER="mock",
            OKF_KNOWLEDGE_DIR=kb_dir,
            LOCAL_STATE_DB=state_db,
            RAG_ENABLED=False,
        )
        memory_service = PersonalMemoryService(cfg)
        orch = VoicePipelineOrchestrator(
            settings=cfg,
            stt=MockSTTProvider(),
            llm=MockLLMProvider(),
            tts=MockTTSProvider(),
            context_hook=memory_service,
        )
        bridge = GatewayBridgeClient(cfg, orch)
        task = asyncio.create_task(bridge.run_forever())
        try:
            await asyncio.wait_for(turn_done.wait(), timeout=8.0)
            # Let background OKF consolidator complete
            await asyncio.sleep(0.15)
        finally:
            bridge.stop()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    event_types = [e["type"] for e in received_events]
    assert "device.hello" in event_types
    assert "transcript.final" in event_types
    assert "assistant.text.delta" in event_types
    assert "audio.stream.start" in event_types
    assert "audio.stream.end" in event_types
    assert "assistant.text.final" in event_types
    assert len(received_audio) > 0
    assert len(received_audio) % 2 == 0

    # Confirm OKF consolidator persisted the reminder & bundle stays strictly valid
    assert "INMP441" in memory_service.bundle.read_log()
    assert memory_service.bundle.validate() == []
