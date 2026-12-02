"""Chunking and a dependency-free BM25 retriever.

Deliberately not a vector DB: per-celebrity corpora are tiny, and BM25 is deterministic and testable.
`Retriever` is the seam to swap in embeddings later without touching the builder.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol

from app.persona_builder.sources import Document

_TOKEN = re.compile(r"[a-z0-9']+")
_STOP = frozenset("a an and are as at be but by for from has have he her his in is it its of on or she that the their they this to was were which who with".split())


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


@dataclass(frozen=True)
class Chunk:
    text: str
    title: str
    url: str
    kind: str


def chunk_document(doc: Document, max_words: int = 140, overlap: int = 20) -> list[Chunk]:
    words = doc.text.split()
    step = max(1, max_words - overlap)
    return [Chunk(" ".join(words[i:i + max_words]), doc.title, doc.url, doc.kind)
            for i in range(0, len(words), step)]


class Retriever(Protocol):
    def search(self, query: str, k: int = 5, kind: str | None = None) -> list[Chunk]: ...


class BM25Index:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks, self.k1, self.b = chunks, k1, b
        self._toks = [tokenize(c.text) for c in chunks]
        self._avg = (sum(map(len, self._toks)) / len(self._toks)) if self._toks else 0.0
        df: dict[str, int] = {}
        for toks in self._toks:
            for t in set(toks):
                df[t] = df.get(t, 0) + 1
        n = len(self._toks)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def search(self, query: str, k: int = 5, kind: str | None = None) -> list[Chunk]:
        q = tokenize(query)
        scored: list[tuple[float, int]] = []
        for i, toks in enumerate(self._toks):
            if kind and self.chunks[i].kind != kind:
                continue
            if not toks:
                continue
            tf: dict[str, int] = {}
            for t in toks:
                tf[t] = tf.get(t, 0) + 1
            s = 0.0
            for t in q:
                f = tf.get(t)
                if f:
                    s += self._idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(toks) / self._avg))
            if s > 0:
                scored.append((s, i))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [self.chunks[i] for _, i in scored[:k]]


def build_index(docs: list[Document]) -> BM25Index:
    return BM25Index([c for d in docs for c in chunk_document(d)])
