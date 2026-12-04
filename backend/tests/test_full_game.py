"""Full five/eight player games with P1 agents and private planning integration."""
import asyncio
from pathlib import Path
import pytest
from app.agents.agent_factory import create_agents
from app.agents.llm_client import MockLLMClient
from app.agents.personality import load_personalities
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.orchestration.communication import visible_events
from app.orchestration.observation_builder import build_observation
from app.orchestration.tools import speak
from app.schemas.agent import SpeakAction
from app.schemas.game import GameConfig, Phase, Role
from app.services.event_store import save_events
from app.services.replay import load_events


@pytest.mark.parametrize("players", [5, 8])
@pytest.mark.parametrize("fail_every", [0, 1])
def test_persona_agents_finish_without_orchestration_fallback(players, fail_every, tmp_path):
    for seed in range(8):
        e = GameEngine(f"game-{seed}", GameConfig.for_players(players, seed=seed))
        agents = create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient(fail_every=fail_every), seed=seed)
        asyncio.run(Orchestrator(e, agents).run())
        assert e.state.phase == Phase.ENDED and e.state.winner in ("town", "mafia")
        assert not any(x.type in ("ACTION_FAILED", "AGENT_OBSERVATION_FAILED") for x in e.events)
        assert [x.event_id for x in e.events] == list(range(1, len(e.events) + 1))
        assert len([x for x in e.events if x.type == "GAME_ENDED"]) == 1
        assert len([x for x in e.events if x.type == "PLAYER_ELIMINATED"]) < players
        if players == 8:
            planning = [x for x in e.events if x.type == "MAFIA_SPEECH"]
            assert len(planning) >= 2 and all(x.visibility == "private" for x in planning)
            assert any(a.memory.mafia_proposals for a in agents.values())
        path = tmp_path / "public.jsonl"
        public = visible_events(e.events)
        save_events(path, public)
        assert load_events(path) == public
        assert all(x.visibility == "public" for x in public)
        assert not any(x.type.startswith("MAFIA_") or x.type == "INVESTIGATION_RESULT" for x in public)
        assert all("role" not in x.payload for x in public if x.type == "PLAYER_ELIMINATED")


def test_current_eight_character_roster_and_reproducible_game():
    personas = load_personalities(Path(__file__).parents[1] / "data" / "personalities.json")
    logs = []
    for _ in range(2):
        e = GameEngine("cast", GameConfig.for_players(8, seed=11))
        agents = create_agents([p.agent_id for p in e.state.players], personas=personas, llm=MockLLMClient(), seed=11)
        asyncio.run(Orchestrator(e, agents).run())
        assert not any(x.type == "ACTION_FAILED" for x in e.events)
        logs.append(e.events)
    assert logs[0] == logs[1]


def test_private_proposal_changes_a_loyal_agents_choice_without_public_evidence():
    e = GameEngine("planning", GameConfig.for_players(8))
    agents = create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient())
    mafia = [p.agent_id for p in e.state.players if p.role == Role.MAFIA]
    actor, teammate = mafia
    a = agents[actor]
    a.engine.personality = a.personality.with_traits(loyalty=1.0)
    e.transition(Phase.MAFIA_DISCUSSION)
    candidates = build_observation(e.state, e.events, actor).eligible_target_ids
    a.beliefs.ensure(candidates)
    target = candidates[-1]
    speak.apply(e, teammate, SpeakAction(agent_id=teammate, target_agent_id=target, message="This is my proposed target."))
    e.transition(Phase.NIGHT)
    action = asyncio.run(a.decide(build_observation(e.state, e.events, actor)))
    assert action.target_agent_id == target
    assert a.memory.mafia_proposals[1][teammate] == target
    assert not a.memory.accusations


def test_planning_channel_allows_private_strategy_but_public_guard_remains():
    from app.agents.decision_engine import DecisionEngine
    from app.agents.policy import Directive
    e = GameEngine("channel", GameConfig.for_players(8))
    mafia = next(p.agent_id for p in e.state.players if p.role == Role.MAFIA)
    e.transition(Phase.MAFIA_DISCUSSION)
    obs = build_observation(e.state, e.events, mafia)
    line = "My fellow mafia and I chose this target."
    assert DecisionEngine._violation(line, Directive("speak", "mafia_plan"), obs) is None
    public = obs.model_copy(update={"channel": "public", "phase": Phase.DISCUSSION})
    assert DecisionEngine._violation(line, Directive("speak", "opinion"), public) is not None


def test_private_planning_text_is_not_supplied_to_public_speech_generation():
    from app.agents.prompts import build_user_prompt
    from app.agents.policy import Directive
    e = GameEngine("prompt", GameConfig.for_players(8))
    agents = create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient())
    mafia = [p.agent_id for p in e.state.players if p.role == Role.MAFIA]
    a = agents[mafia[0]]
    e.transition(Phase.MAFIA_DISCUSSION)
    target = build_observation(e.state, e.events, mafia[0]).eligible_target_ids[0]
    secret = "SECRET_PLANNING_MARKER"
    speak.apply(e, mafia[1], SpeakAction(agent_id=mafia[1], target_agent_id=target, message=secret))
    a.observe(build_observation(e.state, e.events, mafia[0]))
    a.memory.record_own_action(1, "speak", target, secret, channel="mafia")
    for phase in (Phase.NIGHT, Phase.DAWN, Phase.DISCUSSION):
        e.transition(phase)
    obs = build_observation(e.state, e.events, mafia[0])
    prompt = build_user_prompt(obs, a.memory, a.beliefs, Directive("speak", "question", target))
    assert secret not in prompt
    assert secret in build_user_prompt(obs.model_copy(update={"channel": "mafia"}), a.memory,
                                     a.beliefs, Directive("speak", "mafia_plan", target))


def test_disabling_mafia_planning_still_finishes():
    e = GameEngine("no-chat", GameConfig.for_players(8, mafia_discussion_turns_per_player=0))
    agents = create_agents([p.agent_id for p in e.state.players], llm=MockLLMClient())
    asyncio.run(Orchestrator(e, agents).run())
    assert e.state.winner
    assert not any(x.type in ("MAFIA_SPEECH", "ACTION_FAILED") for x in e.events)
