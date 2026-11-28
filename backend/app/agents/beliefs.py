"""Directional belief state (Person 1).

`BeliefState` holds ONE agent's view of the others: suspicion (0..1), personal bond
(-1..+1), the evidence behind each, an uncertainty estimate and the id of the last
event that changed it. A trusting B does not imply B trusts A: nothing here is
symmetric. Suspicion moves in log-odds space so weak evidence accumulates slowly;
hard evidence (an investigation result, a known teammate) can be *locked*.
These values are the agent's own structured state, not a window into model reasoning.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

MIN_P, MAX_P = 0.02, 0.98


def logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


@dataclass
class Evidence:
    event_id: int
    round: int
    kind: str
    delta: float
    note: str

    def as_dict(self) -> dict:
        return {"event_id": self.event_id, "round": self.round, "kind": self.kind,
                "delta": round(self.delta, 3), "note": self.note}


@dataclass
class BeliefState:
    owner_id: str
    prior: float = 0.30
    suspicion: dict[str, float] = field(default_factory=dict)
    bonds: dict[str, float] = field(default_factory=dict)
    evidence: dict[str, list[Evidence]] = field(default_factory=dict)
    last_event: dict[str, int] = field(default_factory=dict)
    locked: set[str] = field(default_factory=set)
    max_evidence: int = 12
    _reported: dict[str, float] = field(default_factory=dict)

    def ensure(self, ids) -> None:
        for i in ids:
            if i != self.owner_id:
                self.suspicion.setdefault(i, self.prior)
                self.bonds.setdefault(i, 0.0)
                self.evidence.setdefault(i, [])

    def get(self, agent_id: str) -> float:
        return self.suspicion.get(agent_id, self.prior)

    def bond(self, agent_id: str) -> float:
        return self.bonds.get(agent_id, 0.0)

    def uncertainty(self, agent_id: str) -> float:
        """1.0 = no evidence at all, 0.0 = certain (locked)."""
        if agent_id in self.locked:
            return 0.0
        weight = sum(min(abs(e.delta), 2.0) for e in self.evidence.get(agent_id, []))
        return round(max(0.0, 1.0 - weight / 3.0), 3)

    def adjust(self, target: str, delta_logit: float, kind: str, note: str,
               round_: int = 0, event_id: int = 0) -> None:
        """Soft evidence; ignored for locked (certain) beliefs."""
        if target == self.owner_id or target in self.locked or abs(delta_logit) < 1e-9:
            return
        self.ensure([target])
        new = sigmoid(logit(self.suspicion[target]) + delta_logit)
        self.suspicion[target] = min(max(new, MIN_P), MAX_P)
        self._log(target, round_, event_id, kind, delta_logit, note)

    def lock(self, target: str, value: float, kind: str, note: str, round_: int = 0, event_id: int = 0) -> None:
        """Hard evidence (investigation result, known teammate)."""
        if target == self.owner_id:
            return
        self.ensure([target])
        self.suspicion[target] = min(max(value, MIN_P), MAX_P)
        self.locked.add(target)
        self._log(target, round_, event_id, kind, 99.0, note)

    def adjust_bond(self, target: str, delta: float) -> None:
        if target != self.owner_id:
            self.ensure([target])
            self.bonds[target] = min(1.0, max(-1.0, self.bonds[target] + delta))

    def _log(self, target, round_, event_id, kind, delta, note) -> None:
        ev = self.evidence.setdefault(target, [])
        ev.append(Evidence(event_id, round_, kind, delta, note))
        if len(ev) > self.max_evidence:
            del ev[0]
        self.last_event[target] = event_id

    def ranked(self, candidates) -> list[tuple[str, float]]:
        return sorted(((c, self.get(c)) for c in candidates), key=lambda x: -x[1])

    def apply_proposed(self, proposals: dict[str, float], max_step: float, round_: int = 0, event_id: int = 0) -> None:
        """Apply model-proposed suspicion values, clamped to +-max_step per call; never touches locked beliefs."""
        for target, value in proposals.items():
            if target == self.owner_id or target in self.locked or target not in self.suspicion:
                continue
            cur = self.suspicion[target]
            new = min(max(float(value), cur - max_step), cur + max_step)
            new = min(max(new, MIN_P), MAX_P)
            if abs(new - cur) > 1e-6:
                self.suspicion[target] = new
                self._log(target, round_, event_id, "model_judgement", logit(new) - logit(cur), "model-stated belief")

    def drain_changes(self, eps: float = 0.01) -> list[dict]:
        """Beliefs that changed since the last call (feeds privileged BELIEF_UPDATED events)."""
        out = []
        for a, s in self.suspicion.items():
            if abs(s - self._reported.get(a, self.prior)) >= eps:
                out.append({"agent_id": self.owner_id, "target_agent_id": a, "suspicion": round(s, 3),
                            "bond": round(self.bond(a), 3), "last_event_id": self.last_event.get(a, 0)})
        self._reported = dict(self.suspicion)
        return out

    def table(self, ids, names: dict[str, str] | None = None) -> str:
        names = names or {}
        rows = []
        for a, s in self.ranked(ids):
            cert = " (certain)" if a in self.locked else ""
            rows.append(f"- {names.get(a, a)}: suspicion {s:.2f}, bond {self.bond(a):+.2f}{cert}")
        return "\n".join(rows)
