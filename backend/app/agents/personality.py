"""Personality configuration and trait -> decision-policy mapping (Person 1).

Traits are NOT just pasted into a prompt. `Personality.policy()` converts them into
numeric parameters used by the deterministic planner in `policy.py` and by belief
updates in `perception.py`, so traits change *strategy* (who is accused, when, how
votes are cast) and the LLM only verbalises the chosen plan. Whether this really
shifts behaviour is measured empirically by `personality_probe.py` and the tests.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

TRAITS = ("talkativeness", "impulsiveness", "aggressiveness", "analytical", "trust", "confidence", "loyalty", "deceptiveness")
DATA_PATH = Path(os.getenv("PERSONALITIES_PATH") or Path(__file__).resolve().parents[2] / "data" / "personalities.json")


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


class Traits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    talkativeness: float = Field(0.5, ge=0, le=1)
    impulsiveness: float = Field(0.5, ge=0, le=1)
    aggressiveness: float = Field(0.5, ge=0, le=1)
    analytical: float = Field(0.5, ge=0, le=1)
    trust: float = Field(0.5, ge=0, le=1)         # baseline willingness to believe others
    confidence: float = Field(0.5, ge=0, le=1)    # decisiveness, forcefulness, willingness to reveal/bluff
    loyalty: float = Field(0.5, ge=0, le=1)
    deceptiveness: float = Field(0.5, ge=0, le=1)


@dataclass(frozen=True)
class PolicyParams:
    max_words: int              # speech length budget
    prior_suspicion: float      # starting suspicion of every other player
    accuse_threshold: float     # suspicion needed before publicly accusing
    weak_gain: float            # log-odds shift from weak evidence (an accusation, a vote)
    hard_gain: float            # log-odds shift from strong evidence (contradiction, counter-claim)
    recency_bias: float         # sway of recent accusations on votes
    loyalty_weight: float       # how strongly bonds protect allies from votes
    counter_accuse_prob: float  # chance of attacking back when accused
    defend_ally_prob: float     # chance of openly defending a bonded player
    bandwagon: float            # mafia tendency to join the leading vote
    vote_noise: float           # randomness in votes (impulsive = erratic, confident = steady)
    callout_threshold: float    # analytical level needed to call out contradictions publicly
    claim_belief: float         # how far a (possibly false) detective claim is believed
    fake_claim_prob: float      # chance a pressured mafia bluffs a detective claim
    reveal_eagerness: float     # detective's drive to reveal a found mafia early


class Personality(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    persona_id: str
    display_name: str
    voice_preset: str | None = None
    bio: str = ""
    speech_style: str = ""
    catchphrases: list[str] = Field(default_factory=list)
    personality: Traits = Field(default_factory=Traits)

    @property
    def traits(self) -> dict[str, float]:
        return {t: getattr(self.personality, t) for t in TRAITS}

    def with_traits(self, **overrides: float) -> "Personality":
        """Copy with some traits changed (used by controlled experiments)."""
        return self.model_copy(update={"personality": self.personality.model_copy(update=overrides)})

    def aliases(self) -> list[str]:
        """Names other players use for this character in speech (for target resolution)."""
        n = self.display_name
        out = [n]
        if n.lower().startswith("the "):
            out.append(n[4:])
        return out

    def policy(self) -> PolicyParams:
        t = self.personality
        return PolicyParams(
            max_words=int(12 + 58 * t.talkativeness),
            prior_suspicion=0.45 - 0.25 * t.trust,
            accuse_threshold=clamp(0.85 - 0.60 * t.impulsiveness - 0.10 * t.aggressiveness, 0.15, 0.85),
            weak_gain=0.20 + 0.60 * t.impulsiveness * (1 - 0.5 * t.analytical),
            hard_gain=0.60 + 0.80 * t.analytical,
            recency_bias=t.impulsiveness,
            loyalty_weight=0.15 + 0.60 * t.loyalty,
            counter_accuse_prob=clamp(0.15 + 0.80 * t.aggressiveness - 0.20 * t.loyalty, 0.0, 0.95),
            defend_ally_prob=clamp(t.loyalty * (1 - 0.7 * t.deceptiveness), 0.0, 1.0),
            bandwagon=0.25 * t.deceptiveness,
            vote_noise=max(0.01, 0.02 + 0.12 * t.impulsiveness - 0.03 * t.confidence),
            callout_threshold=clamp(0.9 - 0.5 * t.analytical, 0.3, 0.9),
            claim_belief=t.trust * (1 - 0.4 * t.analytical),
            fake_claim_prob=clamp(0.6 * t.deceptiveness * t.confidence, 0.0, 0.6),
            reveal_eagerness=clamp(0.3 * t.impulsiveness + 0.5 * t.confidence + 0.2 * t.aggressiveness, 0.0, 1.0),
        )

    def behavior_rules(self) -> str:
        """Natural-language behaviour rules for the system prompt, derived from the traits."""
        t, p = self.personality, self.policy()

        def band(v: float, low: str, mid: str, high: str) -> str:
            return low if v < 0.34 else high if v > 0.66 else mid

        rules = [
            band(t.talkativeness, "You speak briefly and only when it matters.", "You speak at a normal length.",
                 "You are long-winded and love holding the floor."),
            band(t.impulsiveness, "You wait for solid evidence before accusing anyone.",
                 "You accuse when suspicion builds up.", "You accuse quickly, on thin evidence, trusting your gut."),
            band(t.aggressiveness, "You avoid confrontation and keep a calm tone.", "You push back when challenged.",
                 "You attack anyone who accuses you or looks suspicious."),
            band(t.analytical, "You rely on gut feeling rather than logic.", "You balance intuition and logic.",
                 "You cite specific past statements, votes and contradictions."),
            band(t.trust, "You assume people are lying until proven otherwise.", "You give people a fair hearing.",
                 "You give people the benefit of the doubt."),
            band(t.confidence, "You sound hesitant and hedge your claims.", "You sound reasonably sure of yourself.",
                 "You sound absolutely certain, even when you are guessing."),
            band(t.loyalty, "You abandon allies the moment they look risky.", "You support allies when it is cheap.",
                 "You defend those who defended you and rarely vote against them."),
        ]
        return "\n".join(f"- {r}" for r in rules) + f"\n- Keep spoken messages under {p.max_words} words."


def load_personalities(path: Path | str = DATA_PATH) -> list[Personality]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    out = [Personality(**item) for item in raw]
    ids = [p.persona_id for p in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate persona_id in personality config")
    return out


def get_personality(persona_id: str, path: Path | str = DATA_PATH) -> Personality:
    for p in load_personalities(path):
        if p.persona_id == persona_id:
            return p
    raise KeyError(f"Unknown persona '{persona_id}'")
