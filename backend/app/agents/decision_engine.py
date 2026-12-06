"""Decision engine (Person 1): AgentObservation -> validated typed action.

Pipeline: perceive (memory + beliefs) -> plan (deterministic, personality-driven)
-> verbalise (LLM, speech only) -> sanitise (length, secrecy, role claims) -> action.
The planner fixes action type, target and tone; the model can only choose wording,
so a model glitch can never produce an illegal or out-of-character move. Any model
failure degrades to a template line instead of stalling the game. The engine never
touches game state: it returns a *proposed* action for the orchestrator to validate.
"""
from __future__ import annotations

import asyncio
import random
import re
import time
from dataclasses import dataclass

from app.agents.beliefs import BeliefState
from app.agents.llm_client import GeminiClient, LLMClient, LLMError, extract_json
from app.agents.memory import AgentMemory
from app.agents.perception import Perceiver
from app.agents.personality import Personality
from app.agents.policy import Directive, plan
from app.agents.prompts import EMOTIONS, build_system_prompt, build_user_prompt
from app.agents.templates import clamp_words, render_message
from app.schemas.agent import (AgentAction, AgentObservation, InvestigateAction, NightAction,
                               SpeakAction, VoteAction, ProtectAction)

# What a mafia player must never say publicly.
_MAFIA_LEAKS = re.compile(
    r"\b(?:my|our)\s+(?:fellow\s+|mafia\s+)?(?:mafia|teammates?|partners?|team)\b|"
    r"\b(?:we|us)\s+(?:mafia|killed|chose|picked|targeted)\b|\blast night we\b", re.I)
_ROLE_CLAIM = re.compile(r"\bi(?:'m| am)\s+(?:the |a |an )?(detective|mafia|mafioso)\b|\bas (?:the |a )?(detective|mafia)\b", re.I)
MAX_MODEL_BELIEF_STEP = 0.15


@dataclass
class EngineStats:
    decisions: int = 0
    llm_calls: int = 0
    retries: int = 0
    fallbacks: int = 0
    guard_blocks: int = 0


class DecisionEngine:
    def __init__(self, agent_id: str, personality: Personality, llm: LLMClient, memory: AgentMemory,
                 beliefs: BeliefState, perceiver: Perceiver, seed: int | str = 0,
                 max_attempts: int = 2, time_budget: float = 20.0):
        self.agent_id, self.personality, self.llm = agent_id, personality, llm
        self.memory, self.beliefs, self.perceiver = memory, beliefs, perceiver
        self.seed, self.max_attempts, self.time_budget = seed, max_attempts, time_budget
        self.stats = EngineStats()
        self.procedural_dialogue = False
        self.last_directive: Directive | None = None
        self.last_intent: str | None = None

    async def decide(self, obs: AgentObservation) -> AgentAction:
        self.stats.decisions += 1
        self.perceiver.observe(obs)
        d = plan(obs, self.memory, self.beliefs, self.personality, self.perceiver.allies, self.seed)
        self.last_directive = d

        message, emotion, intent, proposals = None, d.emotion, d.reason, {}
        if d.action_type == "speak":
            message, emotion, intent, proposals = await self._verbalise(obs, d)
        if d.kind == "reveal" and d.target_id:
            self.memory.revealed_investigations.add(d.target_id)
        self.beliefs.apply_proposed(proposals, MAX_MODEL_BELIEF_STEP, obs.round_number, self.memory.max_event_id)
        self.memory.record_own_action(obs.round_number, d.action_type, d.target_id, message, obs.channel)
        self.last_intent = intent
        return self._build_action(obs, d, message, emotion)

    # ------------------------------------------------------------------
    def _build_action(self, obs: AgentObservation, d: Directive, message: str | None, emotion: str) -> AgentAction:
        aid = self.agent_id
        if d.action_type == "speak":
            target = d.target_id if d.target_id in obs.eligible_target_ids else None
            return SpeakAction(agent_id=aid, message=message or "...", target_agent_id=target,
                               emotion=emotion, intensity=d.intensity,
                               speech_act=({"accuse": "accusation", "counter_accuse": "accusation",
                                            "reveal": "accusation", "fake_claim": "accusation",
                                            "call_out": "accusation", "defend_self": "self_defense",
                                            "deflect": "self_defense", "defend_ally": "defense",
                                            "disagree": "defense", "question": "question",
                                            "answer": "answer"}.get(d.kind, "neutral")
                                           if self.procedural_dialogue else None))
        cls = {"protect": ProtectAction, "vote": VoteAction, "investigate": InvestigateAction, "night_action": NightAction}[d.action_type]
        return cls(agent_id=aid, target_agent_id=d.target_id, **({"reason": d.reason} if d.action_type in {"protect", "investigate", "vote"} else {}))

    async def _verbalise(self, obs: AgentObservation, d: Directive):
        if self.procedural_dialogue:
            from app.agents.dialogue import compose
            return compose(self.personality, d, obs, self.memory, self.seed), d.emotion, d.reason, {}
        nm = self.memory.name
        system = build_system_prompt(self.personality, str(obs.own_role), [nm(a) for a in sorted(self.perceiver.allies)], obs.channel)
        deadline = time.monotonic() + self.time_budget
        feedback = ""
        for attempt in range(self.max_attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if attempt:
                self.stats.retries += 1
            user = build_user_prompt(obs, self.memory, self.beliefs, d, feedback)
            ctx = {"directive": d.as_dict(), "personality": self.personality, "target_name": nm(d.target_id) if d.target_id else None,
                   "seed": f"{self.seed}|{self.agent_id}|{obs.round_number}|{attempt}"}
            try:
                self.stats.llm_calls += 1
                raw = await asyncio.wait_for(self.llm.generate(system, user, context=ctx), remaining)
                data = extract_json(raw)
                msg = str(data.get("message") or "").strip()
                from app.agents.dialogue import conversational
                msg = conversational(msg, self.memory)
                if obs.channel == "mafia" and any(msg == e.get("text") for e in obs.private_messages
                        if e.get("type") == "MAFIA_SPEECH" and e.get("agent_id") == self.agent_id
                        and e.get("round_number") == obs.round_number):
                    raise LLMError("repeated Mafia line; respond to your teammate and move the plan forward")
                if not msg:
                    raise LLMError("empty message")
            except (LLMError, TimeoutError, TypeError, KeyError, ValueError) as exc:
                feedback = f"Your previous reply was unusable ({type(exc).__name__}). Reply with the JSON object only."
                continue
            problem = self._violation(msg, d, obs)
            if problem:
                self.stats.guard_blocks += 1
                feedback = f"Your previous reply {problem}. Rewrite it without that."
                continue
            emo = data.get("emotion") if data.get("emotion") in EMOTIONS else d.emotion
            word_limit = min(d.max_words, 25) if isinstance(self.llm, GeminiClient) else int(d.max_words * 1.4)
            return (clamp_words(msg, word_limit)[:1000], emo,
                    str(data.get("intent_summary") or d.reason)[:300], self._proposals(data, obs))
        self.stats.fallbacks += 1
        if d.kind == "mafia_plan":
            from app.agents.dialogue import compose
            return compose(self.personality, d, obs, self.memory, self.seed), d.emotion, f"[fallback] {d.reason}", {}
        rng = random.Random(f"{self.seed}|{self.agent_id}|{obs.round_number}|fallback")
        msg = render_message(d.kind, self.personality, nm(d.target_id) if d.target_id else None,
                             d.max_words, rng, d.extra.get("contradiction"))
        return msg, d.emotion, f"[fallback] {d.reason}", {}

    @staticmethod
    def _violation(msg: str, d: Directive, obs: AgentObservation) -> str | None:
        if obs.channel == "mafia":
            return None
        if str(obs.own_role) == "mafia" and _MAFIA_LEAKS.search(msg):
            return "revealed secret mafia information in public"
        m = _ROLE_CLAIM.search(msg)
        if m:
            claimed = (m.group(1) or m.group(2)).lower()
            if not (claimed == "detective" and d.kind in ("reveal", "fake_claim")):
                return f"claimed to be {claimed}, which your plan does not call for"
        return None

    @staticmethod
    def _proposals(data: dict, obs: AgentObservation) -> dict[str, float]:
        out: dict[str, float] = {}
        raw = data.get("belief_updates")
        for item in raw if isinstance(raw, list) else []:
            try:
                aid, val = item["agent_id"], float(item["suspicion"])
            except (KeyError, TypeError, ValueError):
                continue
            if aid in obs.alive_player_ids and aid != obs.agent_id and 0.0 <= val <= 1.0:
                out[aid] = val
        return out
