from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+\.md)\)")


@dataclass(slots=True)
class OKFConcept:
    """Single concept file in an OKF knowledge bundle."""

    concept_id: str  # relative path without .md (e.g. "profile/user")
    rel_path: str  # POSIX relative path (e.g. "profile/user.md")
    frontmatter: dict[str, Any]
    body: str
    raw_content: str
    links: list[str] = field(default_factory=list)

    @property
    def doc_type(self) -> str:
        return str(self.frontmatter.get("type", "")).strip()

    @property
    def title(self) -> str:
        return str(self.frontmatter.get("title") or self.concept_id)

    @property
    def description(self) -> str:
        return str(self.frontmatter.get("description", ""))

    @property
    def tags(self) -> list[str]:
        raw = self.frontmatter.get("tags") or []
        return [str(t) for t in raw] if isinstance(raw, list) else [str(raw)]


@dataclass(slots=True)
class ValidationIssue:
    path: str
    severity: str  # error | warning
    message: str


def parse_frontmatter(raw: str) -> tuple[dict[str, Any] | None, str]:
    """Extract YAML frontmatter dict (or None if absent) and markdown body."""
    match = _FRONTMATTER_RE.match(raw)
    if not match:
        return None, raw
    loaded = yaml.safe_load(match.group(1))
    if loaded is None:
        loaded = {}
    if not isinstance(loaded, dict):
        raise ValueError("YAML frontmatter must be a mapping")
    return loaded, raw[match.end() :]


def render_concept_markdown(frontmatter: dict[str, Any], body: str) -> str:
    yaml_str = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    return f"---\n{yaml_str}\n---\n\n{body.lstrip()}"


def extract_relative_links(rel_path: str, body: str) -> list[str]:
    """Resolve relative .md links in a file into normalized OKF concept IDs."""
    base_dir = Path(rel_path).parent
    resolved: list[str] = []
    for href in _MD_LINK_RE.findall(body):
        if href.startswith(("http://", "https://", "#")):
            continue
        clean = href.split("#", 1)[0]
        target = (base_dir / clean).as_posix()
        # Normalize .. segments safely without touching the filesystem
        parts: list[str] = []
        for seg in target.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(seg)
        norm = "/".join(parts)
        if norm.endswith(".md"):
            norm = norm[:-3]
        if norm and norm not in resolved:
            resolved.append(norm)
    return resolved


class OKFBundle:
    """Loads, validates, queries, and mutates a Google Open Knowledge Format (okf.md) directory."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def ensure_initialized(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        root_index = self.root / "index.md"
        if not root_index.exists():
            root_index.write_text(
                '---\nokf_version: "0.3"\ntitle: VoxIoT Personal Knowledge Base\n---\n\n'
                "# VoxIoT Personal Knowledge Base\n",
                encoding="utf-8",
            )
        log_file = self.root / "log.md"
        if not log_file.exists():
            now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            log_file.write_text(
                f"# Knowledge Base Change Log\n\n- `{now}` — Initialized OKF bundle.\n",
                encoding="utf-8",
            )

    def _safe_resolve(self, rel_path: str) -> Path:
        clean = rel_path.replace("\\", "/").lstrip("/")
        if not clean.endswith(".md"):
            clean += ".md"
        target = (self.root / clean).resolve()
        if not str(target).startswith(str(self.root)):
            raise ValueError(f"Path traversal blocked: {rel_path}")
        return target

    def list_all_files(self) -> list[Path]:
        if not self.root.exists():
            return []
        return sorted(p for p in self.root.rglob("*.md") if p.is_file())

    def load_concepts(self) -> dict[str, OKFConcept]:
        concepts: dict[str, OKFConcept] = {}
        for path in self.list_all_files():
            rel = path.relative_to(self.root).as_posix()
            if path.name in ("index.md", "log.md"):
                continue
            raw = path.read_text(encoding="utf-8")
            try:
                fm, body = parse_frontmatter(raw)
            except Exception:
                fm, body = {}, raw
            concept_id = rel[:-3]
            concepts[concept_id] = OKFConcept(
                concept_id=concept_id,
                rel_path=rel,
                frontmatter=fm or {},
                body=body.strip(),
                raw_content=raw,
                links=extract_relative_links(rel, body),
            )
        return concepts

    def read_root_index(self) -> str:
        idx = self.root / "index.md"
        return idx.read_text(encoding="utf-8") if idx.exists() else ""

    def read_log(self) -> str:
        log_path = self.root / "log.md"
        return log_path.read_text(encoding="utf-8") if log_path.exists() else ""

    def read_file(self, rel_path: str) -> dict[str, Any]:
        target = self._safe_resolve(rel_path)
        if not target.exists():
            raise FileNotFoundError(rel_path)
        raw = target.read_text(encoding="utf-8")
        fm: dict[str, Any] | None = None
        body = raw
        try:
            fm, body = parse_frontmatter(raw)
        except Exception:
            fm = None
        rel = target.relative_to(self.root).as_posix()
        return {
            "path": rel,
            "concept_id": rel[:-3],
            "frontmatter": fm,
            "body": body,
            "raw": raw,
            "links": extract_relative_links(rel, body),
        }

    def write_file(
        self,
        rel_path: str,
        raw_content: str,
        actor: str = "user:dashboard",
        log_note: str | None = None,
    ) -> dict[str, Any]:
        target = self._safe_resolve(rel_path)
        rel = target.relative_to(self.root).as_posix()

        # Enforce OKF conformance before saving
        if rel == "index.md":
            fm, _ = parse_frontmatter(raw_content)
            if not fm or not fm.get("okf_version"):
                raise ValueError("Root index.md must declare okf_version in YAML frontmatter")
        elif target.name == "index.md":
            fm, _ = parse_frontmatter(raw_content)
            if fm is not None:
                raise ValueError("Subordinate index.md files must not contain YAML frontmatter")
        elif target.name != "log.md":
            fm, _ = parse_frontmatter(raw_content)
            if not fm or not str(fm.get("type", "")).strip():
                raise ValueError("OKF concept files must include YAML frontmatter with a non-empty 'type'")

        target.parent.mkdir(parents=True, exist_ok=True)
        existed = target.exists()
        target.write_text(raw_content, encoding="utf-8")
        self._ensure_directory_index_entry(target)
        if target.name != "log.md":
            action = "Updated" if existed else "Created"
            self.append_log(log_note or f"{action} `{rel}` via `{actor}`.")
        return self.read_file(rel)

    def upsert_concept(
        self,
        rel_path: str,
        doc_type: str,
        title: str,
        description: str,
        body: str,
        tags: list[str] | None = None,
        actor: str = "agent:voxiot-consolidator",
        log_note: str | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        fm: dict[str, Any] = {
            "type": doc_type,
            "title": title,
            "description": description,
            "tags": tags or [],
            "status": "active",
            "generated": {"by": actor, "at": now},
        }
        raw = render_concept_markdown(fm, body)
        return self.write_file(rel_path, raw, actor=actor, log_note=log_note)

    def append_log(self, entry: str) -> None:
        self.ensure_initialized()
        log_path = self.root / "log.md"
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        existing = log_path.read_text(encoding="utf-8").rstrip()
        updated = f"{existing}\n- `{now}` — {entry}\n"
        log_path.write_text(updated, encoding="utf-8")

    def _ensure_directory_index_entry(self, concept_file: Path) -> None:
        if concept_file.name in ("index.md", "log.md"):
            return
        parent = concept_file.parent
        if parent == self.root:
            return
        idx = parent / "index.md"
        link_target = f"./{concept_file.name}"
        if not idx.exists():
            heading = parent.name.replace("-", " ").title()
            idx.write_text(
                f"# {heading}\n\n- [{concept_file.stem}]({link_target})\n",
                encoding="utf-8",
            )
            return
        content = idx.read_text(encoding="utf-8")
        if link_target not in content:
            idx.write_text(
                content.rstrip() + f"\n- [{concept_file.stem}]({link_target})\n",
                encoding="utf-8",
            )

    def validate(self) -> list[ValidationIssue]:
        """Validate the OKF directory against okf.md v0.3 conformance rules."""
        issues: list[ValidationIssue] = []
        if not self.root.exists():
            return [ValidationIssue(path=".", severity="error", message="Knowledge directory does not exist")]

        root_index = self.root / "index.md"
        if not root_index.exists():
            issues.append(ValidationIssue(path="index.md", severity="error", message="Missing root index.md"))

        for path in self.list_all_files():
            rel = path.relative_to(self.root).as_posix()
            raw = path.read_text(encoding="utf-8")
            try:
                fm, _ = parse_frontmatter(raw)
            except Exception as exc:
                issues.append(
                    ValidationIssue(path=rel, severity="error", message=f"Invalid YAML frontmatter: {exc}")
                )
                continue

            if rel == "index.md":
                if not fm or not str(fm.get("okf_version", "")).strip():
                    issues.append(
                        ValidationIssue(
                            path=rel,
                            severity="error",
                            message="Root index.md must declare okf_version in YAML frontmatter",
                        )
                    )
            elif path.name == "index.md":
                if fm is not None:
                    issues.append(
                        ValidationIssue(
                            path=rel,
                            severity="error",
                            message="Subordinate index.md files must not contain YAML frontmatter",
                        )
                    )
            elif path.name == "log.md":
                continue
            else:
                if not fm or not str(fm.get("type", "")).strip():
                    issues.append(
                        ValidationIssue(
                            path=rel,
                            severity="error",
                            message="Concept file must have YAML frontmatter with non-empty 'type'",
                        )
                    )

        return issues

    def tree_summary(self) -> dict[str, Any]:
        concepts = self.load_concepts()
        issues = self.validate()
        files = []
        for path in self.list_all_files():
            rel = path.relative_to(self.root).as_posix()
            cid = rel[:-3]
            c = concepts.get(cid)
            files.append(
                {
                    "path": rel,
                    "concept_id": cid,
                    "reserved": path.name in ("index.md", "log.md"),
                    "type": c.doc_type if c else ("index" if path.name == "index.md" else "log"),
                    "title": c.title if c else rel,
                    "description": c.description if c else "",
                    "tags": c.tags if c else [],
                    "links": c.links if c else [],
                }
            )
        return {
            "root": str(self.root),
            "valid": not any(i.severity == "error" for i in issues),
            "issue_count": len(issues),
            "issues": [{"path": i.path, "severity": i.severity, "message": i.message} for i in issues],
            "files": files,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a VoxIoT OKF knowledge bundle.")
    parser.add_argument("--validate", required=True, help="Path to OKF knowledge directory")
    args = parser.parse_args(argv)

    bundle = OKFBundle(Path(args.validate))
    issues = bundle.validate()
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        for err in errors:
            print(f"[OKF ERROR] {err.path}: {err.message}", file=sys.stderr)
        return 1
    concepts = bundle.load_concepts()
    print(f"[OKF OK] Validated {len(concepts)} concepts in {bundle.root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
