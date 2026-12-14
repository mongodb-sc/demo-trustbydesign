import time
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.core.settings import Settings, SettingsStore

URI = "mongodb://alice:topsecretpw@127.0.0.1:1/?directConnection=true"
KEY = "pa-route-test-key-98765"  # gitleaks:allow


def test_no_response_contains_a_secret(client: TestClient):
    r = client.put("/api/setup", json={"mongo_uri": URI, "api_key": KEY, "db_name": "demo"})
    assert r.status_code == 200
    bodies = [r.text, client.get("/api/setup").text, client.get("/api/setup/status").text]
    for body in bodies:
        assert "topsecretpw" not in body
        assert KEY not in body
    assert r.json()["key_last4"] == "8765"
    assert r.json()["mongo_uri"].startswith("mongodb://alice:••••@")


def test_put_blank_secret_keeps_existing(client: TestClient, store: SettingsStore):
    client.put("/api/setup", json={"mongo_uri": URI, "api_key": KEY})
    client.put("/api/setup", json={"mongo_uri": "", "api_key": "", "db_name": "other"})
    s = store.load()
    assert (s.mongo_uri, s.api_key, s.db_name) == (URI, KEY, "other")


def test_put_invalid_returns_envelope(client: TestClient):
    r = client.put("/api/setup", json={"db_name": "has space"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_bad_scheme_fails_first_row(client: TestClient):
    r = client.post("/api/setup/test", json={"mongo_uri": "http://example.com"})
    rows = r.json()["rows"]
    assert rows[0]["id"] == "uri" and rows[0]["status"] == "fail"
    assert all(row["status"] == "skip" for row in rows[1:5])
    assert rows[-2]["id"] == "embedding" and rows[-2]["status"] == "fail"
    assert rows[-1]["id"] == "llm" and rows[-1]["status"] == "skip"


def test_unreachable_host_fails_fast_with_hint(client: TestClient):
    t = time.monotonic()
    r = client.post("/api/setup/test", json={"mongo_uri": URI})
    elapsed = time.monotonic() - t
    rows = {row["id"]: row for row in r.json()["rows"]}
    assert rows["uri"]["status"] == "ok"
    assert rows["ping"]["status"] == "fail"
    assert "access list" in rows["ping"]["hint"]
    assert elapsed < 7.5
    assert "topsecretpw" not in r.text


def test_seed_requires_confirm(client: TestClient):
    client.put("/api/setup", json={"mongo_uri": URI, "api_key": KEY})
    r = client.post("/api/setup/seed", json={})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "CONFIRM_REQUIRED"


def test_status_unconfigured(client: TestClient):
    s = client.get("/api/setup/status").json()
    assert s["configured"] is False and s["seeded"] is False


def test_inventory_without_uri(client: TestClient):
    # Runs in the blank starter and in demos with modules, so compare against what is installed.
    installed = [m.slug for m in client.app.state.modules]  # type: ignore[attr-defined]
    inv = client.post("/api/setup/inventory", json={"db_name": "demo"}).json()
    assert inv["reachable"] is False and inv["db_name"] == "demo"
    assert inv["modules"] == installed
    assert all(c["module"] in installed and c["exists"] is False for c in inv["collections"])
    assert inv["error"]["code"] == "NOT_CONFIGURED"


def test_inventory_lists_expected_and_reports_unreachable(fake_modules: str):
    from app.main import create_app

    with TestClient(create_app(fake_modules)) as client:
        inv = client.post("/api/setup/inventory", json={"mongo_uri": URI}).json()
    assert inv["reachable"] is False and inv["error"]["hint"]
    assert inv["modules"] == ["widgets"]
    [coll] = inv["collections"]
    assert (coll["name"], coll["module"], coll["exists"]) == ("widgets", "widgets", False)
    assert [(i["name"], i["kind"], i["status"]) for i in coll["indexes"]] == [
        ("kind_1", "regular", "missing"),
        ("widgets_search", "search", "missing"),
        ("widgets_vector", "vectorSearch", "missing"),
    ]
    assert "topsecretpw" not in str(inv)


class FakeProvider:
    name = "fake"
    supports_rerank = False

    def __init__(self, settings: Settings):
        self.model, self.dims = settings.model, settings.dims

    async def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        return [[(hash(t) % 97) / 97.0 + 0.01] * self.dims for t in texts]


def _wait_job(client: TestClient, job_id: str, timeout: float = 600) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/setup/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(1)
    raise AssertionError("job timed out")


@pytest.mark.atlas
def test_seed_and_index_fake_module(
    atlas_uri: str, fake_modules: str, monkeypatch: pytest.MonkeyPatch
):
    from app.main import create_app

    monkeypatch.setattr("app.core.setup.make_provider", FakeProvider)
    db_name = f"demokit_test_{int(time.time() * 1000)}"
    with TestClient(create_app(fake_modules)) as client:
        client.put(
            "/api/setup",
            json={"mongo_uri": atlas_uri, "db_name": db_name, "provider": "voyage", "api_key": KEY},
        )
        try:
            job = _wait_job(
                client, client.post("/api/setup/seed", json={"confirm": True}).json()["id"]
            )
            assert job["status"] == "done", job
            status = client.get("/api/setup/status").json()
            assert status["seeded"] and not status["indexed"]
            assert status["meta"]["dims"] == 1024

            job = _wait_job(client, client.post("/api/setup/indexes").json()["id"])
            assert job["status"] == "done", job
            assert client.get("/api/setup/status").json()["indexed"] is True

            inv = client.post("/api/setup/inventory", json={}).json()
            assert inv["reachable"] and inv["db_exists"] and inv["other_collections"] == []
            [coll] = inv["collections"]
            assert coll["exists"] and coll["count"] == 20
            assert {i["status"] for i in coll["indexes"]} == {"ready"}

            client.put("/api/setup", json={"provider": "openai"})
            assert client.get("/api/setup/status").json()["reseed_required"] is True
        finally:
            import certifi
            from pymongo import MongoClient

            MongoClient(atlas_uri, tlsCAFile=certifi.where()).drop_database(db_name)


@respx.mock
def test_llm_check_row_ok_when_configured(client: TestClient):
    content = [{"type": "output_text", "text": '{"ok":true}'}]
    respx.post("https://llm.example.com/v1/responses").mock(
        return_value=httpx.Response(200, json={"output": [{"type": "message", "content": content}]})
    )
    r = client.post(
        "/api/setup/test",
        json={"llm_api_key": "sk-llm-route-1234", "llm_base_url": "https://llm.example.com/v1"},
    )
    row = next(row for row in r.json()["rows"] if row["id"] == "llm")
    assert row["status"] == "ok"
    assert "sk-llm-route-1234" not in r.text
