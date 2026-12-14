import io
import random
from typing import Any, cast

import pytest

from app.core.errors import AppError
from app.modules.trust_by_design import seed
from app.modules.trust_by_design.adapters import Block, parse
from app.modules.trust_by_design.chunker import chunk, split_long
from app.modules.trust_by_design.ingest import CHUNKS, CONTROLS, DOCUMENTS, REQUIREMENTS
from app.modules.trust_by_design.master import load_master, split_requirements

DATA = seed.DATA_DIR


def make_pdf(lines: list[str]) -> bytes:
    content = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def test_master_set_splits_into_requirements():
    controls, reqs = load_master((DATA / "Master_Policies.xlsx").read_bytes())
    assert len(controls) == 50
    assert len(reqs) == 111
    stop = next(c for c in controls if c["_id"] == "MP-033")
    assert stop["requirement_ids"] == ["MP-033-R1", "MP-033-R2"]
    assert stop["weight"] == 2
    r2 = next(r for r in reqs if r["_id"] == "MP-033-R2")
    assert r2["text"].startswith("The organization must define a maximum time to stop")
    assert r2["control_title"] == "Stop Capability"


def test_sentence_without_must_extends_previous_requirement():
    assert split_requirements("Agents must log. Logs are kept. Owners must review them.") == [
        "Agents must log. Logs are kept.",
        "Owners must review them.",
    ]


def test_master_set_missing_column_is_rejected():
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["Policy ID", "Category", "Policy Title", "Policy Statement"])
    ws.append(["MP-1", "Cat", "Title", "Agents must log."])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(AppError) as e:
        load_master(buf.getvalue())
    assert e.value.code == "MASTER_SET_INVALID"
    assert "Criticality" in e.value.message


def test_docx_header_table_becomes_metadata():
    doc = parse(
        "HPG-POL-AI-001.docx", (DATA / "HPG-POL-AI-001_AI_Governance_Policy_v3.2.docx").read_bytes()
    )
    assert doc.meta["Document ID"] == "HPG-POL-AI-001"
    assert doc.meta["Organization"] == "Helvetia Precision Group"
    assert doc.meta["Title"] == "AI Governance Policy"
    assert doc.blocks[0] == Block("heading", "1. Purpose, scope and acceptable use", 1)
    assert any(b.kind == "table_row" and b.text.startswith("Agent Owner — ") for b in doc.blocks)


def test_pptx_slide_includes_body_and_notes():
    from pptx import Presentation

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    title, body = slide.shapes.title, slide.placeholders[1]
    notes = slide.notes_slide.notes_text_frame
    assert title is not None and notes is not None
    title.text_frame.text = "Agent stop control"
    cast(Any, body).text_frame.text = "Kill switch reachable in 60 seconds"
    notes.text = "Tested quarterly"
    buf = io.BytesIO()
    prs.save(buf)
    doc = parse("deck.pptx", buf.getvalue())
    assert doc.format == "pptx"
    assert doc.blocks == [
        Block(
            "slide",
            "Kill switch reachable in 60 seconds\nNotes: Tested quarterly",
            1,
            "Slide 1: Agent stop control",
        )
    ]


def test_pdf_and_txt_detect_headings_clauses_and_metadata():
    lines = ["Document ID: ACME-POL-1", "1. Stopping", "1.1 Stop. Agents must stop in a minute."]
    for name, data in [("p.pdf", make_pdf(lines)), ("p.txt", "\n".join(lines).encode())]:
        doc = parse(name, data)
        assert doc.meta["Document ID"] == "ACME-POL-1", name
        assert [(b.kind, b.text) for b in doc.blocks] == [
            ("heading", "1. Stopping"),
            ("para", "1.1 Stop. Agents must stop in a minute."),
        ], name


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [("x.exe", b"MZ", "UNSUPPORTED_FILE"), ("empty.txt", b"  \n", "NO_TEXT_EXTRACTED")],
)
def test_unusable_files_are_rejected(name: str, data: bytes, code: str):
    with pytest.raises(AppError) as e:
        parse(name, data)
    assert e.value.code == code


def test_numbered_clause_is_one_chunk_with_section_path():
    doc = parse("p.docx", (DATA / "HPG-POL-AI-001_AI_Governance_Policy_v3.2.docx").read_bytes())
    stop = [c for c in chunk(doc.blocks) if "8.1" in c["section_path"]]
    assert len(stop) == 1
    assert stop[0]["section_path"] == "8 Stopping and escalation › 8.1 Stop capability"
    assert stop[0]["text"].startswith("8.1 Stop capability. Every agent must be stoppable")


def test_long_text_splits_on_sentences_with_overlap():
    text = " ".join(f"Sentence number {i} is here." for i in range(40))
    pieces = split_long(text, max_chars=200)
    assert len(pieces) > 1
    assert all(len(p) <= 200 for p in pieces)
    last_sentence = pieces[0].rsplit(". ", 1)[-1]
    assert pieces[1].startswith(last_sentence)


def test_seed_is_deterministic_and_complete():
    a = seed.generate(random.Random(1))
    assert a == seed.generate(random.Random(2))
    assert (len(a[CONTROLS]), len(a[REQUIREMENTS]), len(a[DOCUMENTS])) == (50, 111, 4)
    orgs = {d["_id"]: (d["org_id"], d["org_name"]) for d in a[DOCUMENTS]}
    assert orgs["BF-STD-IT-021"] == ("BF", "Brightmoor Foods")
    for c in a[CHUNKS]:
        assert orgs[c["doc_id"]][0] == c["org_id"]
    first = next(c for c in a[CHUNKS] if c["_id"] == "HPG-POL-AI-001#000")
    assert first["section_path"] == "Document control"
    assert "Review cycle: Every 12 months" in first["text"]
