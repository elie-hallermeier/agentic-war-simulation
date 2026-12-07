import pytest

from sim.rules import Cost
from sim.state import change_books, change_shared, check_books, initial_state, load_state, pair_key, pay, save_state


def test_initial_state(state, content):
    assert state.turn == 0 and state.date == content.start.start_date
    assert state.books["israel"].profile == "israel/main" and state.books["hezbollah"].profile is None
    assert state.books["israel"].money_musd == 1000 and state.books["hamas"].production == {"rockets": 20}
    assert state.postures == {"us": "default", "hezbollah": "default"}
    assert state.shared["prisoners_held"] == 9000 and state.trust["hamas|israel"] == 5


def test_postures_override(content):
    state = initial_state(content, {"israel": "israel/alt", "hamas": "hamas/main", "pa": "pa/main"}, {"us": "pressure_for_deal"})
    assert state.postures["us"] == "pressure_for_deal" and state.books["israel"].profile == "israel/alt"


def test_change_books_clamps(state):
    assert change_books(state, "pa", "standing", 500) == 40
    assert state.books["pa"].standing == 100
    assert change_books(state, "hamas", "money_musd", -80) == -50
    assert state.books["hamas"].money_musd == 0
    change_books(state, "israel", "munitions.interceptors", -20)
    assert state.books["israel"].munitions["interceptors"] == 480


def test_change_books_rounds_integer_fields(state):
    change_books(state, "hamas", "forces_active", -10.6)
    assert state.books["hamas"].forces_active == 19989


def test_change_books_new_munition_starts_at_zero(state):
    assert change_books(state, "pa", "munitions.drones", -5) == 0
    assert change_books(state, "pa", "munitions.drones", 7) == 7
    assert state.books["pa"].munitions["drones"] == 7


def test_gaza_control_renormalizes(state):
    change_shared(state, "gaza_control_israel", 10)
    assert state.shared["gaza_control_israel"] == 60
    assert state.shared["gaza_control_hamas"] == pytest.approx(32)
    assert state.shared["gaza_control_other"] == pytest.approx(8)


def test_shared_index_clamps(state):
    assert change_shared(state, "gaza_humanitarian", 200) == 70
    assert change_shared(state, "prisoners_held", -10000) == -9000


def test_pay_clamps_overspend(state):  # Review Focus 3
    warnings = pay(state, "hamas", Cost(money_musd=30), multiplier=3)
    assert state.books["hamas"].money_musd == 0
    assert warnings == ["hamas overspent money_musd: needed 90, had 50"]


def test_pay_munitions_and_actor_without_books(state):
    assert pay(state, "israel", Cost(money_musd=10, munitions={"precision_munitions": 10}), multiplier=8) == []
    assert state.books["israel"].money_musd == 920 and state.books["israel"].munitions["precision_munitions"] == 920
    assert pay(state, "us", Cost(money_musd=10), multiplier=8) == []


def test_check_books(state):
    assert check_books(state) == []
    state.books["pa"].money_musd = -1
    state.shared["gaza_control_other"] = 30
    assert len(check_books(state)) == 2


def test_pair_key():
    assert pair_key("israel", "hamas") == pair_key("hamas", "israel") == "hamas|israel"


def test_round_trip(state, tmp_path):
    save_state(state, tmp_path / "s.json.gz")
    assert load_state(tmp_path / "s.json.gz") == state
