"""Authoritative rules: transitions, one-time resolutions and repeatable role assignment."""
import pytest
from app.orchestration.game_engine import GameEngine
from app.orchestration.win_conditions import winner
from app.orchestration.tools import investigate, role_action, speak, vote
from app.orchestration.tool_registry import targets
from app.schemas.agent import InvestigateAction, NightAction, SpeakAction, VoteAction
from app.schemas.game import GameConfig, Phase, Role


def ids(engine, role):
    return [p.agent_id for p in engine.state.players if p.role == role and p.alive]


def test_supported_rosters_and_configuration_are_detached():
    for count in (5, 8):
        config = GameConfig.for_players(count, seed=42)
        a, b = GameEngine("a", config), GameEngine("b", config)
        assert len(a.state.players) == count
        assert a.state.players == b.state.players
        config.roles.clear()
        assert len(a.config.roles) == count
    with pytest.raises(ValueError):
        GameEngine("bad", GameConfig(roles=[Role.MAFIA] * 5))
    with pytest.raises(ValueError):
        GameEngine("bad", GameConfig(first_phase="day"))


def test_invalid_transitions_do_not_mutate_state():
    e = GameEngine("phases")
    before = e.state.model_copy(deep=True), list(e.events)
    for phase in (Phase.DISCUSSION, Phase.VOTING, Phase.ENDED):
        with pytest.raises(ValueError):
            e.transition(phase)
        assert (e.state, e.events) == before
    e.transition(Phase.NIGHT)
    e.transition(Phase.DAWN)
    with pytest.raises(ValueError):
        e.transition(Phase.ENDED)


def test_elimination_checks_reason_identity_and_duplicate_resolution():
    e = GameEngine("eliminate")
    target = ids(e, Role.CITIZEN)[0]
    with pytest.raises(ValueError):
        e.eliminate(target, "night")
    e.transition(Phase.NIGHT)
    e.transition(Phase.DAWN)
    for victim, reason in (("ghost", "night"), (target, "vote"), (target, "other")):
        with pytest.raises(ValueError):
            e.eliminate(victim, reason)
    e.eliminate(target, "night")
    for victim in ids(e, Role.CITIZEN) + [target]:
        with pytest.raises(ValueError):
            e.eliminate(victim, "night")


def test_winner_boundaries_and_end_event_once():
    e = GameEngine("town")
    e.transition(Phase.NIGHT)
    e.transition(Phase.DAWN)
    e.eliminate(ids(e, Role.MAFIA)[0], "night")
    assert e.check_winner() == "town"
    assert e.check_winner() == "town"
    assert len([x for x in e.events if x.type == "GAME_ENDED"]) == 1
    state = GameEngine("parity").state.model_copy(deep=True)
    town = [p for p in state.players if p.role != Role.MAFIA]
    for p in town[1:]:
        p.alive = False
    assert winner(state) == "mafia"
    for p in state.players:
        p.alive = False
    with pytest.raises(ValueError):
        winner(state)


def test_duplicate_investigation_and_mafia_actions_are_rejected():
    e = GameEngine("duplicates")
    e.transition(Phase.NIGHT)
    detective, mafia = ids(e, Role.DETECTIVE)[0], ids(e, Role.MAFIA)[0]
    for actor, cls, handler in ((detective, InvestigateAction, investigate), (mafia, NightAction, role_action)):
        action = cls(agent_id=actor, target_agent_id=targets(e.state, actor)[0])
        handler.apply(e, actor, action)
        before = len(e.events)
        with pytest.raises(ValueError):
            handler.apply(e, actor, action)
        assert len(e.events) == before


def test_mafia_tie_uses_both_choices_and_is_reproducible():
    choices = []
    for _ in range(2):
        e = GameEngine("tie", GameConfig.for_players(8, seed=12))
        e.transition(Phase.NIGHT)
        mafia = ids(e, Role.MAFIA)
        candidates = ids(e, Role.CITIZEN)[:2]
        for actor, target in zip(mafia, candidates):
            role_action.apply(e, actor, NightAction(agent_id=actor, target_agent_id=target))
        chosen = role_action.resolve(e)
        choices.append(chosen)
        assert chosen in candidates
        assert e.events[-1].payload["tally"] == dict.fromkeys(candidates, 1)
        with pytest.raises(ValueError):
            role_action.resolve(e)
        e.transition(Phase.DAWN)
        assert role_action.resolve_dawn(e) == chosen
        with pytest.raises(ValueError):
            role_action.resolve_dawn(e)
    assert choices[0] == choices[1]


def test_vote_tie_and_round_advance():
    e = GameEngine("vote")
    for phase in (Phase.NIGHT, Phase.DAWN, Phase.DISCUSSION, Phase.VOTING):
        e.transition(phase)
    # Five voters: 2 votes each for 1 and 2, one for 3. No self-targets.
    for actor, target in zip(range(1, 6), (2, 1, 2, 1, 3)):
        action = VoteAction(agent_id=f"player_{actor}", target_agent_id=f"player_{target}")
        vote.apply(e, action.agent_id, action)
        with pytest.raises(ValueError):
            vote.apply(e, action.agent_id, action)
    e.transition(Phase.RESOLUTION)
    assert vote.resolve(e) == "player_1"
    with pytest.raises(ValueError):
        vote.resolve(e)
    e.transition(Phase.NIGHT)
    assert e.state.round_number == 2


def test_bounded_speech_slots():
    e = GameEngine("speech", GameConfig(discussion_turns_per_player=2))
    for phase in (Phase.NIGHT, Phase.DAWN, Phase.DISCUSSION):
        e.transition(phase)
    action = SpeakAction(agent_id="player_1", message="Hello")
    speak.apply(e, "player_1", action, 0)
    speak.apply(e, "player_1", action, 1)
    for slot in (0, 1, 2, -1):
        with pytest.raises(ValueError):
            speak.apply(e, "player_1", action, slot)
