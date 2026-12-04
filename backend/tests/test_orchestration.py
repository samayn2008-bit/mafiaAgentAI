"""Recovery, cancellation, scheduling, and independent agent instances."""
import asyncio
import pytest
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator, MockAgent
from app.orchestration.turn_manager import discussion_order
from app.schemas.game import Phase


def roster(e, cls=MockAgent):
    return {p.agent_id: cls() for p in e.state.players}


class BrokenAgent:
    async def decide(self, observation):
        return {"malformed": True}


class SlowAgent:
    async def decide(self, observation):
        await asyncio.sleep(60)


class ThrowingAgent:
    async def decide(self, observation):
        raise RuntimeError("secret provider details")


class MutatingAgent:
    async def decide(self, observation):
        observation.eligible_target_ids.clear()
        observation.public_events[0]["payload"].clear()
        raise ValueError("changed my copy")


@pytest.mark.parametrize("cls", [BrokenAgent, SlowAgent, ThrowingAgent, MutatingAgent])
def test_bad_agents_finish_with_bounded_legal_fallbacks(cls):
    e = GameEngine("fallback")
    asyncio.run(Orchestrator(e, roster(e, cls), timeout=0.001).run())
    assert e.state.winner in ("town", "mafia")
    assert e.events[0].payload["player_ids"]
    failures = [x for x in e.events if x.type == "ACTION_FAILED"]
    assert failures and all(x.visibility == "inspector" for x in failures)
    assert all(set(x.payload) == {"agent_id", "error_type"} for x in failures)


def test_json_actions_are_supported():
    class JsonAgent(MockAgent):
        async def decide(self, observation):
            return (await super().decide(observation)).model_dump_json()
    e = GameEngine("json")
    asyncio.run(Orchestrator(e, roster(e, JsonAgent)).run())
    assert not any(x.type == "ACTION_FAILED" for x in e.events)


def test_cancellation_propagates_and_partial_run_is_not_restarted():
    async def run():
        e = GameEngine("cancel")
        o = Orchestrator(e, roster(e, SlowAgent))
        task = asyncio.create_task(o.run())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not any(x.type == "ACTION_FAILED" for x in e.events)
        with pytest.raises(ValueError):
            await o.run()
    asyncio.run(run())


def test_invalid_rosters_and_timeout_fail_before_game_starts():
    e = GameEngine("roster")
    with pytest.raises(ValueError):
        Orchestrator(e, {})
    same = MockAgent()
    with pytest.raises(ValueError):
        Orchestrator(e, dict.fromkeys([p.agent_id for p in e.state.players], same))
    for timeout in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            Orchestrator(e, roster(e), timeout)
    assert e.state.phase == Phase.SETUP


def test_finished_game_is_idempotent_and_discussion_is_bounded():
    e = GameEngine("finished")
    order = list(discussion_order(e.state, 2))
    assert len(order) == 10 and len(set(order)) == 10
    o = Orchestrator(e, roster(e))
    asyncio.run(o.run())
    before = list(e.events)
    assert asyncio.run(o.run()) is e
    assert e.events == before
