from __future__ import annotations

import io
import logging
import struct
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class STTResult:
    text: str
    provider: str
    confidence: float | None = None
    language: str | None = None


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit signed little-endian PCM bytes in a standard RIFF/WAV header."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def pcm_rms_level(pcm_bytes: bytes) -> float:
    """Return normalized RMS amplitude (0.0 - 1.0) of 16-bit PCM audio."""
    sample_count = len(pcm_bytes) // 2
    if sample_count == 0:
        return 0.0
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * 2])
    mean_sq = sum(s * s for s in samples) / sample_count
    return min(1.0, (mean_sq**0.5) / 32768.0)


class STTProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000) -> STTResult:
        """Transcribe raw 16-bit signed LE mono PCM audio into text."""


class DeepgramSTTProvider(STTProvider):
    name = "deepgram"

    def __init__(self, api_key: str, model: str = "nova-3", language: str = "en") -> None:
        self._api_key = api_key
        self._model = model
        self._language = language

    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000) -> STTResult:
        if not pcm_bytes:
            return STTResult(text="", provider=self.name)
        params = {
            "model": self._model,
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": "1",
            "smart_format": "true",
            "punctuate": "true",
        }
        if self._language and self._language != "auto":
            params["language"] = self._language
        else:
            params["detect_language"] = "true"

        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/octet-stream",
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.deepgram.com/v1/listen",
                params=params,
                headers=headers,
                content=pcm_bytes,
            )
            resp.raise_for_status()
            data = resp.json()

        alt = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])[0]
        )
        return STTResult(
            text=str(alt.get("transcript", "")).strip(),
            provider=self.name,
            confidence=alt.get("confidence"),
            language=self._language,
        )


class OpenAICompatibleSTTProvider(STTProvider):
    """Supports OpenAI Whisper/gpt-4o-transcribe and Groq Whisper endpoints."""

    def __init__(
        self,
        name: str,
        api_key: str,
        endpoint: str,
        model: str,
        language: str = "en",
    ) -> None:
        self.name = name
        self._api_key = api_key
        self._endpoint = endpoint
        self._model = model
        self._language = language

    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000) -> STTResult:
        if not pcm_bytes:
            return STTResult(text="", provider=self.name)
        wav_bytes = pcm16_to_wav(pcm_bytes, sample_rate=sample_rate)
        form_data: dict[str, str] = {"model": self._model}
        if self._language and self._language != "auto":
            form_data["language"] = self._language

        headers = {"Authorization": f"Bearer {self._api_key}"}
        files = {"file": ("utterance.wav", wav_bytes, "audio/wav")}
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                self._endpoint,
                headers=headers,
                data=form_data,
                files=files,
            )
            resp.raise_for_status()
            data = resp.json()
        return STTResult(
            text=str(data.get("text", "")).strip(),
            provider=self.name,
            language=self._language,
        )


class MockSTTProvider(STTProvider):
    """Deterministic STT adapter for local offline testing and CI verification."""

    name = "mock"

    async def transcribe(self, pcm_bytes: bytes, sample_rate: int = 16000) -> STTResult:
        if not pcm_bytes:
            return STTResult(text="", provider=self.name, confidence=1.0)
        # Allow test harnesses to pass UTF-8 markers prefixed with MOCK_TEXT:
        if pcm_bytes.startswith(b"MOCK_TEXT:"):
            decoded = pcm_bytes[len(b"MOCK_TEXT:") :].decode("utf-8", errors="ignore").strip()
            return STTResult(text=decoded, provider=self.name, confidence=1.0, language="en")
        duration_sec = len(pcm_bytes) / max(1, sample_rate * 2)
        return STTResult(
            text=f"Hello VoxIoT, I just spoke for {duration_sec:.1f} seconds. Give me a quick status update.",
            provider=self.name,
            confidence=0.99,
            language="en",
        )


def create_stt_provider(settings: Settings) -> STTProvider:
    effective = settings.effective_stt_provider()
    if effective != settings.stt_provider:
        logger.warning(
            "STT_PROVIDER=%s selected without STT_API_KEY; falling back to MockSTTProvider",
            settings.stt_provider,
        )
    if effective == "deepgram":
        return DeepgramSTTProvider(
            api_key=settings.stt_api_key,
            model=settings.stt_model or "nova-3",
            language=settings.stt_language,
        )
    if effective == "openai":
        return OpenAICompatibleSTTProvider(
            name="openai",
            api_key=settings.stt_api_key,
            endpoint="https://api.openai.com/v1/audio/transcriptions",
            model=settings.stt_model or "whisper-1",
            language=settings.stt_language,
        )
    if effective == "groq":
        return OpenAICompatibleSTTProvider(
            name="groq",
            api_key=settings.stt_api_key,
            endpoint="https://api.groq.com/openai/v1/audio/transcriptions",
            model=settings.stt_model or "whisper-large-v3-turbo",
            language=settings.stt_language,
        )
    return MockSTTProvider()
