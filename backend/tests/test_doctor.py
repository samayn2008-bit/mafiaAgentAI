from app.schemas.game import GameConfig, Phase, Role
from app.schemas.agent import ProtectAction, NightAction
from app.orchestration.game_engine import GameEngine
from app.orchestration.tools import protect, role_action
from app.orchestration.communication import visible_events
import pytest


@pytest.mark.parametrize('saved', [True, False])
def test_doctor_protection_and_privacy(saved):
    e = GameEngine('doctor', GameConfig.for_players(8))
    doctor = next(p.agent_id for p in e.state.players if p.role == Role.DOCTOR)
    citizens = [p.agent_id for p in e.state.players if p.role == Role.CITIZEN]
    e.transition(Phase.NIGHT)
    protect.apply(e, doctor, ProtectAction(agent_id=doctor, target_agent_id=citizens[0]))
    with pytest.raises(ValueError):
        protect.apply(e, doctor, ProtectAction(agent_id=doctor, target_agent_id=citizens[1]))
    target = citizens[0 if saved else 1]
    for p in e.state.players:
        if p.role == Role.MAFIA:
            role_action.apply(e, p.agent_id, NightAction(agent_id=p.agent_id, target_agent_id=target))
    role_action.resolve(e)
    e.transition(Phase.DAWN)
    role_action.resolve_dawn(e)
    assert next(p for p in e.state.players if p.agent_id == target).alive == saved
    assert all(x.type != 'DOCTOR_PROTECTED' for x in visible_events(e.events))
    assert all(x.type != 'DOCTOR_PROTECTED' for x in visible_events(e.events, citizens[0]))
    assert any(x.type == 'DOCTOR_PROTECTED' for x in visible_events(e.events, doctor))
