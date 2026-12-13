from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field


class Envelope(BaseModel):
    """Canonical JSON wire protocol frame matching protocol/schemas/events.schema.json."""

    type: str
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    source: str = "ai-engine"
    session_id: str = "default"
    turn_id: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)


class Citation(BaseModel):
    source_type: str  # okf | pgvector | tool
    concept_id: str
    title: str
    snippet: str = ""
    score: float | None = None


class TurnResult(BaseModel):
    turn_id: str
    session_id: str
    user_text: str
    assistant_text: str
    citations: list[Citation] = Field(default_factory=list)
    latency_ms: dict[str, int] = Field(default_factory=dict)
    audio_bytes_sent: int = 0
