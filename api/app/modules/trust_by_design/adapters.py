"""Document adapters: the bytes of a policy document -> metadata + ordered text blocks.

Each format has its own parser; all produce the same `ParsedDoc` so the chunker and
everything downstream are format-agnostic.
"""

from __future__ import annotations

import io
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from app.core.errors import AppError

BlockKind = Literal["heading", "para", "table_row", "slide"]

SUPPORTED = (".docx", ".pdf", ".pptx", ".txt", ".md")
META_KEYS = ("Document ID", "Version", "Policy owner", "Owner", "Applies to", "Related policy")

_SPACES = re.compile(r"[ \t\u00a0\u2009]+")
_NUM_HEADING = re.compile(r"^\d{1,2}\.?\s+[A-Z][^.]{0,78}$")
_CLAUSE_START = re.compile(r"^\d+(?:\.\d+)+\s+\S")
_BULLET = re.compile(r"^[-*•]\s+")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


@dataclass
class Block:
    kind: BlockKind
    text: str
    level: int = 0
    label: str = ""


@dataclass
class ParsedDoc:
    format: str
    meta: dict[str, str] = field(default_factory=dict)
    blocks: list[Block] = field(default_factory=list)


def clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def parse(file_name: str, data: bytes) -> ParsedDoc:
    ext = Path(file_name).suffix.lower()
    parser = PARSERS.get(ext)
    if parser is None:
        raise AppError(
            "UNSUPPORTED_FILE",
            f"'{ext or file_name}' files are not supported.",
            f"Upload one of: {', '.join(SUPPORTED)}.",
            400,
        )
    try:
        doc = parser(data)
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "UNREADABLE_FILE",
            f"Could not read {file_name} ({type(exc).__name__}).",
            "Check that the file opens in its native application, then retry.",
            400,
        ) from None
    if not any(b.text for b in doc.blocks):
        raise AppError(
            "NO_TEXT_EXTRACTED",
            f"No text could be extracted from {file_name}.",
            "Scanned PDFs and images are not supported yet; upload a text-based file.",
            400,
        )
    return doc


def _apply_preamble(meta: dict[str, str], lines: list[str]) -> None:
    """Short lines before the first heading: an ALL-CAPS organization name, title, subtitle."""
    rest = []
    for line in lines:
        if "Organization" not in meta and line.isupper():
            meta["Organization"] = line.title()
        elif "Title" not in meta:
            meta["Title"] = line
        else:
            rest.append(line)
    if rest:
        meta.setdefault("Subtitle", " ".join(rest))


def _docx(data: bytes) -> ParsedDoc:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(data))
    out = ParsedDoc("docx")
    preamble: list[str] = []
    started = False
    for el in d.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, d)
            text = clean(p.text)
            if not text:
                continue
            style = p.style.name if p.style is not None and p.style.name else ""
            heading = re.match(r"Heading (\d)", style)
            if style == "Title":
                out.meta.setdefault("Title", text)
            elif heading or (_NUM_HEADING.match(text) and len(text) <= 80):
                started = True
                out.blocks.append(Block("heading", text, int(heading.group(1)) if heading else 1))
            elif not started and len(text) < 120 and len(preamble) < 3:
                preamble.append(text)
            else:
                started = True
                out.blocks.append(Block("para", text))
        elif tag == "tbl":
            rows = [[clean(c.text) for c in r.cells] for r in Table(el, d).rows]
            if not started and rows and all(len(r) == 2 for r in rows):
                out.meta.update({k: v for k, v in rows if k and v})
                continue
            for row in rows:
                cells = list(dict.fromkeys(c for c in row if c))
                if cells:
                    out.blocks.append(Block("table_row", " — ".join(cells)))
    if not out.blocks:
        out.blocks = [Block("para", line) for line in preamble]
    _apply_preamble(out.meta, preamble)
    return out


def _text_meta(text: str) -> tuple[dict[str, str], str]:
    """`Key: value` / `Key value` lines for known metadata keys near the top of a text file."""
    meta: dict[str, str] = {}
    head, tail = text[:2000], text[2000:]
    kept = []
    for line in head.splitlines():
        stripped = clean(line)
        for key in META_KEYS:
            m = re.match(rf"^{re.escape(key)}\s*[:\-]?\s+(.+)$", stripped, re.IGNORECASE)
            if m and key not in meta:
                meta[key] = m.group(1).strip()
                break
        else:
            kept.append(line)
    return meta, "\n".join(kept) + tail


def _text_blocks(text: str) -> list[Block]:
    blocks: list[Block] = []
    buf: list[str] = []
    started = False

    def flush() -> None:
        if buf:
            blocks.append(Block("para", " ".join(buf)))
            buf.clear()

    for raw in text.splitlines():
        line = clean(raw)
        if not line:
            flush()
            continue
        md = _MD_HEADING.match(line)
        if md:
            flush()
            started = True
            blocks.append(Block("heading", md.group(2).strip(), len(md.group(1))))
        elif _NUM_HEADING.match(line):
            flush()
            started = True
            blocks.append(Block("heading", line, 1))
        else:
            if _CLAUSE_START.match(line) or _BULLET.match(line) or not started:
                flush()
            buf.append(_BULLET.sub("", line))
    flush()
    return blocks


def _text_doc(fmt: str, text: str) -> ParsedDoc:
    meta, body = _text_meta(text)
    blocks = _text_blocks(body)
    first_heading = next((i for i, b in enumerate(blocks) if b.kind == "heading"), len(blocks))
    preamble = []
    if first_heading < len(blocks):
        while blocks[0].kind == "para" and len(blocks[0].text) < 120 and len(preamble) < 3:
            preamble.append(blocks.pop(0).text)
        has_more_headings = any(b.kind == "heading" for b in blocks[1:])
        if (
            not preamble
            and blocks[0].level == 1
            and has_more_headings
            and not _NUM_HEADING.match(blocks[0].text)
        ):
            meta.setdefault("Title", blocks.pop(0).text)
    _apply_preamble(meta, preamble)
    return ParsedDoc(fmt, meta, blocks)


def _txt(data: bytes) -> ParsedDoc:
    return _text_doc("txt", data.decode("utf-8-sig", errors="replace"))


def _md(data: bytes) -> ParsedDoc:
    return _text_doc("md", data.decode("utf-8-sig", errors="replace"))


def _pdf(data: bytes) -> ParsedDoc:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    return _text_doc("pdf", text)


def _shape_texts(shape: Any) -> Iterator[str]:
    if getattr(shape, "shapes", None) is not None:
        for child in shape.shapes:
            yield from _shape_texts(child)
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        for para in shape.text_frame.paragraphs:
            text = clean("".join(run.text for run in para.runs))
            if text:
                yield text
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            cells = [clean(c.text) for c in row.cells if clean(c.text)]
            if cells:
                yield " — ".join(cells)


def _pptx(data: bytes) -> ParsedDoc:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    out = ParsedDoc("pptx")
    for i, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = clean(title_shape.text_frame.text) if title_shape is not None else ""
        title_id = title_shape.shape_id if title_shape is not None else None
        parts = [t for s in slide.shapes if s.shape_id != title_id for t in _shape_texts(s)]
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = clean(slide.notes_slide.notes_text_frame.text)
            if notes:
                parts.append(f"Notes: {notes}")
        if title and "Title" not in out.meta:
            out.meta["Title"] = title
        text = "\n".join(parts) or title
        if i == 1:
            # Title slides often carry "Document ID: …" / "Version: …" lines.
            slide_meta, text = _text_meta(text)
            out.meta.update({k: v for k, v in slide_meta.items() if k not in out.meta})
            text = text.strip()
            if slide_meta and len(text) < 80:
                if text:
                    out.meta.setdefault("Subtitle", " ".join(text.split()))
                continue
        if text:
            label = f"Slide {i}: {title}" if title else f"Slide {i}"
            out.blocks.append(Block("slide", text, level=i, label=label))
    return out


PARSERS: dict[str, Callable[[bytes], ParsedDoc]] = {
    ".docx": _docx,
    ".pdf": _pdf,
    ".pptx": _pptx,
    ".txt": _txt,
    ".md": _md,
}
