"""Person 1: agent construction, decisions, personality, detective workflow, robustness, privacy."""
import asyncio
import json

import pytest

from app.agents.agent_factory import create_agents
from app.agents.llm_client import LLMError, MockLLMClient, extract_json, make_llm_client
from app.agents.personality import get_personality, load_personalities
from app.orchestration.game_engine import GameEngine
from app.orchestration.orchestrator import Orchestrator
from app.schemas.agent import InvestigateAction, NightAction, SpeakAction, VoteAction
from tests.agent_helpers import (IDS, NAME, PERSONAS, investigation, obs, roster, run, speech, team, vote)


def kind(agent):
    return agent.engine.last_directive.kind


# ----------------------------------------------------------------- config
def test_personas_load_with_valid_unique_traits():
    ps = load_personalities()
    assert len(ps) >= 10 and len({p.persona_id for p in ps}) == len(ps)
    assert all(0 <= v <= 1 for p in ps for v in p.traits.values())


def test_policy_parameters_are_monotonic_in_traits():
    base = get_personality("the_professor")
    lo, hi = (lambda **kw: (base.with_traits(**{k: 0.1 for k in kw}).policy(), base.with_traits(**{k: 0.9 for k in kw}).policy()))(impulsiveness=0)
    assert hi.accuse_threshold < lo.accuse_threshold and hi.weak_gain > lo.weak_gain
    lo, hi = (base.with_traits(talkativeness=0.1).policy(), base.with_traits(talkativeness=0.9).policy())
    assert hi.max_words > lo.max_words
    lo, hi = (base.with_traits(aggressiveness=0.1).policy(), base.with_traits(aggressiveness=0.9).policy())
    assert hi.counter_accuse_prob > lo.counter_accuse_prob
    lo, hi = (base.with_traits(trust=0.1).policy(), base.with_traits(trust=0.9).policy())
    assert hi.prior_suspicion < lo.prior_suspicion and hi.claim_belief > lo.claim_belief
    lo, hi = (base.with_traits(loyalty=0.1).policy(), base.with_traits(loyalty=0.9).policy())
    assert hi.loyalty_weight > lo.loyalty_weight


def test_factory_creates_isolated_agents_with_distinct_personas():
    agents = create_agents(IDS, llm=MockLLMClient(), seed=1)
    assert list(agents) == IDS and len({a.personality.persona_id for a in agents.values()}) == 5
    assert agents["player_1"].memory is not agents["player_2"].memory
    assert agents["player_1"].beliefs is not agents["player_2"].beliefs
    again = create_agents(IDS, llm=MockLLMClient(), seed=1)
    assert [a.personality.persona_id for a in again.values()] == [a.personality.persona_id for a in agents.values()]
    with pytest.raises(ValueError):
        create_agents([f"p{i}" for i in range(50)], llm=MockLLMClient())


# -------------------------------------------------------------- llm client
def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('Sure!\n```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json('blah {"a": 3} blah') == {"a": 3}
    for bad in ("", "no json", "[1, 2]"):
        with pytest.raises(LLMError):
            extract_json(bad)


def test_provider_selection(monkeypatch):
    monkeypatch.delenv("MODEL_PROVIDER", raising=False)
    assert isinstance(make_llm_client(), MockLLMClient)
    with pytest.raises(ValueError):
        make_llm_client("nope")
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    with pytest.raises(LLMError):
        make_llm_client("anthropic")
    with pytest.raises(LLMError):  # missing SDK or missing key; either way a clear LLMError
        make_llm_client("gemini")


# --------------------------------------------------------------- decisions
def test_actions_are_typed_and_legal_for_each_phase():
    a = roster()["player_3"]
    act = run(a.decide(obs("player_3")))
    assert isinstance(act, SpeakAction) and act.message and 0 <= act.intensity <= 1
    assert act.target_agent_id in (None, *[i for i in IDS if i != "player_3"])
    act = run(roster()["player_3"].decide(obs("player_3", phase="voting")))
    assert isinstance(act, VoteAction) and act.target_agent_id in IDS and act.target_agent_id != "player_3"
    act = run(roster()["player_3"].decide(obs("player_3", role="detective", phase="night")))
    assert isinstance(act, InvestigateAction) and act.target_agent_id != "player_3"
    act = run(roster()["player_2"].decide(obs("player_2", role="mafia", phase="night", allies=["player_4"],
                                              private=[team("player_2", "player_4")])))
    assert isinstance(act, NightAction) and act.target_agent_id not in ("player_2", "player_4")


def test_targets_always_come_from_eligible_ids():
    for pid in IDS:
        for phase in ("day_discussion", "voting"):
            elig = [i for i in IDS if i != pid][:2]
            act = run(roster()[pid].decide(obs(pid, phase=phase, alive=[pid, *elig], eligible=elig)))
            assert (act.target_agent_id is None and isinstance(act, SpeakAction)) or act.target_agent_id in elig


def test_agent_rejects_foreign_observation_and_empty_actions():
    a = roster()["player_1"]
    with pytest.raises(ValueError):
        run(a.decide(obs("player_2")))
    with pytest.raises(ValueError):
        run(a.decide(obs("player_1", allowed=[])))


def test_decisions_are_deterministic_per_seed():
    ev = [speech(1, "player_2", "The Comedian looks suspicious today")]
    one = run(roster(seed=7)["player_5"].decide(obs("player_5", phase="voting", events=ev)))
    two = run(roster(seed=7)["player_5"].decide(obs("player_5", phase="voting", events=ev)))
    assert one == two


# --------------------------------------------------------------- personality
def test_impulsive_agent_accuses_without_evidence_but_analytical_does_not():
    comedian = roster()["player_1"]
    professor = roster()["player_3"]
    run(comedian.decide(obs("player_1")))
    run(professor.decide(obs("player_3")))
    assert kind(comedian) == "accuse" and kind(professor) != "accuse"


def test_talkative_agent_speaks_much_longer():
    r = roster()
    chatty, quiet = run(r["player_1"].decide(obs("player_1"))), run(r["player_5"].decide(obs("player_5")))
    assert len(chatty.message.split()) > 1.5 * len(quiet.message.split())


def test_changing_one_trait_changes_strategy_not_just_style():
    base = get_personality("the_folk_hero")
    kinds = {}
    for level in (0.05, 0.95):
        agents = roster(personas=[base.with_traits(impulsiveness=level, trust=0.5), *PERSONAS[1:]])
        run(agents["player_1"].decide(obs("player_1")))
        kinds[level] = kind(agents["player_1"])
    assert kinds[0.95] == "accuse" and kinds[0.05] != "accuse"


def test_aggressive_agents_counterattack_gentle_ones_defend():
    kinds = {}
    for pid, persona in (("player_2", "the_commander"), ("player_4", "the_folk_hero")):
        agents = roster(personas=[PERSONAS[0], get_personality(persona), *PERSONAS[2:]] if pid == "player_2"
                        else [PERSONAS[0], PERSONAS[1], PERSONAS[2], get_personality(persona), PERSONAS[4]])
        counters = 0
        for seed in range(10):
            ag = roster(seed=seed, personas=[PERSONAS[0], get_personality(persona), *PERSONAS[2:]]) if pid == "player_2" \
                else roster(seed=seed, personas=[PERSONAS[0], PERSONAS[1], PERSONAS[2], get_personality(persona), PERSONAS[4]])
            ev = [speech(1, "player_1", f"{ag[pid].display_name}, you are the mafia!")]
            run(ag[pid].decide(obs(pid, events=ev)))
            counters += kind(ag[pid]) == "counter_accuse"
        kinds[pid] = counters
    assert kinds["player_2"] >= 8 and kinds["player_4"] <= 3


def test_loyal_agent_spares_a_defender_more_often_than_a_disloyal_one():
    base = get_personality("the_skeptic")
    spared = {}
    for level in (0.05, 0.95):
        count = 0
        for seed in range(20):
            ag = roster(seed=seed, personas=[base.with_traits(loyalty=level, impulsiveness=0.5), *PERSONAS[1:]])
            ev = [speech(1, "player_2", "I vouch for The Skeptic, they are innocent", ),
                  speech(2, "player_3", "The Commander looks suspicious"), speech(3, "player_4", "The Commander is lying")]
            act = run(ag["player_1"].decide(obs("player_1", phase="voting", events=ev)))
            count += act.target_agent_id != "player_2"
        spared[level] = count
    assert spared[0.95] > spared[0.05]


# ---------------------------------------------------------------- detective
def test_detective_end_to_end_investigate_remember_reveal_and_vote():
    agents = roster()
    det = agents["player_3"]
    # Night 1: investigates someone legal.
    first = run(det.decide(obs("player_3", role="detective", phase="night")))
    assert isinstance(first, InvestigateAction)
    # Dawn: private result arrives with the next observation (found mafia = player_5).
    result = [investigation("player_5", True)]
    day = obs("player_3", role="detective", rnd=2, private=result, events=[speech(1, "player_1", "Good morning all.")])
    spoke = run(det.decide(day))
    assert kind(det) == "reveal" and spoke.target_agent_id == "player_5"
    assert NAME["player_5"] in spoke.message and "detective" in spoke.message.lower()
    assert det.memory.investigations == {"player_5": True} and det.beliefs.get("player_5") > 0.95
    # Voting: votes the proven mafia.
    ballot = run(det.decide(obs("player_3", role="detective", rnd=2, phase="voting", private=result)))
    assert ballot.target_agent_id == "player_5"
    # Next night: does not re-check the known player.
    nxt = run(det.decide(obs("player_3", role="detective", rnd=3, phase="night", private=result)))
    assert nxt.target_agent_id != "player_5"


def test_detective_who_cleared_a_player_never_votes_them_even_under_pressure():
    for seed in range(15):
        det = roster(seed=seed)["player_3"]
        ev = [speech(1, "player_1", "The Diplomat is the mafia!"), speech(2, "player_2", "The Diplomat is lying, vote them")]
        act = run(det.decide(obs("player_3", role="detective", phase="voting", events=ev,
                                 private=[investigation("player_4", False)])))
        assert act.target_agent_id != "player_4"


# -------------------------------------------------------------------- mafia
def test_mafia_never_votes_accuses_or_kills_a_teammate():
    for seed in range(20):
        ag = roster(seed=seed)["player_2"]
        priv = [team("player_2", "player_4")]
        ev = [speech(1, "player_1", "The Diplomat is suspicious", ), vote(2, "player_1", "player_4")]
        v = run(ag.decide(obs("player_2", role="mafia", phase="voting", events=ev, private=priv)))
        assert v.target_agent_id != "player_4"
        s = run(ag.decide(obs("player_2", role="mafia", rnd=2, events=ev, private=priv)))
        assert s.target_agent_id != "player_4"
        k = run(ag.decide(obs("player_2", role="mafia", rnd=2, phase="night", allies=["player_4"], private=priv)))
        assert k.target_agent_id != "player_4"


def test_mafia_targets_a_detective_claimant_at_night():
    ag = roster()["player_2"]
    ev = [speech(1, "player_1", "I am the detective, listen to me!")]
    k = run(ag.decide(obs("player_2", role="mafia", rnd=2, phase="night", events=ev, private=[team("player_2")])))
    assert k.target_agent_id == "player_1"


class Scripted(MockLLMClient):
    def __init__(self, replies):
        super().__init__()
        self.replies, self.prompts = list(replies), []

    async def generate(self, system, user, *, context=None):
        self.usage.calls += 1
        self.prompts.append((system, user))
        if self.replies:
            return self.replies.pop(0)
        return await super().generate(system, user, context=context)


def test_secret_mafia_information_is_blocked_from_public_speech():
    llm = Scripted([json.dumps({"message": "My fellow mafia and I decided this.", "emotion": "calm"})])
    ag = roster(llm)["player_2"]
    act = run(ag.decide(obs("player_2", role="mafia", private=[team("player_2", "player_4")])))
    assert "fellow mafia" not in act.message.lower() and ag.engine.stats.guard_blocks == 1
    assert "mafia teammates" in llm.prompts[0][0]  # the mafia player's own prompt may know its team


def test_unplanned_role_claims_are_blocked():
    llm = Scripted([json.dumps({"message": "Relax, I am the detective.", "emotion": "calm"})])
    ag = roster(llm)["player_3"]
    act = run(ag.decide(obs("player_3")))
    assert "i am the detective" not in act.message.lower() and ag.engine.stats.guard_blocks == 1


# ------------------------------------------------------------ privacy of prompts
def test_citizen_prompts_contain_no_team_or_role_secrets():
    llm = Scripted([])
    ag = roster(llm)["player_3"]
    run(ag.decide(obs("player_3", events=[speech(1, "player_1", "The Professor, you are mafia!")])))
    system, user = llm.prompts[0]
    assert "secret mafia teammates" not in system and "You are a CITIZEN" in system
    assert "player_2" not in user and "teammate" not in user.lower()


# --------------------------------------------------------------- robustness
def test_unparsable_model_output_falls_back_without_breaking():
    ag = roster(MockLLMClient(fail_every=1))["player_1"]
    act = run(ag.decide(obs("player_1")))
    assert isinstance(act, SpeakAction) and act.message and ag.engine.stats.fallbacks == 1


def test_model_exceptions_and_empty_output_fall_back():
    class Broken(MockLLMClient):
        async def generate(self, system, user, *, context=None):
            raise LLMError("boom")

    for llm in (Broken(), Scripted(['{"message": ""}', "{}"])):
        ag = roster(llm)["player_1"]
        assert run(ag.decide(obs("player_1"))).message and ag.engine.stats.fallbacks == 1


def test_slow_model_hits_time_budget_and_falls_back_quickly():
    class Slow(MockLLMClient):
        async def generate(self, system, user, *, context=None):
            await asyncio.sleep(30)

    ag = roster(Slow(), time_budget=0.1)["player_1"]

    async def go():
        return await asyncio.wait_for(ag.decide(obs("player_1")), 5)

    assert run(go()).message and ag.engine.stats.fallbacks == 1


def test_cancellation_is_not_swallowed():
    class Slow(MockLLMClient):
        async def generate(self, system, user, *, context=None):
            await asyncio.sleep(30)

    ag = roster(Slow())["player_1"]

    async def go():
        task = asyncio.create_task(ag.decide(obs("player_1")))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(go())


def test_model_proposed_beliefs_are_clamped_and_cannot_override_certainty():
    llm = Scripted([json.dumps({"message": "Hmm.", "emotion": "calm", "belief_updates": [
        {"agent_id": "player_1", "suspicion": 1.0}, {"agent_id": "player_5", "suspicion": 0.0},
        {"agent_id": "ghost", "suspicion": 1.0}, {"bad": 1}, {"agent_id": "player_2", "suspicion": "x"}]})])
    ag = roster(llm)["player_3"]
    before = ag.beliefs.prior
    run(ag.decide(obs("player_3", role="detective", private=[investigation("player_5", True)])))
    assert ag.beliefs.get("player_5") > 0.95
    assert ag.beliefs.get("player_1") <= before + 0.16 and "ghost" not in ag.beliefs.suspicion


# ---------------------------------------------------------------- inspector
def test_snapshot_requires_explicit_inspector_access_and_exposes_beliefs():
    ag = roster()["player_3"]
    run(ag.decide(obs("player_3", events=[speech(1, "player_1", "The Professor, you are the mafia!")])))
    with pytest.raises(PermissionError):
        ag.snapshot()
    s = ag.snapshot(inspector_access=True)
    assert s.visibility == "inspector" and s.display_name == "The Professor"
    top = {b.target_agent_id: b for b in s.beliefs}["player_1"]
    assert top.suspicion > ag.beliefs.prior and top.last_event_id == 1 and top.evidence and 0 <= top.uncertainty < 1
    assert any(e.kind == "accusation" and e.source_agent_id == "player_1" for e in s.observed_edges)
    assert s.last_plan and s.last_intent and json.loads(s.model_dump_json())["agent_id"] == "player_3"


def test_belief_update_stream_reports_changes_once():
    ag = roster()["player_3"]
    ag.observe(obs("player_3", events=[speech(1, "player_1", "The Professor, you are the mafia!")]))
    ups = ag.drain_belief_updates()
    assert any(u["target_agent_id"] == "player_1" and u["last_event_id"] == 1 for u in ups)
    assert ag.drain_belief_updates() == []


# -------------------------------------------- integration with the real orchestrator
@pytest.mark.parametrize("fail_every", [0, 2])
def test_agents_complete_full_games_through_the_orchestrator_without_illegal_actions(fail_every):
    for seed in range(1, 6):
        engine = GameEngine(f"g{seed}")
        ids = [p.agent_id for p in engine.state.players]
        agents = create_agents(ids, llm=MockLLMClient(fail_every=fail_every), seed=seed)
        asyncio.run(Orchestrator(engine, agents).run())
        assert engine.state.winner in ("town", "mafia")
        assert not [e for e in engine.events if e.type == "ACTION_FAILED"], "agent produced a rejected action"
        assert any(e.type == "AGENT_SPEECH" for e in engine.events)
