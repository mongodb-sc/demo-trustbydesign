"""Parsed document -> `tbd_documents` record + `tbd_chunks` records (shared by seed and upload)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.errors import AppError
from app.modules.trust_by_design.adapters import ParsedDoc
from app.modules.trust_by_design.chunker import chunk

CONTROLS = "tbd_master_controls"
REQUIREMENTS = "tbd_requirements"
DOCUMENTS = "tbd_documents"
CHUNKS = "tbd_chunks"
ASSESSMENTS = "tbd_assessments"

KNOWN_ORGS = {"HPG": "Helvetia Precision Group", "BF": "Brightmoor Foods"}


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")


def build_document(
    parsed: ParsedDoc,
    file_name: str,
    *,
    source: str,
    org_id: str | None = None,
    org_name: str | None = None,
    ingested_at: datetime | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    meta = parsed.meta
    doc_id = meta.get("Document ID") or slug(Path(file_name).stem)
    org_id = org_id or (doc_id.split("-")[0] if meta.get("Document ID") else None)
    if not org_id:
        raise AppError(
            "ORG_REQUIRED",
            f"Could not tell which organization {file_name} belongs to.",
            "Pick an organization (or enter a new one) before uploading.",
            400,
        )
    org_name = org_name or meta.get("Organization") or KNOWN_ORGS.get(org_id) or org_id
    control = [f"{k}: {v}" for k, v in meta.items() if k not in ("Organization", "Subtitle")]
    # Header metadata (owner, version, review cycle) is itself evidence for some controls.
    sections = [{"section_path": "Document control", "text": "\n".join(control)}] if control else []
    sections += [
        {"section_path": c["section_path"], "text": c["text"]} for c in chunk(parsed.blocks)
    ]
    chunks = [
        {"_id": f"{doc_id}#{n:03d}", "doc_id": doc_id, "org_id": org_id, "ord": n, **c}
        for n, c in enumerate(sections)
    ]
    doc = {
        "_id": doc_id,
        "org_id": org_id,
        "org_name": org_name,
        "title": meta.get("Title") or Path(file_name).stem,
        "version": meta.get("Version"),
        "owner": meta.get("Policy owner") or meta.get("Owner"),
        "file_name": file_name,
        "format": parsed.format,
        "source": source,
        "ingested_at": ingested_at,
        "chunk_count": len(chunks),
    }
    return doc, chunks
