"""Run a bounded autonomous game with validated actions and deterministic recovery."""
import asyncio
import math
from pydantic import TypeAdapter

from app.schemas.agent import AgentAction, SpeakAction, VoteAction, InvestigateAction, NightAction
from app.schemas.game import Phase, Role
from app.orchestration.observation_builder import build_observation
from app.orchestration.tool_registry import validate_action
from app.orchestration.turn_manager import discussion_order, speaking_order
from app.orchestration.tools import investigate, role_action, speak, vote

_ACTION = TypeAdapter(AgentAction)


class MockAgent:
    """Offline legal fallback; never examines hidden game state."""
    async def decide(self, observation):
        if not observation.allowed_actions:
            raise ValueError("No action available")
        kind = observation.allowed_actions[0]
        target = next(iter(observation.eligible_target_ids), None)
        if kind == "speak":
            if observation.channel == "mafia":
                if target is None:
                    raise ValueError("No Mafia target available")
                return SpeakAction(agent_id=observation.agent_id, target_agent_id=target,
                                   message=f"I propose targeting {target} tonight.")
            return SpeakAction(agent_id=observation.agent_id, message="Let us compare the public evidence.")
        if target is None:
            raise ValueError("No legal target available")
        cls = {"vote": VoteAction, "investigate": InvestigateAction, "night_action": NightAction}[kind]
        return cls(agent_id=observation.agent_id, target_agent_id=target)


class Orchestrator:
    def __init__(self, engine, agents, timeout=25):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        expected = {p.agent_id for p in engine.state.players}
        if set(agents) != expected or any(not callable(getattr(a, "decide", None)) for a in agents.values()):
            raise ValueError("Provide exactly one decision-capable agent for every player")
        if len({id(a) for a in agents.values()}) != len(agents):
            raise ValueError("Each player requires an independent agent instance")
        self.engine, self.agents, self.timeout = engine, dict(agents), timeout

    async def request(self, agent_id):
        e = self.engine
        observation = build_observation(e.state, e.events, agent_id)
        if not observation.allowed_actions:
            raise ValueError("Cannot request a decision from an ineligible player")
        try:
            # Give untrusted agent code its own copy; retain a clean fallback observation.
            raw = await asyncio.wait_for(
                self.agents[agent_id].decide(observation.model_copy(deep=True)), self.timeout)
            action = _ACTION.validate_json(raw) if isinstance(raw, (str, bytes)) else _ACTION.validate_python(raw)
            validate_action(e.state, agent_id, action)
            return action
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            e.emit("ACTION_FAILED", {"agent_id": agent_id, "error_type": type(exc).__name__}, "inspector")
            action = await MockAgent().decide(observation)
            validate_action(e.state, agent_id, action)
            return action

    async def run(self):
        e = self.engine
        if e.state.phase == Phase.ENDED:
            return e
        # No implicit restart of a partially executed game; duplicate runs cannot apply actions twice.
        if e._run_claimed or e.state.phase != Phase.SETUP:
            raise ValueError("Game is already running or partially executed; start a fresh game")
        e._run_claimed = True
        while not e.state.winner:
            mafia = speaking_order(e.state, Role.MAFIA)
            if len(mafia) > 1 and e.config.mafia_discussion_turns_per_player:
                e.transition(Phase.MAFIA_DISCUSSION)
                for pass_index, agent_id in discussion_order(
                        e.state, e.config.mafia_discussion_turns_per_player, Role.MAFIA):
                    speak.apply(e, agent_id, await self.request(agent_id), pass_index)
            e.transition(Phase.NIGHT)
            for agent_id in speaking_order(e.state, Role.DETECTIVE):
                investigate.apply(e, agent_id, await self.request(agent_id))
            for agent_id in mafia:
                role_action.apply(e, agent_id, await self.request(agent_id))
            role_action.resolve(e)
            e.transition(Phase.DAWN)
            role_action.resolve_dawn(e)
            if e.check_winner():
                break
            e.transition(Phase.DISCUSSION)
            for pass_index, agent_id in discussion_order(e.state, e.config.discussion_turns_per_player):
                speak.apply(e, agent_id, await self.request(agent_id), pass_index)
            e.transition(Phase.VOTING)
            # Day votes are public immediately, preserving the established information order.
            for agent_id in speaking_order(e.state):
                vote.apply(e, agent_id, await self.request(agent_id))
            e.transition(Phase.RESOLUTION)
            vote.resolve(e)
            e.check_winner()
        self._deliver_final_observations()
        return e

    def _deliver_final_observations(self):
        # Optional P1 lifecycle hook: survivors learn the final elimination and game outcome.
        for agent_id in speaking_order(self.engine.state):
            observe = getattr(self.agents[agent_id], "observe", None)
            if callable(observe):
                try:
                    observe(build_observation(self.engine.state, self.engine.events, agent_id))
                except Exception as exc:
                    self.engine.emit("AGENT_OBSERVATION_FAILED", {
                        "agent_id": agent_id, "error_type": type(exc).__name__,
                    }, "inspector")
