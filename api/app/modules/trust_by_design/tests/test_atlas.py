"""Opt-in: real `$rankFusion` retrieval on Atlas (MONGODB_URI_TEST) with toy word vectors."""

import hashlib
import math
import random
import re

import pytest

from app.core.jobs import Job
from app.core.query import run_pipeline
from app.core.registry import ModuleInfo
from app.core.seeding import build_indexes
from app.modules.trust_by_design import indexes, pipelines, seed
from app.modules.trust_by_design import router as router_mod
from app.modules.trust_by_design.ingest import CHUNKS, REQUIREMENTS

DIMS = 256


def toy_embed(text: str) -> list[float]:
    vec = [0.0] * DIMS
    for word in re.findall(r"[a-z]{3,}", text.lower()):
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMS] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


@pytest.mark.atlas
async def test_rank_fusion_finds_the_stop_clause_and_respects_filters(atlas_db):
    data = seed.generate(random.Random(0))
    for name in (CHUNKS, REQUIREMENTS):
        for doc in data[name]:
            doc["embedding"] = toy_embed(" ".join(str(doc[f]) for f in seed.embed_fields[name]))
        await atlas_db[name].insert_many(data[name])
    module = ModuleInfo("trust_by_design", router_mod.router, seed, indexes)
    await build_indexes(atlas_db, [module], DIMS, Job(type="indexes"), poll_s=2)

    req = next(r for r in data[REQUIREMENTS] if r["_id"] == "MP-033-R1")
    hpg = await run_pipeline(
        atlas_db[CHUNKS], pipelines.evidence(req["embedding"], req["text"], "HPG")
    )
    assert hpg.results[0]["chunk_id"] == "HPG-POL-AI-001#018"
    assert hpg.results[0]["section_path"].endswith("8.1 Stop capability")

    bf = await run_pipeline(
        atlas_db[CHUNKS], pipelines.evidence(req["embedding"], req["text"], "BF")
    )
    assert bf.results and all(h["doc_id"].startswith("BF-") for h in bf.results)

    one_doc = await run_pipeline(
        atlas_db[CHUNKS],
        pipelines.evidence(req["embedding"], req["text"], "BF", doc_id="BF-STD-IT-021"),
    )
    assert one_doc.results and {h["doc_id"] for h in one_doc.results} == {"BF-STD-IT-021"}
