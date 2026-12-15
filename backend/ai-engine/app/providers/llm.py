from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings
from app.providers.llamaindex_compat import (
    LLAMAINDEX_AVAILABLE,
    ChatMemoryBuffer,
    ChatMessage,
    CompletionResponse,
    CustomLLM,
    LLMMetadata,
    MessageRole,
    llm_completion_callback,
)

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class SentenceStreamBuffer:
    """Buffers streaming LLM tokens and yields complete spoken sentences early for low-latency TTS."""

    def __init__(self, min_chars: int = 24) -> None:
        self._buf = ""
        self._min_chars = min_chars

    def push(self, token: str) -> list[str]:
        if not token:
            return []
        self._buf += token
        if len(self._buf) < self._min_chars:
            return []
        parts = _SENTENCE_SPLIT_RE.split(self._buf)
        if len(parts) <= 1:
            return []
        ready = [p.strip() for p in parts[:-1] if p.strip()]
        self._buf = parts[-1]
        return ready

    def flush(self) -> str | None:
        rem = self._buf.strip()
        self._buf = ""
        return rem or None


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""

    @abstractmethod
    async def stream_chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.6,
    ) -> AsyncIterator[str]:
        """Yield incremental text deltas for a LlamaIndex ChatMessage conversation."""
        yield ""  # pragma: no cover

    async def complete_text(self, prompt: str, temperature: float = 0.2) -> str:
        chunks: list[str] = []
        async for delta in self.stream_chat(
            [ChatMessage(role=MessageRole.USER, content=prompt)],
            temperature=temperature,
        ):
            chunks.append(delta)
        return "".join(chunks).strip()


class GeminiLLMProvider(LLMProvider):
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        base_url: str = "",
    ) -> None:
        self._api_key = api_key.strip()
        self.model = model
        self._base_url = base_url.strip().rstrip("/")

    def build_stream_url(self) -> str:
        if self._base_url:
            return f"{self._base_url}/models/{self.model}:streamGenerateContent?alt=sse"
        # Google Cloud Vertex AI Express Mode API keys use the AQ. prefix
        if self._api_key.startswith("AQ."):
            return (
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/"
                f"{self.model}:streamGenerateContent?alt=sse"
            )
        return (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:streamGenerateContent?alt=sse"
        )

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.6,
    ) -> AsyncIterator[str]:
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []
        for msg in messages:
            text = str(msg.content or "")
            if not text:
                continue
            if msg.role == MessageRole.SYSTEM:
                system_parts.append({"text": text})
            else:
                role = "model" if msg.role == MessageRole.ASSISTANT else "user"
                contents.append({"role": role, "parts": [{"text": text}]})

        body: dict[str, Any] = {
            "contents": contents or [{"role": "user", "parts": [{"text": "Hello"}]}],
            "generationConfig": {"temperature": temperature},
        }
        if system_parts:
            body["systemInstruction"] = {"parts": system_parts}

        url = self.build_stream_url()
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self._api_key,
        }
        async with (
            httpx.AsyncClient(timeout=60.0) as client,
            client.stream("POST", url, headers=headers, json=body) as resp,
        ):
            if resp.status_code >= 400:
                err_body = (await resp.aread()).decode("utf-8", errors="ignore")[:400]
                raise RuntimeError(
                    f"Gemini API error HTTP {resp.status_code} ({self.model}): {err_body}"
                )
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                for cand in event.get("candidates", []):
                    for part in cand.get("content", {}).get("parts", []):
                        text = part.get("text")
                        if text:
                            yield text


class OpenAICompatibleLLMProvider(LLMProvider):
    """Supports OpenAI, Groq, OpenRouter, Ollama, and vLLM chat completion APIs."""

    def __init__(
        self,
        name: str,
        api_key: str,
        model: str,
        base_url: str,
    ) -> None:
        self.name = name
        self._api_key = api_key
        self.model = model
        self._endpoint = base_url.rstrip("/") + "/chat/completions"

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.6,
    ) -> AsyncIterator[str]:
        formatted = []
        for msg in messages:
            role = "assistant" if msg.role == MessageRole.ASSISTANT else str(msg.role.value)
            formatted.append({"role": role, "content": str(msg.content or "")})

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self.model,
            "messages": formatted,
            "temperature": temperature,
            "stream": True,
        }
        async with (
            httpx.AsyncClient(timeout=60.0) as client,
            client.stream("POST", self._endpoint, headers=headers, json=body) as resp,
        ):
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                delta = (
                    event.get("choices", [{}])[0].get("delta", {}).get("content")
                )
                if delta:
                    yield delta


class AnthropicLLMProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str = "claude-3-5-sonnet-latest") -> None:
        self._api_key = api_key
        self.model = model

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.6,
    ) -> AsyncIterator[str]:
        system_chunks: list[str] = []
        formatted: list[dict[str, str]] = []
        for msg in messages:
            text = str(msg.content or "")
            if msg.role == MessageRole.SYSTEM:
                system_chunks.append(text)
            else:
                role = "assistant" if msg.role == MessageRole.ASSISTANT else "user"
                formatted.append({"role": role, "content": text})

        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1024,
            "temperature": temperature,
            "stream": True,
            "messages": formatted or [{"role": "user", "content": "Hello"}],
        }
        if system_chunks:
            body["system"] = "\n\n".join(system_chunks)

        async with (
            httpx.AsyncClient(timeout=60.0) as client,
            client.stream(
                "POST", "https://api.anthropic.com/v1/messages", headers=headers, json=body
            ) as resp,
        ):
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if event.get("type") == "content_block_delta":
                    text = event.get("delta", {}).get("text")
                    if text:
                        yield text


class MockLLMProvider(LLMProvider):
    """Context-aware offline mock LLM for CI, unit tests, and keyless local demos."""

    name = "mock"
    model = "voxiot-mock-v1"

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        temperature: float = 0.6,
    ) -> AsyncIterator[str]:
        last_user = ""
        has_okf = False
        for msg in messages:
            content = str(msg.content or "")
            if msg.role == MessageRole.SYSTEM and "OKF Knowledge Context" in content:
                has_okf = True
            if msg.role == MessageRole.USER:
                last_user = content

        if "status" in last_user.lower():
            reply = (
                "All VoxIoT core systems are online. Your laptop audio bridge is active, "
                "and your personal OKF knowledge base is ready whenever you need me."
            )
        elif "remember" in last_user.lower():
            reply = (
                "Got it, I have noted that in your personal memory and updated your OKF knowledge base."
            )
        else:
            kb_note = " using your personal OKF memory" if has_okf else ""
            reply = (
                f"I heard you say: '{last_user}'. I am responding{kb_note} in local mock mode. "
                "Add your LLM_API_KEY in .env anytime to switch to live Gemini or OpenAI responses."
            )

        words = reply.split(" ")
        for idx, word in enumerate(words):
            yield word + (" " if idx < len(words) - 1 else "")


class VoxIoTLlamaIndexLLM(CustomLLM):  # type: ignore[misc]
    """LlamaIndex CustomLLM adapter exposing VoxIoT's ENV-configured provider to LlamaIndex components."""

    provider_name: str = "mock"
    model_name: str = "voxiot-mock-v1"
    context_window: int = 32768
    num_output: int = 1024

    @property
    def metadata(self) -> Any:
        if LLAMAINDEX_AVAILABLE and LLMMetadata is not None:
            return LLMMetadata(
                context_window=self.context_window,
                num_output=self.num_output,
                model_name=self.model_name,
            )
        return {"model_name": self.model_name, "context_window": self.context_window}

    @llm_completion_callback()
    def complete(self, prompt: str, formatted: bool = False, **kwargs: Any) -> Any:
        text = f"[{self.provider_name}:{self.model_name}] {prompt[:160]}"
        if LLAMAINDEX_AVAILABLE and CompletionResponse is not None:
            return CompletionResponse(text=text)
        return text

    @llm_completion_callback()
    def stream_complete(
        self, prompt: str, formatted: bool = False, **kwargs: Any
    ) -> Any:
        text = f"[{self.provider_name}:{self.model_name}] {prompt[:160]}"
        if LLAMAINDEX_AVAILABLE and CompletionResponse is not None:
            yield CompletionResponse(text=text)
        else:
            yield text


class SessionMemoryManager:
    """Manages per-session LlamaIndex ChatMemoryBuffer instances for conversational continuity."""

    def __init__(self, token_limit: int = 4096) -> None:
        self._token_limit = token_limit
        self._buffers: dict[str, ChatMemoryBuffer] = {}

    def get_buffer(self, session_id: str) -> ChatMemoryBuffer:
        if session_id not in self._buffers:
            self._buffers[session_id] = ChatMemoryBuffer.from_defaults(
                token_limit=self._token_limit
            )
        return self._buffers[session_id]

    def append_turn(self, session_id: str, user_text: str, assistant_text: str) -> None:
        buf = self.get_buffer(session_id)
        buf.put(ChatMessage(role=MessageRole.USER, content=user_text))
        buf.put(ChatMessage(role=MessageRole.ASSISTANT, content=assistant_text))

    def get_history(self, session_id: str) -> list[ChatMessage]:
        return list(self.get_buffer(session_id).get())

    def clear(self, session_id: str) -> None:
        self._buffers.pop(session_id, None)


def create_llm_provider(settings: Settings) -> LLMProvider:
    effective = settings.effective_llm_provider()
    if effective != settings.llm_provider:
        logger.warning(
            "LLM_PROVIDER=%s selected without LLM_API_KEY; falling back to MockLLMProvider",
            settings.llm_provider,
        )
    if effective == "gemini":
        return GeminiLLMProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model or "gemini-2.5-flash",
            base_url=settings.llm_base_url,
        )
    if effective == "openai":
        return OpenAICompatibleLLMProvider(
            name="openai",
            api_key=settings.llm_api_key,
            model=settings.llm_model or "gpt-4o-mini",
            base_url=settings.llm_base_url or "https://api.openai.com/v1",
        )
    if effective == "groq":
        return OpenAICompatibleLLMProvider(
            name="groq",
            api_key=settings.llm_api_key,
            model=settings.llm_model or "llama-3.3-70b-versatile",
            base_url=settings.llm_base_url or "https://api.groq.com/openai/v1",
        )
    if effective == "openai_compatible":
        return OpenAICompatibleLLMProvider(
            name="openai_compatible",
            api_key=settings.llm_api_key,
            model=settings.llm_model or "gpt-4o-mini",
            base_url=settings.llm_base_url or "http://localhost:11434/v1",
        )
    if effective == "anthropic":
        return AnthropicLLMProvider(
            api_key=settings.llm_api_key,
            model=settings.llm_model or "claude-3-5-sonnet-latest",
        )
    return MockLLMProvider()
