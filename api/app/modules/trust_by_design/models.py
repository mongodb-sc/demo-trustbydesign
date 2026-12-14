from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.core.models import ApiModel

Band = Literal["High", "Partial", "Low", "Gap"]
Verdict = Literal["met", "partial", "missing"]


class OrgRequest(BaseModel):
    org_id: str
    explain: bool = False


class ControlRequest(BaseModel):
    org_id: str
    control_id: str
    explain: bool = False


class EvidenceRequest(BaseModel):
    org_id: str
    req_id: str
    doc_id: str | None = None
    explain: bool = False


class ExplainRequest(BaseModel):
    explain: bool = False


class OrgSummary(ApiModel):
    org_id: str
    org_name: str
    doc_count: int
    latest_pct: float | None = None
    latest_run_at: datetime | None = None


class Evidence(ApiModel):
    chunk_id: str
    doc_id: str
    section_path: str
    text: str
    fusion_score: float | None = None
    rerank_score: float | None = None
    cited: bool = False


class RequirementResult(ApiModel):
    req_id: str
    text: str
    verdict: Verdict
    score: float
    judge: Literal["llm", "rerank", "fallback"]
    rationale: str
    missing_note: str
    quote: str | None = None
    evidence: list[Evidence]


class ControlResult(ApiModel):
    control_id: str
    title: str
    category: str
    criticality: str
    weight: int
    pct: float
    band: Band
    statement: str = ""
    run_id: str = ""
    run_at: datetime | None = None
    mode: str = ""
    requirements: list[RequirementResult]


class RunInfo(ApiModel):
    id: str
    org_id: str
    org_name: str
    run_at: datetime
    status: Literal["running", "done", "failed"]
    mode: Literal["llm", "rerank-only"]
    model: str | None = None
    overall_pct: float | None = None
    band_counts: dict[str, int] = {}
    doc_ids: list[str] = []


class CategoryRow(ApiModel):
    category: str
    pct: float
    controls: int
    gaps: int


class ControlRow(ApiModel):
    control_id: str
    title: str
    category: str
    criticality: str
    weight: int
    pct: float
    band: Band
    met: int
    partial: int
    missing: int


class GapRow(ApiModel):
    control_id: str
    title: str
    pct: float
    band: Band


class Summary(ApiModel):
    run: RunInfo | None = None
    categories: list[CategoryRow] = []
    controls: list[ControlRow] = []
    top_gaps: list[GapRow] = []


class CompareCell(ApiModel):
    org_id: str
    org_name: str
    pct: float
    band: Band


class CompareRow(ApiModel):
    control_id: str
    title: str
    category: str
    criticality: str
    cells: list[CompareCell]


class MasterRequirement(ApiModel):
    req_id: str
    text: str


class MasterControl(ApiModel):
    control_id: str
    category: str
    title: str
    statement: str
    criticality: str
    weight: int
    requirements: list[MasterRequirement]


class EvidenceHit(ApiModel):
    chunk_id: str
    doc_id: str
    section_path: str
    text: str
    fusion_score: float | None = None
    rerank_score: float | None = None


class DocumentInfo(ApiModel):
    doc_id: str
    org_id: str
    org_name: str
    title: str
    version: str | None = None
    owner: str | None = None
    file_name: str
    format: str
    source: Literal["seed", "upload"]
    ingested_at: datetime | None = None
    chunk_count: int


class ChunkPreview(ApiModel):
    chunk_id: str
    section_path: str
    text: str
    ord: int
