"""In-memory live spectator games. Only filtered events leave the server."""
import asyncio
from collections import OrderedDict
from dataclasses import dataclass, field
import logging
import os
import secrets
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from app.agents.agent_factory import create_agents
from app.agents.llm_client import LLMError, make_llm_client
from app.orchestration.communication import visible_events
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.schemas.game import GameConfig, Role

router = APIRouter(prefix='/api/games')


class CreateGame(BaseModel):
    model_config = ConfigDict(extra='forbid')
    players: Literal[5, 8] = 8
    seed: int = Field(default=7, ge=0, le=2**31 - 1)
    mafia_persona_ids: list[str] | None = Field(default=None, min_length=2, max_length=2)


@dataclass
class Replay:
    token: str
    orchestrator: Orchestrator
    cast: list
    members: list
    mode: str = 'procedural'
    status: str = 'running'
    task: asyncio.Task | None = None
    audio: dict = field(default_factory=dict)
    audio_locks: dict = field(default_factory=dict)

    def public(self):
        e = self.orchestrator.engine
        return {'rules_version': 'doctor-police-v1', 'game_id': e.state.game_id, 'seed': e.config.seed, 'cast': self.cast,
                'mode': self.mode, 'status': self.status,
                'model_fallbacks': sum(getattr(getattr(a, 'engine', None), 'stats', None).fallbacks
                                       for a in self.orchestrator.agents.values()
                                       if getattr(getattr(a, 'engine', None), 'stats', None) is not None),
                'discussion_deadline': self.orchestrator.discussion_deadline,
                'events': [x.model_dump(mode='json') for x in visible_events(e.events)]}

    def private(self):
        return {'members': self.members, 'events': [e.model_dump(mode='json')
                for e in self.orchestrator.engine.events
                if e.type in {'MAFIA_SPEECH', 'MAFIA_TARGET_RESOLVED', 'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT', 'VOTE_REASON'}]}


replays: OrderedDict[str, Replay] = OrderedDict()


async def play(replay):
    try:
        await replay.orchestrator.run()
        replay.status = 'completed'
    except asyncio.CancelledError:
        replay.status = 'cancelled'
        raise
    except Exception:
        logging.getLogger(__name__).exception('Game failed')
        replay.status = 'failed'


async def shutdown_games():
    tasks = [r.task for r in replays.values() if r.task and not r.task.done()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    replays.clear()


@router.post('')
async def create_game(body: CreateGame, response: Response):
    if len(replays) >= 20:
        finished = next((gid for gid, r in replays.items() if r.status != 'running'), None)
        if finished is None:
            raise HTTPException(429, 'Too many active games. Finish or cancel a game first.')
        del replays[finished]
    game_id = uuid4().hex
    engine = GameEngine(game_id, GameConfig.for_players(body.players, seed=body.seed, reactive_discussion=True,
                                                        reveal_role_on_elimination=True))
    provider = os.getenv('MODEL_PROVIDER', '').strip().lower() or 'mock'
    try:
        llm = make_llm_client(provider)
    except (LLMError, ValueError) as exc:
        raise HTTPException(503, f'Configured model provider is unavailable: {exc}') from exc
    agents = create_agents([p.agent_id for p in engine.state.players], llm=llm, seed=body.seed)
    if body.mafia_persona_ids is not None:
        if body.players != 8 or len(set(body.mafia_persona_ids)) != 2:
            raise HTTPException(422, 'Choose two different Mafia characters for an eight-player game.')
        selected = [aid for aid, agent in agents.items() if agent.personality.persona_id in body.mafia_persona_ids]
        if len(selected) != 2:
            raise HTTPException(422, 'Both Mafia choices must be in the current cast.')
        engine.assign_mafia(selected)
    for agent in agents.values():
        # Mock remains the default offline mode. Configured providers verbalize
        # each strategy decision through their model adapter.
        agent.engine.procedural_dialogue = provider == 'mock'
    cast = [{'agent_id': aid, 'name': a.display_name} for aid, a in agents.items()]
    mafia = [{'agent_id': p.agent_id, 'name': agents[p.agent_id].display_name, 'label': f'Mafia {i + 1}'}
             for i, p in enumerate(p for p in engine.state.players if p.role == Role.MAFIA)]
    replay = Replay(secrets.token_urlsafe(32), Orchestrator(engine, agents), cast, mafia,
                    mode='model' if provider != 'mock' else 'procedural')
    replays[game_id] = replay
    replay.task = asyncio.create_task(play(replay))
    response.headers['Cache-Control'] = 'no-store'
    return {**replay.public(), 'spectator_token': replay.token}


def authorized(game_id, authorization, response):
    replay = replays.get(game_id)
    token = authorization.removeprefix('Bearer ') if authorization and authorization.startswith('Bearer ') else ''
    if replay is None or not secrets.compare_digest(token, replay.token):
        raise HTTPException(403, 'Spectator access is missing or expired. Start a new game.')
    response.headers['Cache-Control'] = 'no-store'
    return replay


@router.get('/{game_id}')
async def game_progress(game_id: str, response: Response, authorization: str | None = Header(default=None)):
    return authorized(game_id, authorization, response).public()


@router.get('/{game_id}/spectator')
async def spectator_progress(game_id: str, response: Response, authorization: str | None = Header(default=None)):
    # One atomic snapshot for the owner's integrated transcript. Public feeds stay public.
    replay = authorized(game_id, authorization, response)
    return {**replay.public(), 'mafia': replay.private()}


@router.get('/{game_id}/mafia')
async def mafia_script(game_id: str, response: Response, authorization: str | None = Header(default=None)):
    return authorized(game_id, authorization, response).private()


@router.post('/{game_id}/audio/{event_id}')
async def speech_audio(game_id: str, event_id: int, response: Response, authorization: str | None = Header(default=None)):
    from app.services.voice import event_audio, synthesize
    replay = authorized(game_id, authorization, response)
    event = next((e for e in replay.orchestrator.engine.events if e.event_id == event_id), None)
    allowed_private = {'MAFIA_SPEECH', 'MAFIA_TARGET_RESOLVED', 'DOCTOR_PROTECTED', 'INVESTIGATION_RESULT'}
    if event is None or not (event.visibility == 'public' or event.type in allowed_private and event.visibility == 'private'):
        raise HTTPException(404, 'Audio event not found.')
    voice, text = event_audio(event, replay.cast)
    if not text:
        raise HTTPException(404, 'This event has no spoken audio.')
    lock = replay.audio_locks.setdefault(event_id, asyncio.Lock())
    async with lock:
        if event_id not in replay.audio:
            try:
                replay.audio[event_id] = await synthesize(voice, text)
            except (ValueError, RuntimeError) as exc:
                raise HTTPException(503, str(exc)) from exc
    return Response(replay.audio[event_id], media_type='audio/mpeg', headers={'Cache-Control': 'no-store'})


@router.delete('/{game_id}')
async def cancel_game(game_id: str, response: Response, authorization: str | None = Header(default=None)):
    replay = authorized(game_id, authorization, response)
    if replay.task and not replay.task.done():
        replay.task.cancel()
        await asyncio.gather(replay.task, return_exceptions=True)
    return {'status': replay.status}
