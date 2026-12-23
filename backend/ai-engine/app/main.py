from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.gateway_client import GatewayBridgeClient
from app.knowledge.service import PersonalMemoryService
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


class KnowledgeFileWriteRequest(BaseModel):
    path: str
    content: str
    log_note: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    stt = create_stt_provider(cfg)
    llm = create_llm_provider(cfg)
    tts = create_tts_provider(cfg)
    session_memory = SessionMemoryManager()
    memory_service = PersonalMemoryService(cfg)
    orchestrator = VoicePipelineOrchestrator(
        settings=cfg,
        stt=stt,
        llm=llm,
        tts=tts,
        memory=session_memory,
        context_hook=memory_service,
    )
    bridge = GatewayBridgeClient(cfg, orchestrator)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.settings = cfg
        application.state.orchestrator = orchestrator
        application.state.memory_service = memory_service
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

    app = FastAPI(title="VoxIoT AI & Memory Engine", version="0.2.0", lifespan=lifespan)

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
            "memory": memory_service.status_summary(),
            "wake": {
                "enabled": orchestrator.wake_controller.enabled,
                "name": orchestrator.wake_controller.wake_name,
                "awake": orchestrator.wake_controller.awake,
            },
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

    # --- OKF Knowledge Base APIs (reverse-proxied via Go Gateway) ---
    @app.get("/api/knowledge/tree")
    async def knowledge_tree() -> dict[str, Any]:
        return memory_service.bundle.tree_summary()

    @app.get("/api/knowledge/file")
    async def knowledge_read(path: str = Query(..., min_length=1)) -> dict[str, Any]:
        try:
            return memory_service.bundle.read_file(path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"File not found: {path}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/knowledge/file")
    async def knowledge_write(req: KnowledgeFileWriteRequest) -> dict[str, Any]:
        try:
            saved = memory_service.bundle.write_file(
                req.path, req.content, actor="user:dashboard", log_note=req.log_note
            )
            if memory_service.pgvector.available:
                memory_service.pgvector.reindex_okf_bundle(memory_service.bundle)
            return saved
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/knowledge/log")
    async def knowledge_log() -> dict[str, Any]:
        return {"log": memory_service.bundle.read_log()}

    # --- Episodic Memory & RAG APIs ---
    @app.get("/api/memory/history")
    async def memory_history(
        session_id: str | None = Query(default=None),
        limit: int = Query(default=30, ge=1, le=200),
    ) -> dict[str, Any]:
        return {
            "status": memory_service.status_summary(),
            "turns": memory_service.episodic.recent_turns(session_id=session_id, limit=limit),
        }

    @app.post("/api/memory/reindex")
    async def memory_reindex() -> dict[str, Any]:
        count = memory_service.pgvector.reindex_okf_bundle(memory_service.bundle)
        return {
            "pgvector_available": memory_service.pgvector.available,
            "indexed_concepts": count,
        }

    return app


app = create_app()
