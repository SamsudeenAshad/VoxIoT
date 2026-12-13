from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from app.knowledge.okf import OKFBundle
from app.knowledge.rag_store import PGVectorSemanticStore, SQLiteEpisodicStore
from app.knowledge.retriever import OKFConsolidator, OKFRetriever
from app.models import Citation
from app.pipeline.orchestrator import RetrievedContext

logger = logging.getLogger(__name__)


def _resolve_knowledge_dir(configured: Path) -> Path:
    if configured.is_absolute():
        return configured
    if configured.exists():
        return configured.resolve()
    # Support running from backend/ai-engine/ during local dev
    repo_relative = (Path.cwd().parent.parent / configured).resolve()
    if repo_relative.exists():
        return repo_relative
    return configured.resolve()


class PersonalMemoryService:
    """Hybrid Tier-2 (OKF Markdown) + Tier-3 (SQLite / Optional PGVector) ContextHook."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        kb_dir = _resolve_knowledge_dir(settings.okf_knowledge_dir)
        self.bundle = OKFBundle(kb_dir)
        self.bundle.ensure_initialized()
        self.retriever = OKFRetriever(self.bundle)
        self.consolidator = OKFConsolidator(self.bundle)
        self.episodic = SQLiteEpisodicStore(settings.local_state_db)
        self.pgvector = PGVectorSemanticStore(
            database_url=settings.database_url,
            enabled=settings.rag_enabled,
        )
        if self.pgvector.available:
            indexed = self.pgvector.reindex_okf_bundle(self.bundle)
            logger.info("Indexed %d OKF concepts into pgvector", indexed)

    async def retrieve(self, query: str, session_id: str) -> RetrievedContext:
        okf_text, citations = self.retriever.retrieve(query)

        # Tier-3 semantic/episodic recall
        extra_citations: list[Citation] = []
        if self.pgvector.available:
            extra_citations = self.pgvector.query(query, limit=2)
        else:
            extra_citations = self.episodic.keyword_search(query, limit=2)

        sections: list[str] = [
            f"Current UTC timestamp: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}"
        ]
        if okf_text:
            sections.append(okf_text)
        if extra_citations:
            recalls = "\n".join(
                f"- [{c.source_type}] {c.title}: {c.snippet}" for c in extra_citations
            )
            sections.append(f"#### Past Episodic & Archive Recall\n{recalls}")
            citations.extend(extra_citations)

        return RetrievedContext(
            system_context="\n\n".join(sections),
            citations=citations,
        )

    async def on_turn_complete(
        self, session_id: str, user_text: str, assistant_text: str
    ) -> None:
        self.episodic.record_turn(session_id, user_text, assistant_text)
        updates = self.consolidator.extract_and_persist(user_text)
        if updates:
            logger.info("OKF consolidator persisted updates: %s", updates)
        if self.pgvector.available:
            ts = datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")
            self.pgvector.upsert_chunk(
                chunk_id=f"turn:{session_id}:{ts}",
                source_type="pgvector",
                title=f"Conversation ({datetime.now(UTC).strftime('%Y-%m-%d')})",
                content=f"User: {user_text}\nAssistant: {assistant_text}",
            )
            if updates:
                self.pgvector.reindex_okf_bundle(self.bundle)

    def status_summary(self) -> dict[str, Any]:
        tree = self.bundle.tree_summary()
        return {
            "okf_root": tree["root"],
            "okf_valid": tree["valid"],
            "okf_file_count": len(tree["files"]),
            "rag_enabled": self.settings.rag_enabled,
            "pgvector_available": self.pgvector.available,
            "sqlite_path": str(self.episodic.db_path),
        }
