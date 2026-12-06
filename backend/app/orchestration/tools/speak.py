"""Apply validated public speech or private Mafia planning."""
from app.schemas.agent import SpeakAction
from app.schemas.game import Phase, Role
from app.orchestration.tool_registry import validate_action
from app.orchestration.turn_manager import speaking_order


def apply(engine, actor: str, action: SpeakAction, pass_index: int = 0):
    if not isinstance(action, SpeakAction):
        raise ValueError("Speech handler requires a SpeakAction")
    validate_action(engine.state, actor, action)
    engine.claim_action(actor, pass_index)
    payload = {"agent_id": actor, "text": action.message, "target_agent_id": action.target_agent_id,
               "emotion": action.emotion, "intensity": action.intensity}
    if action.speech_act is not None:
        payload["speech_act"] = action.speech_act
    if engine.state.phase == Phase.MAFIA_DISCUSSION:
        return engine.emit("MAFIA_SPEECH", payload, "private", speaking_order(engine.state, Role.MAFIA))
    return engine.emit("AGENT_SPEECH", payload)
