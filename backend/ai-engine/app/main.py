from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.gateway_client import GatewayBridgeClient
from app.pipeline.orchestrator import VoicePipelineOrchestrator
from app.providers.llm import SessionMemoryManager, create_llm_provider
from app.providers.stt import create_stt_provider
from app.providers.tts import create_tts_provider

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


class ChatRequest(BaseModel):
    text: str
    session_id: str = "default"
    speak: bool = False


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    stt = create_stt_provider(cfg)
    llm = create_llm_provider(cfg)
    tts = create_tts_provider(cfg)
    memory = SessionMemoryManager()
    orchestrator = VoicePipelineOrchestrator(
        settings=cfg,
        stt=stt,
        llm=llm,
        tts=tts,
        memory=memory,
    )
    bridge = GatewayBridgeClient(cfg, orchestrator)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = cfg
        application.state.orchestrator = orchestrator
        application.state.bridge = bridge
        bridge_task: asyncio.Task[Any] | None = None
        if cfg.connect_gateway:
            bridge_task = asyncio.create_task(bridge.run_forever())
        try:
            yield
        finally:
            bridge.stop()
            if bridge_task is not None:
                bridge_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await bridge_task

    app = FastAPI(title="VoxIoT AI & Memory Engine", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "voxiot-ai-engine",
            "gateway_connected": bridge.connected,
            "providers": {
                "stt": orchestrator.stt.name,
                "llm": orchestrator.llm.name,
                "llm_model": orchestrator.llm.model,
                "tts": orchestrator.tts.name,
            },
            "rag_enabled": cfg.rag_enabled,
        }

    @app.get("/api/providers")
    async def providers() -> dict[str, Any]:
        return {
            "stt": {
                "configured": cfg.stt_provider,
                "active": orchestrator.stt.name,
                "model": cfg.stt_model,
                "key_configured": bool(cfg.stt_api_key.strip()),
            },
            "llm": {
                "configured": cfg.llm_provider,
                "active": orchestrator.llm.name,
                "model": orchestrator.llm.model,
                "key_configured": bool(cfg.llm_api_key.strip()),
            },
            "tts": {
                "configured": cfg.tts_provider,
                "active": orchestrator.tts.name,
                "model": cfg.tts_model,
                "key_configured": bool(cfg.tts_api_key.strip()),
            },
        }

    @app.post("/api/chat")
    async def chat(req: ChatRequest) -> dict[str, Any]:
        audio_chunks: list[bytes] = []

        async def collect_audio(chunk: bytes) -> None:
            audio_chunks.append(chunk)

        result = await orchestrator.process_text_turn(
            text=req.text,
            session_id=req.session_id,
            on_audio=collect_audio if req.speak else None,
            speak=req.speak,
        )
        return result.model_dump()

    return app


app = create_app()
