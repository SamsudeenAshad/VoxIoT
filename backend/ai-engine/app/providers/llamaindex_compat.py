"""LlamaIndex core types with graceful pure-Python fallback when native C-extensions are blocked."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

try:
    from llama_index.core.base.llms.types import (
        ChatMessage,
        CompletionResponse,
        CompletionResponseGen,
        LLMMetadata,
        MessageRole,
    )
    from llama_index.core.llms.callbacks import llm_completion_callback
    from llama_index.core.llms.custom import CustomLLM
    from llama_index.core.memory import ChatMemoryBuffer

    LLAMAINDEX_AVAILABLE = True
except ImportError:
    LLAMAINDEX_AVAILABLE = False

    class MessageRole(StrEnum):  # type: ignore[no-redef]
        SYSTEM = "system"
        USER = "user"
        ASSISTANT = "assistant"
        TOOL = "tool"

    @dataclass
    class ChatMessage:  # type: ignore[no-redef]
        role: MessageRole = MessageRole.USER
        content: str = ""

    class ChatMemoryBuffer:  # type: ignore[no-redef]
        def __init__(self, token_limit: int = 4096) -> None:
            self._token_limit = token_limit
            self._messages: list[ChatMessage] = []

        @classmethod
        def from_defaults(cls, token_limit: int = 4096) -> ChatMemoryBuffer:
            return cls(token_limit=token_limit)

        def put(self, message: ChatMessage) -> None:
            self._messages.append(message)
            # Keep bounded approximate token budget (~4 chars/token)
            while (
                len(self._messages) > 2
                and sum(len(str(m.content or "")) for m in self._messages) > self._token_limit * 4
            ):
                self._messages.pop(0)

        def get(self) -> list[ChatMessage]:
            return list(self._messages)

    CompletionResponse = None  # type: ignore[assignment,misc]
    CompletionResponseGen = None  # type: ignore[assignment,misc]
    LLMMetadata = None  # type: ignore[assignment,misc]
    CustomLLM = object  # type: ignore[assignment,misc]

    def llm_completion_callback():  # type: ignore[no-redef]
        def _decorator(fn):
            return fn

        return _decorator


__all__ = [
    "LLAMAINDEX_AVAILABLE",
    "ChatMessage",
    "ChatMemoryBuffer",
    "CompletionResponse",
    "CompletionResponseGen",
    "CustomLLM",
    "LLMMetadata",
    "MessageRole",
    "llm_completion_callback",
]
