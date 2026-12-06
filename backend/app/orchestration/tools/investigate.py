"""Resolve an investigation using game truth and deliver it only to its actor."""
from app.schemas.agent import InvestigateAction
from app.schemas.game import Role
from app.orchestration.tool_registry import get_player, validate_action


def apply(engine, actor: str, action: InvestigateAction):
    if not isinstance(action, InvestigateAction):
        raise ValueError("Investigation handler requires an InvestigateAction")
    validate_action(engine.state, actor, action)
    engine.claim_action(actor)
    target = get_player(engine.state, action.target_agent_id)
    return engine.emit("INVESTIGATION_RESULT", {
        "agent_id": actor, "reason": action.reason, "target_agent_id": target.agent_id, "is_mafia": target.role == Role.MAFIA,
    }, "private", [actor])
