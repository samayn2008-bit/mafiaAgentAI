"""Controlled personality experiments (Person 1 research deliverable).

    python -m app.agents.personality_probe            # from backend/
    python -m app.agents.personality_probe --games 100

Three measurements, all offline with `MockLLMClient`, so they test the *decision
policy* (planner + belief updates), not a real model's behaviour:
  A. one-trait sweeps in fixed scenarios (does strategy change, not just wording?)
  B. full games through the real orchestrator: votes received, belief-vs-truth gap per persona
  C. table-wide analytical low vs high: vote accuracy and belief-vs-truth gap
Truth (roles) is read from the engine only here, for evaluation, never by agents.
Run it with a real provider to measure actual model behaviour; do not quote these
mock numbers as findings about LLMs.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from statistics import mean

from app.agents.agent_factory import create_agents
from app.agents.llm_client import LLMClient, MockLLMClient
from app.agents.personality import get_personality, load_personalities
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.schemas.agent import AgentObservation
from app.schemas.game import GameConfig, Phase, Role

IDS = ["player_1", "player_2", "player_3", "player_4", "player_5"]


def _ev(eid, who, text):
    return {"event_id": eid, "game_id": "p", "type": "AGENT_SPEECH", "round_number": 1, "phase": "day_discussion",
            "visibility": "public", "audience": [], "payload": {"agent_id": who, "text": text, "emotion": None, "intensity": 0.5}}


def _obs(phase, events, action):
    return AgentObservation(agent_id="player_1", round_number=1, phase=Phase(phase), own_role=Role.CITIZEN,
                            alive_player_ids=IDS, allowed_actions=[action], eligible_target_ids=IDS[1:], public_events=events)


async def _sweep(trait: str, value: float, seeds: int = 40) -> dict[str, float]:
    pool = load_personalities()
    base_p = next((p for p in pool if p.persona_id == "the_skeptic"), pool[0])  # any persona works as the probe subject
    base = base_p.with_traits(**{trait: value})
    others = [p for p in pool if p.persona_id != base_p.persona_id][:4]
    cold = attacked = words = speeches = out_vote = 0
    for s in range(seeds):
        def fresh():
            return create_agents(IDS, llm=MockLLMClient(), seed=s, personas=[base, *others])["player_1"]
        a = fresh()
        act = await a.decide(_obs("day_discussion", [], "speak"))
        speeches += 1
        words += len(act.message.split())
        cold += a.engine.last_directive.kind == "accuse"
        a = fresh()
        await a.decide(_obs("day_discussion", [_ev(1, "player_2", f"{base.display_name}, you are the mafia!")], "speak"))
        attacked += a.engine.last_directive.kind == "counter_accuse"
        a = fresh()
        ev = [_ev(1, "player_2", f"I vouch for {base.display_name}, they are innocent"),
              _ev(2, "player_3", "The Professor looks suspicious"), _ev(3, "player_4", "The Professor is lying")]
        ev[1]["payload"]["text"] = f"{a.roster.name('player_2')} looks suspicious"
        ev[2]["payload"]["text"] = f"{a.roster.name('player_2')} is lying"
        act = await a.decide(_obs("voting", ev, "vote"))
        out_vote += act.target_agent_id == "player_2"
    return {"accuse_with_no_evidence": cold / seeds, "counter_accuse_when_accused": attacked / seeds,
            "avg_words": words / speeches, "votes_out_own_defender": out_vote / seeds}


async def _game(seed: int, llm: LLMClient, personas=None):
    engine = GameEngine(f"probe-{seed}", GameConfig(seed=seed))
    ids = [p.agent_id for p in engine.state.players]
    agents = create_agents(ids, llm=llm, seed=seed, personas=personas)
    await Orchestrator(engine, agents).run()
    return engine, agents


def _gap(engine, agents) -> list[float]:
    roles = {p.agent_id: p.role for p in engine.state.players}
    out = []
    for aid, ag in agents.items():
        if roles[aid] == Role.MAFIA:
            continue
        s = ag.beliefs.suspicion
        m = [v for k, v in s.items() if roles.get(k) == Role.MAFIA]
        t = [v for k, v in s.items() if roles.get(k) != Role.MAFIA]
        if m and t:
            out.append(mean(m) - mean(t))
    return out


def _vote_accuracy(engine) -> list[float]:
    roles = {p.agent_id: p.role for p in engine.state.players}
    return [float(roles[e.payload["target_agent_id"]] == Role.MAFIA)
            for e in engine.events if e.type == "VOTE_CAST" and roles[e.payload["agent_id"]] != Role.MAFIA]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=60)
    n = ap.parse_args().games

    print("== A. one-trait sweeps (40 seeded scenarios each) ==")
    for trait in ("impulsiveness", "aggressiveness", "talkativeness", "loyalty"):
        print(f"\n{trait}:")
        print(f"  {'value':>5} {'accuse@no-evidence':>19} {'counter-accuse':>15} {'avg words':>10} {'votes out defender':>19}")
        for v in (0.05, 0.5, 0.95):
            m = await _sweep(trait, v)
            print(f"  {v:>5} {m['accuse_with_no_evidence']:>19.2f} {m['counter_accuse_when_accused']:>15.2f} "
                  f"{m['avg_words']:>10.1f} {m['votes_out_own_defender']:>19.2f}")

    print(f"\n== B. {n} full games via the orchestrator, per persona ==")
    votes, gaps, seats = defaultdict(list), defaultdict(list), defaultdict(int)
    for seed in range(1, n + 1):
        engine, agents = await _game(seed, MockLLMClient())
        for e in engine.events:
            if e.type == "VOTE_CAST":
                votes[agents[e.payload["target_agent_id"]].personality.display_name].append(1)
        for aid, ag in agents.items():
            seats[ag.personality.display_name] += 1
        roles = {p.agent_id: p.role for p in engine.state.players}
        for aid, ag in agents.items():
            if roles[aid] != Role.MAFIA:
                s = ag.beliefs.suspicion
                m = [v for k, v in s.items() if roles.get(k) == Role.MAFIA]
                t = [v for k, v in s.items() if roles.get(k) != Role.MAFIA]
                if m and t:
                    gaps[ag.personality.display_name].append(mean(m) - mean(t))
    print(f"  {'persona':<16} {'games':>5} {'votes recvd/game':>17} {'belief gap*':>12}")
    for name in sorted(seats):
        print(f"  {name:<16} {seats[name]:>5} {len(votes[name]) / seats[name]:>17.2f} {mean(gaps[name]) if gaps[name] else float('nan'):>12.3f}")
    print("  *mean suspicion of actual mafia minus of actual town, among non-mafia players (higher = beliefs track truth)")

    print(f"\n== C. table-wide analytical trait, {n} games each ==")
    for level in (0.1, 0.9):
        personas = [p.with_traits(analytical=level) for p in load_personalities()]
        acc, gap = [], []
        for seed in range(1, n + 1):
            engine, agents = await _game(seed, MockLLMClient(), personas)
            acc += _vote_accuracy(engine)
            gap += _gap(engine, agents)
        print(f"  analytical={level}: town vote accuracy {mean(acc):.3f}, belief gap {mean(gap):.3f}  (n votes={len(acc)})")


if __name__ == "__main__":
    asyncio.run(main())
