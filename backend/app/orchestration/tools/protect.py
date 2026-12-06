"""Record a doctor protection; only the engine resolves its effect at dawn."""
from app.schemas.agent import ProtectAction
from app.orchestration.tool_registry import validate_action


def apply(engine, actor, action):
    if not isinstance(action, ProtectAction):
        raise ValueError("Protection requires a ProtectAction")
    validate_action(engine.state, actor, action)
    engine.claim_action(actor)
    return engine.emit("DOCTOR_PROTECTED", {"agent_id": actor,
        "target_agent_id": action.target_agent_id, "reason": action.reason}, "private", [actor])
