"""Role/phase permissions and recipient privacy, including nested mutation isolation."""
import pytest
from app.orchestration.game_engine import GameEngine
from app.orchestration.observation_builder import build_observation
from app.orchestration.communication import visible_events
from app.orchestration.tool_registry import allowed_actions, targets, validate_action
from app.orchestration.tools import speak
from app.schemas.agent import InvestigateAction, NightAction, SpeakAction, VoteAction
from app.schemas.game import GameConfig, Phase, Role


@pytest.mark.parametrize("phase", list(Phase))
@pytest.mark.parametrize("role", list(Role))
def test_role_phase_matrix(phase, role):
    e = GameEngine("matrix", GameConfig.for_players(8))
    state = e.state.model_copy(deep=True)
    state.phase = phase
    actor = next(p for p in state.players if p.role == role)
    expected = {Phase.DISCUSSION: ["speak"], Phase.VOTING: ["vote"]}.get(phase, [])
    if phase == Phase.NIGHT:
        expected = {Role.MAFIA: ["night_action"], Role.DETECTIVE: ["investigate"], Role.DOCTOR: ["protect"]}.get(role, [])
    if phase == Phase.MAFIA_DISCUSSION:
        expected = ["speak"] if role == Role.MAFIA else []
    assert allowed_actions(state, actor.agent_id) == expected
    assert actor.agent_id not in targets(state, actor.agent_id)
    actor.alive = False
    assert allowed_actions(state, actor.agent_id) == []
    assert targets(state, actor.agent_id) == []


def test_identity_targets_and_unknown_players():
    e = GameEngine("targets", GameConfig.for_players(8))
    e.transition(Phase.NIGHT)
    mafia = [p.agent_id for p in e.state.players if p.role == Role.MAFIA]
    actor = mafia[0]
    for target in (*mafia, "ghost"):
        with pytest.raises(ValueError):
            validate_action(e.state, actor, NightAction(agent_id=actor, target_agent_id=target))
    with pytest.raises(ValueError):
        validate_action(e.state, actor, NightAction(agent_id=mafia[1], target_agent_id=targets(e.state, actor)[0]))
    for fn in (allowed_actions, targets):
        with pytest.raises(ValueError, match="Unknown player"):
            fn(e.state, "ghost")


def test_private_event_audiences_and_payload_isolation():
    e = GameEngine("privacy", GameConfig.for_players(8))
    detective = next(p.agent_id for p in e.state.players if p.role == Role.DETECTIVE)
    mafia = [p.agent_id for p in e.state.players if p.role == Role.MAFIA]
    e.emit("INVESTIGATION_RESULT", {"target_agent_id": mafia[0], "is_mafia": True}, "private", [detective])
    e.emit("ACTION_FAILED", {"internal": "secret"}, "inspector")
    e.transition(Phase.MAFIA_DISCUSSION)
    target = targets(e.state, mafia[0])[0]
    speak.apply(e, mafia[0], SpeakAction(agent_id=mafia[0], target_agent_id=target, message="Private plan"))
    for p in e.state.players:
        obs = build_observation(e.state, e.events, p.agent_id)
        kinds = [m["type"] for m in obs.private_messages]
        assert ("INVESTIGATION_RESULT" in kinds) == (p.agent_id == detective)
        assert ("MAFIA_SPEECH" in kinds) == (p.role == Role.MAFIA)
        assert all(x["visibility"] == "public" for x in obs.public_events)
        assert "ACTION_FAILED" not in kinds
    assert [ev.type for ev in visible_events(e.events)] == ["GAME_STARTED"]
    obs = build_observation(e.state, e.events, detective)
    obs.private_messages[0]["is_mafia"] = False
    obs.public_events[0]["payload"]["player_ids"].clear()
    assert e.events[1].payload["is_mafia"] is True
    assert len(e.events[0].payload["player_ids"]) == 8
    exported = visible_events(e.events)
    exported[0].payload.clear()
    assert e.events[0].payload


def test_sensitive_events_cannot_be_misclassified():
    e = GameEngine("classification")
    citizen = next(p.agent_id for p in e.state.players if p.role == Role.CITIZEN)
    for kind in ("INVESTIGATION_RESULT", "MAFIA_SPEECH", "MAFIA_TARGET_CHOSEN", "MAFIA_TARGET_RESOLVED", "ACTION_FAILED"):
        with pytest.raises(ValueError):
            e.emit(kind, {})
    for kind in ("MAFIA_SPEECH", "INVESTIGATION_RESULT"):
        with pytest.raises(ValueError):
            e.emit(kind, {}, "private", [citizen])
