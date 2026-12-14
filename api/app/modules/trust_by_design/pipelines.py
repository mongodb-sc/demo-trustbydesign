"""Pure functions that build the aggregation pipelines shown in the Query Drawer."""

from __future__ import annotations

from typing import Any

from app.core.query import Pipeline
from app.modules.trust_by_design.indexes import TEXT_INDEX, VECTOR_INDEX
from app.modules.trust_by_design.ingest import ASSESSMENTS, CONTROLS, REQUIREMENTS

CANDIDATES = 20
VECTOR_WEIGHT = 0.7
TEXT_WEIGHT = 0.3

_LATEST_DONE: Pipeline = [{"$sort": {"run_at": -1}}, {"$limit": 1}]

_RUN_FIELDS = {
    "_id": 0,
    "id": {"$toString": "$_id"},
    "org_id": 1,
    "org_name": 1,
    "run_at": 1,
    "status": 1,
    "mode": 1,
    "model": 1,
    "overall_pct": {"$ifNull": ["$overall_pct", None]},
    "band_counts": {"$ifNull": ["$band_counts", {}]},
    "doc_ids": {"$ifNull": ["$doc_ids", []]},
}


def _count_verdict(verdict: str) -> dict[str, Any]:
    return {
        "$size": {
            "$filter": {
                "input": "$controls.requirements",
                "cond": {"$eq": ["$$this.verdict", verdict]},
            }
        }
    }


def evidence(
    query_vector: list[float],
    query_text: str,
    org_id: str,
    doc_id: str | None = None,
    k: int = 8,
) -> Pipeline:
    """Hybrid retrieval of policy passages for one requirement, scoped to an organization."""
    vector_filter: dict[str, Any] = {"org_id": {"$eq": org_id}}
    text_filter: list[dict[str, Any]] = [{"equals": {"path": "org_id", "value": org_id}}]
    if doc_id:
        vector_filter = {"$and": [vector_filter, {"doc_id": {"$eq": doc_id}}]}
        text_filter.append({"equals": {"path": "doc_id", "value": doc_id}})
    return [
        {
            "$rankFusion": {
                "input": {
                    "pipelines": {
                        "vector": [
                            {
                                "$vectorSearch": {
                                    "index": VECTOR_INDEX,
                                    "path": "embedding",
                                    "queryVector": query_vector,
                                    "filter": vector_filter,
                                    "numCandidates": 150,
                                    "limit": CANDIDATES,
                                }
                            }
                        ],
                        "text": [
                            {
                                "$search": {
                                    "index": TEXT_INDEX,
                                    "compound": {
                                        "must": [
                                            {
                                                "text": {
                                                    "query": query_text,
                                                    "path": ["text", "section_path"],
                                                }
                                            }
                                        ],
                                        "filter": text_filter,
                                    },
                                }
                            },
                            {"$limit": CANDIDATES},
                        ],
                    }
                },
                "combination": {"weights": {"vector": VECTOR_WEIGHT, "text": TEXT_WEIGHT}},
                "scoreDetails": True,
            }
        },
        {"$limit": k},
        {
            "$project": {
                "_id": 0,
                "chunk_id": "$_id",
                "doc_id": 1,
                "section_path": 1,
                "text": 1,
                "fusion_score": {"$meta": "score"},
            }
        },
    ]


def searchable_count(doc_id: str) -> Pipeline:
    """On `tbd_chunks`: how many of a document's chunks Atlas Search can already see."""
    return [
        {"$search": {"index": TEXT_INDEX, "equals": {"path": "doc_id", "value": doc_id}}},
        {"$count": "n"},
    ]


def vector_count(doc_id: str, query_vector: list[float], limit: int) -> Pipeline:
    """On `tbd_chunks`: how many of a document's chunks Vector Search can already see."""
    return [
        {
            "$vectorSearch": {
                "index": VECTOR_INDEX,
                "path": "embedding",
                "queryVector": query_vector,
                "filter": {"doc_id": {"$eq": doc_id}},
                "numCandidates": max(100, limit),
                "limit": limit,
            }
        },
        {"$count": "n"},
    ]


def orgs() -> Pipeline:
    """On `tbd_documents`: one row per organization with its latest completed score."""
    return [
        {
            "$group": {
                "_id": "$org_id",
                "org_name": {"$first": "$org_name"},
                "doc_count": {"$sum": 1},
            }
        },
        {
            "$lookup": {
                "from": ASSESSMENTS,
                "let": {"org": "$_id"},
                "pipeline": [
                    {"$match": {"$expr": {"$eq": ["$org_id", "$$org"]}, "status": "done"}},
                    *_LATEST_DONE,
                    {"$project": {"overall_pct": 1, "run_at": 1}},
                ],
                "as": "latest",
            }
        },
        {
            "$project": {
                "_id": 0,
                "org_id": "$_id",
                "org_name": 1,
                "doc_count": 1,
                "latest_pct": {"$first": "$latest.overall_pct"},
                "latest_run_at": {"$first": "$latest.run_at"},
            }
        },
        {"$sort": {"org_name": 1}},
    ]


def summary(org_id: str) -> Pipeline:
    """On `tbd_assessments`: latest completed run -> category, control and top-gap rollups."""
    return [
        {"$match": {"org_id": org_id, "status": "done"}},
        *_LATEST_DONE,
        {
            "$facet": {
                "run": [{"$project": _RUN_FIELDS}],
                "categories": [
                    {"$unwind": "$controls"},
                    {
                        "$group": {
                            "_id": "$controls.category",
                            "pct": {"$avg": "$controls.pct"},
                            "controls": {"$sum": 1},
                            "gaps": {
                                "$sum": {
                                    "$cond": [{"$in": ["$controls.band", ["Low", "Gap"]]}, 1, 0]
                                }
                            },
                        }
                    },
                    {
                        "$project": {
                            "_id": 0,
                            "category": "$_id",
                            "pct": {"$round": ["$pct", 1]},
                            "controls": 1,
                            "gaps": 1,
                        }
                    },
                    {"$sort": {"category": 1}},
                ],
                "controls": [
                    {"$unwind": "$controls"},
                    {
                        "$project": {
                            "_id": 0,
                            "control_id": "$controls.control_id",
                            "title": "$controls.title",
                            "category": "$controls.category",
                            "criticality": "$controls.criticality",
                            "weight": "$controls.weight",
                            "pct": "$controls.pct",
                            "band": "$controls.band",
                            "met": _count_verdict("met"),
                            "partial": _count_verdict("partial"),
                            "missing": _count_verdict("missing"),
                        }
                    },
                    {"$sort": {"weight": -1, "pct": 1, "control_id": 1}},
                ],
                "top_gaps": [
                    {"$unwind": "$controls"},
                    {"$match": {"controls.criticality": "High", "controls.pct": {"$lt": 80}}},
                    {"$sort": {"controls.pct": 1, "controls.control_id": 1}},
                    {"$limit": 5},
                    {
                        "$project": {
                            "_id": 0,
                            "control_id": "$controls.control_id",
                            "title": "$controls.title",
                            "pct": "$controls.pct",
                            "band": "$controls.band",
                        }
                    },
                ],
            }
        },
        {"$project": {"run": {"$first": "$run"}, "categories": 1, "controls": 1, "top_gaps": 1}},
    ]


def compare() -> Pipeline:
    """On `tbd_assessments`: latest completed run per organization, pivoted to control rows."""
    return [
        {"$match": {"status": "done"}},
        {"$sort": {"run_at": -1}},
        {
            "$group": {
                "_id": "$org_id",
                "org_name": {"$first": "$org_name"},
                "controls": {"$first": "$controls"},
            }
        },
        {"$unwind": "$controls"},
        {"$sort": {"_id": 1}},
        {
            "$group": {
                "_id": "$controls.control_id",
                "title": {"$first": "$controls.title"},
                "category": {"$first": "$controls.category"},
                "criticality": {"$first": "$controls.criticality"},
                "cells": {
                    "$push": {
                        "org_id": "$_id",
                        "org_name": "$org_name",
                        "pct": "$controls.pct",
                        "band": "$controls.band",
                    }
                },
            }
        },
        {
            "$project": {
                "_id": 0,
                "control_id": "$_id",
                "title": 1,
                "category": 1,
                "criticality": 1,
                "cells": 1,
            }
        },
        {"$sort": {"control_id": 1}},
    ]


def history(org_id: str, limit: int = 20) -> Pipeline:
    return [
        {"$match": {"org_id": org_id}},
        {"$sort": {"run_at": -1}},
        {"$limit": limit},
        {"$project": _RUN_FIELDS},
    ]


def control(org_id: str, control_id: str) -> Pipeline:
    """On `tbd_assessments`: one control's stored verdicts + evidence, joined to its statement."""
    return [
        {"$match": {"org_id": org_id, "status": "done"}},
        *_LATEST_DONE,
        {"$unwind": "$controls"},
        {"$match": {"controls.control_id": control_id}},
        {
            "$lookup": {
                "from": CONTROLS,
                "localField": "controls.control_id",
                "foreignField": "_id",
                "pipeline": [{"$project": {"statement": 1}}],
                "as": "master",
            }
        },
        {
            "$replaceWith": {
                "$mergeObjects": [
                    "$controls",
                    {
                        "run_id": {"$toString": "$_id"},
                        "run_at": "$run_at",
                        "mode": "$mode",
                        "statement": {"$first": "$master.statement"},
                    },
                ]
            }
        },
    ]


def master() -> Pipeline:
    """On `tbd_master_controls`: every control with its requirements."""
    return [
        {"$sort": {"_id": 1}},
        {
            "$lookup": {
                "from": REQUIREMENTS,
                "localField": "_id",
                "foreignField": "control_id",
                "pipeline": [
                    {"$sort": {"ord": 1}},
                    {"$project": {"_id": 0, "req_id": "$_id", "text": 1}},
                ],
                "as": "requirements",
            }
        },
        {
            "$project": {
                "_id": 0,
                "control_id": "$_id",
                "category": 1,
                "title": 1,
                "statement": 1,
                "criticality": 1,
                "weight": 1,
                "requirements": 1,
            }
        },
    ]
