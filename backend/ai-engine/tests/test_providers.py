from __future__ import annotations

import struct

import pytest

from app.config import Settings
from app.providers.llm import (
    GeminiLLMProvider,
    MockLLMProvider,
    SentenceStreamBuffer,
    SessionMemoryManager,
    create_llm_provider,
)
from app.providers.stt import MockSTTProvider, create_stt_provider, pcm16_to_wav, pcm_rms_level
from app.providers.tts import MockTTSProvider, create_tts_provider, downsample_pcm16_24k_to_16k


def test_env_keyless_fallback_to_mock() -> None:
    settings = Settings(
        STT_PROVIDER="deepgram",
        STT_API_KEY="",
        LLM_PROVIDER="gemini",
        LLM_API_KEY="",
        TTS_PROVIDER="elevenlabs",
        TTS_API_KEY="",
    )
    assert isinstance(create_stt_provider(settings), MockSTTProvider)
    assert isinstance(create_llm_provider(settings), MockLLMProvider)
    assert isinstance(create_tts_provider(settings), MockTTSProvider)


def test_pcm_helpers_and_resampler() -> None:
    pcm = struct.pack("<6h", 1000, 2000, 3000, 4000, 5000, 6000)
    wav = pcm16_to_wav(pcm, sample_rate=16000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    assert 0.0 < pcm_rms_level(pcm) < 1.0

    down = downsample_pcm16_24k_to_16k(pcm)
    assert len(down) == 8  # 6 samples @ 24k -> 4 samples @ 16k -> 8 bytes


def test_sentence_stream_buffer() -> None:
    buf = SentenceStreamBuffer(min_chars=10)
    out = []
    for tok in ["Hello ", "there, ", "Samsudeen! ", "How ", "are ", "you ", "today?"]:
        out.extend(buf.push(tok))
    tail = buf.flush()
    if tail:
        out.append(tail)
    assert out == ["Hello there, Samsudeen!", "How are you today?"]


@pytest.mark.asyncio
async def test_mock_stt_llm_tts_flow() -> None:
    stt = MockSTTProvider()
    res = await stt.transcribe(b"MOCK_TEXT:Give me a status update")
    assert res.text == "Give me a status update"

    mem = SessionMemoryManager()
    mem.append_turn("s1", "Hi", "Hello!")
    assert len(mem.get_history("s1")) == 2

    tts = MockTTSProvider()
    audio = bytearray()
    async for chunk in tts.synthesize_stream("Systems online."):
        audio.extend(chunk)
    assert len(audio) > 0
    assert len(audio) % 2 == 0


def test_gemini_endpoint_routing_vertex_express_vs_ai_studio() -> None:
    vertex = GeminiLLMProvider(api_key="AQ.testkey123", model="gemini-2.5-flash")
    assert vertex.build_stream_url().startswith(
        "https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:streamGenerateContent"
    )
    assert "key=" not in vertex.build_stream_url()

    studio = GeminiLLMProvider(api_key="AIzaTestKey123", model="gemini-2.5-flash")
    assert studio.build_stream_url().startswith(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:streamGenerateContent"
    )
    assert "key=" not in studio.build_stream_url()
