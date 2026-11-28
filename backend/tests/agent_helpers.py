"""Builders for Person 1's tests: observations exactly as the orchestrator shapes them."""
from __future__ import annotations

import asyncio

from app.agents.agent_factory import create_agents
from app.agents.llm_client import MockLLMClient
from app.agents.personality import get_personality
from app.schemas.agent import AgentObservation
from app.schemas.game import Phase, Role

IDS = ["player_1", "player_2", "player_3", "player_4", "player_5"]
PERSONA_IDS = ["the_comedian", "the_commander", "the_professor", "the_diplomat", "the_observer"]
PERSONAS = [get_personality(p) for p in PERSONA_IDS]
# Display names: player_1 The Comedian, player_2 The Commander, player_3 The Professor,
# player_4 The Diplomat, player_5 The Observer.
NAME = dict(zip(IDS, [p.display_name for p in PERSONAS]))


def run(coro):
    return asyncio.run(coro)


def roster(llm=None, seed=0, personas=PERSONAS, ids=IDS, **kw):
    return create_agents(ids, llm=llm or MockLLMClient(), seed=seed, personas=personas, **kw)


def ev(eid, kind, rnd, phase, **payload):
    return {"schema_version": 1, "event_id": eid, "game_id": "t", "type": kind, "round_number": rnd,
            "phase": phase, "visibility": "public", "audience": [], "payload": payload}


def speech(eid, who, text, rnd=1, emotion=None):
    return ev(eid, "AGENT_SPEECH", rnd, "day_discussion", agent_id=who, text=text, emotion=emotion, intensity=0.5)


def vote(eid, voter, target, rnd=1):
    return ev(eid, "VOTE_CAST", rnd, "voting", agent_id=voter, target_agent_id=target)


def eliminated(eid, who, rnd=1, reason="vote", role=None):
    p = {"agent_id": who, "reason": reason}
    if role:
        p["role"] = role
    return ev(eid, "PLAYER_ELIMINATED", rnd, "vote_resolution", **p)


def obs(agent_id, role="citizen", phase="day_discussion", rnd=1, events=(), private=(), alive=None,
        eligible=None, allowed=None, allies=()):
    alive = list(alive or IDS)
    action = allowed if allowed is not None else {"day_discussion": ["speak"], "voting": ["vote"], "night": ["night_action" if role == "mafia" else "investigate"]}[phase]
    if eligible is None:
        eligible = [a for a in alive if a != agent_id and not (phase == "night" and a in allies)]
    return AgentObservation(agent_id=agent_id, round_number=rnd, phase=Phase(phase), own_role=Role(role),
                            alive_player_ids=alive, allowed_actions=list(action), eligible_target_ids=eligible,
                            public_events=list(events), private_messages=list(private))


def investigation(target, is_mafia):
    return {"target_agent_id": target, "is_mafia": is_mafia}


def team(*ids):
    return {"type": "mafia_team", "agent_ids": list(ids)}
