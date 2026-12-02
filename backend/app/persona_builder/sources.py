"""Document sources for persona research. Each returns plain-text `Document`s with a citable URL.

`MediaWikiSource` covers Wikipedia (biography) and Wikiquote (documented quotes) via the public
MediaWiki API using only the standard library. Tests use `StaticSource` (no network).
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Protocol

USER_AGENT = "ai-mafia-persona-builder/0.1 (educational project)"


@dataclass(frozen=True)
class Document:
    title: str
    url: str
    text: str
    kind: str  # "biography" | "quotes"


class Source(Protocol):
    def fetch(self, name: str) -> list[Document]: ...


class SourceError(RuntimeError):
    pass


class MediaWikiSource:
    def __init__(self, host: str, kind: str, timeout: float = 15.0, max_chars: int = 60_000):
        self.host, self.kind, self.timeout, self.max_chars = host, kind, timeout, max_chars

    def _api(self, **params: str) -> dict:
        url = f"https://{self.host}/w/api.php?" + urllib.parse.urlencode({**params, "format": "json"})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 (fixed https hosts)
                return json.loads(r.read().decode("utf-8"))
        except Exception as exc:
            raise SourceError(f"{self.host} request failed: {exc!r}") from exc

    def fetch(self, name: str) -> list[Document]:
        hits = self._api(action="query", list="search", srsearch=name, srlimit="1").get("query", {}).get("search", [])
        if not hits:
            return []
        title = hits[0]["title"]
        pages = self._api(action="query", prop="extracts", explaintext="1", titles=title,
                          redirects="1").get("query", {}).get("pages", {})
        text = next(iter(pages.values()), {}).get("extract", "") or ""
        if not text.strip():
            return []
        url = f"https://{self.host}/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
        return [Document(title=title, url=url, text=text[: self.max_chars], kind=self.kind)]


def default_sources() -> list[Source]:
    return [MediaWikiSource("en.wikipedia.org", "biography"), MediaWikiSource("en.wikiquote.org", "quotes")]


class StaticSource:
    """In-memory source for tests and offline use."""

    def __init__(self, docs: list[Document]):
        self.docs = docs

    def fetch(self, name: str) -> list[Document]:
        return list(self.docs)
