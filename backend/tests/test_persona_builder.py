import asyncio
import json

import pytest

from app.agents.personality import Personality
from app.persona_builder import PersonaBuilder, PersonaBuildError
from app.persona_builder.index import build_index
from app.persona_builder.sources import Document, StaticSource

BIO = Document("Jane Roe", "https://example.org/jane", kind="biography", text=(
    "Jane Roe is a famously blunt comedian. Colleagues describe her as fiercely loyal and very talkative. "
    "She is known for confrontational interviews. " + "Filler sentence about touring. " * 50))
QUOTES = Document("Jane Roe quotes", "https://example.org/jane-quotes", kind="quotes",
                  text='"Nobody tells me to sit down" is her most quoted line. She also said "Trust is for amateurs".')


class StubLLM:
    def __init__(self, payload):
        self.payload, self.prompts = payload, []

    async def generate(self, system, user, *, context=None):
        self.prompts.append(user)
        return "```json\n" + json.dumps(self.payload) + "\n```"


def payload(**kw):
    base = {"bio": "A blunt comedian.", "speech_style": "Loud and direct.",
            "catchphrases": ["Nobody tells me to sit down", "I invented this line"],
            "traits": {"talkativeness": 0.9, "aggressiveness": 1.4, "loyalty": 0.8},
            "trait_evidence": {"loyalty": "[1] fiercely loyal"}}
    base.update(kw)
    return base


def test_bm25_prefers_relevant_chunk_and_filters_kind():
    idx = build_index([BIO, QUOTES])
    assert idx.search("most quoted line amateurs", k=1)[0].kind == "quotes"
    assert all(c.kind == "biography" for c in idx.search("comedian", k=3, kind="biography"))


def test_build_grounds_and_validates():
    llm = StubLLM(payload())
    res = asyncio.run(PersonaBuilder(llm, [StaticSource([BIO, QUOTES])]).build("Jane Roe"))
    p = res.personality
    assert isinstance(p, Personality) and p.persona_id == "jane_roe"
    assert p.catchphrases == ["Nobody tells me to sit down"]           # verbatim kept
    assert res.dropped_catchphrases == ["I invented this line"]        # invented dropped
    assert p.personality.aggressiveness == 1.0 and p.personality.talkativeness == 0.9  # clamped
    assert p.personality.trust == 0.5                                  # missing -> neutral
    assert "not the real person" in p.bio
    assert {c["url"] for c in res.citations} <= {BIO.url, QUOTES.url}
    assert "fiercely loyal" in llm.prompts[0]


def test_no_documents_raises():
    with pytest.raises(PersonaBuildError):
        asyncio.run(PersonaBuilder(StubLLM(payload()), [StaticSource([])]).build("Nobody"))


def test_bad_model_output_raises():
    class Bad:
        async def generate(self, *a, **k):
            return "no json here"
    with pytest.raises(PersonaBuildError):
        asyncio.run(PersonaBuilder(Bad(), [StaticSource([BIO])]).build("Jane Roe"))
