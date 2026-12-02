"""CLI: python -m app.persona_builder "Name" [--out PATH] [--add-to-roster]

Writes a *draft* persona (plus a sidecar `.sources.json` with citations and trait evidence).
Needs a real model: set MODEL_PROVIDER=gemini (or anthropic), MODEL_API_KEY, optionally MODEL_NAME. Review the draft before using it.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from app.agents.llm_client import LLMError, MockLLMClient, make_llm_client
from app.agents.personality import DATA_PATH
from app.persona_builder.builder import PersonaBuilder, PersonaBuildError

GENERATED = DATA_PATH.with_name("personalities.generated.json")


def merge_persona(path: Path, persona: dict) -> None:
    items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    items = [p for p in items if p["persona_id"] != persona["persona_id"]] + [persona]
    path.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


async def run(name: str, out: Path) -> int:
    llm = make_llm_client()
    if isinstance(llm, MockLLMClient):
        print("persona builder needs a real model: set MODEL_PROVIDER=gemini (or anthropic) and MODEL_API_KEY", file=sys.stderr)
        return 2
    if hasattr(llm, "max_tokens"):  # persona JSON is longer than a game message
        llm.max_tokens = 2048
    try:
        res = await PersonaBuilder(llm).build(name)
    except (PersonaBuildError, LLMError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    merge_persona(out, res.personality.model_dump(mode="json"))
    out.with_suffix(".sources.json").write_text(json.dumps(
        {res.personality.persona_id: {"citations": res.citations, "trait_evidence": res.trait_evidence,
                                      "dropped_catchphrases": res.dropped_catchphrases}}, indent=2), encoding="utf-8")
    print(f"wrote {res.personality.persona_id} to {out} (review before use); dropped unverified quotes: "
          f"{len(res.dropped_catchphrases)}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="persona_builder")
    ap.add_argument("name")
    ap.add_argument("--out", type=Path, default=GENERATED)
    ap.add_argument("--add-to-roster", action="store_true", help="write straight into personalities.json instead")
    a = ap.parse_args()
    return asyncio.run(run(a.name, DATA_PATH if a.add_to_roster else a.out))


if __name__ == "__main__":
    raise SystemExit(main())
