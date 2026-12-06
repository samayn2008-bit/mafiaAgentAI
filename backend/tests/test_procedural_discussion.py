import asyncio
from pathlib import Path
from app.agents.agent_factory import create_agents
from app.agents.dialogue import VOICES, compose
from app.agents.llm_client import MockLLMClient
from app.agents.personality import load_personalities
from app.agents.policy import Directive
from app.orchestration.game_engine import GameEngine
from app.orchestration.observation_builder import build_observation
from app.orchestration.orchestrator import Orchestrator
from app.schemas.game import GameConfig, Phase

PERSONAS = load_personalities(Path(__file__).resolve().parents[1] / 'data/personalities.json')


def setup(seconds=.02):
    e = GameEngine('procedural', GameConfig.for_players(8, reactive_discussion=True, discussion_seconds=seconds))
    llm = MockLLMClient()
    agents = create_agents([p.agent_id for p in e.state.players], personas=PERSONAS, llm=llm)
    for a in agents.values():
        a.engine.procedural_dialogue = True
    return e, agents, llm


def test_complete_game_no_model_calls_and_deadline_events():
    async def check():
        e, agents, llm = setup()
        await Orchestrator(e, agents).run()
        assert e.state.winner and llm.usage.calls == 0
        starts = [x for x in e.events if x.type == 'DISCUSSION_STARTED']
        assert starts
        for start in starts:
            events = [x for x in e.events if x.round_number == start.round_number]
            stop = next(x for x in events if x.type == 'DISCUSSION_ENDED')
            voting = next(x for x in events if x.type == 'PHASE_CHANGED' and x.payload['phase'] == 'voting')
            assert start.event_id < stop.event_id < voting.event_id
            assert not any(x.type == 'AGENT_SPEECH' and x.event_id > stop.event_id for x in events)
        assert not any(x.type == 'ACTION_FAILED' for x in e.events)
    asyncio.run(check())


def test_six_distinct_speakers_even_when_generation_exceeds_deadline():
    async def check():
        e, agents, _ = setup()
        e.state.phase = Phase.DISCUSSION
        async def slow(obs):
            from app.schemas.agent import SpeakAction
            await asyncio.sleep(.03)
            return SpeakAction(agent_id=obs.agent_id, message='I have a thought.')
        for a in agents.values():
            a.decide = slow
        loop = asyncio.get_running_loop()
        start = loop.time()
        await Orchestrator(e, agents).discuss()
        assert .15 <= loop.time() - start < 1
        speeches = [x for x in e.events if x.type == 'AGENT_SPEECH']
        assert len(speeches) == 6
        assert len({x.payload['agent_id'] for x in speeches}) == 6
    asyncio.run(check())


def test_voice_composition_claims_and_private_memory_boundary():
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    assert set(VOICES) == {p.display_name for p in PERSONAS}
    outputs = set()
    for a in agents.values():
        obs = build_observation(e.state, e.events, a.agent_id)
        target = obs.eligible_target_ids[0]
        a.memory.mafia_proposals[1] = {'private-secret': target}
        d = Directive('speak', 'question', target, max_words=65)
        msg = compose(a.personality, d, obs, a.memory, 3)
        assert 'private-secret' not in msg and 'teammate' not in msg
        assert 'last vote' not in msg
        outputs.add(msg)
        for kind in ('reveal', 'fake_claim'):
            msg = compose(a.personality, Directive('speak', kind, target, max_words=10), obs, a.memory, 3)
            assert "I'm the detective" in msg and a.memory.name(target).split()[0] in msg and 'mafia' in msg
    assert len(outputs) == 8


def test_targeted_agent_requests_floor_without_recording_an_action():
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    aid, other = list(agents)[:2]
    a = agents[aid]
    initial = a.speaking_bid(build_observation(e.state, e.events, aid))
    e.emit('AGENT_SPEECH', {'agent_id': other, 'target_agent_id': aid,
                           'text': f'{a.display_name}, you are mafia.'})
    assert a.speaking_bid(build_observation(e.state, e.events, aid)) > initial
    assert not a.memory.own_actions


def test_question_metadata_does_not_become_accusation_and_answer_does_not_loop():
    from app.agents.policy import plan
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    aid, other = list(agents)[:2]
    a = agents[aid]
    e.emit('AGENT_SPEECH', {'agent_id': other, 'target_agent_id': aid,
                           'text': 'What supports that accusation?', 'speech_act': 'question'})
    observation = build_observation(e.state, e.events, aid)
    a.observe(observation)
    assert not a.memory.unanswered_accusations_against(aid)
    directive = plan(observation, a.memory, a.beliefs, a.personality, a.perceiver.allies)
    assert directive.kind == 'answer'
    a.memory.record_own_action(1, 'speak', other, 'My position is provisional.')
    e.emit('AGENT_SPEECH', {'agent_id': other, 'target_agent_id': aid,
                           'text': 'I am still thinking. Okay?', 'speech_act': 'answer'})
    observation = build_observation(e.state, e.events, aid)
    a.observe(observation)
    directive = plan(observation, a.memory, a.beliefs, a.personality, a.perceiver.allies)
    assert directive.kind != 'answer'


def test_public_claim_metadata_never_discloses_a_bluff():
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    a = next(iter(agents.values()))
    obs = build_observation(e.state, e.events, a.agent_id)
    actions = [a.engine._build_action(obs, Directive('speak', kind, obs.eligible_target_ids[0]),
                                     'I am the detective.', 'confident')
               for kind in ('reveal', 'fake_claim')]
    assert actions[0].speech_act == actions[1].speech_act == 'accusation'


def test_conversational_dialogue_uses_first_names_and_keeps_claims_parseable():
    from app.agents.memory import find_claim
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    for a in agents.values():
        obs = build_observation(e.state, e.events, a.agent_id)
        target = obs.eligible_target_ids[0]
        for kind in ('mafia_plan', 'question', 'answer', 'defend_self', 'reveal', 'fake_claim'):
            msg = compose(a.personality, Directive('speak', kind, target, max_words=80), obs, a.memory, 8)
            assert a.memory.name(target).split()[0] in msg
            assert a.memory.name(target) not in msg
            assert not any(phrase in msg.lower() for phrase in ('i propose', 'i do not', 'i am ', 'my position is provisional'))
            if kind in ('reveal', 'fake_claim'):
                assert find_claim(msg) == 'detective'


def test_answer_names_a_suspect_instead_of_repeating_uncertainty():
    e, agents, _ = setup()
    e.state.phase = Phase.DISCUSSION
    actor = next(iter(agents.values()))
    obs = build_observation(e.state, e.events, actor.agent_id)
    questioner, suspect = obs.eligible_target_ids[:2]
    directive = Directive('speak', 'answer', questioner, extra={'suspect_id': suspect})
    text = compose(actor.personality, directive, obs, actor.memory, 2)
    assert actor.memory.name(suspect).split()[0] in text
    assert "I'm trying to figure out who's telling the truth" not in text


def test_second_mafia_reply_moves_past_repeated_question():
    e, agents, _ = setup()
    e.state.phase = Phase.MAFIA_DISCUSSION
    mafia = [p.agent_id for p in e.state.players if p.role.value == 'mafia']
    actor = agents[mafia[1]]
    obs = build_observation(e.state, e.events, actor.agent_id)
    target = obs.eligible_target_ids[0]
    own = {'type': 'MAFIA_SPEECH', 'round_number': 1, 'agent_id': actor.agent_id, 'target_agent_id': target, 'text': 'First suggestion'}
    partner = {'type': 'MAFIA_SPEECH', 'round_number': 1, 'agent_id': mafia[0], 'target_agent_id': target, 'text': 'Who do we blame tomorrow?'}
    obs = obs.model_copy(update={'private_messages': obs.private_messages + [own, partner]})
    text = compose(actor.personality, Directive('speak', 'mafia_plan', target), obs, actor.memory, 3)
    assert 'who do we blame' not in text.lower()
    assert 'tomorrow' in text.lower()
