import httpx
import pytest
import respx

from app.core.jobs import Job
from app.core.llm import ChatProvider
from app.modules.trust_by_design import scoring
from app.modules.trust_by_design.ingest import ASSESSMENTS, CONTROLS, DOCUMENTS, REQUIREMENTS
from app.modules.trust_by_design.scoring import (
    band,
    band_counts,
    build_controls,
    judge_requirement,
    overall_pct,
    rerank_verdict,
    run_assessment,
    validate_quote,
)
from app.modules.trust_by_design.tests.fakes import FakeDb, FakeProvider

BASE = "https://llm.example.com/v1"
REQ = {
    "_id": "MP-033-R1",
    "control_id": "MP-033",
    "control_title": "Stop Capability",
    "category": "Reversibility & Human Oversight",
    "text": "Every AI agent must be stoppable quickly by a named person.",
}
PASSAGE = "8.1 Stop capability. Every agent must be stoppable by a named person within one minute."


def evidence(score: float | None = 0.9) -> list[dict]:
    return [
        {"chunk_id": "D#001", "doc_id": "D", "section_path": "1", "text": "Unrelated text.",
         "rerank_score": score, "cited": False},
        {"chunk_id": "D#017", "doc_id": "D", "section_path": "8.1", "text": PASSAGE,
         "rerank_score": 0.5, "cited": False},
    ]  # fmt: skip


def chat() -> ChatProvider:
    return ChatProvider("sk-test-key-123456", "m1", BASE, "chat_completions", backoff=0, retries=0)


def reply(payload: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": payload}}]})


@pytest.mark.parametrize(
    ("pct", "expected"),
    [(100, "High"), (80, "High"), (79.9, "Partial"), (50, "Partial"), (49.9, "Low"),
     (20, "Low"), (19.9, "Gap"), (0, "Gap")],
)  # fmt: skip
def test_band_boundaries(pct: float, expected: str):
    assert band(pct) == expected


def test_overall_is_weighted_by_criticality():
    controls = [
        {"pct": 100.0, "weight": 2, "band": "High"},
        {"pct": 40.0, "weight": 1, "band": "Low"},
    ]
    assert overall_pct(controls) == 80.0
    assert band_counts(controls) == {"High": 1, "Partial": 0, "Low": 1, "Gap": 0}


def test_rerank_verdict_thresholds():
    assert rerank_verdict(scoring.RERANK_MET, True) == "met"
    assert rerank_verdict(scoring.RERANK_PARTIAL, True) == "partial"
    assert rerank_verdict(scoring.RERANK_PARTIAL - 0.01, True) == "missing"
    assert rerank_verdict(None, True) == "partial"
    assert rerank_verdict(None, False) == "missing"


def test_quote_keeps_longest_fragment_as_written_in_the_passage():
    text = "Logs are kept 7 years. The agent’s owner can’t edit them."
    stitched = "Logs are kept 7 years.\nThe agent's owner can't edit them."
    assert validate_quote(stitched, [text]) == "The agent’s owner can’t edit them."
    assert validate_quote("Logs are kept 7 years ... nope", [text]) == "Logs are kept 7 years"
    assert validate_quote("A sentence that is not there.", [text]) is None


@respx.mock
async def test_llm_verdict_with_cited_evidence_first_and_validated_quote():
    respx.post(f"{BASE}/chat/completions").mock(
        return_value=reply(
            '{"verdict": "met", "rationale": "Stop within a minute.", "missing_note": "x",'
            ' "cited_chunk_ids": ["D#017"],'
            ' "quote": "stoppable by a named person within one minute"}'
        )
    )
    out = await judge_requirement(chat(), REQ, evidence())
    assert (out["verdict"], out["judge"], out["score"]) == ("met", "llm", 1.0)
    assert out["missing_note"] == ""
    assert out["quote"] == "stoppable by a named person within one minute"
    assert [e["chunk_id"] for e in out["evidence"]] == ["D#017", "D#001"]
    assert out["evidence"][0]["cited"] is True


@respx.mock
async def test_llm_failure_falls_back_to_rerank_verdict():
    respx.post(f"{BASE}/chat/completions").mock(return_value=httpx.Response(500))
    out = await judge_requirement(chat(), REQ, evidence(0.95))
    assert (out["verdict"], out["judge"]) == ("met", "fallback")
    assert out["rationale"].startswith("LLM unavailable.")


async def test_without_llm_or_evidence_the_rerank_verdict_is_used():
    out = await judge_requirement(None, REQ, evidence(0.2))
    assert (out["verdict"], out["judge"]) == ("missing", "rerank")
    empty = await judge_requirement(None, REQ, [])
    assert empty["verdict"] == "missing"
    assert empty["evidence"] == []


def test_controls_roll_up_from_requirement_verdicts():
    controls = [{"_id": "MP-1", "title": "T", "category": "C", "criticality": "High", "weight": 2,
                 "requirement_ids": ["MP-1-R1", "MP-1-R2"]}]  # fmt: skip
    results = {"MP-1-R1": {"verdict": "met"}, "MP-1-R2": {"verdict": "partial"}}
    [c] = build_controls(controls, results)  # type: ignore[arg-type]
    assert (c["pct"], c["band"], c["weight"]) == (75.0, "Partial", 2)


def _seeded_db() -> FakeDb:
    db = FakeDb()
    db[DOCUMENTS].docs = [{"_id": "D", "org_id": "ORG", "org_name": "Org"}]
    db[CONTROLS].docs = [
        {"_id": "MP-1", "title": "A", "category": "Cat A", "criticality": "High", "weight": 2,
         "statement": "s", "requirement_ids": ["MP-1-R1", "MP-1-R2"]},
        {"_id": "MP-2", "title": "B", "category": "Cat B", "criticality": "Medium", "weight": 1,
         "statement": "s", "requirement_ids": ["MP-2-R1"]},
    ]  # fmt: skip
    db[REQUIREMENTS].docs = [
        {"_id": r, "control_id": r[:4], "control_title": "x", "category": cat, "ord": 1,
         "text": r, "embedding": [0.0]}
        for r, cat in [("MP-1-R1", "Cat A"), ("MP-1-R2", "Cat A"), ("MP-2-R1", "Cat B")]
    ]  # fmt: skip
    return db


async def test_assessment_job_scores_every_control(monkeypatch: pytest.MonkeyPatch):
    scores = {"MP-1-R1": 0.95, "MP-1-R2": 0.5, "MP-2-R1": 0.1}

    async def fake_retrieve(db, provider, req, org_id, doc_id=None, explain=False):
        return evidence(scores[req["_id"]]), None, None

    monkeypatch.setattr(scoring, "retrieve_evidence", fake_retrieve)
    db = _seeded_db()
    job = Job(type="assessment")
    await run_assessment(db, FakeProvider(), None, "ORG", job)  # type: ignore[arg-type]

    [run] = db[ASSESSMENTS].docs
    assert (run["status"], run["mode"], run["org_name"]) == ("done", "rerank-only", "Org")
    assert [(c["control_id"], c["pct"]) for c in run["controls"]] == [("MP-1", 75.0), ("MP-2", 0.0)]
    assert run["overall_pct"] == 50.0
    assert [(s.label, s.status) for s in job.steps] == [
        ("Cat A (2 requirements)", "done"),
        ("Cat B (1 requirements)", "done"),
    ]


async def test_failed_assessment_is_recorded(monkeypatch: pytest.MonkeyPatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("atlas down")

    monkeypatch.setattr(scoring, "retrieve_evidence", boom)
    db = _seeded_db()
    with pytest.raises(RuntimeError):
        await run_assessment(db, FakeProvider(), None, "ORG", Job(type="assessment"))  # type: ignore[arg-type]
    assert db[ASSESSMENTS].docs[0]["status"] == "failed"
