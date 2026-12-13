from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from app.config import Settings
from app.models import Envelope
from app.pipeline.orchestrator import VoicePipelineOrchestrator
from app.providers.llamaindex_compat import ChatMessage
from app.providers.llm import LLMProvider, MockLLMProvider
from app.providers.stt import MockSTTProvider
from app.providers.tts import MockTTSProvider


class SlowLLMProvider(LLMProvider):
    name = "slow-mock"
    model = "slow-v1"

    async def stream_chat(
        self, messages: list[ChatMessage], temperature: float = 0.6
    ) -> AsyncIterator[str]:
        for word in ["One", " two", " three", " four", " five."]:
            await asyncio.sleep(0.05)
            yield word


@pytest.mark.asyncio
async def test_full_audio_turn_emits_events_and_pcm() -> None:
    settings = Settings(AI_CONNECT_GATEWAY=False)
    orch = VoicePipelineOrchestrator(
        settings=settings,
        stt=MockSTTProvider(),
        llm=MockLLMProvider(),
        tts=MockTTSProvider(),
    )

    events: list[Envelope] = []
    audio_out = bytearray()

    async def on_event(env: Envelope) -> None:
        events.append(env)

    async def on_audio(chunk: bytes) -> None:
        audio_out.extend(chunk)

    result = await orch.process_audio_turn(
        pcm_bytes=b"MOCK_TEXT:What is my system status?",
        session_id="test-session",
        on_event=on_event,
        on_audio=on_audio,
        speak=True,
    )

    assert result.user_text == "What is my system status?"
    assert "online" in result.assistant_text.lower()
    assert result.audio_bytes_sent == len(audio_out)
    assert len(audio_out) > 0

    event_types = [e.type for e in events]
    assert "transcript.final" in event_types
    assert "assistant.text.delta" in event_types
    assert "audio.stream.start" in event_types
    assert "audio.stream.end" in event_types
    assert "assistant.text.final" in event_types


@pytest.mark.asyncio
async def test_barge_in_cancels_inflight_turn() -> None:
    settings = Settings(AI_CONNECT_GATEWAY=False)
    orch = VoicePipelineOrchestrator(
        settings=settings,
        stt=MockSTTProvider(),
        llm=SlowLLMProvider(),
        tts=MockTTSProvider(),
    )

    turn_task = asyncio.create_task(
        orch.process_text_turn("Tell me a long story", session_id="barge", speak=False)
    )
    await asyncio.sleep(0.06)
    cancelled = await orch.cancel_active_turn("user_spoke")
    assert cancelled is True
    with pytest.raises(asyncio.CancelledError):
        await turn_task
