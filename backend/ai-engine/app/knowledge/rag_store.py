from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.knowledge.okf import OKFBundle
from app.models import Citation

logger = logging.getLogger(__name__)

VECTOR_DIM = 256
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{2,}")


def local_text_embedding(text: str, dim: int = VECTOR_DIM) -> list[float]:
    """Deterministic L2-normalized hashed bag-of-ngrams embedding for zero-dependency pgvector RAG."""
    vec = [0.0] * dim
    tokens = [t.lower() for t in _TOKEN_RE.findall(text)]
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


class SQLiteEpisodicStore:
    """Persists conversation history, reminders, and citations locally without external dependencies."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    user_text TEXT NOT NULL,
                    assistant_text TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record_turn(
        self,
        session_id: str,
        user_text: str,
        assistant_text: str,
        citations: list[Citation] | None = None,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        cit_json = json.dumps([c.model_dump() for c in (citations or [])])
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO turns (session_id, user_text, assistant_text, citations_json, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (session_id, user_text, assistant_text, cit_json, now),
            )
            conn.commit()

    def recent_turns(self, session_id: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if session_id:
                rows = conn.execute(
                    "SELECT * FROM turns WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM turns ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out = []
        for row in reversed(rows):
            out.append(
                {
                    "id": row["id"],
                    "session_id": row["session_id"],
                    "user_text": row["user_text"],
                    "assistant_text": row["assistant_text"],
                    "citations": json.loads(row["citations_json"] or "[]"),
                    "created_at": row["created_at"],
                }
            )
        return out

    def keyword_search(self, query: str, limit: int = 3) -> list[Citation]:
        tokens = [t.lower() for t in _TOKEN_RE.findall(query) if len(t) >= 3]
        if not tokens:
            return []
        turns = self.recent_turns(limit=100)
        scored: list[tuple[float, dict[str, Any]]] = []
        for turn in turns:
            hay = f"{turn['user_text']} {turn['assistant_text']}".lower()
            hits = sum(1 for tok in set(tokens) if tok in hay)
            if hits > 0:
                scored.append((hits / max(1, len(set(tokens))), turn))
        scored.sort(key=lambda item: item[0], reverse=True)
        citations: list[Citation] = []
        for sc, turn in scored[:limit]:
            citations.append(
                Citation(
                    source_type="episodic",
                    concept_id=f"turn/{turn['id']}",
                    title=f"Past conversation ({turn['created_at'][:10]})",
                    snippet=f"User: {turn['user_text'][:80]} -> Assistant: {turn['assistant_text'][:80]}",
                    score=round(sc, 2),
                )
            )
        return citations


class PGVectorSemanticStore:
    """Optional PostgreSQL + pgvector semantic RAG archive toggled via RAG_ENABLED."""

    def __init__(self, database_url: str, enabled: bool = False) -> None:
        self.database_url = database_url
        self.enabled = enabled and bool(database_url.strip())
        self._available = False
        if self.enabled:
            self._init_db()

    @property
    def available(self) -> bool:
        return self._available

    def _connect(self) -> Any:
        import psycopg  # type: ignore[import-not-found]
        from pgvector.psycopg import register_vector  # type: ignore[import-not-found]

        conn = psycopg.connect(self.database_url, connect_timeout=3)
        register_vector(conn)
        return conn

    def _init_db(self) -> None:
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
                    cur.execute(
                        f"""
                        CREATE TABLE IF NOT EXISTS voxiot_memory_chunks (
                            id TEXT PRIMARY KEY,
                            source_type TEXT NOT NULL,
                            title TEXT NOT NULL,
                            content TEXT NOT NULL,
                            embedding vector({VECTOR_DIM}) NOT NULL,
                            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                        )
                        """
                    )
                conn.commit()
            self._available = True
            logger.info("Connected to PostgreSQL pgvector RAG store")
        except Exception as exc:
            self._available = False
            logger.warning("PGVector store unavailable (%s); continuing in OKF + SQLite mode", exc)

    def upsert_chunk(self, chunk_id: str, source_type: str, title: str, content: str) -> bool:
        if not self._available:
            return False
        vec = local_text_embedding(f"{title}\n{content}")
        try:
            with self._connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO voxiot_memory_chunks (id, source_type, title, content, embedding, updated_at)
                        VALUES (%s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (id) DO UPDATE SET
                            title = EXCLUDED.title,
                            content = EXCLUDED.content,
                            embedding = EXCLUDED.embedding,
                            updated_at = NOW()
                        """,
                        (chunk_id, source_type, title, content, vec),
                    )
                conn.commit()
            return True
        except Exception as exc:
            logger.warning("PGVector upsert failed: %s", exc)
            return False

    def reindex_okf_bundle(self, bundle: OKFBundle) -> int:
        if not self._available:
            return 0
        count = 0
        for cid, concept in bundle.load_concepts().items():
            if self.upsert_chunk(
                chunk_id=f"okf:{cid}",
                source_type="pgvector",
                title=concept.title,
                content=f"{concept.description}\n{concept.body}",
            ):
                count += 1
        return count

    def query(self, text: str, limit: int = 3) -> list[Citation]:
        if not self._available:
            return []
        vec = local_text_embedding(text)
        try:
            with self._connect() as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, title, content, 1 - (embedding <=> %s::vector) AS similarity
                    FROM voxiot_memory_chunks
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (vec, vec, limit),
                )
                rows = cur.fetchall()
            return [
                Citation(
                    source_type="pgvector",
                    concept_id=str(row[0]),
                    title=str(row[1]),
                    snippet=str(row[2])[:180],
                    score=round(float(row[3]), 3),
                )
                for row in rows
            ]
        except Exception as exc:
            logger.warning("PGVector query failed: %s", exc)
            return []
