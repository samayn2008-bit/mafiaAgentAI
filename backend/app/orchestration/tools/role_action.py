"""Collect Mafia choices, resolve disagreements once, and apply one kill at dawn."""
from collections import Counter
import random
from app.schemas.agent import NightAction
from app.schemas.game import Phase, Role
from app.orchestration.tool_registry import validate_action
from app.orchestration.turn_manager import speaking_order


def apply(engine, actor: str, action: NightAction):
    if not isinstance(action, NightAction):
        raise ValueError("Night handler requires a NightAction")
    validate_action(engine.state, actor, action)
    engine.claim_action(actor)
    # Each ballot stays private to its author until all choices have been collected.
    return engine.emit("MAFIA_TARGET_CHOSEN", {"agent_id": actor,
                       "target_agent_id": action.target_agent_id}, "private", [actor])


def resolve(engine) -> str:
    if engine.state.phase != Phase.NIGHT:
        raise ValueError("Mafia choices resolve only at night")
    events = [e for e in engine.events if e.round_number == engine.state.round_number]
    if any(e.type == "MAFIA_TARGET_RESOLVED" for e in events):
        raise ValueError("Mafia choices already resolved")
    ballots = [e.payload for e in events if e.type == "MAFIA_TARGET_CHOSEN"]
    mafia = speaking_order(engine.state, Role.MAFIA)
    if not mafia or sorted(b["agent_id"] for b in ballots) != mafia:
        raise ValueError("Exactly one choice from each living Mafia player is required")
    tally = Counter(b["target_agent_id"] for b in ballots)
    tied = sorted(t for t, n in tally.items() if n == max(tally.values()))
    rng = random.Random(f"{engine.config.seed}|{engine.state.round_number}|mafia_tie")
    target = rng.choice(tied)
    engine.emit("MAFIA_TARGET_RESOLVED", {"target_agent_id": target, "tally": dict(tally)}, "private", mafia)
    return target


def resolve_dawn(engine) -> str:
    if engine.state.phase != Phase.DAWN:
        raise ValueError("Night kill resolves only at dawn")
    choices = [e for e in engine.events if e.type == "MAFIA_TARGET_RESOLVED"
               and e.round_number == engine.state.round_number]
    if len(choices) != 1:
        raise ValueError("Expected one resolved Mafia target")
    target = choices[0].payload["target_agent_id"]
    protected = any(e.type == "DOCTOR_PROTECTED" and e.round_number == engine.state.round_number
                    and e.payload["target_agent_id"] == target for e in engine.events)
    if protected:
        engine.emit("NIGHT_SURVIVED", {})
        return target
    engine.eliminate(target, "night")
    return target
