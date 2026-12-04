"""Pure win detection, independent of agent beliefs or narration."""
from app.schemas.game import GameState, Role


def winner(state: GameState) -> str | None:
    living = [p for p in state.players if p.alive]
    if not living:
        raise ValueError("A valid game must have at least one living player")
    mafia = sum(p.role == Role.MAFIA for p in living)
    if mafia == 0:
        return "town"
    if mafia >= len(living) - mafia:
        return "mafia"
    return None
