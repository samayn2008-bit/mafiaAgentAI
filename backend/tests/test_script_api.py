from fastapi.testclient import TestClient
from app.main import app
from app.api.routes import replays

client = TestClient(app)


def test_public_script_and_private_capability():
    response = client.post('/api/games', json={'players': 8, 'seed': 7})
    assert response.status_code == 200
    data = response.json()
    assert len(data['cast']) == 8
    assert all(set(p) == {'agent_id', 'name'} for p in data['cast'])
    assert all(e['visibility'] == 'public' for e in data['events'])
    assert all(not e['type'].startswith('MAFIA_') for e in data['events'])
    url = f"/api/games/{data['game_id']}/mafia"
    assert client.get(url).status_code == 403
    assert client.get(url, headers={'Authorization': 'Bearer invalid'}).status_code == 403
    private = client.get(url, headers={'Authorization': f"Bearer {data['spectator_token']}"})
    assert private.status_code == 200
    assert private.headers['cache-control'] == 'no-store'
    assert len(private.json()['members']) == 2
    assert any(e['type'] == 'MAFIA_SPEECH' for e in private.json()['events'])
    assert all(e['type'] in {'MAFIA_SPEECH', 'MAFIA_TARGET_RESOLVED', 'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT', 'VOTE_REASON'} for e in private.json()['events'])
    second = client.post('/api/games', json={'seed': 8}).json()
    assert client.get(url, headers={'Authorization': f"Bearer {second['spectator_token']}"}).status_code == 403
    replays.pop(data['game_id'])
    assert client.get(url, headers={'Authorization': f"Bearer {data['spectator_token']}"}).status_code == 403


def test_rejects_invalid_game_configuration():
    assert client.post('/api/games', json={'players': 9}).status_code == 422
    assert client.post('/api/games', json={'seed': -1}).status_code == 422


def test_live_progress_and_cancel_are_capability_protected():
    with TestClient(app) as live:
        data = live.post('/api/games', json={'seed': 7}).json()
        url = f"/api/games/{data['game_id']}"
        headers = {'Authorization': f"Bearer {data['spectator_token']}"}
        assert live.get(url).status_code == 403
        progress = live.get(url, headers=headers).json()
        assert progress['status'] == 'running'
        assert progress['mode'] == 'procedural'
        assert progress['discussion_deadline'] is None or isinstance(progress['discussion_deadline'], (int, float))
        assert all(e['visibility'] == 'public' for e in progress['events'])
        assert not any(k in progress for k in ('players', 'members', 'state'))
        assert live.delete(url).status_code == 403
        assert live.delete(url, headers=headers).json()['status'] == 'cancelled'
        assert live.get(url, headers=headers).json()['status'] == 'cancelled'


def test_integrated_spectator_snapshot_is_restricted_and_public_feed_stays_clean():
    with TestClient(app) as live:
        data = live.post('/api/games', json={'seed': 7}).json()
        url = f"/api/games/{data['game_id']}"
        headers = {'Authorization': f"Bearer {data['spectator_token']}"}
        assert live.get(url + '/spectator').status_code == 403
        response = live.get(url + '/spectator', headers=headers)
        assert response.headers['cache-control'] == 'no-store'
        snapshot = response.json()
        assert any(e['type'] == 'MAFIA_SPEECH' for e in snapshot['mafia']['events'])
        assert all(e['type'] in {'MAFIA_SPEECH', 'MAFIA_TARGET_RESOLVED', 'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT', 'VOTE_REASON'} for e in snapshot['mafia']['events'])
        assert all(e['visibility'] == 'public' for e in snapshot['events'])
        public = live.get(url, headers=headers).json()
        assert 'mafia' not in public and 'members' not in public
        assert not any(e['type'].startswith('MAFIA_') for e in public['events'])
        live.delete(url, headers=headers)
