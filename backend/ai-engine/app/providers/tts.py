from __future__ import annotations

import logging
import math
import struct
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


def downsample_pcm16_24k_to_16k(pcm_24k: bytes) -> bytes:
    """Linearly resample mono 16-bit signed LE PCM from 24kHz to 16kHz (ratio 3:2)."""
    n_samples = len(pcm_24k) // 2
    if n_samples < 3:
        return b""
    samples = struct.unpack(f"<{n_samples}h", pcm_24k[: n_samples * 2])
    out_count = (n_samples * 2) // 3
    out: list[int] = []
    for i in range(out_count):
        src_pos = i * 1.5
        idx = int(src_pos)
        frac = src_pos - idx
        s0 = samples[idx]
        s1 = samples[idx + 1] if idx + 1 < n_samples else s0
        val = int(s0 + (s1 - s0) * frac)
        out.append(max(-32768, min(32767, val)))
    return struct.pack(f"<{len(out)}h", *out)


class TTSProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        """Yield raw 16kHz 16-bit signed little-endian mono PCM chunks."""
        yield b""  # pragma: no cover


class ElevenLabsTTSProvider(TTSProvider):
    name = "elevenlabs"

    def __init__(
        self,
        api_key: str,
        voice_id: str = "JBFqnCBsd6RMkjVDRZzb",
        model: str = "eleven_flash_v2_5",
    ) -> None:
        self._api_key = api_key
        self._voice_id = voice_id
        self._model = model

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        url = (
            f"https://api.elevenlabs.io/v1/text-to-speech/{self._voice_id}/stream"
            "?output_format=pcm_16000&optimize_streaming_latency=3"
        )
        headers = {
            "xi-api-key": self._api_key,
            "Content-Type": "application/json",
            "Accept": "application/octet-stream",
        }
        body = {
            "text": text,
            "model_id": self._model,
        }
        leftover = b""
        async with (
            httpx.AsyncClient(timeout=45.0) as client,
            client.stream("POST", url, headers=headers, json=body) as resp,
        ):
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=3200):
                data = leftover + chunk
                # Keep 2-byte alignment for S16LE samples
                even_len = (len(data) // 2) * 2
                if even_len > 0:
                    yield data[:even_len]
                leftover = data[even_len:]


class OpenAITTSProvider(TTSProvider):
    name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini-tts",
        voice: str = "alloy",
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._voice = voice

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self._model,
            "voice": self._voice,
            "input": text,
            "response_format": "pcm",
        }
        leftover = b""
        async with (
            httpx.AsyncClient(timeout=45.0) as client,
            client.stream(
                "POST", "https://api.openai.com/v1/audio/speech", headers=headers, json=body
            ) as resp,
        ):
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=4800):
                data = leftover + chunk
                # Maintain multiples of 6 bytes (3 samples @ 24kHz -> 2 samples @ 16kHz)
                aligned = (len(data) // 6) * 6
                if aligned > 0:
                    yield downsample_pcm16_24k_to_16k(data[:aligned])
                leftover = data[aligned:]


class DeepgramAuraTTSProvider(TTSProvider):
    name = "deepgram"

    def __init__(
        self,
        api_key: str,
        model: str = "aura-2-thalia-en",
        sample_rate: int = 16000,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._sample_rate = sample_rate

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        params = {
            "model": self._model,
            "encoding": "linear16",
            "sample_rate": str(self._sample_rate),
            "container": "none",
        }
        headers = {
            "Authorization": f"Token {self._api_key}",
            "Content-Type": "application/json",
        }
        leftover = b""
        async with (
            httpx.AsyncClient(timeout=45.0) as client,
            client.stream(
                "POST",
                "https://api.deepgram.com/v1/speak",
                params=params,
                headers=headers,
                json={"text": text},
            ) as resp,
        ):
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes(chunk_size=3200):
                data = leftover + chunk
                even_len = (len(data) // 2) * 2
                if even_len > 0:
                    yield data[:even_len]
                leftover = data[even_len:]


class MockTTSProvider(TTSProvider):
    """Generates a gentle, valid 16kHz S16LE two-tone chime so local playback works without API keys."""

    name = "mock"

    def __init__(self, sample_rate: int = 16000) -> None:
        self._sample_rate = sample_rate

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not text.strip():
            return
        duration_sec = min(0.35, max(0.12, len(text) * 0.004))
        total_samples = int(self._sample_rate * duration_sec)
        chunk_samples = 640  # 40ms chunks at 16kHz
        samples: list[int] = []
        for i in range(total_samples):
            t = i / self._sample_rate
            freq = 440.0 if i < total_samples // 2 else 523.25
            # Smooth fade in/out envelope to avoid speaker clicks
            env = min(1.0, i / 200.0, (total_samples - 1 - i) / 200.0)
            val = int(5000 * env * math.sin(2.0 * math.pi * freq * t))
            samples.append(val)

        for offset in range(0, len(samples), chunk_samples):
            block = samples[offset : offset + chunk_samples]
            yield struct.pack(f"<{len(block)}h", *block)


def create_tts_provider(settings: Settings) -> TTSProvider:
    effective = settings.effective_tts_provider()
    if effective != settings.tts_provider:
        logger.warning(
            "TTS_PROVIDER=%s selected without TTS_API_KEY; falling back to MockTTSProvider",
            settings.tts_provider,
        )
    if effective == "elevenlabs":
        return ElevenLabsTTSProvider(
            api_key=settings.tts_api_key,
            voice_id=settings.tts_voice_id or "JBFqnCBsd6RMkjVDRZzb",
            model=settings.tts_model or "eleven_flash_v2_5",
        )
    if effective == "openai":
        return OpenAITTSProvider(
            api_key=settings.tts_api_key,
            model=settings.tts_model or "gpt-4o-mini-tts",
            voice=settings.tts_voice_id if settings.tts_voice_id in {
                "alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer"
            } else "alloy",
        )
    if effective == "deepgram":
        return DeepgramAuraTTSProvider(
            api_key=settings.tts_api_key,
            model=settings.tts_model or "aura-2-thalia-en",
            sample_rate=settings.tts_sample_rate,
        )
    return MockTTSProvider(sample_rate=settings.tts_sample_rate)
