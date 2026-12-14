from __future__ import annotations

import asyncio
import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pymongo.asynchronous.database import AsyncDatabase

from app.core.db import get_db
from app.core.embeddings import make_provider
from app.core.errors import AppError
from app.core.jobs import Job, jobs
from app.core.llm import make_chat_provider
from app.core.meta import now, require_ready
from app.core.query import QueryResponse, Timings, run_pipeline
from app.core.seeding import EMBED_BATCH, EMBED_FIELD, embed_text
from app.core.settings import get_settings
from app.modules.trust_by_design import pipelines
from app.modules.trust_by_design.adapters import parse
from app.modules.trust_by_design.ingest import (
    ASSESSMENTS,
    CHUNKS,
    CONTROLS,
    DOCUMENTS,
    REQUIREMENTS,
    build_document,
    slug,
)
from app.modules.trust_by_design.models import (
    ChunkPreview,
    CompareRow,
    ControlRequest,
    ControlResult,
    DocumentInfo,
    EvidenceHit,
    EvidenceRequest,
    ExplainRequest,
    MasterControl,
    OrgRequest,
    OrgSummary,
    RunInfo,
    Summary,
)
from app.modules.trust_by_design.scoring import retrieve_evidence, run_assessment
from app.modules.trust_by_design.seed import embed_fields

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SEARCHABLE_TIMEOUT_S = 20.0

log = logging.getLogger("demokit.trust_by_design")

router = APIRouter(
    prefix="/api/trust-by-design",
    tags=["trust-by-design"],
    dependencies=[Depends(require_ready)],
)

DbDep = Annotated[AsyncDatabase, Depends(get_db)]


def _doc_info(doc: dict) -> DocumentInfo:
    return DocumentInfo.model_validate({**doc, "doc_id": doc["_id"]})


def _query(run, timings: Timings | None = None) -> dict:
    return {
        "results": run.results,
        "pipeline": run.pipeline,
        "timings": timings or Timings(server_ms=run.server_ms),
        "explain": run.explain,
    }


async def wait_until_searchable(
    db: AsyncDatabase, doc_id: str, chunks: list[dict], timeout_s: float = SEARCHABLE_TIMEOUT_S
) -> bool:
    """Atlas Search syncs new documents asynchronously; wait so a re-assessment sees them."""
    deadline = time.monotonic() + timeout_s
    expected = len(chunks)
    vector = chunks[0][EMBED_FIELD]
    while True:
        text = await (await db[CHUNKS].aggregate(pipelines.searchable_count(doc_id))).to_list()
        vec = await (
            await db[CHUNKS].aggregate(pipelines.vector_count(doc_id, vector, expected))
        ).to_list()
        if min(text[0]["n"] if text else 0, vec[0]["n"] if vec else 0) >= expected:
            return True
        if time.monotonic() > deadline:
            log.warning("%s not fully searchable after %.0fs", doc_id, timeout_s)
            return False
        await asyncio.sleep(0.5)


@router.get("/orgs", response_model=list[OrgSummary])
async def list_orgs(db: DbDep) -> list[dict]:
    return await (await db[DOCUMENTS].aggregate(pipelines.orgs())).to_list()


@router.post("/master", response_model=QueryResponse[MasterControl])
async def master_set(req: ExplainRequest, db: DbDep) -> dict:
    return _query(await run_pipeline(db[CONTROLS], pipelines.master(), req.explain))


@router.post("/summary", response_model=QueryResponse[Summary])
async def summary(req: OrgRequest, db: DbDep) -> dict:
    return _query(await run_pipeline(db[ASSESSMENTS], pipelines.summary(req.org_id), req.explain))


@router.post("/compare", response_model=QueryResponse[CompareRow])
async def compare(req: ExplainRequest, db: DbDep) -> dict:
    return _query(await run_pipeline(db[ASSESSMENTS], pipelines.compare(), req.explain))


@router.post("/history", response_model=QueryResponse[RunInfo])
async def history(req: OrgRequest, db: DbDep) -> dict:
    return _query(await run_pipeline(db[ASSESSMENTS], pipelines.history(req.org_id), req.explain))


@router.post("/control", response_model=QueryResponse[ControlResult])
async def control(req: ControlRequest, db: DbDep) -> dict:
    run = await run_pipeline(
        db[ASSESSMENTS], pipelines.control(req.org_id, req.control_id), req.explain
    )
    if not run.results:
        raise AppError(
            "CONTROL_NOT_ASSESSED",
            f"No completed assessment covers {req.control_id} for {req.org_id}.",
            "Run an assessment on the Dashboard first.",
            404,
        )
    return _query(run)


@router.post("/evidence", response_model=QueryResponse[EvidenceHit])
async def evidence(req: EvidenceRequest, db: DbDep) -> dict:
    requirement = await db[REQUIREMENTS].find_one({"_id": req.req_id})
    if requirement is None:
        raise AppError("REQUIREMENT_NOT_FOUND", f"Unknown requirement {req.req_id}.", "", 404)
    hits, run, rerank_ms = await retrieve_evidence(
        db, make_provider(get_settings()), requirement, req.org_id, req.doc_id, req.explain
    )
    run.results = hits
    return _query(run, Timings(server_ms=run.server_ms, rerank_ms=rerank_ms))


@router.post("/assessments", response_model=Job)
async def start_assessment(req: OrgRequest, db: DbDep) -> Job:
    if not await db[DOCUMENTS].count_documents({"org_id": req.org_id}, limit=1):
        raise AppError(
            "ORG_NOT_FOUND",
            f"No documents for organization '{req.org_id}'.",
            "Upload a policy document for it on the Documents tab first.",
            404,
        )
    settings = get_settings()
    provider = make_provider(settings)
    chat = make_chat_provider(settings)

    async def run(job: Job) -> None:
        await run_assessment(db, provider, chat, req.org_id, job, model=settings.llm_model)

    return jobs.start("assessment", run)


@router.get("/documents", response_model=list[DocumentInfo])
async def list_documents(db: DbDep, org_id: str | None = None) -> list[DocumentInfo]:
    query = {"org_id": org_id} if org_id else {}
    docs = await db[DOCUMENTS].find(query).sort([("org_id", 1), ("_id", 1)]).to_list()
    return [_doc_info(d) for d in docs]


@router.get("/documents/{doc_id}/chunks", response_model=list[ChunkPreview])
async def document_chunks(doc_id: str, db: DbDep) -> list[dict]:
    cursor = db[CHUNKS].find({"doc_id": doc_id}, {"embedding": 0}).sort("ord", 1)
    return [{**c, "chunk_id": c["_id"]} for c in await cursor.to_list()]


@router.post("/documents", response_model=DocumentInfo)
async def upload_document(
    db: DbDep,
    file: Annotated[UploadFile, File()],
    org_id: Annotated[str | None, Form()] = None,
    org_name: Annotated[str | None, Form()] = None,
) -> DocumentInfo:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError(
            "FILE_TOO_LARGE", "The file is larger than 10 MB.", "Upload a smaller file.", 413
        )
    file_name = file.filename or "upload.txt"
    org_name = (org_name or "").strip() or None
    org_id = (org_id or "").strip() or (slug(org_name).upper() if org_name else None)
    doc, chunks = build_document(
        parse(file_name, data),
        file_name,
        source="upload",
        org_id=org_id,
        org_name=org_name,
        ingested_at=now(),
    )
    provider = make_provider(get_settings())
    fields = embed_fields[CHUNKS]
    texts = [embed_text(c, fields) for c in chunks]
    for i in range(0, len(texts), EMBED_BATCH):
        vectors = await provider.embed(texts[i : i + EMBED_BATCH], "document")
        for c, vec in zip(chunks[i : i + EMBED_BATCH], vectors, strict=True):
            c[EMBED_FIELD] = vec
    await db[CHUNKS].delete_many({"doc_id": doc["_id"]})
    if chunks:
        await db[CHUNKS].insert_many(chunks)
    await db[DOCUMENTS].replace_one({"_id": doc["_id"]}, doc, upsert=True)
    if chunks:
        await wait_until_searchable(db, doc["_id"], chunks)
    return _doc_info(doc)


@router.delete("/documents/{doc_id}", status_code=204)
async def delete_document(doc_id: str, db: DbDep) -> Response:
    doc = await db[DOCUMENTS].find_one({"_id": doc_id}, {"source": 1})
    if doc is None:
        raise AppError("DOC_NOT_FOUND", f"Unknown document {doc_id}.", "", 404)
    if doc.get("source") == "seed":
        raise AppError(
            "SEED_DOC_READONLY",
            "Seeded sample documents can't be deleted.",
            "Re-seed on Setup to reset the demo data.",
            403,
        )
    await db[CHUNKS].delete_many({"doc_id": doc_id})
    await db[DOCUMENTS].delete_one({"_id": doc_id})
    return Response(status_code=204)
