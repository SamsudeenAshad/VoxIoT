from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

import websockets

from app.config import Settings
from app.models import Envelope
from app.pipeline.orchestrator import VoicePipelineOrchestrator

logger = logging.getLogger(__name__)


class GatewayBridgeClient:
    """Maintains a full-duplex WebSocket link to the Go Edge Gateway (/ws/ai)."""

    def __init__(self, settings: Settings, orchestrator: VoicePipelineOrchestrator) -> None:
        self.settings = settings
        self.orchestrator = orchestrator
        self._stop = asyncio.Event()
        self._pcm_buffer = bytearray()
        self._active_session = "default"
        self._active_turn = ""
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    def stop(self) -> None:
        self._stop.set()

    def _module_descriptors(self) -> list[dict[str, Any]]:
        return [
            {
                "id": "stt",
                "name": f"STT ({self.orchestrator.stt.name})",
                "kind": "ai",
                "attached": True,
                "enabled": True,
                "status": "online",
                "details": {"model": self.settings.stt_model},
            },
            {
                "id": "llm",
                "name": f"LLM ({self.orchestrator.llm.name})",
                "kind": "ai",
                "attached": True,
                "enabled": True,
                "status": "online",
                "details": {"model": self.orchestrator.llm.model},
            },
            {
                "id": "tts",
                "name": f"TTS ({self.orchestrator.tts.name})",
                "kind": "ai",
                "attached": True,
                "enabled": True,
                "status": "online",
                "details": {"sample_rate": self.settings.tts_sample_rate},
            },
            {
                "id": "okf_kb",
                "name": "OKF Knowledge Base",
                "kind": "database",
                "attached": True,
                "enabled": True,
                "status": "online",
                "details": {"path": str(self.settings.okf_knowledge_dir)},
            },
            {
                "id": "pgvector_rag",
                "name": "PostgreSQL pgvector RAG",
                "kind": "database",
                "attached": self.settings.rag_enabled,
                "enabled": self.settings.rag_enabled,
                "status": "online" if self.settings.rag_enabled else "disabled",
            },
        ]

    async def run_forever(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                logger.info("Connecting to Edge Gateway at %s", self.settings.gateway_ws_url)
                async with websockets.connect(
                    self.settings.gateway_ws_url,
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=4 * 1024 * 1024,
                    proxy=None,
                ) as ws:
                    self._connected = True
                    backoff = 1.0
                    await self._send_hello(ws)
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))
                    try:
                        await self._receive_loop(ws)
                    finally:
                        hb_task.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await hb_task
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Gateway WS disconnected (%s); retrying in %.1fs", exc, backoff)
            finally:
                self._connected = False

            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=backoff)
            backoff = min(backoff * 1.5, 10.0)

    async def _send_envelope(self, ws: Any, env: Envelope) -> None:
        await ws.send(env.model_dump_json())

    async def _send_hello(self, ws: Any) -> None:
        hello = Envelope(
            type="device.hello",
            ts=datetime.now(UTC),
            source="ai-engine",
            payload={
                "device_id": "ai-engine",
                "name": "LlamaIndex AI & Memory Engine",
                "kind": "ai_engine",
                "transport": "websocket",
                "metrics": {
                    "stt_provider": self.orchestrator.stt.name,
                    "llm_provider": self.orchestrator.llm.name,
                    "tts_provider": self.orchestrator.tts.name,
                    "rag_enabled": self.settings.rag_enabled,
                    "wake_word": self.orchestrator.wake_controller.wake_name
                    if self.orchestrator.wake_controller.enabled
                    else "disabled",
                    "awake": self.orchestrator.wake_controller.awake,
                },
                "modules": self._module_descriptors(),
            },
        )
        await self._send_envelope(ws, hello)
        rest_stage, rest_detail = self.orchestrator.resting_stage()
        await self._send_envelope(
            ws,
            Envelope(
                type="pipeline.state",
                ts=datetime.now(UTC),
                source="ai-engine",
                payload={"stage": rest_stage, "detail": rest_detail},
            ),
        )

    async def _heartbeat_loop(self, ws: Any) -> None:
        while not self._stop.is_set():
            await asyncio.sleep(8.0)
            hb = Envelope(
                type="device.heartbeat",
                ts=datetime.now(UTC),
                source="ai-engine",
                payload={
                    "device_id": "ai-engine",
                    "metrics": {
                        "stt_provider": self.orchestrator.stt.name,
                        "llm_provider": self.orchestrator.llm.name,
                        "tts_provider": self.orchestrator.tts.name,
                        "awake": self.orchestrator.wake_controller.awake,
                    },
                    "modules": self._module_descriptors(),
                },
            )
            await self._send_envelope(ws, hb)

    async def _receive_loop(self, ws: Any) -> None:
        async def emit_event(env: Envelope) -> None:
            await self._send_envelope(ws, env)

        async def emit_audio(pcm: bytes) -> None:
            await ws.send(pcm)

        async for message in ws:
            if isinstance(message, bytes):
                self._pcm_buffer.extend(message)
                continue

            try:
                data = json.loads(message)
                env = Envelope.model_validate(data)
            except Exception:
                logger.warning("Ignoring invalid JSON envelope from gateway")
                continue

            if env.type == "speech.start":
                self._pcm_buffer.clear()
                self._active_session = env.session_id or "default"
                self._active_turn = env.turn_id or ""
                await self.orchestrator.cancel_active_turn("speech_start")

            elif env.type == "speech.end":
                audio_bytes = bytes(self._pcm_buffer)
                self._pcm_buffer.clear()
                asyncio.create_task(
                    self._safe_audio_turn(
                        audio_bytes,
                        env.session_id or self._active_session,
                        env.turn_id or self._active_turn or None,
                        emit_event,
                        emit_audio,
                    )
                )

            elif env.type == "barge_in":
                self._pcm_buffer.clear()
                await self.orchestrator.cancel_active_turn("barge_in")

            elif env.type == "assistant.wake.set":
                awake = bool(env.payload.get("awake", True))
                self.orchestrator.wake_controller.set_awake(awake)
                rest_stage, rest_detail = self.orchestrator.resting_stage()
                await emit_event(
                    Envelope(
                        type="pipeline.state",
                        ts=datetime.now(UTC),
                        source="ai-engine",
                        payload={"stage": rest_stage, "detail": rest_detail},
                    )
                )

            elif env.type == "manual.prompt":
                text = str(env.payload.get("text", "")).strip()
                speak = bool(env.payload.get("speak", False))
                if text:
                    asyncio.create_task(
                        self._safe_text_turn(
                            text,
                            env.session_id or "default",
                            env.turn_id or None,
                            emit_event,
                            emit_audio,
                            speak,
                        )
                    )

    async def _safe_audio_turn(
        self,
        audio_bytes: bytes,
        session_id: str,
        turn_id: str | None,
        emit_event: Any,
        emit_audio: Any,
    ) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            try:
                await self.orchestrator.process_audio_turn(
                    pcm_bytes=audio_bytes,
                    session_id=session_id,
                    turn_id=turn_id,
                    on_event=emit_event,
                    on_audio=emit_audio,
                    speak=True,
                )
            except Exception:
                logger.exception("Audio turn execution failed")

    async def _safe_text_turn(
        self,
        text: str,
        session_id: str,
        turn_id: str | None,
        emit_event: Any,
        emit_audio: Any,
        speak: bool,
    ) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            try:
                await self.orchestrator.process_text_turn(
                    text=text,
                    session_id=session_id,
                    turn_id=turn_id,
                    on_event=emit_event,
                    on_audio=emit_audio,
                    speak=speak,
                )
            except Exception:
                logger.exception("Text turn execution failed")
