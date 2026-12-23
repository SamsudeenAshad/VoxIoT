from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from app.config import Settings
from app.models import Citation, Envelope, TurnResult
from app.pipeline.wake_word import WakeWordController
from app.providers.llamaindex_compat import ChatMessage, MessageRole
from app.providers.llm import LLMProvider, SentenceStreamBuffer, SessionMemoryManager
from app.providers.stt import STTProvider
from app.providers.tts import TTSProvider

logger = logging.getLogger(__name__)

EventCallback = Callable[[Envelope], Awaitable[None]]
AudioCallback = Callable[[bytes], Awaitable[None]]

DEFAULT_SYSTEM_PROMPT = (
    "You are Udo (powered by VoxIoT), a helpful, concise, personalized voice assistant running on the user's "
    "edge-to-cloud hardware. Respond naturally as spoken dialogue (short clear sentences, "
    "avoid markdown tables or raw URLs unless explicitly asked). Use personal context from "
    "the OKF knowledge base and conversation memory whenever relevant."
)


@dataclass(slots=True)
class RetrievedContext:
    system_context: str = ""
    citations: list[Citation] = field(default_factory=list)


class ContextHook(Protocol):
    async def retrieve(self, query: str, session_id: str) -> RetrievedContext: ...
    async def on_turn_complete(
        self, session_id: str, user_text: str, assistant_text: str
    ) -> None: ...


class VoicePipelineOrchestrator:
    """Orchestrates full-duplex STT -> Context/Memory -> Streaming LLM -> Streaming TTS."""

    def __init__(
        self,
        settings: Settings,
        stt: STTProvider,
        llm: LLMProvider,
        tts: TTSProvider,
        memory: SessionMemoryManager | None = None,
        context_hook: ContextHook | None = None,
    ) -> None:
        self.settings = settings
        self.stt = stt
        self.llm = llm
        self.tts = tts
        self.memory = memory or SessionMemoryManager()
        self.context_hook = context_hook
        self.wake_controller = WakeWordController(
            enabled=settings.wake_word_enabled,
            wake_name=settings.wake_word_name,
            start_awake=settings.wake_start_awake,
        )
        self._active_task: asyncio.Task[Any] | None = None
        self._lock = asyncio.Lock()

    def resting_stage(self) -> tuple[str, str]:
        name = self.wake_controller.wake_name.title()
        if self.wake_controller.enabled and not self.wake_controller.awake:
            return "sleeping", f'Sleeping — say "Hi {name}" to wake'
        if self.wake_controller.enabled:
            return "idle", f'Awake — listening (say "Bye {name}" to sleep)'
        return "idle", "Ready"

    async def cancel_active_turn(self, reason: str = "barge_in") -> bool:
        """Immediately cancel any in-flight LLM/TTS streaming turn."""
        task = self._active_task
        if task is not None and not task.done():
            logger.info("Cancelling active turn due to %s", reason)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return True
        return False

    async def process_audio_turn(
        self,
        pcm_bytes: bytes,
        session_id: str = "default",
        turn_id: str | None = None,
        on_event: EventCallback | None = None,
        on_audio: AudioCallback | None = None,
        speak: bool = True,
    ) -> TurnResult:
        await self.cancel_active_turn("new_audio_turn")
        tid = turn_id or f"turn-{uuid.uuid4().hex[:10]}"
        task = asyncio.create_task(
            self._run_turn(
                pcm_bytes=pcm_bytes,
                manual_text=None,
                session_id=session_id,
                turn_id=tid,
                on_event=on_event,
                on_audio=on_audio,
                speak=speak,
            )
        )
        self._active_task = task
        return await task

    async def process_text_turn(
        self,
        text: str,
        session_id: str = "default",
        turn_id: str | None = None,
        on_event: EventCallback | None = None,
        on_audio: AudioCallback | None = None,
        speak: bool = False,
    ) -> TurnResult:
        await self.cancel_active_turn("new_text_turn")
        tid = turn_id or f"turn-{uuid.uuid4().hex[:10]}"
        task = asyncio.create_task(
            self._run_turn(
                pcm_bytes=None,
                manual_text=text,
                session_id=session_id,
                turn_id=tid,
                on_event=on_event,
                on_audio=on_audio,
                speak=speak,
            )
        )
        self._active_task = task
        return await task

    async def _emit(
        self,
        cb: EventCallback | None,
        event_type: str,
        session_id: str,
        turn_id: str,
        payload: dict[str, Any],
    ) -> None:
        if cb is None:
            return
        await cb(
            Envelope(
                type=event_type,
                ts=datetime.now(UTC),
                source="ai-engine",
                session_id=session_id,
                turn_id=turn_id,
                payload=payload,
            )
        )

    async def _run_turn(
        self,
        pcm_bytes: bytes | None,
        manual_text: str | None,
        session_id: str,
        turn_id: str,
        on_event: EventCallback | None,
        on_audio: AudioCallback | None,
        speak: bool,
    ) -> TurnResult:
        t0 = time.perf_counter()
        latency: dict[str, int] = {}
        audio_bytes_sent = 0
        citations: list[Citation] = []

        try:
            # 1. STT Stage (skipped for manual text prompts)
            if manual_text is not None:
                user_text = manual_text.strip()
                latency["stt_ms"] = 0
            else:
                await self._emit(
                    on_event,
                    "pipeline.state",
                    session_id,
                    turn_id,
                    {"stage": "transcribing", "detail": f"STT via {self.stt.name}"},
                )
                t_stt = time.perf_counter()
                stt_res = await self.stt.transcribe(
                    pcm_bytes or b"", sample_rate=self.settings.audio_sample_rate
                )
                latency["stt_ms"] = int((time.perf_counter() - t_stt) * 1000)
                user_text = stt_res.text.strip()

                if user_text:
                    decision = self.wake_controller.evaluate_voice(user_text)
                    name = self.wake_controller.wake_name.title()
                    if decision.action == "ignore":
                        rest_stage, rest_detail = self.resting_stage()
                        await self._emit(
                            on_event,
                            "pipeline.state",
                            session_id,
                            turn_id,
                            {"stage": rest_stage, "detail": rest_detail},
                        )
                        return TurnResult(
                            turn_id=turn_id,
                            session_id=session_id,
                            user_text="",
                            assistant_text="",
                            latency_ms=latency,
                        )

                    await self._emit(
                        on_event,
                        "transcript.final",
                        session_id,
                        turn_id,
                        {
                            "text": user_text,
                            "provider": stt_res.provider,
                            "confidence": stt_res.confidence,
                        },
                    )

                    if decision.action in ("wake_only", "sleep"):
                        reply_text = (
                            f"Hi! {name} is awake and listening."
                            if decision.action == "wake_only"
                            else f"Going to sleep. Say Hi {name} whenever you need me."
                        )
                        if speak and on_audio is not None:
                            await self._emit(
                                on_event,
                                "pipeline.state",
                                session_id,
                                turn_id,
                                {"stage": "speaking", "detail": f"TTS via {self.tts.name}"},
                            )
                            await self._emit(
                                on_event,
                                "audio.stream.start",
                                session_id,
                                turn_id,
                                {"sample_rate": self.settings.tts_sample_rate, "channels": 1},
                            )
                            try:
                                async for pcm_chunk in self.tts.synthesize_stream(reply_text):
                                    if pcm_chunk:
                                        audio_bytes_sent += len(pcm_chunk)
                                        await on_audio(pcm_chunk)
                            except asyncio.CancelledError:
                                raise
                            except Exception as tts_exc:
                                logger.warning("Wake/sleep TTS failed: %s", tts_exc)
                            await self._emit(
                                on_event,
                                "audio.stream.end",
                                session_id,
                                turn_id,
                                {"bytes_sent": audio_bytes_sent},
                            )

                        latency["total_ms"] = int((time.perf_counter() - t0) * 1000)
                        await self._emit(
                            on_event,
                            "assistant.text.final",
                            session_id,
                            turn_id,
                            {"text": reply_text, "citations": [], "latency_ms": latency},
                        )
                        rest_stage, rest_detail = self.resting_stage()
                        await self._emit(
                            on_event,
                            "pipeline.state",
                            session_id,
                            turn_id,
                            {"stage": rest_stage, "detail": rest_detail, "latency_ms": latency},
                        )
                        return TurnResult(
                            turn_id=turn_id,
                            session_id=session_id,
                            user_text=user_text,
                            assistant_text=reply_text,
                            latency_ms=latency,
                            audio_bytes_sent=audio_bytes_sent,
                        )

                    user_text = decision.cleaned_text or user_text

            if not user_text:
                rest_stage, rest_detail = self.resting_stage()
                await self._emit(
                    on_event,
                    "pipeline.state",
                    session_id,
                    turn_id,
                    {"stage": rest_stage, "detail": rest_detail},
                )
                return TurnResult(
                    turn_id=turn_id,
                    session_id=session_id,
                    user_text="",
                    assistant_text="",
                    latency_ms=latency,
                )

            # 2. Knowledge Base (OKF + Optional PGVector) Retrieval
            context_block = ""
            if self.context_hook is not None:
                await self._emit(
                    on_event,
                    "pipeline.state",
                    session_id,
                    turn_id,
                    {"stage": "retrieving", "detail": "Querying OKF knowledge & memory"},
                )
                t_rag = time.perf_counter()
                ctx = await self.context_hook.retrieve(user_text, session_id)
                latency["rag_ms"] = int((time.perf_counter() - t_rag) * 1000)
                context_block = ctx.system_context
                citations = ctx.citations
                if citations:
                    await self._emit(
                        on_event,
                        "knowledge.citation",
                        session_id,
                        turn_id,
                        {"citations": [c.model_dump() for c in citations]},
                    )

            # 3. LLM Streaming + Early Sentence-Chunked TTS
            await self._emit(
                on_event,
                "pipeline.state",
                session_id,
                turn_id,
                {
                    "stage": "thinking",
                    "detail": f"LLM via {self.llm.name} ({self.llm.model})",
                    "latency_ms": dict(latency),
                },
            )

            system_prompt = DEFAULT_SYSTEM_PROMPT
            if context_block:
                system_prompt += f"\n\n### OKF Knowledge Context\n{context_block}"

            messages: list[ChatMessage] = [
                ChatMessage(role=MessageRole.SYSTEM, content=system_prompt),
                *self.memory.get_history(session_id),
                ChatMessage(role=MessageRole.USER, content=user_text),
            ]

            t_llm = time.perf_counter()
            first_token_at: float | None = None
            first_audio_at: float | None = None
            stream_started = False
            full_chunks: list[str] = []
            sentence_buf = SentenceStreamBuffer()

            tts_failed = False

            async def speak_sentence(sentence: str) -> None:
                nonlocal audio_bytes_sent, first_audio_at, stream_started, tts_failed
                if tts_failed or not speak or on_audio is None or not sentence.strip():
                    return
                if not stream_started:
                    stream_started = True
                    await self._emit(
                        on_event,
                        "pipeline.state",
                        session_id,
                        turn_id,
                        {"stage": "speaking", "detail": f"TTS via {self.tts.name}"},
                    )
                    await self._emit(
                        on_event,
                        "audio.stream.start",
                        session_id,
                        turn_id,
                        {"sample_rate": self.settings.tts_sample_rate, "channels": 1},
                    )
                try:
                    async for pcm_chunk in self.tts.synthesize_stream(sentence):
                        if not pcm_chunk:
                            continue
                        if first_audio_at is None:
                            first_audio_at = time.perf_counter()
                            latency["tts_ttfa_ms"] = int((first_audio_at - t_llm) * 1000)
                        audio_bytes_sent += len(pcm_chunk)
                        await on_audio(pcm_chunk)
                except asyncio.CancelledError:
                    raise
                except Exception as tts_exc:
                    tts_failed = True
                    logger.warning("TTS synthesis failed (%s); continuing text-only reply", tts_exc)

            async for delta in self.llm.stream_chat(
                messages, temperature=self.settings.llm_temperature
            ):
                if first_token_at is None:
                    first_token_at = time.perf_counter()
                    latency["llm_ttft_ms"] = int((first_token_at - t_llm) * 1000)
                full_chunks.append(delta)
                await self._emit(
                    on_event,
                    "assistant.text.delta",
                    session_id,
                    turn_id,
                    {"delta": delta},
                )
                for ready_sentence in sentence_buf.push(delta):
                    await speak_sentence(ready_sentence)

            if trailing := sentence_buf.flush():
                await speak_sentence(trailing)

            if stream_started:
                await self._emit(
                    on_event,
                    "audio.stream.end",
                    session_id,
                    turn_id,
                    {"bytes_sent": audio_bytes_sent},
                )

            assistant_text = "".join(full_chunks).strip()
            latency["total_ms"] = int((time.perf_counter() - t0) * 1000)

            self.memory.append_turn(session_id, user_text, assistant_text)

            await self._emit(
                on_event,
                "assistant.text.final",
                session_id,
                turn_id,
                {
                    "text": assistant_text,
                    "citations": [c.model_dump() for c in citations],
                    "latency_ms": latency,
                },
            )
            rest_stage, rest_detail = self.resting_stage()
            await self._emit(
                on_event,
                "pipeline.state",
                session_id,
                turn_id,
                {"stage": rest_stage, "detail": rest_detail, "latency_ms": latency},
            )

            # Background memory consolidation (non-blocking for voice latency)
            if self.context_hook is not None and assistant_text:
                asyncio.create_task(
                    self._safe_consolidate(session_id, user_text, assistant_text)
                )

            return TurnResult(
                turn_id=turn_id,
                session_id=session_id,
                user_text=user_text,
                assistant_text=assistant_text,
                citations=citations,
                latency_ms=latency,
                audio_bytes_sent=audio_bytes_sent,
            )

        except asyncio.CancelledError:
            await self._emit(
                on_event,
                "pipeline.state",
                session_id,
                turn_id,
                {"stage": "idle", "detail": "Turn interrupted"},
            )
            raise
        except Exception as exc:
            logger.exception("Voice pipeline turn %s failed", turn_id)
            await self._emit(
                on_event,
                "pipeline.state",
                session_id,
                turn_id,
                {"stage": "error", "detail": str(exc)},
            )
            raise

    async def _safe_consolidate(
        self, session_id: str, user_text: str, assistant_text: str
    ) -> None:
        if self.context_hook is None:
            return
        try:
            await self.context_hook.on_turn_complete(session_id, user_text, assistant_text)
        except Exception:
            logger.exception("Background OKF/memory consolidation error")
