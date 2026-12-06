"""Template speech renderer (Person 1).

Used by `MockLLMClient` (offline tests/demos) and as the last-resort fallback when a
real model fails, so a game never stalls on a bad response. Every template names its
target (the published speech event carries no target field, so other agents resolve
targets from the text) and is written so `memory.classify_speech` reads it correctly
(this is enforced by a test).
"""
from __future__ import annotations

import random

from app.agents.personality import Personality

CORE = {
    "answer": ["{t}, I am still comparing the claims. I do not have proof yet."],
    "disagree": ["I will defend {t}; that argument has not convinced me."],
    "mafia_plan": ["I propose targeting {t} tonight. Let us compare the threats and agree on our choice."],
    "accuse": ["{t}, I do not like how you have been acting. I think you are mafia.",
               "Everything points at {t}. I am accusing {t} openly."],
    "counter_accuse": ["Accusing me, {t}? That is exactly what the mafia would do. Look at yourself!",
                       "{t}, you are throwing blame at me to hide your own guilt."],
    "defend_self": ["{t}, you are wrong about me. I am not the mafia.",
                    "I understand the suspicion, {t}, but I am innocent."],
    "deflect": ["{t}, I see no reason to suspect me. Let us look at the facts, not feelings.",
                "Calm down, {t}. Targeting me helps nobody but whoever is really hiding."],
    "defend_ally": ["I trust {t}. I will vouch for them; the accusations are weak.",
                    "Leave {t} alone. I believe they are innocent."],
    "call_out": ["{t}, your story does not add up. {contradiction}.",
                 "Notice this, everyone: {contradiction}. {t} owes us an explanation."],
    "reveal": ["I am the detective, and I investigated {t}. They are mafia. Vote them out!",
               "Listen closely: I am the detective. {t} is mafia, and I have the proof."],
    "fake_claim": ["I am the detective, and I investigated {t} last night. They are mafia. Trust me!",
                   "Time to come clean: I am the detective. {t} is mafia, I checked."],
    "question": ["{t}, can you explain your last vote? Something does not sit right.",
                 "I have a question for {t}: who are you leaning toward, and why so quiet?"],
    "opinion": ["I am still gathering my thoughts, but I want to hear more from everyone.",
                "Nothing is certain yet. Let us not rush, and watch how people vote."],
}
ELAB = {
    "accuse": ["Think about their earlier statements.", "I have watched them closely.",
               "My instinct has not failed me before.", "The pattern is hard to ignore."],
    "defend_self": ["Check my record if you doubt me.", "I have nothing to hide here."],
    "default": ["That is my honest read of the table.", "I will explain my reasoning if anyone asks.",
                "Let the others weigh in too.", "We cannot afford a mistake today."],
}


def clamp_words(text: str, max_words: int) -> str:
    """Trim to at most max_words, preferring a sentence boundary."""
    words = text.split()
    if len(words) <= max_words:
        return text.strip()
    cut = " ".join(words[:max_words])
    last = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
    if last > len(cut) * 0.5:
        return cut[: last + 1]
    return cut.rstrip(",;: ") + "."


def render_message(kind: str, personality: Personality, target_name: str | None, max_words: int,
                   rng: random.Random, contradiction: str | None = None) -> str:
    text = rng.choice(CORE.get(kind, CORE["opinion"])).format(
        t=target_name or "everyone", contradiction=contradiction or "your statements conflict")
    sentences = [text]
    if personality.catchphrases and rng.random() < 0.3 + 0.5 * personality.personality.talkativeness:
        sentences.append(rng.choice(personality.catchphrases).rstrip(".!") + ".")
    pool = list(ELAB.get(kind, [])) + ELAB["default"]
    rng.shuffle(pool)
    while sum(len(s.split()) for s in sentences) < 0.75 * max_words and pool:
        sentences.append(pool.pop())
    return clamp_words(" ".join(sentences), max_words)
