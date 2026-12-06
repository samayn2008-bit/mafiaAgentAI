"""Per-agent memory (Person 1).

Three layers, all plain Python (no vector DB): bounded short-term conversation,
long-term episodic events (with importance-based compaction), and structured social
facts (claims, accusations, defences, votes, contradictions, investigations).

Input is exactly what the orchestrator provides: public events are `GameEvent`
dicts (`event_id, game_id, type, round_number, phase, payload`) and private
messages are payload dicts. The published AGENT_SPEECH payload carries no target,
so who is being accused/defended is resolved from the text via `Roster.mentions`.
"""
from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable

UNIQUE_ROLES = {"detective"}
_CLAIM_RE = re.compile(
    r"\bi(?:'m| am)\s+(?:definitely |really |actually |truly )?(?:the |a |an )?(detective|mafia|mafioso|citizen|townsperson|villager)\b", re.I)
_ROLE_ALIAS = {"mafioso": "mafia", "townsperson": "citizen", "villager": "citizen"}
_SELF_DEFENSE_RE = re.compile(
    r"\bi(?:'m| am)\s+(?:not|innocent|clean|no)\b|\babout me\b|\baccus(?:e|ed|ing) me\b|"
    r"\bsuspect(?:ing|ed)? me\b|\btargeting me\b|\bblam(?:e|ing) me\b", re.I)
_STRONG_ACCUSE_RE = re.compile(
    r"\bguilt\w*|\blook at yourself\b|\byou(?:'re| are) (?:the )?(?:mafia|lying|a liar)\b|\bhide your\b", re.I)
_NEG_TRUST_RE = re.compile(r"\b(?:don't|do not|can't|cannot|never|won't|not)\s+(?:\w+\s+)?(?:trust|believe)\b", re.I)
_DEFEND_RE = re.compile(
    r"\bvouch\w*|\bi (?:trust|believe)\b|\b(?:can|should|must) trust\b|\bdefend\w*|\binnocent\b|\bnot (?:the )?mafia\b|\bis clean\b|\bon our side\b", re.I)
_ACCUSE_RE = re.compile(
    r"\bsuspicious|\bsuspect\b|\baccus\w*|\blying|\bliar|\blies\b|\bmafia\b|\bguilt\w*|\bsus\b|\bfishy|\bhiding|\bculprit\w*|"
    r"\bvote (?:for|out)|\beliminate|\badd up|\bcontradict\w*|\bexplanation|\bshady", re.I)
_DECLARE_VOTE_RE = re.compile(r"\b(?:i(?:'ll| will|'m going to| am going to)?\s+vote|voting (?:for|on)|my vote)\b", re.I)


def classify_speech(text: str, emotion: str | None, has_target: bool) -> str:
    """-> 'accusation' | 'defense' | 'self_defense' | 'neutral'. Heuristic by design."""
    if not has_target:
        return "neutral"
    if _SELF_DEFENSE_RE.search(text):
        return "accusation" if _STRONG_ACCUSE_RE.search(text) else "self_defense"
    if _NEG_TRUST_RE.search(text):
        return "accusation"
    if _DEFEND_RE.search(text):
        return "defense"
    if _ACCUSE_RE.search(text) or (emotion or "") in ("angry", "suspicious"):
        return "accusation"
    return "neutral"


def find_claim(text: str) -> str | None:
    m = _CLAIM_RE.search(text)
    if not m:
        return None
    role = m.group(1).lower()
    return _ROLE_ALIAS.get(role, role)


class Roster:
    """Public cast information: id -> display name, plus resolving names/ids in text."""

    def __init__(self, names: dict[str, str] | None = None, aliases: dict[str, list[str]] | None = None):
        self.names: dict[str, str] = dict(names or {})
        self._aliases = {k: list(v) for k, v in (aliases or {}).items()}
        self._pattern: re.Pattern | None = None
        self._lookup: dict[str, str] = {}

    def add(self, agent_id: str, name: str | None = None, aliases: Iterable[str] = ()) -> None:
        if name:
            self.names[agent_id] = name
        else:
            self.names.setdefault(agent_id, agent_id)
        if aliases:
            self._aliases[agent_id] = list(aliases)
        self._pattern = None

    def name(self, agent_id: str | None) -> str:
        if not agent_id:
            return "someone"
        return self.names.get(agent_id, agent_id)

    def _build(self) -> None:
        lookup: dict[str, str] = {}
        for pid in self.names:
            forms = {pid, pid.replace("_", " ")} | set(self._aliases.get(pid, [])) | {self.names[pid]}
            for f in forms:
                lookup[f.lower()] = pid
        self._lookup = lookup
        parts = sorted(lookup, key=len, reverse=True)
        self._pattern = re.compile(r"(?<!\w)(" + "|".join(re.escape(p) for p in parts) + r")(?!\w)", re.I) if parts else None

    def mentions(self, text: str, exclude: Iterable[str] = ()) -> list[str]:
        """Player ids mentioned in `text`, in order of first appearance."""
        if self._pattern is None:
            self._build()
        if not self._pattern:
            return []
        skip, out = set(exclude), []
        for m in self._pattern.finditer(text):
            pid = self._lookup[m.group(1).lower()]
            if pid not in skip and pid not in out:
                out.append(pid)
        return out


@dataclass
class Interaction:
    kind: str  # accusation | defense | vote | claim | counterclaim | contradiction | elimination | investigation | team
    actor: str | None
    target: str | None
    round: int
    event_id: int
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class MemoryItem:
    event_id: int
    round: int
    phase: str
    kind: str
    text: str
    importance: float
    actors: tuple[str, ...] = ()


class AgentMemory:
    def __init__(self, owner_id: str, roster: Roster | None = None, short_term_size: int = 12, max_episodes: int = 60):
        self.owner_id = owner_id
        self.roster = roster or Roster()
        self.short_term: deque[MemoryItem] = deque(maxlen=short_term_size)
        self.episodes: list[MemoryItem] = []
        self.summaries: list[str] = []
        self.max_episodes = max_episodes

        self.claims: dict[str, list[tuple[int, str]]] = {}
        self.accusations: list[Interaction] = []
        self.defenses: list[Interaction] = []
        self.votes: dict[int, dict[str, str]] = {}
        self.declared_votes: dict[tuple[int, str], str] = {}
        self.contradictions: list[Interaction] = []
        self.eliminated: dict[str, str | None] = {}
        self.investigations: dict[str, bool] = {}
        self.revealed_investigations: set[str] = set()
        self.own_actions: list[dict[str, Any]] = []
        self.mafia_proposals: dict[int, dict[str, str]] = {}

        self._seen_events: set[tuple[str, int]] = set()
        self._seen_private: set[str] = set()
        self.max_event_id = 0
        self.answered_up_to = 0

    def name(self, agent_id: str | None) -> str:
        return self.roster.name(agent_id)

    def _remember(self, item: MemoryItem) -> None:
        self.short_term.append(item)
        if item.importance >= 0.5:
            self.episodes.append(item)
            if len(self.episodes) > self.max_episodes:
                self.compact()

    # ------------------------------------------------------------ ingestion
    def ingest_event(self, ev: dict[str, Any]) -> list[Interaction]:
        """Absorb one public event dict; returns new structured interactions (empty if already seen)."""
        eid = int(ev.get("event_id", 0))
        key = (str(ev.get("game_id", "")), eid)
        if key in self._seen_events:
            return []
        self._seen_events.add(key)
        self.max_event_id = max(self.max_event_id, eid)
        kind, rnd, phase, p = ev.get("type", ""), int(ev.get("round_number", 0)), str(ev.get("phase", "")), ev.get("payload") or {}
        out: list[Interaction] = []
        if kind == "GAME_STARTED":
            for pid in p.get("player_ids", []):
                self.roster.add(pid)
        elif kind == "AGENT_SPEECH":
            out += self._speech(eid, rnd, phase, p)
        elif kind == "VOTE_CAST":
            out += self._vote(eid, rnd, phase, p.get("agent_id"), p.get("target_agent_id"))
        elif kind == "PLAYER_ELIMINATED":
            who, role = p.get("agent_id"), p.get("role")
            self.eliminated[who] = role
            how = p.get("reason")
            text = f"{self.name(who)} was eliminated" + (f" ({how})" if how else "") + (f" and was revealed as {role}" if role else "")
            self._remember(MemoryItem(eid, rnd, phase, "elimination", text, 0.95, (who,)))
            out.append(Interaction("elimination", None, who, rnd, eid, {"role": role, "reason": how}))
        elif kind == "VOTING_COMPLETED":
            self._remember(MemoryItem(eid, rnd, phase, "narration", f"Vote tally: {p.get('tally')}", 0.1))
        elif kind in ("PHASE_CHANGED", "GAME_ENDED"):
            self._remember(MemoryItem(eid, rnd, phase, "narration", f"{kind.replace('_', ' ').title()}: {p}", 0.1))
        return out

    def _speech(self, eid: int, rnd: int, phase: str, p: dict) -> list[Interaction]:
        out: list[Interaction] = []
        actor, text = p.get("agent_id"), str(p.get("text", ""))
        if not actor:
            return out
        if actor == self.owner_id:
            self.answered_up_to = max(self.answered_up_to, eid)
        mentioned = [p["target_agent_id"]] if p.get("target_agent_id") else self.roster.mentions(text, exclude=[actor])
        target = mentioned[0] if mentioned else None
        kind = classify_speech(text, p.get("emotion"), target is not None)
        act = p.get("speech_act")
        if act in {"accusation", "defense", "self_defense", "question", "answer", "neutral"}:
            kind = act if target is not None else "neutral"
        claim = find_claim(text)
        importance, label, mkind = 0.2, f'{self.name(actor)} said: "{text}"', "speech"
        if kind == "accusation":
            it = Interaction("accusation", actor, target, rnd, eid, {"text": text, "claims": claim})
            self.accusations.append(it)
            out.append(it)
            importance = 0.8 if target == self.owner_id else 0.6
            label, mkind = f'{self.name(actor)} accused {self.name(target)}: "{text}"', "accusation"
        elif kind == "defense":
            it = Interaction("defense", actor, target, rnd, eid, {"text": text})
            self.defenses.append(it)
            out.append(it)
            importance = 0.7 if target == self.owner_id else 0.55
            label, mkind = f'{self.name(actor)} defended {self.name(target)}: "{text}"', "defense"
        if claim and actor != self.owner_id:
            out += self._claim(eid, rnd, actor, claim)
            importance, mkind = max(importance, 0.8), "claim"
            label = f'{self.name(actor)} claimed to be {claim}: "{text}"'
        if target and kind != "defense" and _DECLARE_VOTE_RE.search(text):
            self.declared_votes[(rnd, actor)] = target
        self._remember(MemoryItem(eid, rnd, phase, mkind, label, importance, tuple(x for x in (actor, target) if x)))
        return out

    def _claim(self, eid: int, rnd: int, actor: str, role: str) -> list[Interaction]:
        out = [Interaction("claim", actor, None, rnd, eid, {"role": role})]
        prior = self.claims.setdefault(actor, [])
        for _, old in prior:
            if old != role:
                c = Interaction("contradiction", actor, None, rnd, eid,
                                {"reason": f"{self.name(actor)} claimed {old} earlier but now claims {role}"})
                self.contradictions.append(c)
                out.append(c)
                break
        if role in UNIQUE_ROLES:
            for other, cl in self.claims.items():
                if other != actor and other not in self.eliminated and any(r == role for _, r in cl):
                    out.append(Interaction("counterclaim", actor, other, rnd, eid, {"role": role}))
        prior.append((rnd, role))
        return out

    def _vote(self, eid: int, rnd: int, phase: str, voter: str | None, target: str | None) -> list[Interaction]:
        out: list[Interaction] = []
        if not voter or not target:
            return out
        self.votes.setdefault(rnd, {})[voter] = target
        out.append(Interaction("vote", voter, target, rnd, eid))
        reason = None
        declared = self.declared_votes.get((rnd, voter))
        if declared and declared != target:
            reason = f"{self.name(voter)} said they would vote {self.name(declared)} but voted {self.name(target)}"
        elif any(d.actor == voter and d.target == target for d in self.defenses):
            reason = f"{self.name(voter)} defended {self.name(target)} earlier but then voted for them"
        if reason:
            c = Interaction("contradiction", voter, target, rnd, eid, {"reason": reason})
            self.contradictions.append(c)
            out.append(c)
            self._remember(MemoryItem(eid, rnd, phase, "contradiction", reason, 0.9, (voter,)))
        self._remember(MemoryItem(eid, rnd, phase, "vote", f"{self.name(voter)} voted for {self.name(target)}", 0.5, (voter, target)))
        return out

    def ingest_private(self, msg: dict[str, Any], round_: int) -> list[Interaction]:
        """Absorb one authorised private message (a payload dict). Idempotent."""
        key = repr(sorted(msg.items(), key=lambda kv: kv[0]))
        if key in self._seen_private:
            return []
        self._seen_private.add(key)
        eid = int(msg.get("event_id", self.max_event_id))
        round_ = int(msg.get("round_number", round_))
        if msg.get("type") == "MAFIA_SPEECH":
            actor, target = msg.get("agent_id"), msg.get("target_agent_id")
            if actor and target:
                self.mafia_proposals.setdefault(round_, {})[actor] = target
                self._remember(MemoryItem(eid, round_, "mafia_discussion", "mafia_plan",
                    f'Private Mafia plan from {self.name(actor)}: {msg.get("text", "")}', 0.7, (actor, target)))
            return []
        if "is_mafia" in msg and msg.get("target_agent_id"):
            t, is_m = msg["target_agent_id"], bool(msg["is_mafia"])
            self.investigations[t] = is_m
            self._remember(MemoryItem(eid, round_, "night", "investigation",
                                      f"My investigation: {self.name(t)} {'IS' if is_m else 'is NOT'} mafia", 1.0, (t,)))
            return [Interaction("investigation", None, t, round_, eid, {"is_mafia": is_m})]
        if msg.get("type") == "mafia_team":
            ids = [i for i in msg.get("agent_ids", []) if i != self.owner_id]
            self._remember(MemoryItem(eid, round_, "setup", "team", "My mafia teammates: " + ", ".join(self.name(i) for i in ids), 0.9, tuple(ids)))
            return [Interaction("team", None, None, round_, eid, {"agent_ids": ids})]
        self._remember(MemoryItem(eid, round_, "private", "private", f"Private info: {msg}", 0.6))
        return []

    def record_own_action(self, round_: int, action_type: str, target: str | None, message: str | None,
                          channel: str = "public") -> None:
        self.own_actions.append({"round": round_, "action_type": action_type, "target": target, "message": message})
        self.answered_up_to = self.max_event_id
        if message:
            kind = "mafia_plan" if channel == "mafia" else "own_speech"
            self._remember(MemoryItem(self.max_event_id, round_, "own", kind, f'I said: "{message}"', 0.5))

    # -------------------------------------------------------------- queries
    def unanswered_accusations_against(self, agent_id: str) -> list[Interaction]:
        return [a for a in self.accusations if a.target == agent_id and a.event_id > self.answered_up_to]

    def accusations_on(self, agent_id: str) -> list[Interaction]:
        return [a for a in self.accusations if a.target == agent_id]

    def recent_accusation_count(self, agent_id: str, round_: int) -> int:
        return sum(1 for a in self.accusations if a.target == agent_id and a.round >= round_ - 1)

    def current_vote_leader(self, round_: int, exclude: Iterable[str] = ()) -> str | None:
        skip, tally = set(exclude), {}
        for t in self.votes.get(round_, {}).values():
            if t not in skip:
                tally[t] = tally.get(t, 0) + 1
        return max(sorted(tally), key=lambda t: tally[t]) if tally else None

    def pending_contradictions(self, alive: Iterable[str]) -> list[Interaction]:
        alive = set(alive)
        return [c for c in self.contradictions if c.actor in alive and c.event_id > self.answered_up_to]

    def relevant(self, about: Iterable[str] = (), k: int = 8, exclude_kinds: Iterable[str] = ()) -> list[MemoryItem]:
        """Top-k memories by importance + mention of `about` + recency, returned chronologically."""
        about = set(about)
        pool = self.episodes + [m for m in self.short_term if m not in self.episodes]
        pool = [m for m in pool if m.kind not in exclude_kinds]
        if not pool:
            return []
        hi = max(m.event_id for m in pool) or 1

        def score(m: MemoryItem) -> float:
            return m.importance + (0.5 if about & set(m.actors) else 0.0) + 0.3 * (m.event_id / hi)

        return sorted(sorted(pool, key=score, reverse=True)[:k], key=lambda m: m.event_id)

    def prompt_block(self, about: Iterable[str] = (), k: int = 8, exclude_kinds: Iterable[str] = ()) -> str:
        lines = [f"- (round {m.round}) {m.text}" for m in self.relevant(about, k, exclude_kinds)]
        parts = []
        if self.summaries:
            parts.append("Earlier rounds (summary):\n" + "\n".join(f"- {s}" for s in self.summaries))
        parts.append("Key memories:\n" + ("\n".join(lines) if lines else "- (nothing notable yet)"))
        return "\n".join(parts)

    def compact(self, keep: int | None = None) -> None:
        """Summarise and drop the least important episodes; contradictions, investigations and
        eliminations (highest importance) survive longest. Structured facts are never dropped."""
        keep = keep if keep is not None else self.max_episodes // 2
        if len(self.episodes) <= keep:
            return
        order = sorted(self.episodes, key=lambda m: (m.importance, m.event_id))
        drop = order[: len(self.episodes) - keep]
        gone = {id(m) for m in drop}
        by_round: dict[int, dict[str, int]] = {}
        for m in drop:
            by_round.setdefault(m.round, {}).setdefault(m.kind, 0)
            by_round[m.round][m.kind] += 1
        for r in sorted(by_round):
            detail = ", ".join(f"{n} {k}" for k, n in sorted(by_round[r].items()))
            self.summaries.append(f"Round {r}: older minor events summarised ({detail}).")
        self.episodes = [m for m in self.episodes if id(m) not in gone]

    def claim_strings(self) -> dict[str, list[str]]:
        return {a: [f"R{r}:{role}" for r, role in cl] for a, cl in self.claims.items()}
