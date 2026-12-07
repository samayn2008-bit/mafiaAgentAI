from fastapi.testclient import TestClient
from app.main import app
from app.agents.personality import load_personalities
from app.orchestration.game_engine import GameEngine
from app.schemas.game import GameConfig, Phase, Role
import pytest


def test_selected_roles_are_assigned_by_engine_before_start():
    e = GameEngine('chosen', GameConfig.for_players(8, seed=9))
    choices = ['player_1', 'player_4']
    e.assign_mafia(choices)
    assert {p.agent_id for p in e.state.players if p.role == Role.MAFIA} == set(choices)
    assert sorted(p.role for p in e.state.players) == sorted(e.config.roles)
    for bad in (['player_1', 'player_1'], ['player_1', 'unknown'], ['player_1']):
        with pytest.raises(ValueError):
            e.assign_mafia(bad)
    e.transition(Phase.NIGHT)
    with pytest.raises(ValueError):
        e.assign_mafia(choices)


def test_game_api_selects_personas_and_hides_roles():
    personas = load_personalities()
    selected = personas[:2]
    with TestClient(app) as client:
        response = client.post('/api/games', json={'players': 8, 'seed': 7,
            'mafia_persona_ids': [p.persona_id for p in selected]})
        assert response.status_code == 200
        game = response.json()
        assert all('role' not in player for player in game['cast'])
        headers = {'Authorization': 'Bearer ' + game['spectator_token']}
        private = client.get(f"/api/games/{game['game_id']}/mafia", headers=headers).json()
        assert {p['name'] for p in private['members']} == {p.display_name for p in selected}
        assert client.get(f"/api/games/{game['game_id']}/mafia").status_code == 403
        assert client.post('/api/games', json={'players': 8, 'mafia_persona_ids': ['fake', 'other']}).status_code == 422
        assert client.post('/api/games', json={'players': 8, 'mafia_persona_ids': [selected[0].persona_id]*2}).status_code == 422
        assert client.post('/api/games', json={'players': 8, 'mafia_persona_ids': [selected[0].persona_id]}).status_code == 422
        client.delete(f"/api/games/{game['game_id']}", headers=headers)
