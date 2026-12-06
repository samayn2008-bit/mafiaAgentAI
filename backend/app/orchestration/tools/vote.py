"""Record one vote per living player and deterministically resolve the tally."""
from collections import Counter
from app.schemas.agent import VoteAction
from app.schemas.game import Phase
from app.orchestration.tool_registry import validate_action
from app.orchestration.turn_manager import speaking_order


def apply(engine, actor: str, action: VoteAction):
    if not isinstance(action, VoteAction):
        raise ValueError("Vote handler requires a VoteAction")
    validate_action(engine.state, actor, action)
    engine.claim_action(actor)
    engine.emit("VOTE_REASON", {"agent_id": actor, "target_agent_id": action.target_agent_id,
                                "reason": action.reason}, "private", [actor])
    return engine.emit("VOTE_CAST", {"agent_id": actor, "target_agent_id": action.target_agent_id})


def resolve(engine) -> str:
    if engine.state.phase != Phase.RESOLUTION:
        raise ValueError("Votes resolve only during vote resolution")
    events = [e for e in engine.events if e.round_number == engine.state.round_number]
    if any(e.type == "VOTING_COMPLETED" for e in events):
        raise ValueError("Votes already resolved")
    votes = [e.payload for e in events if e.type == "VOTE_CAST"]
    voters = [v["agent_id"] for v in votes]
    if sorted(voters) != speaking_order(engine.state):
        raise ValueError("Exactly one vote from each living player is required")
    tally = Counter(v["target_agent_id"] for v in votes)
    target = min(tally, key=lambda t: (-tally[t], t))
    engine.emit("VOTING_COMPLETED", {"tally": dict(tally), "eliminated_agent_id": target})
    engine.eliminate(target, "vote")
    return target
