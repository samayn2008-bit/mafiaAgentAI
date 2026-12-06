"""Run a bounded autonomous game with validated actions and deterministic recovery."""
import asyncio
import math
import time
from collections import Counter
from itertools import islice
from pydantic import TypeAdapter

from app.schemas.agent import AgentAction, SpeakAction, VoteAction, InvestigateAction, NightAction, ProtectAction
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
        cls = {"protect": ProtectAction, "vote": VoteAction, "investigate": InvestigateAction, "night_action": NightAction}[kind]
        return cls(agent_id=observation.agent_id, target_agent_id=target)


class Orchestrator:
    def __init__(self, engine, agents, timeout=25, night_speech_delay=0):
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        if not math.isfinite(night_speech_delay) or not 0 <= night_speech_delay <= 10:
            raise ValueError("night_speech_delay must be between zero and ten seconds")
        expected = {p.agent_id for p in engine.state.players}
        if set(agents) != expected or any(not callable(getattr(a, "decide", None)) for a in agents.values()):
            raise ValueError("Provide exactly one decision-capable agent for every player")
        if len({id(a) for a in agents.values()}) != len(agents):
            raise ValueError("Each player requires an independent agent instance")
        self.engine, self.agents, self.timeout = engine, dict(agents), timeout
        self.discussion_deadline = None
        self.night_speech_delay = night_speech_delay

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
                for pass_index, agent_id in islice(discussion_order(
                        e.state, e.config.mafia_discussion_turns_per_player, Role.MAFIA), 3):
                    speak.apply(e, agent_id, await self.request(agent_id), pass_index)
                    if self.night_speech_delay:
                        await asyncio.sleep(self.night_speech_delay)
            e.transition(Phase.NIGHT)
            from app.orchestration.tools import protect
            for agent_id in speaking_order(e.state, Role.DOCTOR):
                protect.apply(e, agent_id, await self.request(agent_id))
                if self.night_speech_delay:
                    await asyncio.sleep(self.night_speech_delay)
            for agent_id in speaking_order(e.state, Role.DETECTIVE):
                investigate.apply(e, agent_id, await self.request(agent_id))
            for agent_id in mafia:
                role_action.apply(e, agent_id, await self.request(agent_id))
            role_action.resolve(e)
            if self.night_speech_delay:
                await asyncio.sleep(self.night_speech_delay)
            e.transition(Phase.DAWN)
            role_action.resolve_dawn(e)
            if self.night_speech_delay:
                await asyncio.sleep(min(2, self.night_speech_delay))
            if e.check_winner():
                break
            e.transition(Phase.DISCUSSION)
            if e.config.reactive_discussion:
                await self.discuss()
            else:
                for pass_index, agent_id in discussion_order(e.state, e.config.discussion_turns_per_player):
                    speak.apply(e, agent_id, await self.request(agent_id), pass_index)
            e.transition(Phase.VOTING)
            # Day votes are public immediately, preserving the established information order.
            for agent_id in speaking_order(e.state):
                vote.apply(e, agent_id, await self.request(agent_id))
                if self.night_speech_delay:
                    await asyncio.sleep(min(1, self.night_speech_delay))
            e.transition(Phase.RESOLUTION)
            vote.resolve(e)
            if self.night_speech_delay:
                await asyncio.sleep(min(2, self.night_speech_delay))
            e.check_winner()
        self._deliver_final_observations()
        return e

    async def discuss(self):
        """Agents bid after each utterance; the engine alone grants the floor.

        The first six living players get a turn even if generation outlasts the
        presentation deadline. Never overlap speakers or emit after voting.
        """
        e = self.engine
        loop = asyncio.get_running_loop()
        deadline = loop.time() + e.config.discussion_seconds
        self.discussion_deadline = time.time() + e.config.discussion_seconds
        e.emit("DISCUSSION_STARTED", {"duration_seconds": e.config.discussion_seconds,
                                      "deadline": self.discussion_deadline})
        counts = Counter()
        previous = None
        minimum_speakers = min(6, len(speaking_order(e.state)))
        try:
            while loop.time() < deadline or len(counts) < minimum_speakers:
                candidates = []
                for aid in speaking_order(e.state):
                    if aid == previous or counts[aid] >= 12 or (len(counts) < minimum_speakers and counts[aid]):
                        continue
                    agent = self.agents[aid]
                    try:
                        bid = getattr(agent, "speaking_bid", lambda obs: 1.0)(
                            build_observation(e.state, e.events, aid))
                        if not isinstance(bid, (float, int)) or not math.isfinite(bid):
                            continue
                        # Diminishing priority prevents a pair of reactive players monopolising the floor.
                        candidates.append((bid / (1 + counts[aid]) - counts[aid] * 0.5, aid))
                    except Exception as exc:
                        e.emit("AGENT_OBSERVATION_FAILED", {"agent_id": aid, "error_type": type(exc).__name__}, "inspector")
                remaining = deadline - loop.time()
                if not candidates:
                    if remaining > 0:
                        await asyncio.sleep(remaining)
                    break
                _, aid = max(candidates)
                try:
                    # Once time is up, finish the minimum unique turns with the
                    # normal per-agent timeout instead of dropping a speaker.
                    action = (await self.request(aid) if len(counts) < minimum_speakers
                              else await asyncio.wait_for(self.request(aid), remaining))
                except TimeoutError:
                    break
                speak.apply(e, aid, action, counts[aid])
                counts[aid] += 1
                previous = aid
                await asyncio.sleep(min(max(1.5, len(action.message.split()) / 8),
                                        max(0, deadline - loop.time())))
        finally:
            self.discussion_deadline = None
        e.emit("DISCUSSION_ENDED", {"reason": "time_limit"})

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
