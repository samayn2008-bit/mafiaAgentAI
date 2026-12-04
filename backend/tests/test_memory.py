"""Person 1: memory, belief updates, contradiction detection."""
from app.agents.memory import AgentMemory, Roster, classify_speech
from app.agents.templates import CORE
from tests.agent_helpers import (IDS, NAME, eliminated, investigation, obs, roster, speech, team, vote)


def agent(player="player_3"):
    a = roster()[player]
    return a, a.memory, a.beliefs


def see(a, **kw):
    a.observe(obs(a.agent_id, **kw))


def test_roster_resolves_names_ids_and_does_not_confuse_player_1_with_player_10():
    r = Roster()
    for i in range(1, 11):
        r.add(f"player_{i}")
    r.add("player_1", "The Comedian", ["The Comedian", "Comedian"])
    assert r.mentions("I suspect Comedian and player_10") == ["player_1", "player_10"]
    assert r.mentions("player_10 is lying") == ["player_10"]
    assert r.mentions("The Comedian said so", exclude=["player_1"]) == []


def test_classification_matches_every_template_kind():
    expected = {"accuse": "accusation", "counter_accuse": "accusation", "defend_self": "self_defense",
                "deflect": "self_defense", "defend_ally": "defense", "call_out": "accusation",
                "reveal": "accusation", "fake_claim": "accusation", "question": "neutral", "opinion": "neutral",
                "mafia_plan": "neutral"}
    for kind, want in expected.items():
        for tpl in CORE[kind]:
            text = tpl.format(t="The Observer", contradiction="X claimed doctor earlier but now claims detective")
            has_target = kind != "opinion"
            assert classify_speech(text, None, has_target) == want, (kind, text)


def test_classify_free_form_llm_phrasing():
    assert classify_speech("I don't trust you one bit", None, True) == "accusation"
    assert classify_speech("I can vouch for her, she is innocent", None, True) == "defense"
    assert classify_speech("You're lying!", None, True) == "accusation"
    assert classify_speech("I am innocent, you have it wrong", None, True) == "self_defense"
    assert classify_speech("Nice weather today", "angry", False) == "neutral"


def test_cumulative_events_are_absorbed_once():
    a, mem, b = agent()
    events = [speech(1, "player_1", "The Professor, you are the mafia!")]
    see(a, events=events)
    first = b.get("player_1")
    see(a, events=events)
    see(a, events=events + [speech(2, "player_2", "Nothing to add.")])
    assert b.get("player_1") == first
    assert len(mem.accusations) == 1


def test_private_messages_are_idempotent():
    a, mem, b = agent("player_2")
    see(a, role="detective", phase="night", private=[investigation("player_1", True)])
    see(a, role="detective", phase="night", private=[investigation("player_1", True)])
    assert len(b.evidence["player_1"]) == 1


def test_accusation_is_resolved_from_text_and_raises_suspicion_of_accuser():
    a, mem, b = agent()
    see(a, events=[speech(1, "player_1", "The Professor, you are the mafia!")])
    assert mem.accusations[0].target == "player_3"
    assert b.get("player_1") > b.prior and b.bond("player_1") < 0


def test_self_defense_is_not_misread_as_defending_the_accuser():
    a, mem, b = agent()
    see(a, events=[speech(1, "player_1", "The Commander, you are wrong about me. I am not the mafia.")])
    assert not mem.defenses and not mem.accusations


def test_impulsive_agents_react_more_than_analytical_to_the_same_accusation():
    results = {}
    for pid in ("player_1", "player_3"):  # comedian vs professor
        a, mem, b = agent(pid)
        target = NAME[pid]
        a.observe(obs(pid, events=[speech(1, "player_2", f"{target}, you are the mafia!")]))
        results[pid] = b.get("player_2") - b.prior
    assert results["player_1"] > results["player_3"]


def test_trust_trait_sets_the_prior():
    ids = {pid: roster()[pid].beliefs.prior for pid in IDS}
    assert ids["player_4"] < ids["player_2"]  # diplomat (trust .7) trusts more than commander (trust .3)


def test_role_claim_change_is_a_contradiction():
    a, mem, b = agent()
    see(a, events=[speech(1, "player_1", "I am the citizen, trust me")])
    base = b.get("player_1")
    see(a, rnd=2, events=[speech(2, "player_1", "Actually I'm the detective", rnd=2)])
    assert len(mem.contradictions) == 1 and b.get("player_1") > base + 0.2


def test_declared_vote_mismatch_is_a_contradiction():
    a, mem, b = agent()
    see(a, phase="voting", events=[speech(1, "player_2", "I will vote for The Comedian today"),
                                   vote(2, "player_2", "player_4")])
    assert any("said they would vote" in c.data["reason"] for c in mem.contradictions)


def test_defending_then_voting_for_someone_is_a_contradiction():
    a, mem, b = agent()
    see(a, phase="voting", events=[speech(1, "player_2", "I trust The Comedian, they are innocent"),
                                   vote(2, "player_2", "player_1")])
    assert any("defended" in c.data["reason"] for c in mem.contradictions)


def test_two_detective_claims_make_both_claimants_suspicious():
    a, mem, b = agent()
    see(a, events=[speech(1, "player_1", "I am the detective."), speech(2, "player_2", "No, I'm the detective!")])
    assert b.get("player_1") > b.prior and b.get("player_2") > b.prior


def test_true_detective_knows_a_false_claimant_is_lying_and_it_is_certain():
    a, mem, b = agent("player_3")
    see(a, role="detective", events=[speech(1, "player_1", "I am the detective, believe me")])
    assert b.get("player_1") > 0.95 and "player_1" in b.locked


def test_investigation_result_is_locked_against_soft_evidence():
    a, mem, b = agent("player_3")
    see(a, role="detective", phase="night", private=[investigation("player_1", True)])
    assert b.get("player_1") > 0.95 and b.uncertainty("player_1") == 0.0
    see(a, role="detective", events=[speech(5, "player_2", "I vouch for The Comedian, they are innocent")])
    assert b.get("player_1") > 0.95
    see(a, role="detective", phase="night", private=[investigation("player_1", True), investigation("player_4", False)])
    assert b.get("player_4") < 0.05 and b.bond("player_4") > 0


def test_a_detective_claim_with_an_accusation_moves_a_trusting_citizen_more_than_a_skeptic():
    deltas = {}
    for pid in ("player_4", "player_2"):  # diplomat (trusting) vs commander (not)
        a, mem, b = agent(pid)
        victim = "The Observer"
        a.observe(obs(pid, events=[speech(1, "player_1", f"I am the detective. {victim} is mafia, I checked!")]))
        deltas[pid] = b.get("player_5") - b.prior
    assert deltas["player_4"] > deltas["player_2"] > 0


def test_mafia_learns_teammates_and_treats_a_detective_claim_as_a_threat():
    a, mem, b = agent("player_2")
    see(a, role="mafia", phase="night", private=[team("player_2", "player_4")], allies=["player_4"])
    see(a, role="mafia", events=[speech(1, "player_1", "I am the detective")], private=[team("player_2", "player_4")],
        allies=["player_4"])
    assert a.perceiver.allies == {"player_4"} and b.get("player_4") < 0.05
    assert b.get("player_1") > b.get("player_3")


def test_revealed_mafia_elimination_exposes_defenders_and_clears_voters():
    a, mem, b = agent("player_3")
    see(a, events=[speech(1, "player_4", "I vouch for The Comedian, they are innocent"),
                   vote(2, "player_2", "player_1"), vote(3, "player_5", "player_1"),
                   eliminated(4, "player_1", role="mafia")])
    assert b.get("player_4") > b.prior and b.get("player_2") < b.prior


def test_hidden_roles_cause_no_role_inference():
    a, mem, b = agent("player_3")
    see(a, events=[vote(2, "player_2", "player_1"), eliminated(4, "player_1")])
    assert abs(b.get("player_5") - b.prior) < 1e-9


def test_memory_recalls_old_statements_and_keeps_key_facts_through_compaction():
    a, mem, b = agent()
    mem.max_episodes = 10
    see(a, events=[speech(1, "player_1", "I am the citizen")])
    see(a, rnd=2, events=[speech(2, "player_1", "I'm the detective now", rnd=2)])
    filler = [speech(10 + i, "player_2", "The Observer looks suspicious", rnd=3) for i in range(40)]
    see(a, rnd=3, events=filler)
    assert mem.summaries and len(mem.episodes) <= 10
    text = " ".join(m.text for m in mem.relevant(["player_1"], k=6))
    assert "claimed" in text
    assert mem.contradictions and mem.claim_strings()["player_1"] == ["R1:citizen", "R2:detective"]


def test_memory_instances_are_isolated():
    agents = roster()
    agents["player_1"].observe(obs("player_1", events=[speech(1, "player_2", "The Comedian is the mafia!")]))
    assert agents["player_1"].memory.accusations and not agents["player_3"].memory.accusations
    assert agents["player_1"].memory is not agents["player_3"].memory
    assert agents["player_1"].roster is not agents["player_3"].roster
