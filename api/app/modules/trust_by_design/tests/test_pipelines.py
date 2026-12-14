from app.modules.trust_by_design import pipelines


def _inputs(pipeline: list[dict]) -> dict:
    return pipeline[0]["$rankFusion"]["input"]["pipelines"]


def test_evidence_is_scoped_to_the_organization():
    p = _inputs(pipelines.evidence([0.1, 0.2], "stop the agent", "HPG"))
    assert p["vector"][0]["$vectorSearch"]["filter"] == {"org_id": {"$eq": "HPG"}}
    assert p["text"][0]["$search"]["compound"]["filter"] == [
        {"equals": {"path": "org_id", "value": "HPG"}}
    ]


def test_evidence_document_filter_applies_to_both_retrievers():
    p = _inputs(pipelines.evidence([0.1], "stop", "HPG", doc_id="HPG-POL-AI-001"))
    assert p["vector"][0]["$vectorSearch"]["filter"] == {
        "$and": [{"org_id": {"$eq": "HPG"}}, {"doc_id": {"$eq": "HPG-POL-AI-001"}}]
    }
    assert {"equals": {"path": "doc_id", "value": "HPG-POL-AI-001"}} in (
        p["text"][0]["$search"]["compound"]["filter"]
    )


def test_summary_facets_the_latest_completed_run():
    p = pipelines.summary("BF")
    assert p[0] == {"$match": {"org_id": "BF", "status": "done"}}
    assert p[1:3] == [{"$sort": {"run_at": -1}}, {"$limit": 1}]
    assert set(p[3]["$facet"]) == {"run", "categories", "controls", "top_gaps"}


def test_compare_takes_latest_run_per_org():
    p = pipelines.compare()
    sort_at = p.index({"$sort": {"run_at": -1}})
    group = p[sort_at + 1]["$group"]
    assert group["_id"] == "$org_id"
    assert group["controls"] == {"$first": "$controls"}
