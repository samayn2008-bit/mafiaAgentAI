from app.agents.agent_factory import create_agents
from app.agents.llm_client import MockLLMClient
from app.orchestration.game_engine import GameEngine
from app.orchestration.observation_builder import build_observation
from app.schemas.game import GameConfig, Phase, Role
from app.services.voice import event_audio, NARRATOR


def test_elimination_reveal_reaches_agents_and_narrator():
    engine = GameEngine('reveals', GameConfig.for_players(8, reveal_role_on_elimination=True))
    ids = [p.agent_id for p in engine.state.players]
    agents = create_agents(ids, llm=MockLLMClient())
    victim = next(p for p in engine.state.players if p.role == Role.DOCTOR)
    observer = next(p for p in engine.state.players if p.role == Role.CITIZEN)
    engine.transition(Phase.NIGHT)
    engine.transition(Phase.DAWN)
    engine.eliminate(victim.agent_id, 'night')
    event = engine.events[-1]
    assert event.payload['role'] == 'doctor'
    assert event_audio(event, [{'agent_id': victim.agent_id, 'name': 'Alex'}]) == (NARRATOR, 'Alex has been eliminated. They were the Doctor.')
    obs = build_observation(engine.state, engine.events, observer.agent_id)
    agents[observer.agent_id].perceiver.observe(obs)
    assert agents[observer.agent_id].memory.eliminated[victim.agent_id] == 'doctor'
    assert all('role' not in event.payload for event in engine.events if event.type != 'PLAYER_ELIMINATED')


def test_hidden_role_games_preserve_hidden_narration():
    engine = GameEngine('hidden', GameConfig.for_players(8))
    victim = engine.state.players[0]
    engine.transition(Phase.NIGHT)
    engine.transition(Phase.DAWN)
    engine.eliminate(victim.agent_id, 'night')
    assert 'role' not in engine.events[-1].payload
    assert event_audio(engine.events[-1], [{'agent_id': victim.agent_id, 'name': 'Alex'}])[1] == 'Alex has been eliminated.'


def test_revealed_mafia_vote_changes_observer_belief():
    engine = GameEngine('belief-reveal', GameConfig.for_players(8, reveal_role_on_elimination=True))
    ids = [p.agent_id for p in engine.state.players]
    agents = create_agents(ids, llm=MockLLMClient())
    victim = next(p for p in engine.state.players if p.role == Role.MAFIA)
    observer, voter = [p for p in engine.state.players if p.role == Role.CITIZEN][:2]
    agent = agents[observer.agent_id]
    engine.state.phase = Phase.VOTING
    engine.emit('VOTE_CAST', {'agent_id': voter.agent_id, 'target_agent_id': victim.agent_id})
    agent.perceiver.observe(build_observation(engine.state, engine.events, observer.agent_id))
    before = agent.beliefs.get(voter.agent_id)
    engine.state.phase = Phase.RESOLUTION
    engine.eliminate(victim.agent_id, 'vote')
    agent.perceiver.observe(build_observation(engine.state, engine.events, observer.agent_id))
    assert agent.beliefs.get(voter.agent_id) < before
    assert agent.memory.eliminated[victim.agent_id] == 'mafia'
