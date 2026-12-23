from __future__ import annotations

import pytest

from app.config import Settings
from app.models import Envelope
from app.pipeline.orchestrator import VoicePipelineOrchestrator
from app.pipeline.wake_word import WakeWordController
from app.providers.llm import MockLLMProvider
from app.providers.stt import MockSTTProvider
from app.providers.tts import MockTTSProvider


def test_wake_word_controller_hi_udo_and_bye_udo() -> None:
    ctrl = WakeWordController(enabled=True, wake_name="udo", start_awake=False)
    assert ctrl.awake is False

    # Background chatter ignored while sleeping
    d0 = ctrl.evaluate_voice("what is the weather like outside")
    assert d0.action == "ignore"
    assert ctrl.awake is False

    # Wake phrase activates Udo
    d1 = ctrl.evaluate_voice("Hi, Udo!")
    assert d1.action == "wake_only"
    assert ctrl.awake is True

    # Normal follow-up processes while awake
    d2 = ctrl.evaluate_voice("Remind me to test the speaker")
    assert d2.action == "process"
    assert ctrl.awake is True

    # Sleep phrase puts Udo back to sleep (including STT variant "buy udo")
    d3 = ctrl.evaluate_voice("Okay buy Udo.")
    assert d3.action == "sleep"
    assert ctrl.awake is False

    # Subsequent speech ignored again
    d4 = ctrl.evaluate_voice("Hello anyone there")
    assert d4.action == "ignore"

    # One-shot wake + command ("Hey oodo what is my status")
    d5 = ctrl.evaluate_voice("Hey oodo, what is my status?")
    assert d5.action == "wake_and_process"
    assert ctrl.awake is True
    assert "status" in d5.cleaned_text


@pytest.mark.asyncio
async def test_orchestrator_enforces_hi_udo_sleep_and_wake_flow() -> None:
    settings = Settings(
        AI_CONNECT_GATEWAY=False,
        WAKE_WORD_ENABLED=True,
        WAKE_WORD_NAME="udo",
        WAKE_START_AWAKE=False,
    )
    orch = VoicePipelineOrchestrator(
        settings=settings,
        stt=MockSTTProvider(),
        llm=MockLLMProvider(),
        tts=MockTTSProvider(),
    )
    events: list[Envelope] = []

    async def on_event(env: Envelope) -> None:
        events.append(env)

    # 1. While sleeping, ordinary voice turn is ignored without calling LLM/TTS
    res_sleep = await orch.process_audio_turn(
        pcm_bytes=b"MOCK_TEXT:Just talking in the background",
        session_id="w1",
        on_event=on_event,
        speak=True,
    )
    assert res_sleep.assistant_text == ""
    assert orch.wake_controller.awake is False

    # 2. Say "Hi Udo" -> wakes up and replies with greeting
    audio_wake = bytearray()

    async def on_audio(chunk: bytes) -> None:
        audio_wake.extend(chunk)

    res_wake = await orch.process_audio_turn(
        pcm_bytes=b"MOCK_TEXT:Hi Udo",
        session_id="w1",
        on_event=on_event,
        on_audio=on_audio,
        speak=True,
    )
    assert orch.wake_controller.awake is True
    assert "udo" in res_wake.assistant_text.lower()
    assert len(audio_wake) > 0

    # 3. Follow-up question works without repeating "Hi Udo"
    res_active = await orch.process_audio_turn(
        pcm_bytes=b"MOCK_TEXT:Give me a status update",
        session_id="w1",
        on_event=on_event,
        on_audio=on_audio,
        speak=True,
    )
    assert "online" in res_active.assistant_text.lower()

    # 4. Say "Bye Udo" -> returns to sleep
    res_bye = await orch.process_audio_turn(
        pcm_bytes=b"MOCK_TEXT:Bye Udo",
        session_id="w1",
        on_event=on_event,
        on_audio=on_audio,
        speak=True,
    )
    assert orch.wake_controller.awake is False
    assert "sleep" in res_bye.assistant_text.lower()
