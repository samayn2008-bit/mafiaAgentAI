"""Deterministic strategic planner (Person 1).

Decides WHAT to do (action type is dictated by the orchestrator's allowed_actions;
the planner chooses the target, speech act, tone and length). All
personality -> behaviour mapping lives here, driven by `PolicyParams`, so trait
effects are testable without an LLM. Randomness is seeded per
(agent, round, phase, step) so runs are reproducible. Targets are always drawn from
`observation.eligible_target_ids`.
"""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass, field
from typing import Any

from app.agents.beliefs import BeliefState
from app.agents.memory import AgentMemory
from app.agents.personality import Personality, clamp
from app.schemas.agent import AgentObservation

SPEECH_KINDS = ("accuse", "counter_accuse", "defend_self", "deflect", "defend_ally", "call_out",
                "reveal", "fake_claim", "question", "opinion", "answer", "disagree")


@dataclass
class Directive:
    action_type: str   # speak | vote | investigate | night_action
    kind: str          # speech act or "vote" / "investigate" / "kill"
    target_id: str | None = None
    emotion: str = "neutral"
    intensity: float = 0.5
    max_words: int = 40
    reason: str = ""   # short structured intent summary (shown in the inspector)
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def plan(obs: AgentObservation, memory: AgentMemory, beliefs: BeliefState, personality: Personality,
         allies: set[str], seed: int | str = 0) -> Directive:
    if not obs.allowed_actions:
        raise ValueError("observation has no allowed actions")
    rng = random.Random(f"{seed}|{obs.agent_id}|{obs.round_number}|{obs.phase}|{len(memory.own_actions)}")
    eligible = [t for t in obs.eligible_target_ids if t != obs.agent_id]
    if not eligible:
        raise ValueError("observation has no eligible targets")
    ctx = _Ctx(obs, memory, beliefs, personality, rng, str(obs.own_role), allies, eligible)
    action = obs.allowed_actions[0]
    if action == "vote":
        return ctx.vote()
    if action == "protect":
        best = min(eligible, key=lambda t: beliefs.get(t) - 0.3 * max(0, beliefs.bond(t)))
        return Directive("protect", "protect", best, reason=ctx.night_reason(best, "protect"))
    if action == "investigate":
        return ctx.investigate()
    if action == "night_action":
        return ctx.night_action()
    if action == "speak":
        if obs.channel == "mafia":
            return ctx.mafia_plan()
        return ctx.speak()
    raise ValueError(f"unsupported action type {action!r}")


class _Ctx:
    def __init__(self, obs, memory, beliefs, personality, rng, role, allies, eligible):
        self.obs, self.mem, self.b, self.pers, self.rng = obs, memory, beliefs, personality, rng
        self.pp, self.me, self.role, self.allies = personality.policy(), obs.agent_id, role, allies
        self.eligible = eligible
        # Non-teammates are preferred targets for accusations/votes; fall back if nothing else is legal.
        self.targets = [t for t in eligible if t not in allies] or eligible

    def noisy(self, ids, noise: float) -> list[str]:
        return sorted(ids, key=lambda t: -(self.b.get(t) + self.rng.gauss(0, noise)))

    def night_reason(self, target: str, action: str) -> str:
        """Explain the actual selection using only this player's observations."""
        name = self.mem.name(target)
        if self.obs.round_number == 1:
            return ("I don't have much to go on yet. I'll protect " + name + " based on my first impression."
                    if action == "protect" else
                    "I don't have much to go on yet, but I have doubts about " + name + ". I'll check them first.")
        parts = []
        relevant = [e for e in self.obs.public_events if e.get('round_number', 0) < self.obs.round_number
                    and e.get('payload', {}).get('agent_id') == target]
        speech = next((e for e in reversed(relevant) if e.get('type') == 'AGENT_SPEECH'
                       and e.get('payload', {}).get('text')), None)
        if speech:
            text = ' '.join(speech['payload']['text'].split())[:110].rstrip()
            parts.append(f"In round {speech['round_number']}, {name} said: “{text}”.")
        vote = next((e for e in reversed(relevant) if e.get('type') == 'VOTE_CAST'), None)
        if vote:
            parts.append(f"They also voted for {self.mem.name(vote['payload'].get('target_agent_id'))} in round {vote['round_number']}.")
        previous = next((a for a in reversed(self.mem.own_actions) if a.get('action_type') == action
                         and a.get('round', 0) < self.obs.round_number), None)
        if previous:
            parts.append(f"Last time, I {'protected' if action == 'protect' else 'investigated'} {self.mem.name(previous['target'])}.")
            if action == 'investigate' and previous['target'] in self.mem.investigations:
                result = 'Mafia' if self.mem.investigations[previous['target']] else 'not Mafia'
                parts.append(f"That investigation found they were {result}.")
        if action == 'protect':
            parts.append(f"My current trust and suspicion estimates make {name} my choice to protect.")
        else:
            parts.append(f"My current suspicions point me toward checking {name}.")
        return ' '.join(parts)[:500]

    # ---------- non-speech actions ----------
    def vote(self) -> Directive:
        pp, rnd = self.pp, self.obs.round_number
        leader = self.mem.current_vote_leader(rnd, exclude=self.allies | {self.me})

        def score(t: str) -> float:
            s = self.b.get(t)
            s += 0.15 * pp.recency_bias * self.mem.recent_accusation_count(t, rnd)
            s -= 0.6 * pp.loyalty_weight * max(0.0, self.b.bond(t))
            if self.role == "mafia" and t == leader:
                s += pp.bandwagon
            return s + self.rng.gauss(0, pp.vote_noise)

        best = max(self.targets, key=score)
        score_trust = self.b.get(best)
        bond = self.b.bond(best)
        pressure = self.mem.recent_accusation_count(best, rnd)
        reason = f"I chose {self.mem.name(best)} with a suspicion level of {score_trust:.0%}."
        if pressure:
            reason += f" I also weighed {pressure} recent accusation{'s' if pressure != 1 else ''} against them."
        if bond > 0:
            reason += " My positive relationship with them counted in their favor."
        if pp.vote_noise > 0:
            reason += " My tendency to act on instinct also affected the choice."
        return Directive("vote", "vote", best, "neutral", 0.5,
                         reason=reason)

    def investigate(self) -> Directive:
        fresh = [t for t in self.eligible if t not in self.mem.investigations] or self.eligible
        best = self.noisy(fresh, 0.03)[0]
        return Directive("investigate", "investigate", best, "calm", 0.4,
                         reason=self.night_reason(best, "investigate"))

    def night_action(self) -> Directive:
        if self.role != "mafia":
            raise ValueError(f"role {self.role!r} has no night action")
        best = self.mafia_target()
        return Directive("night_action", "kill", best, "calm", 0.4,
                         reason=f"eliminating the biggest threat (threat estimate {self.b.get(best):.2f})")

    def mafia_target(self) -> str:
        """Combine personal threat estimates with this round's teammates' proposals."""
        proposals = self.mem.mafia_proposals.get(self.obs.round_number, {})
        def score(target):
            support = sum(t == target for actor, t in proposals.items() if actor in self.allies)
            return self.b.get(target) + 0.30 * self.pers.personality.loyalty * support + self.rng.gauss(0, 0.03)
        return max(self.targets, key=score)

    def mafia_plan(self) -> Directive:
        if self.role != "mafia":
            raise ValueError("Only Mafia can plan in the private channel")
        return Directive("speak", "mafia_plan", self.mafia_target(), "calm", 0.4,
                         max(28, self.pp.max_words), "propose a threat to eliminate and consider teammates' suggestions")

    # ---------- speech ----------
    def _style(self, kind: str) -> tuple[str, float]:
        t = self.pers.personality
        base = {
            "accuse": ("angry" if t.aggressiveness > 0.6 else "suspicious", 0.30 + 0.45 * t.aggressiveness + 0.15 * t.impulsiveness),
            "counter_accuse": ("angry", 0.45 + 0.40 * t.aggressiveness),
            "defend_self": ("angry" if t.aggressiveness > 0.7 else "defensive", 0.35 + 0.35 * t.aggressiveness),
            "deflect": ("confident" if t.deceptiveness > 0.6 else "nervous", 0.30 + 0.30 * t.deceptiveness),
            "defend_ally": ("calm", 0.25 + 0.30 * t.loyalty),
            "call_out": ("suspicious", 0.40 + 0.30 * t.analytical),
            "reveal": ("confident", 0.55 + 0.30 * t.confidence),
            "fake_claim": ("confident", 0.55 + 0.30 * t.confidence),
            "question": ("curious", 0.25 + 0.20 * t.aggressiveness),
            "opinion": ("amused" if t.talkativeness > 0.8 and t.aggressiveness < 0.8 else "neutral", 0.25 + 0.20 * t.talkativeness),
        }
        emotion, intensity = base.get(kind, ("neutral", 0.4))
        return emotion, round(clamp(intensity + 0.1 * (t.confidence - 0.5)), 2)

    def d(self, kind: str, target: str | None, reason: str, **extra) -> Directive:
        emotion, intensity = self._style(kind)
        # Claims and call-outs must stay intact however terse the persona is.
        words = max(self.pp.max_words, 28) if kind in ("reveal", "fake_claim", "call_out") else self.pp.max_words
        return Directive("speak", kind, target, emotion, intensity, words, reason, extra)

    def speak(self) -> Directive:
        pp, pers, mem, b, rng = self.pp, self.pers, self.mem, self.b, self.rng
        t = pers.personality
        unanswered = [a for a in mem.unanswered_accusations_against(self.me) if a.actor in self.eligible]
        provoked = bool(unanswered)

        # 1. Detective reveals proof of a mafia player.
        if self.role == "detective":
            found = [x for x, is_m in mem.investigations.items()
                     if is_m and x in self.eligible and x not in mem.revealed_investigations]
            if found and (provoked or self.obs.round_number >= 2 or rng.random() < pp.reveal_eagerness):
                return self.d("reveal", found[0], "I have proof they are mafia; the town must act on it")

        # 2. Pressured mafia may bluff a detective claim.
        if (self.role == "mafia" and provoked and not any(r == "detective" for cl in mem.claims.values() for _, r in cl)
                and rng.random() < pp.fake_claim_prob):
            victim = self.noisy(self.targets, 0.03)[0]
            return self.d("fake_claim", victim, "under pressure: bluff a detective claim to redirect suspicion")

        # 3. Analytical agents call out contradictions.
        pend = [c for c in mem.pending_contradictions(self.eligible) if c.actor not in self.allies]
        if pend and (t.analytical >= pp.callout_threshold or rng.random() < 0.25 * t.aggressiveness):
            c = pend[-1]
            return self.d("call_out", c.actor, c.data.get("reason", "contradiction"), contradiction=c.data.get("reason"))

        # 4. Answer accusations.
        if unanswered:
            accuser = unanswered[-1].actor
            if rng.random() < pp.counter_accuse_prob:
                return self.d("counter_accuse", accuser, f"{mem.name(accuser)} accused me; attacking back")
            kind = "deflect" if self.role == "mafia" else "defend_self"
            return self.d(kind, accuser, f"{mem.name(accuser)} accused me; answering the charge")

        # Answer direct questions and challenge attacks on trusted players.
        speeches = [e for e in self.obs.public_events if e.get("type") == "AGENT_SPEECH"
                    and e.get("event_id", 0) > mem.answered_up_to]
        if speeches:
            last = speeches[-1]["payload"]
            actor, target = last.get("agent_id"), last.get("target_agent_id")
            is_question = last.get("speech_act") == "question" or (not last.get("speech_act") and "?" in last.get("text", ""))
            if actor in self.eligible and target == self.me and is_question:
                candidates = [x for x in self.targets if x != actor] or self.targets
                suspect = self.noisy(candidates, 0.03)[0]
                return self.d("answer", actor, "answering with my current suspicion", suspect_id=suspect)
            if target in self.eligible and actor != self.me and b.bond(target) > 0.3 and last.get("speech_act") == "accusation":
                return self.d("disagree", target, "challenging pressure on a trusted player")

        # 5. Defend teammates (mafia) or bonded players under pressure.
        pool = self.allies if self.role == "mafia" else {a for a in self.eligible if b.bond(a) > 0.3}
        need = 2 if self.role == "mafia" else 1
        threatened = [a for a in pool if a in self.eligible and mem.recent_accusation_count(a, self.obs.round_number) >= need]
        if threatened and rng.random() < pp.defend_ally_prob:
            return self.d("defend_ally", threatened[0], "a trusted player is under attack")

        # 6. Accuse once suspicion crosses my personal threshold.
        top = self.noisy(self.targets, 0.03)[0]
        s = b.get(top)
        if s >= pp.accuse_threshold or (s >= 0.45 and rng.random() < 0.2 * t.aggressiveness):
            return self.d("accuse", top, f"suspicion {s:.2f} reached my threshold {pp.accuse_threshold:.2f}")

        # 7. Otherwise probe or share a general read.
        if t.analytical >= 0.5:
            return self.d("question", top, f"gathering evidence on {mem.name(top)} (suspicion {s:.2f})")
        return self.d("opinion", top if rng.random() < 0.5 else None, "sharing a general impression")
