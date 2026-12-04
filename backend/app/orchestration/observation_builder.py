"""Build a detached, least-privilege observation for exactly one player."""
from app.schemas.agent import AgentObservation
from app.schemas.events import GameEvent
from app.schemas.game import GameState, Phase, Role
from app.orchestration.communication import visible_events
from app.orchestration.tool_registry import allowed_actions, get_player, targets


def build_observation(state: GameState, events: list[GameEvent], agent_id: str) -> AgentObservation:
    player = get_player(state, agent_id)
    visible = visible_events(events, agent_id)
    # Preserve the payload fields consumed by P1, adding authoritative envelope metadata.
    private = [{**e.payload, "type": e.type, "event_id": e.event_id,
                "round_number": e.round_number, "phase": e.phase.value}
               for e in visible if e.visibility == "private"]
    if player.role == Role.MAFIA:
        private.append({"type": "mafia_team", "agent_ids":
                        [p.agent_id for p in state.players if p.role == Role.MAFIA]})
    return AgentObservation(
        agent_id=agent_id, round_number=state.round_number, phase=state.phase,
        own_role=player.role, alive_player_ids=[p.agent_id for p in state.players if p.alive],
        allowed_actions=allowed_actions(state, agent_id), eligible_target_ids=targets(state, agent_id),
        channel="mafia" if state.phase == Phase.MAFIA_DISCUSSION and player.role == Role.MAFIA else "public",
        public_events=[e.model_dump(mode="json") for e in visible if e.visibility == "public"],
        private_messages=private,
    )
