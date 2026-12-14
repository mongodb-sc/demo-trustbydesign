from __future__ import annotations

from app.core.registry import RegularIndex, SearchIndex
from app.modules.trust_by_design.ingest import ASSESSMENTS, CHUNKS, DOCUMENTS, REQUIREMENTS

TEXT_INDEX = "tbd_chunks_text"
VECTOR_INDEX = "tbd_chunks_vec"


def regular() -> list[RegularIndex]:
    return [
        {
            "collection": CHUNKS,
            "name": "org_doc_ord",
            "keys": [("org_id", 1), ("doc_id", 1), ("ord", 1)],
        },
        {"collection": ASSESSMENTS, "name": "org_run_at", "keys": [("org_id", 1), ("run_at", -1)]},
        {
            "collection": REQUIREMENTS,
            "name": "control_ord",
            "keys": [("control_id", 1), ("ord", 1)],
        },
        {"collection": DOCUMENTS, "name": "org", "keys": [("org_id", 1)]},
    ]


def search() -> list[SearchIndex]:
    english = {"type": "string", "analyzer": "lucene.english"}
    return [
        {
            "collection": CHUNKS,
            "name": TEXT_INDEX,
            "definition": {
                "mappings": {
                    "dynamic": False,
                    "fields": {
                        "text": english,
                        "section_path": english,
                        "org_id": {"type": "token"},
                        "doc_id": {"type": "token"},
                    },
                }
            },
        }
    ]


def vector(dims: int) -> list[SearchIndex]:
    return [
        {
            "collection": CHUNKS,
            "name": VECTOR_INDEX,
            "definition": {
                "fields": [
                    {
                        "type": "vector",
                        "path": "embedding",
                        "numDimensions": dims,
                        "similarity": "cosine",
                    },
                    {"type": "filter", "path": "org_id"},
                    {"type": "filter", "path": "doc_id"},
                ]
            },
        }
    ]
