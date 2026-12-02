"""Persona research agent: celebrity name -> retrieved evidence -> `Personality` (existing schema).

Offline/authoring-time only. Nothing here runs during a game, so simulations stay deterministic.
Grounding rules:
  * every claim is drawn from retrieved chunks, which are returned as citations;
  * catchphrases must appear verbatim in retrieved text, otherwise they are dropped (no invented quotes);
  * trait scores are model judgments from the text, so output is a draft for human review.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.agents.llm_client import LLMClient, LLMError, extract_json
from app.agents.personality import TRAITS, Personality, Traits, clamp
from app.persona_builder.index import Chunk, Retriever, build_index
from app.persona_builder.sources import Source, default_sources

QUERIES = (
    "personality temperament character how people describe them",
    "speaking style humor manner of speech interviews",
    "famous quotes sayings catchphrases",
    "conflict aggression controversy feud reaction under pressure",
    "loyalty friends trust betrayal honesty leadership",
)
DISCLAIMER = "AI-generated caricature from public sources, not the real person."

SYSTEM = (
    "You are a research analyst building a fictional game character inspired by a public figure, using ONLY "
    "the numbered source excerpts provided. Never invent facts or quotes. Respond with one JSON object."
)

TRAIT_HELP = {
    "talkativeness": "how much they talk", "impulsiveness": "act on gut vs deliberate",
    "aggressiveness": "confrontational vs conciliatory", "analytical": "logical, evidence-driven",
    "trust": "willingness to believe others", "confidence": "decisive, self-assured",
    "loyalty": "sticks by allies", "deceptiveness": "willingness to bluff/mislead",
}


class PersonaBuildError(RuntimeError):
    pass


@dataclass
class BuildResult:
    personality: Personality
    citations: list[dict[str, str]]
    dropped_catchphrases: list[str] = field(default_factory=list)
    trait_evidence: dict[str, str] = field(default_factory=dict)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _strip_cites(s: str) -> str:
    """Remove excerpt markers like [3] or [2, 5] the model sometimes copies into prose."""
    return re.sub(r"\s*\[\d+(?:[,\s]*\d+)*\]", "", s).strip()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s']", " ", s.lower())).strip()


def build_prompt(name: str, chunks: list[Chunk]) -> str:
    excerpts = "\n\n".join(f"[{i + 1}] ({c.kind}, {c.title}) {c.text}" for i, c in enumerate(chunks))
    traits = "\n".join(f'  "{t}": <0.0-1.0, {TRAIT_HELP[t]}>' for t in TRAITS)
    return (
        f"Figure: {name}\n\nSource excerpts:\n{excerpts}\n\n"
        "Return JSON with exactly these keys:\n"
        '{\n  "bio": "<1-2 sentences on their public persona, in character-sheet tone>",\n'
        '  "speech_style": "<how they talk: tone, rhythm, vocabulary, typical moves>",\n'
        '  "catchphrases": ["<short quotes copied VERBATIM from the excerpts; empty list if none>"],\n'
        f'  "traits": {{\n{traits}\n  }},\n'
        '  "trait_evidence": {"<trait>": "<excerpt number(s) and a few words justifying the score>"}\n}\n'
        "Scores should reflect the excerpts; use 0.5 where the sources give no signal."
    )


class PersonaBuilder:
    def __init__(self, llm: LLMClient, sources: list[Source] | None = None, retriever_factory=build_index,
                 k_per_query: int = 3):
        self.llm, self.sources = llm, sources if sources is not None else default_sources()
        self.retriever_factory, self.k = retriever_factory, k_per_query

    def retrieve(self, name: str) -> list[Chunk]:
        docs = []
        for s in self.sources:
            docs.extend(s.fetch(name))
        if not docs:
            raise PersonaBuildError(f"no source documents found for {name!r}")
        index: Retriever = self.retriever_factory(docs)
        seen: set[str] = set()
        out: list[Chunk] = []
        for q in QUERIES:
            for c in index.search(f"{name} {q}", k=self.k):
                if c.text not in seen:
                    seen.add(c.text)
                    out.append(c)
        return out

    async def build(self, name: str) -> BuildResult:
        name = name.strip()
        if not name:
            raise PersonaBuildError("name is required")
        chunks = self.retrieve(name)
        try:
            data = extract_json(await self.llm.generate(SYSTEM, build_prompt(name, chunks)))
        except LLMError as exc:
            raise PersonaBuildError(f"persona extraction failed: {exc}") from exc

        corpus = _norm(" ".join(c.text for c in chunks))
        kept, dropped = [], []
        for phrase in data.get("catchphrases") or []:
            (kept if isinstance(phrase, str) and _norm(phrase) and _norm(phrase) in corpus else dropped).append(phrase)

        raw = data.get("traits") or {}
        traits = Traits(**{t: clamp(float(raw[t])) for t in TRAITS if isinstance(raw.get(t), (int, float))})
        bio = _strip_cites(str(data.get("bio", "")))
        personality = Personality(
            persona_id=slugify(name), display_name=name, voice_preset="original_neutral",
            bio=f"{bio} ({DISCLAIMER})".strip(), speech_style=_strip_cites(str(data.get("speech_style", ""))),
            catchphrases=kept[:4], personality=traits)
        cites = list({c.url: {"title": c.title, "url": c.url} for c in chunks}.values())
        ev = {k: str(v) for k, v in (data.get("trait_evidence") or {}).items()}
        return BuildResult(personality, cites, [str(d) for d in dropped], ev)
