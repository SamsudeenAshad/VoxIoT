from __future__ import annotations

from pathlib import Path

import pytest

from app.knowledge.okf import OKFBundle
from app.knowledge.retriever import OKFConsolidator, OKFRetriever


def test_repo_okf_bundle_conforms_strictly() -> None:
    repo_kb = Path(__file__).resolve().parents[3] / "knowledge"
    bundle = OKFBundle(repo_kb)
    issues = bundle.validate()
    errors = [i for i in issues if i.severity == "error"]
    assert errors == [], f"OKF validation errors: {errors}"
    concepts = bundle.load_concepts()
    assert "profile/user" in concepts
    assert "devices/esp32-main" in concepts
    assert "projects/voxiot" in concepts["devices/esp32-main"].links


def test_okf_validator_catches_spec_violations(tmp_path: Path) -> None:
    bundle = OKFBundle(tmp_path)
    bundle.ensure_initialized()

    # Subordinate index.md with frontmatter must fail OKF spec
    sub = tmp_path / "notes"
    sub.mkdir()
    (sub / "index.md").write_text("---\ntype: bad\n---\n# Bad Index\n", encoding="utf-8")
    # Concept missing 'type' must fail OKF spec
    (sub / "missing_type.md").write_text("---\ntitle: Oops\n---\nBody\n", encoding="utf-8")

    issues = bundle.validate()
    paths = {i.path for i in issues}
    assert "notes/index.md" in paths
    assert "notes/missing_type.md" in paths


def test_okf_retriever_and_consolidator(tmp_path: Path) -> None:
    bundle = OKFBundle(tmp_path)
    bundle.ensure_initialized()
    bundle.upsert_concept(
        rel_path="devices/esp32-main.md",
        doc_type="device",
        title="ESP32 Main Node",
        description="CP2102 ESP32 hardware pinout and I2S audio details",
        body="Uses GPIO 2 LED and planned INMP441 I2S microphone.",
        tags=["esp32", "hardware", "i2s"],
    )

    retriever = OKFRetriever(bundle)
    ctx, citations = retriever.retrieve("Tell me about my ESP32 hardware pinout")
    assert "ESP32 Main Node" in ctx
    assert any(c.concept_id == "devices/esp32-main" for c in citations)

    consolidator = OKFConsolidator(bundle)
    updates = consolidator.extract_and_persist("Remind me to order the INMP441 microphone tomorrow")
    assert len(updates) == 1
    assert updates[0].startswith("reminder:")
    assert bundle.validate() == []
    assert "INMP441" in bundle.read_log()

    with pytest.raises(ValueError):
        bundle.write_file("../escape.md", "---\ntype: x\n---\nNope")
