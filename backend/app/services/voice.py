"""ElevenLabs narration from authorized game events. No requests occur on import."""
import asyncio
import os
from elevenlabs import ElevenLabs
from elevenlabs.core.api_error import ApiError

VOICES = {
    'Kevin Hart': 'fBD19tfE58bkETeiwUoC', 'Jack Sparrow': 'PPzYpIqttlTYA83688JI',
    'Jesse Pinkman': 'pZAOODRR3C2t0ITvMXg4', 'Dwayne Johnson': '507tTFX0IPtqFzGd1CAL',
    'Katniss Everdeen': 'sssn4wp3AspuK2kvy3Ym', 'Tony Stark': 'UL7YtIO1odGIVqCrjI0U',
    'Gordon Ramsay': 'xYo5z1CSHgIA8XSPGcsR', 'Sofia Vergara': 'DFsSziEcElk6CchtHxRP',
}
NARRATOR = 'fjnwTZkKtQOJaYzGLa6n'
_generation_limit = asyncio.Semaphore(1)


def event_audio(event, cast):
    p = event.payload
    name = lambda aid: next((c['name'] for c in cast if c['agent_id'] == aid), 'a player')
    kind = event.type
    if kind in {'AGENT_SPEECH', 'MAFIA_SPEECH'}:
        return VOICES.get(name(p.get('agent_id')), NARRATOR), p.get('text', '')
    if kind in {'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT'}:
        return VOICES.get(name(p.get('agent_id')), NARRATOR), p.get('reason', '')
    cues = {'GAME_STARTED': 'Shhh... everyone is sleeping.',
            'DISCUSSION_STARTED': f"Talk it out. You have {p.get('duration_seconds', 40):g} seconds, then everyone votes.",
            'DISCUSSION_ENDED': 'Time is up. Everyone, vote.',
            'NIGHT_SURVIVED': 'Morning is here. Nobody was lost during the night.'}
    if kind == 'PHASE_CHANGED':
        cues[kind] = {'night': 'The town stays asleep. Night actions are underway.', 'dawn_announcement': 'Everyone, open your eyes. Morning is here.', 'voting': 'Everyone, cast your vote.', 'vote_resolution': 'The votes are in.', 'day_discussion': 'Everyone can speak now.'}.get(p.get('phase'), 'The game continues.')
    elif kind == 'PLAYER_ELIMINATED':
        role = {'mafia': 'Mafia', 'citizen': 'a Citizen', 'detective': 'the Police Officer', 'doctor': 'the Doctor'}.get(p.get('role'))
        cues[kind] = f"{name(p.get('agent_id'))} has been eliminated." + (f" They were {role}." if role else '')
    elif kind == 'MAFIA_TARGET_RESOLVED': cues[kind] = f"The Mafia chose {name(p.get('target_agent_id'))}. Mafia, close your eyes."
    elif kind == 'VOTE_CAST': cues[kind] = f"{name(p.get('agent_id'))} votes for {name(p.get('target_agent_id'))}."
    elif kind == 'GAME_ENDED': cues[kind] = 'The town survives.' if p.get('winner') == 'town' else 'The Mafia takes control.'
    return NARRATOR, cues.get(kind, '')


async def synthesize(voice, text):
    key = os.getenv('ELEVENLABS_API_KEY', '').strip()
    if not key:
        raise ValueError('ELEVENLABS_API_KEY is not configured in the backend environment.')
    def request():
        try:
            client = ElevenLabs(api_key=key, timeout=30)
            return b''.join(client.text_to_speech.convert(
                voice_id=voice, text=text, model_id='eleven_flash_v2_5'))
        except ApiError as exc:
            speaker = next((name for name, voice_id in VOICES.items() if voice_id == voice), 'Narrator')
            detail_body = exc.body.get('detail', {}) if isinstance(exc.body, dict) else {}
            status = (detail_body.get('status') or detail_body.get('code') or '') if isinstance(detail_body, dict) else ''
            messages = {
                401: 'The ElevenLabs key is invalid or missing permissions.',
                402: 'Check your ElevenLabs plan and available credits.',
                403: 'The key does not have permission to use this voice.',
                404: 'Add the selected voice to your ElevenLabs account, then try again.',
                429: 'ElevenLabs is temporarily rate-limiting requests. Please try again shortly.',
            }
            detail = messages.get(exc.status_code, 'Check voice access and available credits, then try again.')
            if status == 'voice_not_found':
                detail = 'The voice was not found. Add it to your ElevenLabs account and try again.'
            elif status == 'only_for_creator':
                detail = 'ElevenLabs reports this voice is restricted to its creator.'
            elif status == 'voice_requires_verification':
                detail = 'ElevenLabs requires verification before this voice can be used.'
            elif status == 'quota_exceeded':
                detail = 'Your ElevenLabs character quota has been exhausted.'
            elif status in {'too_many_concurrent_requests', 'concurrent_limit_exceeded'}:
                detail = 'ElevenLabs reached the account’s concurrent request limit. Try again shortly.'
            elif status:
                # Provider status codes are identifiers, not arbitrary response text.
                safe_status = ''.join(c for c in str(status) if c.isascii() and (c.isalnum() or c == '_'))[:80]
                if safe_status:
                    detail += f' ElevenLabs status: {safe_status}.'
            raise RuntimeError(f'ElevenLabs could not generate {speaker} audio (HTTP {exc.status_code}). {detail}') from exc
        except Exception as exc:
            raise RuntimeError('Could not reach ElevenLabs. Check your connection and try again.') from exc
    # Prefetching several lines at once can exceed an account's concurrent
    # generation limit. Queue requests while preserving the playback cache.
    async with _generation_limit:
        return await asyncio.to_thread(request)
