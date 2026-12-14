"""Minimal in-memory stand-in for the AsyncDatabase calls this module makes (equality queries)."""

from __future__ import annotations

import copy
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from bson import ObjectId


def _matches(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    return all(doc.get(k) == v for k, v in query.items())


def _project(doc: dict[str, Any], projection: dict[str, int] | None) -> dict[str, Any]:
    doc = copy.deepcopy(doc)
    if not projection:
        return doc
    if all(v == 0 for v in projection.values()):
        return {k: v for k, v in doc.items() if k not in projection}
    return {k: v for k, v in doc.items() if k in projection or k == "_id"}


def _field(name: str) -> Callable[[dict[str, Any]], Any]:
    return lambda doc: doc.get(name)


class FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]):
        self.docs = docs

    def sort(self, key: Any, direction: int = 1) -> FakeCursor:
        keys = [(key, direction)] if isinstance(key, str) else key
        for k, d in reversed(keys):
            self.docs.sort(key=_field(k), reverse=d == -1)
        return self

    async def to_list(self) -> list[dict[str, Any]]:
        return self.docs


class FakeColl:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    def find(self, query: dict | None = None, projection: dict | None = None) -> FakeCursor:
        return FakeCursor([_project(d, projection) for d in self.docs if _matches(d, query or {})])

    async def find_one(self, query: dict, projection: dict | None = None) -> dict | None:
        found = self.find(query, projection).docs
        return found[0] if found else None

    async def count_documents(self, query: dict, limit: int = 0) -> int:
        n = len(self.find(query).docs)
        return min(n, limit) if limit else n

    async def insert_one(self, doc: dict[str, Any]) -> SimpleNamespace:
        doc.setdefault("_id", ObjectId())
        self.docs.append(copy.deepcopy(doc))
        return SimpleNamespace(inserted_id=doc["_id"])

    async def insert_many(self, docs: list[dict[str, Any]]) -> None:
        for d in docs:
            await self.insert_one(d)

    async def update_one(self, query: dict, update: dict) -> None:
        for d in self.docs:
            if _matches(d, query):
                d.update(copy.deepcopy(update["$set"]))
                return

    async def replace_one(self, query: dict, doc: dict, upsert: bool = False) -> None:
        await self.delete_one(query)
        await self.insert_one(doc)

    async def delete_one(self, query: dict) -> None:
        for i, d in enumerate(self.docs):
            if _matches(d, query):
                del self.docs[i]
                return

    async def delete_many(self, query: dict) -> None:
        self.docs = [d for d in self.docs if not _matches(d, query)]


class FakeDb:
    def __init__(self) -> None:
        self.colls: dict[str, FakeColl] = {}

    def __getitem__(self, name: str) -> FakeColl:
        return self.colls.setdefault(name, FakeColl())


class FakeProvider:
    supports_rerank = False

    async def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        return [[float(len(t)), 1.0] for t in texts]
