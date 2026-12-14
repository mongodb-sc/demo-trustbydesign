"""Seed: bundled master set + sample policy documents, parsed with the same adapters as upload."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

from app.modules.trust_by_design.adapters import SUPPORTED, parse
from app.modules.trust_by_design.ingest import (
    ASSESSMENTS,
    CHUNKS,
    CONTROLS,
    DOCUMENTS,
    REQUIREMENTS,
    build_document,
)
from app.modules.trust_by_design.master import load_master

DATA_DIR = Path(__file__).parent / "data"
MASTER_FILE = "Master_Policies.xlsx"

embed_fields = {
    REQUIREMENTS: ["control_title", "text"],
    CHUNKS: ["section_path", "text"],
}


def collections() -> list[str]:
    return [CONTROLS, REQUIREMENTS, DOCUMENTS, CHUNKS, ASSESSMENTS]


def generate(rng: random.Random) -> dict[str, list[dict[str, Any]]]:
    # Data comes from the bundled files, so `rng` is unused and the output is deterministic.
    controls, requirements = load_master((DATA_DIR / MASTER_FILE).read_bytes())
    documents: list[dict[str, Any]] = []
    chunks: list[dict[str, Any]] = []
    for path in sorted(DATA_DIR.iterdir()):
        if path.suffix.lower() not in SUPPORTED:
            continue
        doc, doc_chunks = build_document(
            parse(path.name, path.read_bytes()), path.name, source="seed"
        )
        documents.append(doc)
        chunks.extend(doc_chunks)
    return {
        CONTROLS: controls,
        REQUIREMENTS: requirements,
        DOCUMENTS: documents,
        CHUNKS: chunks,
        ASSESSMENTS: [],
    }
