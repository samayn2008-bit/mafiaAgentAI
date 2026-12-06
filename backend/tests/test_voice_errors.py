import asyncio
import pytest
from elevenlabs.core.api_error import ApiError
from app.services import voice


def test_voice_error_names_speaker_without_exposing_provider_details(monkeypatch):
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'test-only-key')
    class FakeClient:
        def __init__(self, **kwargs):
            self.text_to_speech = self
        def convert(self, **kwargs):
            raise ApiError(status_code=404, body={'detail': 'provider detail'})
    monkeypatch.setattr(voice, 'ElevenLabs', FakeClient)
    with pytest.raises(RuntimeError, match='Kevin Hart.*HTTP 404') as exc:
        asyncio.run(voice.synthesize(voice.VOICES['Kevin Hart'], 'Hello'))
    assert 'test-only-key' not in str(exc.value)


def test_opening_narration_uses_selected_voice():
    from app.schemas.events import GameEvent
    from app.schemas.game import Phase
    event = GameEvent(event_id=1, game_id='test', type='GAME_STARTED', round_number=1,
                      phase=Phase.SETUP, payload={'player_ids': []})
    assert voice.event_audio(event, []) == (voice.NARRATOR, 'Shhh... everyone is sleeping.')
