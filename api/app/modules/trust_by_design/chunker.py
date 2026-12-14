"""Section-aware chunking: numbered clauses and headings start new chunks."""

from __future__ import annotations

import re
from typing import TypedDict

from app.modules.trust_by_design.adapters import Block

SEP = " › "
MAX_CHARS = 1200

# "8.1 Stop capability. Every agent must ..." -> ("8.1", "Stop capability")
CLAUSE_RE = re.compile(r"^(\d+(?:\.\d+)+)\.?\s+([^.]{2,80})\.\s+")
_HEADING_NUM = re.compile(r"^(\d+(?:\.\d+)*)\.\s+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


class Chunk(TypedDict):
    section_path: str
    text: str
    ord: int


def heading_label(text: str) -> str:
    return _HEADING_NUM.sub(r"\1 ", text).strip()


def split_long(text: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Pack sentences up to `max_chars`, repeating the last sentence of a piece as overlap."""
    if len(text) <= max_chars:
        return [text]
    sentences: list[str] = []
    for s in _SENTENCE.split(text):
        while len(s) > max_chars:
            sentences.append(s[:max_chars])
            s = s[max_chars:]
        if s:
            sentences.append(s)
    pieces: list[str] = []
    current: list[str] = []
    for s in sentences:
        if current and len(" ".join([*current, s])) > max_chars:
            pieces.append(" ".join(current))
            current = [current[-1]] if len(current) > 1 else []
        current.append(s)
    if current:
        pieces.append(" ".join(current))
    return pieces


def chunk(blocks: list[Block], max_chars: int = MAX_CHARS) -> list[Chunk]:
    chunks: list[Chunk] = []
    headings: list[str] = []
    parts: list[str] = []

    def section(label: str = "") -> str:
        return SEP.join([*headings, label] if label else headings) or "Introduction"

    path = section()

    def flush() -> None:
        if parts:
            for piece in split_long("\n".join(parts), max_chars):
                chunks.append({"section_path": path, "text": piece, "ord": len(chunks)})
            parts.clear()

    for b in blocks:
        if b.kind == "heading":
            flush()
            level = max(1, b.level)
            headings[:] = [*headings[: level - 1], heading_label(b.text)]
            path = section()
        elif b.kind == "slide":
            flush()
            path = section(b.label)
            parts.append(b.text)
            flush()
            path = section()
        else:
            clause = CLAUSE_RE.match(b.text) if b.kind == "para" else None
            if clause:
                flush()
                path = section(f"{clause.group(1)} {clause.group(2).strip()}")
            elif parts and len("\n".join([*parts, b.text])) > max_chars:
                flush()
            parts.append(b.text)
    flush()
    return chunks
