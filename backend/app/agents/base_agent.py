from dataclasses import asdict
from typing import Protocol

from app.agents.beliefs import BeliefState
from app.agents.decision_engine import DecisionEngine
from app.agents.llm_client import LLMClient
from app.agents.memory import AgentMemory, Roster
from app.agents.perception import Perceiver
from app.agents.personality import Personality
from app.agents.snapshot import AgentSnapshot, BeliefView, ObservedEdge
from app.schemas.agent import AgentAction, AgentObservation


class MafiaAgent(Protocol):
    """The interface the orchestrator depends on (unchanged shared contract)."""
    async def decide(self, observation: AgentObservation) -> AgentAction: ...


OBJECTIVES = {
    "mafia": "Survive and eliminate the town without being identified.",
    "detective": "Use investigation results to lead the town to the mafia.",
    "citizen": "Identify the mafia from behaviour, claims and votes.",
}


class BaseMafiaAgent:
    """One player's mind: identity, isolated private state, and the decision interface.

    Holds only its own memory and beliefs (never shared between instances) and can
    only *propose* an action; the orchestrator validates it and owns all game state.
    """

    def __init__(self, agent_id: str, personality: Personality, llm: LLMClient, seed: int | str = 0,
                 roster: Roster | None = None, time_budget: float = 20.0):
        self.agent_id, self.personality, self.seed = agent_id, personality, seed
        self.roster = roster or Roster()
        self.roster.add(agent_id, personality.display_name, personality.aliases())
        self.memory = AgentMemory(agent_id, self.roster)
        self.beliefs = BeliefState(agent_id, prior=personality.policy().prior_suspicion)
        self.perceiver = Perceiver(agent_id, personality, self.memory, self.beliefs)
        self.engine = DecisionEngine(agent_id, personality, llm, self.memory, self.beliefs, self.perceiver,
                                     seed, time_budget=time_budget)
        self.role: str | None = None
        self.round_number = 0

    @property
    def display_name(self) -> str:
        return self.personality.display_name

    async def decide(self, observation: AgentObservation) -> AgentAction:
        if observation.agent_id != self.agent_id:
            raise ValueError(f"observation for {observation.agent_id} given to {self.agent_id}")
        self.role, self.round_number = str(observation.own_role), observation.round_number
        return await self.engine.decide(observation)

    def observe(self, observation: AgentObservation) -> None:
        """Update memory and beliefs from an observation without acting."""
        if observation.agent_id != self.agent_id:
            raise ValueError(f"observation for {observation.agent_id} given to {self.agent_id}")
        self.role, self.round_number = str(observation.own_role), observation.round_number
        self.perceiver.observe(observation)

    def speaking_bid(self, observation: AgentObservation) -> float:
        """Request the floor using only this player's permitted observations."""
        self.observe(observation)
        score = self.personality.personality.talkativeness
        if self.memory.unanswered_accusations_against(self.agent_id):
            score += 4
        if self.memory.pending_contradictions(observation.eligible_target_ids):
            score += 2 * self.personality.personality.analytical
        speeches = [e for e in observation.public_events if e.get("type") == "AGENT_SPEECH"]
        if (speeches and speeches[-1]["payload"].get("target_agent_id") == self.agent_id
                and speeches[-1]["payload"].get("speech_act") in {None, "question", "accusation"}):
            score += 3
        if self.role == "detective" and any(v and k not in self.memory.revealed_investigations
                                             for k, v in self.memory.investigations.items()):
            score += 3
        return score

    def drain_belief_updates(self) -> list[dict]:
        """Belief changes since the last call, for PRIVILEGED (inspector-visibility) BELIEF_UPDATED events."""
        return self.beliefs.drain_changes()

    def snapshot(self, *, inspector_access: bool = False) -> AgentSnapshot:
        """Privileged inspector state. Requires explicit `inspector_access=True`."""
        if not inspector_access:
            raise PermissionError("agent snapshots are inspector-only; pass inspector_access=True from authorised code")
        m, b = self.memory, self.beliefs
        beliefs = [BeliefView(target_agent_id=t, suspicion=round(s, 3), bond=round(b.bond(t), 3),
                              uncertainty=b.uncertainty(t), certain=t in b.locked, last_event_id=b.last_event.get(t, 0),
                              evidence=[e.as_dict() for e in b.evidence.get(t, [])[-5:]])
                   for t, s in sorted(b.suspicion.items(), key=lambda kv: -kv[1])]
        edges = [ObservedEdge(source_agent_id=i.actor, target_agent_id=i.target, kind=k, round=i.round, event_id=i.event_id)
                 for k, items in (("accusation", m.accusations), ("defense", m.defenses)) for i in items[-25:]]
        edges += [ObservedEdge(source_agent_id=v, target_agent_id=t, kind="vote", round=r, event_id=0)
                  for r, votes in m.votes.items() for v, t in votes.items()]
        stats = {k: int(v) for k, v in asdict(self.engine.stats).items()}
        return AgentSnapshot(
            agent_id=self.agent_id, persona_id=self.personality.persona_id, display_name=self.display_name,
            traits=self.personality.traits, role=self.role, objective=OBJECTIVES.get(self.role or ""),
            round_number=self.round_number, beliefs=beliefs, observed_edges=edges, claims=m.claim_strings(),
            contradictions=[c.data.get("reason", "") for c in m.contradictions],
            investigations=dict(m.investigations), recent_memories=[x.text for x in m.short_term],
            key_memories=[x.text for x in m.relevant(k=8)], memory_summaries=list(m.summaries),
            last_plan=self.engine.last_directive.as_dict() if self.engine.last_directive else None,
            last_intent=self.engine.last_intent, stats=stats)
