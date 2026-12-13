from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from app.knowledge.okf import OKFBundle, OKFConcept, render_concept_markdown
from app.models import Citation

logger = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[a-zA-Z0-9_-]{3,}")
_STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "this",
    "with",
    "you",
    "your",
    "from",
    "have",
    "what",
    "about",
    "can",
    "please",
    "tell",
    "give",
    "are",
    "was",
    "will",
    "how",
}

_REMINDER_PATTERNS = [
    re.compile(r"(?:remind me to|remind me about|add a? ?reminder(?: to)?|don'?t forget to)\s+(.+)", re.I),
    re.compile(r"(?:add task|todo:?)\s+(.+)", re.I),
]
_MEMORY_PATTERNS = [
    re.compile(r"(?:remember that|please remember|note that|save this:?)\s+(.+)", re.I),
]


def _tokenize(text: str) -> set[str]:
    return {w.lower() for w in _WORD_RE.findall(text) if w.lower() not in _STOPWORDS}


class OKFRetriever:
    """Progressive-disclosure retriever traversing OKF index.md, concepts, and relative links."""

    def __init__(self, bundle: OKFBundle, max_concepts: int = 4) -> None:
        self.bundle = bundle
        self.max_concepts = max_concepts

    def retrieve(self, query: str) -> tuple[str, list[Citation]]:
        concepts = self.bundle.load_concepts()
        if not concepts:
            return "", []

        query_tokens = _tokenize(query)
        today_id = f"daily/{datetime.now(UTC).strftime('%Y-%m-%d')}"

        # Baseline personal identity concepts always included at low weight
        pinned_ids = [cid for cid in ("profile/user", "profile/persona", today_id) if cid in concepts]
        scored: list[tuple[float, str]] = []

        for cid, concept in concepts.items():
            title_toks = _tokenize(concept.title)
            tag_toks = _tokenize(" ".join(concept.tags))
            desc_toks = _tokenize(concept.description)
            body_toks = _tokenize(concept.body)

            score = 0.0
            if query_tokens:
                score += 3.0 * len(query_tokens & title_toks)
                score += 2.5 * len(query_tokens & tag_toks)
                score += 1.5 * len(query_tokens & desc_toks)
                score += 0.5 * len(query_tokens & body_toks)
            if cid in pinned_ids:
                score += 1.0
            if score > 0:
                scored.append((score, cid))

        scored.sort(key=lambda item: item[0], reverse=True)

        selected_ids: list[str] = []
        scores_map: dict[str, float] = {}
        for sc, cid in scored:
            if len(selected_ids) >= self.max_concepts:
                break
            selected_ids.append(cid)
            scores_map[cid] = sc

        # 1-hop graph expansion via explicit OKF Markdown links
        if selected_ids and len(selected_ids) < self.max_concepts + 1:
            top_concept = concepts[selected_ids[0]]
            for linked_id in top_concept.links:
                if linked_id in concepts and linked_id not in selected_ids:
                    selected_ids.append(linked_id)
                    scores_map[linked_id] = round(scores_map[selected_ids[0]] * 0.5, 2)
                    break

        context_blocks: list[str] = []
        citations: list[Citation] = []

        for cid in selected_ids:
            c: OKFConcept = concepts[cid]
            trimmed_body = c.body[:1000]
            context_blocks.append(
                f"#### [{c.title}] (`{c.rel_path}`, type={c.doc_type})\n{trimmed_body}"
            )
            citations.append(
                Citation(
                    source_type="okf",
                    concept_id=cid,
                    title=c.title,
                    snippet=c.description or trimmed_body[:140],
                    score=round(scores_map.get(cid, 1.0), 2),
                )
            )

        return "\n\n".join(context_blocks), citations


class OKFConsolidator:
    """Autonomous LLM-wiki memory writer updating daily OKF logs and personal notes."""

    def __init__(self, bundle: OKFBundle) -> None:
        self.bundle = bundle

    def extract_and_persist(self, user_text: str) -> list[str]:
        """Inspect a user utterance for explicit reminders or memory facts and persist to OKF."""
        updates: list[str] = []
        cleaned = user_text.strip()
        if not cleaned:
            return updates

        for pattern in _REMINDER_PATTERNS:
            m = pattern.search(cleaned)
            if m:
                item = m.group(1).strip().rstrip(".")
                if item:
                    self.add_daily_entry(section="Reminders", entry=f"- [ ] {item}")
                    updates.append(f"reminder:{item}")
                return updates

        for pattern in _MEMORY_PATTERNS:
            m = pattern.search(cleaned)
            if m:
                fact = m.group(1).strip().rstrip(".")
                if fact:
                    self.add_daily_entry(section="Notes", entry=f"- {fact}")
                    updates.append(f"note:{fact}")
                return updates

        return updates

    def add_daily_entry(self, section: str, entry: str, date_str: str | None = None) -> str:
        """Append a reminder or note into today's OKF daily log, creating it if absent."""
        day = date_str or datetime.now(UTC).strftime("%Y-%m-%d")
        rel_path = f"daily/{day}.md"
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        try:
            existing = self.bundle.read_file(rel_path)
            fm = existing["frontmatter"] or {}
            body = existing["body"].rstrip()
        except FileNotFoundError:
            fm = {
                "type": "daily_log",
                "title": f"Daily Log {day}",
                "description": f"Day-to-day reminders, tasks, and notes for {day}.",
                "tags": ["daily", "reminders", "tasks"],
                "status": "active",
            }
            body = f"# {day}\n\n## Reminders\n\n## Notes"

        fm["generated"] = {"by": "agent:voxiot-consolidator", "at": now}
        header = f"## {section}"
        if header in body:
            parts = body.split(header, 1)
            after = parts[1]
            # Insert entry right at the end of this section (before next '## ' if any)
            next_idx = after.find("\n## ")
            if next_idx == -1:
                new_body = f"{parts[0]}{header}{after.rstrip()}\n{entry}\n"
            else:
                sec_body = after[:next_idx].rstrip()
                rest = after[next_idx:]
                new_body = f"{parts[0]}{header}{sec_body}\n{entry}\n{rest}"
        else:
            new_body = f"{body}\n\n{header}\n{entry}\n"

        raw = render_concept_markdown(fm, new_body)
        self.bundle.write_file(
            rel_path,
            raw,
            actor="agent:voxiot-consolidator",
            log_note=f"Added {section.lower()} entry to `{rel_path}`: {entry}",
        )
        return rel_path
