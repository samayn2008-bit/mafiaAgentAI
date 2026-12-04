"""Bounded, deterministic scheduling shared by all game phases."""
from app.schemas.game import GameState, Role


def speaking_order(state: GameState, role: Role | None = None) -> list[str]:
    return sorted(p.agent_id for p in state.players if p.alive and (role is None or p.role == role))


def discussion_order(state: GameState, passes: int, role: Role | None = None):
    """Every eligible player gets one turn per pass; rotate the first speaker each round."""
    order = speaking_order(state, role)
    if not order:
        return
    offset = (state.round_number - 1) % len(order)
    order = order[offset:] + order[:offset]
    for pass_index in range(passes):
        for agent_id in order:
            yield pass_index, agent_id
