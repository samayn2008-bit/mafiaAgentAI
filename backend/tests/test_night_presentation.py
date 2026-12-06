import asyncio
from collections import defaultdict
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.api.routes import Replay, replays
from app.agents.agent_factory import create_agents
from app.agents.llm_client import MockLLMClient
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.schemas.game import GameConfig, Role


@pytest.mark.parametrize('procedural', [True, False])
def test_night_dialogue_and_role_feed(procedural):
    e = GameEngine('night-feed', GameConfig.for_players(8))
    agents = create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient(fail_every=1))
    for a in agents.values():
        a.engine.procedural_dialogue = procedural
    runner = Orchestrator(e, agents)
    asyncio.run(runner.run())
    lines = defaultdict(list)
    for event in e.events:
        if event.type == 'MAFIA_SPEECH':
            lines[event.round_number, event.payload['agent_id']].append(event.payload['text'])
    assert lines and all(len(set(group)) == len(group) for group in lines.values())
    for round_number in {key[0] for key in lines}:
        assert sorted(len(group) for (rnd, _), group in lines.items() if rnd == round_number) == [1, 2]
    for role, kind in [(Role.DOCTOR, 'DOCTOR_PROTECTED'), (Role.DETECTIVE, 'INVESTIGATION_RESULT')]:
        actor = next(p.agent_id for p in e.state.players if p.role == role)
        death = next((x.round_number for x in e.events if x.type == 'PLAYER_ELIMINATED' and x.payload['agent_id'] == actor), e.state.round_number)
        assert [x.round_number for x in e.events if x.type == kind] == list(range(1, death + 1))
    replays[e.state.game_id] = Replay('secret', runner, [], [], status='completed')
    try:
        client = TestClient(app)
        url = '/api/games/night-feed'
        assert client.get(url + '/spectator').status_code == 403
        headers = {'Authorization': 'Bearer secret'}
        data = client.get(url + '/spectator', headers=headers).json()
        kinds = {x['type'] for x in data['mafia']['events']}
        assert {'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT'} <= kinds
        assert not any(x['type'] in kinds for x in data['events'])
        assert data['rules_version'] == 'doctor-police-v1'
    finally:
        replays.pop(e.state.game_id)


def test_vote_reason_is_private_to_actor_and_available_to_spectator():
    from app.orchestration.tools import vote
    from app.orchestration.communication import visible_events
    from app.schemas.agent import VoteAction
    from app.schemas.game import Phase
    e = GameEngine('vote-explanation', GameConfig.for_players(8))
    e.state.phase = Phase.VOTING
    actor, target, other = [p.agent_id for p in e.state.players[:3]]
    vote.apply(e, actor, VoteAction(agent_id=actor, target_agent_id=target, reason='My suspicion is higher.'))
    assert not any(x.type == 'VOTE_REASON' for x in visible_events(e.events))
    assert not any(x.type == 'VOTE_REASON' for x in visible_events(e.events, other))
    assert any(x.type == 'VOTE_REASON' for x in visible_events(e.events, actor))
    runner = Orchestrator(e, create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient()))
    replay = Replay('secret', runner, [], [])
    assert any(x['type'] == 'VOTE_REASON' for x in replay.private()['events'])
    assert all(x['type'] != 'VOTE_REASON' for x in replay.public()['events'])
