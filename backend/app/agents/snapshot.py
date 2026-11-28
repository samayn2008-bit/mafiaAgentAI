"""Inspector-only view of one agent's mind (Person 1).

PRIVILEGED: contains the agent's own role, beliefs and memory. Never put it in an
`AgentObservation`, a public event, a public replay or the public WebSocket. It is
only produced through `BaseMafiaAgent.snapshot(inspector_access=True)`; the shared
API layer must still add real authorization before exposing it over HTTP.
Beliefs are the agent's declared structured state, not its hidden model reasoning.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class BeliefView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_agent_id: str
    suspicion: float
    bond: float
    uncertainty: float
    certain: bool
    last_event_id: int
    evidence: list[dict[str, Any]] = Field(default_factory=list)


class ObservedEdge(BaseModel):
    """A social action this agent *observed* (not necessarily what others believe)."""
    model_config = ConfigDict(extra="forbid")
    source_agent_id: str
    target_agent_id: str
    kind: Literal["accusation", "defense", "vote"]
    round: int
    event_id: int


class AgentSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    visibility: Literal["inspector"] = "inspector"
    agent_id: str
    persona_id: str
    display_name: str
    traits: dict[str, float]
    role: str | None
    objective: str | None
    round_number: int
    beliefs: list[BeliefView]
    observed_edges: list[ObservedEdge]
    claims: dict[str, list[str]]
    contradictions: list[str]
    investigations: dict[str, bool]
    recent_memories: list[str]
    key_memories: list[str]
    memory_summaries: list[str]
    last_plan: dict[str, Any] | None = None
    last_intent: str | None = None
    stats: dict[str, int] = Field(default_factory=dict)
