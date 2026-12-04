"""Watch one full game played by the configured personas (dev demo; prints the PUBLIC transcript only).

  python -m app.experiments.persona_demo [--seed N]

Uses MODEL_PROVIDER (mock when unset). With the mock model the dialogue is template text, so use
gemini/anthropic to hear the characters' voices. Secret roles and private events are never printed.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.agents.agent_factory import create_agents
from app.agents.llm_client import make_llm_client
from app.orchestration.communication import visible_events
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.schemas.game import GameConfig
from app.services.event_store import save_events


async def main(seed: int, players: int = 8, provider: str | None = None, out: Path | None = None) -> None:
    engine = GameEngine(f"persona-demo-{seed}", GameConfig.for_players(players, seed=seed))
    ids = [p.agent_id for p in engine.state.players]
    llm = make_llm_client(provider)
    agents = create_agents(ids, llm=llm, seed=seed)
    name = {aid: a.display_name for aid, a in agents.items()}
    print("Cast:", ", ".join(f"{aid}={n}" for aid, n in name.items()))
    await Orchestrator(engine, agents, timeout=60).run()
    for e in visible_events(engine.events):
        p, who = e.payload, name.get(e.payload.get("agent_id"), "")
        if e.type == "AGENT_SPEECH":
            print(f"[R{e.round_number}] {who}: {p['text']}")
        elif e.type == "VOTE_CAST":
            print(f"[R{e.round_number}] {who} votes for {name.get(p['target_agent_id'])}")
        elif e.type not in ("GAME_STARTED",):
            print(f"[R{e.round_number}] -- {e.type} {({k: (name.get(v, v) if isinstance(v, str) else v) for k, v in p.items()})}")
    failed = sum(e.type == "ACTION_FAILED" for e in engine.events)
    print(f"\nWinner: {engine.state.winner} | model calls: {llm.usage.calls}, failures: {llm.usage.failures}, "
          f"fallback actions: {failed}")
    if out is not None:
        save_events(out, visible_events(engine.events))
        print(f"Public replay saved to {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--players", type=int, choices=(5, 8), default=8)
    ap.add_argument("--provider", choices=("mock", "gemini", "anthropic"), default=None)
    ap.add_argument("--out", type=Path, help="Optional public replay JSONL path")
    args = ap.parse_args()
    asyncio.run(main(args.seed, args.players, args.provider, args.out))
