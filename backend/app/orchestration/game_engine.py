"""Authoritative state, guarded phase changes, and classified canonical events."""
from collections import Counter
from copy import deepcopy
import random

from app.schemas.game import GameConfig, GameState, Phase, Player, Role
from app.schemas.events import GameEvent
from app.orchestration.tool_registry import get_player
from app.orchestration.win_conditions import winner


class GameEngine:
    _allowed_transitions = {
        Phase.SETUP: {Phase.NIGHT, Phase.MAFIA_DISCUSSION},
        Phase.MAFIA_DISCUSSION: {Phase.NIGHT},
        Phase.NIGHT: {Phase.DAWN},
        Phase.DAWN: {Phase.DISCUSSION, Phase.ENDED},
        Phase.DISCUSSION: {Phase.VOTING},
        Phase.VOTING: {Phase.RESOLUTION},
        Phase.RESOLUTION: {Phase.NIGHT, Phase.MAFIA_DISCUSSION, Phase.ENDED},
        Phase.ENDED: set(),
    }
    _private_events = {"VOTE_REASON", "DOCTOR_PROTECTED", "INVESTIGATION_RESULT", "MAFIA_SPEECH", "MAFIA_TARGET_CHOSEN", "MAFIA_TARGET_RESOLVED"}
    _inspector_events = {"ACTION_FAILED", "BELIEF_UPDATED", "AGENT_OBSERVATION_FAILED"}

    def __init__(self, game_id: str, config: GameConfig | None = None):
        self.config = (config or GameConfig()).model_copy(deep=True)
        counts = Counter(self.config.roles)
        expected = {5: {Role.MAFIA: 1, Role.DETECTIVE: 1, Role.CITIZEN: 3},
                    8: {Role.MAFIA: 2, Role.DETECTIVE: 1, Role.DOCTOR: 1, Role.CITIZEN: 4}}
        if counts != expected.get(len(self.config.roles)):
            raise ValueError("Supported rosters: 1 Mafia/1 Detective/3 Citizens or 2 Mafia/1 Police/1 Doctor/4 Citizens")
        if (self.config.first_phase != "night" or self.config.tie_rule != "lowest_agent_id"
                or self.config.night_action_order != ["investigate", "mafia_kill"]):
            raise ValueError("Unsupported rules: night first, investigation before kill, lowest ID vote tie-break")
        if not game_id.strip():
            raise ValueError("game_id must be nonempty")
        roles = list(self.config.roles)
        random.Random(self.config.seed).shuffle(roles)
        self.state = GameState(game_id=game_id, players=[
            Player(agent_id=f"player_{i + 1}", role=role) for i, role in enumerate(roles)])
        self.events: list[GameEvent] = []
        self._action_slots: set[tuple[int, Phase, str, int]] = set()
        self._run_claimed = False
        self.emit("GAME_STARTED", {"player_ids": [p.agent_id for p in self.state.players]})

    def assign_mafia(self, agent_ids: list[str]) -> None:
        """Assign selected Mafia before the game starts; shuffle the remaining roles."""
        expected = sum(role == Role.MAFIA for role in self.config.roles)
        valid_ids = {p.agent_id for p in self.state.players}
        if self._run_claimed or self.state.phase != Phase.SETUP or len(self.events) != 1:
            raise ValueError("Roles can only be selected before the game starts")
        if len(agent_ids) != expected or len(set(agent_ids)) != expected or not set(agent_ids) <= valid_ids:
            raise ValueError(f"Choose exactly {expected} distinct players from the cast")
        other_roles = [role for role in self.config.roles if role != Role.MAFIA]
        random.Random(f'{self.config.seed}|selected-mafia').shuffle(other_roles)
        remaining = iter(other_roles)
        selected = set(agent_ids)
        for player in self.state.players:
            player.role = Role.MAFIA if player.agent_id in selected else next(remaining)

    def emit(self, kind, payload, visibility="public", audience=None):
        recipients = list(dict.fromkeys(audience or []))
        if kind in self._private_events and visibility != "private":
            raise ValueError(f"{kind} must be private")
        if kind in self._inspector_events and visibility != "inspector":
            raise ValueError(f"{kind} must be inspector-only")
        for agent_id in recipients:
            recipient = get_player(self.state, agent_id)
            if kind.startswith("MAFIA_") and recipient.role != Role.MAFIA:
                raise ValueError("Mafia events may only be addressed to Mafia")
            if kind == "DOCTOR_PROTECTED" and recipient.role != Role.DOCTOR:
                raise ValueError("Protection results may only be addressed to the Doctor")
            if kind == "INVESTIGATION_RESULT" and recipient.role != Role.DETECTIVE:
                raise ValueError("Investigation results may only be addressed to the Detective")
        event = GameEvent(event_id=len(self.events) + 1, game_id=self.state.game_id, type=kind,
                          round_number=self.state.round_number, phase=self.state.phase,
                          visibility=visibility, audience=recipients, payload=deepcopy(payload))
        self.events.append(event)
        return event.model_copy(deep=True)

    def claim_action(self, agent_id: str, pass_index: int = 0) -> None:
        """One accepted action per scheduled slot; validation must precede this call."""
        limit = ((12 if self.config.reactive_discussion else self.config.discussion_turns_per_player) if self.state.phase == Phase.DISCUSSION
                 else self.config.mafia_discussion_turns_per_player if self.state.phase == Phase.MAFIA_DISCUSSION
                 else 1)
        if not 0 <= pass_index < limit:
            raise ValueError("Invalid turn slot")
        slot = (self.state.round_number, self.state.phase, agent_id, pass_index)
        if slot in self._action_slots:
            raise ValueError("Duplicate action for this turn")
        self._action_slots.add(slot)

    def transition(self, phase: Phase) -> None:
        phase = Phase(phase)
        previous = self.state.phase
        if phase not in self._allowed_transitions[previous]:
            raise ValueError(f"Invalid phase transition: {previous.value} -> {phase.value}")
        if phase == Phase.ENDED and self.state.winner is None:
            raise ValueError("Cannot end the game before a winner is determined")
        if previous == Phase.RESOLUTION and phase != Phase.ENDED:
            self.state.round_number += 1
        self.state.phase = phase
        # Internal Mafia scheduling must not reveal how many Mafia are still alive.
        if phase != Phase.MAFIA_DISCUSSION:
            self.emit("PHASE_CHANGED", {"phase": phase.value})

    def eliminate(self, target: str, reason: str) -> None:
        expected = {"night": Phase.DAWN, "vote": Phase.RESOLUTION}
        if reason not in expected or self.state.phase != expected[reason] or self.state.winner:
            raise ValueError("Elimination reason must match its resolution phase")
        player = get_player(self.state, target)
        if not player.alive:
            raise ValueError("Player already eliminated")
        if any(e.type == "PLAYER_ELIMINATED" and e.round_number == self.state.round_number
               and e.phase == self.state.phase for e in self.events):
            raise ValueError("This phase already resolved an elimination")
        payload = {"agent_id": target, "reason": reason}
        if self.config.reveal_role_on_elimination:
            payload["role"] = player.role.value
        self.emit("PLAYER_ELIMINATED", payload)
        player.alive = False

    def check_winner(self):
        if self.state.phase == Phase.ENDED:
            return self.state.winner
        if self.state.phase not in {Phase.DAWN, Phase.RESOLUTION}:
            raise ValueError("Win conditions can only be checked after a resolution")
        self.state.winner = winner(self.state)
        if self.state.winner:
            self.transition(Phase.ENDED)
            self.emit("GAME_ENDED", {"winner": self.state.winner})
        return self.state.winner
