"""Setup page API: settings, connection tests, seed and index jobs, readiness status."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from collections.abc import Mapping
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ValidationError
from pymongo.asynchronous.database import AsyncDatabase

from app.core.db import get_db, make_client
from app.core.embeddings import make_provider
from app.core.errors import AppError, to_app_error
from app.core.jobs import Job, JobError, jobs
from app.core.llm import LLMAuthError, LLMError, make_chat_provider
from app.core.meta import META_COLLECTION, DemoMeta, read_meta, readiness_error
from app.core.models import ApiModel
from app.core.registry import ModuleInfo
from app.core.seeding import build_indexes, seed_all
from app.core.settings import MaskedSettings, Settings, SettingsUpdate, get_settings, get_store

router = APIRouter(prefix="/api/setup", tags=["setup"])

URI_RE = re.compile(r"^mongodb(\+srv)?://[^/\s]+")
MIN_MAJOR_VERSION = 9


class CheckRow(ApiModel):
    id: str
    label: str
    status: Literal["ok", "warn", "fail", "skip"]
    message: str = ""
    hint: str = ""
    ms: float | None = None


class CheckResults(ApiModel):
    rows: list[CheckRow]


class SetupStatus(ApiModel):
    configured: bool
    reachable: bool
    seeded: bool
    indexed: bool
    reseed_required: bool
    meta: DemoMeta | None = None
    modules: list[str]
    error: JobError | None = None


class InventoryIndex(ApiModel):
    name: str
    kind: Literal["regular", "search", "vectorSearch"]
    status: Literal["ready", "pending", "missing", "failed", "unknown"]
    detail: str = ""


class InventoryCollection(ApiModel):
    name: str
    module: str
    exists: bool
    count: int | None = None
    indexes: list[InventoryIndex] = []


class Inventory(ApiModel):
    reachable: bool
    db_name: str
    db_exists: bool = False
    modules: list[str]
    collections: list[InventoryCollection] = []
    other_collections: list[str] = []
    error: JobError | None = None


class SeedRequest(BaseModel):
    confirm: bool = False


def _validated(fn, *args) -> Settings:
    try:
        return fn(*args)
    except ValidationError as exc:
        msg = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'settings'}: {e['msg']}" for e in exc.errors()
        )
        raise AppError("VALIDATION_ERROR", msg, "Check the form values.", 422) from None


def _modules(request: Request) -> list[ModuleInfo]:
    return request.app.state.modules


@router.get("", response_model=MaskedSettings)
async def read_setup() -> MaskedSettings:
    return get_store().load().masked()


@router.put("", response_model=MaskedSettings)
async def update_setup(update: SettingsUpdate) -> MaskedSettings:
    return _validated(get_store().save, update).masked()


@router.get("/status", response_model=SetupStatus)
async def setup_status(request: Request) -> SetupStatus:
    settings = get_settings()
    modules = [m.slug for m in _modules(request)]
    if not settings.mongo_uri:
        return SetupStatus(
            configured=False,
            reachable=False,
            seeded=False,
            indexed=False,
            reseed_required=False,
            modules=modules,
        )
    try:
        meta = await read_meta(await get_db())
    except Exception as exc:
        err = to_app_error(exc)
        return SetupStatus(
            configured=True,
            reachable=False,
            seeded=False,
            indexed=False,
            reseed_required=False,
            modules=modules,
            error=JobError(code=err.code, message=err.message, hint=err.hint),
        )
    err = readiness_error(settings, meta)
    return SetupStatus(
        configured=True,
        reachable=True,
        seeded=bool(meta and meta.seeded_at),
        indexed=bool(meta and meta.indexed_at),
        reseed_required=err is not None and err.code == "RESEED_REQUIRED",
        meta=meta,
        modules=modules,
    )


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


async def _check_atlas(s: Settings) -> list[CheckRow]:
    labels = {
        "uri": "Connection string",
        "ping": "Atlas ping + version",
        "write": "Write permission",
        "search": "Search available",
        "rank_fusion": "$rankFusion supported",
    }

    def rows(done: list[CheckRow]) -> list[CheckRow]:
        seen = {r.id for r in done}
        return done + [
            CheckRow(id=k, label=v, status="skip") for k, v in labels.items() if k not in seen
        ]

    if not s.mongo_uri:
        return rows(
            [
                CheckRow(
                    id="uri",
                    label=labels["uri"],
                    status="fail",
                    message="No connection string.",
                    hint="Paste the mongodb+srv:// string from Atlas → Connect.",
                )
            ]
        )
    if not URI_RE.match(s.mongo_uri):
        return rows(
            [
                CheckRow(
                    id="uri",
                    label=labels["uri"],
                    status="fail",
                    message="Must start with mongodb+srv:// or mongodb://",
                    hint="Copy it from Atlas → Connect → Drivers.",
                )
            ]
        )
    out = [CheckRow(id="uri", label=labels["uri"], status="ok", message="Valid format")]

    try:
        client = make_client(s.mongo_uri)
    except Exception as exc:
        err = to_app_error(exc)
        out[0] = CheckRow(
            id="uri", label=labels["uri"], status="fail", message=err.message, hint=err.hint
        )
        return rows(out)

    coll = client[s.db_name][f"_demokit_check_{uuid.uuid4().hex[:8]}"]
    wrote = False
    try:
        t = time.perf_counter()
        try:
            await client.admin.command("ping")
            version = (await client.admin.command("buildInfo"))["version"]
        except Exception as exc:
            err = to_app_error(exc)
            out.append(
                CheckRow(
                    id="ping",
                    label=labels["ping"],
                    status="fail",
                    message=err.message,
                    hint=err.hint,
                    ms=_ms(t),
                )
            )
            return rows(out)
        atlas = ".mongodb.net" in s.mongo_uri
        major = int(version.split(".")[0])
        out.append(
            CheckRow(
                id="ping",
                label=labels["ping"],
                status="ok" if major >= MIN_MAJOR_VERSION else "warn",
                message=f"MongoDB {version} · {'Atlas' if atlas else 'not Atlas'}"
                " · tier not exposed to drivers (M10+ recommended)",
                hint="" if major >= MIN_MAJOR_VERSION else "This kit targets MongoDB 9.0.",
                ms=_ms(t),
            )
        )

        t = time.perf_counter()
        try:
            await coll.insert_one({"_id": 1})
            wrote = True
            out.append(
                CheckRow(
                    id="write",
                    label=labels["write"],
                    status="ok",
                    message=f"Can write to '{s.db_name}'",
                    ms=_ms(t),
                )
            )
        except Exception as exc:
            err = to_app_error(exc)
            out.append(
                CheckRow(
                    id="write",
                    label=labels["write"],
                    status="fail",
                    message=err.message,
                    hint=f"Use a database user with readWrite on '{s.db_name}'.",
                    ms=_ms(t),
                )
            )
            return rows(out)

        t = time.perf_counter()
        try:
            await (await coll.list_search_indexes()).to_list()
            out.append(
                CheckRow(
                    id="search",
                    label=labels["search"],
                    status="ok",
                    message="listSearchIndexes succeeded",
                    ms=_ms(t),
                )
            )
        except Exception as exc:
            out.append(
                CheckRow(
                    id="search",
                    label=labels["search"],
                    status="fail",
                    message=to_app_error(exc).message,
                    hint="Search and Vector Search need an Atlas cluster.",
                    ms=_ms(t),
                )
            )

        t = time.perf_counter()
        try:
            pipeline = [
                {"$rankFusion": {"input": {"pipelines": {"p": [{"$sort": {"_id": 1}}]}}}},
                {"$limit": 1},
            ]
            await (await coll.aggregate(pipeline)).to_list()
            out.append(
                CheckRow(
                    id="rank_fusion",
                    label=labels["rank_fusion"],
                    status="ok",
                    message="Hybrid search available",
                    ms=_ms(t),
                )
            )
        except Exception as exc:
            out.append(
                CheckRow(
                    id="rank_fusion",
                    label=labels["rank_fusion"],
                    status="fail",
                    message=to_app_error(exc).message,
                    hint="Hybrid columns need $rankFusion (Atlas 9.0).",
                    ms=_ms(t),
                )
            )
    finally:
        if wrote:
            try:
                await coll.drop()
            except Exception:
                pass
        await client.close()
    return rows(out)


async def _check_embedding(s: Settings) -> CheckRow:
    label = f"Test embedding ({s.provider} · {s.model})"
    if not s.api_key:
        return CheckRow(
            id="embedding",
            label=label,
            status="fail",
            message="No API key.",
            hint="Paste a Voyage (Atlas model API key) or OpenAI key.",
        )
    t = time.perf_counter()
    try:
        vectors = await make_provider(s).embed(["MongoDB demo kit connection test"], "query")
    except Exception as exc:
        err = to_app_error(exc)
        return CheckRow(
            id="embedding",
            label=label,
            status="fail",
            message=err.message,
            hint=err.hint,
            ms=_ms(t),
        )
    dims = len(vectors[0])
    return CheckRow(
        id="embedding",
        label=label,
        status="ok" if dims == s.dims else "warn",
        message=f"{dims} dims",
        hint="" if dims == s.dims else f"Expected {s.dims} dims for this model.",
        ms=_ms(t),
    )


LLM_CHECK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ok"],
    "properties": {"ok": {"type": "boolean"}},
}


async def _check_llm(s: Settings) -> CheckRow:
    label = f"Test LLM ({s.llm_model})"
    provider = make_chat_provider(s)
    if provider is None:
        return CheckRow(
            id="llm",
            label=label,
            status="skip",
            message="Not configured (optional).",
            hint="Only needed by modules that call an LLM (app.core.llm).",
        )
    t = time.perf_counter()
    try:
        await provider.complete_json(
            [{"role": "user", "content": 'Reply with {"ok": true}.'}], LLM_CHECK_SCHEMA, "check"
        )
    except LLMError as exc:
        hint = (
            "Check the LLM API key."
            if isinstance(exc, LLMAuthError)
            else "Check the base URL (it usually ends in /v1) and that the model supports "
            "JSON-schema structured output."
        )
        return CheckRow(
            id="llm", label=label, status="fail", message=str(exc), hint=hint, ms=_ms(t)
        )
    return CheckRow(id="llm", label=label, status="ok", message="structured output ok", ms=_ms(t))


@router.post("/test", response_model=CheckResults)
async def test_connections(update: SettingsUpdate) -> CheckResults:
    s = _validated(get_store().merged, update)
    atlas, embedding, llm = await asyncio.gather(
        _check_atlas(s), _check_embedding(s), _check_llm(s)
    )
    return CheckResults(rows=[*atlas, embedding, llm])


CHECK_PREFIX = "_demokit_check_"


def _expected_collections(modules: list[ModuleInfo], dims: int) -> list[InventoryCollection]:
    """Collections and indexes the installed modules declare, all initially missing."""
    out: dict[str, InventoryCollection] = {}

    def get(name: str, module: str) -> InventoryCollection:
        return out.setdefault(name, InventoryCollection(name=name, module=module, exists=False))

    for m in modules:
        if m.seed:
            for name in m.seed.collections():
                get(name, m.slug)
        if m.indexes:
            for idx in m.indexes.regular():
                get(idx["collection"], m.slug).indexes.append(
                    InventoryIndex(name=idx["name"], kind="regular", status="missing")
                )
            for spec in m.indexes.search():
                get(spec["collection"], m.slug).indexes.append(
                    InventoryIndex(name=spec["name"], kind="search", status="missing")
                )
            for spec in m.indexes.vector(dims):
                get(spec["collection"], m.slug).indexes.append(
                    InventoryIndex(name=spec["name"], kind="vectorSearch", status="missing")
                )
    return list(out.values())


async def _inspect_collection(db: AsyncDatabase, c: InventoryCollection) -> None:
    coll = db[c.name]
    c.count = await coll.estimated_document_count()
    regular = {i["name"] for i in await (await coll.list_indexes()).to_list()}
    wanted = [i for i in c.indexes if i.kind != "regular"]
    search: dict[str, Mapping[str, Any]] = {}
    search_error = ""
    if wanted:
        try:
            search = {i["name"]: i for i in await (await coll.list_search_indexes()).to_list()}
        except Exception as exc:
            search_error = to_app_error(exc).message
    for idx in c.indexes:
        if idx.kind == "regular":
            idx.status = "ready" if idx.name in regular else "missing"
        elif search_error:
            idx.status, idx.detail = "unknown", search_error
        elif (info := search.get(idx.name)) is not None:
            state = str(info.get("status", "PENDING"))
            if state == "FAILED":
                idx.status = "failed"
            elif state == "READY" and info.get("queryable"):
                idx.status = "ready"
            else:
                idx.status = "pending"
            idx.detail = state.lower()


@router.post("/inventory", response_model=Inventory)
async def inventory(update: SettingsUpdate, request: Request) -> Inventory:
    """What exists in the target database vs. what the installed modules expect."""
    s = _validated(get_store().merged, update)
    modules = _modules(request)
    result = Inventory(
        reachable=False,
        db_name=s.db_name,
        modules=[m.slug for m in modules],
        collections=_expected_collections(modules, s.dims),
    )
    if not s.mongo_uri or not URI_RE.match(s.mongo_uri):
        result.error = JobError(
            code="NOT_CONFIGURED",
            message="No valid connection string.",
            hint="Enter a mongodb+srv:// string, then Test Connections.",
        )
        return result

    client = None
    try:
        client = make_client(s.mongo_uri)
        db = client[s.db_name]
        names = {n for n in await db.list_collection_names() if not n.startswith(CHECK_PREFIX)}
        result.reachable = True
        result.db_exists = bool(names)
        expected = {c.name for c in result.collections}
        result.other_collections = sorted(n for n in names - expected if n != META_COLLECTION)
        for c in result.collections:
            c.exists = c.name in names
        await asyncio.gather(*(_inspect_collection(db, c) for c in result.collections if c.exists))
    except Exception as exc:
        err = to_app_error(exc)
        result.error = JobError(code=err.code, message=err.message, hint=err.hint)
    finally:
        if client is not None:
            await client.close()
    return result


@router.post("/seed", response_model=Job)
async def start_seed(req: SeedRequest, request: Request) -> Job:
    if not req.confirm:
        raise AppError(
            "CONFIRM_REQUIRED",
            "Seeding drops and recreates the demo collections.",
            "Confirm the dialog to continue.",
            400,
        )
    settings = get_settings()
    db = await get_db()
    provider = make_provider(settings)
    modules = [m for m in _modules(request) if m.seed]

    async def run(job: Job) -> None:
        await seed_all(db, provider, settings, modules, job)

    return jobs.start("seed", run)


@router.post("/indexes", response_model=Job)
async def start_indexes(request: Request) -> Job:
    db = await get_db()
    meta = await read_meta(db)
    err = readiness_error(get_settings(), meta)
    if err and err.code != "INDEX_NOT_READY":
        raise err
    assert meta is not None
    modules = [m for m in _modules(request) if m.indexes]

    async def run(job: Job) -> None:
        await build_indexes(db, modules, meta.dims, job)

    return jobs.start("indexes", run)
