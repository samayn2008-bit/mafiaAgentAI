### Holds the main state
### Who is alive, each player’s real role, the round, and the current phase 
### It records events when the phase changes or a player is eliminated

import random
from app.schemas.game import GameConfig, GameState, Phase, Player
from app.schemas.events import GameEvent
from app.orchestration.win_conditions import winner
class GameEngine:
    """Minimal mock-game engine. Advanced rule configuration is not implemented."""
    _allowed_transitions = {
        Phase.SETUP: {Phase.NIGHT},
        Phase.NIGHT: {Phase.DAWN},
        Phase.DAWN: {Phase.DISCUSSION, Phase.ENDED},
        Phase.DISCUSSION: {Phase.VOTING},
        Phase.VOTING: {Phase.RESOLUTION},
        Phase.RESOLUTION: {Phase.NIGHT, Phase.ENDED},
        Phase.ENDED: set(),
    }

    def __init__(self, game_id: str, config: GameConfig | None = None):
        self.config = config or GameConfig()
        role_counts = {role: self.config.roles.count(role) for role in set(self.config.roles)}
        if (len(self.config.roles) != 5 or role_counts != {
                "mafia": 1, "detective": 1, "citizen": 3
        }):
            raise ValueError("Starter engine supports exactly 1 Mafia, 1 Detective, 3 Citizens")
        if (self.config.first_phase != "night" or self.config.tie_rule != "lowest_agent_id"
                or self.config.night_action_order != ["investigate", "mafia_kill"]):
            raise ValueError("Unsupported starter rules")
        roles = list(self.config.roles)
        random.Random(self.config.seed).shuffle(roles)
        self.state = GameState(game_id=game_id, players=[Player(agent_id=f"player_{i+1}", role=r) for i,r in enumerate(roles)])
        self.events: list[GameEvent] = []
        self.emit("GAME_STARTED", {"player_ids": [p.agent_id for p in self.state.players]})
    def emit(self, kind, payload, visibility="public", audience=None):
        event = GameEvent(event_id=len(self.events)+1, game_id=self.state.game_id, type=kind,
            round_number=self.state.round_number, phase=self.state.phase, visibility=visibility,
            audience=audience or [], payload=payload)
        self.events.append(event)
        return event
    def transition(self, phase):
        if phase not in self._allowed_transitions[self.state.phase]:
            raise ValueError(f"Invalid phase transition: {self.state.phase.value} -> {phase.value}")
        if phase == Phase.ENDED and self.state.winner is None:
            raise ValueError("Cannot end the game before a winner is determined")
        self.state.phase = phase
        self.emit("PHASE_CHANGED", {"phase": phase.value})

    def eliminate(self, target, reason):
        if self.state.phase not in {Phase.DAWN, Phase.RESOLUTION}:
            raise ValueError("Eliminations can only be resolved at dawn or vote resolution")
        player = next((p for p in self.state.players if p.agent_id == target), None)
        if player is None:
            raise ValueError(f"Unknown player: {target}")
        if not player.alive: raise ValueError("Player already eliminated")
        player.alive = False
        payload = {"agent_id": target, "reason": reason}
        if self.config.reveal_role_on_elimination: payload["role"] = player.role.value
        self.emit("PLAYER_ELIMINATED", payload)
    def check_winner(self):
        if self.state.phase not in {Phase.DAWN, Phase.RESOLUTION}:
            raise ValueError("Win conditions can only be checked after a resolution")
        self.state.winner = winner(self.state)
        if self.state.winner:
            self.transition(Phase.ENDED)
            self.emit("GAME_ENDED", {"winner": self.state.winner})
        return self.state.winner
