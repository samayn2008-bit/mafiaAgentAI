"""Perception: observation -> memory entries -> belief updates (Person 1).

Update sizes come from the personality's `PolicyParams`: an impulsive agent reacts
strongly to a mere accusation, an analytical one saves its big updates for
contradictions and hard evidence, a trusting one half-believes a detective claim.
Only information in the agent's own `AgentObservation` is ever used.
"""
from __future__ import annotations

from app.agents.beliefs import MIN_P, BeliefState
from app.agents.memory import AgentMemory, Interaction
from app.agents.personality import Personality
from app.schemas.agent import AgentObservation


class Perceiver:
    def __init__(self, agent_id: str, personality: Personality, memory: AgentMemory, beliefs: BeliefState):
        self.agent_id, self.pp = agent_id, personality.policy()
        self.memory, self.beliefs = memory, beliefs
        self.role: str | None = None
        self.allies: set[str] = set()

    @property
    def protected(self) -> set[str]:
        return {self.agent_id} | self.allies

    def observe(self, obs: AgentObservation) -> None:
        self.role = str(obs.own_role)
        self.beliefs.ensure(obs.alive_player_ids)
        interactions: list[Interaction] = []
        # Private messages first so teammates are known before public events are interpreted.
        for msg in obs.private_messages:
            interactions += self.memory.ingest_private(msg, obs.round_number)
        for it in [i for i in interactions if i.kind == "team"]:
            self._learn_team(it, obs.round_number)
        for ev in sorted(obs.public_events, key=lambda e: e.get("event_id", 0)):
            interactions += self.memory.ingest_event(ev)
        self.beliefs.ensure(self.memory.roster.names)
        for it in interactions:
            if it.kind != "team":
                self._apply(it)

    def _learn_team(self, it: Interaction, rnd: int) -> None:
        for ally in it.data.get("agent_ids", []):
            if ally not in self.allies:
                self.allies.add(ally)
                self.beliefs.lock(ally, MIN_P, "teammate", "known mafia teammate", rnd, it.event_id)
                self.beliefs.adjust_bond(ally, 1.0)

    # ------------------------------------------------------------------
    def _apply(self, it: Interaction) -> None:
        b, pp, me, prot = self.beliefs, self.pp, self.agent_id, self.protected
        a, t, r, e = it.actor, it.target, it.round, it.event_id
        nm = self.memory.name
        if it.kind == "accusation" and a and t and a != me:
            if t in prot and a not in prot:
                b.adjust(a, pp.weak_gain * (1.0 if t == me else 0.7), "accused_me" if t == me else "accused_ally",
                         f"accused {nm(t)}", r, e)
                b.adjust_bond(a, -0.3 if t == me else -0.15)
            elif t not in prot and a not in prot:
                boost = 1.0
                if it.data.get("claims") == "detective" and self.role != "detective":
                    boost += (0.2 + 0.8 * pp.claim_belief) * pp.hard_gain / max(pp.weak_gain * 0.6, 1e-6)
                b.adjust(t, pp.weak_gain * 0.6 * boost, "accused", f"accused by {nm(a)}", r, e)
            elif a in prot and t not in prot:
                b.adjust(t, pp.weak_gain * 0.8, "ally_accused", f"{nm(a)} (teammate) accused them", r, e)
        elif it.kind == "defense" and a and t and a != me:
            if t == me:
                b.adjust_bond(a, 0.25)
                b.adjust(a, -pp.weak_gain * 0.5, "defended_me", "defended me", r, e)
            elif t not in prot:
                b.adjust(t, -pp.weak_gain * 0.4, "defended", f"defended by {nm(a)}", r, e)
            else:
                b.adjust_bond(a, 0.15)
        elif it.kind == "vote" and a and t and a != me:
            if t in prot and a not in prot:
                b.adjust_bond(a, -0.4)
                b.adjust(a, pp.weak_gain, "voted_me" if t == me else "voted_ally", f"voted for {nm(t)}", r, e)
            elif t not in prot and a not in prot:
                if b.get(t) > 0.5:
                    b.adjust_bond(a, 0.1)
                    b.adjust(a, -pp.weak_gain * 0.3, "voted_suspect", "voted for someone I suspect", r, e)
                else:
                    b.adjust(a, pp.weak_gain * 0.4, "voted_innocent", f"voted for {nm(t)}", r, e)
        elif it.kind == "claim" and a and a != me and a not in prot:
            role = it.data.get("role")
            if role == "detective" and self.role == "detective":
                b.lock(a, 0.97, "false_claim", "claims to be the detective, but I am the detective", r, e)
            elif role == "detective" and self.role == "mafia":
                b.adjust(a, 1.5, "threat", "claims to be the detective (danger to the mafia)", r, e)
            elif role == "detective":
                b.adjust(a, -0.4 * pp.claim_belief, "claim_credited", "claims to be the detective", r, e)
        elif it.kind == "counterclaim" and a and t:
            for x in (a, t):
                if x not in prot:
                    b.adjust(x, pp.hard_gain * 0.8, "counterclaim", f"two players claim {it.data.get('role')}", r, e)
        elif it.kind == "contradiction" and a and a != me and a not in prot:
            b.adjust(a, pp.hard_gain, "contradiction", it.data.get("reason", "contradiction"), r, e)
        elif it.kind == "investigation" and t:
            is_m = it.data.get("is_mafia")
            b.lock(t, 0.98 if is_m else 0.02, "investigation", f"investigated: {'mafia' if is_m else 'not mafia'}", r, e)
            if not is_m:
                b.adjust_bond(t, 0.4)
        elif it.kind == "elimination" and t:
            self._elimination(it)

    def _elimination(self, it: Interaction) -> None:
        role, t, r, e = it.data.get("role"), it.target, it.round, it.event_id
        if not role:  # roles are hidden by default; nothing to infer
            return
        voters = {v for votes in self.memory.votes.values() for v, tg in votes.items() if tg == t}
        defenders = {d.actor for d in self.memory.defenses if d.target == t}
        nm = self.memory.name
        if role == "mafia":
            for v in voters - self.protected:
                self.beliefs.adjust(v, -self.pp.hard_gain * 0.5, "voted_mafia", f"voted for {nm(t)}, who was mafia", r, e)
            for d in defenders - self.protected:
                self.beliefs.adjust(d, self.pp.hard_gain * 0.8, "defended_mafia", f"defended {nm(t)}, who was mafia", r, e)
        elif it.data.get("reason") == "vote":
            for v in voters - self.protected:
                self.beliefs.adjust(v, self.pp.hard_gain * 0.4, "voted_out_innocent", f"voted out innocent {nm(t)}", r, e)
