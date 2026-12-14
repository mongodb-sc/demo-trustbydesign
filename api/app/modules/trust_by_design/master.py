"""Master Policy Builder: master-set spreadsheet -> controls + atomic requirements."""

from __future__ import annotations

import io
import re
from typing import Any

from app.core.errors import AppError

COLUMNS = ("Policy ID", "Category", "Policy Title", "Policy Statement", "Criticality")
WEIGHTS = {"High": 2, "Medium": 1, "Low": 1}

_SENTENCE = re.compile(r"(?<=\.)\s+(?=[A-Z])")
_MUST = re.compile(r"\bmust\b", re.IGNORECASE)


def split_requirements(statement: str) -> list[str]:
    """One requirement per sentence containing "must"; other sentences extend the previous one."""
    reqs: list[str] = []
    for sentence in _SENTENCE.split(" ".join(statement.split())):
        if _MUST.search(sentence) or not reqs:
            reqs.append(sentence)
        else:
            reqs[-1] = f"{reqs[-1]} {sentence}"
    return reqs


def load_master(data: bytes) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    rows = wb.worksheets[0].iter_rows(values_only=True)
    header = [str(c).strip() if c is not None else "" for c in next(rows, ())]
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        raise AppError(
            "MASTER_SET_INVALID",
            f"Master policy sheet is missing column(s): {', '.join(missing)}.",
            f"The first sheet needs a header row with: {', '.join(COLUMNS)}.",
            400,
        )
    col = {c: header.index(c) for c in COLUMNS}

    controls: list[dict[str, Any]] = []
    requirements: list[dict[str, Any]] = []
    for row in rows:
        value = {c: str(row[i]).strip() if row[i] is not None else "" for c, i in col.items()}
        control_id = value["Policy ID"]
        if not control_id or not value["Policy Statement"]:
            continue
        criticality = value["Criticality"].title() or "Medium"
        texts = split_requirements(value["Policy Statement"])
        req_ids = [f"{control_id}-R{n}" for n in range(1, len(texts) + 1)]
        controls.append(
            {
                "_id": control_id,
                "category": value["Category"],
                "title": value["Policy Title"],
                "statement": value["Policy Statement"],
                "criticality": criticality,
                "weight": WEIGHTS.get(criticality, 1),
                "requirement_ids": req_ids,
            }
        )
        for n, (req_id, text) in enumerate(zip(req_ids, texts, strict=True), 1):
            requirements.append(
                {
                    "_id": req_id,
                    "control_id": control_id,
                    "control_title": value["Policy Title"],
                    "category": value["Category"],
                    "criticality": criticality,
                    "ord": n,
                    "text": text,
                }
            )
    return controls, requirements
