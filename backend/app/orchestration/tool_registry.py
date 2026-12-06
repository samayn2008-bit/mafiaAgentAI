"""Permissions derived only from authoritative state; shared by observations and handlers."""
from app.schemas.agent import AgentAction
from app.schemas.game import GameState, Phase, Player, Role


def get_player(state: GameState, agent_id: str) -> Player:
    for player in state.players:
        if player.agent_id == agent_id:
            return player
    raise ValueError(f"Unknown player: {agent_id}")


def allowed_actions(state: GameState, agent_id: str) -> list[str]:
    player = get_player(state, agent_id)
    if not player.alive or state.winner:
        return []
    if state.phase == Phase.DISCUSSION:
        return ["speak"]
    if state.phase == Phase.VOTING:
        return ["vote"]
    if state.phase == Phase.MAFIA_DISCUSSION:
        return ["speak"] if player.role == Role.MAFIA else []
    if state.phase == Phase.NIGHT:
        return {Role.MAFIA: ["night_action"], Role.DETECTIVE: ["investigate"], Role.DOCTOR: ["protect"]}.get(player.role, [])
    return []


def targets(state: GameState, agent_id: str) -> list[str]:
    actor = get_player(state, agent_id)
    if not allowed_actions(state, agent_id):
        return []
    return sorted(
        p.agent_id for p in state.players
        if p.alive and p.agent_id != agent_id
        and not (state.phase in {Phase.NIGHT, Phase.MAFIA_DISCUSSION}
                 and actor.role == Role.MAFIA and p.role == Role.MAFIA)
    )


def validate_action(state: GameState, expected_id: str, action: AgentAction) -> None:
    if action.agent_id != expected_id:
        raise ValueError("Actor identity mismatch")
    if action.action_type not in allowed_actions(state, expected_id):
        raise ValueError("Action forbidden")
    target = getattr(action, "target_agent_id", None)
    if target is None and action.action_type == "speak" and state.phase == Phase.DISCUSSION:
        return
    if target not in targets(state, expected_id):
        raise ValueError("Illegal target")
