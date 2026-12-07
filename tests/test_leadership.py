from random import Random

from sim.leadership import LeadershipChange, check_leadership
from sim.resolve import ResolvedAction


def killing(target="hamas", success=True, scale="large"):
    return ResolvedAction(id="t01-israel-1", actor="israel", action="Kill the top leader", target=target, covert=True,
                          category="targeted_killing", scale=scale, p_success=1, arena="gaza", cameo="186",
                          goldstein=-10, score=-80 if success else 0, success=success)


def test_large_killing_replaces_leader(state, content):
    changes = check_leadership(state, content.rules, [killing()], [], [], Random(1))
    assert changes == [LeadershipChange(actor="hamas", old_profile="hamas/main", new_profile="hamas/alt", cause="leader_killed")]
    assert state.books["hamas"].profile == "hamas/alt"


def test_failed_or_small_killing_changes_nothing(state, content):
    assert check_leadership(state, content.rules, [killing(success=False), killing(scale="small")], [], [], Random(1)) == []
    assert state.books["hamas"].profile == "hamas/main"


def test_health_event(state, content):
    changes = check_leadership(state, content.rules, [], ["leader_health_pa"], [], Random(1))
    assert [(change.actor, change.cause) for change in changes] == [("pa", "leader_health")]


def test_election_depends_on_support(state, content):
    state.books["pa"].domestic_support = 100
    assert check_leadership(state, content.rules, [], [], ["pa"], Random(1)) == []
    state.books["pa"].domestic_support = 0
    assert check_leadership(state, content.rules, [], [], ["pa"], Random(1))[0].cause == "election_loss"


def test_cohesion_collapse_resets(state, content):
    state.books["israel"].cohesion = 10
    changes = check_leadership(state, content.rules, [], [], [], Random(1))
    assert [(change.actor, change.cause) for change in changes] == [("israel", "cohesion_collapse")]
    assert state.books["israel"].cohesion == 50 and state.books["israel"].profile == "israel/alt"


def test_one_change_per_turn(state, content):
    changes = check_leadership(state, content.rules, [killing(target="pa")], ["leader_health_pa"], [], Random(1))
    assert [(change.actor, change.cause) for change in changes] == [("pa", "leader_killed")]


def test_no_profile_left(state, content):
    state.books["pa"].profile = "pa/alt"
    assert check_leadership(state, content.rules, [], ["leader_health_pa"], [], Random(1)) == []
    assert state.books["pa"].profile == "pa/alt"


def test_internal_election_uses_its_own_basis(state, content):  # pilot finding: Hamas's Shura vote is internal
    content.rules.election_basis = {"hamas": "cohesion"}
    state.books["hamas"].domestic_support, state.books["hamas"].cohesion = 0, 100
    assert check_leadership(state, content.rules, [], [], ["hamas"], Random(1)) == []
