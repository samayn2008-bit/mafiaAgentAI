"""Create independent agents from persona configuration (Person 1).

Persona assignment is deterministic for a given seed. The roster of display names
is public cast information (who plays whom), never role information.
"""
from __future__ import annotations

import random
from collections.abc import Sequence
from pathlib import Path

from app.agents.base_agent import BaseMafiaAgent
from app.agents.llm_client import LLMClient, make_llm_client
from app.agents.memory import Roster
from app.agents.personality import DATA_PATH, Personality, load_personalities


def create_agents(agent_ids: Sequence[str], llm: LLMClient | None = None, seed: int = 0,
                  personas: Sequence[Personality] | None = None, config_path: Path | str = DATA_PATH,
                  time_budget: float = 20.0) -> dict[str, BaseMafiaAgent]:
    """One isolated agent per id; the result plugs straight into `Orchestrator(engine, agents)`.

    Personas come from the config (shuffled by `seed`) unless `personas` is given explicitly.
    A single LLM client is shared (stateless, aggregates usage); memory/beliefs are per agent.
    """
    pool = list(personas) if personas is not None else load_personalities(config_path)
    if len(pool) < len(agent_ids):
        raise ValueError(f"need {len(agent_ids)} personas but only {len(pool)} are available")
    if personas is None:
        random.Random(seed).shuffle(pool)
    chosen = dict(zip(agent_ids, pool))
    llm = llm or make_llm_client()
    agents: dict[str, BaseMafiaAgent] = {}
    for aid, persona in chosen.items():
        roster = Roster()  # private copy per agent: no shared mutable memory state
        for other, p in chosen.items():
            roster.add(other, p.display_name, p.aliases())
        agents[aid] = BaseMafiaAgent(aid, persona, llm, seed=seed, roster=roster, time_budget=time_budget)
    return agents
